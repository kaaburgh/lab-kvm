/* Removable file-backed LUN. Owner task only; RW requires durable journal. */
#include "tusb.h"
#include "msc_media.h"
#include "diag.h"
#include <stdatomic.h>
#include <string.h>

static media_file medium;
static bool changed, prevent, eject_pending, journal_initialized;
static atomic_bool reset_pending;

static bool present(void)
{
    return (medium.state.phase == MEDIA_RO || medium.state.phase == MEDIA_RW) &&
           medium.stream != NULL;
}

static void absent(uint8_t lun)
{
    if (lun) tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x25, 0);
    else tud_msc_set_sense(lun, SCSI_SENSE_NOT_READY, 0x3a, 0);
}

static void abort_eject(void)
{
    if (eject_pending)diag_emit(DIAG_MSC_EJECT_ABORT,medium.state.generation,0);
    if (eject_pending && medium.state.phase == MEDIA_QUIESCING)
        media_file_disconnect(&medium);
    eject_pending=false;
}

void msc_media_note_bus_reset(void)
{
    atomic_store(&reset_pending,true);
}

void msc_media_service(void)
{
    if (!atomic_exchange(&reset_pending,false)) return;
    diag_emit(DIAG_USB_RESET,medium.state.generation,0);
    if (medium.state.phase == MEDIA_RW || medium.state.phase == MEDIA_QUIESCING)
        media_file_disconnect(&medium);
    abort_eject();
    prevent=false;
    changed=present(); // RO may survive normal enumeration reset
}

static bool ready(uint8_t lun)
{
    msc_media_service();
    if (lun || !present()) { absent(lun); return false; }
    if (changed) {
        changed = false;
        tud_msc_set_sense(lun, SCSI_SENSE_UNIT_ATTENTION, 0x28, 0);
        return false;
    }
    return true;
}

bool msc_media_init_journal(uint64_t generation,bool clean,
                            media_journal_store_fn store,void *ctx)
{
    msc_media_service();
    if (journal_initialized || medium.state.phase != MEDIA_LOCAL ||
        medium.state.generation || medium.stream || eject_pending) return false;
    journal_initialized=true;
    media_file_init_journal(&medium,generation,clean,store,ctx);
    return true;
}

bool msc_media_attach_ro(FILE *stream, uint64_t generation)
{
    msc_media_service();
    if (eject_pending || !media_file_attach_ro(&medium, stream, generation)) return false;
    changed = true; prevent = false; return true;
}

bool msc_media_attach_rw(FILE *stream, uint64_t generation)
{
    msc_media_service();
    if (!journal_initialized || eject_pending ||
        !media_file_attach_rw(&medium,stream,generation)) return false;
    changed=true; prevent=false; return true;
}

msc_media_status msc_media_get_status(void)
{
    msc_media_service();
    return (msc_media_status){.phase=medium.state.phase,.generation=medium.state.generation,
                              .size=medium.state.size,.eject_pending=eject_pending};
}

void msc_media_disconnect(void)
{
    media_file_disconnect(&medium);
    changed = prevent = eject_pending = false;
}

uint8_t tud_msc_get_maxlun_cb(void) { return 1; }

void tud_msc_inquiry_cb(uint8_t lun, uint8_t vendor[8], uint8_t product[16], uint8_t rev[4])
{
    msc_media_service();
    (void)lun;
    memcpy(vendor, "LABKVM  ", 8);
    memcpy(product, "Removable disk  ", 16);
    memcpy(rev, "0.03", 4);
}

bool tud_msc_test_unit_ready_cb(uint8_t lun) { return ready(lun); }

void tud_msc_capacity_cb(uint8_t lun, uint32_t *count, uint16_t *size)
{
    *count = 0; *size = 512;
    if (ready(lun)) *count = (uint32_t)(medium.state.size / 512);
}

bool tud_msc_is_writable_cb(uint8_t lun)
{
    msc_media_service();
    return !lun && present() && medium.state.phase==MEDIA_RW && !changed;
}

