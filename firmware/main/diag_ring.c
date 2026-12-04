#include "diag.h"
#include <string.h>
_Static_assert(sizeof(diag_record)<=32,"diagnostic record budget");
void diag_ring_add(diag_ring *r,uint64_t us,diag_code code,uint64_t generation,uint32_t value)
{
    if((unsigned)code>=DIAG_EVENT_COUNT||r->latest==UINT64_MAX)return;
    uint64_t seq=++r->latest;
    r->records[(seq-1)%LABKVM_DIAG_CAPACITY]=(diag_record){seq,us,generation,value,code};
    if(r->count<LABKVM_DIAG_CAPACITY)++r->count;
}
bool diag_ring_read(const diag_ring *r,uint64_t after,diag_page *p)
{
    if(after>r->latest)return false;
    memset(p,0,sizeof(*p));
    p->latest=r->latest;p->oldest=r->latest-r->count+1;
    p->lost=after<p->oldest-1?p->oldest-1-after:0;
    p->next=after+p->lost;
    while(p->count<LABKVM_DIAG_PAGE&&p->next<r->latest){
        uint64_t seq=++p->next;
        p->records[p->count++]=r->records[(seq-1)%LABKVM_DIAG_CAPACITY];
    }
    return true;
}
#define DIAG_NAME(e,n) [DIAG_##e]=n,
static const char *const names[]={LABKVM_DIAG_EVENTS(DIAG_NAME)};
#undef DIAG_NAME
const char *diag_name(diag_code c){return (unsigned)c<DIAG_EVENT_COUNT?names[c]:"unknown";}
