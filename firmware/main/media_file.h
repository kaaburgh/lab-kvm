#ifndef LABKVM_MEDIA_FILE_H
#define LABKVM_MEDIA_FILE_H
#include "media_state.h"
#include <stdio.h>

/* Read-only backend. Caller serializes all operations and must ensure that
 * nobody else modifies/truncates the backing file while it is exported.
 * A successful attach transfers ownership of the stream to this object;
 * failed attach leaves ownership with the caller. Open the stream in "rb".
 * No persistent journal, SD mount or network API is implemented here. */
typedef struct {
    media_state state;
    FILE *stream;
} media_file;

void media_file_init(media_file *f, uint64_t last_generation);
bool media_file_attach_ro(media_file *f, FILE *stream, uint64_t generation);
bool media_file_read(media_file *f, uint64_t generation, uint64_t offset,
                     void *buffer, uint32_t length);
bool media_file_detach(media_file *f, uint64_t generation);
/* Release a quarantined stream without clearing quarantine. */
bool media_file_close_fault(media_file *f);
#endif
