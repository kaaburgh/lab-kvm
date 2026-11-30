/* Actual payload library, simulated UEFI file and USB protocol boundary. */
#include "payload.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum scenario { OK, WRONG_TARGET, OLD_REPORT, RESERVED, EXECUTABLE, TRAVERSAL,
    DUPLICATE, TOO_BIG, WRITE_SHORT, FLUSH_FAIL, FILE_CLOSE_FAIL, ROOT_CLOSE_FAIL,
    CALLBACK_FAIL, BLOCK_FLUSH_FAIL, EMPTY_RESULT };
static enum scenario mode;
static int image_token,device_token;
#define IMAGE ((lk_handle)&image_token)
#define DEVICE ((lk_handle)&device_token)
static lk_loaded_image loaded;
static lk_fs fs;
static lk_file root,file;
static lk_block_io block;
static lk_block_media media;
static lk_usb_io usb;
static lk_boot_services bs;
static lk_system_table st;
static unsigned root_open,file_open,callback_count,result_writes,report_writes,block_flushes;
static bool result_exists,report_exists;
static unsigned kind;
static char report[64];

static bool wide_eq(const lk_char16 *s,const char *t)
{
    while(*t){if(*s++!=(uint8_t)*t++)return false;}
    return !*s;
}
static lk_status free_pool(void *p){free(p);return LK_SUCCESS;}
static lk_status handle(lk_handle h,const lk_guid *g,void **p)
{
    *p=NULL;
    if(g->a==0x5b1b31a1){assert(h==IMAGE);*p=&loaded;return LK_SUCCESS;}
    assert(h==DEVICE);
    if(g->a==0x964e5b22)*p=&fs;
    else if(g->a==0x964e5b21)*p=&block;
    else if(g->a==0x2b2f68d6)*p=&usb;
    else assert(!"unexpected protocol");
    return LK_SUCCESS;
}
static lk_status get_device(lk_usb_io *u,void *buf)
{
    assert(u==&usb);
    const uint8_t d[18]={18,1,0,2,0,0,0,64,0x3a,0x30,0x0a,0x40,0,1,1,2,3,1};
    memcpy(buf,d,sizeof d);return LK_SUCCESS;
}
static lk_status get_interface(lk_usb_io *u,void *buf)
{
    assert(u==&usb);
    const uint8_t d[9]={9,4,2,0,2,8,6,0x50,6};memcpy(buf,d,sizeof d);return LK_SUCCESS;
}
static lk_status get_endpoint(lk_usb_io *u,uint8_t i,void *buf)
{
    assert(u==&usb&&i<2);
    const uint8_t d[7]={7,5,i?0x83:0x03,2,64,0,0};memcpy(buf,d,sizeof d);return LK_SUCCESS;
}
static lk_status get_string(lk_usb_io *u,uint16_t lang,uint8_t idx,lk_char16 **out)
{
    assert(u==&usb&&lang==0x0409&&(idx==2||idx==3));
    const char *s=idx==2?"LabKVM composite":mode==WRONG_TARGET?"ffffffffffff":"012345abcdef";
    size_t n=strlen(s);*out=malloc((n+1)*sizeof **out);assert(*out);
    for(size_t i=0;i<=n;i++)(*out)[i]=(uint8_t)s[i];
    return LK_SUCCESS;
}
static lk_status open_volume(lk_fs *f,lk_file **out)
{
    assert(f==&fs&&!root_open);root_open=1;*out=&root;return LK_SUCCESS;
}
static lk_status open_file(lk_file *r,lk_file **out,const lk_char16 *name,uint64_t m,uint64_t attr)
{
    assert(r==&root&&root_open&&!file_open&&!attr);
    if(wide_eq(name,"NONCE.TXT"))kind=1;
    else if(wide_eq(name,"TARGET.TXT"))kind=2;
    else if(wide_eq(name,"REPORT.TXT"))kind=3;
    else if(wide_eq(name,"RESULT.TXT"))kind=4;
    else assert(!"unexpected path escaped validation");
    bool *exists=kind==3?&report_exists:kind==4?&result_exists:NULL;
    if(m==1&&exists&&!*exists)return LK_NOT_FOUND;
    if(m!=1){
        assert(m==UINT64_C(0x8000000000000003)&&exists&&!*exists);
        *exists=true;
    }
    file_open=1;*out=&file;return LK_SUCCESS;
}
static lk_status read_file(lk_file *f,size_t *n,void *data)
{
    assert(f==&file&&file_open&&(kind==1||kind==2));
    const char *s=kind==1?"0123456789abcdef0123456789abcdef\n":"012345abcdef\n";
    size_t len=strlen(s);assert(*n==len+1);
    memcpy(data,s,len);*n=len;return LK_SUCCESS;
}
static lk_status write_file(lk_file *f,size_t *n,const void *data)
{
    assert(f==&file&&file_open&&(kind==3||kind==4));
    if(kind==3){assert(*n==64);memcpy(report,data,64);++report_writes;}
    else {
        assert(*n==3&&!memcmp(data,"abc",3));
        ++result_writes;
        if(mode==WRITE_SHORT)--*n;
    }
    return LK_SUCCESS;
}
static lk_status flush_file(lk_file *f)
{
    assert(f==&file&&file_open&&(kind==3||kind==4));
    return mode==FLUSH_FAIL&&kind==4?LK_DEVICE_ERROR:LK_SUCCESS;
}
static lk_status close_file(lk_file *f)
{
    if(f==&root){
        assert(root_open&&!file_open);root_open=0;
        return mode==ROOT_CLOSE_FAIL?LK_DEVICE_ERROR:LK_SUCCESS;
    }
    assert(f==&file&&file_open);file_open=0;
    return mode==FILE_CLOSE_FAIL&&kind==4?LK_DEVICE_ERROR:LK_SUCCESS;
}
static lk_status block_flush(lk_block_io *b)
{
    assert(b==&block&&!root_open&&!file_open);++block_flushes;
    return mode==BLOCK_FLUSH_FAIL?LK_DEVICE_ERROR:LK_SUCCESS;
}
static lk_status payload(lk_payload *p,const lk_payload_info *info,void *ctx)
{
    assert(!ctx&&info->block_size==512&&info->last_block==8191&&
           !memcmp(info->nonce,"0123456789abcdef0123456789abcdef",32));
    ++callback_count;
    if(mode==CALLBACK_FAIL)return LK_DEVICE_ERROR;
    if(mode==RESERVED||mode==EXECUTABLE||mode==TRAVERSAL||mode==TOO_BIG){
        const char *name=mode==RESERVED?"REPORT.TXT":mode==EXECUTABLE?"BAD.EFI":mode==TRAVERSAL?"../X.TXT":"RESULT.TXT";
        assert(labkvm_result_write(p,name,"abc",mode==TOO_BIG?8U*1024U*1024U+1:3)!=LK_SUCCESS);
        // Even ignored write errors must prevent a success marker.
        return LK_SUCCESS;
    }
    lk_status s=labkvm_result_write(p,"RESULT.TXT",mode==EMPTY_RESULT?NULL:"abc",mode==EMPTY_RESULT?0:3);
    if(mode==DUPLICATE){
        assert(s==LK_SUCCESS);
        assert(labkvm_result_write(p,"RESULT.TXT","abc",3)!=LK_SUCCESS);
        return LK_SUCCESS;
    }
    if(mode==WRITE_SHORT||mode==FLUSH_FAIL||mode==FILE_CLOSE_FAIL){assert(s!=LK_SUCCESS);return LK_SUCCESS;}
    return s;
}
static void run(enum scenario s)
{
    mode=s;root_open=file_open=callback_count=result_writes=report_writes=block_flushes=0;
    result_exists=false;report_exists=s==OLD_REPORT;
    loaded=(lk_loaded_image){.device=DEVICE};
    fs=(lk_fs){.OpenVolume=open_volume};
    root=(lk_file){.Open=open_file,.Close=close_file};
    file=(lk_file){.Read=read_file,.Write=write_file,.Close=close_file,.Flush=flush_file};
    media=(lk_block_media){.removable=1,.present=1,.block_size=512,.last_block=8191};
    block=(lk_block_io){.media=&media,.FlushBlocks=block_flush};
    usb=(lk_usb_io){.GetDevice=get_device,.GetInterface=get_interface,.GetEndpoint=get_endpoint,.GetString=get_string};
    bs=(lk_boot_services){.HandleProtocol=handle,.FreePool=free_pool};
    st=(lk_system_table){.boot=&bs};
    lk_status rc=labkvm_payload_run(IMAGE,&st,payload,NULL);
    bool ok=s==OK||s==EMPTY_RESULT;
    assert((rc==LK_SUCCESS)==ok&&!root_open&&!file_open);
    assert(callback_count==(s==WRONG_TARGET||s==OLD_REPORT?0:1));
    bool marker_written=ok||s==ROOT_CLOSE_FAIL||s==BLOCK_FLUSH_FAIL;
    assert(report_writes==(unsigned)marker_written);
    if(marker_written)assert(!memcmp(report,"LABKVM-PROBE/1\nnonce=0123456789abcdef0123456789abcdef\nstatus=ok\n",64));
    assert(block_flushes==(unsigned)(ok||s==BLOCK_FLUSH_FAIL));
    if(s==RESERVED||s==EXECUTABLE||s==TRAVERSAL||s==TOO_BIG)assert(!result_writes&&!result_exists);
}
int main(void)
{
    for(enum scenario s=OK;s<=EMPTY_RESULT;s++)run(s);
    puts("15 native payload protocol cases: PASS");return 0;
}
