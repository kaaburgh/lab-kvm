#ifndef LABKVM_DIAG_H
#define LABKVM_DIAG_H
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

#define LABKVM_DIAG_CAPACITY 512u
#define LABKVM_DIAG_PAGE 16u
#define LABKVM_DIAG_EVENTS(X) \
    X(BOOT, "boot") \
    X(SD_MOUNT, "sd.mount") \
    X(NET_START, "net.start") \
    X(JOURNAL_OPEN, "journal.open") \
    X(JOURNAL_OPEN_ERROR, "journal.open_error") \
    X(JOURNAL_DIRTY, "journal.dirty") \
    X(JOURNAL_CLEAN, "journal.clean") \
    X(JOURNAL_ERROR, "journal.error") \
    X(STORAGE_IDLE, "storage.idle") \
    X(STORAGE_UPLOADING, "storage.uploading") \
    X(STORAGE_STAGED, "storage.staged") \
    X(STORAGE_EXPORT_PENDING, "storage.export-pending") \
    X(STORAGE_EXPORTED, "storage.exported") \
    X(STORAGE_RETURNED, "storage.returned") \
    X(STORAGE_DOWNLOADING, "storage.downloading") \
    X(STORAGE_FAILED, "storage.failed") \
    X(STORAGE_QUARANTINED, "storage.quarantined") \
    X(STAGE_WRITE_US, "stage.write_us") \
    X(STAGE_SYNC_INPUT_US, "stage.sync_input_us") \
    X(STAGE_SYNC_OUTPUT_US, "stage.sync_output_us") \
    X(STAGE_HASH_INPUT_US, "stage.hash_input_us") \
    X(STAGE_HASH_OUTPUT_US, "stage.hash_output_us") \
    X(STAGE_ERROR, "stage.error") \
    X(UPLOAD_RECEIVED, "upload.received") \
    X(UPLOAD_INCOMPLETE, "upload.incomplete") \
    X(UPLOAD_REFUSED, "upload.refused") \
    X(EXPORT_REFUSED, "export.refused") \
    X(DOWNLOAD_REFUSED, "download.refused") \
    X(DOWNLOAD_COMPLETE, "download.complete") \
    X(DOWNLOAD_INCOMPLETE, "download.incomplete") \
    X(USB_RESET, "usb.reset_or_unplug") \
    X(USB_MOUNT, "usb.mount") \
    X(USB_UMOUNT, "usb.umount") \
    X(USB_SUSPEND, "usb.suspend") \
    X(USB_RESUME, "usb.resume") \
    X(MSC_SYNC, "msc.sync") \
    X(MSC_EJECT_BEGIN, "msc.eject_begin") \
    X(MSC_EJECT_PREPARED, "msc.eject_prepared") \
    X(MSC_EJECT_COMPLETE, "msc.eject_complete_cb") \
    X(MSC_EJECT_ABORT, "msc.eject_abort") \
    X(MSC_EJECT_ERROR, "msc.eject_error") \
    X(HID_ARM, "hid.arm") \
    X(HID_ARM_REFUSED, "hid.arm_refused") \
    X(HID_KEY, "hid.key_accepted") \
    X(HID_KEY_REFUSED, "hid.key_refused") \
    X(HID_DISARM, "hid.disarm_requested") \
    X(HID_STATE, "hid.state") \
    X(WIFI_CONNECTED, "wifi.connected") \
    X(WIFI_DISCONNECTED, "wifi.disconnected") \
    X(WIFI_RETRY, "wifi.retry") \
    X(WIFI_RETRY_ERROR, "wifi.retry_error") \
    X(WIFI_GOT_IP, "wifi.got_ip") \
    X(WIFI_LOST_IP, "wifi.lost_ip") \
    X(WIFI_STOP, "wifi.stop")
#define DIAG_ENUM(e,n) DIAG_##e,
typedef enum { LABKVM_DIAG_EVENTS(DIAG_ENUM) DIAG_EVENT_COUNT } diag_code;
#undef DIAG_ENUM
typedef struct {
    uint64_t seq, us, generation;
    uint32_t value;
    diag_code code;
} diag_record;
typedef struct {
    diag_record records[LABKVM_DIAG_CAPACITY];
    uint64_t latest;
    uint32_t count;
} diag_ring;
typedef struct {
    uint64_t oldest, latest, lost, next;
    size_t count;
    diag_record records[LABKVM_DIAG_PAGE];
} diag_page;
/* Caller serializes access. Reads are non-destructive; only copy a bounded page. */
void diag_ring_add(diag_ring *r, uint64_t us, diag_code code, uint64_t generation, uint32_t value);
bool diag_ring_read(const diag_ring *r, uint64_t after, diag_page *page);
const char *diag_name(diag_code code);
#ifdef ESP_PLATFORM
/* Task context only. No I/O, allocation, or calls back to storage/control. */
void diag_emit(diag_code code, uint64_t generation, uint32_t value);
uint64_t diag_now_us(void);
bool diag_read(uint64_t after, diag_page *page);
#else
static inline void diag_emit(diag_code c,uint64_t g,uint32_t v){(void)c;(void)g;(void)v;}
static inline uint64_t diag_now_us(void){return 0;}
#endif
static inline uint32_t diag_us(uint64_t elapsed){return elapsed>UINT32_MAX?UINT32_MAX:(uint32_t)elapsed;}
#endif
