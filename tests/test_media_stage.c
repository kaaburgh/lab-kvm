#define _POSIX_C_SOURCE 200809L
#include "media_stage.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* SHA256(512 zero bytes), independent known vector. */
static const uint8_t expected[32]={
    0x07,0x6a,0x27,0xc7,0x9e,0x5a,0xce,0x2a,0x3d,0x47,0xf9,0xdd,0x2e,0x83,0xe4,0xff,
    0x6e,0xa8,0x87,0x2b,0x3c,0x22,0x18,0xf6,0x6c,0x92,0xb8,0x9b,0x55,0xf3,0x65,0x60
};
int main(void)
{
    char dir[]="/tmp/labkvm-stage-XXXXXX";
    assert(mkdtemp(dir));
    media_stage s;uint8_t data[512]={0},hash[32];
    assert(media_stage_begin(&s,dir,1,512,expected));
    assert(!media_stage_open_output(&s));
    assert(media_stage_append(&s,data,17));
    assert(media_stage_append(&s,data+17,495));
    assert(!media_stage_append(&s,data,1));
    assert(media_stage_finish(&s));
    assert(media_sha256_file(s.input_path,512,hash)&&!memcmp(hash,expected,32));
    FILE *out=media_stage_open_output(&s);assert(out);
    assert(!media_stage_open_output(&s));
    assert(fputc(42,out)!=EOF&&fclose(out)==0);
    assert(media_sha256_file(s.input_path,512,hash)&&!memcmp(hash,expected,32));
    assert(media_sha256_file(s.output_path,512,hash)&&memcmp(hash,expected,32));
    assert(!media_stage_begin(&s,dir,1,512,expected)); // no overwrite
    unlink(s.input_path);unlink(s.output_path);
    assert(media_stage_begin(&s,dir,2,512,expected));
    assert(media_stage_append(&s,data,511));
    assert(!media_stage_finish(&s)&&!media_stage_open_output(&s));
    assert(!media_stage_begin(&s,dir,2,512,expected));
    unlink(s.input_path);unlink(s.output_path);
    assert(media_stage_begin(&s,dir,3,512,expected));
    data[0]=1;
    assert(media_stage_append(&s,data,512));
    assert(!media_stage_finish(&s)&&!media_stage_open_output(&s));
    unlink(s.input_path);unlink(s.output_path);
    assert(rmdir(dir)==0);
    return 0;
}
