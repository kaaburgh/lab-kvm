/* SIMULATOR ONLY: boot from a separate disposable OVMF disk, wait for the
 * one known emulated LabKVM MSC interface, then launch its RUN.EFI once.
 * Do not use on physical targets. No image mutation or alternate MSC path.
 * Unvalidated at runtime until an actual QEMU/OVMF experiment is performed. */
#include "target_identity.h"

#define LK_TIMEOUT LK_ERR(18)
#define LK_OUT_OF_RESOURCES LK_ERR(9)
#define BY_PROTOCOL 2
#define BOOT_SERVICES_DATA 4
#define MAX_DEVICE_PATH 4096
#define MAX_HANDLES 256
#define MAX_WAIT 600

/* UEFI boot services prefix extended only for the simulator launcher. */
typedef struct {
    lk_table_header header;
    lk_unused pre_alloc[5];
    lk_status (LK_EFIAPI *AllocatePool)(uint32_t,size_t,void **);
    lk_status (LK_EFIAPI *FreePool)(void *);
    lk_unused pre_handle[9];
    lk_status (LK_EFIAPI *HandleProtocol)(lk_handle,const lk_guid *,void **);
    lk_unused pre_load[5];
    lk_status (LK_EFIAPI *LoadImage)(uint8_t,lk_handle,void *,void *,size_t,lk_handle *);
    lk_status (LK_EFIAPI *StartImage)(lk_handle,size_t *,lk_char16 **);
    lk_unused pre_stall[4];
    lk_status (LK_EFIAPI *Stall)(size_t);
    lk_unused SetWatchdogTimer;
    lk_status (LK_EFIAPI *ConnectController)(lk_handle,lk_handle *,void *,uint8_t);
    lk_unused pre_locate[5];
    lk_status (LK_EFIAPI *LocateHandleBuffer)(uint32_t,const lk_guid *,void *,size_t *,lk_handle **);
} sim_bs;
_Static_assert(offsetof(sim_bs,AllocatePool)==64,"AllocatePool ABI");
_Static_assert(offsetof(sim_bs,HandleProtocol)==152,"HandleProtocol ABI");
_Static_assert(offsetof(sim_bs,LoadImage)==200 && offsetof(sim_bs,StartImage)==208,"image ABI");
_Static_assert(offsetof(sim_bs,Stall)==248 && offsetof(sim_bs,ConnectController)==264,"wait ABI");
_Static_assert(offsetof(sim_bs,LocateHandleBuffer)==312,"LocateHandleBuffer ABI");
static const lk_guid fs_guid={0x964e5b22,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
/* Require a real PE base relocation for arbitrary OVMF load addresses. */
static const lk_guid *volatile fs_ptr=&fs_guid;
static const lk_guid block_guid={0x964e5b21,0x6459,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const lk_guid path_guid={0x09576e91,0x6d3f,0x11d2,{0x8e,0x39,0x00,0xa0,0xc9,0x69,0x72,0x3b}};
static const uint8_t expected_serial[13]="240ac4000001";
static const lk_char16 run_name[]=L"\\RUN.EFI";
static const lk_char16 target_name[]=L"TARGET.TXT";

static bool exact_target(lk_fs *fs)
{
    lk_file *root=NULL,*f=NULL;
    if(fs->OpenVolume(fs,&root)!=LK_SUCCESS||!root)return false;
    lk_status s=root->Open(root,&f,target_name,1,0);
    bool ok=false;
    if(s==LK_SUCCESS&&f){
        uint8_t buf[14];size_t n=sizeof buf;
        s=f->Read(f,&n,buf);ok=s==LK_SUCCESS&&n==13&&buf[12]=='\n';
        if(ok)for(size_t i=0;i<12;i++)if(buf[i]!=expected_serial[i])ok=false;
        if(f->Close(f)!=LK_SUCCESS)ok=false;
    }
    if(root->Close(root)!=LK_SUCCESS)ok=false;
    return ok;
}

static bool writable_four_mib(sim_bs *bs,lk_handle h)
{
    lk_block_io *b=NULL;
    if(bs->HandleProtocol(h,&block_guid,(void **)&b)!=LK_SUCCESS||!b||!b->media)return false;
    lk_block_media *m=b->media;
    return m->removable&&m->present&&!m->logical_partition&&!m->read_only&&m->block_size==512&&m->last_block==8191;
}

/* Append a MEDIA_FILEPATH_DEVICE_PATH node to one existing handle path.
 * Reject multi-instance paths; never load by a bare name on another disk. */
static lk_text_out *debug_console;
static void trace_status(const lk_char16 *prefix,lk_status status) {
    lk_char16 num[19]; static const lk_char16 hexdigits[]=L"0123456789abcdef";
    for(unsigned i=0;i<16;i++) num[i]=hexdigits[(status>>(60-4*i))&15];
    num[16]=13;num[17]=10;num[18]=0;
    if(debug_console){debug_console->OutputString(debug_console,prefix);debug_console->OutputString(debug_console,num);}
}
static lk_status launch(sim_bs *bs,lk_handle parent,lk_handle h)
{
    uint8_t *base=NULL,*out=NULL;
    lk_status s=bs->HandleProtocol(h,&path_guid,(void **)&base);
    if(s!=LK_SUCCESS||!base)return LK_SECURITY_VIOLATION;
    size_t off=0;
    for(;;){
        if(off>MAX_DEVICE_PATH-4)return LK_COMPROMISED_DATA;
        uint16_t n=le16(base+off+2);
        if(n<4||n>MAX_DEVICE_PATH-off)return LK_COMPROMISED_DATA;
        if(base[off]==0x7f){
            if(base[off+1]!=0xff||n!=4)return LK_COMPROMISED_DATA;
            break;
        }
        off+=n;
    }
    const uint16_t node=4+sizeof run_name;
    size_t total=off+node+4;
    s=bs->AllocatePool(BOOT_SERVICES_DATA,total,(void **)&out);
    if(s!=LK_SUCCESS||!out)return LK_OUT_OF_RESOURCES;
    for(size_t i=0;i<off;i++)out[i]=base[i];
    out[off]=4;out[off+1]=4;out[off+2]=(uint8_t)node;out[off+3]=(uint8_t)(node>>8);
    for(size_t i=0;i<sizeof run_name/sizeof run_name[0];i++){
        uint16_t c=run_name[i];out[off+4+2*i]=(uint8_t)c;out[off+5+2*i]=(uint8_t)(c>>8);
    }
    out[off+node]=0x7f;out[off+node+1]=0xff;out[off+node+2]=4;out[off+node+3]=0;
    lk_handle child=NULL;
    s=bs->LoadImage(0,parent,out,NULL,0,&child);
    trace_status(L"LoadImage status: ",s);
    lk_status freed=bs->FreePool(out);
    if(s!=LK_SUCCESS||!child)return s!=LK_SUCCESS?s:LK_DEVICE_ERROR;
    if(freed!=LK_SUCCESS)return freed;
    s=bs->StartImage(child,NULL,NULL);
    trace_status(L"StartImage status: ",s);return s;
}

lk_status LK_EFIAPI efi_main(lk_handle image,lk_system_table *st)
{
    sim_bs *bs=(sim_bs *)st->boot;debug_console=st->console_out;
    st->console_out->OutputString(st->console_out,L"LabKVM simulator bootstrap: waiting for exact USB target\r\n");
    for(unsigned attempt=0;attempt<MAX_WAIT;attempt++){
        size_t count=0;lk_handle *handles=NULL;lk_handle match=NULL;
        lk_status s=bs->LocateHandleBuffer(BY_PROTOCOL,&usb_guid,NULL,&count,&handles);
        if(s==LK_SUCCESS&&handles){
            if(count>MAX_HANDLES){bs->FreePool(handles);return LK_SECURITY_VIOLATION;}
            for(size_t i=0;i<count;i++){
                lk_usb_io *u=NULL;
                if(bs->HandleProtocol(handles[i],&usb_guid,(void **)&u)!=LK_SUCCESS||!u)continue;
                if(!is_labkvm((lk_boot_services *)bs,u,expected_serial))continue;
                if(match){bs->FreePool(handles);return LK_SECURITY_VIOLATION;}
                match=handles[i];
            }
            if(bs->FreePool(handles)!=LK_SUCCESS)return LK_DEVICE_ERROR;
        }else if(s!=LK_NOT_FOUND)return s;
        if(match){
            lk_fs *fs=NULL;
            /* Only connect the one verified MSC interface. No global reset. */
            if(bs->HandleProtocol(match,fs_ptr,(void **)&fs)!=LK_SUCCESS||!fs){
                (void)bs->ConnectController(match,NULL,NULL,1);
                fs=NULL;
                (void)bs->HandleProtocol(match,fs_ptr,(void **)&fs);
            }
            if(fs&&writable_four_mib(bs,match)&&exact_target(fs)){
                st->console_out->OutputString(st->console_out,L"Launching verified LabKVM RUN.EFI once\r\n");
                return launch(bs,image,match);
            }
        }
        if(bs->Stall(1000000)!=LK_SUCCESS)return LK_DEVICE_ERROR;
    }
    return LK_TIMEOUT;
}
