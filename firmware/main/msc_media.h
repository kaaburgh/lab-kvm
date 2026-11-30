#ifndef LABKVM_MSC_MEDIA_H
#define LABKVM_MSC_MEDIA_H
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

/* All calls, including TinyUSB callbacks, belong to the USB owner task.
 * Initial attachment is permitted before starting USB; after a successful
 * SCSI eject it is permitted only after the status transfer completes.
 * No general-purpose remote insert/detach or writable API in this slice. */
bool msc_media_attach_ro(FILE *stream, uint64_t generation);
void msc_media_disconnect(void);
#endif
