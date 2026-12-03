# Optional endurance job (LK-EMU5)

The job in the existing Firmware build workflow is confined to the stacked research PR; it does not change the already Mac-validated physical candidate. It uses the two original artifact ZIPs by ID and SHA-256, checks out their exact merge SHA, and prepares the pinned emulator. It fails if the historical artifacts expire instead of replacing them with newly built binaries. It uses the exact CI native first probe, resident runner and eject; subsequent EFI payloads depend on the verified previous report. Full acceptance is 20 real steps and independent offline SD/receipt verification. The job may take longer than a local 30-minute budget. Normal candidate CI remains short. This is simulator-only, never an install/physical approval.

The runner has a separate outer emulator lifetime and a soft wall budget with a conservative minimum remaining time before starting a new generation. An absent stop-file can be created by an operator to request a boundary stop. A boundary stop exits 2 and is not full completion; a signal during an active step is a failed/incomplete run, never an instruction to replay. The verifier accepts partial evidence by default; pass --require-complete for CI to require all requested steps. Always verify only after processes have exited. These are harness controls, not production timeout changes.

Local phase-profile scripts are exact tested variants. Prepare a disposable tree with the two acquisition bundles and exact CI managed/UEFI ZIPs as described in docs/esp-emu-robustness.md. Copy setup_candidate.py as setup.py and the profiling scripts into that work tree. From it, with mtools and mkfs.fat on PATH, run `python3 profile_batches.py 3 --tag batch-test`, `python3 profile_small_batches.py 3 --tag small-batch-test`, or `python3 profile_detail.py 1 --tag detail-profile`. Each tag must be fresh. After the processes stop, run `python3 verify_profile.py batch-test small-batch-test detail-profile` for the actual SD checks. These are firmware-only synthetic-report tests, not EFI execution. Do not run with assertions disabled or on hardware. Batch values are experimental and no default changes were made.

The remote 20-step job explicitly allows a 3600-second soft start budget and 4000-second simulator lifetime within a 75-minute job. This accommodates the measured slower runners (roughly 125–159 s per step); the local smoke defaults remain shorter. None of these settings changes the production HTTP/EFI timeouts or the first physical session requirements.


## Reproduce the local robustness checks

Use a fresh disposable Linux amd64 tree and the original verified candidate artifacts. For an online preparation, set RESEARCH_REPO to the research checkout containing these scripts, CANDIDATE_REPO to the exact original merge checkout 8b20e70f57be843d39a5136ea3698fb0c135c761, MANAGED to the absolute path of the extracted original managed artifact (verify original ZIP SHA-256 first), and WORK to an absent, short absolute path. Install the same requirements as prepare_ci.py (including mtools and dosfstools); use an isolated Python environment.

```sh
python3 "$RESEARCH_REPO/tests/esp_emu/prepare_ci.py" \
  --repo "$CANDIDATE_REPO" --artifact "$MANAGED" \
  --commit 8b20e70f57be843d39a5136ea3698fb0c135c761 \
  --work "$WORK" --prepare-only
ln -s "$MANAGED" "$WORK/candidate-managed"
cp "$RESEARCH_REPO/tests/esp_emu/setup_candidate.py" "$WORK/setup.py"
for file in stress_faults.py boot_diagnostics.py net_proxy.py usbredir_probe.py; do
  cp "$RESEARCH_REPO/tests/esp_emu/$file" "$WORK/$file"
done
export PYTHONPATH="$WORK/src/host:$WORK/upstream/tools:$WORK/wheels"
python3 "$WORK/stress_faults.py" --work "$WORK" --tag fault
python3 "$WORK/stress_faults.py" --work "$WORK" --tag en --en-cycle --case dirty-reset --case clean-reset
python3 "$WORK/boot_diagnostics.py" --work "$WORK" --tag boot --workers 2
```

All cases use fresh result directories and private loopback endpoints; no physical board. The seven original fault cases and two EN variants passed with independent SD checks, as did seven boot diagnostic cases. For the offline archive path use the previously verified preparation tree, pinned artifacts and PATH to extracted mtools/mkfs.fat as described in the robustness evidence. The fault suite generates synthetic USB-host reports; it does not execute EFI. EN is modeled chip-enable, not physical power loss. Header-only upload may close before response; verifier distinguishes that from actual HTTP status. No mutation replay or journal clearing.

For the actual 20-generation CI evidence ZIP, independently inspect its included reports and logs (not raw SD images):

```sh
python3 tests/esp_emu/verify_endurance_archive.py /path/to/labkvm-endurance-20-evidence.zip --sha256 49d38e9f52e3f631e31fadecfff40e15a7866819d71569d8cea5078aff911784
```

The exact historical job completed 20/20; later commits may rerun the optional job. Prior successful evidence is bound to the original artifact, not a claim that later candidate source has been validated. Physical #39 remains unchanged.
