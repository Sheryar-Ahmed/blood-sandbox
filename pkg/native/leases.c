#ifdef __linux__
#define _GNU_SOURCE
#endif
// Per-user local transport. No root service, shared database or recorded PIDs.
#include "stream.h"
#include <dirent.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#ifdef __APPLE__
#include <mach-o/dyld.h>
#else
#include <sys/syscall.h>
#endif

static int listener = -1, peer = -1, guard = -1;
static char directory[64];
static struct sockaddr_un address;
static int64_t expires, duration_ms;

void bs_report(const uint8_t *phase, size_t size) {
    const char *channel = getenv("BLOOD_SANDBOX_STATUS_FD");
    if (channel) {
        char *end;
        long fd = strtol(channel, &end, 10);
        struct stat st;
        if (!*end && fd >= 3 && fd <= INT_MAX && !fstat((int)fd, &st) && S_ISFIFO(st.st_mode))
            (void)write_all((int)fd, phase, size);
        return;
    }
    const char *enabled = getenv("BLOOD_SANDBOX_REPORT");
    if (enabled && !strcmp(enabled, "1") && peer >= 0 && peer != 3) (void)write_all(3, phase, size);
}

int bs_peer_fd(void) { return listener >= 0 ? peer : -1; }

static int64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int location(const uint8_t *name, size_t len) {
    if (len < 1 || len > 32) return -1;
    for (size_t i = 0; i < len; ++i) {
        uint8_t c = name[i];
        if (!(c >= 'a' && c <= 'z') && !(c >= '0' && c <= '9') && c != '-' && c != '_') return -1;
    }
    snprintf(directory, sizeof(directory), "/tmp/blood-sandbox-%u", (unsigned)getuid());
    struct stat mode;
    if (mkdir(directory, 0700) && errno != EEXIST) return -1;
    if (lstat(directory, &mode) || !S_ISDIR(mode.st_mode) || mode.st_uid != getuid() ||
        (mode.st_mode & 0777) != 0700) return -1;
    address.sun_family = AF_UNIX;
#ifdef __APPLE__
    address.sun_len = sizeof(address);
#endif
    int n = snprintf(address.sun_path, sizeof(address.sun_path), "%s/%.*s", directory, (int)len, name);
    return n < 0 || (size_t)n >= sizeof(address.sun_path) ? -1 : 0;
}

static int lock_registry(void) {
    char path[96];
    snprintf(path, sizeof(path), "%s/.guard", directory);
    guard = open(path, O_RDWR | O_CLOEXEC | O_CREAT | O_NOFOLLOW, 0600);
    if (guard < 0 || flock(guard, LOCK_EX)) return -1;
    return 0;
}

static void unlock_registry(void) {
    close(guard);
    guard = -1;
}

static int same_user(int fd) {
#ifdef __linux__
    struct ucred peer;
    socklen_t size = sizeof(peer);
    return !getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) && peer.uid == getuid();
#else
    uid_t uid;
    gid_t gid;
    return getpeereid(fd, &uid, &gid) == 0 && uid == getuid();
#endif
}

static int set_timeout(int fd, int ms) {
    struct timeval t = { ms / 1000, (ms % 1000) * 1000 };
    return setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t)) ||
           setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &t, sizeof(t));
}

// Return -2 only for an absent server. Never delete a resource on arbitrary errors.
static int dial(void) {
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (set_timeout(fd, 1000)) { close(fd); return -1; }
    if (connect(fd, (void *)&address, sizeof(address))) {
        int reason = errno;
        close(fd);
        return reason == ENOENT || reason == ECONNREFUSED ? -2 : -1;
    }
    if (!same_user(fd) || set_timeout(fd, 22500)) { close(fd); return -1; }
    return fd;
}

static int reconcile(void) {
    struct stat st;
    if (lstat(address.sun_path, &st)) return errno == ENOENT ? 0 : -1;
    if (!S_ISSOCK(st.st_mode) || st.st_uid != getuid()) return -1;
    int fd = dial();
    if (fd == -2) return unlink(address.sun_path);
    if (fd < 0) return -1;
    close(fd);
    return 1;
}

static int scan(int list) {
    DIR *dir = opendir(directory);
    if (!dir) return -1;
    struct dirent *e;
    int count = 0;
    struct sockaddr_un saved = address;
    while ((e = readdir(dir))) {
        if (location((uint8_t *)e->d_name, strlen(e->d_name))) continue;
        int state = reconcile();
        if (state < 0) { count = -1; break; }
        if (state == 1) {
            ++count;
            if (list) puts(e->d_name);
        }
    }
    closedir(dir);
    address = saved;
    return count;
}

int bs_list(void) {
    if (location((const uint8_t *)"ls", 2) || lock_registry()) return -1;
    int result = scan(1);
    unlock_registry();
    return result < 0 ? -1 : 0;
}

