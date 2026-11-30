/* Development HTTPS control. No plaintext fallback, no default credentials. */
#include "net_control.h"
#include "control.h"
#include "cJSON.h"
#include "esp_event.h"
#include "esp_https_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "nvs.h"
#include "nvs_flash.h"
#include <stdio.h>
#include <string.h>

static const char *TAG = "control";
static char token[65], cert[4096], key_pem[4096], boot_id[33];
static httpd_handle_t server;
static unsigned reconnects;

static bool lower_hex(const char *s, size_t n)
{
    if (strlen(s) != n) return false;
    for (size_t i=0;i<n;++i)
        if (!((s[i]>='0' && s[i]<='9') || (s[i]>='a' && s[i]<='f'))) return false;
    return true;
}

static bool auth(httpd_req_t *r)
{
    char supplied[72];
    if (httpd_req_get_hdr_value_len(r,"Authorization") != 71 ||
        httpd_req_get_hdr_value_str(r,"Authorization",supplied,sizeof(supplied)) != ESP_OK)
        return false;
    unsigned diff=0;
    for (unsigned i=0;i<7;++i) diff |= (unsigned char)supplied[i] ^ (unsigned char)"Bearer "[i];
    for (unsigned i=0;i<64;++i) diff |= (unsigned char)supplied[i+7] ^ (unsigned char)token[i];
    return diff==0;
}

static esp_err_t respond(httpd_req_t *r, const char *status, const char *body)
{
    httpd_resp_set_status(r,status);
    httpd_resp_set_type(r,"application/json");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");
    return httpd_resp_sendstr(r,body);
}

static esp_err_t unauthorized(httpd_req_t *r)
{
    // Do not drain an arbitrary unauthorized body on a persistent connection.
    respond(r,"401 Unauthorized","{\"error\":\"unauthorized\"}");
    return ESP_FAIL;
}

static cJSON *read_object(httpd_req_t *r)
{
    char buf[513];
    size_t len=r->content_len;
    if (!len || len>=sizeof(buf)) return NULL;
    size_t received=0;
    int64_t deadline=esp_timer_get_time()+5000000;
    while(received<len){
        if(esp_timer_get_time()>=deadline)return NULL;
        int n=httpd_req_recv(r,buf+received,len-received);
        if(n<=0) return NULL;
        received+=(size_t)n;
    }
    if(memchr(buf,0,len)) return NULL;
    buf[len]=0;
    if(strstr(buf,"\\u0000")) return NULL;
    cJSON *j=cJSON_ParseWithLengthOpts(buf,len+1,NULL,true);
    if(!cJSON_IsObject(j)){cJSON_Delete(j);return NULL;}
    return j;
}

static bool exact(cJSON *j, const char *const *names, size_t count)
{
    size_t seen=0;
    for(cJSON *v=j->child;v;v=v->next){
        size_t i=0;
        while(i<count && strcmp(v->string,names[i])) ++i;
        if(i==count || (seen & ((size_t)1<<i))) return false;
        seen |= (size_t)1<<i;
    }
    return seen==(((size_t)1<<count)-1);
}

static bool number(cJSON *j,const char *name,uint32_t min,uint32_t max,uint32_t *v)
{
    cJSON *x=cJSON_GetObjectItemCaseSensitive(j,name);
    if(!cJSON_IsNumber(x) || !(x->valuedouble>=min && x->valuedouble<=max))return false;
    uint32_t n=(uint32_t)x->valuedouble;
    if((double)n!=x->valuedouble)return false;
    *v=n;return true;
}

static bool str_eq(cJSON *j,const char *name,const char *expected)
{
    cJSON *x=cJSON_GetObjectItemCaseSensitive(j,name);
    return cJSON_IsString(x) && strcmp(x->valuestring,expected)==0;
}

static const char *result_name(key_result r)
{
    switch(r){
    case KEY_NO_RESULT:return "none";
    case KEY_PENDING:return "pending";
    case KEY_COMPLETED:return "transport-complete";
    default:return "uncertain";
    }
}

