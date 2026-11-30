#ifndef LABKVM_TARGET_IDENTITY_H
#define LABKVM_TARGET_IDENTITY_H
#include "efi_abi.h"
#include <stdbool.h>
#ifdef LABKVM_QEMU_EJECT_TEST
/* Compile-time simulator-only identity. Never included in hardware artifact. */
#define TARGET_VENDOR 0x46f4
#define TARGET_PRODUCT_ID 0x0001
#define TARGET_PRODUCT "QEMU USB HARDDRIVE"
#define TARGET_INTERFACE 0
#define EP_OUT 0x02
#define EP_IN 0x81
static bool packet_ok(uint16_t n){return n==64||n==512||n==1024;}
#else
#define TARGET_VENDOR 0x303a
#define TARGET_PRODUCT_ID 0x400a
#define TARGET_PRODUCT "LabKVM composite"
#define TARGET_INTERFACE 2
#define EP_OUT 0x03
#define EP_IN 0x83
static bool packet_ok(uint16_t n){return n==64;}
#endif
static const lk_guid usb_guid={0x2b2f68d6,0x0cd2,0x44cf,{0x8e,0x8b,0xbb,0xa2,0x0b,0x1b,0x5b,0x75}};
static uint16_t le16(const uint8_t *p){return (uint16_t)(p[0]|(uint16_t)p[1]<<8);}
static bool string_eq(lk_boot_services *bs,lk_usb_io *u,uint8_t idx,const uint8_t *expected,size_t n)
{
    if(!idx)return false;
    lk_char16 *s=NULL;
    lk_status rc=u->GetString(u,0x0409,idx,&s);
    if(rc!=LK_SUCCESS||!s)return false;
    bool ok=true;
    for(size_t i=0;i<n;i++)if(s[i]!=expected[i]){ok=false;break;}
    if(ok&&s[n])ok=false;
    if(bs->FreePool(s)!=LK_SUCCESS)ok=false;
    return ok;
}

static bool is_labkvm(lk_boot_services *bs,lk_usb_io *u,const uint8_t serial[13])
{
    uint8_t d[18],i[9],e[7];
    static const uint8_t product[]=TARGET_PRODUCT;
    if(u->GetDevice(u,d)!=LK_SUCCESS||d[0]!=18||d[1]!=1||
       le16(d+8)!=TARGET_VENDOR||le16(d+10)!=TARGET_PRODUCT_ID||d[17]!=1)return false;
    if(u->GetInterface(u,i)!=LK_SUCCESS||i[0]!=9||i[1]!=4||
       i[2]!=TARGET_INTERFACE||i[3]!=0||i[4]!=2||i[5]!=8||i[6]!=6||i[7]!=0x50)return false;
    unsigned endpoints=0;
    for(uint8_t j=0;j<2;j++){
        if(u->GetEndpoint(u,j,e)!=LK_SUCCESS||e[0]!=7||e[1]!=5||
           (e[3]&3)!=2||!packet_ok(le16(e+4)))return false;
        if(e[2]==EP_OUT)endpoints|=1;else if(e[2]==EP_IN)endpoints|=2;else return false;
    }
    return endpoints==3&&string_eq(bs,u,d[15],product,sizeof(product)-1)&&
           string_eq(bs,u,d[16],serial,12);
}

#endif
