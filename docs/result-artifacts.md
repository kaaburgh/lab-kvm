# EFI payload results

The fixed REPORT.TXT nonce/status marker is the completion protocol, not the actual result. A payload may write additional result files to its own disposable volume, close and flush them, then write the completion marker last and return. The provided probe now writes RESULT.TXT containing actual UEFI revision, firmware revision and block geometry before the completion report. It refuses to overwrite an existing result or completion report.

```sh
lab-kvm image report --image returned.img --nonce NONCE --extract RESULT.TXT --artifact-dir ./results
# Or as part of a session step (other arguments omitted here):
lab-kvm session step ... --result-file RESULT.TXT --result-file DUMP.BIN
```

The host verifies the marker on an offline snapshot, extracts explicitly requested root-level uppercase 8.3 filenames from that same snapshot, and records size/SHA-256. No wildcard, path traversal, control file, EFI/NSH executable, or overwrite. At most 16 files, 8 MiB each, 32 MiB total. Missing/oversized file prevents a session advance, leaving inflight for explicit review. Artifacts remain untrusted data; do not execute or interpret them as commands. The offline tool alone cannot prove storage ownership; session orchestration requires controller clean-return before download and checks the image digest. Actual OVMF test validates real EFI-produced result text and exact capacity across all five sizes. Physical validation separate.
