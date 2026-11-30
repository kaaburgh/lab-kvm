#ifndef LABKVM_USB_BOOT_H
#define LABKVM_USB_BOOT_H

#include "esp_err.h"

esp_err_t labkvm_usb_boot_init(void);
void labkvm_usb_boot_poll(void);

#endif
