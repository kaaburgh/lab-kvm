/* Development HTTPS control. No plaintext fallback, no default credentials. */
#include "event_log.h"
#include "net_control.h"
#include "wifi_retry.h"
#include "control.h"
#include "storage_service.h"
#include "cJSON.h"
#include "esp_event.h"
#include "esp_https_server.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <inttypes.h>
#include "esp_wifi.h"
#include "nvs.h"
#include "nvs_flash.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { LABKVM_MAX_URI_HANDLERS = 8 };
static const char *TAG = "control";
static char token[65], cert[4096], key_pem[4096], boot_id[33];
static httpd_handle_t server;
static wifi_retry retry;
static esp_timer_handle_t retry_timer;
static const char *storage_boot_detail;
ESP_EVENT_DEFINE_BASE(LABKVM_WIFI_RETRY_EVENT);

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
    storage_status media=storage_get_status();
    char body[640];
    snprintf(body,sizeof(body),"{\"version\":1,\"serial\":\"%s\",\"boot_id\":\"%s\","
        "\"connected\":%s,\"armed\":%s,\"lease_id\":%lu,\"last_seq\":%lu,"
        "\"ready\":%s,\"result\":\"%s\",\"storage\":\"%s\",\"storage_generation\":%lu,\"media_generation\":%llu,\"storage_bytes\":%lu,\"storage_boot_detail\":\"%s\",\"event_log_version\":1}",
        control_serial(),boot_id,s.connected?"true":"false",s.armed?"true":"false",
        (unsigned long)s.lease_id,(unsigned long)s.seq,s.phase==KEY_IDLE?"true":"false",
        result_name(s.result),storage_phase_name(media.phase),
        (unsigned long)media.generation,(unsigned long long)media.media_generation,(unsigned long)media.size,
        storage_boot_detail);
    return respond(r,"200 OK",body);
}

/* Strict numeric cursor, bounded snapshot page, no storage or control mutation. */
static esp_err_t logs_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    if(r->content_len)return ESP_FAIL;
    uint64_t after=0;
    size_t len=httpd_req_get_url_query_len(r);
    if(len){
        char query[27];
        if(len>=sizeof query||httpd_req_get_url_query_str(r,query,sizeof query)!=ESP_OK||
           strncmp(query,"after=",6)||!query[6])
            return respond(r,"400 Bad Request","{\"error\":\"invalid cursor\"}");
        for(const char *p=query+6;*p;++p){
            if(*p<'0'||*p>'9'||after>(UINT64_MAX-(unsigned)(*p-'0'))/10)
                return respond(r,"400 Bad Request","{\"error\":\"invalid cursor\"}");
            after=after*10+(unsigned)(*p-'0');
        }
    }
    event_record records[EVENT_LOG_PAGE];
    event_page page=event_log_read(after,records);
    char body[320];
    httpd_resp_set_type(r,"application/json");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");
    snprintf(body,sizeof body,"{\"version\":1,\"boot_id\":\"%s\",\"first_seq\":%" PRIu64
        ",\"last_seq\":%" PRIu64 ",\"overwritten\":%" PRIu64
        ",\"uptime_us\":%" PRIu64 ",\"free_heap\":%lu,\"min_free_heap\":%lu,\"stack_min_free\":%lu,\"events\":[",
        boot_id,page.first_seq,page.last_seq,page.first_seq-1,event_log_now(),
        (unsigned long)esp_get_free_heap_size(),(unsigned long)esp_get_minimum_free_heap_size(),
        (unsigned long)uxTaskGetStackHighWaterMark(NULL));
    if(httpd_resp_send_chunk(r,body,HTTPD_RESP_USE_STRLEN)!=ESP_OK)return ESP_FAIL;
    for(size_t i=0;i<page.count;++i){
        event_record *e=&records[i];
        snprintf(body,sizeof body,"%s{\"seq\":%" PRIu64 ",\"time_us\":%" PRIu64
            ",\"generation\":%" PRIu64 ",\"event\":\"%s\",\"detail\":%" PRId32 "}",
            i?",":"",e->seq,e->time_us,e->generation,e->name,e->detail);
        if(httpd_resp_send_chunk(r,body,HTTPD_RESP_USE_STRLEN)!=ESP_OK)return ESP_FAIL;
    }
    if(httpd_resp_send_chunk(r,"]}",2)!=ESP_OK)return ESP_FAIL;
    return httpd_resp_send_chunk(r,NULL,0);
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

static bool transfer_identity(httpd_req_t *r,uint32_t *generation)
{
    char id[33],g[12];
    if(httpd_req_get_hdr_value_str(r,"X-LabKVM-Boot-Id",id,sizeof id)!=ESP_OK||
       strcmp(id,boot_id)||
       httpd_req_get_hdr_value_str(r,"X-LabKVM-Generation",g,sizeof g)!=ESP_OK)return false;
    size_t n=strlen(g);if(!n||n>9||g[0]=='0')return false;
    uint32_t v=0;
    for(size_t i=0;i<n;++i){if(g[i]<'0'||g[i]>'9')return false;v=v*10+(uint32_t)(g[i]-'0');}
    if(!v||v>LABKVM_MAX_FILE_GENERATION)return false;
    *generation=v;return true;
}
static uint8_t hex_digit(char c){return (uint8_t)(c<='9'?c-'0':c-'a'+10);}

