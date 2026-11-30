#include "media_state.h"
#include <limits.h>

void media_init(media_state *s, uint64_t last_generation, bool journal_clean)
{
    *s = (media_state){.phase = journal_clean ? MEDIA_LOCAL : MEDIA_QUARANTINED,
                       .generation = last_generation};
}

bool media_publish(media_state *s, uint64_t generation, uint64_t size)
{
    if (!media_local_access(s) || generation <= s->generation || !size || size % 512)
        return false;
    s->generation = generation;
    s->size = size;
    s->phase = MEDIA_READY;
    return true;
}

bool media_prepare_export(media_state *s, uint64_t generation, bool writable)
{
    if (s->phase != MEDIA_READY || s->generation != generation || s->in_flight) return false;
    s->writable = writable;
    s->phase = MEDIA_EXPORT_PREP;
    return true;
}

bool media_export(media_state *s, uint64_t generation, bool backend_ready, bool dirty_marker_durable)
{
    if (s->phase != MEDIA_EXPORT_PREP || s->generation != generation) return false;
    if (!backend_ready || (s->writable && !dirty_marker_durable)) {
        media_fault(s);
        return false;
    }
    s->phase = s->writable ? MEDIA_RW : MEDIA_RO;
    return true;
}

bool media_begin_io(media_state *s, uint64_t generation, uint64_t offset, uint32_t length, bool write)
{
    if ((s->phase != MEDIA_RO && s->phase != MEDIA_RW) ||
        (write && s->phase != MEDIA_RW) || generation != s->generation ||
        !length || offset > s->size || length > s->size - offset ||
        s->in_flight == UINT32_MAX) return false;
    ++s->in_flight;
    return true;
}

bool media_end_io(media_state *s, uint64_t generation, bool success)
{
    if (generation != s->generation || !s->in_flight) {
        media_fault(s);
        return false;
    }
    --s->in_flight;
    if (!success) media_fault(s);
    return success && s->phase != MEDIA_QUARANTINED;
}

bool media_begin_detach(media_state *s, uint64_t generation, media_barrier barrier)
{
    if ((s->phase != MEDIA_RO && s->phase != MEDIA_RW) || generation != s->generation)
        return false;
    if (s->phase == MEDIA_RW && barrier != MEDIA_SCSI_EJECT &&
        barrier != MEDIA_COOPERATIVE_BARRIER) return false;
    s->phase = MEDIA_QUIESCING; // new IO denied, existing IO allowed to drain
    return true;
}

bool media_finish_detach(media_state *s, uint64_t generation, bool backend_synced, bool journal_clean)
{
    if (s->phase != MEDIA_QUIESCING || generation != s->generation || s->in_flight)
        return false;
    if (!backend_synced || !journal_clean) {
        media_fault(s);
        return false;
    }
    // A generation may not be re-exported once handed back to local owner.
    s->phase = MEDIA_LOCAL;
    s->writable = false;
    s->size = 0;
    return true;
}

void media_fault(media_state *s)
{
    // Conservative: even a read-only transport error is quarantined.
    // Recovery is deliberately not exposed through the normal state API.
    s->phase = MEDIA_QUARANTINED;
}

bool media_local_access(const media_state *s)
{
    return (s->phase == MEDIA_LOCAL || s->phase == MEDIA_READY) && !s->in_flight;
}
