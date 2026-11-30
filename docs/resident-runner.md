# Explicit resident EFI runner (experimental)

The first image carries RUN.EFI (build artifact session.efi), PROBE.EFI, EJECT.EFI, NONCE.TXT, TARGET.TXT, SESSION.TXT. Run RUN.EFI explicitly only in an operator-approved LabKVM session on the intended target. Nothing is auto-started by production image creation. Session ID is 32 lower hex, step/count 1–20; later images carry the same session ID/count/USB serial, increasing step and unique nonce, and no runner. The runner is resident in RAM and retains only its initial USB interface handle. It checks matching VID/PID/product/class/endpoints/serial before loading a payload and before reconnect; refuses stale report and repeated nonce; invokes the payload once, then EJECT.EFI, and checks filesystem disappearance. It returns after the selected number of successful steps; any error stops without replay. No global controller scan, reset, auto-disarm override or raw internal disk access. The 120 reconnect attempts plus one-second stalls are not a hard wall clock guarantee because synchronous driver operations may block. Do not use this prototype with personal media or an unverified BIOS.

Example offline first-image creation:

```sh
PYTHONPATH=host python -m lab_kvm image create --efi probe.efi --eject-efi eject.efi --target-serial 012345abcdef --runner-efi session.efi --session-id aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa --session-step 1 --session-count 2 --size-mib 4 --output first.img
```

Subsequent images use the next step and omit --runner-efi. The host must upload/export each new image only after the previous generation returned and report verified; the runner waits for the next medium. These markers establish workflow identity, not cryptographic code authenticity. The selected controller and EFI binaries must be trusted. A failed payload may leave writable media exported: stop, do not force-detach. Physical HID/MSC, timing, power and recovery gates remain. CI-only QEMU identity/debug exit builds are never uploaded as hardware artifacts.

Session marker v2 adds a fixed-width wait=NNNN line, allowing 10–1800 reconnect attempts. Legacy v1 uses 120. Every generation must agree with the first budget; changing it mid-session stops before executing the payload. This bounds attempts, not wall time: synchronous firmware calls may take longer. The host chooses 600 by default, configurable at init. No automatic replay or cancellation on the physical target.
