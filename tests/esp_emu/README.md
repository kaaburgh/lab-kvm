# Firmware-in-the-loop tests (SIM)

On Debian 13 amd64 with Python 3.12+, mtools, dosfstools, openssl and cryptography, run:

```sh
python3 -m venv --system-site-packages /tmp/labkvm-venv
/tmp/labkvm-venv/bin/python tests/esp_emu/prepare_ci.py \
  --repo "$PWD" --artifact /path/to/managed-artifact \
  --commit "$(git rev-parse HEAD)" --work /tmp/labkvm-esp-emu-ci
```

The work directory must not exist. Use the exact managed artifact for the checked-out commit. The preparation pins the upstream release archive, executable, source archive, NVS generator and wheel by SHA-256; it refuses mismatches. It downloads official inputs (no binary redistribution), verifies the candidate artifact, creates disposable synthetic flash/SD/TLS material and starts only loopback services. Optional `--offline /path/to/unpacked/labkvm-esp-emu` supplies the exact pinned upstream inputs for an archive reproduction (still verifies the requested artifact commit, but archive source is not necessarily a Git checkout). `--workers 4` etc. measure isolated parallel sessions; `--mode boot` is the shorter HID/no-medium check.

The full session client uses real USB control/bulk/interrupt transfers and the actual host session with non-executable synthetic EFI fixtures. It writes nonce-bound synthetic report bytes via MSC and verifies the returned image; no EFI execution here. See docs/esp-emu-validation.md for independent actual OVMF evidence and known limitations. No physical target, no automatic replay or raw generated flash/SD/credentials in Git or CI artifacts. The ephemeral port reservation has a release-before-bind race. The scripts intentionally preserve the tested local prototype; future maintainability/refactoring must retain the evidence gates.
