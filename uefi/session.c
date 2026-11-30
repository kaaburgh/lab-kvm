/* Explicit resident LabKVM runner. No global scanning, firmware reset,
 * automatic replay or raw internal disk access. Trust the selected
 * authenticated controller and its staged EFI payloads. */
#include <efi.h>
#include <efilib.h>
#include "target_identity.h"

#define MAX_STEPS 20
#define LEGACY_WAIT_ATTEMPTS 120
#define MIN_WAIT_ATTEMPTS 10
#define MAX_WAIT_ATTEMPTS 1800

typedef struct {
    UINT8 id[32],serial[13],nonce[32];
    UINTN step,count,wait_attempts;
} marker;

static BOOLEAN hex(const UINT8 *s,UINTN n)
{
    for(UINTN i=0;i<n;i++)if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f')))return FALSE;
    return TRUE;
}

static EFI_STATUS read_exact(EFI_FILE_HANDLE root,CHAR16 *name,UINT8 *buf,UINTN size)
{
    EFI_FILE_HANDLE file=NULL;
    EFI_STATUS s=uefi_call_wrapper(root->Open,5,root,&file,name,EFI_FILE_MODE_READ,0);
    if(EFI_ERROR(s))return s;
    if(!file)return EFI_DEVICE_ERROR;
    UINTN n=size+1;
    s=uefi_call_wrapper(file->Read,3,file,&n,buf);
    EFI_STATUS c=uefi_call_wrapper(file->Close,1,file);
    if(EFI_ERROR(s))return s;
    if(EFI_ERROR(c))return c;
    return n==size?EFI_SUCCESS:EFI_COMPROMISED_DATA;
}

static EFI_STATUS read_manifest(EFI_FILE_HANDLE root,marker *m)
{
    EFI_FILE_HANDLE file=NULL;
    UINT8 data[75];
    UINTN n=sizeof data;
    EFI_STATUS s=uefi_call_wrapper(root->Open,5,root,&file,L"SESSION.TXT",EFI_FILE_MODE_READ,0);
    if(EFI_ERROR(s))return s;
    if(!file)return EFI_DEVICE_ERROR;
    s=uefi_call_wrapper(file->Read,3,file,&n,data);
    EFI_STATUS c=uefi_call_wrapper(file->Close,1,file);
    if(EFI_ERROR(s))return s;
    if(EFI_ERROR(c))return c;
    static const char prefix1[]="LABKVM-SESSION/1\nid=";
    static const char prefix2[]="LABKVM-SESSION/2\nid=";
    BOOLEAN legacy=n==64&&!CompareMem(data,(VOID *)prefix1,sizeof(prefix1)-1);
    BOOLEAN extended=n==74&&!CompareMem(data,(VOID *)prefix2,sizeof(prefix2)-1);
    if((!legacy&&!extended)||!hex(data+20,32)||
       CompareMem(data+52,(VOID *)"\nstep=",6)||data[60]!='/'||data[63]!='\n')
        return EFI_COMPROMISED_DATA;
    for(UINTN i=58;i<=62;i++)if(i!=60&&(data[i]<'0'||data[i]>'9'))return EFI_COMPROMISED_DATA;
    m->step=(data[58]-'0')*10+data[59]-'0';
    m->count=(data[61]-'0')*10+data[62]-'0';
    if(m->step<1||m->step>m->count||m->count>MAX_STEPS)return EFI_COMPROMISED_DATA;
    m->wait_attempts=LEGACY_WAIT_ATTEMPTS;
    if(extended){
        if(CompareMem(data+64,(VOID *)"wait=",5)||data[73]!='\n')return EFI_COMPROMISED_DATA;
        UINTN attempts=0;
        for(UINTN i=69;i<73;i++){
            if(data[i]<'0'||data[i]>'9')return EFI_COMPROMISED_DATA;
            attempts=attempts*10+data[i]-'0';
        }
        if(attempts<MIN_WAIT_ATTEMPTS||attempts>MAX_WAIT_ATTEMPTS)return EFI_COMPROMISED_DATA;
        m->wait_attempts=attempts;
    }
    CopyMem(m->id,data+20,32);
    return EFI_SUCCESS;
}

static EFI_STATUS read_marker(EFI_HANDLE target,marker *m)
{
    EFI_FILE_IO_INTERFACE *fs=NULL;
    EFI_FILE_HANDLE root=NULL,old=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,target,&FileSystemProtocol,(VOID **)&fs);
    if(EFI_ERROR(s))return s;
    if(!fs)return EFI_DEVICE_ERROR;
    s=uefi_call_wrapper(fs->OpenVolume,2,fs,&root);
    if(EFI_ERROR(s))return s;
    if(!root)return EFI_DEVICE_ERROR;
    UINT8 serial[14],nonce[34];
    s=read_manifest(root,m);
    if(EFI_ERROR(s))goto done;
    s=read_exact(root,L"TARGET.TXT",serial,13);
    if(EFI_ERROR(s))goto done;
    if(!hex(serial,12)||serial[12]!='\n'){s=EFI_COMPROMISED_DATA;goto done;}
    CopyMem(m->serial,serial,12);m->serial[12]=0;
    s=read_exact(root,L"NONCE.TXT",nonce,33);
    if(EFI_ERROR(s))goto done;
    if(!hex(nonce,32)||nonce[32]!='\n'){s=EFI_COMPROMISED_DATA;goto done;}
    CopyMem(m->nonce,nonce,32);
    s=uefi_call_wrapper(root->Open,5,root,&old,L"REPORT.TXT",EFI_FILE_MODE_READ,0);
    if(!EFI_ERROR(s)){
        if(old)uefi_call_wrapper(old->Close,1,old);
        s=EFI_ACCESS_DENIED;
    }else if(s==EFI_NOT_FOUND)s=EFI_SUCCESS;
