# Host session orchestration (experimental)

Only after the board/recovery/physical compatibility gates and explicit operator approval. The CLI never injects keys and never selects a Shell mapping.

```sh
lab-kvm session init --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --serial SERIAL --boot-id BOOT_ID --approved --count 3
lab-kvm session step --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --efi probe.efi --eject-efi eject.efi --runner-efi session.efi
# After first image exported, operator identifies the correct LabKVM volume and explicitly starts RUN.EFI once.
# Subsequent commands can use newly compiled payloads, with no keyboard input:
lab-kvm session step --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --efi next-probe.efi --eject-efi eject.efi
lab-kvm session show --dir ./run-001
```

The runner accepts only the chosen session ID, exact step/count and fresh nonce; the host checks controller boot and serial, storage generations, size and digest. Each step creates its own immutable local input and separate returned output. It reserves a private local state file under exclusive lock, durably records inflight BEFORE upload, exports once, waits for clean returned state, downloads once and verifies the actual nonce-bound report before advancing. An ambiguous upload/export response or download/verification failure leaves inflight/collecting, and any subsequent step refuses. A confirmed export is persisted as submitted; read-only waiting can be repeated without re-upload or re-export. No recovery of ambiguous mutations or force detach. Even a failed offline creation may leave an image file and require a new directory. No credentials stored in session state.

Default image size is 4 MiB; use --size-mib for larger payloads. The resident runner's default host-managed reconnect budget is 600 attempts plus driver time; choose 10–1800 with --reconnect-attempts at init. Host return timeout is separate and does not extend runner wait. Arbitrary user EFI payloads must follow the exact nonce report protocol and return normally. These markers are not a cryptographic signature. Do not run untrusted EFI. Host orchestration tests model the remote transport; physical integrated test not yet performed.

Use `--result-file RESULT.TXT` (repeat for additional explicitly named files) to collect actual payload output; see [result artifacts](result-artifacts.md).

## Split submission and collection

For an agent that cannot keep a CLI invocation open during the initial operator launch, use `session submit` with the same arguments as step (except return timeout), then `session collect --dir ... --url ... --ca ... --token-file ... --wait 60`. A submitted/export-pending or submitted/exported response is not a report and does not advance the step. Only a verified returned report advances it. The original blocking step remains available as a convenience; a timeout returns submitted instead of resending anything. The initial approval requires exact serial and boot ID from status. URL and CA file SHA-256 are pinned; changing either fails closed. Optional --first-generation lets the operator skip numbers consumed by incomplete previous-boot SD files. The first actual eject helper digest is pinned across steps. This is local schema v3; no migration of v1 states. Keep private state outside Git. Only one authorized API consumer may use the controller; local locking is not a distributed lease.

Review #37: recovery from a collecting-phase failure remains intentionally manual and deferred until physical evidence. Do not resume uncertain upload/export, re-run payload, overwrite output, clear the journal or auto-advance. The first test uses physical keyboard to launch RUN.EFI: remote HID is unavailable during writable export.
