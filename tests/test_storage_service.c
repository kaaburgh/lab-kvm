#define _POSIX_C_SOURCE 200809L
#include "storage_service.h"
#include "msc_media.h"
#include "tusb.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Model only the flash commit and USB transport boundary; the service,
 * staging, journal adapter, MSC callbacks and file I/O are production C. */
static uint64_t persisted,pending;
static bool fail_commit;
static unsigned disarms;
static uint8_t sense,asc;
esp_err_t nvs_flash_init_partition(const char *p){assert(!strcmp(p,"media_nvs"));return ESP_OK;}
esp_err_t nvs_open_from_partition(const char *p,const char *ns,int mode,nvs_handle_t *h)
{assert(!strcmp(p,"media_nvs")&&!strcmp(ns,"labkvm_media")&&mode==NVS_READWRITE);*h=1;return ESP_OK;}
esp_err_t nvs_get_u64(nvs_handle_t h,const char *k,uint64_t *v)
{assert(h==1&&!strcmp(k,"record_v1"));*v=persisted;return ESP_OK;}
esp_err_t nvs_set_u64(nvs_handle_t h,const char *k,uint64_t v)
{assert(h==1&&!strcmp(k,"record_v1"));pending=v;return ESP_OK;}
esp_err_t nvs_commit(nvs_handle_t h){assert(h==1);if(fail_commit)return ESP_FAIL;persisted=pending;return ESP_OK;}
void nvs_close(nvs_handle_t h){assert(h==1);}
void control_force_disarm(void){++disarms;}
bool tud_msc_set_sense(uint8_t l,uint8_t k,uint8_t a,uint8_t q)
{(void)l;(void)q;sense=k;asc=a;return true;}

/* SHA256 of exactly 64 MiB of zero bytes, independently computed. */
static const uint8_t digest[32]={
  0x3b,0x6a,0x07,0xd0,0xd4,0x04,0xfa,0xb4,0xe2,0x3b,0x6d,0x34,0xbc,0x66,0x96,0xa6,
  0xa3,0x12,0xdd,0x92,0x82,0x13,0x32,0x38,0x5e,0x5a,0xf7,0xc0,0x1c,0x42,0x13,0x51
};
static uint8_t zeros[65536];

