#define _POSIX_C_SOURCE 200809L
#include "media_file.h"
#include <assert.h>
#include <string.h>
#include <unistd.h>

typedef struct {
    uint64_t generation;
    bool dirty, fail;
    unsigned stores;
} journal;
static bool store(void *ctx,uint64_t generation,bool dirty)
{
    journal *j=ctx;
    ++j->stores;
    if(j->fail)return false;
    if(dirty)assert(!j->dirty && generation>j->generation);
    else assert(j->dirty && generation==j->generation);
    j->generation=generation;j->dirty=dirty;return true;
}
static FILE *image(void)
{
    FILE *f=tmpfile();
    assert(f);
    unsigned char b[1024]={0};
    assert(fwrite(b,1,sizeof b,f)==sizeof b && fflush(f)==0);
    return f;
}
int main(void)
{
    media_file f; journal j={.generation=4};
    unsigned char b[512],v[512];memset(b,0x5a,sizeof b);
    FILE *a=image();
    media_file_init(&f,4);
    assert(!media_file_attach_rw(&f,a,5));
    media_file_init_journal(&f,4,true,store,&j);
    assert(media_file_attach_rw(&f,a,5) && j.dirty && j.stores==1);
    assert(!media_file_detach(&f,5));
    assert(!media_file_detach_rw(&f,5,MEDIA_NO_BARRIER));
    assert(!media_file_write(&f,4,0,b,sizeof b));
    assert(!media_file_write(&f,5,513,b,sizeof b));
    assert(media_file_write(&f,5,510,b,sizeof b));
    assert(media_file_read(&f,5,510,v,sizeof v) && !memcmp(b,v,sizeof b));
    assert(media_file_sync(&f,5) && j.dirty);
    int fd=dup(fileno(a));assert(fd>=0);
    assert(media_file_detach_rw(&f,5,MEDIA_SCSI_EJECT));
    assert(!j.dirty && j.generation==5 && j.stores==2 && media_local_access(&f.state));
    assert(pread(fd,v,sizeof v,510)==sizeof v && !memcmp(b,v,sizeof b));
    close(fd);
    a=image();assert(!media_file_attach_rw(&f,a,5));
    assert(media_file_attach_rw(&f,a,6) && j.dirty);
    assert(media_file_write(&f,6,0,b,sizeof b));
    media_file_disconnect(&f);
    assert(j.dirty && f.state.phase==MEDIA_QUARANTINED && !f.stream);
    media_file_init_journal(&f,j.generation,!j.dirty,store,&j);
    a=image();assert(!media_file_attach_rw(&f,a,7));fclose(a);
    assert(!media_local_access(&f.state));

    j=(journal){.generation=10,.fail=true};
    media_file_init_journal(&f,10,true,store,&j);
    a=image();assert(!media_file_attach_rw(&f,a,11));
    assert(f.state.phase==MEDIA_QUARANTINED && !f.stream);fclose(a);
    j=(journal){.generation=20};
    media_file_init_journal(&f,20,true,store,&j);
    a=image();assert(media_file_attach_rw(&f,a,21));
    j.fail=true;
    assert(!media_file_detach_rw(&f,21,MEDIA_SCSI_EJECT));
    assert(j.dirty && f.state.phase==MEDIA_QUARANTINED && !f.stream);
    j=(journal){.generation=30};
    media_file_init_journal(&f,30,true,store,&j);
    a=image();assert(media_file_attach_rw(&f,a,31));
    /* Fault injection: truncate a backing file behind the owner. */
    assert(ftruncate(fileno(a),0)==0);
    assert(!media_file_read(&f,31,0,v,sizeof v));
    assert(f.state.phase==MEDIA_QUARANTINED && j.dirty);
    assert(media_file_close_fault(&f));
    return 0;
}