static esp_err_t upload_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    uint32_t generation;char sha[65];uint8_t digest[32];
    if(r->content_len>LABKVM_IMAGE_BYTES||!media_image_size_supported((uint32_t)r->content_len)||!transfer_identity(r,&generation)||
       httpd_req_get_hdr_value_str(r,"X-LabKVM-SHA256",sha,sizeof sha)!=ESP_OK||
       !lower_hex(sha,64)){
        respond(r,"400 Bad Request","{\"error\":\"invalid upload identity, size or hash\"}");
        return ESP_FAIL;
    }
    for(unsigned i=0;i<32;++i)digest[i]=(hex_digit(sha[2*i])<<4)|hex_digit(sha[2*i+1]);
    uint8_t *buf=malloc(8192);
    if(!buf){respond(r,"503 Service Unavailable","{\"error\":\"memory\"}");return ESP_FAIL;}
    if(!storage_upload_begin(generation,(uint32_t)r->content_len,digest)){
        free(buf);respond(r,"409 Conflict","{\"error\":\"storage unavailable or stale generation\"}");return ESP_FAIL;
    }
    control_force_disarm();
    uint32_t left=(uint32_t)r->content_len;
    int64_t deadline=esp_timer_get_time()+300000000LL;
    while(left){
        if(esp_timer_get_time()>=deadline)break;
        size_t want=left>8192?8192:left;
        int n=httpd_req_recv(r,(char*)buf,want);
        if(n<=0||!storage_upload_append(buf,(uint32_t)n))break;
        left-=(uint32_t)n;
    }
    free(buf);
    if(left){storage_upload_abort();respond(r,"422 Unprocessable Content","{\"error\":\"incomplete staging\"}");return ESP_FAIL;}
    if(!storage_upload_finish())
        return respond(r,"422 Unprocessable Content","{\"error\":\"staging verification failed\"}");
    return respond(r,"200 OK","{\"storage\":\"staged\"}");
}

static esp_err_t export_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    cJSON *j=read_object(r);
    if(!j){respond(r,"400 Bad Request","{\"error\":\"invalid body\"}");return ESP_FAIL;}
    const char *const names[]={"boot_id","generation"};
    uint32_t generation;
    bool valid=exact(j,names,2)&&str_eq(j,"boot_id",boot_id)&&
        number(j,"generation",1,LABKVM_MAX_FILE_GENERATION,&generation);
    cJSON_Delete(j);
    if(!valid)return respond(r,"400 Bad Request","{\"error\":\"invalid export identity\"}");
    if(!storage_request_export(generation,(uint64_t)(esp_timer_get_time()/1000)))
        return respond(r,"409 Conflict","{\"error\":\"generation is not staged\"}");
    control_force_disarm();
    return respond(r,"202 Accepted","{\"storage\":\"export-pending\"}");
}

static esp_err_t download_handler(httpd_req_t *r)
{
    if(!auth(r))return unauthorized(r);
    uint32_t generation;
    if(r->content_len||!transfer_identity(r,&generation))
        return respond(r,"400 Bad Request","{\"error\":\"invalid download identity\"}");
    uint8_t *buf=malloc(8192);
    if(!buf)return respond(r,"503 Service Unavailable","{\"error\":\"memory\"}");
    FILE *f=storage_download_begin(generation);
    if(!f){free(buf);return respond(r,"409 Conflict","{\"error\":\"generation not returned\"}");}
    char g[12];snprintf(g,sizeof g,"%lu",(unsigned long)generation);
    httpd_resp_set_type(r,"application/octet-stream");
    httpd_resp_set_hdr(r,"Cache-Control","no-store");
    httpd_resp_set_hdr(r,"X-LabKVM-Boot-Id",boot_id);
    httpd_resp_set_hdr(r,"X-LabKVM-Generation",g);
    uint32_t left=storage_get_status().size;
    char bytes[12];snprintf(bytes,sizeof bytes,"%lu",(unsigned long)left);
    httpd_resp_set_hdr(r,"X-LabKVM-Image-Bytes",bytes);
    int64_t deadline=esp_timer_get_time()+300000000LL;
    while(left&&esp_timer_get_time()<deadline){
        size_t want=left>8192?8192:left;
        if(fread(buf,1,want,f)!=want||httpd_resp_send_chunk(r,(char*)buf,want)!=ESP_OK)break;
        left-=(uint32_t)want;
    }
    bool exact_size=!left&&fgetc(f)==EOF&&!ferror(f);
    storage_download_end(f);free(buf);
    if(!exact_size)return ESP_FAIL; // close incomplete chunked response
    return httpd_resp_send_chunk(r,NULL,0);
}

