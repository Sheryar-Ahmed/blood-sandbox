// Blood 0.0.23 parks threads on process-private, aligned 32-bit words.
// Keep Apple's fast path where available. Older macOS has dispatch semaphores
// with the same monotonic timeout clock but no public address-wait API.
#include <dispatch/dispatch.h>
#include <errno.h>
#include <os/os_sync_wait_on_address.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>

struct waiter {
    void *address;
    dispatch_semaphore_t ready;
    struct waiter *next;
    bool signaled;
};

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct waiter *waiting;

static int fail(int code) {
    errno = code;
    return -1;
}

static bool supported(void *address, size_t size, uint32_t flags) {
    return address && size == 4 && (uintptr_t)address % 4 == 0 && !flags;
}

static int park(void *address, uint64_t expected, size_t size, uint32_t flags,
                dispatch_time_t deadline) {
    if (!supported(address, size, flags)) return fail(EINVAL);
    // Compare and register under the same lock as wake. A wake between
    // unlocking and blocking is retained by this waiter's own semaphore.
    pthread_mutex_lock(&lock);
    if (__atomic_load_n((uint32_t *)address, __ATOMIC_RELAXED) != (uint32_t)expected) {
        pthread_mutex_unlock(&lock);
        return 0;
    }
    struct waiter item = {address, dispatch_semaphore_create(0), waiting, false};
    waiting = &item;
    pthread_mutex_unlock(&lock);

    dispatch_semaphore_wait(item.ready, deadline);
    pthread_mutex_lock(&lock);
    struct waiter **link = &waiting;
    while (*link != &item) link = &(*link)->next;
    *link = item.next;
    // A concurrent wake wins if it claimed this waiter before removal.
    pthread_mutex_unlock(&lock);
    dispatch_release(item.ready);
    return item.signaled ? 0 : fail(ETIMEDOUT);
}

static int wake(void *address, size_t size, uint32_t flags, bool all) {
    if (!supported(address, size, flags)) return fail(EINVAL);
    bool found = false;
    pthread_mutex_lock(&lock);
    for (struct waiter *w = waiting; w; w = w->next) {
        if (w->address != address || w->signaled) continue;
        found = w->signaled = true;
        dispatch_semaphore_signal(w->ready);
        if (!all) break;
    }
    pthread_mutex_unlock(&lock);
    return found ? 0 : fail(ENOENT);
}

int bs_sync_wait_on_address(void *address, uint64_t value, size_t size, uint32_t flags) {
#ifndef BS_TEST_LEGACY_WAIT
    if (__builtin_available(macOS 14.4, *))
        return os_sync_wait_on_address(address, value, size, flags);
#endif
    return park(address, value, size, flags, DISPATCH_TIME_FOREVER);
}

int bs_sync_wait_on_address_with_timeout(uintptr_t raw, uint64_t value, size_t size,
                                         uint32_t flags, uint32_t clock_id, uint64_t ns) {
    void *address = (void *)raw;
#ifndef BS_TEST_LEGACY_WAIT
    if (__builtin_available(macOS 14.4, *))
        return os_sync_wait_on_address_with_timeout(address, value, size, flags, clock_id, ns);
#endif
    if (clock_id != OS_CLOCK_MACH_ABSOLUTE_TIME || !ns) return fail(EINVAL);
    return park(address, value, size, flags,
                dispatch_time(DISPATCH_TIME_NOW, ns > INT64_MAX ? INT64_MAX : (int64_t)ns));
}

int bs_sync_wake_by_address_any(void *address, size_t size, uint32_t flags) {
#ifndef BS_TEST_LEGACY_WAIT
    if (__builtin_available(macOS 14.4, *))
        return os_sync_wake_by_address_any(address, size, flags);
#endif
    return wake(address, size, flags, false);
}

int bs_sync_wake_by_address_all(void *address, size_t size, uint32_t flags) {
#ifndef BS_TEST_LEGACY_WAIT
    if (__builtin_available(macOS 14.4, *))
        return os_sync_wake_by_address_all(address, size, flags);
#endif
    return wake(address, size, flags, true);
}
