#pragma once
#include "esp_err.h"
#include <stdint.h>
typedef unsigned nvs_handle_t;
enum {NVS_READWRITE};
esp_err_t nvs_open_from_partition(const char *,const char *,int,nvs_handle_t *);
esp_err_t nvs_get_u64(nvs_handle_t,const char *,uint64_t *);
esp_err_t nvs_set_u64(nvs_handle_t,const char *,uint64_t);
esp_err_t nvs_commit(nvs_handle_t);
void nvs_close(nvs_handle_t);
