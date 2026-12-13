#define _POSIX_C_SOURCE 200809L
#include "event_log.h"
#include <limits.h>
#ifdef ESP_PLATFORM
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/portmacro.h"
static portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
#define LOCK() portENTER_CRITICAL(&mux)
#define UNLOCK() portEXIT_CRITICAL(&mux)
uint64_t event_log_now(void){return (uint64_t)esp_timer_get_time();}
#else
#include <pthread.h>
#include <time.h>
static pthread_mutex_t mux=PTHREAD_MUTEX_INITIALIZER;
#define LOCK() pthread_mutex_lock(&mux)
#define UNLOCK() pthread_mutex_unlock(&mux)
uint64_t event_log_now(void){
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000+(uint64_t)t.tv_nsec/1000;
}
#endif
static event_record ring[EVENT_LOG_CAPACITY];
static uint64_t last;
int32_t event_log_elapsed(uint64_t start){
    uint64_t elapsed=event_log_now()-start;
    return elapsed>INT32_MAX?INT32_MAX:(int32_t)elapsed;
}
void event_log_emit(const char *name,uint64_t generation,int32_t detail){
    LOCK();
    if(last!=UINT64_MAX){
        ++last;
        ring[(last-1)%EVENT_LOG_CAPACITY]=(event_record){last,event_log_now(),generation,name,detail};
    }
    UNLOCK();
}
event_page event_log_read(uint64_t after,event_record out[EVENT_LOG_PAGE]){
    LOCK();
    event_page p={last>EVENT_LOG_CAPACITY?last-EVENT_LOG_CAPACITY+1:1,last,0};
    if(after<last){
        uint64_t seq=after+1;
        if(seq<p.first_seq)seq=p.first_seq;
        for(;;){
            out[p.count++]=ring[(seq-1)%EVENT_LOG_CAPACITY];
            if(p.count==EVENT_LOG_PAGE||seq==last)break;
            ++seq;
        }
    }
    UNLOCK();
    return p;
}
