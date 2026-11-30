# Authenticated managed image transfer (development)

The existing HTTPS service exposes POST /v1/storage/upload, POST /v1/storage/export and GET /v1/storage/download. The upload is exactly 64 MiB, scoped to the current boot ID and an explicit increasing generation, with SHA-256 header. The device creates both files exclusively, syncs and verifies both before returning staged. Export is a separate explicit request (202 means pending, not attached). The USB owner publishes exported after attachment, returned after clean SCSI eject, or quarantined/failed. Download is permitted only for the current returned generation and is scoped to the same boot ID. No upload replay, automatic eject, reset, deletion, or recovery. HTTPS identity and bearer auth are mandatory.

The CLI streams file bytes, checks original input metadata, verifies response identity/size and writes downloaded data to a new file atomically. It computes the returned SHA-256, but report nonce and successful UEFI execution remain a separate check. Use the existing control options --url, --ca, --token-file; status supplies boot_id, storage, storage_generation and media_generation.

```bash
# With explicitly selected, provisioned and validated development hardware:
lab-kvm control --url https://DEVICE --ca device.pem --token-file token.txt status
lab-kvm control --url https://DEVICE --ca device.pem --token-file token.txt storage-upload --boot-id BOOT_ID --generation 1 --image run.img
lab-kvm control --url https://DEVICE --ca device.pem --token-file token.txt storage-export --boot-id BOOT_ID --generation 1
# Poll status; only after exported run the explicit EFI probe, then proven eject.
# Only after returned:
lab-kvm control --url https://DEVICE --ca device.pem --token-file token.txt storage-download --boot-id BOOT_ID --generation 1 --output returned.img
```

Generation 1 is an example, not a universal default. On ambiguity query status and stop; never replay a write automatically. No assumption that UEFI issues the required eject. Tests cover host transfer behavior with a mocked HTTP connection and real temporary files. Actual ESP HTTPS service, SD I/O and UEFI same-session interaction remain untested. Do not flash without the board, charger, power/VBUS and recovery gates. Managed build uses sdkconfig.defaults.tembed-managed; default is disabled.
