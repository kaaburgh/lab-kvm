# Host session orchestration (experimental)

Only after the board/recovery/physical compatibility gates and explicit operator approval. The CLI never injects keys and never selects a Shell mapping.

```sh
lab-kvm session init --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --serial SERIAL --count 3
lab-kvm session step --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --efi probe.efi --eject-efi eject.efi --runner-efi session.efi
# After first image exported, operator identifies the correct LabKVM volume and explicitly starts RUN.EFI once.
# Subsequent commands can use newly compiled payloads, with no keyboard input:
lab-kvm session step --dir ./run-001 --url https://BOARD --ca CA.pem --token-file TOKEN --efi next-probe.efi --eject-efi eject.efi
lab-kvm session show --dir ./run-001
```

The runner accepts only the chosen session ID, exact step/count and fresh nonce; the host checks controller boot and serial, storage generations, size and digest. Each step creates its own immutable local input and separate returned output. It reserves a private local state file under exclusive lock, durably records inflight BEFORE upload, exports once, waits for clean returned state, downloads once and verifies the actual nonce-bound report before advancing. An ambiguous timeout/crash/failure leaves inflight, and any subsequent step refuses; inspect state/device and use an explicit recovery procedure (not implemented). There is no resume or force detach. Even a failed offline creation may leave an image file and require a new directory. No credentials stored in session state.

Default image size is 4 MiB; use --size-mib for larger payloads. The resident runner's reconnect budget is 120 attempts plus driver time; prepare the next payload promptly. Host return timeout is separate and does not extend runner wait. Arbitrary user EFI payloads must follow the exact nonce report protocol and return normally. These markers are not a cryptographic signature. Do not run untrusted EFI. Host orchestration tests model the remote transport; physical integrated test not yet performed.

Use `--result-file RESULT.TXT` (repeat for additional explicitly named files) to collect actual payload output; see [result artifacts](result-artifacts.md).
