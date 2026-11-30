# LabKVM

Programmable local KVM for repeatable BIOS/UEFI experiments on physical machines. Mac host + HDMI capture + ESP32-S3 USB device; SSH remains preferred after OS boot.

Start with [roadmap](ROADMAP.md), [architecture](docs/architecture.md), [source audit](docs/research.md), [hardware validation](docs/hardware-validation.md) and [agent rules](AGENTS.md). No hardware compatibility is claimed yet. Do not flash Bruce until backup/recovery and board identity are verified.

MVP: screenshot, authenticated boot keyboard, removable FAT image handoff, bounded UEFI run/report cycle. Power/reset and LabAgent are deferred.

## Host capture (M1)

```bash
PYTHONPATH=host python3 -m lab_kvm devices
PYTHONPATH=host python3 -m lab_kvm screenshot --device 'EXACT NAME' --output captures/bios.png
```

See [host capture](docs/host-capture.md) for setup and limitations. The capture directory must exist. Physical capture remains unverified.

## Report-driven experiments (priority)

Structured UEFI reports on a disposable FAT image are the primary result transport. Video capture is optional diagnostics. See [UEFI report tooling](docs/uefi-report.md). Physical storage handoff is not yet implemented.
