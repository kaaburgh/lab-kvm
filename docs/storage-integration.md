# Managed storage integration test, 2026-11-30

The integration executable links actual storage_service, media_stage, media_state, media_file, media_journal and MSC callback code. It uses real 64 MiB files and SHA-256; only FreeRTOS mutex, NVS hardware commit and USB transport are simulated. The test drives two successful generations, exact output sectors and unchanged input hashes, rejects access during export, aborts a partial upload, expires an export, and quarantines an active generation on reset. Separate process invocations exercise inherited dirty journal and clean-commit failure. It does not simulate concurrent threads, USB packets, ESP-IDF or FatFs itself.

The service now owns HID disarm at transfer reservations (before local file open), export request and download start. A quarantined service refuses further HID arming as well as storage access. No lock is acquired by the disarm callback; firmware uses its existing atomic flag.

Local result: all three invocations passed with -Wall -Wextra -Werror. Exact source from PR #18 parent 9af4346ad1ea4133d435a98eb374c8c2cf299e70 verified by git hash-object; the changed source and test blobs were also hashed locally:

- storage_service.c 73c81ec4c6926ca3594e998c9a6bbbce95832d3f
- test_storage_service.c 0e158a32d7fb29b18e96d93e93cf64bc09dc19c7
- tests/stubs/freertos/FreeRTOS.h 873a79ddac1a2caa58c8b1b1c0305616fd1e3284
- tests/stubs/freertos/semphr.h 0ecf6d1dfd675f57fea584dae32a4bb75d20c216
- media_state.c 40ed7a4ae8cb42a96b989481efb0598f57e4e21b
- media_file.c ac9ffbf6e73e279648ebbaedfd99cf1870df65d9
- media_journal.c 8ecf09e768a241b10db6317fd4530e5ee324f1a7
- media_stage.c 31adae8fce41f540782a2048e46ad23ab8ca9ece
- msc_empty.c cfc2af7292f4b8ad2e99ca6384099a39e7e753a6

Reproduce from the checkout with the storage service commands in firmware.yml. ESP32-S3 build and GitHub CI still blocked; the tests are not physical evidence. The test is deliberately additive rather than a substitute for the real firmware build.
