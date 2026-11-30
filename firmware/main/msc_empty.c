/* Removable read-only file-backed LUN. No implicit formatting or writes.
 * Serialized in the same task as TinyUSB; file ownership transfers on attach.
 */
#include "tusb.h"
#include "msc_media.h"
#include "media_file.h"
#include <limits.h>
#include <string.h>

static media_file medium;
static bool changed, prevent, eject_pending;

static bool present(void)
{
    return medium.state.phase == MEDIA_RO && medium.stream != NULL;
}

static void absent(uint8_t lun)
{
    if (lun) tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x25, 0);
    else tud_msc_set_sense(lun, SCSI_SENSE_NOT_READY, 0x3a, 0);
}

static bool ready(uint8_t lun)
{
    if (lun || !present()) { absent(lun); return false; }
    if (changed) {
        changed = false;
        tud_msc_set_sense(lun, SCSI_SENSE_UNIT_ATTENTION, 0x28, 0);
        return false;
    }
    return true;
}

bool msc_media_attach_ro(FILE *stream, uint64_t generation)
{
    if (eject_pending || !media_file_attach_ro(&medium, stream, generation)) return false;
    changed = true;
    prevent = false;
    return true;
}

void msc_media_disconnect(void)
{
    /* Read-only only. Never generalize this to writable media. */
    if (present()) (void)media_file_detach(&medium, medium.state.generation);
    if (medium.state.phase == MEDIA_QUARANTINED) (void)media_file_close_fault(&medium);
    changed = prevent = eject_pending = false;
}

uint8_t tud_msc_get_maxlun_cb(void) { return 1; }

void tud_msc_inquiry_cb(uint8_t lun, uint8_t vendor[8], uint8_t product[16], uint8_t rev[4])
{
    (void)lun;
    memcpy(vendor, "LABKVM  ", 8);
    memcpy(product, "Removable disk  ", 16);
    memcpy(rev, "0.02", 4);
}

bool tud_msc_test_unit_ready_cb(uint8_t lun) { return ready(lun); }

void tud_msc_capacity_cb(uint8_t lun, uint32_t *count, uint16_t *size)
{
    *count = 0;
    *size = 512;
    if (ready(lun)) *count = (uint32_t)(medium.state.size / 512);
}

bool tud_msc_is_writable_cb(uint8_t lun) { (void)lun; return false; }

int32_t tud_msc_read10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                           void *buffer, uint32_t size)
{
    if (lun || !present()) { absent(lun); return -1; }
    /* TinyUSB overwrites sense on read error, so don't consume UNIT ATTENTION
     * here: leave it pending for TUR or READ CAPACITY. */
    if (changed) return -1;
    if (offset >= 512 || !size || size > 4096 ||
        !media_file_read(&medium, medium.state.generation,
                         (uint64_t)lba * 512 + offset, buffer, size)) {
        if (medium.state.phase == MEDIA_QUARANTINED)
            (void)media_file_close_fault(&medium);
        tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x21, 0);
        return -1;
    }
    return (int32_t)size;
}

int32_t tud_msc_write10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                            uint8_t *buffer, uint32_t size)
{
    (void)lba; (void)offset; (void)buffer; (void)size;
    if (lun || !present()) absent(lun);
    else tud_msc_set_sense(lun, SCSI_SENSE_DATA_PROTECT, 0x27, 0);
    return -1;
}

bool tud_msc_start_stop_cb(uint8_t lun, uint8_t power, bool start, bool load_eject)
{
    if (lun) { absent(lun); return false; }
    if (power != 0) { tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x24, 0); return false; }
    if (!load_eject) return true;
    if (start) {
        if (!present()) { absent(lun); return false; }
        return true;
    }
    if (prevent) {
        tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x53, 2);
        return false;
    }
    if (!present()) { absent(lun); return false; }
    if (!media_file_detach(&medium, medium.state.generation)) {
        absent(lun); return false;
    }
    eject_pending = true;
    changed = false;
    return true;
}

void tud_msc_scsi_complete_cb(uint8_t lun, uint8_t const cmd[16])
{
    if (!lun && cmd[0] == 0x1b && eject_pending) eject_pending = false;
}

bool tud_msc_prevent_allow_medium_removal_cb(uint8_t lun, uint8_t prohibit, uint8_t control)
{
    (void)control;
    if (lun) { absent(lun); return false; }
    if (prohibit > 1) {
        tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x24, 0);
        return false;
    }
    prevent = prohibit != 0;
    return true;
}

int32_t tud_msc_scsi_cb(uint8_t lun, uint8_t const cmd[16], void *buffer, uint16_t size)
{
    (void)buffer; (void)size;
    if (cmd[0] == 0x35) { // SYNCHRONIZE CACHE: RO has no writes
        if (!ready(lun)) return -1;
        return 0;
    }
    tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x20, 0);
    return -1;
}
