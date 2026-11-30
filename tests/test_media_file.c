#include "media_file.h"
#include <assert.h>
#include <string.h>

static FILE *image(unsigned char marker, unsigned size)
{
    FILE *s = tmpfile();
    assert(s);
    for (unsigned i = 0; i < size; i++)
        assert(fputc((unsigned char)(marker + i % 251), s) != EOF);
    assert(fflush(s) == 0);
    return s;
}

int main(void)
{
    media_file f;
    unsigned char b[512];
    media_file_init(&f, 4);
    assert(!media_file_read(&f, 4, 0, b, sizeof b));
    FILE *bad = image(0, 511);
    assert(!media_file_attach_ro(&f, bad, 5));
    assert(fclose(bad) == 0);
    FILE *a = image(7, 1024);
    assert(media_file_attach_ro(&f, a, 5));
    assert(f.state.phase == MEDIA_RO && f.state.size == 1024);
    assert(!media_local_access(&f.state));
    assert(media_file_read(&f, 5, 510, b, sizeof b));
    for (unsigned i = 0; i < sizeof b; i++)
        assert(b[i] == (unsigned char)(7 + (510 + i) % 251));
    assert(!media_file_read(&f, 4, 0, b, 1));
    assert(!media_file_read(&f, 5, 1024, b, 1));
    assert(!media_file_read(&f, 5, UINT64_MAX, b, 1));
    assert(!media_file_read(&f, 5, 0, b, 0));
    assert(!media_begin_io(&f.state, 5, 0, 1, true));
    assert(!media_file_detach(&f, 4));
    assert(media_file_detach(&f, 5));
    assert(media_local_access(&f.state) && !f.stream);
    FILE *c = image(43, 1024);
    assert(!media_file_attach_ro(&f, c, 5));
    assert(media_file_attach_ro(&f, c, 6));
    assert(media_file_read(&f, 6, 0, b, 1) && b[0] == 43);
    media_fault(&f.state);
    assert(!media_file_read(&f, 6, 0, b, 1));
    assert(media_file_close_fault(&f));
    assert(!media_local_access(&f.state));
    FILE *d = image(0, 512);
    assert(!media_file_attach_ro(&f, d, 7));
    assert(fclose(d) == 0);
    puts("file media tests passed");
    return 0;
}
