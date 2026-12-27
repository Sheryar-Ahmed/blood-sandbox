#pragma once
#include <fcntl.h>
#include <poll.h>
#include <sys/socket.h>
#include <time.h>
#include "stream.h"

// Disposable CLI only. Host-to-guest blocks: big-endian uint16 length and
// bytes, zero for EOF. The reverse direction remains ordinary wire frames.
static int input_seconds, input_timeout, input_limit_mib;

int bs_input(int seconds, int limit_mib) {
    input_seconds = seconds;
    input_limit_mib = limit_mib;
    return isatty(STDIN_FILENO);
}

static int64_t input_clock(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static int input_read(int channel_fd, uint8_t *out, size_t count) {
    static int64_t until;
    static uint8_t block[4098];
    static size_t offset, length, total;
    static int eof;
    if (!until) {
        // After the initial command this disposable channel is duplex. A
        // writable socket need not fit a whole input block, and a blocking
        // send can prevent both draining guest output and checking the clock.
        int flags = fcntl(channel_fd, F_GETFL);
        if (flags < 0 || fcntl(channel_fd, F_SETFL, flags | O_NONBLOCK) < 0) return -1;
        until = input_clock() + input_seconds * 1000;
    }
    while (count) {
        struct pollfd fds[] = {
            {channel_fd, POLLIN | (length ? POLLOUT : 0), 0},
            {eof || length ? -1 : STDIN_FILENO, POLLIN, 0}
        };
        int64_t left = until - input_clock();
        int ready = left > 0 ? poll(fds, 2, (int)left) : 0;
        if (ready < 0 && errno == EINTR) continue;
        if (!ready) input_timeout = 1;
        if (ready <= 0) return -1;
        if (fds[0].revents & (POLLIN | POLLHUP | POLLERR | POLLNVAL)) {
            ssize_t n = read(channel_fd, out, count);
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (n <= 0) return -1;
            out += n;
            count -= n;
        }
        if (fds[1].revents) {
            ssize_t n = read(STDIN_FILENO, block + 2, sizeof(block) - 2);
            if (n < 0) return -1;
            total += n;
            if (total > (size_t)input_limit_mib * 1048576) {
                fprintf(stderr, "sandbox: stdin exceeds %d MiB\n", input_limit_mib);
                return -1;
            }
            eof = n == 0;
            block[0] = n >> 8;
            block[1] = n & 255;
            offset = 0;
            length = n + 2;
        }
        if (fds[0].revents & POLLOUT) {
            ssize_t n = send(channel_fd, block + offset, length, MSG_DONTWAIT);
            if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
            if (n <= 0) return -1;
            offset += n;
            length -= n;
        }
    }
    return 0;
}
