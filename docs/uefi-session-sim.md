# Same-session OVMF experiment

A CI-only resident application boots from the first disposable USB image, starts PROBE.EFI and a returning simulator-only EJECT.EFI, retains the original USB interface handle, and checks that its old filesystem protocol disappears. The QMP harness changes the medium on the first guest eject event (no USB hot-unplug and no VM reboot). The resident application reconnects only that same handle and checks the exact new nonce before executing the second probe and eject. First image 64 MiB, second 4 MiB. Both output images are independently verified after VM exit. The test rejects reset/removal, unexpected QMP failure, missing tray events or wrong nonce. No production binary includes debug ports or resident simulator loop.

This does not test physical ESP32/TinyUSB, real Shell mappings, USB HID, or an arbitrary BIOS implementation. It tests targeted driver reconnect and medium replacement under OVMF/QEMU only. A 20-cycle physical experiment remains required.
