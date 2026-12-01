# Exact candidate Mac host gate (offline)

From the repository checkout for the reviewed candidate (match the tree used by the firmware/EFI artifacts; record both commit identifiers if CI tested a PR merge ref):

```sh
git rev-parse HEAD
git status --short
python3 --version
mformat -V
PYTHONPATH=host python3 -m unittest discover -s tests -v
PYTHONPATH=host LABKVM_TEST_FAT=1 python3 -m unittest discover -s tests -p test_image.py -v
```

Install Python 3.11+ and mtools via the normal Mac package manager if absent. Do not connect any physical target for these tests. The real FAT roundtrip creates a disposable 4 MiB image, injects a synthetic nonce-bound report and checks extraction/rejection. It does not execute EFI. Record actual Mac architecture, OS and tool versions, output and exact SHA. CI runs the same smoke test on macOS, but the intended Mac check is preferable before installation. If either fails, stop before experimental flash. No new platform abstraction.
