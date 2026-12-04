/* M2A slice 1: enumerate a boot keyboard; never emit nonzero key input. */
#include "usb_boot.h"
#include "diag.h"
#include "usb_descriptor.h"
#include "key_engine.h"
#include "control.h"
#include "msc_media.h"
#include "storage_service.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#include <stdbool.h>
#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#include "esp_mac.h"
#include "esp_timer.h"
#include "esp_private/usb_phy.h"
#include "tusb.h"
#include "device/dcd.h"
#include "class/hid/hid_device.h"

static char serial[13];
static const char *strings[] = {
    NULL, "LabKVM development", "LabKVM composite", serial,
    "Boot keyboard", "Boot mouse", "Removable disk"
};
static usb_phy_handle_t phy;
static const tusb_desc_device_t device = {
    .bLength = sizeof(tusb_desc_device_t),
    .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200,
    .bDeviceClass = 0, .bDeviceSubClass = 0, .bDeviceProtocol = 0,
    .bMaxPacketSize0 = 64,
    .idVendor = 0x303a, .idProduct = 0x400a, // development only
    .bcdDevice = 0x0100,
    .iManufacturer = 1, .iProduct = 2, .iSerialNumber = 3,
    .bNumConfigurations = 1,
};

uint8_t const *tud_descriptor_device_cb(void)
{
    return (uint8_t const *)&device;
}

uint8_t const *tud_descriptor_configuration_cb(uint8_t index)
{
    return index == 0 ? labkvm_fs_configuration_descriptor : NULL;
}

uint16_t const *tud_descriptor_string_cb(uint8_t index, uint16_t langid)
{
    static uint16_t buf[32];
    (void)langid;
    if (!index) {
        buf[0] = (TUSB_DESC_STRING << 8) | 4;
        buf[1] = 0x0409;
        return buf;
    }
    if (index >= sizeof(strings)/sizeof(strings[0])) return NULL;
    size_t n = strlen(strings[index]);
    if (n > 31) n = 31;
    for (size_t i = 0; i < n; ++i) buf[i+1] = (uint8_t)strings[index][i];
    buf[0] = (TUSB_DESC_STRING << 8) | (2*n+2);
    return buf;
}
static atomic_uchar led_state;
static atomic_uchar idle_rate;
static atomic_bool refresh = true;
static atomic_bool protocol_changed;
static atomic_uint_fast16_t current_report;
static key_engine engine;
static SemaphoreHandle_t control_lock;
static uint32_t lease_counter, last_seq;
static atomic_bool force_disarm;

uint8_t const *tud_hid_descriptor_report_cb(uint8_t instance)
{
    if (instance == 0) return labkvm_hid_report_descriptor;
    if (instance == 1) return labkvm_mouse_report_descriptor;
    return NULL;
}

uint16_t tud_hid_get_report_cb(uint8_t instance, uint8_t report_id,
                              hid_report_type_t report_type, uint8_t *buffer,
                              uint16_t reqlen)
{
    if (instance == 1 && report_id == 0 && report_type == HID_REPORT_TYPE_INPUT && reqlen >= 3) {
        memset(buffer, 0, 3);
        return 3;
    }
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
    if (instance == 1) return true;
    if (instance != 0) return false;
    atomic_store(&idle_rate, rate);
    atomic_store(&refresh, true);
    return true;
}

esp_err_t labkvm_usb_boot_init(void)
{
    key_init(&engine);
    control_lock=xSemaphoreCreateMutex();
    if(!control_lock)return ESP_ERR_NO_MEM;
    uint8_t mac[6];
    esp_err_t err = esp_efuse_mac_get_default(mac);
    if (err != ESP_OK) return err;
    for (int i = 0; i < 6; ++i) {
        snprintf(serial + 2*i, sizeof(serial) - 2*i, "%02x", (unsigned)mac[i]);
    }

    usb_phy_config_t phy_cfg = {
        .controller = USB_PHY_CTRL_OTG, .target = USB_PHY_TARGET_INT,
        .otg_mode = USB_OTG_MODE_DEVICE, .otg_speed = USB_PHY_SPEED_FULL
    };
    err = usb_new_phy(&phy_cfg, &phy);
    if (err != ESP_OK) return err;
    tusb_rhport_init_t init = {.role = TUSB_ROLE_DEVICE, .speed = TUSB_SPEED_FULL};
    if (!tusb_init(0, &init)) {
        usb_del_phy(phy);
        return ESP_FAIL;
    }
    return ESP_OK;
}