static esp_err_t status_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    if(r->content_len) return ESP_FAIL;
    control_status s;
    if(!control_get_status(&s))
        return respond(r,"503 Service Unavailable","{\"error\":\"busy\"}");
    char body[320];
    snprintf(body,sizeof(body),"{\"version\":1,\"serial\":\"%s\",\"boot_id\":\"%s\","
        "\"connected\":%s,\"armed\":%s,\"lease_id\":%lu,\"last_seq\":%lu,"
        "\"ready\":%s,\"result\":\"%s\",\"storage\":\"no-medium\"}",
        control_serial(),boot_id,s.connected?"true":"false",s.armed?"true":"false",
        (unsigned long)s.lease_id,(unsigned long)s.seq,s.phase==KEY_IDLE?"true":"false",
        result_name(s.result));
    return respond(r,"200 OK",body);
}

static esp_err_t arm_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    cJSON *j=read_object(r);
    if(!j){respond(r,"400 Bad Request","{\"error\":\"invalid body\"}");return ESP_FAIL;}
    const char *const names[]={"boot_id","serial","lease_ms"};
    uint32_t duration,id;
    bool valid=exact(j,names,3)&&str_eq(j,"boot_id",boot_id)&&
        str_eq(j,"serial",control_serial())&&number(j,"lease_ms",1000,60000,&duration);
    cJSON_Delete(j);
    if(!valid)return respond(r,"400 Bad Request","{\"error\":\"invalid arm request\"}");
    if(!control_arm(duration,&id))
        return respond(r,"409 Conflict","{\"error\":\"not ready or already armed\"}");
    char body[96];
    snprintf(body,sizeof(body),"{\"lease_id\":%lu,\"last_seq\":0}",(unsigned long)id);
    return respond(r,"200 OK",body);
}

static esp_err_t key_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    cJSON *j=read_object(r);
    if(!j){respond(r,"400 Bad Request","{\"error\":\"invalid body\"}");return ESP_FAIL;}
    const char *const names[]={"boot_id","lease_id","seq","modifier","usage","hold_ms"};
    uint32_t id,seq,mod,key,hold;
    bool valid=exact(j,names,6)&&str_eq(j,"boot_id",boot_id)&&
        number(j,"lease_id",1,UINT32_MAX,&id)&&number(j,"seq",1,UINT32_MAX,&seq)&&
        number(j,"modifier",0,255,&mod)&&number(j,"usage",4,0x65,&key)&&
        number(j,"hold_ms",20,250,&hold);
    cJSON_Delete(j);
    if(!valid)return respond(r,"400 Bad Request","{\"error\":\"invalid key request\"}");
    if(!control_key(id,seq,(uint8_t)mod,(uint8_t)key,(uint16_t)hold))
        return respond(r,"409 Conflict","{\"error\":\"stale lease/sequence or busy\"}");
    return respond(r,"202 Accepted","{\"result\":\"pending\"}");
}

static esp_err_t disarm_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    if(r->content_len)return ESP_FAIL;
    control_force_disarm();
    return respond(r,"202 Accepted","{\"result\":\"disarm-requested\"}");
}

static void wifi_event(void *arg,esp_event_base_t base,int32_t id,void *data)
{
    (void)arg;
    if(base==WIFI_EVENT && id==WIFI_EVENT_STA_START){
        reconnects=0;
        if(esp_wifi_connect()!=ESP_OK) ESP_LOGW(TAG,"Wi-Fi connection request failed");
    }else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_DISCONNECTED){
        control_force_disarm();
        if(reconnects<3){++reconnects; (void)esp_wifi_connect();}
    }else if(base==IP_EVENT && id==IP_EVENT_STA_GOT_IP){
        reconnects=0;
        ip_event_got_ip_t *event=data;
        ESP_LOGI(TAG,"LabKVM station IP: " IPSTR,IP2STR(&event->ip_info.ip));
    }else if(base==IP_EVENT && id==IP_EVENT_STA_LOST_IP){
        control_force_disarm();
    }
}

static esp_err_t load_string(nvs_handle_t n,const char *name,char *buf,size_t cap)
{
    size_t len=cap;
    esp_err_t e=nvs_get_str(n,name,buf,&len);
    if(e!=ESP_OK)return e;
    if(len<2 || len>cap || buf[len-1])return ESP_ERR_INVALID_SIZE;
    return ESP_OK;
}

