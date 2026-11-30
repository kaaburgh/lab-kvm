# Journal-gated writable file backend

The same file backend can now read and write a pre-existing, exclusive writable staging copy using real stdio/FAT VFS I/O. It requires an injected durable journal store and a successfully loaded clean record at startup. The immutable input must be distinct from the writable output. No automatic creation, truncation or formatting. Caller must open r+b (not append) and keep all other access excluded.

Before RW becomes visible, synchronize the image and persist a dirty generation. On every write, check bounds and flush stdio. SYNCHRONIZE CACHE can call media_file_sync (fflush + fsync); it does not transfer ownership or clear the dirty record. In IDF 5.5.2 [vfs_fat.c](https://github.com/espressif/esp-idf/blob/v5.5.2/components/fatfs/vfs/vfs_fat.c), fsync delegates to FatFs f_sync. Physical power-loss durability is still unproven.

Only a validated SCSI eject or future cooperative barrier permits RW detach. First stop new I/O, drain, sync, close, then persist clean; if anything fails, quarantine and do not clear dirty. Unexpected disconnect quarantines RW, even if a report is already present. Boot with dirty/missing journal is not clean. There is no normal recovery override. A future adapter must bind the persistent record to the actual staged generation and enforce the single-owner contract, including after reset/provisioning.

Host tests exercise actual reads/writes on temporary files, verified bytes after close, stale generation and range rejection, injected journal failures, unexpected disconnect and failed reads. Journal storage in these tests is simulated; the persistent NVS adapter and USB callback integration are separate. Default firmware remains RO/no-medium; no path currently opens writable media. No hardware evidence.
