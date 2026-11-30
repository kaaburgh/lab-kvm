# Bounded image sizes

Managed transfer accepts exactly 4, 8, 16, 32 or 64 MiB (512-byte sectors). The 64 MiB default is retained; choose `image create --size-mib 4` for small probes. Upload uses actual regular-file size, and download requires a canonical X-LabKVM-Image-Bytes response header and optionally an expected size; old firmware without the header fails closed. Status reports storage_bytes. All other generation, journal, SHA and ownership checks remain. No automatic replay. Legacy read-only boot image remains fixed at 64 MiB.

CI exercises actual FAT reports and SCSI eject in OVMF at every supported size, plus a full small-image managed-storage integration test. Physical performance and compatibility remain unmeasured. Compared to 64 MiB, a 4 MiB image reduces nominal bytes in each full-image transfer/pass 16x, not necessarily latency 16x. A payload that does not fit fails offline before transfer.
