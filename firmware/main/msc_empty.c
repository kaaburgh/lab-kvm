/* Initial composite development build: an empty, read-only removable LUN.
 * No SD, flash partition or target data can be accessed by these callbacks.
 */
#include "tusb.h"
#include <string.h>

static void absent(uint8_t lun)
{
    if (lun) tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x25, 0);
    else tud_msc_set_sense(lun, SCSI_SENSE_NOT_READY, 0x3a, 0);
}

uint8_t tud_msc_get_maxlun_cb(void) { return 1; } // API count, not max index

void tud_msc_inquiry_cb(uint8_t lun, uint8_t vendor[8], uint8_t product[16], uint8_t rev[4])
{
    (void)lun;
    memcpy(vendor, "LABKVM  ", 8);
    memcpy(product, "Removable disk  ", 16);
    memcpy(rev, "0.01", 4);
}

bool tud_msc_test_unit_ready_cb(uint8_t lun)
{
    absent(lun);
    return false;
}

void tud_msc_capacity_cb(uint8_t lun, uint32_t *count, uint16_t *size)
{
    *count = 0;
    *size = 512;
    absent(lun);
}

bool tud_msc_is_writable_cb(uint8_t lun)
{
    (void)lun;
    return false;
}

int32_t tud_msc_read10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                           void *buffer, uint32_t size)
{
    (void)lba; (void)offset; (void)buffer; (void)size;
    absent(lun);
    return -1;
}

int32_t tud_msc_write10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                            uint8_t *buffer, uint32_t size)
{
    (void)lba; (void)offset; (void)buffer; (void)size;
    absent(lun);
    return -1;
}

bool tud_msc_start_stop_cb(uint8_t lun, uint8_t power, bool start, bool load_eject)
{
    (void)power; (void)load_eject;
    if (!lun && !start) return true;
    absent(lun);
    return false;
}

bool tud_msc_prevent_allow_medium_removal_cb(uint8_t lun, uint8_t prohibit, uint8_t control)
{
    (void)prohibit; (void)control;
    if (!lun) return true;
    absent(lun);
    return false;
}

int32_t tud_msc_scsi_cb(uint8_t lun, uint8_t const cmd[16], void *buffer, uint16_t size)
{
    (void)buffer; (void)size;
    if (cmd[0] == 0x35) absent(lun); // SYNCHRONIZE CACHE: no medium
    else tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x20, 0);
    return -1;
}
