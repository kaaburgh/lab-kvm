#include "payload.h"
#include "target_identity.h"

#define W(s) ((const lk_char16 *)L##s)
#define FILE_READ UINT64_C(1)
#define FILE_WRITE UINT64_C(2)
#define FILE_CREATE UINT64_C(0x8000000000000000)
#define MAX_RESULT (8U*1024U*1024U)
#define MAX_TOTAL (32U*1024U*1024U)
static const lk_guid loaded_guid={0x5b1b31a1,0x9562,0x11d2,{0x8e,0x3f,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid fs_guid={0x964e5b22,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid block_guid={0x964e5b21,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid *volatile loaded_ptr=&loaded_guid; // PE base relocation

struct lk_payload {
    lk_file *root;
    size_t bytes;
    unsigned count;
    bool failed;
};

static lk_status get(lk_boot_services *bs,lk_handle h,const lk_guid *g,void **p)
{
    *p=NULL;
    lk_status s=bs->HandleProtocol(h,g,p);
    return s==LK_SUCCESS&&!*p?LK_DEVICE_ERROR:s;
}

static lk_status close_status(lk_file *f,lk_status s)
{
    lk_status c=f->Close(f);
    return s==LK_SUCCESS?c:s;
}
static bool lower_hex(const uint8_t *s,size_t n)
{
    for(size_t i=0;i<n;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return false;
    return true;
}
static lk_status read_exact(lk_file *root,const lk_char16 *name,uint8_t *data,size_t n)
{
    lk_file *f=NULL;
    lk_status s=root->Open(root,&f,name,FILE_READ,0);
    if(s!=LK_SUCCESS)return s;
    if(!f)return LK_DEVICE_ERROR;
    size_t got=n+1;
    s=f->Read(f,&got,data);
    s=close_status(f,s);
    return s==LK_SUCCESS&&got!=n?LK_COMPROMISED_DATA:s;
}
static lk_status absent(lk_file *root,const lk_char16 *name)
{
    lk_file *f=NULL;
    lk_status s=root->Open(root,&f,name,FILE_READ,0);
    if(s==LK_NOT_FOUND)return LK_SUCCESS;
    if(s!=LK_SUCCESS)return s;
    if(f)(void)f->Close(f);
    return LK_ACCESS_DENIED;
}
static lk_status write_new(lk_file *root,const lk_char16 *name,const void *data,size_t n)
{
    lk_status s=absent(root,name);
    if(s!=LK_SUCCESS)return s;
    lk_file *f=NULL;
    s=root->Open(root,&f,name,FILE_READ|FILE_WRITE|FILE_CREATE,0);
    if(s!=LK_SUCCESS)return s;
    if(!f)return LK_DEVICE_ERROR;
    if(n){
        size_t got=n;
        s=f->Write(f,&got,data);
        if(s==LK_SUCCESS&&got!=n)s=LK_DEVICE_ERROR;
    }
    if(s==LK_SUCCESS)s=f->Flush(f);
    return close_status(f,s);
}
static bool eq(const char *a,const char *b)
{
    while(*a&&*b)if(*a++!=*b++)return false;
    return *a==*b;
}
static bool alpha_num(char c)
{
    return (c>='A'&&c<='Z')||(c>='0'&&c<='9');
}
static bool result_name(const char *name,lk_char16 out[13])
{
    if(!name||!alpha_num(name[0]))return false;
    size_t n=0,dot=0;
    for(;n<13&&name[n];n++){
        char c=name[n];
        if(c=='.'){if(dot||n>8||!n)return false;dot=n;}
        else if(!alpha_num(c)&&!(dot==0&&(c=='_'||c=='-')))return false;
    }
    if(n>12||!dot||n-dot<2||n-dot>4)return false;
    if(eq(name+dot+1,"EFI")||eq(name+dot+1,"NSH")||
       eq(name,"REPORT.TXT")||eq(name,"NONCE.TXT")||eq(name,"TARGET.TXT")||eq(name,"SESSION.TXT"))
        return false;
    for(size_t i=0;i<=n;i++)out[i]=(uint8_t)name[i];
    return true;
}

lk_status labkvm_result_write(lk_payload *p,const char *name,const void *data,size_t n)
{
    lk_char16 wide[13];
    if(!p||!p->root||p->failed)return LK_ACCESS_DENIED;
    if(!result_name(name,wide)||n>MAX_RESULT||n>MAX_TOTAL-p->bytes||p->count>=16||(!data&&n)){
        p->failed=true;return LK_ACCESS_DENIED;
    }
    lk_status s=write_new(p->root,wide,data,n);
    if(s!=LK_SUCCESS){p->failed=true;return s;}
    p->bytes+=n;p->count++;
    return LK_SUCCESS;
}

static bool geometry(lk_block_media *m)
{
    return m&&m->removable&&m->present&&!m->logical_partition&&!m->read_only&&m->block_size==512&&
        (m->last_block==8191||m->last_block==16383||m->last_block==32767||
         m->last_block==65535||m->last_block==131071);
}

lk_status labkvm_payload_run(lk_handle image,lk_system_table *st,lk_payload_fn fn,void *context)
{
    if(!st||!st->boot||!fn)return LK_SECURITY_VIOLATION;
    lk_boot_services *bs=st->boot;
    lk_loaded_image *li=NULL;
    lk_usb_io *u=NULL;
    lk_block_io *block=NULL;
    lk_fs *fs=NULL;
    lk_status s=get(bs,image,loaded_ptr,(void **)&li);
    if(s!=LK_SUCCESS)return s;
    lk_handle h=li->device;
    if(!h)return LK_SECURITY_VIOLATION;
    s=get(bs,h,&usb_guid,(void **)&u);if(s!=LK_SUCCESS)return s;
    s=get(bs,h,&block_guid,(void **)&block);if(s!=LK_SUCCESS)return s;
    if(!geometry(block->media))return LK_SECURITY_VIOLATION;
    s=get(bs,h,&fs_guid,(void **)&fs);if(s!=LK_SUCCESS)return s;
    lk_file *root=NULL;
    s=fs->OpenVolume(fs,&root);
    if(s!=LK_SUCCESS)return s;
    if(!root)return LK_DEVICE_ERROR;
    uint8_t nonce[34],target[14],serial[13];
    s=read_exact(root,W("NONCE.TXT"),nonce,33);
    if(s==LK_SUCCESS&&(!lower_hex(nonce,32)||nonce[32]!='\n'))s=LK_COMPROMISED_DATA;
    if(s==LK_SUCCESS)s=read_exact(root,W("TARGET.TXT"),target,13);
    if(s==LK_SUCCESS&&(!lower_hex(target,12)||target[12]!='\n'))s=LK_COMPROMISED_DATA;
    if(s==LK_SUCCESS){
        for(size_t i=0;i<12;i++)serial[i]=target[i];
        serial[12]=0;
        if(!is_labkvm(bs,u,serial))s=LK_SECURITY_VIOLATION;
    }
    if(s==LK_SUCCESS)s=absent(root,W("REPORT.TXT"));
    if(s==LK_SUCCESS){
        lk_payload_info info;
        for(size_t i=0;i<32;i++)info.nonce[i]=nonce[i];
        info.uefi_revision=st->header.revision;
        info.firmware_revision=st->firmware_revision;
        info.block_size=block->media->block_size;
        info.last_block=block->media->last_block;
        lk_payload p={.root=root,.bytes=0,.count=0,.failed=false};
        s=fn(&p,&info,context);
        if(s==LK_SUCCESS&&p.failed)s=LK_DEVICE_ERROR;
    }
    if(s==LK_SUCCESS){
        static const char prefix[]="LABKVM-PROBE/1\nnonce=";
        static const char suffix[]="\nstatus=ok\n";
        uint8_t report[64];
        size_t pos=0;
        for(size_t i=0;i<sizeof(prefix)-1;i++)report[pos++]=(uint8_t)prefix[i];
        for(size_t i=0;i<32;i++)report[pos++]=nonce[i];
        for(size_t i=0;i<sizeof(suffix)-1;i++)report[pos++]=(uint8_t)suffix[i];
        s=write_new(root,W("REPORT.TXT"),report,pos);
    }
    s=close_status(root,s);
    if(s==LK_SUCCESS)s=block->FlushBlocks(block);
    return s;
}
