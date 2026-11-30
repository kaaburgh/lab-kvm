#include "tusb.h"
#include "msc_media.h"
#include <assert.h>

static uint8_t sense, asc, ascq;
bool tud_msc_set_sense(uint8_t lun,uint8_t key,uint8_t a,uint8_t q)
{
    (void)lun; sense=key; asc=a; ascq=q; return true;
}

static FILE *image(uint8_t value)
{
    FILE *f=tmpfile();
    assert(f);
    for(unsigned i=0;i<1024;++i) assert(fputc(value+i%11,f)!=EOF);
    assert(fflush(f)==0);
    return f;
}

int main(void)
{
    uint32_t count; uint16_t size;
    uint8_t data[512], eject[16]={0x1b,[4]=2}, sync[16]={0x35};
    assert(tud_msc_get_maxlun_cb()==1);
    assert(!tud_msc_test_unit_ready_cb(0) && sense==2 && asc==0x3a);
    tud_msc_capacity_cb(0,&count,&size);
    assert(!count && size==512);
    assert(!tud_msc_test_unit_ready_cb(1) && asc==0x25);
    FILE *a=image(7), *b=image(41);
    assert(msc_media_attach_ro(a,1));
    assert(!msc_media_attach_ro(b,2));
    assert(tud_msc_read10_cb(0,0,0,data,sizeof data)<0);
    assert(!tud_msc_test_unit_ready_cb(0) && sense==6 && asc==0x28);
    assert(tud_msc_test_unit_ready_cb(0));
    tud_msc_capacity_cb(0,&count,&size);
    assert(count==2 && size==512);
    assert(tud_msc_read10_cb(0,0,510,data,sizeof data)==sizeof data);
    for(unsigned i=0;i<sizeof data;++i) assert(data[i]==7+(510+i)%11);
    assert(tud_msc_read10_cb(0,2,0,data,1)<0);
    assert(tud_msc_read10_cb(0,UINT32_MAX,0,data,1)<0);
    assert(tud_msc_read10_cb(0,0,512,data,1)<0);
    assert(!tud_msc_is_writable_cb(0));
    assert(tud_msc_write10_cb(0,0,0,data,1)<0 && sense==7);
    assert(tud_msc_scsi_cb(0,sync,NULL,0)==0);
    assert(tud_msc_prevent_allow_medium_removal_cb(0,1,0));
    assert(!tud_msc_start_stop_cb(0,0,false,true) && asc==0x53 && ascq==2);
    assert(tud_msc_prevent_allow_medium_removal_cb(0,0,0));
    assert(tud_msc_start_stop_cb(0,0,false,true));
    assert(!tud_msc_test_unit_ready_cb(0) && asc==0x3a);
    assert(!msc_media_attach_ro(b,2));
    tud_msc_scsi_complete_cb(0,eject);
    assert(!msc_media_attach_ro(b,1));
    assert(msc_media_attach_ro(b,2));
    tud_msc_capacity_cb(0,&count,&size);
    assert(!count && sense==6);
    tud_msc_capacity_cb(0,&count,&size);
    assert(count==2);
    assert(tud_msc_read10_cb(0,0,0,data,1)==1 && data[0]==41);
    msc_media_disconnect();
    assert(!tud_msc_test_unit_ready_cb(0));
    return 0;
}
