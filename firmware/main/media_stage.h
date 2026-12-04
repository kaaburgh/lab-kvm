#ifndef LABKVM_MEDIA_STAGE_H
#define LABKVM_MEDIA_STAGE_H
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#define LABKVM_IMAGE_BYTES (64U*1024U*1024U) /* maximum; legacy RO image size */
static inline bool media_image_size_supported(uint32_t n)
{
    return n==4U*1024U*1024U||n==8U*1024U*1024U||n==16U*1024U*1024U||
           n==32U*1024U*1024U||n==LABKVM_IMAGE_BYTES;
}
#define LABKVM_MAX_FILE_GENERATION 0x0fffffffu
#define LABKVM_STAGE_PATH_BYTES 128

/* Local-only streaming preparation. Caller excludes all other access to
 * these files and the USB owner until successful publication. Never re-use
 * a generation or remove an ambiguous partially written file automatically. */
typedef struct {
    FILE *input,*output;
    char input_path[LABKVM_STAGE_PATH_BYTES],output_path[LABKVM_STAGE_PATH_BYTES];
    uint32_t generation,size,written;
    uint64_t write_us;
    uint8_t expected[32];
    bool complete,failed,consumed,write_logged;
} media_stage;

bool media_stage_paths(const char *dir,uint32_t generation,char input[LABKVM_STAGE_PATH_BYTES],
                        char output[LABKVM_STAGE_PATH_BYTES]);
bool media_stage_begin(media_stage *s,const char *dir,uint32_t generation,
                        uint32_t size,const uint8_t expected[32]);
bool media_stage_append(media_stage *s,const void *bytes,uint32_t size);
bool media_stage_finish(media_stage *s);
void media_stage_abort(media_stage *s);
FILE *media_stage_open_output(media_stage *s);
bool media_sha256_file(const char *path,uint32_t size,uint8_t digest[32]);
#endif
