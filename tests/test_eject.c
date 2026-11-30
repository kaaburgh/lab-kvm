#include "efi_abi.h"
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

lk_status efi_main(lk_handle,lk_system_table *);
static int image_token,device_token;
#define IMAGE ((lk_handle)&image_token)
#define DEVICE ((lk_handle)&device_token)
static lk_loaded_image loaded;
static lk_block_media media;
static lk_block_io block;
static lk_usb_io usb;
static lk_fs fs;
static lk_file root,file;
static lk_boot_services bs;
static lk_system_table st;
static unsigned open_files,root_open,flushes,disconnects,exclusive,closes,bulk_calls,file_kind;
static uint8_t last_cbw[31];
static bool disconnected;

typedef enum { OK, BAD_NONCE, BAD_REPORT, BAD_SERIAL, BAD_PRODUCT, WRONG_INTERFACE,
    MISSING_USB, PARTITIONED, READ_ONLY, WRONG_SIZE, FILE_CLOSE, ROOT_CLOSE,
    FLUSH_FAILURE, DISCONNECT_FAILURE, BLOCK_REMAINS, FS_REMAINS,
    EXCLUSIVE_FAILURE, ID_CHANGED, SHORT_CBW, WRONG_TAG, BAD_CSW_STATUS,
    BAD_RESIDUE, SHORT_CSW, TRANSFER_FAILURE, EJECT_FAILURE, CLOSE_FAILURE } scenario;
static scenario mode;

