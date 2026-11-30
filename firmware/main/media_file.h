#ifndef LABKVM_MEDIA_FILE_H
#define LABKVM_MEDIA_FILE_H
#include "media_state.h"
#include <stdio.h>

/* All calls must be serialized. No concurrent external mutation of the
 * backing file. Successful attach transfers stream ownership; failure
 * leaves it with the caller. RW requires a durable, exclusive journal
 * and a verified pre-existing output copy (never open in append mode). */
typedef bool (*media_journal_store_fn)(void *ctx, uint64_t generation, bool dirty);

typedef struct {
    media_state state;
    FILE *stream;
    media_journal_store_fn journal_store;
    void *journal_ctx;
    bool rw_prepared;
} media_file;

void media_file_init(media_file *f, uint64_t last_generation);
/* clean must derive from a successfully loaded durable record. Missing or
 * corrupt records are not clean. Call once at startup, never as recovery. */
void media_file_init_journal(media_file *f, uint64_t last_generation, bool clean,
                             media_journal_store_fn store, void *ctx);
bool media_file_attach_ro(media_file *f, FILE *stream, uint64_t generation);
bool media_file_attach_rw(media_file *f, FILE *stream, uint64_t generation);
bool media_file_read(media_file *f, uint64_t generation, uint64_t offset,
                     void *buffer, uint32_t length);
bool media_file_write(media_file *f, uint64_t generation, uint64_t offset,
                      const void *buffer, uint32_t length);
bool media_file_sync(media_file *f, uint64_t generation);
/* RO detach only. RW needs a validated barrier from the USB owner. */
bool media_file_detach(media_file *f, uint64_t generation);
bool media_file_prepare_detach_rw(media_file *f, uint64_t generation, media_barrier barrier);
bool media_file_finish_detach_rw(media_file *f, uint64_t generation);
bool media_file_detach_rw(media_file *f, uint64_t generation, media_barrier barrier);
/* Unexpected disconnect: quarantine RW; close stream, never clear dirty. */
void media_file_disconnect(media_file *f);
bool media_file_close_fault(media_file *f);
#endif
