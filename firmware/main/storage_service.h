#ifndef LABKVM_STORAGE_SERVICE_H
#define LABKVM_STORAGE_SERVICE_H
#include "media_journal.h"
#include "media_stage.h"

typedef enum { STORAGE_DISABLED, STORAGE_IDLE, STORAGE_UPLOADING,
    STORAGE_STAGED, STORAGE_EXPORT_PENDING, STORAGE_EXPORTED,
    STORAGE_RETURNED, STORAGE_DOWNLOADING, STORAGE_FAILED,
    STORAGE_QUARANTINED } storage_phase;
typedef struct { storage_phase phase; uint32_t generation,size; uint64_t media_generation; } storage_status;

/* Init/poll in USB owner task only. The HTTP server is the sole local
 * transfer caller. Never call upload/download operations from USB callbacks. */
bool storage_init(const char *dir,media_journal *journal);
void storage_poll(bool usb_ready,bool hid_neutral,uint64_t now_ms);
storage_status storage_get_status(void);
const char *storage_phase_name(storage_phase phase);
bool storage_control_allowed(void);
bool storage_upload_begin(uint32_t generation,uint32_t size,const uint8_t expected[32]);
bool storage_upload_append(const void *data,uint32_t len);
bool storage_upload_finish(void);
void storage_upload_abort(void);
bool storage_request_export(uint32_t generation,uint64_t now_ms);
FILE *storage_download_begin(uint32_t generation);
void storage_download_end(FILE *f);
#endif
