# Physical-session diagnostics (LK-LOG0)

The managed T-Embed Plus console remains disabled (UART GPIO43/44 shared with nRF24, USB OTG is the target-facing composite device). Do not connect a UART adapter or enable a second console. The structured log is not a general ESP-IDF text log.

## Device log

Task-context event producers append fixed-size records under one short critical section. No SD/flash writes, dynamic allocation, strings from input, or USB transfer contents in the ring. 512 x 32-byte records (16 KiB plus counters). ISR USB reset/unplug notification is recorded when the existing deferred owner service consumes it; several notifications can coalesce. No logging of each sector or HID report; HID state transitions and requests record no modifier/key bytes.

GET /v1/logs uses the existing certificate-verified HTTPS server and bearer authentication, no request body. Optional X-LabKVM-After header is canonical decimal last sequence (default 0). Response v1: serial, boot_id, oldest, latest, lost, next, uptime_us, heap_free, heap_min, events. Up to 16 events per page; no clearing, mutation or replay. Lost counts overwritten events strictly after the requested cursor; sequences restart at 1 on a new boot. A cursor ahead of latest is 409; malformed cursor 400; unauthorized 401. Always bind a nonzero cursor to the observed boot ID on the client. A read may be delayed or fail during synchronous upload/download; don't run an independent continuous poller concurrently with the normal API consumer. Collect between operations. The returned heap metrics are total current/minimum free heap from ESP-IDF, not a proof of absence of fragmentation or leaks.

Each event has seq, us (monotonic microseconds since boot, not UTC), event, generation (0 if not applicable), value (event-dependent unsigned 32-bit). Meaning:
- boot: ESP reset reason enum; sd.mount/net.start/journal.open_error: ESP error code (0 success); journal.open: dirty flag; journal.dirty/clean: successful commit; journal.error: attempted dirty flag on ambiguous commit.
- storage.*: transition to named phase, value image bytes (zero on boot); generation is requested generation or initial journal generation. upload.received/incomplete and download.complete/incomplete: bytes accepted by application/sent to transport, respectively, not proof the peer received them; refusals: zero.
- stage.write_us: sum of fwrite durations for both files (not network receive); stage.sync_input_us/sync_output_us: each flush/fsync/close; stage.hash_input_us/hash_output_us: each readback + SHA-256; durations saturate at uint32 max; stage.error 1 append, 2 final verification. A failed operation may lack later timings.
- msc.sync: successful sync duration us. msc.eject_begin: accepted request entered prepare; msc.eject_prepared: prepare succeeded, pending set (RW stream synced and closed); msc.eject_complete_cb: matching completion callback, not proof of receipt of CSW; journal.clean is separate. msc.eject_abort/error: pending abort/preparation failure. usb.reset_or_unplug is a serviced deferred notification, not an electrical measurement; mount/umount/suspend/resume are TinyUSB callbacks.
- hid.arm: lease duration ms; hid.state: phase bits 0..7, result bits 8..15, armed bit 16, connected bit 17; accepted/refused key and disarm-requested are event only (no keystrokes). wifi.disconnected: ESP reason; other wifi events value zero, no SSID/IP/password.
- All unspecified values zero. No physical timing claims from emulator.

## Operator collection

From the exact candidate checkout, with existing private WORK, URL and provisioned files, enable optional host metadata trace for the same shell in which the session commands run:

~~~sh
umask 077
mkdir -p "$WORK/logs"
export LABKVM_TRACE_FILE="$WORK/logs/host.jsonl"
~~~

The trace is append-only, private regular file owned by the operator. It records wall UTC, host monotonic time, operation IDs, allowlisted endpoint/identity/generation/state/bytes, elapsed duration and outcome, not credentials, key contents, arbitrary request/response data or output paths. A logging failure warns and does not change the original operation's result. It is not a transactional audit log; a killed process can leave an unmatched start record. Status and receipts remain authoritative.

At the first successful authenticated status, after each submit/collect boundary (or after a recoverable error), and before any deliberate shutdown permitted by the runbook, save a fresh snapshot:

~~~sh
PYTHONPATH=host python3 -m lab_kvm.diagnostics \
  --url "$URL" --ca "$WORK/private-device/device.pem" \
  --token-file "$WORK/private-device/token.txt" \
  --output "$WORK/logs/device-01.jsonl"
~~~

Choose a new filename on every invocation; never overwrite. No extra API consumer during active upload/download, no automatic retry. A snapshot collects a bounded high-water mark, validates all pages and identity, and records lost count; duplicate records across snapshots can be matched by boot_id + seq. For an incremental collection pass --after LAST_SEQ --boot-id BOOT_ID from the preceding snapshot. If boot changes, save the new boot from cursor zero in a new file; unsaved old-boot events are gone. If networking fails entirely, retain host trace and existing snapshots, wait for the safe same-boot recovery prescribed by the runbook; no reset, flash, retry of mutation or media change just to get logs.

Also retain host session state and verified EFI reports, target BIOS/version, observed times and USB enumeration. All physical logs private: review and redact identifiers or any unexpected data before sharing; never send raw flash/NVS/keys. This logger does not persist across power loss and cannot collect boot failures before networking. Physical behavior and RAM/latency overhead still require the intended-Mac candidate gate and actual device validation.
