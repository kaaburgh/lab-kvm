# T-Embed Plus SD SPI (experimental, opt-in)
 
Vendor [pin map](https://github.com/Xinyuan-LilyGO/LilyGoLib/blob/master/docs/hardware/lilygo-t-embed-plus.md) documents SPI MOSI9, MISO10, SCK11, SD CS13, LCD CS41 and CC1101 CS12. Inactive chip selects must be high before SPI initialization. The external nRF24 is not populated by default, shares UART pins, and must be absent during this test. GPIO15 shared peripheral power is deliberately untouched. 10 MHz is an initial conservative clock, not a measured optimal value.

The board adapter uses ESP-IDF 5.5.2 SDSPI/FAT VFS, with formatting disabled. It mounts an existing outer FAT card at /labkvm_sd, verifies a regular 64 MiB file LABKVM/IN.IMG, opens it read-only and attaches only that file as generation 1. It never exposes raw card sectors. Missing/invalid image or mount failure leaves MSC empty. After RO eject/disconnect the image stream closes; the card mount stays reserved until reset. No remote insertion or write functionality. An outer FAT mount is not a hardware write-protect guarantee; use only sacrificial media.

Default firmware does not initialize board GPIO or SD. The experimental build is intentionally separate:

```bash
idf.py -C firmware -B build-tembed -D IDF_TARGET=esp32s3 -D SDKCONFIG="$PWD/firmware/sdkconfig.tembed" \
  -D 'SDKCONFIG_DEFAULTS=sdkconfig.defaults;sdkconfig.defaults.tembed-plus' build
```

Check CONFIG_LABKVM_TEMBED_PLUS_SD=y in the resulting config. Do not flash yet. Vendor documentation notes a battery charging default of 2 A without charger initialization and recommends 640 mA or less for the 1300 mAh battery. Board revision, charge-current configuration, power/VBUS and verified recovery remain physical gates; this code does not configure the BQ25896 or change power pins. No external nRF24 connected. Once an operator-approved hardware session is available, place the generated offline FAT image at LABKVM/IN.IMG on a sacrificial FAT card and validate read-only enumeration, exact contents, eject, HID coexistence and SPI latency. A firmware build does not prove any of those.

No physical verification performed; the SDK build compiles both default and opt-in variants.

## First-power constraint
For the exact Plus board, the vendor documents 640 mA maximum recommended charging current for the supplied cell. TI BQ25896 datasheet SLUSC76C p.1 documents batteryless system power and p.31 documents return to default register values after watchdog expiry. [Vendor board notes](https://github.com/Xinyuan-LilyGO/LilyGoLib/blob/master/docs/hardware/lilygo-t-embed-plus.md), [TI datasheet](https://www.ti.com/lit/ds/symlink/bq25896.pdf). The vendor schematic link currently points to the earlier CC1101 V1.0 PDF, so exact Plus wiring still needs physical revision confirmation. Prefer a battery-disconnected first bench session only if its connector and safe removal are confirmed with all power removed; otherwise stop and resolve charger behavior. No experimental charger register writes. The USB descriptor now declares 500 mA bus power, not 100 mA. This is a provisional request, not measured current or USB-compliance evidence. Actual pre-configuration, Wi-Fi/SD peak, suspend and VBUS behavior remain unverified. Use a known adequate USB host port; stop on brownout, heat, overcurrent or unstable enumeration. Do not connect separate power sources or OTG boost paths without a verified schematic.
