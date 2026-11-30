/* Explicit, narrowly scoped UEFI handoff for a LabKVM superfloppy.
 * No discovery, raw writes, resets, reconnection, or automatic retry. */
#include "efi_abi.h"
#include <stdbool.h>

#define W(s) ((const lk_char16 *)L##s)
static bool supported_last_block(uint64_t n)
{
    return n==8191||n==16383||n==32767||n==65535||n==131071;
}
#ifdef LABKVM_QEMU_EJECT_TEST
/* Compile-time simulator-only identity. Never included in hardware artifact. */
#define TARGET_VENDOR 0x46f4
#define TARGET_PRODUCT_ID 0x0001
#define TARGET_PRODUCT "QEMU USB HARDDRIVE"
#define TARGET_INTERFACE 0
#define EP_OUT 0x02
#define EP_IN 0x81
static bool packet_ok(uint16_t n){return n==64||n==512||n==1024;}
#else
#define TARGET_VENDOR 0x303a
#define TARGET_PRODUCT_ID 0x400a
#define TARGET_PRODUCT "LabKVM composite"
#define TARGET_INTERFACE 2
#define EP_OUT 0x03
#define EP_IN 0x83
static bool packet_ok(uint16_t n){return n==64;}
#endif
static const lk_guid loaded_guid={0x5b1b31a1,0x9562,0x11d2,{0x8e,0x3f,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid fs_guid={0x964e5b22,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid block_guid={0x964e5b21,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid usb_guid={0x2b2f68d6,0x0cd2,0x44cf,{0x8e,0x8b,0xbb,0xa2,0x0b,0x1b,0x5b,0x75}};
/* Force a real PE base relocation; the image must load at arbitrary addresses. */
static const lk_guid *volatile loaded_guid_ptr=&loaded_guid;

static bool bytes_eq(const void *a,const void *b,size_t n)
{
    const uint8_t *x=a,*y=b;
    for(size_t i=0;i<n;++i)if(x[i]!=y[i])return false;
    return true;
}
static bool lower_hex(const uint8_t *s,size_t n)
{
    for(size_t i=0;i<n;++i)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return false;
    return true;
}
static uint16_t le16(const uint8_t *p){return (uint16_t)(p[0]|(uint16_t)p[1]<<8);}
static uint32_t le32(const uint8_t *p){return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;}
static void put32(uint8_t *p,uint32_t v){for(unsigned i=0;i<4;i++)p[i]=(uint8_t)(v>>(i*8));}
static lk_status get(lk_boot_services *bs,lk_handle h,const lk_guid *g,void **p)
{
    *p=NULL;lk_status s=bs->HandleProtocol(h,g,p);
    return s==LK_SUCCESS&&!*p?LK_DEVICE_ERROR:s;
}

/* Read one more byte than expected to reject trailing bytes and short reads.
 * All call sites supply n+1 byte buffers. Close failures stop handoff. */
static lk_status read_exact(lk_file *root,const lk_char16 *name,uint8_t *buf,size_t n)
{
    lk_file *f=NULL;
    lk_status s=root->Open(root,&f,name,1,0);
    if(s!=LK_SUCCESS)return s;
    if(!f)return LK_DEVICE_ERROR;
    size_t got=n+1;
    s=f->Read(f,&got,buf);
    lk_status c=f->Close(f);
    if(s!=LK_SUCCESS)return s;
    if(c!=LK_SUCCESS)return c;
    return got==n?LK_SUCCESS:LK_COMPROMISED_DATA;
}

static lk_status validate_report(lk_fs *fs,uint8_t serial[13])
{
    lk_file *root=NULL;
    lk_status s=fs->OpenVolume(fs,&root);
    if(s!=LK_SUCCESS)return s;
    if(!root)return LK_DEVICE_ERROR;
    uint8_t nonce[34],target[14],report[65];
    static const char prefix[]="LABKVM-PROBE/1\nnonce=";
    static const char suffix[]="\nstatus=ok\n";
    _Static_assert(sizeof(prefix)-1+32+sizeof(suffix)-1==64,"report length");
    s=read_exact(root,W("NONCE.TXT"),nonce,33);
    if(s==LK_SUCCESS&&(!lower_hex(nonce,32)||nonce[32]!='\n'))s=LK_COMPROMISED_DATA;
    if(s==LK_SUCCESS)s=read_exact(root,W("TARGET.TXT"),target,13);
    if(s==LK_SUCCESS&&(!lower_hex(target,12)||target[12]!='\n'))s=LK_COMPROMISED_DATA;
    if(s==LK_SUCCESS)s=read_exact(root,W("REPORT.TXT"),report,64);
    if(s==LK_SUCCESS&&(!bytes_eq(report,prefix,sizeof(prefix)-1)||
       !bytes_eq(report+sizeof(prefix)-1,nonce,32)||
       !bytes_eq(report+sizeof(prefix)-1+32,suffix,sizeof(suffix)-1)))s=LK_COMPROMISED_DATA;
    lk_status c=root->Close(root);
    if(s==LK_SUCCESS&&c!=LK_SUCCESS)s=c;
    if(s==LK_SUCCESS){for(size_t i=0;i<12;i++)serial[i]=target[i];serial[12]=0;}
    return s;
}

static bool string_eq(lk_boot_services *bs,lk_usb_io *u,uint8_t idx,const uint8_t *expected,size_t n)
{
    if(!idx)return false;
    lk_char16 *s=NULL;
    lk_status rc=u->GetString(u,0x0409,idx,&s);
    if(rc!=LK_SUCCESS||!s)return false;
    bool ok=true;
    for(size_t i=0;i<n;i++)if(s[i]!=expected[i]){ok=false;break;}
    if(ok&&s[n])ok=false;
    if(bs->FreePool(s)!=LK_SUCCESS)ok=false;
    return ok;
}

static bool is_labkvm(lk_boot_services *bs,lk_usb_io *u,const uint8_t serial[13])
{
    uint8_t d[18],i[9],e[7];
    static const uint8_t product[]=TARGET_PRODUCT;
    if(u->GetDevice(u,d)!=LK_SUCCESS||d[0]!=18||d[1]!=1||
       le16(d+8)!=TARGET_VENDOR||le16(d+10)!=TARGET_PRODUCT_ID||d[17]!=1)return false;
    if(u->GetInterface(u,i)!=LK_SUCCESS||i[0]!=9||i[1]!=4||
       i[2]!=TARGET_INTERFACE||i[3]!=0||i[4]!=2||i[5]!=8||i[6]!=6||i[7]!=0x50)return false;
    unsigned endpoints=0;
    for(uint8_t j=0;j<2;j++){
        if(u->GetEndpoint(u,j,e)!=LK_SUCCESS||e[0]!=7||e[1]!=5||
           (e[3]&3)!=2||!packet_ok(le16(e+4)))return false;
        if(e[2]==EP_OUT)endpoints|=1;else if(e[2]==EP_IN)endpoints|=2;else return false;
    }
    return endpoints==3&&string_eq(bs,u,d[15],product,sizeof(product)-1)&&
           string_eq(bs,u,d[16],serial,12);
}

/* Only zero-data commands, fixed LUN0 and known endpoints. No reset, clear
 * halt, retry, or fallback on ambiguous status. */
static lk_status bot(lk_usb_io *u,const uint8_t *cdb,uint8_t cdb_len,uint32_t tag)
{
    uint8_t cbw[31],csw[13];
    for(size_t i=0;i<sizeof cbw;i++)cbw[i]=0;
    put32(cbw,UINT32_C(0x43425355));put32(cbw+4,tag);cbw[14]=cdb_len;
    for(uint8_t i=0;i<cdb_len;i++)cbw[15+i]=cdb[i];
    size_t n=sizeof cbw;uint32_t usb_status=0;
    lk_status s=u->Bulk(u,EP_OUT,cbw,&n,5000,&usb_status);
    if(s!=LK_SUCCESS)return s;
    if(usb_status||n!=sizeof cbw)return LK_DEVICE_ERROR;
    n=sizeof csw;usb_status=0;
    s=u->Bulk(u,EP_IN,csw,&n,30000,&usb_status);
    if(s!=LK_SUCCESS)return s;
    if(usb_status||n!=sizeof csw||le32(csw)!=UINT32_C(0x53425355)||
       le32(csw+4)!=tag||le32(csw+8)!=0||csw[12]!=0)return LK_DEVICE_ERROR;
    return LK_SUCCESS;
}

static bool absent(lk_boot_services *bs,lk_handle h,const lk_guid *g)
{
    void *p=NULL;lk_status s=bs->HandleProtocol(h,g,&p);
    return s==LK_UNSUPPORTED||s==LK_NOT_FOUND;
}

static lk_status handoff(lk_handle image,lk_system_table *st)
{
    lk_boot_services *bs=st->boot;
    lk_loaded_image *li=NULL;lk_fs *fs=NULL;lk_block_io *block=NULL;lk_usb_io *usb=NULL;
    lk_status s=get(bs,image,loaded_guid_ptr,(void **)&li);
    if(s!=LK_SUCCESS)return s;
    lk_handle h=li->device;
    if(!h)return LK_SECURITY_VIOLATION;
    /* Require USB I/O on this exact handle, never walk up to an arbitrary
     * parent or scan other disks. Partitioned images are not supported. */
    s=get(bs,h,&usb_guid,(void **)&usb);if(s!=LK_SUCCESS)return s;
    s=get(bs,h,&block_guid,(void **)&block);if(s!=LK_SUCCESS)return s;
    if(!block->media||!block->media->removable||!block->media->present||
       block->media->logical_partition||block->media->read_only||
       block->media->block_size!=512||!supported_last_block(block->media->last_block))
        return LK_SECURITY_VIOLATION;
    s=get(bs,h,&fs_guid,(void **)&fs);if(s!=LK_SUCCESS)return s;
    uint8_t serial[13];
    s=validate_report(fs,serial);if(s!=LK_SUCCESS)return s;
    if(!is_labkvm(bs,usb,serial))return LK_SECURITY_VIOLATION;
    s=block->FlushBlocks(block);if(s!=LK_SUCCESS)return s;
    /* The helper is already loaded in RAM. Stop only the verified MSC
     * interface's drivers, and refuse if either upper protocol still exists. */
    s=bs->DisconnectController(h,NULL,NULL);if(s!=LK_SUCCESS)return s;
    if(!absent(bs,h,&block_guid)||!absent(bs,h,&fs_guid))return LK_ACCESS_DENIED;
    usb=NULL;
    s=bs->OpenProtocol(h,&usb_guid,(void **)&usb,image,NULL,LK_EXCLUSIVE);
    if(s!=LK_SUCCESS)return s;
    if(!usb||!absent(bs,h,&block_guid)||!absent(bs,h,&fs_guid)||!is_labkvm(bs,usb,serial))
        s=LK_SECURITY_VIOLATION;
    else {
        static const uint8_t sync[10]={0x35};
        static const uint8_t eject[6]={0x1b,0,0,0,2,0};
        s=bot(usb,sync,sizeof sync,UINT32_C(0x4c4b0001));
        if(s==LK_SUCCESS)s=bot(usb,eject,sizeof eject,UINT32_C(0x4c4b0002));
    }
    lk_status c=bs->CloseProtocol(h,&usb_guid,image,NULL);
    if(s==LK_SUCCESS&&c!=LK_SUCCESS)s=c;
    if(st->console_out)st->console_out->OutputString(st->console_out,
        s==LK_SUCCESS?W("LabKVM eject sent; verify returned generation on controller.\r\n"):
                      W("LabKVM eject uncertain or failed; do not retry.\r\n"));
    /* Do not reconnect here. The next image is staged by the controller. */
    return s;
}

lk_status LK_EFIAPI efi_main(lk_handle image,lk_system_table *st)
{
    lk_status s=handoff(image,st);
#if defined(LABKVM_QEMU_EJECT_TEST) && !defined(LABKVM_QEMU_EJECT_RETURN)
    /* QEMU isa-debug-exit, only in the non-distributed simulator binary. */
    uint32_t result=s==LK_SUCCESS?0x10:0x11;
    __asm__ volatile ("outl %0,%w1" : : "a"(result), "Nd"((uint16_t)0xf4));
    for(;;)__asm__ volatile("hlt");
#endif
    return s;
}