int bs_bind(const uint8_t *name, size_t n, int seconds, int capacity) {
    if (!same_user(3) || location(name, n) || lock_registry()) return -1;
    int live = scan(0);
    if (live < 0 || live >= capacity || reconcile() != 0) { unlock_registry(); return -1; }
    listener = socket(AF_UNIX, SOCK_STREAM, 0);
    umask(077);
    int result = -1;
    if (listener >= 0 && !bind(listener, (void *)&address, sizeof(address))) {
        if (!listen(listener, 8)) result = 0;
        else unlink(address.sun_path);
    }
    unlock_registry();
    duration_ms = 1000LL * seconds;
    return result;
}

int bs_ready(void) {
    // Host boot has its own deadline; the full lease belongs to the client.
    expires = now_ms() + duration_ms;
    int status = write_all(3, (const uint8_t *)"1", 1);
    close(3);
    return status;
}

int bs_remaining(void) {
    int64_t left = expires - now_ms();
    return left > 0 ? (int)left : 0;
}

int bs_accept_client(void) {
    struct pollfd p = { .fd = listener, .events = POLLIN };
    while (bs_remaining() > 0) {
        if (poll(&p, 1, bs_remaining()) <= 0) return -1;
        peer = accept(listener, NULL, NULL);
        if (peer < 0) return -1;
        int left = bs_remaining();
        if (left && same_user(peer) && !set_timeout(peer, left < 1500 ? left : 1500)) return 0;
        close(peer);
        peer = -1;
    }
    return -1;
}

// A queued destroy can lose its acknowledgement when the current client
// disconnects. After listener close, verify removal without redialing a new lease.
int bs_absent(void) {
    struct stat st;
    return lstat(address.sun_path, &st) && errno == ENOENT;
}

int bs_connect(const uint8_t *name, size_t n) {
    signal(SIGPIPE, SIG_IGN);
    if (location(name, n)) return -1;
    peer = dial();
    return peer < 0 ? peer : 0;
}

int bs_peer_read(uint8_t *data, size_t len) { return read_all(peer, data, len); }
int bs_peer_write(const uint8_t *data, size_t len) { return write_all(peer, data, len); }
void bs_close_peer(void) {
    if (peer >= 0) close(peer);
    peer = -1;
}

int bs_unbind(void) {
    if (listener < 0 || lock_registry()) return -1;
    int ret = unlink(address.sun_path);
    close(listener);
    listener = -1;
    unlock_registry();
    return ret;
}

// Spawn only this binary; use an inherited ready channel, not a guessed PID.
int bs_launch(const uint8_t *name, size_t n, int seconds, const uint8_t *langs, size_t len, int browser) {
    char file[PATH_MAX], id[33] = {0}, ttl[16];
    if (location(name, n)) return -1;
#ifdef __linux__
    strcpy(file, "/proc/self/exe");
#else
    uint32_t size = sizeof(file);
    if (_NSGetExecutablePath(file, &size)) return -1;
#endif
    memcpy(id, name, n);
    snprintf(ttl, sizeof(ttl), "%ds", seconds);
    char list[97] = {0};
    if (len == 0 || len >= sizeof(list)) return -1;
    memcpy(list, langs, len);
    char *args[] = { file, "__lease", id, ttl, "--languages", list, browser ? "--browser" : NULL, NULL };
    char *env[] = { "PATH=/usr/bin:/bin", NULL };
    int pair[2];
    if (socketpair(AF_UNIX, SOCK_STREAM, 0, pair)) return -1;
    pid_t pid;
#ifdef __linux__
    pid = fork();
    if (pid == 0) {
        if (setsid() < 0 || dup2(pair[1], 3) < 0 || syscall(SYS_close_range, 4, ~0U, 0)) _exit(126);
        int nullfd = open("/dev/null", O_RDWR | O_CLOEXEC);
        for (int i = 0; i < 3; i++) if (dup2(nullfd, i) < 0) _exit(126);
        execve(file, args, env);
        _exit(126);
    }
    int status = pid < 0 ? -1 : 0;
#else
    posix_spawn_file_actions_t fa;
    posix_spawnattr_t attr;
    if (posix_spawn_file_actions_init(&fa) || posix_spawnattr_init(&attr) ||
        posix_spawnattr_setflags(&attr, POSIX_SPAWN_CLOEXEC_DEFAULT | POSIX_SPAWN_SETSID) ||
        posix_spawn_file_actions_adddup2(&fa, pair[1], 3) ||
        posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0) ||
        posix_spawn_file_actions_addopen(&fa, 1, "/dev/null", O_WRONLY, 0) ||
        posix_spawn_file_actions_addopen(&fa, 2, "/dev/null", O_WRONLY, 0)) return -1;
    int status = posix_spawn(&pid, file, &fa, &attr, args, env);
    posix_spawn_file_actions_destroy(&fa);
    posix_spawnattr_destroy(&attr);
#endif
    close(pair[1]);
    uint8_t ready = 0;
    if (!status && (set_timeout(pair[0], 22000) || read_all(pair[0], &ready, 1) || ready != '1')) {
        kill(pid, SIGTERM);
        waitpid(pid, NULL, 0);
        status = -1;
    }
    close(pair[0]);
    return status;
}
