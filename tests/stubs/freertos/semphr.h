#pragma once
#include <pthread.h>
#include <assert.h>
#include "FreeRTOS.h"
typedef pthread_mutex_t *SemaphoreHandle_t;
static inline SemaphoreHandle_t xSemaphoreCreateMutex(void)
{
    static pthread_mutex_t m=PTHREAD_MUTEX_INITIALIZER;
    return &m;
}
static inline int xSemaphoreTake(SemaphoreHandle_t m,uint32_t ticks)
{
    (void)ticks;assert(pthread_mutex_lock(m)==0);return pdTRUE;
}
static inline void xSemaphoreGive(SemaphoreHandle_t m){assert(pthread_mutex_unlock(m)==0);}