int32_t tud_msc_read10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                           void *buffer, uint32_t size)
{
    msc_media_service();
    if (lun || !present()) { absent(lun); return -1; }
    if (changed) return -1; // pinned TinyUSB overwrites read error sense
    if (offset >= 512 || !size || size > 4096 ||
        !media_file_read(&medium, medium.state.generation,
                         (uint64_t)lba * 512 + offset, buffer, size)) {
        if (medium.state.phase == MEDIA_QUARANTINED)
            (void)media_file_close_fault(&medium);
        tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x21, 0);
        return -1;
    }
    msc_media_service();
    return present() ? (int32_t)size : -1;
}

int32_t tud_msc_write10_cb(uint8_t lun, uint32_t lba, uint32_t offset,
                            uint8_t *buffer, uint32_t size)
{
    msc_media_service();
    if (lun || !present()) { absent(lun); return -1; }
    if (!tud_msc_is_writable_cb(lun)) {
        tud_msc_set_sense(lun, SCSI_SENSE_DATA_PROTECT, 0x27, 0);
        return -1;
    }
    if (offset>=512 || !size || size>4096 ||
        !media_file_write(&medium,medium.state.generation,(uint64_t)lba*512+offset,buffer,size)){
        if (medium.state.phase==MEDIA_QUARANTINED) (void)media_file_close_fault(&medium);
        tud_msc_set_sense(lun,SCSI_SENSE_ILLEGAL_REQUEST,0x21,0);
        return -1;
    }
    msc_media_service();
    return present() ? (int32_t)size : -1;
}

bool tud_msc_start_stop_cb(uint8_t lun, uint8_t power, bool start, bool load_eject)
{
    msc_media_service();
    /* A second START STOP before the earlier completion is ambiguous
     * (e.g. BOT reset). Do not let its completion clear the old journal. */
    if(eject_pending){abort_eject();absent(lun);return false;}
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
    diag_emit(DIAG_MSC_EJECT_BEGIN,medium.state.generation,0);
    bool ok=medium.state.phase==MEDIA_RW
        ? media_file_prepare_detach_rw(&medium,medium.state.generation,MEDIA_SCSI_EJECT)
        : media_file_detach(&medium,medium.state.generation);
    if (!ok) { diag_emit(DIAG_MSC_EJECT_ERROR,medium.state.generation,0); absent(lun); return false; }
    eject_pending = true; changed = false;
    diag_emit(DIAG_MSC_EJECT_PREPARED,medium.state.generation,0);
    msc_media_service();
    return eject_pending;
}

void tud_msc_scsi_complete_cb(uint8_t lun, uint8_t const cmd[16])
{
    msc_media_service();
    if (!eject_pending) return;
    /* Completion is a sequencing boundary, not proof the host received a
     * successful CSW. The explicit eject and already closed stream are the
     * write barrier. Unexpected commands/resets keep the dirty marker. */
    if (lun || cmd[0]!=0x1b || (cmd[4]&0xf3)!=2) { abort_eject(); return; }
    diag_emit(DIAG_MSC_EJECT_COMPLETE,medium.state.generation,0);
    if (medium.state.phase==MEDIA_QUIESCING)
        (void)media_file_finish_detach_rw(&medium,medium.state.generation);
    eject_pending=false;
}

void tud_msc_read10_complete_cb(uint8_t lun)
{ (void)lun; msc_media_service(); if(eject_pending)abort_eject(); }
void tud_msc_write10_complete_cb(uint8_t lun)
{ (void)lun; msc_media_service(); if(eject_pending)abort_eject(); }

bool tud_msc_prevent_allow_medium_removal_cb(uint8_t lun, uint8_t prohibit, uint8_t control)
{
    msc_media_service();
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
    if (cmd[0] == 0x35) {
        if (!ready(lun)) return -1;
        uint64_t started=diag_now_us();
        if (!media_file_sync(&medium,medium.state.generation)){
            if(medium.state.phase==MEDIA_QUARANTINED)(void)media_file_close_fault(&medium);
            absent(lun);return -1;
        }
        diag_emit(DIAG_MSC_SYNC,medium.state.generation,diag_us(diag_now_us()-started));
        msc_media_service();
        return present()?0:-1;
    }
    tud_msc_set_sense(lun, SCSI_SENSE_ILLEGAL_REQUEST, 0x20, 0);
    return -1;
}
