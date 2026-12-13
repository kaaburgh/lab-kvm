#include "event_log.h"
#include "media_journal.h"
#include "nvs_flash.h"

#define PART "media_nvs"
#define NS "labkvm_media"
#define KEY "record_v1"

esp_err_t media_journal_open(media_journal *j)
{
    *j=(media_journal){0};
    esp_err_t e=nvs_flash_init_partition(PART);
    if(e!=ESP_OK)return e;
    e=nvs_open_from_partition(PART,NS,NVS_READWRITE,&j->handle);
    if(e!=ESP_OK)return e;
    j->opened=true;
    uint64_t record;
    e=nvs_get_u64(j->handle,KEY,&record);
    if(e!=ESP_OK){media_journal_close(j);return e;}
    j->generation=record>>1;
    j->dirty=(record&1)!=0;
    if(j->dirty && !j->generation){
        media_journal_close(j);
        return ESP_ERR_INVALID_STATE;
    }
    j->healthy=true;
    return ESP_OK;
}

bool media_journal_store(void *ctx,uint64_t generation,bool dirty)
{
    media_journal *j=ctx;
    if(!j || !j->opened || !j->healthy ||
       !generation || generation>MEDIA_JOURNAL_MAX_GENERATION)return false;
    if(dirty){
        if(j->dirty || generation<=j->generation)return false;
    }else if(!j->dirty || !j->active_dirty || generation!=j->generation)return false;
    uint64_t record=(generation<<1)|(dirty?1:0);
    if(nvs_set_u64(j->handle,KEY,record)!=ESP_OK ||
       nvs_commit(j->handle)!=ESP_OK){
        // Commit outcome may be ambiguous. No further use in this boot.
        event_log_emit("journal.commit-failed",generation,dirty);
        j->healthy=false;
        return false;
    }
    j->generation=generation;
    j->dirty=dirty;
    j->active_dirty=dirty;
    event_log_emit(dirty?"journal.dirty":"journal.clean",generation,0);
    return true;
}

void media_journal_close(media_journal *j)
{
    if(j->opened)nvs_close(j->handle);
    *j=(media_journal){0};
}
