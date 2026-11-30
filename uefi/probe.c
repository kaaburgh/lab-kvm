/* Write a nonce-bound report on the volume from which this image was loaded.
 * No disk discovery, internal drive writes, BIOS changes or automatic retry.
 */
#include <efi.h>
#include <efilib.h>

static EFI_STATUS close_file(EFI_FILE_HANDLE *f, EFI_STATUS status)
{
    if (*f) {
        EFI_STATUS s = uefi_call_wrapper((*f)->Close, 1, *f);
        *f = NULL;
        if (!EFI_ERROR(status) && EFI_ERROR(s)) return s;
    }
    return status;
}

static EFI_STATUS run_probe(EFI_HANDLE image)
{
    EFI_LOADED_IMAGE *loaded = NULL;
    EFI_FILE_IO_INTERFACE *fs = NULL;
    EFI_BLOCK_IO *block = NULL;
    EFI_FILE_HANDLE root = NULL, input = NULL, output = NULL;
    UINT8 nonce[34];
    UINTN n = sizeof(nonce);
    EFI_STATUS s = uefi_call_wrapper(BS->HandleProtocol, 3, image,
                                    &LoadedImageProtocol, (VOID **)&loaded);
    if (EFI_ERROR(s)) return s;
    s = uefi_call_wrapper(BS->HandleProtocol, 3, loaded->DeviceHandle,
                          &FileSystemProtocol, (VOID **)&fs);
    if (EFI_ERROR(s)) return s;
    s = uefi_call_wrapper(fs->OpenVolume, 2, fs, &root);
    if (EFI_ERROR(s)) return s;
    s = uefi_call_wrapper(root->Open, 5, root, &input, L"NONCE.TXT", EFI_FILE_MODE_READ, 0);
    if (EFI_ERROR(s)) goto done;
    s = uefi_call_wrapper(input->Read, 3, input, &n, nonce);
    if (EFI_ERROR(s)) goto done;
    if (n != 33 || nonce[32] != '\n') { s = EFI_COMPROMISED_DATA; goto done; }
    for (UINTN i = 0; i < 32; ++i) {
        UINT8 c = nonce[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
            s = EFI_COMPROMISED_DATA; goto done;
        }
    }
    s = close_file(&input, s);
    if (EFI_ERROR(s)) goto done;

    // Never overwrite an old report. Fresh generation and nonce are required.
    s = uefi_call_wrapper(root->Open, 5, root, &output, L"REPORT.TXT", EFI_FILE_MODE_READ, 0);
    if (!EFI_ERROR(s)) { s = EFI_ACCESS_DENIED; goto done; }
    if (s != EFI_NOT_FOUND) goto done;
    output = NULL;
    s = uefi_call_wrapper(root->Open, 5, root, &output, L"REPORT.TXT",
                          EFI_FILE_MODE_READ | EFI_FILE_MODE_WRITE | EFI_FILE_MODE_CREATE, 0);
    if (EFI_ERROR(s)) goto done;

    static const CHAR8 prefix[] = "LABKVM-PROBE/1\nnonce=";
    static const CHAR8 suffix[] = "\nstatus=ok\n";
    UINT8 report[sizeof(prefix)-1 + 32 + sizeof(suffix)-1];
    CopyMem(report, prefix, sizeof(prefix)-1);
    CopyMem(report + sizeof(prefix)-1, nonce, 32);
    CopyMem(report + sizeof(prefix)-1 + 32, suffix, sizeof(suffix)-1);
    n = sizeof(report);
    s = uefi_call_wrapper(output->Write, 3, output, &n, report);
    if (EFI_ERROR(s)) goto done;
    if (n != sizeof(report)) { s = EFI_DEVICE_ERROR; goto done; }
    s = uefi_call_wrapper(output->Flush, 1, output);
done:
    s = close_file(&output, s);
    s = close_file(&input, s);
    s = close_file(&root, s);
    if (!EFI_ERROR(s)) {
        // Flush the block layer after file handles are closed. Report success
        // alone is not proof of safe ownership transfer to the management host.
        s = uefi_call_wrapper(BS->HandleProtocol, 3, loaded->DeviceHandle,
                              &BlockIoProtocol, (VOID **)&block);
        if (!EFI_ERROR(s)) s = uefi_call_wrapper(block->FlushBlocks, 1, block);
    }
    return s;
}

#ifdef LABKVM_SIM_EJECT
/* Simulator only: load the native eject test application from this exact
 * volume after the real report path has closed and flushed all files. */
static EFI_STATUS run_eject_sim(EFI_HANDLE image)
{
    EFI_LOADED_IMAGE *loaded = NULL;
    EFI_STATUS s = uefi_call_wrapper(BS->HandleProtocol, 3, image,
                                    &LoadedImageProtocol, (VOID **)&loaded);
    if (EFI_ERROR(s)) return s;
    EFI_DEVICE_PATH *path = FileDevicePath(loaded->DeviceHandle, L"\\EJECT.EFI");
    if (!path) return EFI_OUT_OF_RESOURCES;
    EFI_HANDLE child = NULL;
    s = uefi_call_wrapper(BS->LoadImage, 6, FALSE, image, path, NULL, 0, &child);
    FreePool(path);
    if (EFI_ERROR(s)) return s;
    s = uefi_call_wrapper(BS->StartImage, 3, child, NULL, NULL);
    // The QEMU-only child should exit the simulator, never return here.
    return EFI_ERROR(s) ? s : EFI_DEVICE_ERROR;
}
#endif

EFI_STATUS efi_main(EFI_HANDLE image, EFI_SYSTEM_TABLE *st)
{
    InitializeLib(image, st);
    EFI_STATUS s = run_probe(image);
    Print(L"LabKVM probe: %r\r\n", s);
#ifdef LABKVM_SIM_SHUTDOWN
    // CI-only variant: terminate the simulator after closing/flushing the image.
    if (!EFI_ERROR(s)) uefi_call_wrapper(RT->ResetSystem, 4, EfiResetShutdown, s, 0, NULL);
    // On failure do not report a clean simulator exit; test harness times out.
    if (EFI_ERROR(s)) for (;;) uefi_call_wrapper(BS->Stall, 1, 1000000);
#endif
#ifdef LABKVM_SIM_EJECT
    if (!EFI_ERROR(s)) s = run_eject_sim(image);
    Print(L"LabKVM simulator eject failed: %r\r\n", s);
    for (;;) uefi_call_wrapper(BS->Stall, 1, 1000000);
#endif
    return s;
}
