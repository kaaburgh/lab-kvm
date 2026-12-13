# First physical session — operator-only, staged gates

This is the final software handoff, not permission to flash. Start with the existing Bruce untouched. The first experiment is **read-only evidence**, then a separate explicit decision to install the standalone candidate. No capture device needed. Prefer M75n as the first target only if its UEFI Shell is already known to work; otherwise use whichever target has the safer available Shell. Never change Secure Boot automatically.

## A. Read-only evidence before any flash

Before experimental installation, validate the exact candidate on the intended Mac: record checkout SHA, Python and mtools versions, run all host tests and the real 4 MiB FAT create/read-report smoke test. See [Mac preflight](mac-preflight.md). This can be done without connecting T-Embed; missing CI is not evidence of failure. No physical flash until the gate passes.

Record board revision/markings, installed Bruce version, battery label and connector, exact USB cable/port and whether a safely disconnected-battery configuration is possible. The BQ25896 supports batteryless system power in the IC datasheet, but this specific board is not proven. Vendor says default fast charge may be 2 A versus recommended <=640 mA; a single register setting is not sufficient across watchdog/reset. See [board SD](board-sd.md). If battery cannot safely be isolated or the power path is uncertain, stop before running experimental firmware. Do not open a powered device or force a battery connector. The Plus product is sold with an added nRF24L01. The managed candidate holds its documented CS/CE inactive and disables the application UART console; confirm actual wiring, no external UART or other expansion hardware. Do not attach multiple power sources.

On the Mac, in a local terminal, use a new private working directory and an isolated Python environment. Install esptool v5, mtools, Python 3.11+ and LLVM if not already present. The commands below assume a checked-out reviewed candidate, esptool v5 installed and a confirmed ROM port; verify actual executable/version before connecting. These are instructions for an approved local session only, not commands run by CI.

```sh
umask 077
WORK="$HOME/.local/share/labkvm/first-physical"
mkdir -p "$WORK"
python3 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install 'esptool>=5,<6'
"$WORK/venv/bin/esptool" version
ls /dev/cu.*
```

Record before/after plug port list. Enter ROM download mode using the documented BOOT/RESET controls; verify the exact port from the difference. Select manually, never first match. In the following commands replace the placeholder with that exact port.

```sh
PORT='/dev/cu.REPLACE_WITH_CONFIRMED_ROM_PORT'
ESP="$WORK/venv/bin/esptool"
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset --no-stub get-security-info
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset --no-stub flash-id
```

Stop on any unexpected chip, flash size, security state, encryption, Secure Boot or restricted download mode; do not burn eFuses or change security. Only for confirmed readable unencrypted 16 MiB flash and two independent reads, with fresh paths:

```sh
mkdir -m 700 "$WORK/backups"
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset read-flash 0x0 0x1000000 "$WORK/backups/bruce-a.bin"
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset read-flash 0x0 0x1000000 "$WORK/backups/bruce-b.bin"
PYTHONPATH=host python3 -m lab_kvm backup-verify --first "$WORK/backups/bruce-a.bin" --second "$WORK/backups/bruce-b.bin" --size-mib 16
```

Commands must succeed in order. The no-reset options deliberately avoid automatic return to the application. If a command cannot sync or the port changes, stop and manually re-enter ROM mode, reselect the port and recheck identity. Security-info uses the ROM loader, not the stub. See [Espressif reset modes](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/esptool/advanced-options.html). The two-file check proves identical readable content, not successful independent acquisition or restore. Keep an additional secure copy offline. Do not post raw flash files, Wi-Fi credentials, tokens, private keys or NVS images. Return only non-secret revision, flash/security observations and the backup verification outcome. **Stop here until the power and recovery gates are reviewed.**

## B. Offline preparation (no hardware writes)

