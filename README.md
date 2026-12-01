# LabKVM

Programmable local KVM for repeatable BIOS/UEFI experiments on physical machines. Mac host + HDMI capture + ESP32-S3 USB device; SSH remains preferred after OS boot.

Start with [roadmap](ROADMAP.md), [architecture](docs/architecture.md), [source audit](docs/research.md), [first physical session (sole runbook)](docs/first-physical-session.md), [hardware validation scope](docs/hardware-validation.md) and [agent rules](AGENTS.md). No hardware compatibility is claimed yet. Do not flash Bruce until backup/recovery and board identity are verified.

MVP: screenshot, authenticated boot keyboard, removable FAT image handoff, bounded UEFI run/report cycle. Power/reset and LabAgent are deferred.

## Host capture (M1)

```bash
PYTHONPATH=host python3 -m lab_kvm devices
PYTHONPATH=host python3 -m lab_kvm screenshot --device 'EXACT NAME' --output captures/bios.png
```

See [host capture](docs/host-capture.md) for setup and limitations. The capture directory must exist. Physical capture remains unverified.

## Report-driven experiments (priority)

Structured UEFI reports on a disposable FAT image are the primary result transport. Video capture is optional diagnostics. See [UEFI report tooling](docs/uefi-report.md). Software storage handoff and resident EFI sessions are implemented and tested with mocks and OVMF; physical handoff is unverified. For the first operator session, follow [physical preflight](docs/first-physical-session.md).
