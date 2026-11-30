#include "media_state.h"
#include <assert.h>
#include <stdint.h>

static void ready(media_state *s, bool rw)
{
    media_init(s, 0, true);
    assert(media_publish(s, 1, 4096));
    assert(media_prepare_export(s, 1, rw));
    assert(!media_local_access(s));
    assert(media_export(s, 1, true, rw));
}

int main(void)
{
    media_state s;
    ready(&s, true);
    assert(!media_local_access(&s));
    assert(!media_publish(&s, 2, 4096));
    assert(!media_begin_io(&s, 2, 0, 512, false));
    assert(!media_begin_io(&s, 1, UINT64_MAX, 512, false));
    assert(!media_begin_io(&s, 1, 4095, 2, true));
    assert(!media_begin_io(&s, 1, 0, 0, true));
    assert(media_begin_io(&s, 1, 4095, 1, true));
    assert(!media_begin_detach(&s, 1, MEDIA_NO_BARRIER));
    assert(!media_begin_detach(&s, 1, (media_barrier)99));
    assert(media_begin_detach(&s, 1, MEDIA_SCSI_EJECT));
    assert(!media_begin_io(&s, 1, 0, 512, false));
    assert(!media_finish_detach(&s, 1, true, true));
    assert(media_end_io(&s, 1, true));
    assert(media_finish_detach(&s, 1, true, true));
    assert(media_local_access(&s));
    assert(!media_prepare_export(&s, 1, true));
    assert(!media_publish(&s, 1, 4096));
    assert(!media_publish(&s, 2, 1));
    assert(media_publish(&s, 2, 4096));

    ready(&s, false);
    assert(!media_begin_io(&s, 1, 0, 512, true));
    assert(media_begin_io(&s, 1, 0, 512, false));
    assert(media_end_io(&s, 1, true));
    assert(media_begin_detach(&s, 1, MEDIA_NO_BARRIER));
    assert(media_finish_detach(&s, 1, true, true));

    media_init(&s, 4, false);
    assert(s.phase == MEDIA_QUARANTINED && !media_local_access(&s));
    assert(!media_publish(&s, 5, 4096));
    media_init(&s, 4, true);
    assert(media_publish(&s, 5, 4096));
    assert(media_prepare_export(&s, 5, true));
    assert(!media_export(&s, 5, true, false));
    assert(s.phase == MEDIA_QUARANTINED);

    ready(&s, true);
    assert(media_begin_io(&s, 1, 0, 512, true));
    assert(!media_end_io(&s, 1, false));
    assert(s.phase == MEDIA_QUARANTINED && !media_local_access(&s));
    ready(&s, true);
    assert(media_begin_detach(&s, 1, MEDIA_COOPERATIVE_BARRIER));
    assert(!media_finish_detach(&s, 1, false, true));
    assert(s.phase == MEDIA_QUARANTINED);
    ready(&s, true);
    assert(media_begin_detach(&s, 1, MEDIA_COOPERATIVE_BARRIER));
    assert(!media_finish_detach(&s, 1, true, false));
    assert(s.phase == MEDIA_QUARANTINED);
    ready(&s, true);
    media_fault(&s);
    assert(!media_local_access(&s) && !media_begin_io(&s, 1, 0, 512, true));
    ready(&s, true);
    assert(media_begin_io(&s, 1, 0, 512, true));
    assert(!media_end_io(&s, 99, true));
    assert(s.phase == MEDIA_QUARANTINED);
    return 0;
}
