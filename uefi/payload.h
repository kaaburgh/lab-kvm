#ifndef LABKVM_PAYLOAD_H
#define LABKVM_PAYLOAD_H
#include "efi_abi.h"
#include <stdbool.h>

/* Narrow, freestanding x64 payload ABI for LabKVM. The caller must trust
 * the payload code: it runs with full UEFI privileges, not in a sandbox.
 * Use only in an explicitly approved runner session. */
typedef struct lk_payload lk_payload;
typedef struct {
    uint8_t nonce[32];
    uint32_t uefi_revision,firmware_revision,block_size;
    uint64_t last_block;
} lk_payload_info;
typedef lk_status (*lk_payload_fn)(lk_payload *,const lk_payload_info *,void *);

/* Writes only a new root 8.3 result file, closes and flushes before success.
 * Names must be uppercase, non-control, non-executable. 16 files max,
 * 8 MiB each, 32 MiB total. Zero-byte files permitted. */
lk_status labkvm_result_write(lk_payload *p,const char *name,const void *data,size_t length);

/* Verify exact loaded USB volume/target marker and fresh nonce. Calls
 * trusted payload once, then writes completion marker last only on success.
 * Closes all handles and calls FlushBlocks. The resident runner separately
 * performs actual SCSI eject; this is not an ownership transfer. */
lk_status labkvm_payload_run(lk_handle image,lk_system_table *st,lk_payload_fn fn,void *context);
#endif
