#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "usb_boot.h"
#include "net_control.h"

void app_main(void)
{
    ESP_LOGI("labkvm", "Development composite firmware: neutral HID, no MSC medium");
    ESP_ERROR_CHECK(labkvm_usb_boot_init());
    esp_err_t net=labkvm_net_start();
    if(net!=ESP_OK) ESP_LOGW("labkvm","Network disabled (%s)",esp_err_to_name(net));
    for (;;) {
        labkvm_usb_boot_poll();
        vTaskDelay(1);
    }
}
