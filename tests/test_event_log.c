#include "event_log.h"
#include <assert.h>
#include <pthread.h>
static void *writer(void *arg){
    (void)arg;
    for(int i=0;i<800;i++)event_log_emit("test",1,i);
    return 0;
}
int main(void){
    event_record page[EVENT_LOG_PAGE];
    event_page p=event_log_read(0,page);
    assert(p.first_seq==1&&p.last_seq==0&&p.count==0);
    pthread_t a,b;
    assert(!pthread_create(&a,0,writer,0));assert(!pthread_create(&b,0,writer,0));
    assert(!pthread_join(a,0));assert(!pthread_join(b,0));
    p=event_log_read(0,page);
    assert(p.first_seq==577&&p.last_seq==1600&&p.count==EVENT_LOG_PAGE);
    uint64_t cursor=576,previous=0;
    do{
        p=event_log_read(cursor,page);
        for(size_t i=0;i<p.count;i++){
            assert(page[i].seq==++cursor&&page[i].generation==1);
            assert(page[i].time_us>=previous);previous=page[i].time_us;
        }
    }while(p.count);
    assert(cursor==1600&&event_log_read(UINT64_MAX,page).count==0);
}
