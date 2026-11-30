# Integrated development handoff

The software-only path now includes actual resident OVMF 20-generation run, actual host HTTPS/QMP feedback with a dynamically compiled second payload, 4–64 MiB image sizes, durable host state and verified result files. The native payload SDK builds on Linux LLVM and runs its simulator identity version in OVMF. See ROADMAP for per-slice evidence.

The independent offline backup verifier from PR #30 is incorporated with its code and tests preserved, along with later host CLI options and physical procedure. No hardware commands were issued. Mac-specific host jobs remain queued at this writing; no claim that they passed. Physical prerequisites (exact board revision, battery/charger/VBUS, verified full flash reads and restore plan, operator approval) are still required before experimental power/flash. First physical run should be a one-image 4 MiB test, then two resident generations, then 20 only after success. No forced writable detach.

Branch integration is not a merge into main. PRs #23 onward are stacked pending verification; earlier PRs #16–22 were merged with CI/evidence reconciliation. See [hardware validation](hardware-validation.md) and [host session](host-session.md).
