# Hardware validation scope and evidence (not a runbook)

The sole executable physical procedure is [first physical session](first-physical-session.md). Follow its staged approval gates, including exact Mac validation, electrical/charger/revision review, ROM security observations, independently acquired full backups and a reviewed recovery path. Nothing here authorizes flash, power changes, input, or reset.

The managed candidate mounts a sacrificial FAT32 SD with a LABKVM directory and initially exposes no medium. It has no read-only upload/export mode; a legacy RO build is a separate approved experiment. Managed Plus reserves nRF24 CS44/CE43 inactive and disables the UART console. Do not attach external UART or other expansion hardware. No assumption of exact board wiring, safe charging or ROM pin behavior follows from compilation.

## Acceptance and evidence

- Record exact source/artifact, Mac tool versions, board and battery/power path, USB port, target BIOS/Secure Boot, and approved recovery evidence. Keep flash/NVS/secrets local.
- Ordinary OS: empty LUN, correct USB descriptors/serial, authenticated status, neutral/disarmed HID; confirm idle storage and boot diagnostic. No writable export to the normal OS in initial test.
- UEFI: one disposable 4 MiB report, then two resident generations in the same session, then 20 per target. Verify actual returned ownership, nonce, requested artifacts and targeted reconnect; no global reconnect/reset/force detach while writable. Remote HID remains disarmed through writable export; physical keyboard for initial RUN.EFI.
- Later, separately approved fault tests: AP loss long enough for repeated reconnect attempts, same boot ID and unchanged storage ownership on recovery, no re-arm; measure HID release and SD latency before considering concurrent HID/RW. No speculative scheduler redesign.
- Capture optional, see [host capture](host-capture.md). Video is not a gate. Historical OVMF evidence establishes simulated SCSI eject, targeted reconnect, 20 generations and a real host/TLS/QMP feedback loop, not physical hardware behavior.

No physical tests executed. See [roadmap](../ROADMAP.md) for current evidence and sequencing.
