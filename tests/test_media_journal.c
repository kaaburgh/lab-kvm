#include "media_journal.h"
#include <assert.h>
#include <string.h>

static bool exists, fail_commit, fail_init;
static uint64_t committed, pending;
static unsigned commits, closes;

esp_err_t nvs_flash_init_partition(const char *p)
{assert(!strcmp(p,"media_nvs"));return fail_init?ESP_FAIL:ESP_OK;}
esp_err_t nvs_open_from_partition(const char *p,const char *ns,int mode,nvs_handle_t *h)
{assert(!strcmp(p,"media_nvs")&&!strcmp(ns,"labkvm_media")&&mode==NVS_READWRITE);*h=1;return ESP_OK;}
esp_err_t nvs_get_u64(nvs_handle_t h,const char *key,uint64_t *v)
{assert(h==1&&!strcmp(key,"record_v1"));if(!exists)return ESP_ERR_NVS_NOT_FOUND;*v=committed;return ESP_OK;}
esp_err_t nvs_set_u64(nvs_handle_t h,const char *key,uint64_t v)
{assert(h==1&&!strcmp(key,"record_v1"));pending=v;return ESP_OK;}
esp_err_t nvs_commit(nvs_handle_t h)
{assert(h==1);++commits;if(fail_commit)return ESP_FAIL;committed=pending;exists=true;return ESP_OK;}
void nvs_close(nvs_handle_t h){assert(h==1);++closes;}

int main(void)
{
    media_journal j;
    assert(media_journal_open(&j)==ESP_ERR_NVS_NOT_FOUND);
    assert(!j.opened&&!j.healthy&&closes==1);
    assert(!media_journal_store(&j,1,true)&&commits==0);
    exists=true;committed=1; // invalid dirty generation zero
    assert(media_journal_open(&j)==ESP_ERR_INVALID_STATE);
    committed=0;
    assert(media_journal_open(&j)==ESP_OK&&j.healthy&&!j.dirty&&j.generation==0);
    assert(!media_journal_store(&j,0,true));
    assert(!media_journal_store(&j,1,false));
    assert(!media_journal_store(&j,UINT64_MAX,true));
    assert(media_journal_store(&j,1,true)&&committed==3&&j.dirty);
    assert(!media_journal_store(&j,2,true));
    assert(!media_journal_store(&j,2,false));
    media_journal_close(&j);
    assert(media_journal_open(&j)==ESP_OK&&j.dirty&&j.generation==1);
    // Loading a dirty record is diagnostic only; caller must quarantine.
    assert(!media_journal_store(&j,2,true));
    assert(!media_journal_store(&j,1,false)); // cannot clear pre-existing dirty
    media_journal_close(&j);
    committed=2;
    assert(media_journal_open(&j)==ESP_OK&&!j.dirty);
    assert(!media_journal_store(&j,1,true));
    assert(media_journal_store(&j,2,true)&&committed==5);
    fail_commit=true;
    assert(!media_journal_store(&j,2,false)&&!j.healthy&&committed==5);
    fail_commit=false;
    assert(!media_journal_store(&j,2,false)); // no retry this boot
    media_journal_close(&j);
    assert(media_journal_open(&j)==ESP_OK&&j.dirty);
    media_journal_close(&j);
    fail_init=true;
    assert(media_journal_open(&j)==ESP_FAIL&&!j.opened);
    return 0;
}
