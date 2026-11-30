# M1 host capture

The Python CLI is dependency-free except for the FFmpeg executable. It uses AVFoundation on macOS, selects an exact video device name, rejects ambiguous names unless an index is supplied, excludes audio and never defaults to a webcam. Listing and capture share a deadline. FFmpeg output is published atomically via a same-directory hard link only after PNG framing/CRC checks; existing files are never replaced. Use a normal local APFS directory.

## Operator commands

From a checkout, Python >= 3.11:

```bash
brew install ffmpeg
export PYTHONPATH="$PWD/host"
python3 -m lab_kvm devices
mkdir -p captures
python3 -m lab_kvm screenshot --device 'EXACT NAME FROM devices' --output captures/bios.png
```

If preferred, install into a virtual environment using `python3 -m venv .venv`, `source .venv/bin/activate`, and `python -m pip install -e ./host`, then use `lab-kvm devices` and `lab-kvm screenshot`.

Give the terminal Camera permission when prompted. Verify the device by plugging/unplugging the UGREEN, then keep the device topology unchanged during capture. Explicit `--index N` may disambiguate duplicate names; listing and opening by index are not an atomic operation. If the device changes unexpectedly, stop and rediscover. Set `--size 1280x720 --fps 30` or another advertised mode if the default is unavailable. The screenshot result is JSON including observed dimensions, bytes, elapsed_ms and signal=unverified. A valid PNG can still be a blank or stale frame.

For the initial 20-frame capture exercise, set DEVICE to the exact observed name and run:

```bash
DEVICE='EXACT NAME FROM devices'
mkdir -p captures
for i in $(seq 1 20); do
  python3 -m lab_kvm screenshot --device "$DEVICE" --output "captures/bios-$i.png" || break
done
```

Repeat with distinct filenames for UEFI Shell. Use one-shot capture first; recording or persistent capture is a later optimization. Store screenshots off Git. Report command output, BIOS version, capture card USB identity, FFmpeg version and any failures. Manually verify the first and last image and changes in between. Do not equate transport success with a verified BIOS screen.

## Verification

Mock tests cover source selection, capture failure, timeout, malformed PNG and no-overwrite publication. Linux synthetic FFmpeg test captures a real generated PNG; no AVFoundation or HDMI hardware is involved. CI runs Python tests on Linux/macOS, and synthetic test on Linux. No macOS capture or physical latency claim until the operator exercise.
