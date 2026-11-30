/* Simulator-only resident EFI application. Never distribute for hardware.
 * Only the original disposable USB handle can be reconnected. */
#include <efi.h>
#include <efilib.h>

static void finish(UINT32 code)
{
    __asm__ volatile ("outl %0,%w1" : : "a"(code), "Nd"((UINT16)0xf4));
    for(;;)__asm__ volatile("hlt");
}

static EFI_STATUS child(EFI_HANDLE parent,EFI_HANDLE volume,CHAR16 *name)
{
    EFI_DEVICE_PATH *path=FileDevicePath(volume,name);
    if(!path)return EFI_OUT_OF_RESOURCES;
    EFI_HANDLE app=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->LoadImage,6,FALSE,parent,path,NULL,0,&app);
    FreePool(path);
    if(EFI_ERROR(s))return s;
    /* StartImage handles unloading an EFI application after it exits. */
    return uefi_call_wrapper(BS->StartImage,3,app,NULL,NULL);
}

static BOOLEAN nonce_matches(EFI_HANDLE volume,CHAR8 last)
{
    EFI_FILE_IO_INTERFACE *fs=NULL;
    EFI_FILE_HANDLE root=NULL,file=NULL;
    UINT8 data[34];
    UINTN n=sizeof data;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,volume,&FileSystemProtocol,(VOID **)&fs);
    if(EFI_ERROR(s)||!fs)return FALSE;
    s=uefi_call_wrapper(fs->OpenVolume,2,fs,&root);
    if(EFI_ERROR(s)||!root)return FALSE;
    s=uefi_call_wrapper(root->Open,5,root,&file,L"NONCE.TXT",EFI_FILE_MODE_READ,0);
    if(!EFI_ERROR(s)&&file){
        s=uefi_call_wrapper(file->Read,3,file,&n,data);
        EFI_STATUS c=uefi_call_wrapper(file->Close,1,file);
        if(EFI_ERROR(c))s=c;
    }
    else if(!EFI_ERROR(s))s=EFI_DEVICE_ERROR;
    EFI_STATUS c=uefi_call_wrapper(root->Close,1,root);
    if(EFI_ERROR(s)||EFI_ERROR(c)||n!=33||data[31]!=(UINT8)last||data[32]!='\n')return FALSE;
    for(UINTN i=0;i<31;i++)if(data[i]!='0')return FALSE;
    return TRUE;
}

EFI_STATUS efi_main(EFI_HANDLE image,EFI_SYSTEM_TABLE *st)
{
    InitializeLib(image,st);
    EFI_LOADED_IMAGE *loaded=NULL;
    EFI_STATUS s=uefi_call_wrapper(BS->HandleProtocol,3,image,&LoadedImageProtocol,(VOID **)&loaded);
    if(EFI_ERROR(s)||!loaded||!loaded->DeviceHandle)finish(0x20);
    EFI_HANDLE target=loaded->DeviceHandle;
    for(UINTN i=0;i<2;i++){
        if(i){
            /* The previous child has already returned from eject; the
             * controller inserts the new image on the QMP tray event.
             * Bounded reconnection attempts are safe in this disposable VM.
             * Never execute a payload until the exact fresh nonce is visible. */
            BOOLEAN ready=FALSE;
            for(UINTN attempt=0;attempt<30;attempt++){
                uefi_call_wrapper(BS->Stall,1,250000);
                (void)uefi_call_wrapper(BS->ConnectController,4,target,NULL,NULL,TRUE);
                if(nonce_matches(target,'2')){ready=TRUE;break;}
                (void)uefi_call_wrapper(BS->DisconnectController,3,target,NULL,NULL);
            }
            if(!ready)finish(0x21);
        }
        if(!nonce_matches(target,(CHAR8)('1'+i)))finish(0x22);
        s=child(image,target,L"\\PROBE.EFI");
        if(EFI_ERROR(s))finish(0x23);
        s=child(image,target,L"\\EJECT.EFI");
        if(EFI_ERROR(s))finish(0x24);
        /* Prove the old filesystem is no longer installed. */
        VOID *fs=NULL;
        s=uefi_call_wrapper(BS->HandleProtocol,3,target,&FileSystemProtocol,&fs);
        if(!EFI_ERROR(s))finish(0x25);
    }
    finish(0x10);
    return EFI_SUCCESS;
}
