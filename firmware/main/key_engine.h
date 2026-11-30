#ifndef LABKVM_KEY_ENGINE_H
#define LABKVM_KEY_ENGINE_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    KEY_NEUTRAL_PENDING, KEY_NEUTRAL_IN_FLIGHT, KEY_IDLE,
    KEY_DOWN_PENDING, KEY_DOWN_IN_FLIGHT, KEY_HOLD,
    KEY_UP_PENDING, KEY_UP_IN_FLIGHT
} key_phase;

typedef enum { KEY_NO_RESULT, KEY_PENDING, KEY_COMPLETED, KEY_UNCERTAIN } key_result;
typedef bool (*key_emit_fn)(void *ctx, uint8_t modifier, uint8_t key);

typedef struct {
    key_phase phase;
    key_result result;
    bool connected, armed;
    uint64_t lease_until, deadline, hold_until;
    uint16_t hold_ms;
    uint8_t modifier, key;
} key_engine;

/* Single task owns the engine. A transport's ready flag means a previously
 * queued transfer is no longer busy, not that BIOS processed the key. */
void key_init(key_engine *e);
bool key_arm(key_engine *e, uint64_t now_ms, uint32_t lease_ms);
bool key_submit(key_engine *e, uint64_t now_ms, uint8_t modifier, uint8_t key,
                uint16_t hold_ms);
void key_disarm(key_engine *e);
void key_tick(key_engine *e, uint64_t now_ms, bool connected, bool ready,
              key_emit_fn emit, void *ctx);
#endif
