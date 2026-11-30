# Host-managed resident EFI session

This is a report-driven development client, not permission to flash or control any physical target. The operator must select the exact controller and intended target, finish hardware/recovery checks, and grant the session. Use one client exclusively; the local directory lock is not a distributed lock.

```sh
lab-kvm control --url https://DEVICE --ca device.pem --token-file token.txt status
lab-kvm session --url https://DEVICE --ca device.pem --token-file token.txt --directory /private/new-session init --approved --serial SERIAL --boot-id BOOT_ID --first-generation 1 --count 2 --eject-efi eject.efi --runner-efi session.efi
lab-kvm session --url https://DEVICE --ca device.pem --token-file token.txt --directory /private/new-session submit --efi probe.efi
# Confirm exported via status. Explicitly launch RUN.EFI once on the verified LabKVM volume.
lab-kvm session --url https://DEVICE --ca device.pem --token-file token.txt --directory /private/new-session collect --wait 60
# Inspect verified receipt, compile a new report-compatible EFI, then:
lab-kvm session --url https://DEVICE --ca device.pem --token-file token.txt --directory /private/new-session submit --efi next.efi
lab-kvm session --url https://DEVICE --ca device.pem --token-file token.txt --directory /private/new-session collect --wait 60
```

Generation 1 is only an example: choose an unused generation greater than both status counters, and avoid reusing partially staged files from an earlier boot. The initial local directory must not exist. Keep it outside Git. The helper binaries are copied and hashed at initialization; each new step may supply a different EFI. The first image has RUN.EFI, later images do not. Default size 4 MiB. The runner currently requires the exact nonce-bound successful REPORT.TXT protocol; it is not an arbitrary unmodified EFI executor. A payload must return to the runner.

The host binds URL, certificate digest, serial and boot ID, checks disarmed/ready status, and verifies generation and size across transitions. Write-ahead local state is atomically saved and directory-synced before upload/export/download. An ambiguous mutation or process death during an intent stops further operations: there is no reset or replay command. A pending collect timeout is read-only and can be polled again. Receipts and returned images are retained. The next step is allowed only after controller-returned status plus offline nonce/report and returned image hash verification. The local lock prevents two processes using the same session directory; it cannot protect against another authorized client using the low-level API. No credentials in session state.

The 120-attempt resident wait is currently a practical limitation for long agent compile steps; exact wall time is not guaranteed by UEFI. The first launch is manual, no video or HID automation is required between steps. No hardware run is claimed. Unit tests use fake controller and image boundaries; OVMF resident behavior is independently validated.