static bool wide_eq(const lk_char16 *s,const char *t)
{
    while(*t){if(*s++!=(uint8_t)*t++)return false;}
    return *s==0;
}
static lk_status free_pool(void *p){free(p);return LK_SUCCESS;}
static lk_status handle(lk_handle h,const lk_guid *g,void **p)
{
    *p=NULL;
    if(g->a==0x5b1b31a1){assert(h==IMAGE);*p=&loaded;return LK_SUCCESS;}
    assert(h==DEVICE);
    switch(g->a){
    case 0x2b2f68d6:if(mode!=MISSING_USB)*p=&usb;break;
    case 0x964e5b21:if(!disconnected||mode==BLOCK_REMAINS)*p=&block;break;
    case 0x964e5b22:if(!disconnected||mode==FS_REMAINS)*p=&fs;break;
    default:assert(!"unexpected protocol");
    }
    return *p?LK_SUCCESS:LK_UNSUPPORTED;
}
static lk_status disconnect(lk_handle h,lk_handle d,lk_handle c)
{
    assert(h==DEVICE&&!d&&!c&&!open_files&&!root_open&&flushes==1&&!exclusive&&!bulk_calls);
    ++disconnects;
    if(mode==DISCONNECT_FAILURE)return LK_ACCESS_DENIED;
    disconnected=true;return LK_SUCCESS;
}
static lk_status open_protocol(lk_handle h,const lk_guid *g,void **p,lk_handle a,lk_handle c,uint32_t attr)
{
    assert(h==DEVICE&&g->a==0x2b2f68d6&&a==IMAGE&&!c&&attr==LK_EXCLUSIVE&&disconnected&&!exclusive);
    if(mode==EXCLUSIVE_FAILURE)return LK_ACCESS_DENIED;
    ++exclusive;*p=&usb;return LK_SUCCESS;
}
static lk_status close_protocol(lk_handle h,const lk_guid *g,lk_handle a,lk_handle c)
{
    assert(h==DEVICE&&g->a==0x2b2f68d6&&a==IMAGE&&!c&&exclusive==1);
    --exclusive;++closes;return mode==CLOSE_FAILURE?LK_DEVICE_ERROR:LK_SUCCESS;
}
static lk_status open_volume(lk_fs *f,lk_file **out)
{assert(f==&fs&&!root_open&&!disconnected);++root_open;*out=&root;return LK_SUCCESS;}
static lk_status file_open(lk_file *r,lk_file **out,const lk_char16 *name,uint64_t m,uint64_t attr)
{
    assert(r==&root&&root_open==1&&!open_files&&m==1&&attr==0&&!disconnected);
    if(wide_eq(name,"NONCE.TXT"))file_kind=1;
    else if(wide_eq(name,"TARGET.TXT"))file_kind=2;
    else if(wide_eq(name,"REPORT.TXT"))file_kind=3;
    else assert(!"unexpected filename");
    ++open_files;*out=&file;return LK_SUCCESS;
}
static lk_status file_read(lk_file *f,size_t *n,void *buf)
{
    assert(f==&file&&open_files==1&&!disconnected);
    const char *s=file_kind==1?"0123456789abcdef0123456789abcdef\n":file_kind==2?"012345abcdef\n":
        "LABKVM-PROBE/1\nnonce=0123456789abcdef0123456789abcdef\nstatus=ok\n";
    size_t len=strlen(s);assert(*n==len+1);
    memcpy(buf,s,len);*n=len;
    if(mode==BAD_NONCE&&file_kind==1)((char*)buf)[0]='X';
    if(mode==BAD_SERIAL&&file_kind==2)((char*)buf)[0]='a';
    if(mode==BAD_REPORT&&file_kind==3)((char*)buf)[21]='f';
    return LK_SUCCESS;
}
static lk_status file_close(lk_file *f)
{
    if(f==&root){assert(root_open==1&&!open_files);--root_open;return mode==ROOT_CLOSE?LK_DEVICE_ERROR:LK_SUCCESS;}
    assert(f==&file&&open_files==1);--open_files;return mode==FILE_CLOSE?LK_DEVICE_ERROR:LK_SUCCESS;
}
static lk_status flush(lk_block_io *b)
{assert(b==&block&&!open_files&&!root_open&&!disconnected);++flushes;return mode==FLUSH_FAILURE?LK_DEVICE_ERROR:LK_SUCCESS;}
static lk_status get_device(lk_usb_io *u,void *buf)
{
    assert(u==&usb);
    const uint8_t d[18]={18,1,0,2,0,0,0,64,0x3a,0x30,0x0a,0x40,0,1,1,2,3,1};
    memcpy(buf,d,sizeof d);return LK_SUCCESS;
}
static lk_status get_interface(lk_usb_io *u,void *buf)
{
    assert(u==&usb);
    uint8_t i[9]={9,4,2,0,2,8,6,0x50,6};
    if(mode==WRONG_INTERFACE)i[2]=0;
    memcpy(buf,i,sizeof i);return LK_SUCCESS;
}
static lk_status get_endpoint(lk_usb_io *u,uint8_t i,void *buf)
{
    assert(u==&usb&&i<2);
    uint8_t e[7]={7,5,i?0x83:0x03,2,64,0,0};memcpy(buf,e,sizeof e);return LK_SUCCESS;
}
static lk_status get_string(lk_usb_io *u,uint16_t lang,uint8_t idx,lk_char16 **out)
{
    assert(u==&usb&&lang==0x0409&&(idx==2||idx==3));
    const char *s=idx==2?(mode==BAD_PRODUCT?"Other disk":"LabKVM composite"):
        (mode==ID_CHANGED&&disconnected?"112345abcdef":"012345abcdef");
    size_t n=strlen(s);*out=malloc((n+1)*sizeof **out);assert(*out);
    for(size_t i=0;i<=n;i++)(*out)[i]=(uint8_t)s[i];
    return LK_SUCCESS;
}
static lk_status bulk(lk_usb_io *u,uint8_t ep,void *buf,size_t *n,size_t timeout,uint32_t *status)
{
    assert(u==&usb&&disconnected&&exclusive==1&&!open_files&&!root_open);
    ++bulk_calls;*status=0;
    if(ep==0x03){
        assert(*n==31&&timeout==5000&&(bulk_calls==1||bulk_calls==3));
        memcpy(last_cbw,buf,31);
        assert(!memcmp(last_cbw,"USBC",4)&&last_cbw[8]==0&&last_cbw[9]==0&&last_cbw[10]==0&&last_cbw[11]==0&&last_cbw[12]==0&&last_cbw[13]==0);
        assert(last_cbw[4]==(bulk_calls==1?1:2)&&last_cbw[5]==0&&last_cbw[6]==0x4b&&last_cbw[7]==0x4c);
        assert(last_cbw[14]==(bulk_calls==1?10:6)&&last_cbw[15]==(bulk_calls==1?0x35:0x1b));
        for(unsigned i=16;i<31;i++)assert(last_cbw[i]==(bulk_calls==3&&i==19?2:0));
        if(mode==SHORT_CBW)*n=30;
        return mode==TRANSFER_FAILURE?LK_DEVICE_ERROR:LK_SUCCESS;
    }
    assert(ep==0x83&&*n==13&&timeout==30000&&(bulk_calls==2||bulk_calls==4));
    uint8_t csw[13]={'U','S','B','S'};memcpy(csw+4,last_cbw+4,4);
    if(mode==WRONG_TAG)csw[4]^=1;
    if(mode==BAD_CSW_STATUS||(mode==EJECT_FAILURE&&bulk_calls==4))csw[12]=1;
    if(mode==BAD_RESIDUE)csw[8]=1;
    if(mode==SHORT_CSW)*n=12;
    memcpy(buf,csw,*n);return LK_SUCCESS;
}
static void run(scenario s,unsigned expected_bulk,bool expected_disconnect,bool success)
{
    mode=s;open_files=root_open=flushes=disconnects=exclusive=closes=bulk_calls=0;disconnected=false;
    loaded=(lk_loaded_image){.device=DEVICE};
    media=(lk_block_media){.removable=1,.present=1,.block_size=512,.last_block=131071};
    if(s==PARTITIONED)media.logical_partition=1;
    if(s==READ_ONLY)media.read_only=1;
    if(s==WRONG_SIZE)media.last_block=99;
    block=(lk_block_io){.media=&media,.FlushBlocks=flush};
    usb=(lk_usb_io){.Bulk=bulk,.GetDevice=get_device,.GetInterface=get_interface,.GetEndpoint=get_endpoint,.GetString=get_string};
    fs=(lk_fs){.OpenVolume=open_volume};root=(lk_file){.Open=file_open,.Close=file_close};file=(lk_file){.Read=file_read,.Close=file_close};
    bs=(lk_boot_services){.FreePool=free_pool,.HandleProtocol=handle,.DisconnectController=disconnect,.OpenProtocol=open_protocol,.CloseProtocol=close_protocol};
    st=(lk_system_table){.boot=&bs};
    lk_status result=efi_main(IMAGE,&st);
    assert((result==LK_SUCCESS)==success);
    assert(bulk_calls==expected_bulk&&(disconnects!=0)==expected_disconnect);
    assert(!open_files&&!root_open&&!exclusive);
}
int main(void)
{
    run(OK,4,true,true);
    for(scenario s=BAD_NONCE;s<=FLUSH_FAILURE;s++)run(s,0,false,false);
    for(scenario s=DISCONNECT_FAILURE;s<=ID_CHANGED;s++)run(s,0,true,false);
    run(SHORT_CBW,1,true,false);run(TRANSFER_FAILURE,1,true,false);
    run(WRONG_TAG,2,true,false);run(BAD_CSW_STATUS,2,true,false);
    run(BAD_RESIDUE,2,true,false);run(SHORT_CSW,2,true,false);
    run(EJECT_FAILURE,4,true,false);run(CLOSE_FAILURE,4,true,false);
    puts("26 handoff cases: PASS");return 0;
}
