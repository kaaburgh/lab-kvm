#ifndef LABKVM_MEDIA_JOURNAL_H
#define LABKVM_MEDIA_JOURNAL_H
#include "esp_err.h"
#include "nvs.h"
#include <stdbool.h>
#include <stdint.h>

#define MEDIA_JOURNAL_MAX_GENERATION (UINT64_MAX >> 1)

typedef struct {
    nvs_handle_t handle;
    uint64_t generation;
    bool opened, healthy, dirty, active_dirty;
} media_journal;

/* Open exactly once at startup. Missing, invalid or dirty records are not
 * permission to start a new writable run. Never erase/reinitialize here. */
esp_err_t media_journal_open(media_journal *j);
bool media_journal_store(void *ctx,uint64_t generation,bool dirty);
void media_journal_close(media_journal *j);
#endif
