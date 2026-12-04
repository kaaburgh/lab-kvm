#define _POSIX_C_SOURCE 200809L
#include "storage_service.h"
#include "diag.h"
#include "msc_media.h"
#include "control.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include <stdatomic.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static SemaphoreHandle_t lock;
static storage_status status;
static media_stage stage;
static char directory[LABKVM_STAGE_PATH_BYTES];
static uint64_t export_deadline;
static atomic_bool block_hid;

static void acquire(void){xSemaphoreTake(lock,portMAX_DELAY);}
static void release(void){xSemaphoreGive(lock);}
static void phase(storage_phase p)
{
    storage_phase old=status.phase;
    status.phase=p;
    atomic_store(&block_hid,p==STORAGE_UPLOADING||p==STORAGE_EXPORT_PENDING||p==STORAGE_EXPORTED||p==STORAGE_DOWNLOADING||p==STORAGE_QUARANTINED);
    if(old!=p){
        diag_code code;
        switch(p){
        case STORAGE_IDLE:code=DIAG_STORAGE_IDLE;break;
        case STORAGE_UPLOADING:code=DIAG_STORAGE_UPLOADING;break;
        case STORAGE_STAGED:code=DIAG_STORAGE_STAGED;break;
        case STORAGE_EXPORT_PENDING:code=DIAG_STORAGE_EXPORT_PENDING;break;
        case STORAGE_EXPORTED:code=DIAG_STORAGE_EXPORTED;break;
        case STORAGE_RETURNED:code=DIAG_STORAGE_RETURNED;break;
        case STORAGE_DOWNLOADING:code=DIAG_STORAGE_DOWNLOADING;break;
        case STORAGE_FAILED:code=DIAG_STORAGE_FAILED;break;
        case STORAGE_QUARANTINED:code=DIAG_STORAGE_QUARANTINED;break;
        default:return;
        }
        diag_emit(code,status.generation?status.generation:status.media_generation,status.size);
    }
}

bool storage_init(const char *dir,media_journal *journal)
{
    if(lock||!dir||!journal||strlen(dir)>=sizeof directory)return false;
    lock=xSemaphoreCreateMutex();
    if(!lock)return false;
    strcpy(directory,dir);
    status.media_generation=journal->generation;
    bool clean=journal->opened&&journal->healthy&&!journal->dirty;
    if(!msc_media_init_journal(journal->generation,clean,media_journal_store,journal)){
        phase(STORAGE_QUARANTINED);return false;
    }
    phase(clean?STORAGE_IDLE:STORAGE_QUARANTINED);
    return clean;
}

storage_status storage_get_status(void)
{
    if(!lock)return (storage_status){.phase=STORAGE_DISABLED};
    acquire();storage_status s=status;release();return s;
}
const char *storage_phase_name(storage_phase p)
{
    switch(p){
    case STORAGE_IDLE:return "idle";case STORAGE_UPLOADING:return "uploading";
    case STORAGE_STAGED:return "staged";case STORAGE_EXPORT_PENDING:return "export-pending";
    case STORAGE_EXPORTED:return "exported";case STORAGE_RETURNED:return "returned";
    case STORAGE_DOWNLOADING:return "downloading";case STORAGE_FAILED:return "failed";
    case STORAGE_QUARANTINED:return "quarantined";default:return "disabled";
    }
}
bool storage_control_allowed(void){return !atomic_load(&block_hid);}

bool storage_upload_begin(uint32_t generation,uint32_t size,const uint8_t expected[32])
{
    if(!lock||!expected||!media_image_size_supported(size))return false;
    acquire();
    bool ok=(status.phase==STORAGE_IDLE||status.phase==STORAGE_RETURNED||status.phase==STORAGE_FAILED)&&
        generation>status.generation&&generation>status.media_generation&&generation<=LABKVM_MAX_FILE_GENERATION;
    if(ok){status.generation=generation;status.size=size;phase(STORAGE_UPLOADING);}
    release();
    if(!ok)return false;
    control_force_disarm();
    if(media_stage_begin(&stage,directory,generation,size,expected))return true;
    acquire();phase(STORAGE_FAILED);release();return false;
}

bool storage_upload_append(const void *data,uint32_t len)
{
    if(storage_get_status().phase!=STORAGE_UPLOADING)return false;
    return media_stage_append(&stage,data,len);
}
void storage_upload_abort(void)
{
    if(storage_get_status().phase!=STORAGE_UPLOADING)return;
    media_stage_abort(&stage);
    acquire();phase(STORAGE_FAILED);release();
}
bool storage_upload_finish(void)
{
    if(storage_get_status().phase!=STORAGE_UPLOADING)return false;
    bool ok=media_stage_finish(&stage);
    acquire();phase(ok?STORAGE_STAGED:STORAGE_FAILED);release();return ok;
}
bool storage_request_export(uint32_t generation,uint64_t now_ms)
{
    if(!lock||now_ms>UINT64_MAX-10000)return false;
    acquire();
    bool ok=status.phase==STORAGE_STAGED&&status.generation==generation;
    if(ok){export_deadline=now_ms+10000;phase(STORAGE_EXPORT_PENDING);}
    release();if(ok)control_force_disarm();return ok;
}

void storage_poll(bool usb_ready,bool hid_neutral,uint64_t now_ms)
{
    if(!lock)return;
    msc_media_status m=msc_media_get_status();
    acquire();
    status.media_generation=m.generation;
    if(m.phase==MEDIA_QUARANTINED){
        bool newly=status.phase!=STORAGE_QUARANTINED;
        phase(STORAGE_QUARANTINED);release();if(newly)control_force_disarm();return;
    }
    if(status.phase==STORAGE_EXPORT_PENDING){
        if(now_ms>=export_deadline){phase(STORAGE_FAILED);release();return;}
        if(usb_ready&&hid_neutral&&m.phase==MEDIA_LOCAL&&!m.eject_pending){
            FILE *f=media_stage_open_output(&stage);
            bool ok=f&&msc_media_attach_rw(f,status.generation);
            if(f&&!ok)fclose(f);
            m=msc_media_get_status();status.media_generation=m.generation;
            phase(m.phase==MEDIA_QUARANTINED?STORAGE_QUARANTINED:
                  ok&&m.phase==MEDIA_RW?STORAGE_EXPORTED:STORAGE_FAILED);
        }
    }else if(status.phase==STORAGE_EXPORTED&&m.phase==MEDIA_LOCAL&&
             !m.eject_pending&&m.generation==status.generation)phase(STORAGE_RETURNED);
    release();
}

FILE *storage_download_begin(uint32_t generation)
{
    if(!lock)return NULL;
    acquire();
    bool ok=status.phase==STORAGE_RETURNED&&status.generation==generation;
    if(ok)phase(STORAGE_DOWNLOADING);
    release();
    if(!ok)return NULL;
    control_force_disarm();
    FILE *f=fopen(stage.output_path,"rb");
    struct stat st;
    if(!f||fstat(fileno(f),&st)||!S_ISREG(st.st_mode)||st.st_size!=stage.size){
        if(f)fclose(f);
        acquire();phase(STORAGE_FAILED);release();return NULL;
    }
    return f;
}
void storage_download_end(FILE *f)
{
    if(!f)return;
    bool ok=fclose(f)==0;
    acquire();
    if(status.phase==STORAGE_DOWNLOADING)phase(ok?STORAGE_RETURNED:STORAGE_FAILED);
    release();
}
