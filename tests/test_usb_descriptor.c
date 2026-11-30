#include "usb_descriptor.h"
#include <assert.h>
#include <stdint.h>
#include <stddef.h>

static void report(const uint8_t *d, size_t len, unsigned expected_input, unsigned expected_output)
{
    unsigned size=0,count=0,input=0,output=0;
    for(size_t i=0;i<len;){
        uint8_t tag=d[i++]; assert(tag!=0xfe);
        unsigned n=tag&3; if(n==3)n=4;
        assert(i+n<=len);
        unsigned v=0; for(unsigned j=0;j<n;++j)v|=(unsigned)d[i++]<<(8*j);
        switch(tag&0xfc){
        case 0x74:size=v;break;
        case 0x94:count=v;break;
        case 0x84:assert(!"Unexpected report ID");break;
        case 0x80:input+=size*count;break;
        case 0x90:output+=size*count;break;
        }
    }
    assert(input==expected_input && output==expected_output);
}
int main(void)
{
    const uint8_t *c=labkvm_fs_configuration_descriptor;
    assert(c[0]==9 && c[1]==2 && (c[2]|c[3]<<8)==LABKVM_FS_CONFIG_DESC_SIZE && c[4]==3);
    assert(c[7]==0x80 && c[8]==250); // declared 500 mA, not a current measurement
    unsigned itf=0, endpoints=0; uint32_t used=0;
    for(size_t i=9;i<LABKVM_FS_CONFIG_DESC_SIZE;){
        unsigned len=c[i], type=c[i+1]; assert(len>=2 && i+len<=LABKVM_FS_CONFIG_DESC_SIZE);
        if(type==4){
            assert(len==9 && c[i+2]==itf && c[i+3]==0);
            if(itf<2)assert(c[i+4]==1 && c[i+5]==3 && c[i+6]==1 && c[i+7]==itf+1);
            else assert(itf==2 && c[i+4]==2 && c[i+5]==8 && c[i+6]==6 && c[i+7]==0x50);
            ++itf;
        }else if(type==0x21){
            assert(len==9 && itf<=2 && c[i+6]==0x22);
            assert((c[i+7]|c[i+8]<<8)==(itf==1?LABKVM_HID_REPORT_DESC_SIZE:LABKVM_MOUSE_REPORT_DESC_SIZE));
        }else if(type==5){
            assert(len==7 && itf);
            unsigned addr=c[i+2], slot=(addr&15)+((addr&0x80)?16:0);
            assert((addr&15)!=0 && !(used&(1u<<slot)));
            used|=1u<<slot; ++endpoints;
            if(itf<=2) assert(addr==(0x80u|itf) && c[i+3]==3 && c[i+4]==(itf==1?8:3));
            else assert((addr==0x03 || addr==0x83) && c[i+3]==2 && c[i+4]==64);
        }else assert(!"Unexpected descriptor");
        i+=len;
    }
    assert(itf==3 && endpoints==4);
    report(labkvm_hid_report_descriptor,LABKVM_HID_REPORT_DESC_SIZE,64,8);
    report(labkvm_mouse_report_descriptor,LABKVM_MOUSE_REPORT_DESC_SIZE,24,0);
    return 0;
}
