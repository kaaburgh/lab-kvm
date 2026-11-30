#include "key_engine.h"
#include <assert.h>
#include <stddef.h>

typedef struct {
    unsigned count, down, neutral;
    bool fail;
    uint8_t modifier, key;
} transport;

static bool emit(void *ctx, uint8_t mod, uint8_t key)
{
    transport *t = ctx;
    ++t->count;
    if (mod || key) ++t->down; else ++t->neutral;
    t->modifier = mod;
    t->key = key;
    return !t->fail;
}

static void tick(key_engine *e, transport *t, uint64_t time, bool connected, bool ready)
{
    key_tick(e, time, connected, ready, emit, t);
}

static void prepare(key_engine *e, transport *t)
{
    key_init(e);
    *t = (transport){0};
    assert(!key_arm(e, 0, 5000));
    tick(e,t,0,true,true);
    assert(e->phase == KEY_NEUTRAL_IN_FLIGHT && t->neutral == 1);
    assert(!key_arm(e, 1, 5000));
    tick(e,t,10,true,true);
    assert(key_arm(e,10,5000));
    assert(!key_arm(e,11,5000)); // no implicit lease extension
}

int main(void)
{
    key_engine e;
    transport t;
    prepare(&e,&t);
    assert(!key_submit(&e,11,0,0,50));
    assert(!key_submit(&e,11,0,4,0));
    assert(!key_submit(&e,11,0,4,251));
    assert(key_submit(&e,20,2,4,50));
    assert(!key_submit(&e,21,0,5,50));
    tick(&e,&t,21,true,false);
    assert(t.down==0);
    tick(&e,&t,30,true,true);
    assert(t.down==1 && t.modifier==2 && t.key==4);
    tick(&e,&t,40,true,false);
    tick(&e,&t,50,true,true);
    tick(&e,&t,99,true,true);
    assert(t.neutral==1);
    tick(&e,&t,100,true,true);
    assert(t.neutral==2 && e.result==KEY_PENDING);
    tick(&e,&t,110,true,true);
    assert(e.result==KEY_COMPLETED && e.phase==KEY_IDLE);
    assert(t.down==1);
    assert(!key_submit(&e,4500,0,4,50)); // inadequate lease margin

    prepare(&e,&t);
    assert(key_submit(&e,20,0,4,50));
    t.fail=true;
    tick(&e,&t,30,true,true);
    assert(e.result==KEY_UNCERTAIN && !e.armed && t.down==1);
    t.fail=false;
    tick(&e,&t,40,true,true);
    tick(&e,&t,50,true,true);
    assert(t.down==1 && t.neutral==2 && e.phase==KEY_IDLE);

    prepare(&e,&t);
    assert(key_submit(&e,20,0,4,50));
    tick(&e,&t,30,true,true);
    tick(&e,&t,31,false,false);
    assert(e.result==KEY_UNCERTAIN && !e.armed);
    tick(&e,&t,40,true,true);
    tick(&e,&t,50,true,true);
    assert(t.down==1 && t.neutral==2 && !e.armed);

    prepare(&e,&t);
    assert(key_submit(&e,20,0,4,50));
    tick(&e,&t,1020,true,false);
    assert(e.result==KEY_UNCERTAIN && !e.armed && t.down==0);
    tick(&e,&t,1030,true,true);
    tick(&e,&t,1040,true,true);
    assert(e.phase==KEY_IDLE && t.neutral==2);

    prepare(&e,&t);
    assert(key_submit(&e,20,0,4,50));
    tick(&e,&t,30,true,true);
    tick(&e,&t,40,true,true);
    tick(&e,&t,90,true,false);
    assert(e.phase==KEY_UP_PENDING);
    tick(&e,&t,1020,true,false);
    assert(e.result==KEY_UNCERTAIN && !e.armed);
    tick(&e,&t,1030,true,true);
    tick(&e,&t,1040,true,true);
    assert(e.phase==KEY_IDLE && t.down==1 && t.neutral==2);

    prepare(&e,&t);
    tick(&e,&t,5010,true,true);
    assert(!e.armed && e.phase==KEY_NEUTRAL_IN_FLIGHT);
    return 0;
}
