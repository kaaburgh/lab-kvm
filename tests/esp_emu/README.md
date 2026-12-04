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

## Real OVMF feedback (separate SIM job)

In addition to the packages above, install GCC, libc6-dev, make, binutils, GNU-EFI, clang, lld, qemu-system-x86, qemu-system-modules-spice and ovmf on Debian 13 amd64. Record installed package versions (the independently tested baseline is QEMU 10.0.13, OVMF 2025.02, GNU-EFI 3.0.18); distro security updates may change them. Run:

```sh
/tmp/labkvm-venv/bin/python tests/esp_emu/run_ovmf.py \
  --repo "$PWD" --artifact /path/to/managed-artifact \
  --commit "$(git rev-parse HEAD)" --work /tmp/labkvm-ovmf-ci \
  --efi-artifact /path/to/uefi-artifact
```

This reuses candidate preparation and the SHA-256-pinned emulator, uses the exact published Ubuntu RUN.EFI, EJECT.EFI and native first probe from the same-workflow release artifact (use `--rebuild-efi` instead only for a separately identified source/ABI experiment), and boots QEMU TCG with actual USBredir. A separate read-only simulator bootstrap disk launches RUN.EFI from the exactly identified LabKVM USB device once. Default is two real EFI programs (4/8 MiB), the second compiled only after the first verified report; `--single` is a narrow first-cycle test. The final independent verifier reads SD copies only after all simulator processes exit and checks both receipt digests, NONCE/REPORT/RESULT bytes and input EFI files independently on SD; boot/launch logs and bridge-reported reset/configuration counts are separate evidence. `--offline`, `--qemu`, `--ovmf-code` and `--ovmf-vars` support an existing private package root. The work directory must be fresh, short, colon/comma-free. GNU-EFI 3.0.18 uses MS ABI; override EFI_ABI_FLAGS only to match your installed library. QEMU virtual clock is deliberately fixed to `-icount shift=0,sleep=on` for the tested topology. The historical wall-clock descriptor timeout during staging remains an open physical liveness risk. The package setup and the physical device are never modified.

The adapter is an experimental full-speed USBredir subset, not a general server. Initial real reset uses cosim release/reclaim with configuration 0 verified; configured reset and in-flight/unknown cancellation fail closed. No direct FAT mutation, QMP medium injection, automatic replay or remote HID while writable exported; the initial simulator launcher is not a physical or HID-driven launch. No generated full flash, SD, TLS private data or binaries are published. Exact source from the runtime evidence archive is retained (four matching Git blob hashes); historical source comments refer to the initial prototype. See the roadmap and docs/esp-emu-validation.md for evidence and outstanding limitations.

The OVMF job also runs the independent protocol boundary fixture on seven fresh virtual boards after the positive session: configured reset must disconnect, cancellation of a descriptor ID reused by a different operation must disconnect, and a nonconforming raw SET_CONFIGURATION must not bypass configuration state accounting. A late cancellation of an already-completed descriptor is permitted. The observed raw-control bypass in the original prototype is refused for all standard request codes 5/9/11 regardless of malformed direction or recipient. Worker STOP drains the outstanding transfer before ACK; deterministic lifecycle tests exercise failure and STOP/START serialization. These tests are simulator protocol boundaries, not claims about physical USB reset recovery.

```sh
/tmp/labkvm-venv/bin/python tests/esp_emu/bridge_boundary.py --work /tmp/labkvm-ovmf-ci
```

This command uses an existing prepared tree; each case requires its own absent result directory, and no existing session is replayed.


## Optional larger firmware-only media tests

After preparing an isolated tree, run its bench.py with a fresh tag, e.g.:

```sh
/tmp/labkvm-venv/bin/python /tmp/labkvm-esp-emu-ci/bench.py 1 --tag sixteen --size-mib 16 --outer-timeout 1200
/tmp/labkvm-venv/bin/python /tmp/labkvm-esp-emu-ci/bench.py 1 --tag thirtytwo --size-mib 32 --outer-timeout 1200
```

Default CI remains 4 MiB. The outer wall budget only controls test/emu lifetime, not production transfer timeouts. Both 16 and 32 MiB passed locally with full USB reads and exact returns; 64 MiB real-emulator path unverified, may exceed production deadline in emulation. In offline extracted environments ensure mtools and mkfs.fat are on PATH. The test writes synthetic reports, not EFI execution. Separately, the OVMF CI now checks one real authenticated HID key and neutral release reaching ConIn on an idle virtual board; no writable media or QMP input. Remote HID outcome is distinct from the locally verified probe.
