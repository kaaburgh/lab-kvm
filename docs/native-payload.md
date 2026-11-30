# Native x64 EFI payload SDK

The small freestanding C interface in uefi/payload.h and payload.c builds using LLVM clang and lld-link without GNU-EFI, a Linux VM, or a C runtime. It is intentionally not a general UEFI SDK. Existing runner/eject artifacts remain independent; obtain them from the validated CI build. On macOS, with LLVM already installed (e.g. Homebrew llvm), compile a trusted source file:

```sh
python3 uefi/build_native.py --source uefi/probe_native.c --output /private/new-probe.efi --clang "$(brew --prefix llvm)/bin/clang" --lld-link "$(brew --prefix llvm)/bin/lld-link"
```

The example efi_main calls labkvm_payload_run with a callback. The callback receives exact nonce and firmware/block geometry, and writes result files via labkvm_result_write. The helper validates the loaded writable removable superfloppy, actual LabKVM USB identity and TARGET.TXT, nonce, absence of an old report, and then calls the payload once. Explicit root-level 8.3 files only, no control/executable names, no overwrites, 16 files, 8 MiB/file and 32 MiB total. Any result-write failure latches failure even if the caller ignores it. The completion report is written last, then root is closed and BlockIo flushed; EJECT.EFI separately supplies the real ownership barrier. The callback is trusted code with full UEFI privileges; this is not a security sandbox or permission to write BIOS/internal disks.

The build script refuses overwrite, uses temporary objects and validates PE32+ x64 subsystem, no imports and base relocations. The CI builds the hardware identity version and tests an independently compiled QEMU-identity variant as the second dynamically chosen payload in the host-to-OVMF feedback experiment. Simulator-only binaries are not hardware artifacts. macOS build has not yet been executed; Linux clang/lld and OVMF are the CI validation environment. Native source can use the provided ABI or extend it explicitly after checking the UEFI specification.

Host protocol regression tests exercise the production library with fake UEFI handles: correct output, wrong USB identity, preexisting completion marker, invalid/reserved/executable/traversal names, duplicate results, oversized writes, short writes, flush/close failures, callback failure and zero-byte output. A failed result write is latched even if the callback returns success. A root or block flush failure after writing the marker returns an error, preventing the runner from ejecting; a marker is not a handoff proof. These are mock protocol tests; actual OVMF feedback execution is separate.
