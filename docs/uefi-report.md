# Offline FAT image and nonce report (M3A, slice 1)

The first report-producing vertical slice is independent of T-Embed. A 64 MiB disposable FAT superfloppy contains PROBE.EFI and NONCE.TXT. It has no startup.nsh and no automatic execution path. The probe opens the volume identified by LoadedImage.DeviceHandle, reads an exact 32-hex nonce, refuses an existing report, writes REPORT.TXT, flushes/closes file and root handles and calls BlockIo.FlushBlocks. It returns to its caller; it does not enumerate or touch other volumes.

The host uses mtools, without mounting or changing the host's own filesystems. It validates image creation by round-tripping payload and nonce, publishes without overwrite, and verifies a report against the exact expected bytes and nonce. The nonce detects stale/mixed generations; it is not cryptographic authentication against a malicious EFI program. A report alone is not proof that the target has stopped writing, or even that the final flush succeeded; firmware handoff and independent completion/barrier evidence remain mandatory.

## Commands
Install mtools (brew install mtools on macOS, apt install mtools on Ubuntu). Build the probe on Linux x86_64 using GNU-EFI and make, or retrieve probe.efi from the UEFI CI artifact. The Mac can create/extract images even before native/cross compilation on Apple Silicon is established.

```bash
PYTHONPATH=host python3 -m lab_kvm image create --efi /path/to/probe.efi --output run.img
# later, only after verified safe handoff:
PYTHONPATH=host python3 -m lab_kvm image report --image returned.img --nonce NONCE_FROM_CREATE
```

These commands operate only on offline regular image files. No device file, live mount or exported image. Actual host/ESP ownership is not enforced by these offline utilities. The original host image remains immutable while the target works on a separate copy.

For a physical test, after the safe storage transport exists, identify the LabKVM volume by nonce; run PROBE.EFI explicitly in Shell, observe success/error and return. Do not boot from an arbitrary image or modify Secure Boot automatically.

## Validation scope

CI builds a normal returning probe and a separate simulator-only build that shuts down only after the same report path succeeds, including BlockIo.FlushBlocks; failure stalls until the harness timeout. Two separate OVMF boots via emulated USB mass storage verify actual FAT reports and distinct nonces. This does not establish same-session media changes, physical USB behavior, target Secure Boot policy, or safe handoff on the ESP. CI's automatic fallback EFI path is absent from production images. The first implementation covers report transport primitives only; generic arbitrary binary results and file manifest follow after ownership protocol.
