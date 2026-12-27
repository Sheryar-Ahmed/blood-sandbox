// Keep the host adapter inside the signed CLI, including relocated and
// offline builds. Never resolve modules or executables from the caller's cwd.
#include <stdint.h>
#include <unistd.h>

static char program[] =
#include "adapter.inc"
;

int bs_adapter(const uint8_t *data, size_t len) {
    char *args[86] = {"/usr/bin/python3", "-IS", "-c", program};
    size_t next = 4;
    if (!len || data[len - 1]) return -1;
    for (size_t i = 0; i < len; ++i) {
        if (i && data[i - 1]) continue;
        if (next >= 85) return -1;
        args[next++] = (char *)data + i;
    }
    char *env[] = {"PATH=/usr/bin:/bin", "LC_CTYPE=UTF-8", NULL};
    return execve(args[0], args, env);
}
