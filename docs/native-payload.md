# Native x64 EFI payload SDK

The small freestanding C interface in uefi/payload.h and payload.c builds using LLVM clang and lld-link without GNU-EFI, a Linux VM, or a C runtime. It is intentionally not a general UEFI SDK. Existing runner/eject artifacts remain independent; obtain them from the validated CI build. On macOS, with LLVM and LLD installed (e.g. `brew install llvm lld` — LLD is now a separate Homebrew formula), compile a trusted source file:

```sh
python3 uefi/build_native.py --source uefi/probe_native.c --output /private/new-probe.efi --clang "$(brew --prefix llvm)/bin/clang" --lld-link "$(brew --prefix lld)/bin/lld-link"
```

The example efi_main calls labkvm_payload_run with a callback. The callback receives exact nonce and firmware/block geometry, and writes result files via labkvm_result_write. The helper validates the loaded writable removable superfloppy, actual LabKVM USB identity and TARGET.TXT, nonce, absence of an old report, and then calls the payload once. Explicit root-level 8.3 files only, no control/executable names, no overwrites, 16 files, 8 MiB/file and 32 MiB total. Any result-write failure latches failure even if the caller ignores it. The completion report is written last, then root is closed and BlockIo flushed; EJECT.EFI separately supplies the real ownership barrier. The callback is trusted code with full UEFI privileges; this is not a security sandbox or permission to write BIOS/internal disks.

The build script refuses overwrite, uses temporary objects and validates PE32+ x64 subsystem, no imports and base relocations. The CI builds the hardware identity version and tests an independently compiled QEMU-identity variant as the second dynamically chosen payload in the host-to-OVMF feedback experiment. Simulator-only binaries are not hardware artifacts. The separate macOS native build/FAT smoke job records actual machine, LLVM/LLD versions, PE checks and roundtrip hashes; see the live roadmap for observed outcomes. This remains BUILD/FAT evidence, not EFI execution on Mac or validation of the intended operator Mac. Native source can use the provided ABI or extend it explicitly after checking the UEFI specification.

Host protocol regression tests exercise the production library with fake UEFI handles: correct output, wrong USB identity, preexisting completion marker, invalid/reserved/executable/traversal names, duplicate results, oversized writes, short writes, flush/close failures, callback failure and zero-byte output. A failed result write is latched even if the callback returns success. A root or block flush failure after writing the marker returns an error, preventing the runner from ejecting; a marker is not a handoff proof. These are mock protocol tests; actual OVMF feedback execution is separate.

The offline smoke command builds a real probe and eject helper, checks x64 PE/COFF, verifies overwrite refusal, and round-trips both EFI files in a disposable 4 MiB FAT image even with spaces in the build path:

```sh
brew install llvm lld mtools
python3 tests/native_build_smoke.py --clang "$(brew --prefix llvm)/bin/clang" --lld-link "$(brew --prefix lld)/bin/lld-link"
```

It does not publish binaries, access hardware or execute EFI. CI uses this command independently of the Linux GNU-EFI and emulator jobs.

## Reproducible native builds

Native Makefile targets and `build_native.py` require LLD with `/Brepro`:
the PE COFF timestamp is derived from the executable hash rather than wall
time. The Makefile tracks the native linker flags so existing objects are
relinked when the recipe changes. A separate native compile stamp tracks the
compiler command, shared flags, additional preprocessor flags and per-variant
flags; all five Makefile objects are rebuilt when those inputs change. The
regression also exercises incremental rebuilds, including unchanged and
restored compile inputs. The regression builds five native binaries
(release eject and probe, three simulator-only variants) in separate clean
directories, waits at least two seconds between build starts, validates each
PE image and compares the complete bytes:

```sh
python3 tests/native_repro.py
```

On macOS pass the same explicit Homebrew tool paths as the smoke command.
The regression records the actual compiler/linker versions and SHA-256
digests. Reproducibility is scoped to the same toolchain and inputs, not
across toolchain versions or different source content. Release artifacts
with changed bytes require a new candidate identity and the exact intended
Mac preflight. Previously gated historical artifacts are not replaced.
