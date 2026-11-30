/* M2A slice 1: enumerate a boot keyboard; never emit nonzero key input. */
#include "usb_boot.h"
#include "usb_descriptor.h"
#include "key_engine.h"

#include <stdbool.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "esp_mac.h"
#include "esp_timer.h"
#include "tinyusb.h"
#include "tinyusb_default_config.h"
#include "class/hid/hid_device.h"

static char serial[13];
static const char lang[] = {0x09, 0x04};
static const char *strings[] = {
    lang, "LabKVM development", "LabKVM boot keyboard", serial, "Boot keyboard"
};
static atomic_uchar led_state;
static atomic_uchar idle_rate;
static atomic_bool refresh = true;
static atomic_bool protocol_changed;
static atomic_uint_fast16_t current_report;
static key_engine engine;

uint8_t const *tud_hid_descriptor_report_cb(uint8_t instance)
{
    return instance == 0 ? labkvm_hid_report_descriptor : NULL;
}

uint16_t tud_hid_get_report_cb(uint8_t instance, uint8_t report_id,
                              hid_report_type_t report_type, uint8_t *buffer,
                              uint16_t reqlen)
{
    if (instance != 0 || report_id != 0) return 0;
    if (report_type == HID_REPORT_TYPE_INPUT && reqlen >= LABKVM_KEYBOARD_REPORT_SIZE) {
        memset(buffer, 0, LABKVM_KEYBOARD_REPORT_SIZE);
        uint_fast16_t report = atomic_load(&current_report);
        buffer[0] = (uint8_t)(report >> 8);
        buffer[2] = (uint8_t)report;
        return LABKVM_KEYBOARD_REPORT_SIZE;
    }
    if (report_type == HID_REPORT_TYPE_OUTPUT && reqlen >= 1) {
        buffer[0] = atomic_load(&led_state);
        return 1;
    }
    return 0;
}

void tud_hid_set_report_cb(uint8_t instance, uint8_t report_id,
                          hid_report_type_t report_type, uint8_t const *buffer,
                          uint16_t bufsize)
{
    if (instance == 0 && report_id == 0 &&
        report_type == HID_REPORT_TYPE_OUTPUT && bufsize == 1) {
        atomic_store(&led_state, buffer[0] & 0x1f);
    }
}

void tud_hid_set_protocol_cb(uint8_t instance, uint8_t protocol)
{
    (void)protocol;  // report and boot protocols use identical ID-less bytes
    if (instance == 0) atomic_store(&protocol_changed, true);
}

bool tud_hid_set_idle_cb(uint8_t instance, uint8_t rate)
{
    if (instance != 0) return false;
    atomic_store(&idle_rate, rate);
    atomic_store(&refresh, true);
    return true;
}

esp_err_t labkvm_usb_boot_init(void)
{
    key_init(&engine);
    uint8_t mac[6];
    esp_err_t err = esp_efuse_mac_get_default(mac);
    if (err != ESP_OK) return err;
    for (int i = 0; i < 6; ++i) {
        snprintf(serial + 2*i, sizeof(serial) - 2*i, "%02x", (unsigned)mac[i]);
    }

    tinyusb_config_t cfg = TINYUSB_DEFAULT_CONFIG();
    cfg.descriptor.device = NULL;  // Espressif example/development VID/PID only
    cfg.descriptor.full_speed_config = labkvm_fs_configuration_descriptor;
    cfg.descriptor.string = strings;
    cfg.descriptor.string_count = sizeof(strings) / sizeof(strings[0]);
    return tinyusb_driver_install(&cfg);
}

static bool emit_report(void *ctx, uint8_t modifier, uint8_t key)
{
    (void)ctx;
    const uint8_t keys[6] = {key};
    if (!tud_hid_n_keyboard_report(0, 0, modifier, keys)) return false;
    atomic_store(&current_report, ((uint_fast16_t)modifier << 8) | key);
    return true;
}

void labkvm_usb_boot_poll(void)
{
    static int64_t last_idle_report;
    static bool was_ready;
    bool connected = tud_ready();
    if (!connected) {
        if (was_ready) {
            atomic_store(&led_state, 0);
            atomic_store(&idle_rate, 0);
        }
        atomic_store(&current_report, 0);
    }
    was_ready = connected;
    if (atomic_exchange(&protocol_changed, false)) key_disarm(&engine);
    int64_t now = esp_timer_get_time();
    bool ready = connected && tud_hid_n_ready(0);
    key_tick(&engine, (uint64_t)(now / 1000), connected, ready, emit_report, NULL);
    // Idle reports are neutral only. Never autonomously repeat a pressed key.
    if (!connected || engine.phase != KEY_IDLE || !tud_hid_n_ready(0)) return;
    uint8_t idle = atomic_load(&idle_rate);
    bool requested = atomic_exchange(&refresh, false);
    if (!requested && (!idle || now - last_idle_report < (int64_t)idle * 4000)) return;
    if (emit_report(NULL, 0, 0)) last_idle_report = now;
    else atomic_store(&refresh, true);
}
