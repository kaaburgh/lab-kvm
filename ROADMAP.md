# LabKVM live roadmap

Priority revision 2026-11-30: structured EFI reports and storage/HID are the critical path. Video capture is optional and lower priority; it is not a gate for report-driven M4. Evidence labels: SOURCE, MOCK, BUILD, SIM, PHYSICAL. No physical validation yet. Software validation below is scoped to the integrated development branch; open PRs are not claimed merged. Historical CI failures are retained but superseded by later successful exact-scope runs.

Parallel software-validation lane (2026-12-01): LK-EMU0–LK-EMU4 target the real firmware with esp-emu; prioritize the nominal report-driven path over fault injection or emulator development. This is complementary SIM evidence, not a new prerequisite for the first physical session or LK-M2B3. If a physical session is available, retain the first 4 MiB physical report as the highest-priority milestone. No operator procedure or hardware safety gate changes.

### LK-M0 — Architecture and source audit
- **Status:** Completed (contract scope)
- **Depends on:** none
- **Evidence:** SOURCE, see [research](docs/research.md) and [architecture](docs/architecture.md).
- **Acceptance:** select provisional stack and explicit hardware gates; unresolved license/board/media behavior remains in follow-ups.

### LK-M1A — Host capture CLI
- **Status:** Completed (contract scope)
- **Depends on:** LK-M0
- **Evidence:** MOCK/BUILD: [CI run 46440912053](https://github.com/kaaburgh/lab-kvm/actions/runs/46440912053) passed all four macOS/Linux Python matrix jobs and Linux real synthetic FFmpeg frame; physical AVFoundation/HDMI verification remains LK-M1B. See [host capture](docs/host-capture.md).
- **Acceptance:** device listing and one PNG via FFmpeg AVFoundation, explicit selector, timeout, atomic output, mock tests and Linux synthetic frame.

### LK-M1B — Real capture baseline
- **Status:** Blocked on target evidence
- **Priority:** Low
- **Depends on:** LK-M1A
- **Acceptance:** screenshots of BIOS and Shell, 20 captures, latency/failure log; no guessing about black/no-signal frames.

### LK-M2A — Boot HID firmware
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M0
- **Slice budget:** 4/4; neutral boot keyboard, bounded key engine, HTTPS control, provisioning and protocol integration validation. Split final slice because credentials/partition provisioning and replay/security tests need separate review.
- **Evidence:** BUILD: [CI 46442030696](https://github.com/kaaburgh/lab-kvm/actions/runs/46442030696) passed descriptor test and ESP32-S3 build; dependency lock recovered from build log; see [firmware development](docs/firmware-development.md). BUILD/MOCK: [CI 46458092080](https://github.com/kaaburgh/lab-kvm/actions/runs/46458092080) passed descriptor, ownership and key engine tests and ESP32-S3 build. Key engine integrated with neutral-only polling. See [key engine](docs/key-engine.md). BUILD/MOCK: [CI 46461135912](https://github.com/kaaburgh/lab-kvm/actions/runs/46461135912) passed firmware build and real local TLS/NVS integration; provisioned hardware pending. See [network control](docs/network-control.md).
- **Acceptance:** pinned ESP-IDF/TinyUSB build, separate Boot keyboard descriptor, neutral report safety, authenticated network API, simulated protocol tests; target validation separate.

### LK-M2B0 — Offline backup verification and physical preflight
- **Status:** Implemented, validation incomplete
- **Priority:** Critical
- **Depends on:** LK-M2A
- **Evidence:** [CI 46478937853](https://github.com/kaaburgh/lab-kvm/actions/runs/46478937853) — BUILD/MOCK: offline backup verification tests passed in UEFI workflow; physical source and recovery not verified. Historical source/evidence: SOURCE: offline two-read verification tool; explicit board/power gate and safe operator handoff. No device accessed.
- **Acceptance:** two independent private full flash snapshots, identical size and SHA-256, reject alias/blank/changed input; tool tests. Physical source identity, security flags and restore still operator evidence.

### LK-M2B1 — Verified managed firmware artifact
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M2B0, LK-M3B10
- **Evidence:** BUILD: [CI 46491304408](https://github.com/kaaburgh/lab-kvm/actions/runs/46491304408) successfully packaged and verified actual managed build after path fix. SOURCE: separate managed CI artifact with exact partition table, SDK config and file digest verification. See [managed artifact](docs/managed-artifact.md).
- **Acceptance:** actual managed artifact generated and offline verified in CI; reject default config, changed file and unexpected partitions; no physical flash authorization.

### LK-M2B2 — Final offline physical-session candidate
- **Status:** Implemented, validation incomplete
- **Priority:** Critical
- **Depends on:** LK-M2B0, LK-M2B1, LK-M4F
- **Evidence:** SOURCE: exact first-session procedure, offline initial flash-input map and real IDF/NVS integration test, USB descriptor provisional 500 mA and HID input gating correction. TI charger and vendor sources reviewed. Managed Plus disables console and reserves nRF24 CS44/CE43 inactive; actual installed expansion and ROM behavior remain unverified. Physical power, revision, full backup and actual restore remain unverified.
- **Acceptance:** candidate CI builds/artifacts and offline plan tests; operator follows read-only first gate. No experimental flash until explicit recovery and electrical approval. See [first physical session](docs/first-physical-session.md).

### LK-M2B — Board and backup + HID hardware
- **Status:** Blocked on target evidence
- **Depends on:** LK-M2A, LK-M2B0, LK-M2B1, LK-M2B2
- **Acceptance:** verified flash backup, revision/power path, BIOS F2/DEL, Shell typing, no stuck keys; both targets.

### LK-M3A — Image lifecycle and media probe
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Slice budget:** 2/2; real FAT and EFI probe, then ownership state machine and fault tests.
- **Evidence:** SIM: [CI 46457165258](https://github.com/kaaburgh/lab-kvm/actions/runs/46457165258) verified two nonce reports via independent OVMF USB-storage boots. Follow-up tightens simulator shutdown to require successful flush. See [UEFI report](docs/uefi-report.md). SIM: [CI 46457716215](https://github.com/kaaburgh/lab-kvm/actions/runs/46457716215) also passed the stricter probe shutdown test. BUILD/MOCK: [CI 46457716068](https://github.com/kaaburgh/lab-kvm/actions/runs/46457716068) passed the compiled C ownership/fault tests and firmware build; no journal, USB or SD backend. See [media state](docs/media-state.md).
- **Depends on:** LK-M0
- **Acceptance:** host-side FAT image tooling; exclusive ownership state machine, recovery/fault tests; minimal EFI probe writes and flushes nonce report; no actual target required for first slice.

### LK-M3B0 — Native TinyUSB composite feasibility
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M0
- **Evidence:** source inspection of esp_tinyusb 2.0.0 and native TinyUSB 0.21.0~6; direct stack migration with empty removable LUN, separate boot interfaces. BUILD: [CI 46460240639](https://github.com/kaaburgh/lab-kvm/actions/runs/46460240639) compiled/linked firmware and passed descriptor test, then correctly rejected lock drift; resolved lock committed. See [native composite](docs/native-composite.md).
- **Acceptance:** native stack build, descriptor checks, no storage access while medium absent; physical enumeration tracked separately.

### LK-M3B1 — File-backed read-only media foundation
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3A, LK-M3B0
- **Evidence:** BUILD/MOCK: [CI 46461657849](https://github.com/kaaburgh/lab-kvm/actions/runs/46461657849) passed real-file tests and ESP32-S3 build. See [file backend](docs/file-backend.md).
- **Acceptance:** generation-scoped bounded reads, no write API, close-before-local ownership, fault quarantine, host test and firmware build. SD/MSC integration separate.

### LK-M3B2 — Read-only MSC callback integration
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B1, LK-M3B0
- **Evidence:** BUILD/MOCK: [CI 46462971433](https://github.com/kaaburgh/lab-kvm/actions/runs/46462971433) passed firmware and host validation. SOURCE: actual TinyUSB callbacks connected to file backend; host callback tests with two real temporary files. See [MSC read-only](docs/msc-readonly.md).
- **Acceptance:** no-medium, capacity, bounded reads, write rejection, eject prevention, generation change, disconnect; host tests and firmware build.

### LK-M3B3 — T-Embed Plus SPI SD read-only boot attachment
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B2
- **Evidence:** BUILD/MOCK: [CI 46463630354](https://github.com/kaaburgh/lab-kvm/actions/runs/46463630354) passed firmware and host validation. SOURCE: vendor pin map, opt-in board adapter, default and board build planned in CI. See [board SD](docs/board-sd.md).
- **Acceptance:** compile default and opt-in variants, no implicit format or raw card exposure; hardware verification after board/power/recovery gate.

### LK-M3B4 — Journal-gated writable file backend
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B1
- **Evidence:** BUILD/MOCK: [CI 46463871519](https://github.com/kaaburgh/lab-kvm/actions/runs/46463871519) passed firmware and host validation. SOURCE: real file read/write/sync, journal store contract and fault tests. See [media RW](docs/media-rw.md).
- **Acceptance:** dirty-before-export, bounded writes, sync/close-before-clean, disconnect/failed I/O quarantine, host real-file tests. Persistent journal and USB attachment separate.

### LK-M3B5 — Dedicated NVS lifecycle journal
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B4
- **Evidence:** BUILD/MOCK: [CI 46464496133](https://github.com/kaaburgh/lab-kvm/actions/runs/46464496133) passed firmware and host validation. SOURCE: dedicated partition and single-record NVS adapter, fault simulation, initial partition generation. See [media journal](docs/media-journal.md).
- **Acceptance:** no auto-reset, monotonic dirty/clean transitions, commit failure fail-closed, real generator and firmware build; physical power-loss validation separate.

### LK-M3B6 — Journal-gated writable MSC callbacks
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B2, LK-M3B4, LK-M3B5
- **Evidence:** BUILD/MOCK: [CI 46465023449](https://github.com/kaaburgh/lab-kvm/actions/runs/46465023449) passed firmware and host validation. SOURCE: actual WRITE10/sync/eject integration, reset quarantine, real-file callback test. See [MSC RW](docs/msc-rw.md).
- **Acceptance:** dirty through sync and pending eject, clean only after explicit eject and close/completion, no writes on reset/quarantine, host tests and firmware build.

### LK-M3B7 — Generation-specific input/output image staging
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B4, LK-M3B5
- **Evidence:** [CI 46465555142](https://github.com/kaaburgh/lab-kvm/actions/runs/46465555142) — BUILD: staging firmware build and real-file tests passed after CI retry. Historical source/evidence: SOURCE/HOST: exclusive creation, streaming dual copies, sync and actual SHA-256 re-read; local C test passed for the exact latest blob versions in PR #18 (hashes recorded in evidence). GitHub Actions failed before job steps/logs; full firmware build pending. See [image staging](docs/image-staging.md).
- **Acceptance:** no overwrite, exact length/hash, independent input and output, failed generation cannot publish; host tests and firmware compilation.

### LK-M3B8 — Managed storage owner and SD mounting
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B3, LK-M3B5, LK-M3B6, LK-M3B7
- **Evidence:** [CI 46466491687](https://github.com/kaaburgh/lab-kvm/actions/runs/46466491687) — BUILD: managed SD firmware build passed after CI retry. Historical source/evidence: SOURCE: managed board path, generation reservation, owner-task export mailbox, returned-only download, one-shot staging. See [storage owner](docs/storage-owner.md).
- **Acceptance:** default disabled, exclusive local/USB state, explicit export after neutral, no replay, clean-return-only download; CI and physical tests separate.

### LK-M3B9 — Authenticated image transfer and host CLI
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B8
- **Evidence:** [CI 46467587512](https://github.com/kaaburgh/lab-kvm/actions/runs/46467587512) — BUILD: exact-head firmware and full host matrix 46467587540 passed. Historical source/evidence: SOURCE/MOCK: authenticated generation-scoped streaming upload/export/download; all 3 local host transfer tests passed with exact GitHub blobs. Full firmware CI pending. See [storage HTTP](docs/storage-http.md) and [validation record](docs/storage-validation-2026-11-30.md).
- **Acceptance:** complete exact-size verified stage, explicit export, returned-only atomic download, no mutation replay; firmware build and host tests, physical evidence separate.

### LK-M3B10 — Managed storage service integration
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3B8, LK-M3B9
- **Evidence:** [CI 46470431720](https://github.com/kaaburgh/lab-kvm/actions/runs/46470431720) — BUILD/MOCK: production C storage integration and firmware passed; identical host tree passed full matrix on #18/#20. Historical source/evidence: HOST/MOCK: 3/3 local integration scenarios passed, real 64 MiB files with production service/staging/MSC/journal code and injected NVS/USB boundaries. HID gating strengthened. See [integration evidence](docs/storage-integration.md).
- **Acceptance:** real-file complete two-generation path, failed/dirty/reset cases, no download during export, CI and ESP32-S3 build.

### LK-M3B — Composite USB / MSC implementation
- **Status:** Completed (contract scope)
- **Depends on:** LK-M2A, LK-M3A, LK-M3B0, LK-M3B1, LK-M3B2, LK-M3B3, LK-M3B4, LK-M3B5, LK-M3B6, LK-M3B7, LK-M3B8, LK-M3B9, LK-M3B10
- **Acceptance:** build and tests; removable LUN, no-medium state, generation tracking, bounded I/O; no auto-format.

### LK-M3C0 — Narrow UEFI-side eject feasibility
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3A, LK-M3B6
- **Evidence:** [CI 46471964757](https://github.com/kaaburgh/lab-kvm/actions/runs/46471964757) — BUILD/MOCK: native EFI build and UEFI protocol fault tests passed. Historical source/evidence: SOURCE: EDK2 UsbMassFlushBlocks is a no-op; single-LUN driver stop and exclusive USB IO path inspected. BUILD/HOST: native x64 PE/COFF helper built locally; mock UEFI/BOT fault tests passed. See [UEFI eject](docs/uefi-eject.md).
- **Acceptance:** native helper build, exact loaded-volume identity, no global disconnect, exclusive USB IO after upper protocols gone, explicit sync/eject and CSW verification; OVMF/physical teardown and reconnect still to be tested.

### LK-M3C1 — Eject helper payload integration
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3C0, LK-M3A
- **Evidence:** [CI 46472629779](https://github.com/kaaburgh/lab-kvm/actions/runs/46472629779) — BUILD: FAT/eject payload tests passed; full host matrix 46472629776 passed. Historical source/evidence: SOURCE: optional EJECT.EFI and explicit target marker in offline FAT image, round-trip test and no autoexecution. See [UEFI eject](docs/uefi-eject.md).
- **Acceptance:** reject unpaired or invalid identity, round-trip four files using real FAT, no startup.nsh or fallback boot image; physical execution separate.

### LK-M3C2 — OVMF eject feasibility experiment
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3C0, LK-M3C1
- **Evidence:** [CI 46473210453](https://github.com/kaaburgh/lab-kvm/actions/runs/46473210453) — SIM: actual OVMF eject and negative serial case passed. Historical source/evidence: SOURCE: QEMU removable SCSI disk and descriptor identity inspected; simulator-only probe loads real native helper after report, QMP and negative identity experiment in CI. See [UEFI eject](docs/uefi-eject.md).
- **Acceptance:** actual OVMF driver teardown and successful BOT sync/eject; exact QMP tray event, actual nonce report, wrong identity has no eject; no physical claims.

### LK-M3C3 — Bounded variable image sizes
- **Status:** Completed (contract scope)
- **Priority:** High
- **Depends on:** LK-M3B10, LK-M3C2
- **Evidence:** [CI 46474282186](https://github.com/kaaburgh/lab-kvm/actions/runs/46474282186) — SIM: all five sizes boot/report/eject; firmware 46474282222 passed. Linux host tests passed; macOS matrix queued. Historical source/evidence: SOURCE: exact allowed sizes across offline FAT, transfer, storage service and EFI identity; CI covers every size in OVMF and smaller real-file lifecycle. See [image sizes](docs/image-sizes.md).
- **Evidence (2026-12-02, local SIM):** actual managed firmware eb1c5618 and esp-emu 1.3.0, independent virtual USB host with full sector reads, synthetic nonce report write/readback, sync/eject, stock authenticated HTTPS return and separate SD input/output digest check after shutdown. 16 MiB PASS 333.034 s (full USB read 39.869 s), 32 MiB PASS 655.246 s (80.611 s); fresh default 4 MiB regression PASS 96.194 s (11.417 s). Only outer harness wall budget extended for larger tests; no production timeout changes, no actual EFI execution in these three size tests. Earlier actual OVMF feedback covers 4/8 MiB. 64 MiB verified in prior OVMF and host C integration tests, not yet through real esp-emu USB/TLS; physical throughput unmeasured. Existing Mac host matrix 46850417997 passed. Parameterized harness source retained.
- **Acceptance:** reject unsupported lengths, no partial download, actual capacity and same-size returned image; physical performance separate.

### LK-M3C4 — OVMF same-session targeted reconnect
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3C2, LK-M3C3
- **Evidence:** [CI 46474890056](https://github.com/kaaburgh/lab-kvm/actions/runs/46474890056) — SIM: two different images, one boot, no device removal or reset; actual reports verified. Historical source/evidence: SOURCE: resident simulator-only EFI app, original USB handle reconnect, QMP medium replacement only after guest eject; two different image sizes and nonces. CI pending.
- **Acceptance:** two verified reports, eject/insert/eject event order, no reset or USB-device removal. Simulator only; no HID or physical compatibility claim.

### LK-M3C5 — Explicit resident EFI runner
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3C4
- **Evidence:** [CI 46476036184](https://github.com/kaaburgh/lab-kvm/actions/runs/46476036184) — SIM: 20/20 generations plus negative wrong-step case, actual reports and QMP events. Historical source/evidence: SOURCE: explicit first-image RUN.EFI, bounded 1–20 step session manifest, same interface/serial, exact sequential step and unique nonce, no replay; production logic tested with QEMU identity build. See [resident runner](docs/resident-runner.md).
- **Acceptance:** 20 generations in one OVMF boot and negative wrong-step case; no USB removal or reset; actual board and host orchestration separate.

### LK-M3C — Same-session media change experiment
- **Status:** Blocked on target evidence
- **Depends on:** LK-M2B, LK-M3B, LK-M3C0, LK-M3C1, LK-M3C2, LK-M3C3, LK-M3C4, LK-M3C5
- **Acceptance:** first verify exact physical MSC teardown and targeted reconnect with disposable media; 20 successive different nonce runs with no reboot on each target; record write/flush, reset behavior and HID availability. Full USB reconnect only as separate read-only diagnostic, not writable fallback. See hardware validation.

### LK-M4A — Host-side explicit resident session orchestration
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M3C5
- **Evidence:** [CI 46476834511](https://github.com/kaaburgh/lab-kvm/actions/runs/46476834511) — BUILD/MOCK: host session tests passed in UEFI workflow; macOS matrix queued. Historical source/evidence: SOURCE/MOCK: local exclusive session state, durable inflight-before-upload, controller identity and generation checks, verified return before advancing; no HID injection, no automatic recovery. See [host session](docs/host-session.md).
- **Evidence (2026-12-02, BUILD/MOCK/SIM):** latest host matrix 46850417997 and Debian 13 UEFI 46852669839 pass including session lock, ambiguous upload, wrong boot, external generation, no replay and two steps; actual firmware/OVMF two-generation session CI 46852315524 passes. Physical gates remain separate.
- **Acceptance:** two-step transport mock, ambiguous upload and report failure cannot replay, boot/generation mismatch and local concurrency refused; physical end-to-end remains LK-M4.

### LK-M4B — Verified EFI result artifacts
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M4A
- **Evidence:** [CI 46478489314](https://github.com/kaaburgh/lab-kvm/actions/runs/46478489314) — SIM: actual result text extracted and capacity verified; digest mismatch and missing requested file tests; macOS matrix queued. Historical source/evidence: SOURCE: exact explicit bounded 8.3 result files extracted from the same verified FAT snapshot; actual probe writes UEFI revision/firmware revision/block geometry before completion report; real OVMF extraction test. See [result artifacts](docs/result-artifacts.md).
- **Evidence (2026-12-02, BUILD/MOCK/SIM):** latest Debian 13 UEFI 46852669839 pass including digest mismatch and missing requested artifact tests; actual firmware/OVMF CI 46852315524 verifies nonempty real native results, geometry, nonce and previous digest. Physical gates remain separate.
- **Acceptance:** actual nonempty result file matching nonce and virtual capacity; no wildcard/path/overwrite, missing result prevents step advance; physical end-to-end remains separate.

### LK-M4C — Split submission, collection and endpoint binding
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M4A, LK-M4B
- **Evidence:** [CI 46479017340](https://github.com/kaaburgh/lab-kvm/actions/runs/46479017340) — BUILD/MOCK: 39 tests passed; Linux host and firmware passed; macOS queued. Historical source/evidence: SOURCE: explicit approved boot/serial, endpoint and CA binding, pinned eject helper, durable submitted/collecting phases, split submit/collect with no remote mutation replay; existing result extraction retained. See [host session](docs/host-session.md).
- **Evidence (2026-12-02, BUILD/MOCK/SIM):** latest Debian 13 UEFI 46852669839 passes endpoint CA change, explicit approval, lost export response, split pending collect and no replay, wrong report and boot/generation mismatch; actual two-step candidate session CI 46852315524 passes. Physical gates remain separate.
- **Acceptance:** pending read-only collect can be repeated; lost export response cannot be collected or retried; exact returned generation and artifacts before advance; host contract tests. Physical acceptance remains under LK-M2B3 and LK-M4.

### LK-M4D — Host-to-OVMF feedback integration
- **Status:** Completed (contract scope)
- **Priority:** Critical
- **Depends on:** LK-M4C, LK-M3C5
- **Evidence:** [CI 46479487816](https://github.com/kaaburgh/lab-kvm/actions/runs/46479487816) — SIM: real host/TLS/QMP/OVMF feedback experiment passed; second EFI compiled after first result. Historical source/evidence: SOURCE: real host session and TLS streaming against a disposable QMP controller bridge, real OVMF result drives next compile/size. See [host feedback experiment](docs/host-ovmf-sim.md).
- **Acceptance:** two dynamically submitted images with different binaries and sizes, actual nonce/results, no reset or USB-device removal, exact mutation counts; CI and physical validation separate.

### LK-M4E — Explicit resident wait budget
- **Status:** Completed (contract scope)
- **Priority:** High
- **Depends on:** LK-M4C, LK-M4D
- **Evidence:** [CI 46480085784](https://github.com/kaaburgh/lab-kvm/actions/runs/46480085784) — SIM/BUILD: 40 tests, v2 budget mismatch rejection and actual feedback path passed; firmware passed. Historical source/evidence: SOURCE: bounded 10–1800 reconnect attempts, fixed first-generation budget and matching subsequent marker; v1 compatibility, v2 negative mismatch experiment; host default 600. See [resident runner](docs/resident-runner.md).
- **Evidence (2026-12-02, BUILD/MOCK/SIM):** latest Debian 13 and Ubuntu UEFI workflow 46852669839 passes reconnect budget validation and existing actual OVMF feedback suite; actual firmware/OVMF candidate CI 46852315524 passes with default 600 attempts, no wall-clock guarantee. Physical gates remain separate.
- **Acceptance:** reject out-of-range or changed budget before execution, retain actual host/OVMF feedback path, no wall-clock guarantee or hidden retry.

### LK-M4F — Native cross-platform EFI payload build
- **Status:** Completed (contract scope)
- **Priority:** High
- **Depends on:** LK-M4B, LK-M4D
- **Evidence:** [CI 46480624797](https://github.com/kaaburgh/lab-kvm/actions/runs/46480624797) — BUILD/SIM: initial native x64 PE/COFF build and dynamic native second payload passed; final protocol regression suite pending, Mac build unverified. Historical source/evidence: SOURCE: narrow freestanding payload SDK, LLVM PE/COFF build script, nonce/result writer, actual native second payload in OVMF feedback test. See [native payload](docs/native-payload.md).
- **Evidence (2026-12-02, BUILD/FAT):** new native_build_smoke.py locally passed on Linux clang/lld 17 with actual native probe/eject x64 PE/COFF, overwrite refusal, 4 MiB FAT roundtrip including spaces in paths. Added separate macos-15 CI with Homebrew llvm and separate lld formula; remote native Mac result pending, intended Mac remains distinct. Existing host Mac FAT matrix 46850417997 green, not a native compilation claim.
- **Evidence (2026-12-02, remote BUILD/FAT):** [CI 46852669839](https://github.com/kaaburgh/lab-kvm/actions/runs/46852669839), native-macos job 143361122209, exact merge SHA `daa24458e54a60d9aff2f80cbf0377abd5084c32`, macOS 15.8.2 ARM64, Python 3.13.17, Homebrew LLVM/LLD 23.1.6 and mtools 4.0.50. Actual x64 native probe/eject build, PE checks, refusal to overwrite, paths with spaces and 4 MiB FAT roundtrip PASS. No GNU-EFI or Linux VM needed for native payload build; GNU-EFI remains for production resident RUN.EFI build in Linux CI. Actual EFI execution and feedback on Linux OVMF independently verified in LK-EMU4; physical and intended Mac preflight remain separate.
- **Acceptance:** x64 EFI native build with no imports and relocation, real OVMF result and correct handoff, bounded result files; macOS build and actual hardware separate.

### LK-M4G — Same-toolchain native EFI reproducibility
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD
- **Depends on:** LK-M4F
- **Problem / question:** [#41](https://github.com/kaaburgh/lab-kvm/issues/41): reviewer observed native PE timestamp drift between release and historical Mac-preflight builds. Preserve the historical gated candidate.
- **Evidence (2026-12-04, BUILD/FAT/SIM):** `/Brepro` in all native linker recipes; linker flags stamp invalidates existing linked outputs. Exact PR #44 code head `96e7e6b0ab7ff8b6f63130b357862b3d397cd251`. Local Linux LLVM 17.0.0: all five PE binaries byte-identical across two clean independent paths, 3.597 s between starts, valid PE; archived source inputs checked against current Git blob SHAs (not an exact local checkout). Existing native FAT smoke PASS. Separate local stale-link test: forced timestamp 123 on four Makefile outputs, restored defaults without cleaning, all four relinked, five object files unchanged, unchanged next invocation did not relink. Negative controls removing /Brepro from Makefile alone and Python alone each failed regression as expected. [PR UEFI CI 47381749496](https://github.com/kaaburgh/lab-kvm/actions/runs/47381749496) PASS Debian 13 LLVM 19.1.7 and macOS ARM64 Homebrew LLVM 23.1.6, five binaries per toolchain, Mac real 4 MiB FAT smoke. [PR Firmware CI 47381748874](https://github.com/kaaburgh/lab-kvm/actions/runs/47381748874) PASS LLVM 18.1.3, normal UEFI/OVMF/FAT, actual esp-emu+OVMF 4/8 MiB feedback (181.212 s, one ESP boot, independent SD/receipt verification), HID/bridge and all five fault groups. [Push release artifact 15863373558](https://github.com/kaaburgh/lab-kvm/actions/runs/47381735497/artifacts/15863373558) and [PR release artifact 15865305708](https://github.com/kaaburgh/lab-kvm/actions/runs/47381748874/artifacts/15865305708) ZIP SHA-256 verified; all four actual release EFI files independently byte-identical across runs, native SHA-256 matches test. Compared with prior #43 release artifact 15861582058: GNU-EFI probe/session unchanged; each native image differs in 13 bytes (COFF timestamp and type-16 REPRO debug record/header); .text, .data, .reloc and original .rdata content identical. Observed LLVM 17/19 outputs coincided, 18/23 differed: no cross-version guarantee. See PR #44. New combined physical candidate, intended-Mac gate and physical tests remain separate; historical artifact unchanged.
- **Evidence (2026-12-13, review follow-up SOURCE):** track native compiler and all compile flags in a separate stamp for the five native objects, with incremental-build regression (unchanged inputs do not rebuild; changed and restored flags do). Clean release recipe flags unchanged. Current CI pending.
- **Acceptance:** identical complete bytes and valid PE images with the same recorded toolchain and inputs; Linux/macOS regression and normal EFI/OVMF/FAT tests; newly identified release artifacts. Exact intended-Mac preflight is required before any new physical candidate is used. No cross-toolchain or physical claim.
- **Estimated scope:** Small.

### LK-M4 — End-to-end UEFI orchestration
- **Status:** Blocked (LK-M3C)
- **Depends on:** LK-M3C, LK-M4A, LK-M4B, LK-M4C, LK-M4D, LK-M4E, LK-M4F
- **Priority:** Critical
- **Scope:** structured report-driven cycle; video is optional diagnostics, not an acceptance gate.
- **Acceptance:** agent invokes explicit EFI and obtains verified report; unique run ID, no blind replay; 20 consecutive iterations, failure recovery tests.

### LK-M5 — UI and launcher
- **Status:** Open
- **Depends on:** LK-M0
- **Acceptance:** investigate exact partition/bootloader compatibility first; implementation after M4. No flash until backup verified.

### LK-M2B3 — Preflight review #37
- **Status:** Implemented, validation incomplete
- **Priority:** Critical
- **Depends on:** LK-M2B2
- **Evidence:** SOURCE: [review #37](https://github.com/kaaburgh/lab-kvm/issues/37), one physical runbook, exact Mac FAT smoke, rate-limited same-boot station retry, writable export HID restriction, stable authenticated startup diagnostic. No physical evidence.
- **Evidence (2026-12-02, intended Mac BUILD/FAT):** [operator preflight](https://github.com/kaaburgh/lab-kvm/pull/39#issuecomment-7346050314) PASS for historical PR head `6545fa4d7b50b12295cae5ceadd801cfd448147b`, CI merge `8b20e70f57be843d39a5136ea3698fb0c135c761`, Darwin ARM64 26.7, Python 3.14.5, mtools 4.0.50; 53 host tests (6 skips), 7 FAT tests, 4 PE checks, 2 real payload FAT roundtrips. This exact archived candidate is not superseded by later SIM-only edits or an EFI recipe rebuild. A different candidate requires its own gate.
- **Open timing risk:** wall-clock OVMF attempt timed out on a USB string descriptor during second staging; `-icount` changes relative guest timing, not a demonstration of physical USB liveness. After one real 4 MiB report, record physical descriptor/reconnect behavior during second staging; stop without replay or reset on timeout.
- **Acceptance:** CI and exact Mac gate, then read-only board/backup evidence and first 4 MiB physical report; AP outage and timing tests only after basic physical bring-up. Collect resumption deferred until observed need; no mutation replay or flash automation.

### LK-DIAG1 — Retained device event journal and host capture
- **Status:** Completed (contract scope)
- **Priority:** High
- **Depends on:** LK-M3B10, LK-M4C, LK-EMU4
- **Problem / question:** Managed firmware has no UART console; observe actual eject callback and ownership transitions without SD/flash writes or changing the safety protocol.
- **Evidence (2026-12-04, BUILD/MOCK/SIM):** [push Firmware CI 47374330733](https://github.com/kaaburgh/lab-kvm/actions/runs/47374330733) passed all jobs on head `373359713aa57d96dd0292a62e39fe4e2dc0ba0e`, including native ring concurrency/overwrite tests, actual ESP32 firmware, nominal esp-emu, 4/8 MiB OVMF feedback, bridge/HID, all five fault groups. [OVMF evidence artifact 15862046424](https://github.com/kaaburgh/lab-kvm/actions/runs/47374330733/artifacts/15862046424) ZIP SHA-256 verified; 58 retained events, zero overwritten, minimum free heap 139644 bytes; actual eject completion callback before journal.clean and returned in both generations, independent SD/receipt verifier PASS. [PR host CI 47374343096](https://github.com/kaaburgh/lab-kvm/actions/runs/47374343096) all jobs PASS. PR Firmware CI 47374343052 initially timed out on the separate HID guest observation window despite a received key and neutral report; root cause not established; rerun PASS. Independent local SIM on exact managed artifact 15861291020 and pinned esp-emu 1.3.0 with archived host transport and an adapted USB fixture: authenticated log 200, unauthorized 401, cursor overflow 400; 4 MiB export/write/readback/sync/eject/return byte comparison PASS in 73.199 s; 31 events, no overwrite, callback before clean commit. Not an exact local source checkout or OVMF replay. [Detailed evidence in PR #43](https://github.com/kaaburgh/lab-kvm/pull/43#issuecomment-7418049756). No physical evidence; RAM logs lost at reset, observation does not prove physical timing or successful CSW reception.
- **Evidence (2026-12-13, review follow-up SOURCE):** isolate all ordinary diagnostic failures, compile-time URI capacity, HTTPS task stack watermark, strict SIM event verifier, pre/post-fault snapshots replacing eject inference, and endurance log retention. Current CI pending. Historical v1 snapshots remain readable; no production ownership or physical-gate change.
- **Acceptance:** native concurrency/overwrite tests, host pagination and boot mismatch tests, candidate ESP32 build, actual esp-emu and OVMF snapshots proving dirty/export/eject/close/callback/clean/returned order and uploaded private synthetic-run evidence. No automatic mutation replay or changes to physical candidate gate. See [host session](docs/host-session.md).
- **Estimated scope:** Medium.

### LK-EMU0 — esp-emu feasibility and first firmware USB output
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD RESEARCH
- **Depends on:** LK-M2B1, LK-M3B10
- **Problem / question:** Existing LK-M4D SIM evidence exercises the host and OVMF via a substitute controller, not the actual ESP32-S3 binary, SD driver, TinyUSB device stack or their interaction. Add a firmware-in-the-loop lane while the physical target is unavailable or occupied.
- **Evidence (2026-12-01, SIM):** esp-emu v1.3.0 Linux x86-64, unchanged managed firmware at `eb1c5618c12ed00e6d441270dacdbea6e60d5e38` (CI 46565136261, ESP-IDF 5.5.2). Real ROM boot, SPI SD (CS13), synthetic NVS/journal, Wi-Fi, authenticated certificate-verified HTTPS, composite HID/MSC enumeration and actual transactions confirmed. Official example kit lacks a ready USB sample; direct LabKVM USB output supplies the first vertical result. Host-requested bus reset, suspend and VBUS loss remain unsupported per upstream documentation; no physical claims. Binary redistribution/CI licensing remains an LK-EMU3 feasibility question. See LK-EMU1 for measured lifecycle evidence.
- **Original evidence:** [Espressif esp-emulator](https://github.com/espressif/esp-emulator) documents ESP32-S3 USB device co-simulation and virtual peripherals; compatibility with the pinned LabKVM build, SPI SD, NVS, network and composite HID/MSC was initially unverified. Emulator availability, supported host platforms, licensing and redistribution/CI terms are to be checked, not assumed.
- **Next experiment:** Pin an obtainable emulator version and run a minimal upstream USB example to establish the harness, then boot the actual managed LabKVM artifact with disposable flash/NVS and SPI SD images, synthetic network credentials, and an isolated virtual network/USB host. Produce one actual USB descriptor or HID report from LabKVM through the emulator's USB transaction interface (not a mocked TinyUSB callback). Record exact firmware hash/config, emulator version, command, logs, wall time and blockers. Prefer unchanged firmware; if simulator-only configuration is necessary, list every difference and its evidence impact. Do not copy upstream code or redistribute emulator binaries without a license/provenance decision.
- **Acceptance:** reproducible acquisition/boot/USB observation and a capability matrix for SPI SD, NVS, HTTPS, HID, MSC and host reset/re-enumeration; or a bounded, evidenced incompatibility with a concrete next experiment. A failed acquisition or demo alone is not evidence that the LabKVM firmware is incompatible. Do not mark the firmware path verified without real output.
- **Scope:** Small; no QEMU bridge, firmware redesign, physical device, real credentials or new operator actions.

### LK-EMU1 — Firmware-in-the-loop nominal HID and writable media lifecycle
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** GATED
- **Depends on:** LK-EMU0
- **Evidence (2026-12-01, SIM):** two distinct 4 MiB generations in one ESP32 boot and one USB enumeration, 173.506 s from host connect to final PASS. Firmware unchanged, same commit/build as LK-EMU0. Production host storage API staged and downloaded both images; all 8192 sectors of each input verified over MSC, four changed sectors written and read back, successful SYNCHRONIZE CACHE and START STOP UNIT CSWs, returned image byte-for-byte identical to expected, immutable SD inputs and output copies verified offline after shutdown. HID press/release (A, B), neutral report and HTTP 409 arm rejection during each writable export; no-medium ASC 0x3a before/after, unit attention ASC 0x28 on insertion. Uploads 50.756/50.397 s, full MSC reads 9.649/10.114 s, downloads ~19.2 s each. Earlier failed export was caused by test host not continuously polling HID; corrected harness passed without firmware change. Raw logs and test scripts preserved in local evidence archive `labkvm-emu1-evidence.zip` (not committed; contains synthetic FAT images, no secrets). At this first slice no OVMF execution or real session/nonce REPORT.TXT contract was exercised.
- **Evidence (second slice, 2026-12-01, SIM):** same exact unmodified firmware, stock host `session.initialize/submit/collect/show`, actual TLS and USB. Two 4 MiB generations in one ESP boot/one enumeration, two independent correct nonce-bound REPORT.TXT/RESULT.TXT files written through MSC and read back with host report and artifact verifier; both full output images match expected, final phase `complete` in 173.046 s. Independent clean negative run (87.502 s): deliberately wrong nonce rejected, state remains `collecting`, no receipt/advance, repeat submit rejected. A collect before eject stays `submitted`. Synthetic non-executable MZ fixtures are used for session image creation only; no EFI execution, physical claims, or QEMU bridge. See [emulator validation](docs/esp-emu-validation.md).
- **Slice budget:** 2/2; nominal firmware and host-session acceptance complete.
- **Problem / question:** Verify the actual firmware rather than merely the storage service callbacks or a mock controller.
- **Original experiment:** use the existing host CLI/API and an external virtual USB host against the pinned emulator. Exercise authenticated status and staging of a disposable 4 MiB FAT image; explicitly arm HID only in an allowed phase and verify actual press/release/neutral reports; export the generation, read the image via USB MSC/BOT, verify file hashes, write a known synthetic report/result through MSC, sync and explicitly eject, then collect through HTTPS and verify exact generation, nonce and report bytes. Repeat with a second distinct generation in the same ESP boot. Use the actual host session tooling where applicable; clearly label the synthetic USB-host report as not EFI execution.
- **Acceptance:** two verified returned generations, actual USB transactions and authenticated network transfer on the ESP32-S3 binary, exact input/output identity and expected state transitions, no reset, no mutation replay, no overlapping FAT ownership, no remote HID during writable export, and neutral HID outside it. Preserve raw/sanitized transaction evidence and exact tool/build versions. Exercise initial composite enumeration, no-medium/capacity changes, and same-boot eject/reinsert as part of the nominal path. Compare against existing MOCK and SIM evidence without conflating them.
- **Scope:** Medium; no need to emulate electrical signaling, VBUS loss, suspend, physical SD failure or every USB reset variant. If a necessary nominal transaction cannot be modeled, isolate the gap and do not bypass production invariants to make a test pass.

### LK-EMU2 — Actual firmware plus OVMF report feedback loop
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD / SIM
- **Depends on:** LK-EMU1, LK-M4D
- **Evidence (2026-12-01, SIM/prototype):** a narrow Python USBredir-to-esp-emu co-simulation adapter completed one actual 4 MiB firmware/HTTPS/MSC/report-verifier cycle via an independent protocol client fixture (88.724 s). Actual firmware descriptors, configuration, interrupt and bulk transfers; correct nonce, byte-identical result, no QEMU or EFI execution. Native production probe and eject plus separate simulator-only bootstrap compiled and passed PE checks; bootstrap uses actual LabKVM VID/PID/interface/serial, launches RUN.EFI once from the selected USB volume. See [emulator validation](docs/esp-emu-validation.md).
- **Evidence (2026-12-02, SIM/runtime):** operator QEMU bundle verified, QEMU 10.0.13, OVMF 2025.02, GNU-EFI 3.0.18, esp-emu 1.3.0, unchanged managed firmware at `eb1c5618`. Single real 4 MiB native EFI probe/report/eject/stock host collect PASS. Real QEMU requests two initial resets; builtin host release/reclaim causes actual attach reset, configuration 0 checked before address assignment. Configured reset remains unsupported/fail-closed. A wall-clock two-generation attempt failed safely on USB descriptor timeout during staging; using QEMU `-icount shift=0,sleep=on` without weakening identity checks, subsequent actual 4/8 MiB feedback loop PASS in 246.025 s, first receipt at 95.537 s. Second native payload compiled only after first verified result, embeds exact first artifact hash and validates doubled capacity, distinct nonce, final `complete`; one ROM boot, one USB configuration, two initial real resets, one resident runner start. Offline SD input/output copies independently match both host receipt digests. No QMP media injection or synthetic EFI report. Simulator bootstrap is separate read-only boot disk, not keyboard-driven launch. GNU-EFI compatibility fixes retain `.rodata` and permit explicit MS ABI flag; independent existing QMP baseline passed; Debian 13 CI added, outcome pending. See [emulator validation](docs/esp-emu-validation.md).
- **Additional evidence (2026-12-02, local SIM):** actual authenticated HID arm/key/disarm through stock firmware and USBredir to real OVMF ConIn, one lowercase a received, release/neutral observed, same boot and final disarmed/idle with generation zero, no QMP input. Simulator-only probe source added to Git and isolated CI step added (remote HID pending). Not proof of keyboard-driven initial RUN.EFI launch or physical BIOS entry.
- **Remaining limitations:** bridge is a narrow full-speed USBredir prototype; postconfiguration reset and in-flight/unknown cancellation fail closed; late cancellation only of completed descriptor request is tolerated, old packet IDs cleared on reuse/reset. Timing and reliability not physical evidence. Source and logs packaged for operator, reusable harness/actual candidate CI tracked under LK-EMU3.
- **Acceptance:** one real OVMF execution/report/eject/HTTPS collection cycle, followed by two sequential generations in one OVMF and ESP boot where the first verified result drives compilation and submission of the second EFI payload. No direct mounting or QMP substitution of the LabKVM-exported image, no bypass of the actual firmware USB path, no hidden reset/replay, and no HID during writable export. Record exact USB bridge limitations and distinguish manual/simulator-only first launch from actual keyboard-driven launch. If a bridge is not feasible, retain LK-EMU1 and document the narrow blocker rather than treating the entire lane as failed.
- **Slice budget:** 2/2; both actual runtime slices verified.
- **Estimated scope:** Large

### LK-EMU3 — Reproducible regression runner and compute scaling
- **Status:** Completed (contract scope)
- **Priority:** Medium
- **Execution:** CLOUD / SIM
- **Depends on:** LK-EMU1
- **Evidence (2026-12-01, SIM):** same exact managed firmware, 4 CPU cgroup quota / 4 GiB. Boot/TLS/HID/no-medium batch 1/4/8/16 all PASS in 6.629/7.839/14.124/30.244 s. Full 4 MiB nonce-bound cycles: 1/1 in 89.919 s, 4/4 in 101.413 s, original 8-worker test 1/8 in 222.200 s (7 fail-closed USB-ready checks after test host HID poll wall timeout), revised 16/16 in 468.560 s with only host-side queue/socket wall budgets extended to 540 s; guest transfer timing, stock session gates, firmware unchanged. Mean sampled emulator CPU per full cycle 88.09/94.85/103.70/110.29 s; max process VmHWM <= 72252 KiB across all runs. Original failed logs retained. Corrected 8-worker batch initially deferred; 16 verified operation after fix. Fresh bundle bootstrap via reproduce.py and one boot/TLS/HID cycle PASS. Separate per-instance media, TLS identity, boot ID and loopback ports; default USB serial identical, so not proof of multi-device operation on one shared USB host. Upstream esp-emu uses GitHub Actions smoke workflow with official pinned binary acquisition; plan direct verified download, not binary redistribution. At that point no LabKVM CI integration. See [emulator validation](docs/esp-emu-validation.md).
- **Evidence (2026-12-02, SIM/BUILD):** corrected 8-worker full batch 8/8 PASS in 206.648 s, mean sampled emulator CPU 97.445 s, max VmHWM 72112 KiB, 2.323 successful cycles/min. All 1/4/8/16 now verified with nominal full cycles; 4 workers best measured throughput on this quota. Five exact tested firmware-only scripts committed under `tests/esp_emu` (local and Git blob SHAs matched); candidate preparation verifies manifest commit, actual checkout SHA in online mode, official emulator archive/executable, upstream source, NVS generator and wheel by pinned SHA-256. Fresh offline candidate-style prepare and complete 4 MiB test PASS in 87.354 s. Added dependent Debian 13 firmware CI job downloading the same workflow's managed artifact; only logs/metrics uploaded, no generated images/keys or binary redistribution. First online acquisition/candidate CI run pending. Separate modern GNU-EFI CI initial build and host tests passed, existing Ubuntu job passed; new Debian feedback test initially missed `session-sim` build prerequisite, fixed, rerun pending. OVMF-specific adapter/bootstrap/reproduction sources remain in evidence archive, not yet in Git.
- **Evidence (2026-12-02, remote SIM):** first CI attempt failed before boot on Git dubious ownership for mounted Docker checkout (run 46783345740). Fixed only by adding its exact GITHUB_WORKSPACE to safe.directory. [CI 46850418033](https://github.com/kaaburgh/lab-kvm/actions/runs/46850418033) then PASS including firmware/descriptor and esp-emu-session: exact PR merge checkout `a876a8aba51f65fb7c22f538c342b40c1e617926`, managed artifact manifest, pinned online downloads, esp-emu 1.3.0, complete 4 MiB session 68.923 s, 66.92 sampled emulator CPU s, 72100 KiB peak RSS, logs artifact 15590105291. [Host matrix 46850417997](https://github.com/kaaburgh/lab-kvm/actions/runs/46850417997) five jobs PASS including both Mac FAT smoke jobs; not the intended physical Mac. [UEFI 46850418132](https://github.com/kaaburgh/lab-kvm/actions/runs/46850418132) PASS including Debian compatibility. Direct official pinned acquisition verified; no binary redistribution. Port release-before-bind race, identical default serial across isolated boards, no general configured USB reset support remain documented.
- **Slice budget:** 2/2; firmware-only regression and CI acceptance verified.
- **Acceptance:** documented one-command isolated nominal regression on pinned versions and disposable per-instance flash/SD, unique virtual endpoints/ports and synthetic credentials; report CPU time, wall time, peak RSS, throughput and failure counts for 1/4/8/16 concurrent instances (32 if useful). Integrate into CI if licensing, availability and runtime permit; keep existing native tests fast. Add only bounded ordinary lifecycle cases first (repeat handoff, HID neutral, reconnect or reset only where supported). Explicitly distinguish unsupported emulator behavior from firmware failure; defer destructive fault injection, physical timing/USB electrical validation, virtual-time acceleration and flexe/USB-OTG implementation until a concrete need. LK-EMU2 may later extend the same runner, but is not a prerequisite for firmware-only regression.
- **Scope:** Medium.

### LK-EMU4 — Actual candidate OVMF regression and USB bridge boundary
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD / SIM
- **Depends on:** LK-EMU2, LK-EMU3
- **Problem / question:** LK-EMU2 proved the real feedback path locally but source and full runtime were not in Git or candidate CI. Keep this independent of firmware-only CI and physical gating.
- **Evidence (2026-12-02, local SIM):** fresh archive reproduction 2/2 in 237.677 s; independent verifier checked exact SD/host hashes, one ESP boot, two initial real resets, one configuration/runner. Four source blobs match archived tested files. Candidate-style one-command wrapper (offline exact artifact base; private UEFI build) complete 2/2 in 240.790 s, independent verifier PASS. In original bridge raw SET_CONFIGURATION control returned success outside dedicated configuration tracking (real peer negative test failed). Refuse raw address/config/interface state-changing control requests; separate actual-emulator fixtures PASS configured reset disconnect, cancellation of reused descriptor ID disconnect and raw config disconnect. Late completed descriptor cancel remains permitted. Hardened real OVMF repeat and remote job pending.
- **Evidence (2026-12-02, remote SIM):** [CI 46851570252](https://github.com/kaaburgh/lab-kvm/actions/runs/46851570252) first actual candidate feedback PASS in 180.355 s, followed by hardened [CI 46852315524](https://github.com/kaaburgh/lab-kvm/actions/runs/46852315524), merge SHA `bb6b1d9f226dc367722f2dcd07ea65839cf98ebb`, first receipt 68.448 s, full two-generation feedback 180.587 s. QEMU 10.0.13, OVMF 2025.02, GNU-EFI 3.0.18, clang/lld 19, esp-emu 1.3.0. Independent SD/receipt verification: one ESP ROM boot, two initial resets, one USB configuration, one runner start. All three boundary tests PASS with expected disconnect/nonzero bridge exit. [Evidence artifact](https://github.com/kaaburgh/lab-kvm/actions/runs/46852315524/artifacts/15590790293). Hardened local repeat also PASS in 236.817 s. This does not claim general USBredir compatibility or physical USB timing.
- **Acceptance:** actual candidate job with pinned emulator acquisition, real two-generation OVMF USB feedback, independent SD/receipt digest and boot/launch counts, three independent virtual protocol-boundary cases; package versions and logs captured. No fake report, physical device, firmware patch, QMP medium injection, unsafe reset/replay, credential/media publication, or production artifacts generated by simulator bootstrap. Existing physical priorities unchanged.
- **Slice budget:** 2/2; reusable source, local reproduction and hardened candidate CI verified.
- **Estimated scope:** Medium.

### LK-EMU5 — Optional actual-firmware endurance and fault robustness
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD / SIM
- **Depends on:** LK-EMU3, LK-EMU4
- **Scope:** optional research after exact Mac preflight; not a first physical session prerequisite. Keep the historical Mac-preflight artifact unchanged; SIM-only evidence, no production firmware changes.
- **Evidence (2026-12-02, SIM):** exact CI firmware and EFI artifacts from merge `8b20e70f57be843d39a5136ea3698fb0c135c761`, esp-emu 1.3.0, QEMU 10.0.13. 17/20 real EFI feedback steps in 1520.240 s, median 88.379 s, range 83.305–97.591 s. Independently verified 34 SD copies, unique nonce and previous-result SHA chain; one ESP ROM boot, two initial resets, one USB configuration/runner load, 17 ejects. Budget stop during next iteration, phase inflight, no replay; not complete. Seven fresh-board fault fixtures PASS with independent SD verification: partial upload, reset mid-upload, reset dirty after sync before eject, clean reset with explicit fresh enumeration, TCP outage, partial download, full SD. Read-only returned image independently retrievable after download interruption, stock collecting state cannot resume. No actual AP disassociation or abrupt physical power loss tested. 64 MiB staging timed out at existing 600 s host deadline (606.274 s batch; test HID wait also expired); both SD copies byte-identical to input, no export/receipt, device state after timeout unconfirmed. See [robustness evidence](docs/esp-emu-robustness.md).
- **Evidence (2026-12-02, local SIM):** corrected outer lifetime 2400 s, soft wall budget with minimum next-step margin and explicit stop-file, strict verifier returns nonzero on incomplete. Exact candidate boundary-stop test verified one receipt/2 SD copies, phase ready, no second mutation; strict verifier exit 2. New complete 2/2 4 MiB EFI feedback test PASS in 269.440 s, both result hashes and four SD copies independently verified, one ESP boot/config/runner. Current runner slower than earlier; 20 estimated beyond 30 min. Dedicated exact-artifact endurance job added only to stacked research PR #40, initially separate workflow not observed in GitHub runs, moved to existing Firmware build workflow; actual 20/20 remote result not yet verified. Pinned esp-emu 1.3.0 runtime control help and protocol/docs confirm no supported AP off/on control; real Wi-Fi association outage remains unverified (TCP outage is separate). Six complete firmware-only 4 MiB phase-profile tests PASS including offline SD verification: batch 5k 132.219 s; 10k 148.696 s; 50k 135.082/155.752 s; 200k 143.909 s; 500k 144.323 s. No robust tuning improvement; default retained. Median upload/staging share 55.8%, download 20.9%, full MSC read 12.6%. Additional default profile PASS 154.613 s: upload 84.179 s, client send 18.441 s including TLS connect, response headers wait 65.731 s, download 32.080 s. Host buffering prevents attributing all response wait to SD/hash alone. Guest task-level tracing needs original ELF (not in candidate artifact). See robustness docs. Physical candidate and all safety gates unchanged.
- **Evidence (2026-12-03, remote SIM + local replay of evidence):** [exact-artifact CI 46952312524](https://github.com/kaaburgh/lab-kvm/actions/runs/46952312524/job/143716798332) PASS, 20/20 actual 4 MiB EFI feedback steps in 2249.814 s (median 112.2985, range 107.889–112.517 s), strict offline verifier compared all 40 SD copies with receipts; one ESP ROM boot, two initial real resets, one USB configuration, one runner load and successful exit, 20 ejects. Original [artifact 15648590307](https://github.com/kaaburgh/lab-kvm/actions/runs/46952312524/artifacts/15648590307) SHA-256 `49d38e9f52e3f631e31fadecfff40e15a7866819d71569d8cea5078aff911784` verified on download; report bytes, nonce uniqueness, previous SHA chain, boot ID and counters rechecked locally (raw SD not in published ZIP). Five negative archive checks rejected. Firmware/UEFI jobs PASS; host CI originally two cancelled Mac jobs, rerun 46952312658 all five PASS. No physical timing or heap conclusion.
- **Evidence (2026-12-03, local SIM):** seven boot fixtures (clean, missing LABKVM directory, file instead of directory, unformatted SD, absent SD, blank journal, invalid dirty generation zero) PASS; all SD image digests unchanged; authenticated status, actual MSC no-medium, export/download HTTP 409, quarantine arm refused. Header-only upload attempts closed connection before response, not confirmed 409; no state/generation or SD mutation. Original strict fixture failed at that response assumption, retained. `ready=true` is not storage readiness: disabled/quarantined observed; require storage idle and boot detail ok. EN low/high after sync before eject quarantines dirty journal, after clean return retains generation and permits explicit new session generation 2; both actual ROM logs POWERON. Unified fault runner repeated seven original and two EN variants 9/9 PASS, independent offline SD copies verified; exact source now in Git. EN model is not electrical power-loss proof. Upstream --save-state writes flash on clean exit, SIGKILL bypasses save; no faithful abrupt power-cut claim. Local tests used exact managed binary and unchanged base host source (nine relevant Git blob hashes checked against actual candidate). Supplementary completion archive SHA-256 `bef9a055f8b2513bd25d58ead9ccc9f12d2c70de22868cdbd3fa5ff0047d88a6` (113 file hashes + CRC). Prior paired batch-size tests retained default. All physical gates unchanged.
- **Evidence (2026-12-03, review #40):** [second exact-artifact CI 47017601138](https://github.com/kaaburgh/lab-kvm/actions/runs/47017601138/job/143950911228) 20/20, 1317.38 s (artifact 15679110770), versus 2249.814 s earlier (1.71x runner variation). Timing is not a physical baseline. New actual-firmware faults: USB release/reclaim with and without sync quarantines in same boot; eject CBW without CSW followed by chip reset or bus reset quarantines, refuses arm/export/download, preserves I and synced O; BOT reset leaves a stale CSW available, no returned transition observed, subsequent TUR reaches quarantine. Original BOT test failed on stale CSW tag, retained; diagnostic explicitly read stale CSW before TUR (no physical timing claim). Interrupted 512 KiB upload leaves generation 1 copies unchanged after attempted default restart; explicit unused generation 2 completes, both SD copies verified; full SD rejects new session until operator recovery. HID non-neutral violation now reaches main thread. Shared direct SD verifier and consolidated harness implemented. Long endurance now manual with operator-supplied artifact IDs, ZIP digests and checkout SHA; not a new physical gate, new dispatch not yet run.
- **Evidence (2026-12-04, follow-up review):** previous head a0312abc all four workflows green; reviewer accepts documented BOT limitation and manual dispatch, confirms consolidation. Add default same-workflow esp-emu-faults CI matrix, five shards covering all 13 cases and both EN variants; no hardware or replay. Record unexpected HID status/exception and check final drain before deliberate reset and before closing USB claim; require at least one completed poll. Four deterministic worker tests PASS locally (neutral/timeout, statuses 2/3/4/6, transport exception, non-neutral), real reset-upload fixture PASS on historical managed artifact. Eject chip/bus callback precondition remains inferred from ordering, explicitly labeled in evidence; BOT fixture requires matching successful stale CSW after class reset, no return before quarantine. No new firmware logging or candidate changes. Matrix result pending at implementation. Native EFI reproducibility tracked separately in [#41](https://github.com/kaaburgh/lab-kvm/issues/41) before next candidate; not a change to the historical artifact.
- **Acceptance:** 20 real sequential 4 MiB OVMF reports in one boot with verified receipt/SD/previous-result hashes; bounded fault suite with fail-closed behavior and independent offline checks; characterize 64 MiB transfer boundary without weakening production timeouts. Distinguish TCP interruption from actual Wi-Fi loss and controlled emulated reset from physical power failure.
- **Slice budget:** 3/3; endurance, bounded fault suite and size-boundary characterization verified within SIM scope. True AP association recovery deferred pending supported mechanism or physical test. Collect recovery deferred according to review #37; no mutation replay.
- **Estimated scope:** Large.

### LK-EMU6 — Diagnose and stabilize OVMF HID guest observation
- **Status:** Completed (contract scope)
- **Priority:** High
- **Execution:** CLOUD / SIM
- **Depends on:** LK-EMU4, LK-EMU5
- **Problem / question:** [#45](https://github.com/kaaburgh/lab-kvm/issues/45). Failed runs 47374343052 and 47382702772 show one actual key, subsequent neutral USB reports, no guest completion marker. The 30 s host wait conflates transport and a guest Stall-based observation window under QEMU icount. Controlled CPU contention reproduces this failure class; the exact historical failure causes remain unproven.
- **Evidence:** SOURCE: separate unchanged 30 s transport budget and bounded 120 s total host observation budget, guest progress every 50 completed 10 ms stalls, check key after the full 200 stalls, explicit guest errors, first-seen monotonic wall timings; independent same-candidate HID CI job. No retry of a key mutation, no production or physical change. SIM: legacy failure reproduced; revised normal/one/two-competitor local runs PASS (25.31/48.36/73.67 s completion), corrected PR CI 47396010263 HID PASS (22.05 s), combined #43/#44/#46 CI 47396330892 HID PASS (32.47 s, above legacy deadline). Follow-up separates HID trace from interleaved stdout and rejects malformed records; parser MOCK tests and trace-specific runtime evidence tracked in PR #46. See `docs/esp-emu-validation.md` for exact artifacts and limits. 
- **Acceptance:** actual fresh virtual boards with one real key, neutral after press, all 200 completed guest stalls and no duplicate key, same boot and disarmed/idle final status. Record wall time to each milestone and failures; distinguish transport failure from incomplete guest progress. Investigate whether a slow run completes after the former 30 s deadline rather than asserting a cause from matching symptoms alone. Preserve historical negative evidence and existing physical gates.
- **Estimated scope:** Small.