esp_err_t labkvm_net_start(void)
{
    // No auto-erasure of NVS if init fails.
    esp_err_t e=nvs_flash_init();
    if(e!=ESP_OK)return e;
    nvs_handle_t n;
    e=nvs_open("labkvm",NVS_READONLY,&n);
    if(e!=ESP_OK)return e;
    char ssid[33]={0},pass[65]={0};
    e=load_string(n,"ssid",ssid,sizeof(ssid));
    if(e==ESP_OK)e=load_string(n,"pass",pass,sizeof(pass));
    if(e==ESP_OK)e=load_string(n,"token",token,sizeof(token));
    if(e==ESP_OK)e=load_string(n,"cert",cert,sizeof(cert));
    if(e==ESP_OK)e=load_string(n,"key",key_pem,sizeof(key_pem));
    nvs_close(n);
    if(e!=ESP_OK)return e;
    if(!lower_hex(token,64)||strlen(pass)<8||strlen(pass)>63)return ESP_ERR_INVALID_ARG;
    e=esp_netif_init();if(e!=ESP_OK)return e;
    e=esp_event_loop_create_default();if(e!=ESP_OK)return e;
    if(!esp_netif_create_default_wifi_sta())return ESP_FAIL;
    wifi_init_config_t wifi_init=WIFI_INIT_CONFIG_DEFAULT();
    e=esp_wifi_init(&wifi_init);if(e!=ESP_OK)return e;
    e=esp_wifi_set_storage(WIFI_STORAGE_RAM);if(e!=ESP_OK)return e;
    e=esp_wifi_set_mode(WIFI_MODE_STA);if(e!=ESP_OK)return e;
    wifi_config_t cfg={0};
    memcpy(cfg.sta.ssid,ssid,strlen(ssid));
    memcpy(cfg.sta.password,pass,strlen(pass));
    memset(pass,0,sizeof(pass));
    cfg.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;
    e=esp_wifi_set_config(WIFI_IF_STA,&cfg);
    memset(&cfg,0,sizeof(cfg));if(e!=ESP_OK)return e;
    e=esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,wifi_event,NULL);if(e!=ESP_OK)return e;
    e=esp_event_handler_register(IP_EVENT,ESP_EVENT_ANY_ID,wifi_event,NULL);if(e!=ESP_OK)return e;

    e=esp_wifi_start();if(e!=ESP_OK)return e;
    uint8_t random[16];
    esp_fill_random(random,sizeof(random)); // Wi-Fi radio entropy enabled
    for(unsigned i=0;i<sizeof(random);++i)snprintf(boot_id+2*i,3,"%02x",(unsigned)random[i]);
    httpd_ssl_config_t ssl=HTTPD_SSL_CONFIG_DEFAULT();
    ssl.servercert=(const uint8_t*)cert;ssl.servercert_len=strlen(cert)+1;
    ssl.prvtkey_pem=(const uint8_t*)key_pem;ssl.prvtkey_len=strlen(key_pem)+1;
    ssl.httpd.max_open_sockets=3;ssl.httpd.lru_purge_enable=true;
    ssl.httpd.recv_wait_timeout=3;ssl.httpd.send_wait_timeout=3;
    e=httpd_ssl_start(&server,&ssl);if(e!=ESP_OK){esp_wifi_stop();return e;}
    const httpd_uri_t uris[]={
        {.uri="/v1/status",.method=HTTP_GET,.handler=status_handler},
        {.uri="/v1/arm",.method=HTTP_POST,.handler=arm_handler},
        {.uri="/v1/key",.method=HTTP_POST,.handler=key_handler},
        {.uri="/v1/disarm",.method=HTTP_POST,.handler=disarm_handler}
    };
    for(unsigned i=0;i<sizeof(uris)/sizeof(uris[0]);++i){
        e=httpd_register_uri_handler(server,&uris[i]);
        if(e!=ESP_OK){httpd_ssl_stop(server);server=NULL;esp_wifi_stop();return e;}
    }
    return ESP_OK;
}
