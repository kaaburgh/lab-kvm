#include "board_sd.h"
#include "sdkconfig.h"
#include "msc_media.h"
#include "driver/gpio.h"
#include "driver/spi_common.h"
#include "driver/sdspi_host.h"
#include "esp_vfs_fat.h"
#include "esp_log.h"
#include <stdio.h>
#include <sys/stat.h>

static const char *TAG = "board_sd";
#define MOUNT_PATH "/labkvm_sd"
#define IMAGE_PATH MOUNT_PATH "/LABKVM/IN.IMG"
enum { PIN_MOSI=9, PIN_MISO=10, PIN_SCK=11,
       PIN_SD_CS=13, PIN_LCD_CS=41, PIN_CC1101_CS=12,
       PIN_NRF24_CE=43, PIN_NRF24_CS=44 };

static sdmmc_card_t *card;
static bool bus_initialized;

static esp_err_t output_level(gpio_num_t pin, bool high)
{
    /* Set output latch first, before enabling output, to avoid a low pulse. */
    esp_err_t e = gpio_set_level(pin, high ? 1 : 0);
    if (e != ESP_OK) return e;
    gpio_config_t c = {.pin_bit_mask = 1ULL << pin, .mode = GPIO_MODE_OUTPUT,
                       .pull_up_en = high ? GPIO_PULLUP_ENABLE : GPIO_PULLUP_DISABLE,
                       .pull_down_en = high ? GPIO_PULLDOWN_DISABLE : GPIO_PULLDOWN_ENABLE,
                       .intr_type = GPIO_INTR_DISABLE};
    return gpio_config(&c);
}

static esp_err_t mount_card(void)
{
    if (bus_initialized || card) return ESP_ERR_INVALID_STATE;
    /* Board reference calls for all inactive CS high before SPI.
     * Managed Plus build reserves the nRF24 expansion pins, not UART.
     * No radio commands or initialization. ROM-time pin state unverified. */
#if CONFIG_LABKVM_TEMBED_PLUS_MANAGED_SD
#if !CONFIG_ESP_CONSOLE_NONE
#error "Managed Plus requires no UART/USB console on shared expansion pins"
#endif
    esp_err_t e = output_level(PIN_NRF24_CS, true);
    if (e == ESP_OK) e = output_level(PIN_NRF24_CE, false);
#else
    /* Legacy read-only build retains UART; expansion radio must be absent. */
    esp_err_t e = ESP_OK;
#endif
    if (e == ESP_OK) e = output_level(PIN_LCD_CS, true);
    if (e == ESP_OK) e = output_level(PIN_CC1101_CS, true);
    if (e == ESP_OK) e = output_level(PIN_SD_CS, true);
    if (e != ESP_OK) return e;
    sdmmc_host_t host = SDSPI_HOST_DEFAULT();
    host.max_freq_khz = 10000; // conservative development setting
    spi_bus_config_t bus = {.mosi_io_num = PIN_MOSI, .miso_io_num = PIN_MISO,
        .sclk_io_num = PIN_SCK, .quadwp_io_num = -1, .quadhd_io_num = -1,
        .max_transfer_sz = 4096};
    e = spi_bus_initialize(host.slot, &bus, SPI_DMA_CH_AUTO);
    if (e != ESP_OK) return e;
    bus_initialized = true;
    sdspi_device_config_t dev = SDSPI_DEVICE_CONFIG_DEFAULT();
    dev.host_id = host.slot;
    dev.gpio_cs = PIN_SD_CS;
    esp_vfs_fat_mount_config_t mount = {.format_if_mount_failed = false,
                                      .max_files = 2,
                                      .allocation_unit_size = 0};
    e = esp_vfs_fat_sdspi_mount(MOUNT_PATH, &host, &dev, &mount, &card);
    if (e != ESP_OK) {
        if(spi_bus_free(host.slot)==ESP_OK)bus_initialized=false;
        return e;
    }
    return ESP_OK;
}

esp_err_t board_sd_mount_managed(void)
{
    esp_err_t e=mount_card();
    if(e!=ESP_OK)return e;
    struct stat st;
    if(stat(LABKVM_SD_DIRECTORY,&st)||!S_ISDIR(st.st_mode))
        return ESP_ERR_INVALID_STATE; // no auto-creation/format
    return ESP_OK;
}

esp_err_t board_sd_attach_boot_image(void)
{
    esp_err_t e=mount_card();
    if(e!=ESP_OK)return e;
    struct stat st;
    if (stat(IMAGE_PATH, &st) || !S_ISREG(st.st_mode) || st.st_size != 64L*1024*1024) {
        e = ESP_ERR_INVALID_SIZE;
        goto unmount;
    }
    FILE *f = fopen(IMAGE_PATH, "rb");
    if (!f) { e = ESP_FAIL; goto unmount; }
    if (!msc_media_attach_ro(f, 1)) {
        fclose(f);
        e = ESP_FAIL;
        goto unmount;
    }
    ESP_LOGI(TAG, "64 MiB image attached read-only; generation 1");
    return ESP_OK;
unmount:
    /* Never try to reuse a card/bus if cleanup itself failed. */
    if (esp_vfs_fat_sdcard_unmount(MOUNT_PATH, card) != ESP_OK) {
        ESP_LOGE(TAG, "SD unmount failed; leave bus reserved until reset");
        return e;
    }
    card = NULL;
    sdmmc_host_t host = SDSPI_HOST_DEFAULT();
    if (spi_bus_free(host.slot) == ESP_OK) bus_initialized = false;
    else ESP_LOGE(TAG, "SPI cleanup failed; leave bus reserved until reset");
    return e;
}
