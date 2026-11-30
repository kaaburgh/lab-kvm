#ifndef LABKVM_MSC_MEDIA_H
#define LABKVM_MSC_MEDIA_H
#include "media_file.h"

/* Owner task only, except msc_media_note_bus_reset (ISR-safe flag). No
 * automatic recovery and no general remote attach in this slice. */
typedef struct {
    media_phase phase;
    uint64_t generation, size;
    bool eject_pending;
} msc_media_status;

bool msc_media_init_journal(uint64_t generation,bool clean,
                            media_journal_store_fn store,void *ctx);
bool msc_media_attach_ro(FILE *stream, uint64_t generation);
bool msc_media_attach_rw(FILE *stream, uint64_t generation);
msc_media_status msc_media_get_status(void);
void msc_media_note_bus_reset(void);
void msc_media_service(void);
void msc_media_disconnect(void);
#endif
