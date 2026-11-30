#ifndef LABKVM_EFI_ABI_H
#define LABKVM_EFI_ABI_H
/* Minimal x86-64 UEFI ABI prefixes, derived from the UEFI specification and
 * checked against EDK2 edk2-stable202508. Not a general-purpose EFI SDK. */
#include <stddef.h>
#include <stdint.h>

#ifdef LABKVM_HOST_TEST
#define LK_EFIAPI
#else
#define LK_EFIAPI __attribute__((ms_abi))
#endif

typedef uint64_t lk_status;
typedef void *lk_handle;
typedef uint16_t lk_char16;
typedef struct { uint32_t a; uint16_t b,c; uint8_t d[8]; } lk_guid;
typedef void (LK_EFIAPI *lk_unused)(void);
#define LK_SUCCESS UINT64_C(0)
#define LK_ERR(n) (UINT64_C(0x8000000000000000)|(n))
#define LK_UNSUPPORTED LK_ERR(3)
#define LK_DEVICE_ERROR LK_ERR(7)
#define LK_NOT_FOUND LK_ERR(14)
#define LK_ACCESS_DENIED LK_ERR(15)
#define LK_SECURITY_VIOLATION LK_ERR(26)
#define LK_COMPROMISED_DATA LK_ERR(33)
#define LK_EXCLUSIVE UINT32_C(0x20)

typedef struct {
    uint64_t signature;
    uint32_t revision,header_size,crc32,reserved;
} lk_table_header;

typedef struct {
    lk_table_header header;
    lk_unused pre_free_pool[6];
    lk_status (LK_EFIAPI *FreePool)(void *);
    lk_unused pre_handle_protocol[9];
    lk_status (LK_EFIAPI *HandleProtocol)(lk_handle,const lk_guid *,void **);
    lk_unused pre_disconnect[14];
    lk_status (LK_EFIAPI *DisconnectController)(lk_handle,lk_handle,lk_handle);
    lk_status (LK_EFIAPI *OpenProtocol)(lk_handle,const lk_guid *,void **,lk_handle,lk_handle,uint32_t);
    lk_status (LK_EFIAPI *CloseProtocol)(lk_handle,const lk_guid *,lk_handle,lk_handle);
} lk_boot_services;

typedef struct lk_text_out lk_text_out;
struct lk_text_out {
    lk_unused Reset;
    lk_status (LK_EFIAPI *OutputString)(lk_text_out *,const lk_char16 *);
};
typedef struct {
    lk_table_header header;
    lk_char16 *firmware_vendor;
    uint32_t firmware_revision;
    lk_handle console_in_handle;
    void *console_in;
    lk_handle console_out_handle;
    lk_text_out *console_out;
    lk_handle stderr_handle;
    lk_text_out *stderr_out;
    void *runtime_services;
    lk_boot_services *boot;
} lk_system_table;
typedef struct {
    uint32_t revision;
    lk_handle parent;
    lk_system_table *system;
    lk_handle device;
} lk_loaded_image;

typedef struct lk_file lk_file;
struct lk_file {
    uint64_t revision;
    lk_status (LK_EFIAPI *Open)(lk_file *,lk_file **,const lk_char16 *,uint64_t,uint64_t);
    lk_status (LK_EFIAPI *Close)(lk_file *);
    lk_unused Delete;
    lk_status (LK_EFIAPI *Read)(lk_file *,size_t *,void *);
    lk_status (LK_EFIAPI *Write)(lk_file *,size_t *,const void *);
    lk_unused GetPosition,SetPosition,GetInfo,SetInfo;
    lk_status (LK_EFIAPI *Flush)(lk_file *);
};
typedef struct lk_fs lk_fs;
struct lk_fs {
    uint64_t revision;
    lk_status (LK_EFIAPI *OpenVolume)(lk_fs *,lk_file **);
};
typedef struct {
    uint32_t media_id;
    uint8_t removable,present,logical_partition,read_only,write_caching;
    uint32_t block_size,io_align;
    uint64_t last_block;
} lk_block_media;
typedef struct lk_block_io lk_block_io;
struct lk_block_io {
    uint64_t revision;
    lk_block_media *media;
    lk_unused Reset,ReadBlocks,WriteBlocks;
    lk_status (LK_EFIAPI *FlushBlocks)(lk_block_io *);
};

typedef struct lk_usb_io lk_usb_io;
struct lk_usb_io {
    lk_unused Control;
    lk_status (LK_EFIAPI *Bulk)(lk_usb_io *,uint8_t,void *,size_t *,size_t,uint32_t *);
    lk_unused AsyncInterrupt,SyncInterrupt,Isochronous,AsyncIsochronous;
    lk_status (LK_EFIAPI *GetDevice)(lk_usb_io *,void *);
    lk_unused GetConfig;
    lk_status (LK_EFIAPI *GetInterface)(lk_usb_io *,void *);
    lk_status (LK_EFIAPI *GetEndpoint)(lk_usb_io *,uint8_t,void *);
    lk_status (LK_EFIAPI *GetString)(lk_usb_io *,uint16_t,uint8_t,lk_char16 **);
};

_Static_assert(sizeof(void *)==8 && sizeof(size_t)==8 && sizeof(wchar_t)==2,"x64 UEFI, short wchar required");
_Static_assert(sizeof(lk_guid)==16 && sizeof(lk_table_header)==24,"UEFI header ABI");
_Static_assert(offsetof(lk_boot_services,FreePool)==72,"FreePool ABI");
_Static_assert(offsetof(lk_boot_services,HandleProtocol)==152,"HandleProtocol ABI");
_Static_assert(offsetof(lk_boot_services,DisconnectController)==272,"DisconnectController ABI");
_Static_assert(offsetof(lk_boot_services,OpenProtocol)==280 && offsetof(lk_boot_services,CloseProtocol)==288,"Open/Close ABI");
_Static_assert(offsetof(lk_system_table,console_out)==64 && offsetof(lk_system_table,boot)==96,"system table ABI");
_Static_assert(offsetof(lk_loaded_image,device)==24,"LoadedImage ABI");
_Static_assert(offsetof(lk_file,Read)==32 && offsetof(lk_file,Close)==16 && offsetof(lk_file,Write)==40 && offsetof(lk_file,Flush)==80,"file ABI");
_Static_assert(offsetof(lk_block_media,block_size)==12 && offsetof(lk_block_media,last_block)==24,"BlockIo media ABI");
_Static_assert(offsetof(lk_block_io,FlushBlocks)==40,"BlockIo ABI");
_Static_assert(offsetof(lk_usb_io,Bulk)==8 && offsetof(lk_usb_io,GetDevice)==48 && offsetof(lk_usb_io,GetInterface)==64 && offsetof(lk_usb_io,GetString)==80,"USB IO ABI");
#endif
