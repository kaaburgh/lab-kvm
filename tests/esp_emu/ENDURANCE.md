# Optional endurance and fault runs (LK-EMU5)

The current long test is a separate manual workflow **Optional exact-artifact endurance**, not tied to a PR number and not part of default Firmware build. Once the workflow is on the default branch, dispatch with exact candidate SHA, both artifact IDs and both ZIP SHA-256 values. The operator must select matching CI artifacts. Downloads are restricted to this repository; digest or candidate manifest mismatch, absent/expired artifact, or checkout mismatch fails. No silent rebuild. Normal candidate CI exercises published EFI separately and runs all 13 firmware-only fault cases plus two EN variants in five esp-emu-faults shards using the same-workflow managed artifact. Each case provisions its own fresh synthetic board and independently verifies SD after shutdown; no physical access or replay. For the historical Mac-tested candidate, the values were:

- candidate SHA: 8b20e70f57be843d39a5136ea3698fb0c135c761
- managed artifact ID: 15590817980, ZIP SHA-256: efc068ca72c6ada3610d7eaa18b098f037d9d9f8118cf515c92b9efbdb6a02d5
- EFI artifact ID: 15589624584, ZIP SHA-256: cc4db3f5ca141c3b2d8838b8421a625b2152adcbced8f0df80f6fefaade68d29

Historical IDs expire; use retained verified ZIPs for local reproduction. The manual workflow's execution is not yet demonstrated after the refactor.

## Local disposable simulator

Set RESEARCH_REPO to the research checkout, CANDIDATE_REPO to an exact candidate checkout, CANDIDATE_SHA to its verified full SHA, MANAGED and EFI to extracted verified artifact directories and WORK to an absent absolute path. Install requirements from the emulator README, mtools, dosfstools, clang/lld, QEMU/OVMF and use a Python environment. Run:

```sh
python3 "$RESEARCH_REPO/tests/esp_emu/prepare_ci.py" \
  --repo "$CANDIDATE_REPO" --artifact "$MANAGED" \
  --commit "$CANDIDATE_SHA" --work "$WORK" --prepare-only
for file in ovmf_first.py ovmf_bootstrap.c long_verify.py verify_media.py \
  stress_faults.py boot_diagnostics.py net_proxy.py usbredir_probe.py verify_profile.py; do
  cp "$RESEARCH_REPO/tests/esp_emu/$file" "$WORK/$file"
done
export PYTHONPATH="$WORK/src/host:$WORK/upstream/tools:$WORK/wheels"
python3 "$WORK/ovmf_first.py" --work "$WORK" --efi-artifact "$EFI" \
  --icount shift=0,sleep=on --count 20 --wall-budget 3600 --emu-timeout 4000
python3 "$WORK/long_verify.py" "$WORK/results/long20" --require-complete
python3 "$WORK/stress_faults.py" --work "$WORK" --tag fault
python3 "$WORK/stress_faults.py" --work "$WORK" --tag en --en-cycle --case dirty-reset --case clean-reset
python3 "$WORK/boot_diagnostics.py" --work "$WORK" --tag boot --workers 2
```

All cases provision fresh private simulated boards. No hardware, no automatic replay or journal clearing. The harness stop-file requests a boundary stop between verified reports, returns 2, and never starts another mutation; SIGTERM is failure, not a clean stop. Production deadlines remain unchanged. After a partial upload, explicit new unused generation requires observed idle state and operator decision; after full SD, operator recovery/cleanup is necessary. The pinned BOT reset test requires the matching successful stale eject CSW, no returned transition, then TUR/no-medium and quarantine. Chip/bus eject callback execution before reset is inferred from control-transfer ordering, not directly observed. HID polling drains and checks before intentional resets and close; unexpected transfer status or exception fails the case. Do not equate EN/reset with electrical power loss or TCP cut with AP association loss.

Profiling uses the same session and bench code, not copies. From the prepared work tree:

```sh
python3 "$WORK/bench.py" 2 --tag profile-pair --batch-size 5000 50000 --profile
python3 "$WORK/verify_profile.py" profile-pair
```

One batch size applies to all workers or provide one per worker; no default changed. Timing varies by runner and is not physical throughput. Profile observations do not log credentials or payload bytes; these are synthetic USB-host reports.

For retained exact historical CI evidence ZIPs, use verify_endurance_archive.py with the corresponding ZIP SHA-256. It verifies included result bytes, nonce/digest chain and runtime logs only, not raw SD images. The live long verifier instead reads actual SD copies after every simulator process has stopped.
