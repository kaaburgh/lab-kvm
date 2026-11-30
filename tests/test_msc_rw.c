#define _POSIX_C_SOURCE 200809L
#include "tusb.h"
#include "msc_media.h"
#include <assert.h>
#include <string.h>
#include <unistd.h>

static uint64_t gen;
static bool dirty, fail_clean;
static unsigned stores;
bool tud_msc_set_sense(uint8_t lun,uint8_t key,uint8_t asc,uint8_t ascq)
{(void)lun;(void)key;(void)asc;(void)ascq;return true;}
static bool store(void *ctx,uint64_t g,bool d)
{
    (void)ctx;++stores;
    if(!d&&fail_clean)return false;
    assert(d?(!dirty&&g>gen):(dirty&&g==gen));gen=g;dirty=d;return true;
}
static FILE *image(void)
{
    FILE *f=tmpfile();uint8_t b[1024]={0};
    assert(f&&fwrite(b,1,sizeof b,f)==sizeof b&&fflush(f)==0);
    return f;
}
int main(void)
{
    uint8_t data[512],v[512],sync[16]={0x35},eject[16]={0x1b,[4]=2};
    memset(data,0x42,sizeof data);
    FILE *a=image();
    assert(!msc_media_attach_rw(a,1));
    assert(msc_media_init_journal(0,true,store,NULL));
    assert(!msc_media_init_journal(0,true,store,NULL));
    assert(msc_media_attach_rw(a,1)&&dirty&&stores==1);
    assert(!tud_msc_is_writable_cb(0));
    assert(!tud_msc_test_unit_ready_cb(0));
    assert(tud_msc_test_unit_ready_cb(0)&&tud_msc_is_writable_cb(0));
    assert(tud_msc_write10_cb(0,1,1,data,sizeof data)<0);
    assert(tud_msc_write10_cb(0,1,0,data,sizeof data)==sizeof data);
    assert(tud_msc_read10_cb(0,1,0,v,sizeof v)==sizeof v&&!memcmp(v,data,sizeof v));
    assert(tud_msc_scsi_cb(0,sync,NULL,0)==0&&dirty);
    int fd=dup(fileno(a));assert(fd>=0);
    assert(tud_msc_start_stop_cb(0,0,false,true));
    msc_media_status status=msc_media_get_status();
    assert(status.phase==MEDIA_QUIESCING&&status.eject_pending&&dirty);
    FILE *b=image();assert(!msc_media_attach_rw(b,2));
    tud_msc_scsi_complete_cb(0,eject);
    status=msc_media_get_status();
    assert(status.phase==MEDIA_LOCAL&&!status.eject_pending&&!dirty);
    assert(pread(fd,v,sizeof v,512)==sizeof v&&!memcmp(v,data,sizeof v));close(fd);
    assert(msc_media_attach_rw(b,2)&&dirty);
    assert(!tud_msc_test_unit_ready_cb(0));
    assert(tud_msc_start_stop_cb(0,0,false,true));
    msc_media_note_bus_reset();
    tud_msc_scsi_complete_cb(0,eject);
    status=msc_media_get_status();
    assert(status.phase==MEDIA_QUARANTINED&&!status.eject_pending&&dirty);
    FILE *c=image();assert(!msc_media_attach_rw(c,3));fclose(c);
    return 0;
}
