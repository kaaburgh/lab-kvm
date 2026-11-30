#include "media_file.h"
#include <limits.h>

void media_file_init(media_file *f, uint64_t last_generation)
{
    f->stream = NULL;
    media_init(&f->state, last_generation, true);
}

bool media_file_attach_ro(media_file *f, FILE *stream, uint64_t generation)
{
    if (!stream || f->stream || !media_local_access(&f->state) ||
        generation <= f->state.generation) return false;
    if (fseek(stream, 0, SEEK_END)) return false;
    long size = ftell(stream);
    if (size <= 0 || size % 512 || fseek(stream, 0, SEEK_SET)) return false;
    if (!media_publish(&f->state, generation, (uint64_t)size)) return false;
    if (!media_prepare_export(&f->state, generation, false) ||
        !media_export(&f->state, generation, true, false)) {
        media_fault(&f->state);
        return false;
    }
    f->stream = stream;
    return true;
}

bool media_file_read(media_file *f, uint64_t generation, uint64_t offset,
                     void *buffer, uint32_t length)
{
    if (!f->stream || !buffer || offset > LONG_MAX ||
        !media_begin_io(&f->state, generation, offset, length, false)) return false;
    bool ok = fseek(f->stream, (long)offset, SEEK_SET) == 0 &&
              fread(buffer, 1, length, f->stream) == length;
    return media_end_io(&f->state, generation, ok);
}

bool media_file_detach(media_file *f, uint64_t generation)
{
    if (!f->stream || f->state.in_flight ||
        !media_begin_detach(&f->state, generation, MEDIA_NO_BARRIER)) return false;
    bool closed = fclose(f->stream) == 0;
    f->stream = NULL;
    return media_finish_detach(&f->state, generation, closed, true);
}

bool media_file_close_fault(media_file *f)
{
    if (f->state.phase != MEDIA_QUARANTINED || f->state.in_flight) return false;
    if (!f->stream) return true;
    bool closed = fclose(f->stream) == 0;
    f->stream = NULL;
    return closed;
}
