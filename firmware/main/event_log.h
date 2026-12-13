#ifndef LABKVM_EVENT_LOG_H
#define LABKVM_EVENT_LOG_H
#include <stdint.h>
#include <stddef.h>
#define EVENT_LOG_CAPACITY 1024
#define EVENT_LOG_PAGE 64
typedef struct {
    uint64_t seq, time_us, generation;
    const char *name; /* static string literal only; never credentials or payload */
    int32_t detail;
} event_record;
typedef struct { uint64_t first_seq, last_seq; size_t count; } event_page;
uint64_t event_log_now(void);
int32_t event_log_elapsed(uint64_t start);
void event_log_emit(const char *name, uint64_t generation, int32_t detail);
/* Task context only. A page is copied under a short lock; no I/O under lock. */
event_page event_log_read(uint64_t after, event_record out[EVENT_LOG_PAGE]);
#endif