static void expect(storage_phase p){assert(storage_get_status().phase==p);}
static void stage_size(uint32_t g,uint32_t size,const uint8_t hash[32])
{
    unsigned before=disarms;
    assert(storage_upload_begin(g,size,hash));
    assert(storage_get_status().size==size);
    expect(STORAGE_UPLOADING);assert(!storage_control_allowed());
    assert(disarms>before);
    assert(!storage_download_begin(g));
    assert(!storage_request_export(g,0));
    for(unsigned i=0;i<size/sizeof zeros;i++)
        assert(storage_upload_append(zeros,sizeof zeros));
    assert(storage_upload_finish());expect(STORAGE_STAGED);
    assert(!storage_upload_begin(g+1,LABKVM_IMAGE_BYTES,digest));
}
static void stage(uint32_t g){stage_size(g,LABKVM_IMAGE_BYTES,digest);}
static void export(uint32_t g)
{
    unsigned before=disarms;
    assert(!storage_request_export(g+1,100));
    assert(storage_request_export(g,100));
    assert(disarms>before);
    expect(STORAGE_EXPORT_PENDING);assert(!storage_control_allowed());
    storage_poll(false,true,101);expect(STORAGE_EXPORT_PENDING);
    storage_poll(true,false,102);expect(STORAGE_EXPORT_PENDING);
    storage_poll(true,true,103);expect(STORAGE_EXPORTED);
    assert(persisted==((uint64_t)g<<1|1));
    assert(!storage_control_allowed());
    assert(!storage_download_begin(g));
    assert(!storage_upload_begin(g+1,LABKVM_IMAGE_BYTES,digest));
    assert(!tud_msc_test_unit_ready_cb(0)&&sense==6&&asc==0x28);
    assert(tud_msc_test_unit_ready_cb(0));
}
static void clean_files(const char *dir,uint32_t g)
{
    char i[LABKVM_STAGE_PATH_BYTES],o[LABKVM_STAGE_PATH_BYTES];
    assert(media_stage_paths(dir,g,i,o));
    assert(unlink(i)==0);assert(unlink(o)==0);
}
static void successful(const char *dir,uint32_t g,uint8_t value)
{
    uint8_t b[512],v[512],sync[16]={0x35},eject[16]={0x1b,[4]=2};
    memset(b,value,sizeof b);
    stage(g);export(g);
    assert(tud_msc_write10_cb(0,7,0,b,sizeof b)==sizeof b);
    assert(tud_msc_scsi_cb(0,sync,NULL,0)==0);
    assert(persisted==((uint64_t)g<<1|1));
    assert(tud_msc_start_stop_cb(0,0,false,true));
    storage_poll(true,true,104);expect(STORAGE_EXPORTED);assert(!storage_control_allowed());
    assert(!storage_download_begin(g));
    tud_msc_scsi_complete_cb(0,eject);
    storage_poll(true,true,105);expect(STORAGE_RETURNED);
    assert(persisted==((uint64_t)g<<1));assert(storage_control_allowed());
    assert(!storage_download_begin(g+1));
    unsigned before=disarms;
    FILE *f=storage_download_begin(g);assert(f);expect(STORAGE_DOWNLOADING);
    assert(disarms>before&&!storage_control_allowed());
    assert(!storage_upload_begin(g+1,LABKVM_IMAGE_BYTES,digest));
    assert(fseek(f,7*512,SEEK_SET)==0&&fread(v,1,sizeof v,f)==sizeof v&&!memcmp(v,b,sizeof v));
    storage_download_end(f);expect(STORAGE_RETURNED);
    char i[LABKVM_STAGE_PATH_BYTES],o[LABKVM_STAGE_PATH_BYTES];uint8_t hash[32];
    assert(media_stage_paths(dir,g,i,o));
    assert(media_sha256_file(i,LABKVM_IMAGE_BYTES,hash)&&!memcmp(hash,digest,32));
    assert(media_sha256_file(o,LABKVM_IMAGE_BYTES,hash)&&memcmp(hash,digest,32));
    clean_files(dir,g);
}
int main(int argc,char **argv)
{
    char dir[]="/tmp/labkvm-service-XXXXXX";assert(mkdtemp(dir));
    media_journal j;
    bool dirty_boot=argc==2&&!strcmp(argv[1],"dirty-boot");
    if(dirty_boot)persisted=3;
    assert(media_journal_open(&j)==ESP_OK);
    if(dirty_boot){
        assert(!storage_init(dir,&j));expect(STORAGE_QUARANTINED);
        assert(!storage_control_allowed()&&!storage_upload_begin(2,LABKVM_IMAGE_BYTES,digest));
        assert(persisted==3&&rmdir(dir)==0);puts("dirty boot: PASS");return 0;
    }
    assert(storage_init(dir,&j));expect(STORAGE_IDLE);
    if(argc==2&&!strcmp(argv[1],"commit-failure")){
        stage(1);export(1);
        uint8_t eject[16]={0x1b,[4]=2};
        assert(tud_msc_start_stop_cb(0,0,false,true));fail_commit=true;
        tud_msc_scsi_complete_cb(0,eject);storage_poll(true,true,104);
        expect(STORAGE_QUARANTINED);assert(persisted==3&&!storage_control_allowed());
        assert(!storage_download_begin(1));clean_files(dir,1);
        assert(rmdir(dir)==0);puts("clean commit failure: PASS");return 0;
    }
    assert(!storage_upload_begin(1,512,digest));expect(STORAGE_IDLE);
    successful(dir,1,0x41);successful(dir,2,0x42);
    assert(!storage_upload_begin(2,LABKVM_IMAGE_BYTES,digest));
    assert(storage_upload_begin(3,LABKVM_IMAGE_BYTES,digest));
    assert(storage_upload_append(zeros,sizeof zeros));storage_upload_abort();expect(STORAGE_FAILED);
    assert(!storage_upload_begin(3,LABKVM_IMAGE_BYTES,digest));clean_files(dir,3);
    stage(4);assert(storage_request_export(4,100));
    storage_poll(true,false,10100);expect(STORAGE_FAILED);assert(persisted==4);
    assert(!storage_request_export(4,10101));clean_files(dir,4);
    /* A real smaller file using independent hash of the exact zero payload. */
    char hashpath[256];snprintf(hashpath,sizeof hashpath,"%s/hash.bin",dir);
    FILE *hf=fopen(hashpath,"wb");assert(hf);
    const uint32_t small=4U*1024U*1024U;
    for(unsigned i=0;i<small/sizeof zeros;i++)assert(fwrite(zeros,1,sizeof zeros,hf)==sizeof zeros);
    assert(fclose(hf)==0);uint8_t hash[32];assert(media_sha256_file(hashpath,small,hash));assert(unlink(hashpath)==0);
    stage_size(5,small,hash);export(5);
    uint32_t blocks;uint16_t blocksize;tud_msc_capacity_cb(0,&blocks,&blocksize);
    assert(blocks==small/512&&blocksize==512);
    uint8_t eject[16]={0x1b,[4]=2};assert(tud_msc_start_stop_cb(0,0,false,true));
    tud_msc_scsi_complete_cb(0,eject);storage_poll(true,true,106);expect(STORAGE_RETURNED);
    FILE *sf=storage_download_begin(5);assert(sf&&fseek(sf,0,SEEK_END)==0&&ftell(sf)==small);
    storage_download_end(sf);clean_files(dir,5);
    stage(6);export(6);
    msc_media_note_bus_reset();storage_poll(false,false,104);expect(STORAGE_QUARANTINED);
    assert(!storage_control_allowed()&&persisted==13&&!storage_download_begin(6));
    assert(!storage_upload_begin(7,LABKVM_IMAGE_BYTES,digest));clean_files(dir,6);
    assert(rmdir(dir)==0);puts("two generations, abort, timeout, reset: PASS");return 0;
}