static bool emit_report(void *ctx, uint8_t modifier, uint8_t key)
{
    (void)ctx;
    const uint8_t keys[6] = {key};
    if (!tud_hid_n_keyboard_report(0, 0, modifier, keys)) return false;
    atomic_store(&current_report, ((uint_fast16_t)modifier << 8) | key);
    return true;
}

void tud_event_hook_cb(uint8_t rhport,uint32_t eventid,bool in_isr)
{
    (void)rhport;(void)in_isr;
    if(eventid==DCD_EVENT_BUS_RESET || eventid==DCD_EVENT_UNPLUGGED){
        msc_media_note_bus_reset();
        atomic_store(&protocol_changed,true);
    }
}

void tud_mount_cb(void) { atomic_store(&protocol_changed, true); diag_emit(DIAG_USB_MOUNT,0,0); }
void tud_umount_cb(void) { atomic_store(&protocol_changed, true); msc_media_disconnect(); diag_emit(DIAG_USB_UMOUNT,0,0); }
void tud_suspend_cb(bool remote_wakeup_en)
{
    (void)remote_wakeup_en;
    atomic_store(&protocol_changed, true);
    diag_emit(DIAG_USB_SUSPEND,0,0);
}
void tud_resume_cb(void) { diag_emit(DIAG_USB_RESUME,0,0); }

void labkvm_usb_boot_poll(void)
{
    msc_media_service();
    tud_task_ext(0, false);
    msc_media_service();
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
    if(xSemaphoreTake(control_lock,pdMS_TO_TICKS(20))!=pdTRUE)return;
    if (atomic_exchange(&protocol_changed, false) || atomic_exchange(&force_disarm,false)) key_disarm(&engine);
    int64_t now = esp_timer_get_time();
    bool ready = connected && tud_hid_n_ready(0);
    key_tick(&engine, (uint64_t)(now / 1000), connected, ready, emit_report, NULL);
    static uint32_t previous=UINT32_MAX;
    uint32_t packed=(uint32_t)engine.phase|((uint32_t)engine.result<<8)|((uint32_t)engine.armed<<16)|((uint32_t)engine.connected<<17);
    if(packed!=previous){diag_emit(DIAG_HID_STATE,0,packed);previous=packed;}
    // Idle reports are neutral only. Never autonomously repeat a pressed key.
    if (!connected || engine.phase != KEY_IDLE || !tud_hid_n_ready(0)) goto done;
    uint8_t idle = atomic_load(&idle_rate);
    bool requested = atomic_exchange(&refresh, false);
    if (!requested && (!idle || now - last_idle_report < (int64_t)idle * 4000)) goto done;
    if (emit_report(NULL, 0, 0)) last_idle_report = now;
    else atomic_store(&refresh, true);
done:
    xSemaphoreGive(control_lock);
}

const char *control_serial(void) { return serial; }
void control_force_disarm(void) { atomic_store(&force_disarm,true); }

bool control_get_status(control_status *out)
{
    if(xSemaphoreTake(control_lock,pdMS_TO_TICKS(50))!=pdTRUE)return false;
    *out=(control_status){.connected=engine.connected,.armed=engine.armed,
        .phase=engine.phase,.result=engine.result,.lease_id=lease_counter,.seq=last_seq};
    xSemaphoreGive(control_lock);return true;
}

bool control_arm(uint32_t duration,uint32_t *id)
{
    if(xSemaphoreTake(control_lock,pdMS_TO_TICKS(50))!=pdTRUE)return false;
    bool ok=storage_control_allowed()&&!atomic_load(&force_disarm)&&!atomic_load(&protocol_changed)&&
        lease_counter<UINT32_MAX&&key_arm(&engine,(uint64_t)(esp_timer_get_time()/1000),duration);
    if(ok){*id=++lease_counter;last_seq=0;engine.result=KEY_NO_RESULT;}
    xSemaphoreGive(control_lock);return ok;
}

bool control_key(uint32_t id,uint32_t seq,uint8_t mod,uint8_t key,uint16_t hold)
{
    if(xSemaphoreTake(control_lock,pdMS_TO_TICKS(50))!=pdTRUE)return false;
    bool ok=storage_control_allowed()&&!atomic_load(&force_disarm)&&!atomic_load(&protocol_changed)&&id==lease_counter&&
        last_seq<UINT32_MAX&&seq==last_seq+1&&
        key_submit(&engine,(uint64_t)(esp_timer_get_time()/1000),mod,key,hold);
    if(ok)last_seq=seq;
    xSemaphoreGive(control_lock);return ok;
}
