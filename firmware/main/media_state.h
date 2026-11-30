#ifndef LABKVM_MEDIA_STATE_H
#define LABKVM_MEDIA_STATE_H
#include <stdbool.h>
#include <stdint.h>

/* Pure model, not storage implementation. All calls MUST be serialized by
 * the caller (including USB callbacks). Backend owns journal, sync, handles
 * and proofs; a boolean is not independently verified evidence. */
typedef enum {
    MEDIA_LOCAL, MEDIA_READY, MEDIA_EXPORT_PREP, MEDIA_RO, MEDIA_RW,
    MEDIA_QUIESCING, MEDIA_QUARANTINED
} media_phase;
typedef enum { MEDIA_NO_BARRIER, MEDIA_SCSI_EJECT, MEDIA_COOPERATIVE_BARRIER } media_barrier;
typedef struct {
    media_phase phase;
    uint64_t generation, size;
    uint32_t in_flight;
    bool writable;
} media_state;

void media_init(media_state *s, uint64_t last_generation, bool journal_clean);
bool media_publish(media_state *s, uint64_t generation, uint64_t size);
bool media_prepare_export(media_state *s, uint64_t generation, bool writable);
bool media_export(media_state *s, uint64_t generation, bool backend_ready, bool dirty_marker_durable);
bool media_begin_io(media_state *s, uint64_t generation, uint64_t offset, uint32_t length, bool write);
bool media_end_io(media_state *s, uint64_t generation, bool success);
bool media_begin_detach(media_state *s, uint64_t generation, media_barrier barrier);
bool media_finish_detach(media_state *s, uint64_t generation, bool backend_synced, bool journal_clean);
void media_fault(media_state *s);
bool media_local_access(const media_state *s);
#endif
