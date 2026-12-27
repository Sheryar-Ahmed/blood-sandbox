#define _GNU_SOURCE
#include "../native/stream.h"
#include "../native/packs.h"
#include "../native/input.h"
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>

// No launcher command, image path, identity or control API is supplied by guest input.
#define ROOT "/opt/blood-sandbox/"
static pid_t helper = -1;
static int lease = -1, channel = -1, timed_out;
static int64_t deadline;
extern int bs_peer_fd(void);

static int64_t millis(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

int bs_configure(int bits) { return select_packs(ROOT, bits); }

int bs_capacity(void) {
    int full = selected(1);
    long cpus = sysconf(_SC_NPROCESSORS_ONLN);
    long ram = sysconf(_SC_PHYS_PAGES) * sysconf(_SC_PAGESIZE) / 1048576;
    long slots = ram / (full ? 4096 : 768);
    return cpus < slots ? (int)cpus : (int)slots;
}

int bs_doctor(void) {
    if (access("/dev/kvm", R_OK | W_OK) || access("/sys/fs/cgroup/cgroup.controllers", R_OK) ||
        access(ROOT "firecracker", X_OK) || access(ROOT "jailer", X_OK) ||
        access(ROOT "Image", R_OK) || access(ROOT "initramfs.gz", R_OK) || bs_capacity() < 1) {
        fprintf(stderr, "check /dev/kvm access, cgroup v2 and installed Firecracker assets\n");
        return -1;
    }
    puts("linux/x86_64: Firecracker + jailer; network=none; boot not tested");
    return 0;
}

static int receive_channel(int server) {
    struct pollfd event = {.fd = server, .events = POLLIN};
    int64_t until = millis() + 20000;
    while (millis() < until) {
        int n = poll(&event, 1, 100);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) return -1;
        if (!n) {
            if (waitpid(helper, NULL, WNOHANG) == helper) { helper = -1; return -1; }
            continue;
        }
        int conn = accept4(server, NULL, NULL, SOCK_CLOEXEC);
        if (conn < 0) return -1;
        struct ucred who;
        socklen_t size = sizeof(who);
        if (getsockopt(conn, SOL_SOCKET, SO_PEERCRED, &who, &size) || who.uid != 0) {
            close(conn);
            continue;
        }
        char buf[1], ancillary[CMSG_SPACE(sizeof(int))];
        struct iovec vec = {buf, sizeof(buf)};
        struct msghdr msg = {.msg_iov = &vec, .msg_iovlen = 1,
                              .msg_control = ancillary, .msg_controllen = sizeof(ancillary)};
        struct timeval t = {2, 0};
        setsockopt(conn, SOL_SOCKET, SO_RCVTIMEO, &t, sizeof(t));
        ssize_t got = recvmsg(conn, &msg, MSG_CMSG_CLOEXEC);
        close(conn);
        if (got != 1 || (msg.msg_flags & MSG_CTRUNC)) return -1;
        struct cmsghdr *c = CMSG_FIRSTHDR(&msg);
        if (!c || c->cmsg_level != SOL_SOCKET || c->cmsg_type != SCM_RIGHTS ||
            c->cmsg_len != CMSG_LEN(sizeof(int))) return -1;
        memcpy(&channel, CMSG_DATA(c), sizeof(channel));
        return 0;
    }
    return -1;
}

int bs_boot(void) {
    signal(SIGPIPE, SIG_IGN);
    uint64_t id[2];
    if (getrandom(id, sizeof(id), 0) != sizeof(id)) return -1;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    int n = snprintf(addr.sun_path + 1, sizeof(addr.sun_path) - 1, "bs-%016lx%016lx", id[0], id[1]);
    int server = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    int lifecycle[2];
    if (server < 0) return -1;
    if (bind(server, (void *)&addr, sizeof(sa_family_t) + 1 + n) || listen(server, 1) || pipe2(lifecycle, O_CLOEXEC)) {
        close(server);
        return -1;
    }
    helper = fork();
    if (!helper) {
        if (dup2(lifecycle[0], 0) < 0 || syscall(SYS_close_range, 3, ~0U, 0)) _exit(126);
        char *env[] = {"PATH=/usr/bin:/bin", NULL};
        char mask[3];
        snprintf(mask, sizeof(mask), "%d", selection);
        char *args[] = {"sudo", "-n", "--", "/usr/bin/python3", "-IS", ROOT "launch.py", addr.sun_path + 1, mask, NULL};
        execve("/usr/bin/sudo", args, env);
        _exit(126);
    }
    close(lifecycle[0]);
    lease = lifecycle[1];
    int result = helper > 0 ? receive_channel(server) : -1;
    close(server);
    return result;
}

void bs_deadline(int ms) { deadline = millis() + ms; timed_out = 0; }
int bs_expired(void) { return timed_out || input_timeout; }
int bs_output(int fd, const uint8_t *p, size_t n) { return write_all(fd, p, n); }
int bs_write(const uint8_t *p, size_t n) { return write_all(channel, p, n); }

int bs_read(uint8_t *p, size_t n) {
    if (input_seconds) return input_read(channel, p, n);
    struct pollfd fds[] = {{channel, POLLIN, 0}, {bs_peer_fd(), POLLIN, 0}};
    while (n) {
        int64_t left = deadline - millis();
        int ready = left > 0 ? poll(fds, 2, (int)left) : 0;
        if (!ready) { timed_out = 1; return -1; }
        if (ready < 0 && errno == EINTR) continue;
        if (ready < 0 || fds[1].revents) return -1;
        ssize_t size = read(channel, p, n);
        if (size <= 0) return -1;
        p += size;
        n -= size;
    }
    return 0;
}

int bs_stop(void) {
    if (channel >= 0) close(channel);
    if (lease >= 0) close(lease);
    if (helper <= 0) return 0;
    int status;
    while (waitpid(helper, &status, 0) < 0) if (errno != EINTR) return -1;
    return WIFEXITED(status) && WEXITSTATUS(status) == 0 ? 0 : -1;
}
