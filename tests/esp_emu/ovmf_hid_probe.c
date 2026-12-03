/* SIM ONLY: read one key from OVMF ConIn, no disks or payload execution. */
#include "efi_abi.h"
#define LK_NOT_READY LK_ERR(6)
#define LK_TIMEOUT LK_ERR(18)
typedef struct { uint16_t scan; lk_char16 unicode; } input_key;
typedef struct text_in text_in;
struct text_in {
    lk_unused Reset;
    lk_status (LK_EFIAPI *ReadKeyStroke)(text_in *, input_key *);
    void *WaitForKey;
};
typedef struct {
    lk_table_header header;
    lk_unused prefix[28];
    lk_status (LK_EFIAPI *Stall)(size_t);
} sim_bs;
_Static_assert(offsetof(sim_bs,Stall)==248,"Stall ABI");
static const lk_char16 *volatile ready=L"LabKVM HID probe ready\r\n";
lk_status LK_EFIAPI efi_main(lk_handle image, lk_system_table *st) {
    (void)image;
    text_in *in=(text_in *)st->console_in;
    sim_bs *bs=(sim_bs *)st->boot;
    if(!in || !st->console_out) return LK_DEVICE_ERROR;
    st->console_out->OutputString(st->console_out,ready);
    unsigned after_first=0, received=0;
    for(unsigned attempt=0;attempt<6200;attempt++) {
        input_key k={0};
        lk_status s=in->ReadKeyStroke(in,&k);
        if(s==LK_SUCCESS) {
            if(received || k.scan!=0 || k.unicode!=L'a') {
                st->console_out->OutputString(st->console_out,L"LabKVM HID unexpected key\r\n");
                return LK_SECURITY_VIOLATION;
            }
            st->console_out->OutputString(st->console_out,L"LabKVM HID received a\r\n");
            received=1;
        } else if(s!=LK_NOT_READY) return s;
        if(received && ++after_first==200) {
            st->console_out->OutputString(st->console_out,L"LabKVM HID single key window complete\r\n");
            return LK_SUCCESS;
        }
        if(bs->Stall(10000)!=LK_SUCCESS) return LK_DEVICE_ERROR;
    }
    return LK_TIMEOUT;
}