Download `labkvm-esp32s3-managed-sd-UNFLASHED` and `labkvm-uefi-probe` from the exact reviewed candidate CI (for future builds both are produced by Firmware build; historical candidate artifact IDs are recorded in LK-M2B3's evidence); do not use the inert default firmware. Confirm checkout SHA from CI/manifest; use the matching code. Verify:

```sh
PYTHONPATH=host python3 -m lab_kvm.bundle verify --directory "$WORK/managed" --commit "$CANDIDATE_SHA"
```

Provision a private NVS image from the pinned ESP-IDF 5.5.2 generator in its Python environment. Use the actual reserved IPv4 or locally resolved DNS hostname for the certificate SAN. Use an isolated 2.4 GHz WPA2 network, no WAN exposure. A DHCP reservation or DNS is needed; no mDNS discovery. First verify the local DNS/address plan, then enter Wi-Fi credentials interactively. See [provisioning](provisioning.md).

```sh
GEN="$IDF_PATH/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
PYTHONPATH=host python3 -m lab_kvm provision --identity "$DEVICE_IDENTITY" --output-dir "$WORK/private-device" --nvs-generator "$GEN"
PYTHONPATH=host python3 -m lab_kvm new-media-journal --new-device --output "$WORK/private-device/media-nvs.bin" --nvs-generator "$GEN"
PYTHONPATH=host python3 -m lab_kvm.flash_plan --directory "$WORK/managed" --commit "$CANDIDATE_SHA" --first "$WORK/backups/bruce-a.bin" --second "$WORK/backups/bruce-b.bin" --nvs "$WORK/private-device/nvs.bin" --journal "$WORK/private-device/media-nvs.bin" --initial-device
```

The plan checks exact candidate, backups and bounded private NVS ranges, not their semantic contents, device identity, or approval. Initial journal only, never on a previously used/dirty device. Standalone layout differs from Bruce; rollback is a full-flash restore with the verified backup, not merely writing the old app. Before explicit install approval, verify the esptool version/ROM recovery path and actual image header settings. No erase-all, no eFuse writes, no automatic flash or restore. The expected five offsets are 0x0 (bootloader), 0x8000 (partition table), 0x9000 (private NVS), 0x10000 (application), 0x410000 (initial media journal); PHY partition 0xf000 is not an input. The review-only write/readback procedure below uses the built image headers without modification.

Prepare an empty sacrificial FAT32 microSD card with a root LABKVM directory and sufficient free space (two copies per generation; e.g. 160 MiB for twenty 4 MiB generations, plus filesystem overhead). No personal card, no automatic formatting or cleanup. Do not remove while exported.

## C. Installation / rollback command review — do not execute in preflight

Only after a separate operator approval, verified power, unencrypted readable 16 MiB flash, exact ROM device and independently reviewed recovery plan, verify the bootloader header with esptool image-info. Re-run the offline plan immediately before any write. The following explicit Bash argument array preserves paths with spaces and avoids generated shell commands. It must match all five offline plan ranges. These commands do not run automatically, and are not a claim that the hardware is ready.

```bash
FLASH_INPUTS=(
  0x0      "$WORK/managed/bootloader/bootloader.bin"
  0x8000   "$WORK/managed/partition_table/partition-table.bin"
  0x9000   "$WORK/private-device/nvs.bin"
  0x10000  "$WORK/managed/labkvm.bin"
  0x410000 "$WORK/private-device/media-nvs.bin"
)
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset write-flash \
  --flash-mode keep --flash-freq keep --flash-size keep "${FLASH_INPUTS[@]}"
"$ESP" --chip esp32s3 --port "$PORT" --before no-reset --after no-reset verify-flash \
  --flash-mode keep --flash-freq keep --flash-size keep "${FLASH_INPUTS[@]}"
```

Check each result; do not boot until verification succeeds. Do not retry an uncertain write blindly or override safety errors. Keep the flash header settings unchanged as documented by [Espressif](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/esptool/flash-modes.html). No --force, no erase-all, no fuse changes. An interrupted or uncertain first install is a recovery incident, not permission to initialize the journal again.

Rollback, only after separate recovery approval: re-enter ROM, verify device identity/security/flash size and original backup digest. Write the full verified backup at offset 0 with flash settings keep, verify that write, and independently read the full 16 MiB to a new private file before booting Bruce. Compare that readback with the original backup using backup-verify. A full restore is not yet demonstrated; do not declare it successful until byte equality and actual Bruce boot are both checked.

## D. After separate explicit installation approval and verified install

First use an ordinary OS with no image exported; verify USB keyboard/mouse/MSC interfaces, no unintended input, and that HTTPS status reports correct serial, boot ID, disarmed/ready and idle storage, with `storage_boot_detail` equal to `ok`. The managed build does not support RO export; an actual RO medium test needs a separate opt-in build and separate flash approval. Do not export writable media to the normal OS during this initial check. The display is not initialized; black display is expected and not a failure signal by itself. The managed Plus build has no UART console: GPIO43/44 are reserved for the inactive nRF24. Do not attach a UART adapter. Use USB enumeration and router/HTTPS status for initial diagnostics; ROM messages may still exist before application start. If network is unavailable, inspect router DHCP and local USB evidence; no blind reflash.

Move to the chosen target only while storage is local/idle. Record exact BIOS version and Secure Boot state. Use a manual UEFI Shell launch. No BIOS changes required. Check status and note its exact serial and boot ID; verify actual selected USB mapping with `map -r` and directory content, never assume fs0. For the first one-step session:

```sh
PYTHONPATH=host python3 -m lab_kvm control --url "$URL" --ca "$WORK/private-device/device.pem" --token-file "$WORK/private-device/token.txt" status
PYTHONPATH=host python3 -m lab_kvm session init --dir "$WORK/session-01" --url "$URL" --ca "$WORK/private-device/device.pem" --token-file "$WORK/private-device/token.txt" --serial "$SERIAL" --boot-id "$BOOT_ID" --approved --count 1
PYTHONPATH=host python3 -m lab_kvm session submit --dir "$WORK/session-01" --url "$URL" --ca "$WORK/private-device/device.pem" --token-file "$WORK/private-device/token.txt" --efi "$WORK/uefi/probe.efi" --eject-efi "$WORK/uefi/eject.efi" --runner-efi "$WORK/uefi/session.efi" --size-mib 4 --result-file RESULT.TXT
PYTHONPATH=host python3 -m lab_kvm session collect --dir "$WORK/session-01" --url "$URL" --ca "$WORK/private-device/device.pem" --token-file "$WORK/private-device/token.txt" --wait 0
```

Only after status says exported, identify the selected LabKVM volume in Shell and manually execute RUN.EFI once using the target’s physical keyboard. Remote HID is blocked throughout writable export and until actual clean return. If Wi-Fi drops, leave the USB device and media alone; the controller retries station association in the same boot at a bounded rate. Do not replay upload/export or re-arm automatically. Check exact boot ID and generation after recovery; if no recovery, stop without reset. Then repeat collect with `--wait 60` (read-only polling until actual returned). Success means session complete, nonce verified, result extracted, controller returned and exact generation. Do not repeat submit, reset, unplug, force-detach or clear journal after an ambiguous error. Capture optional; record observed Shell error and status if available.

If one generation passes, repeat as a separate two-step session with a newly compiled second payload (native SDK or existing probe), same initial launch and no second keyboard action. Record descriptor/reconnect errors and the second staging duration: the wall-clock SIM run failed on a USB string descriptor during staging, while QEMU with `-icount` passed. Whether real firmware servicing stalls is unknown. On descriptor timeout, stop without retrying the mutation or resetting an exported medium. After that, 20 iterations on each target, with no reset. Use a new directory each time, never reuse pending/inflight state. For stale SD file collisions choose an explicitly unused higher generation only after independent local inspection while media is not exported. See [host session](host-session.md).

## Evidence to retain

Record exact commit, artifact SHA, board revision/power configuration, host port, target/BIOS/Secure Boot, status before/after, first/second generation numbers and sizes, transfer and execution duration, report/artifact digest, and whether the same UEFI session survived. Keep result files local; do not include secret-bearing flash/NVS data in reports. For firmware advertising `event_log_version: 1`, also retain the private session's `device-events.jsonl` and `host-events.jsonl`. They are collected at session operation boundaries; if no session was initialized, inspect the authenticated status and explicitly select its boot ID for a read-only `control logs --boot-id BOOT_ID` snapshot as described in [host session](host-session.md). Preserve collected logs before any separately approved reset; uncollected RAM events are lost on reset. Diagnostic failures are not permission to repeat a mutation, clear the journal, or reset an uncertain medium. Do not poll logs during a transfer. This procedure has not been executed on physical hardware.
