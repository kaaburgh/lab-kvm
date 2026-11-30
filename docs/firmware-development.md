# M2A slice 1: USB boot keyboard development firmware

Target: ESP32-S3, ESP-IDF 5.5.2, esp_tinyusb 2.0.0. The official ESP-IDF v5.5.2 USB HID example confirms the component's v2 config interface; LabKVM uses an independent ID-less keyboard report descriptor and separate config rather than its combined Report-ID HID interface.

This is a deliberately inert enumeration build. It exposes one Boot keyboard interface (class 3/subclass 1/protocol 1, ID-less eight-byte reports). It supports LED output reports and same-layout boot/report protocol. It sends neutral reports only. There is no Wi-Fi, network control, mouse, MSC, display, encoder or board-specific power initialization yet. No target keystrokes can be issued by it. No hardware functionality is claimed by a successful build.

The default development VID/PID comes from Espressif's stack. This is not a production USB identity. The bus-powered descriptor is provisional; the board has a battery and the physical VBUS/power circuitry must be verified before target attachment. No automatic hardware flashing is provided.

## Build without physical hardware

Use the ESP-IDF 5.5.2 environment (CI uses espressif/idf:v5.5.2):

```bash
idf.py -C firmware set-target esp32s3
idf.py -C firmware build
```

Component versions and resolved dependency hashes are pinned in firmware/dependencies.lock, recovered verbatim from successful CI 46442030696. The build produced a 0x36f10-byte app. Docker image digest and full reproducibility remain to be established. CI artifacts are development-only, not launcher-compatible packages. Do not install on the T-Embed before the backup and board checks in [hardware validation](hardware-validation.md).

Host-side descriptor test:

```bash
cc -std=c11 -Wall -Wextra -Werror -Ifirmware/main firmware/main/usb_descriptor.c tests/test_usb_descriptor.c -o /tmp/labkvm-descriptor-test
/tmp/labkvm-descriptor-test
```

The test checks actual compiled configuration bytes, boot interface class/subclass/protocol, endpoint layout, input/output report lengths and absence of Report ID. It does not validate target enumeration or TinyUSB hardware behavior.

## Next slices

1. Build and dependency lock confirmed; CI must reject lock drift.
2. Bounded key-tap state machine integrated in neutral-only firmware, with fake transport tests; see [key engine](key-engine.md). Mouse remains separate.
3. Add Wi-Fi provisioning, authenticated control and explicit arming/lease; no unbounded input queue or blind retries.
4. Only then perform the physical OS/BIOS/UEFI tests, with verified backup and power path.

## Native composite follow-up
The current development branch replaces the esp_tinyusb wrapper with its pinned native TinyUSB component to enable custom MSC callbacks. See [native composite](native-composite.md). The earlier single-keyboard build remains historical evidence; current composite is still neutral/no-medium until network and backing are implemented.
