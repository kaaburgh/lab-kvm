#include "key_engine.h"
#include <stdint.h>

enum { KEY_MAX_LEASE_MS = 60000, KEY_MIN_HOLD_MS = 20,
       KEY_MAX_HOLD_MS = 250, KEY_OP_TIMEOUT_MS = 1000 };

void key_init(key_engine *e)
{
    *e = (key_engine){.phase = KEY_NEUTRAL_PENDING};
}

void key_disarm(key_engine *e)
{
    if (e->result == KEY_PENDING) e->result = KEY_UNCERTAIN;
    e->armed = false;
    e->lease_until = 0;
    e->modifier = e->key = 0;
    e->phase = KEY_NEUTRAL_PENDING;
}

bool key_arm(key_engine *e, uint64_t now_ms, uint32_t lease_ms)
{
    if (!e->connected || e->phase != KEY_IDLE || e->armed ||
        !lease_ms || lease_ms > KEY_MAX_LEASE_MS ||
        now_ms > UINT64_MAX - lease_ms) return false;
    e->armed = true;
    e->lease_until = now_ms + lease_ms;
    return true;
}

bool key_submit(key_engine *e, uint64_t now_ms, uint8_t modifier, uint8_t key,
                uint16_t hold_ms)
{
    if (!e->connected || !e->armed || e->phase != KEY_IDLE ||
        now_ms >= e->lease_until || now_ms > UINT64_MAX - KEY_OP_TIMEOUT_MS ||
        e->lease_until - now_ms < KEY_OP_TIMEOUT_MS ||
        key < 0x04 || key > 0x65 ||
        hold_ms < KEY_MIN_HOLD_MS || hold_ms > KEY_MAX_HOLD_MS)
        return false;
    e->modifier = modifier;
    e->key = key;
    e->hold_ms = hold_ms;
    e->deadline = now_ms + KEY_OP_TIMEOUT_MS;
    e->phase = KEY_DOWN_PENDING;
    e->result = KEY_PENDING;
    return true;
}

void key_tick(key_engine *e, uint64_t now_ms, bool connected, bool ready,
              key_emit_fn emit, void *ctx)
{
    if (!connected) {
        if (e->connected) key_disarm(e);
        e->connected = false;
        return;
    }
    if (!e->connected) {
        e->connected = true;
        key_disarm(e); // require neutral completion after every enumeration
    }
    if ((e->armed && now_ms >= e->lease_until) ||
        (e->result == KEY_PENDING && now_ms >= e->deadline)) key_disarm(e);

    switch (e->phase) {
    case KEY_NEUTRAL_PENDING:
        if (ready && emit(ctx, 0, 0)) e->phase = KEY_NEUTRAL_IN_FLIGHT;
        break;
    case KEY_NEUTRAL_IN_FLIGHT:
        if (ready) e->phase = KEY_IDLE;
        break;
    case KEY_IDLE:
        break;
    case KEY_DOWN_PENDING:
        if (ready) {
            if (emit(ctx, e->modifier, e->key)) e->phase = KEY_DOWN_IN_FLIGHT;
            else key_disarm(e); // never retry an ambiguous nonzero send
        }
        break;
    case KEY_DOWN_IN_FLIGHT:
        if (ready) {
            e->hold_until = now_ms + e->hold_ms; // operation deadline bounded
            e->phase = KEY_HOLD;
        }
        break;
    case KEY_HOLD:
        if (now_ms >= e->hold_until) {
            e->phase = KEY_UP_PENDING;
            if (ready && emit(ctx, 0, 0)) e->phase = KEY_UP_IN_FLIGHT;
        }
        break;
    case KEY_UP_PENDING:
        if (ready && emit(ctx, 0, 0)) e->phase = KEY_UP_IN_FLIGHT;
        break;
    case KEY_UP_IN_FLIGHT:
        if (ready) {
            e->phase = KEY_IDLE;
            e->result = KEY_COMPLETED;
            e->modifier = e->key = 0;
        }
        break;
    default:
        key_disarm(e);
    }
}