done:
    {
        EFI_STATUS c=uefi_call_wrapper(root->Close,1,root);
        if(!EFI_ERROR(s)&&EFI_ERROR(c))s=c;
    }
    return s;
}

static BOOLEAN identity(EFI_HANDLE target,const UINT8 serial[13])
{
    lk_usb_io *u=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,target,(EFI_GUID *)&usb_guid,(VOID **)&u);
    return !EFI_ERROR(s)&&u&&is_labkvm((lk_boot_services *)BS,u,serial);
}

static BOOLEAN writable_volume(EFI_HANDLE target)
{
    EFI_BLOCK_IO *b=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,target,&BlockIoProtocol,(VOID **)&b);
    if(EFI_ERROR(s)||!b||!b->Media)return FALSE;
    EFI_BLOCK_IO_MEDIA *m=b->Media;
    UINT64 last=m->LastBlock;
    return m->RemovableMedia&&m->MediaPresent&&!m->LogicalPartition&&!m->ReadOnly&&m->BlockSize==512&&
        (last==8191||last==16383||last==32767||last==65535||last==131071);
}

static EFI_STATUS child(EFI_HANDLE parent,EFI_HANDLE target,CHAR16 *name)
{
    EFI_DEVICE_PATH *path=FileDevicePath(target,name);
    if(!path)return EFI_OUT_OF_RESOURCES;
    EFI_HANDLE app=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->LoadImage,6,FALSE,parent,path,NULL,0,&app);
    FreePool(path);
    if(EFI_ERROR(s))return s;
    return uefi_call_wrapper(BS->StartImage,3,app,NULL,NULL);
}

static EFI_STATUS next_volume(EFI_HANDLE target,const UINT8 serial[13],UINTN attempts)
{
    for(UINTN i=0;i<attempts;i++){
        /* Bounds are attempts plus stall, not a hard wall-time guarantee:
         * synchronous UEFI driver operations may take longer. */
        uefi_call_wrapper(BS->Stall,1,1000000);
        if(!identity(target,serial))return EFI_SECURITY_VIOLATION;
        (void)uefi_call_wrapper(BS->ConnectController,4,target,NULL,NULL,TRUE);
        VOID *fs=NULL;
        EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,target,&FileSystemProtocol,&fs);
        if(!EFI_ERROR(s)&&fs)return EFI_SUCCESS;
        if(s!=EFI_NOT_FOUND&&s!=EFI_UNSUPPORTED)return EFI_DEVICE_ERROR;
        /* Only the same verified MSC interface; never disconnect siblings. */
        s=uefi_call_wrapper(BS->DisconnectController,3,target,NULL,NULL);
        if(EFI_ERROR(s)&&s!=EFI_NOT_FOUND&&s!=EFI_UNSUPPORTED)return s;
    }
    return EFI_TIMEOUT;
}

static EFI_STATUS run(EFI_HANDLE image)
{
    EFI_LOADED_IMAGE *loaded=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,image,&LoadedImageProtocol,(VOID **)&loaded);
    if(EFI_ERROR(s)||!loaded||!loaded->DeviceHandle)return EFI_SECURITY_VIOLATION;
    EFI_HANDLE target=loaded->DeviceHandle;
    marker initial,current;
    UINT8 seen[MAX_STEPS][32];
    s=read_marker(target,&initial);
    if(EFI_ERROR(s))return s;
    if(initial.step!=1||!identity(target,initial.serial)||!writable_volume(target))return EFI_SECURITY_VIOLATION;
    for(UINTN step=1;step<=initial.count;step++){
        if(step==1)current=initial;
        else {
            s=next_volume(target,initial.serial,initial.wait_attempts);
            if(EFI_ERROR(s))return s;
            s=read_marker(target,&current);
            if(EFI_ERROR(s))return s;
        }
        if(current.step!=step||current.count!=initial.count||current.wait_attempts!=initial.wait_attempts||
           CompareMem(current.id,initial.id,32)||CompareMem(current.serial,initial.serial,13)||
           !identity(target,initial.serial)||!writable_volume(target))return EFI_SECURITY_VIOLATION;
        for(UINTN i=0;i<step-1;i++)if(!CompareMem(seen[i],current.nonce,32))return EFI_SECURITY_VIOLATION;
        CopyMem(seen[step-1],current.nonce,32);
        Print(L"LabKVM step %d/%d\r\n",step,initial.count);
        s=child(image,target,L"\\PROBE.EFI");
        if(EFI_ERROR(s))return s;
        s=child(image,target,L"\\EJECT.EFI");
        if(EFI_ERROR(s))return s;
        VOID *fs=NULL;
        s=uefi_call_wrapper(BS->HandleProtocol,3,target,&FileSystemProtocol,&fs);
        if(s!=EFI_NOT_FOUND&&s!=EFI_UNSUPPORTED)return EFI_ACCESS_DENIED;
    }
    return EFI_SUCCESS;
}

EFI_STATUS efi_main(EFI_HANDLE image,EFI_SYSTEM_TABLE *st)
{
    InitializeLib(image,st);
    EFI_STATUS s=run(image);
    Print(L"LabKVM session finished: %r. No automatic replay.\r\n",s);
#ifdef LABKVM_SESSION_SIM
    UINT32 code=EFI_ERROR(s)?0x11:0x10;
    __asm__ volatile ("outl %0,%w1" : : "a"(code), "Nd"((UINT16)0xf4));
    for(;;)__asm__ volatile("hlt");
#endif
    return s;
}
