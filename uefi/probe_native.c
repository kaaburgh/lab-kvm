/* Example custom x64 EFI payload; no Linux/GNU-EFI dependency. */
#include "payload.h"

static void text(char **p,const char *s)
{
    while(*s)*(*p)++=*s++;
}
static void hex(char **p,uint64_t v,unsigned digits)
{
    static const char table[]="0123456789abcdef";
    for(unsigned i=digits;i;i--)*(*p)++=table[(v>>((i-1)*4))&15];
}
static lk_status probe(lk_payload *p,const lk_payload_info *info,void *context)
{
    (void)context;
    char data[256],*end=data;
    text(&end,"LABKVM-RESULT/1\nnonce=");
    for(size_t i=0;i<32;i++)*end++=(char)info->nonce[i];
    text(&end,"\nuefi_revision=");hex(&end,info->uefi_revision,8);
    text(&end,"\nfirmware_revision=");hex(&end,info->firmware_revision,8);
    text(&end,"\nblock_size=");hex(&end,info->block_size,8);
    text(&end,"\nlast_block=");hex(&end,info->last_block,16);
    text(&end,"\npayload=native\n");
    return labkvm_result_write(p,"RESULT.TXT",data,(size_t)(end-data));
}
lk_status LK_EFIAPI efi_main(lk_handle image,lk_system_table *st)
{
    return labkvm_payload_run(image,st,probe,NULL);
}
