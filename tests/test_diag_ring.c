#include "diag.h"
#include <assert.h>
#include <string.h>
static diag_ring ring;
int main(void)
{
    diag_page p,q;
    assert(diag_ring_read(&ring,0,&p)&&p.oldest==1&&p.latest==0&&p.next==0&&p.count==0);
    assert(!diag_ring_read(&ring,1,&p));
    for(unsigned i=1;i<=LABKVM_DIAG_CAPACITY+7;++i)diag_ring_add(&ring,i*10,DIAG_BOOT,i,123);
    assert(diag_ring_read(&ring,0,&p)&&p.oldest==8&&p.lost==7&&p.count==LABKVM_DIAG_PAGE);
    assert(p.records[0].seq==8&&p.records[0].us==80&&p.records[0].generation==8&&p.records[0].value==123);
    assert(diag_ring_read(&ring,0,&q)&&memcmp(&p,&q,sizeof p)==0);
    uint64_t cursor=p.next;size_t total=p.count;
    while(cursor<p.latest){assert(diag_ring_read(&ring,cursor,&p)&&!p.lost);total+=p.count;cursor=p.next;}
    assert(total==LABKVM_DIAG_CAPACITY&&diag_ring_read(&ring,cursor,&p)&&!p.count&&!p.lost);
    assert(!diag_ring_read(&ring,cursor+1,&p));
    assert(!strcmp(diag_name(DIAG_MSC_EJECT_PREPARED),"msc.eject_prepared"));
    for(unsigned i=0;i<DIAG_EVENT_COUNT;++i)assert(strcmp(diag_name((diag_code)i),"unknown"));
    assert(diag_us(UINT64_MAX)==UINT32_MAX);
}
