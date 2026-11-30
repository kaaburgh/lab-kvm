/* Test the actual descriptor arrays compiled into the ESP firmware. */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include "usb_descriptor.h"

int main(void)
{
    const uint8_t *c = labkvm_fs_configuration_descriptor;
    assert(c[0] == 9 && c[1] == 2);
    assert((c[2] | c[3] << 8) == LABKVM_FS_CONFIG_DESC_SIZE);
    assert(c[4] == 1);
    assert(c[9] == 9 && c[10] == 4 && c[13] == 1);
    assert(c[14] == 3 && c[15] == 1 && c[16] == 1);
    assert(c[18] == 9 && c[19] == 0x21);
    assert(c[24] == 0x22 && (c[25] | c[26] << 8) == LABKVM_HID_REPORT_DESC_SIZE);
    assert(c[27] == 7 && c[28] == 5 && c[29] == 0x81 && c[30] == 3);
    assert((c[31] | c[32] << 8) == LABKVM_KEYBOARD_REPORT_SIZE);

    const uint8_t *d = labkvm_hid_report_descriptor;
    unsigned size = 0, count = 0, input_bits = 0, output_bits = 0;
    for (size_t i = 0; i < LABKVM_HID_REPORT_DESC_SIZE;) {
        uint8_t tag = d[i++];
        assert(tag != 0xfe); // no long items
        unsigned n = tag & 3;
        if (n == 3) n = 4;
        assert(i + n <= LABKVM_HID_REPORT_DESC_SIZE);
        unsigned value = 0;
        for (unsigned j = 0; j < n; ++j) value |= (unsigned)d[i++] << (8*j);
        switch (tag & 0xfc) {
        case 0x74: size = value; break; // Report Size
        case 0x94: count = value; break; // Report Count
        case 0x84: assert(!"Report ID is not allowed in Boot keyboard"); break;
        case 0x80: input_bits += size * count; break;
        case 0x90: output_bits += size * count; break;
        }
    }
    assert(input_bits == 64 && output_bits == 8);
    return 0;
}
