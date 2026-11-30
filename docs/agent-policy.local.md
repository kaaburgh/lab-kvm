## Embedded and physical-target policy

- Never flash, reset, change BIOS settings, or send target input merely to test CI. Hardware operations require an explicitly selected target and an operator-approved session. Never send input to an arbitrary USB or capture device.
- Keep network control disarmed by default; authenticated, bounded actions only. No automatic replay after ambiguous timeout. Release HID keys on fault, disconnect and lease expiry; verify the next report is neutral.
- No concurrent FAT ownership. A host timeout, USB suspend or lack of traffic is not proof of safe eject. Uncertain writable media is quarantined; no auto-format, no silent force-detach. Keep immutable input and writable output images separately identifiable.
- Record evidence level (source inspection, unit/mock, build/CI, simulator, physical), exact firmware/board/BIOS version and logs. A build does not prove enumeration or UEFI behavior.
- Do not store Wi-Fi credentials, access tokens, flash backups, captures or reports in Git. Verify backups before flash writes; do not overwrite Bruce or its partition table without an explicit operator recovery plan.
- Do not copy upstream code without a license/provenance decision. Keep board-specific initialization separate from protocol and storage logic.
