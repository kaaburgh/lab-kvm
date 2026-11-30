#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "usb_boot.h"

void app_main(void)
{
    ESP_LOGI("labkvm", "Development composite firmware: neutral HID, no MSC medium");
    ESP_ERROR_CHECK(labkvm_usb_boot_init());
    for (;;) {
        labkvm_usb_boot_poll();
        vTaskDelay(1);
    }
}
