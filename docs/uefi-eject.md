# Explicit UEFI eject helper (experimental)

## Source findings

EDK2 edk2-stable202508 [UsbMassImpl.c lines 303–324](https://github.com/tianocore/edk2/blob/edk2-stable202508/MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassImpl.c#L303-L324): UsbMassFlushBlocks returns EFI_SUCCESS directly. This disproves the assumption that UEFI BlockIo.FlushBlocks necessarily produces a SYNCHRONIZE CACHE command. [USBMassDriverBindingStop](https://github.com/tianocore/edk2/blob/edk2-stable202508/MdeModulePkg/Bus/Usb/UsbMassStorageDxe/UsbMassImpl.c#L907-L995) describes the single-LUN case with USB I/O and Block I/O on the same handle; stop uninstalls Block I/O/DiskInfo and closes the driver's USB I/O open. The mass storage driver does not install SCSI I/O as the command interface. [CoreOpenProtocol](https://github.com/tianocore/edk2/blob/edk2-stable202508/MdeModulePkg/Core/Dxe/Hand/Handle.c) allows an exclusive application open, disconnecting an existing BY_DRIVER binding if required.

The chosen narrow experiment requires the FAT superfloppy's LoadedImage.DeviceHandle to expose USB I/O, Block I/O and SFS on the same handle. It deliberately refuses partition-child handles or ambiguous ancestry. OEM implementations may differ. No fallback to a global controller disconnect.

## Behavior

EJECT.EFI is a separate explicitly invoked application, not startup.nsh and not automatically executed by PROBE.EFI. It reads NONCE.TXT, TARGET.TXT (12 lower-case hex USB serial plus LF), and the exact nonce-bound successful REPORT.TXT from its own loaded volume. It requires the current 64 MiB unpartitioned writable removable device, class 08/06/50 interface 2, the known development VID/PID/product/serial and bulk endpoints 03/83. It closes all its file/root handles, checks FlushBlocks, disconnects only that handle, verifies that SFS and Block I/O have disappeared, opens USB I/O exclusively, revalidates identity, sends zero-data SCSI SYNCHRONIZE CACHE(10) and START STOP UNIT eject through BOT, and checks both CSWs for signature, exact tag, zero residue and success. No raw writes, reset, endpoint clear, retry, broad device search or reconnect. Any failed precondition or ambiguous command returns an error; if driver disconnection partially succeeded, stop for operator assessment. Firmware's clean returned generation remains the independent device-side evidence.

The next generation requires reconnecting that MSC interface and refreshing Shell mappings. Run explicitly from a Shell context not using the target volume as working directory; the ability to disconnect while the loaded app is executing in RAM is unverified. If OEM driver teardown refuses or USB I/O is not on the same handle, stop. Do not silently downgrade to a broader or less safe path.

## Build and evidence

The helper uses a minimal x86-64 UEFI ABI prefix (own definitions from UEFI spec, cross-checked against EDK2 [UefiSpec.h](https://github.com/tianocore/edk2/blob/edk2-stable202508/MdePkg/Include/Uefi/UefiSpec.h), [UsbIo.h](https://github.com/tianocore/edk2/blob/edk2-stable202508/MdePkg/Include/Protocol/UsbIo.h), LoadedImage, BlockIo, SimpleFileSystem and SimpleTextOut headers). No upstream source copied. Static assertions check layouts; it is not a general EFI SDK. Build with make -C uefi eject; clang targets x86_64-pc-windows-msvc and lld-link creates native PE32+. On macOS with Homebrew LLVM, override CLANG and LLD_LINK to its bin paths. No GNU-EFI or CRT needed for this helper.

Local build succeeded with clang/lld-link. file/llvm-objdump verified PE32+ x86-64, EFI application subsystem 10, empty import directory and nonempty base relocation directory. Native binary SHA-256 for the initial build: 6f20a5b85b4c6345f7caed242e3cfc06027697d32ac8222cd6f9c856dec45a11 (link timestamp not fixed). Host test compiled with ASan/UBSan and passed all cases (the test exercises application logic with fake UEFI services, not native execution). Source blob hashes: efi_abi.h f8350ce63087f00b387ec5d08747b150bcc70b17; eject.c 793c4a4b642152840b91f1b299d6007d2f14ec89; test_eject.c 9576970b32a941496df7b6d93d70989fac873215. CI remains blocked. No OVMF or physical execution of EJECT.EFI has yet occurred.

Next: a separate OVMF disconnect/BOT feasibility experiment if simulator capability can be acquired, then explicit physical validation of exact interface teardown and rediscovery. No automatic orchestration until these gates.

## Preparing an explicit handoff image

After choosing and verifying the LabKVM device serial from authenticated status, create an offline image with the optional helper and marker:

```bash
PYTHONPATH=host python3 -m lab_kvm image create --efi uefi/build/probe.efi \
  --eject-efi uefi/build/eject.efi --target-serial SERIAL_FROM_STATUS \
  --output run.img
```

The pair is mandatory together, and serial is exactly 12 lowercase hex digits. All four files are copied and round-trip checked; no automatic execution path. The default probe-only image is unchanged. During an approved test, run the exact identified volume's PROBE.EFI first and only then EJECT.EFI; do not assume fs0 or blindly replay. The controller still requires a returned generation before downloading the output. The marker is a safety identity check, not a cryptographic signature or proof of firmware authenticity.

## OVMF feasibility experiment (simulator only)

QEMU 8.2.2 [USB storage descriptors](https://github.com/qemu/qemu/blob/v8.2.2/hw/usb/dev-storage.c#L49-L178) use VID 46f4, PID 0001, interface 0, bulk OUT 02/IN 81, product QEMU USB HARDDRIVE; [USB serial property](https://github.com/qemu/qemu/blob/v8.2.2/hw/usb/bus.c) is configurable. [SCSI disk START STOP](https://github.com/qemu/qemu/blob/v8.2.2/hw/scsi/scsi-disk.c) handles removable media eject and calls blk_eject, which emits DEVICE_TRAY_MOVED. A strictly compile-time QEMU-only helper uses this different identity and exits via isa-debug-exit. Hardware helper has no simulator identity or port access. The simulator-only GNU-EFI probe writes a real nonce report and then loads the native helper from its own volume. Test runs one correct and one deliberately wrong serial, requires exact native exit code and QMP tray event/no-event, and reads actual FAT report after exit. The two simulator-only binaries never appear in the uploaded hardware artifacts. CI pending. This tests actual OVMF driver teardown and BOT, not composite HID or ESP32 hardware, and not yet two generations in one session.
