#include "event_log.h"
#include "esp_err.h"
#include "esp_system.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "usb_boot.h"
#include "net_control.h"
#include "board_sd.h"
#include "sdkconfig.h"
#include "storage_service.h"
#include "control.h"
#include "esp_timer.h"
#include "tusb.h"
#if CONFIG_LABKVM_TEMBED_PLUS_MANAGED_SD
static media_journal journal;
#endif

void app_main(void)
{
    event_log_emit("boot",0,(int32_t)esp_reset_reason());
    const char *boot_detail="disabled-by-build";
    ESP_LOGI("labkvm", "Development composite firmware: neutral HID, no MSC medium");
#if CONFIG_LABKVM_TEMBED_PLUS_SD
    esp_err_t sd=board_sd_attach_boot_image();
    boot_detail=sd==ESP_OK?"legacy-ro-ready":"legacy-ro-unavailable";
    if(sd!=ESP_OK) ESP_LOGW("labkvm","SD image unavailable (%s); MSC stays empty",esp_err_to_name(sd));
#endif
#if CONFIG_LABKVM_TEMBED_PLUS_MANAGED_SD
    esp_err_t j=media_journal_open(&journal);
    event_log_emit(j==ESP_OK?(journal.dirty?"journal.boot-dirty":"journal.boot-clean"):"journal.open-failed",journal.generation,j);
    if(j==ESP_OK&&!journal.dirty&&journal.healthy){
        esp_err_t sd=board_sd_mount_managed();
        event_log_emit(sd==ESP_OK?"sd.mount-ok":"sd.mount-failed",journal.generation,sd);
        if(sd==ESP_OK)boot_detail=storage_init(LABKVM_SD_DIRECTORY,&journal)?"ok":"storage-init-failed";
        else {
            boot_detail=sd==ESP_ERR_INVALID_STATE?"sd-invalid-state-or-directory":"sd-mount-failed";
            ESP_LOGW("labkvm","Managed SD unavailable (%s)",esp_err_to_name(sd));
        }
    }else{
        boot_detail=j!=ESP_OK?"journal-open-failed":journal.dirty?"journal-dirty":"journal-unhealthy";
        (void)storage_init(LABKVM_SD_DIRECTORY,&journal);
        ESP_LOGW("labkvm","Media journal unavailable or dirty; quarantine");
    }
#endif
    ESP_ERROR_CHECK(labkvm_usb_boot_init());
    esp_err_t net=labkvm_net_start(boot_detail);
    event_log_emit(net==ESP_OK?"net.started":"net.start-failed",0,net);
    if(net!=ESP_OK) ESP_LOGW("labkvm","Network disabled (%s)",esp_err_to_name(net));
    for (;;) {
        labkvm_usb_boot_poll();
        control_status s;
        bool neutral=control_get_status(&s)&&!s.armed&&s.phase==KEY_IDLE;
        storage_poll(tud_ready(),neutral,(uint64_t)(esp_timer_get_time()/1000));
        vTaskDelay(1);
    }
}
