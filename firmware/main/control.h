#ifndef LABKVM_CONTROL_H
#define LABKVM_CONTROL_H
#include <stdbool.h>
#include <stdint.h>
#include "key_engine.h"
typedef struct {
    bool connected, armed;
    key_phase phase;
    key_result result;
    uint32_t lease_id, seq;
} control_status;
bool control_get_status(control_status *out);
bool control_arm(uint32_t duration, uint32_t *lease_id);
bool control_key(uint32_t lease_id, uint32_t seq, uint8_t mod, uint8_t key, uint16_t hold);
void control_force_disarm(void);
const char *control_serial(void);
#endif
