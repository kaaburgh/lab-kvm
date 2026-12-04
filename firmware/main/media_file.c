#define _POSIX_C_SOURCE 200809L
#include "event_log.h"
#include "media_file.h"
#include <limits.h>
#include <unistd.h>
#include <fcntl.h>

void media_file_init_journal(media_file *f, uint64_t last_generation, bool clean,
                             media_journal_store_fn store, void *ctx)
{
    *f = (media_file){.journal_store=store,.journal_ctx=ctx};
    media_init(&f->state, last_generation, clean && store != NULL);
}

void media_file_init(media_file *f, uint64_t last_generation)
{
    *f = (media_file){0};
    media_init(&f->state, last_generation, true);
}

static bool sync_stream(FILE *stream,uint64_t generation)
{
    if(fflush(stream)!=0)return false;
    uint64_t start=event_log_now();
    bool ok=fsync(fileno(stream))==0;
    event_log_emit("msc.fsync-us",generation,event_log_elapsed(start));
    return ok;
}

static bool attach(media_file *f, FILE *stream, uint64_t generation, bool writable)
{
    if (!stream || f->stream || !media_local_access(&f->state) ||
        generation <= f->state.generation || (writable && !f->journal_store)) return false;
    /* Contract: the caller opened the writable staging copy in r+b.
     * The ESP FAT VFS does not portably expose access flags via fcntl.
     * Writes and sync still fail closed on an unsuitable stream. */
    if (fseek(stream, 0, SEEK_END)) return false;
    long size = ftell(stream);
    if (size <= 0 || size % 512 || fseek(stream, 0, SEEK_SET)) return false;
    if (writable && !sync_stream(stream,generation)) return false;
    if (!media_publish(&f->state, generation, (uint64_t)size)) return false;
    if (!media_prepare_export(&f->state, generation, writable)) {
        media_fault(&f->state);
        return false;
    }
    bool dirty = !writable || f->journal_store(f->journal_ctx, generation, true);
    if (!media_export(&f->state, generation, true, dirty)) return false;
    f->stream = stream;
    return true;
}

bool media_file_attach_ro(media_file *f, FILE *stream, uint64_t generation)
{
    return attach(f, stream, generation, false);
}

bool media_file_attach_rw(media_file *f, FILE *stream, uint64_t generation)
{
    return attach(f, stream, generation, true);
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

bool media_file_write(media_file *f, uint64_t generation, uint64_t offset,
                      const void *buffer, uint32_t length)
{
    if (!f->stream || !buffer || offset > LONG_MAX ||
        !media_begin_io(&f->state, generation, offset, length, true)) return false;
    /* fflush before reporting success: do not leave data in stdio buffers.
     * Full durability is separate (SYNCHRONIZE CACHE or clean detach). */
    bool ok = fseek(f->stream, (long)offset, SEEK_SET) == 0 &&
              fwrite(buffer, 1, length, f->stream) == length && fflush(f->stream) == 0;
    return media_end_io(&f->state, generation, ok);
}

bool media_file_sync(media_file *f, uint64_t generation)
{
    if (!f->stream || f->state.generation != generation || f->state.in_flight ||
        (f->state.phase != MEDIA_RO && f->state.phase != MEDIA_RW)) return false;
    if (f->state.phase == MEDIA_RO) return true;
    if (sync_stream(f->stream,generation)) return true;
    media_fault(&f->state);
    return false;
}

bool media_file_detach(media_file *f, uint64_t generation)
{
    if (!f->stream || f->state.phase != MEDIA_RO || f->state.in_flight ||
        !media_begin_detach(&f->state, generation, MEDIA_NO_BARRIER)) return false;
    bool closed = fclose(f->stream) == 0;
    f->stream = NULL;
    return media_finish_detach(&f->state, generation, closed, true);
}

bool media_file_prepare_detach_rw(media_file *f, uint64_t generation, media_barrier barrier)
{
    if (!f->stream || !f->journal_store || f->state.phase != MEDIA_RW ||
        f->state.in_flight || !media_begin_detach(&f->state, generation, barrier)) return false;
    uint64_t start=event_log_now();
    bool synced = sync_stream(f->stream,generation);
    event_log_emit("msc.sync-us",generation,event_log_elapsed(start));
    start=event_log_now();
    bool closed = fclose(f->stream) == 0;
    event_log_emit("msc.close-us",generation,event_log_elapsed(start));
    f->stream = NULL;
    if (!synced || !closed) {
        media_fault(&f->state);
        return false;
    }
    f->rw_prepared = true;
    return true;
}

bool media_file_finish_detach_rw(media_file *f, uint64_t generation)
{
    if (!f->rw_prepared || f->stream || !f->journal_store ||
        f->state.phase != MEDIA_QUIESCING || f->state.generation != generation ||
        f->state.in_flight) return false;
    f->rw_prepared = false;
    bool clean = f->journal_store(f->journal_ctx, generation, false);
    return media_finish_detach(&f->state, generation, true, clean);
}

bool media_file_detach_rw(media_file *f, uint64_t generation, media_barrier barrier)
{
    return media_file_prepare_detach_rw(f,generation,barrier) &&
           media_file_finish_detach_rw(f,generation);
}

void media_file_disconnect(media_file *f)
{
    if (f->state.phase == MEDIA_RO) (void)media_file_detach(f,f->state.generation);
    else if (f->state.phase == MEDIA_RW || f->state.phase == MEDIA_QUIESCING ||
             f->state.phase == MEDIA_EXPORT_PREP) media_fault(&f->state);
    if (f->state.phase == MEDIA_QUARANTINED) {
        f->rw_prepared = false;
        (void)media_file_close_fault(f);
    }
}

bool media_file_close_fault(media_file *f)
{
    if (f->state.phase != MEDIA_QUARANTINED || f->state.in_flight) return false;
    if (!f->stream) return true;
    bool closed = fclose(f->stream) == 0;
    f->stream = NULL;
    return closed;
}
