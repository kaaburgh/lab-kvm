# Managed SD development artifact (not flash authorization)

The firmware workflow previously compiled the opt-in managed SD variant but only uploaded the inert default development image. It now produces a separate `labkvm-esp32s3-managed-sd-UNFLASHED` archive. It contains the exact standalone bootloader, application, partition table, original IDF flasher metadata, SDK config, dependency lock, partition CSV, and SHA-256 manifest bound to the workflow commit. No NVS image, credentials, backups or generated reports. No automatic flash.

After obtaining the artifact from the specific reviewed CI run, verify offline with:

```sh
PYTHONPATH=host python -m lab_kvm.bundle verify --directory /private/unpacked-artifact --commit EXACT_CI_SHA
```

The verifier checks expected files, exact SHA-256 and length, managed SD/ESP32-S3/16MiB config, ESP binary headers, original IDF flash-file map and the actual partition table entries plus format MD5 checksum. The SHA is the actual checkout commit (PR merge refs may differ from branch head); compare against the CI run metadata. A manifest is not a cryptographic signature or proof of hardware compatibility. No artifact should be flashed before the independent board revision, battery/charger, VBUS, security and verified backup/recovery gates. No Bruce/launcher layout assumed. Initial provisioning and journal images are private local operations and must never be included in this archive. Actual packaging and verification passed in [CI 46491304408](https://github.com/kaaburgh/lab-kvm/actions/runs/46491304408), after correcting the IDF build-directory path. Select the reviewed final candidate, not an earlier artifact solely because this historical run passed.