static void retry_connect(void)
{
    if(wifi_retry_take(&retry,(uint64_t)esp_timer_get_time())){
        event_log_emit("wifi.connect-attempt",0,0);
        if(esp_wifi_connect()!=ESP_OK){
            wifi_retry_disconnected(&retry);
            ESP_LOGW(TAG,"Wi-Fi connection request failed; retry later");
        }
    }
}

static void retry_tick(void *arg)
{
    (void)arg;
    /* Queue full means skip this tick; a later tick will retry. */
    (void)esp_event_post(LABKVM_WIFI_RETRY_EVENT,0,NULL,0,0);
}

static void wifi_event(void *arg,esp_event_base_t base,int32_t id,void *data)
{
    (void)arg;
    if(base==LABKVM_WIFI_RETRY_EVENT){
        retry_connect();
    }else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_START){
        wifi_retry_start(&retry);
        retry_connect();
    }else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_DISCONNECTED){
        control_force_disarm();
        event_log_emit("wifi.disconnected",0,data?((wifi_event_sta_disconnected_t*)data)->reason:0);
        wifi_retry_disconnected(&retry);
    }else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_CONNECTED){
        event_log_emit("wifi.connected",0,0);
        wifi_retry_connected(&retry);
    }else if(base==WIFI_EVENT && id==WIFI_EVENT_STA_STOP){
        wifi_retry_stop(&retry);
        control_force_disarm();
    }else if(base==IP_EVENT && id==IP_EVENT_STA_GOT_IP){
        event_log_emit("wifi.got-ip",0,0);
        ip_event_got_ip_t *event=data;
        ESP_LOGI(TAG,"LabKVM station IP: " IPSTR,IP2STR(&event->ip_info.ip));
    }else if(base==IP_EVENT && id==IP_EVENT_STA_LOST_IP){
        control_force_disarm();
        event_log_emit("wifi.lost-ip",0,0);
        /* DHCP recovery remains with ESP-IDF; no forced disconnect. */
    }
}

static void stop_retry(void)
{
    if(retry_timer){
        (void)esp_timer_stop(retry_timer);
        (void)esp_timer_delete(retry_timer);
        retry_timer=NULL;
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

esp_err_t labkvm_net_start(const char *boot_detail)
{
    storage_boot_detail=boot_detail;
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

    e=esp_event_handler_register(LABKVM_WIFI_RETRY_EVENT,0,wifi_event,NULL);if(e!=ESP_OK)return e;
    const esp_timer_create_args_t args={.callback=retry_tick,.name="wifi-retry",.skip_unhandled_events=true};
    e=esp_timer_create(&args,&retry_timer);if(e!=ESP_OK)return e;
    e=esp_timer_start_periodic(retry_timer,LABKVM_WIFI_RETRY_US);
    if(e!=ESP_OK){stop_retry();return e;}
    e=esp_wifi_start();if(e!=ESP_OK){stop_retry();return e;}
    uint8_t random[16];
    esp_fill_random(random,sizeof(random)); // Wi-Fi radio entropy enabled
    for(unsigned i=0;i<sizeof(random);++i)snprintf(boot_id+2*i,3,"%02x",(unsigned)random[i]);
    httpd_ssl_config_t ssl=HTTPD_SSL_CONFIG_DEFAULT();
    ssl.servercert=(const uint8_t*)cert;ssl.servercert_len=strlen(cert)+1;
    ssl.prvtkey_pem=(const uint8_t*)key_pem;ssl.prvtkey_len=strlen(key_pem)+1;
    ssl.httpd.max_uri_handlers=LABKVM_MAX_URI_HANDLERS;
    ssl.httpd.max_open_sockets=3;ssl.httpd.lru_purge_enable=true;
    ssl.httpd.recv_wait_timeout=3;ssl.httpd.send_wait_timeout=3;
    e=httpd_ssl_start(&server,&ssl);if(e!=ESP_OK){stop_retry();esp_wifi_stop();return e;}
    const httpd_uri_t uris[]={
        {.uri="/v1/logs",.method=HTTP_GET,.handler=logs_handler},
        {.uri="/v1/status",.method=HTTP_GET,.handler=status_handler},
        {.uri="/v1/arm",.method=HTTP_POST,.handler=arm_handler},
        {.uri="/v1/key",.method=HTTP_POST,.handler=key_handler},
        {.uri="/v1/disarm",.method=HTTP_POST,.handler=disarm_handler},
        {.uri="/v1/storage/upload",.method=HTTP_POST,.handler=upload_handler},
        {.uri="/v1/storage/export",.method=HTTP_POST,.handler=export_handler},
        {.uri="/v1/storage/download",.method=HTTP_GET,.handler=download_handler}
    };
    _Static_assert(sizeof(uris)/sizeof(uris[0]) <= LABKVM_MAX_URI_HANDLERS,
                   "HTTPS URI table exceeds configured handler capacity");
    for(unsigned i=0;i<sizeof(uris)/sizeof(uris[0]);++i){
        e=httpd_register_uri_handler(server,&uris[i]);
        if(e!=ESP_OK){httpd_ssl_stop(server);server=NULL;stop_retry();esp_wifi_stop();return e;}
    }
    return ESP_OK;
}
