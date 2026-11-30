/* Development boot keyboard. The same 8-byte layout in boot and report mode. */
#include "usb_descriptor.h"

const uint8_t labkvm_hid_report_descriptor[] = {
    0x05, 0x01,  // Generic Desktop
    0x09, 0x06,  // Keyboard
    0xa1, 0x01,  // Application collection
    0x05, 0x07, 0x19, 0xe0, 0x29, 0xe7,
    0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02,  // 8 modifier bits
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01,  // reserved byte
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08,
    0x19, 0x01, 0x29, 0x05, 0x91, 0x02,  // 5 LED bits
    0x95, 0x01, 0x75, 0x03, 0x91, 0x01,  // LED padding
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65,
    0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00,  // six keycodes
    0xc0
};

const uint8_t labkvm_fs_configuration_descriptor[] = {
    // Config: development bus-powered descriptor, no remote wakeup.
    9, 2, LABKVM_FS_CONFIG_DESC_SIZE, 0, 1, 1, 0, 0x80, 50,
    // Interface 0: HID class 3, Boot subclass 1, keyboard protocol 1.
    9, 4, 0, 0, 1, 3, 1, 1, 4,
    // HID 1.11, one report descriptor.
    9, 0x21, 0x11, 0x01, 0, 1, 0x22, LABKVM_HID_REPORT_DESC_SIZE, 0,
    // Interrupt IN endpoint 1, 8 bytes, 10 ms interval.
    7, 5, 0x81, 3, LABKVM_KEYBOARD_REPORT_SIZE, 0, 10
};

_Static_assert(sizeof(labkvm_hid_report_descriptor) == LABKVM_HID_REPORT_DESC_SIZE,
               "HID descriptor size");
_Static_assert(sizeof(labkvm_fs_configuration_descriptor) == LABKVM_FS_CONFIG_DESC_SIZE,
               "configuration size");
