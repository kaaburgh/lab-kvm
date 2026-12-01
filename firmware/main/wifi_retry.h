#ifndef LABKVM_WIFI_RETRY_H
#define LABKVM_WIFI_RETRY_H
#include <stdbool.h>
#include <stdint.h>
/* Event-loop owned. Timer posts ticks only, never calls Wi-Fi or control. */
#define LABKVM_WIFI_RETRY_US UINT64_C(5000000)
typedef struct { bool active, pending; uint64_t next; } wifi_retry;
static inline void wifi_retry_start(wifi_retry *r)
{ *r=(wifi_retry){.active=true,.pending=true}; }
static inline void wifi_retry_stop(wifi_retry *r)
{ *r=(wifi_retry){0}; }
static inline void wifi_retry_disconnected(wifi_retry *r)
{ if(r->active)r->pending=true; }
static inline void wifi_retry_connected(wifi_retry *r)
{ r->pending=false; }
static inline bool wifi_retry_take(wifi_retry *r,uint64_t now)
{
    if(!r->active||!r->pending||now<r->next)return false;
    r->pending=false;
    r->next=now>UINT64_MAX-LABKVM_WIFI_RETRY_US?UINT64_MAX:now+LABKVM_WIFI_RETRY_US;
    return true;
}
#endif
