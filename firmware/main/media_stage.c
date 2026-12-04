#define _POSIX_C_SOURCE 200809L
#include "event_log.h"
#include "media_stage.h"
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>
#include <string.h>
#include <inttypes.h>
#include <stdlib.h>
#ifdef ESP_PLATFORM
#include "mbedtls/sha256.h"
#else
#include <openssl/evp.h>
#endif

bool media_stage_paths(const char *dir,uint32_t generation,char input[LABKVM_STAGE_PATH_BYTES],
                        char output[LABKVM_STAGE_PATH_BYTES])
{
    if(!dir||!generation||generation>LABKVM_MAX_FILE_GENERATION)return false;
    int a=snprintf(input,LABKVM_STAGE_PATH_BYTES,"%s/I%07" PRIx32 ".IMG",dir,generation);
    int b=snprintf(output,LABKVM_STAGE_PATH_BYTES,"%s/O%07" PRIx32 ".IMG",dir,generation);
    return a>0&&b>0&&a<LABKVM_STAGE_PATH_BYTES&&b<LABKVM_STAGE_PATH_BYTES;
}

static FILE *new_file(const char *path)
{
    int fd=open(path,O_WRONLY|O_CREAT|O_EXCL,0600);
    if(fd<0)return NULL;
    FILE *f=fdopen(fd,"wb");
    if(!f)close(fd);
    return f;
}

static void report_write(media_stage *s)
{
    if(!s->write_logged){
        s->write_logged=true;
        event_log_emit("stage.write-us",s->generation,s->write_us>INT32_MAX?INT32_MAX:(int32_t)s->write_us);
    }
}

void media_stage_abort(media_stage *s)
{
    report_write(s);
    if(s->input)fclose(s->input);
    if(s->output)fclose(s->output);
    s->input=s->output=NULL;s->failed=true;s->complete=false;
}

bool media_stage_begin(media_stage *s,const char *dir,uint32_t generation,
                        uint32_t size,const uint8_t expected[32])
{
    *s=(media_stage){0}; // caller supplies a new, inactive object
    if(!expected||!size||size>LABKVM_IMAGE_BYTES||size%512||
       !media_stage_paths(dir,generation,s->input_path,s->output_path))return false;
    s->generation=generation;s->size=size;
    memcpy(s->expected,expected,32);
    s->input=new_file(s->input_path);
    if(!s->input){media_stage_abort(s);return false;}
    s->output=new_file(s->output_path);
    if(!s->output){media_stage_abort(s);return false;}
    return true;
}

bool media_stage_append(media_stage *s,const void *bytes,uint32_t size)
{
    if(!s->input||!s->output||s->failed||!bytes||!size||
       size>s->size-s->written)return false;
    uint64_t start=event_log_now();
    bool ok=fwrite(bytes,1,size,s->input)==size&&fwrite(bytes,1,size,s->output)==size;
    s->write_us+=event_log_now()-start;
    if(!ok){
        media_stage_abort(s);return false;
    }
    s->written+=size;return true;
}

static bool sync_close(FILE **f,uint64_t *fsync_us)
{
    if(!*f)return false;
    bool ok=fflush(*f)==0;
    if(ok){
        uint64_t start=event_log_now();
        ok=fsync(fileno(*f))==0;
        *fsync_us+=event_log_now()-start;
    }
    if(fclose(*f)!=0)ok=false;
    *f=NULL;return ok;
}

bool media_sha256_file(const char *path,uint32_t size,uint8_t digest[32])
{
    FILE *f=fopen(path,"rb");
    if(!f)return false;
    uint8_t *buf=malloc(4096);
    if(!buf){fclose(f);return false;}
#ifdef ESP_PLATFORM
    mbedtls_sha256_context ctx;
    mbedtls_sha256_init(&ctx);
    bool ok=mbedtls_sha256_starts(&ctx,0)==0;
#else
    EVP_MD_CTX *ctx=EVP_MD_CTX_new();
    bool ok=ctx&&EVP_DigestInit_ex(ctx,EVP_sha256(),NULL)==1;
#endif
    uint32_t total=0;
    while(ok&&total<size){
        uint32_t n=size-total;if(n>4096)n=4096;
        if(fread(buf,1,n,f)!=n){ok=false;break;}
#ifdef ESP_PLATFORM
        ok=mbedtls_sha256_update(&ctx,buf,n)==0;
#else
        ok=EVP_DigestUpdate(ctx,buf,n)==1;
#endif
        total+=n;
    }
    if(ok&&(fgetc(f)!=EOF||ferror(f)))ok=false;
#ifdef ESP_PLATFORM
    if(ok)ok=mbedtls_sha256_finish(&ctx,digest)==0;
    mbedtls_sha256_free(&ctx);
#else
    unsigned n=0;if(ok)ok=EVP_DigestFinal_ex(ctx,digest,&n)==1&&n==32;
    EVP_MD_CTX_free(ctx);
#endif
    free(buf);
    if(fclose(f)!=0)ok=false;
    return ok;
}

bool media_stage_finish(media_stage *s)
{
    if(!s->input||!s->output||s->failed||s->written!=s->size){
        media_stage_abort(s);return false;
    }
    report_write(s);
    uint64_t start=event_log_now(),fsync_us=0;
    bool a=sync_close(&s->input,&fsync_us),b=sync_close(&s->output,&fsync_us);
    event_log_emit("stage.fsync-us",s->generation,fsync_us>INT32_MAX?INT32_MAX:(int32_t)fsync_us);
    event_log_emit("stage.sync-close-us",s->generation,event_log_elapsed(start));
    uint8_t x[32],y[32];
    start=event_log_now();
    bool ok=a&&b&&media_sha256_file(s->input_path,s->size,x)&&
       media_sha256_file(s->output_path,s->size,y)&&
       !memcmp(x,s->expected,32)&&!memcmp(y,s->expected,32);
    event_log_emit("stage.verify-us",s->generation,event_log_elapsed(start));
    if(!ok){
        media_stage_abort(s);return false;
    }
    s->complete=true;return true;
}

FILE *media_stage_open_output(media_stage *s)
{
    if(!s->complete||s->failed||s->consumed||s->input||s->output)return NULL;
    s->consumed=true;
    FILE *f=fopen(s->output_path,"r+b");
    if(!f)return NULL;
    struct stat st;
    if(fstat(fileno(f),&st)||!S_ISREG(st.st_mode)||st.st_size!=s->size){
        fclose(f);return NULL;
    }
    return f;
}
