#ifndef LABKVM_USB_DESCRIPTOR_H
#define LABKVM_USB_DESCRIPTOR_H

#include <stdint.h>

enum { LABKVM_KEYBOARD_REPORT_SIZE = 8, LABKVM_HID_REPORT_DESC_SIZE = 63,
       LABKVM_MOUSE_REPORT_DESC_SIZE = 50,
       LABKVM_FS_CONFIG_DESC_SIZE = 82 };

extern const uint8_t labkvm_hid_report_descriptor[LABKVM_HID_REPORT_DESC_SIZE];
extern const uint8_t labkvm_mouse_report_descriptor[LABKVM_MOUSE_REPORT_DESC_SIZE];
extern const uint8_t labkvm_fs_configuration_descriptor[LABKVM_FS_CONFIG_DESC_SIZE];

#endif
