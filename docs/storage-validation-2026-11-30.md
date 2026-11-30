# Storage validation, 2026-11-30

PRs #11 through #15 passed all four CI workflows and were merged into main (48e107671f7631342048b2f633839760a81b6570). This includes default and opt-in SD compilation, writable file and MSC callback tests, real NVS generator and simulated journal failures. No physical target was accessed.

PR #16 onward: multiple workflows failed before reporting job steps; workflow job log retrieval returned BlobNotFound/404. A rerun of firmware workflow 46465555142 failed again. Root cause not established; no full CI claim. The local container has cc and OpenSSL but cannot resolve github.com for git clone; exact selected source files were copied from the connector and verified via git hash-object.

Local verification on PR #18 head 7c8c6b81ab7bfd3c63afbf69fd71cf0df3a81ad2:

- media_stage.c: 31adae8fce41f540782a2048e46ad23ab8ca9ece
- media_stage.h: 9b21fab184db6744d5cbf373a57d067ad0c50a10
- test_media_stage.c: af93dc45b41f11efc582f75374213702938e139a
- cc -std=c11 -Wall -Wextra -Werror -I. media_stage.c test_media_stage.c -lcrypto -o test_stage; ./test_stage: PASS
- control.py: c7641d365e09e83820e18226d5379fbea99b9347
- storage.py: bd95983f915099b4b74f718df4b287f6de65cfcf
- test_storage.py: ddeb08d695915274a1ad334715a5908ca0227a81
- python -m unittest -v test_storage: 3/3 PASS (mock HTTPS connection, real temporary files).

The latest staged/managed/HTTP firmware is not yet compiled and must not be merged or flashed on this evidence alone. Next: restore CI or build exact branch under ESP-IDF 5.5.2, add a real storage-service integration test with injected journal/USB transport, then exercise actual transfer on selected hardware after backup and power/charger validation. UEFI eject support remains unresolved; FlushBlocks alone is not safe handoff. The fixed 64 MiB image incurs two writes and two read-back verification passes; 10 MHz SPI timing and 300 s upload receive limit require measurement and may motivate smaller disposable images.

No credentials, backups or physical reports were stored in Git.
