# Dedicated persistent media journal

The standalone development partition table adds media_nvs at 0x410000 (24 KiB), separate from Wi-Fi NVS at 0x9000. It is not a Bruce/launcher partition layout. NVS record labkvm_media/record_v1 is one u64: (generation << 1) | dirty. Dirty generation zero is invalid. The adapter opens an existing record, never calls erase or automatically creates a clean record. A missing record, init error or dirty record must block writable access; dirty can be inspected but cannot be cleared by the adapter unless the dirty transition was successfully committed in this same open session; pre-existing dirty is not recoverable through the normal API. A commit error disables journal writes for that boot. The file backend is responsible for requiring a successful dirty commit before export and a sync/close before clean commit.

For a **verified fresh standalone device only**, a local command generates an initial clean partition image, using the actual ESP-IDF generator. It does not flash:

```bash
PYTHONPATH=host python3 -m lab_kvm new-media-journal --new-device \
  --output /private/path/media-nvs.bin \
  --nvs-generator "$IDF_PATH/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py"
```

Never use this command's output to replace a journal on an existing device, even when the record is missing or damaged. Recovery is a separate operator-approved procedure. No flash instructions are authorized here.

A journal is useful only when the image generation is bound to the backing file and ownership is enforced. The next integration must create fresh generation-specific copies using exclusive creation, never auto-reuse an old output, and only return a successfully handed-back generation. The adapter is compiled but not yet invoked by the USB/board path. Host tests use a stub with commit/failure simulation; initial partition generation uses the real ESP-IDF NVS tool. Actual flash power-loss behavior remains untested.
