// Exercise the pre-14.4 path even on newer development machines.
#include <assert.h>
#include <sched.h>
#include <stdio.h>
#include <unistd.h>
#define BS_TEST_LEGACY_WAIT
#include "../pkg/apple/wait.c"

static uint32_t words[2];

static void *worker(void *address) {
    assert(bs_sync_wait_on_address(address, 0, 4, 0) == 0);
    return NULL;
}

static void expect_waiters(void *address, unsigned count) {
    for (;;) {
        unsigned active = 0;
        pthread_mutex_lock(&lock);
        for (struct waiter *w = waiting; w; w = w->next)
            if (w->address == address && !w->signaled) active++;
        pthread_mutex_unlock(&lock);
        if (active == count) return;
        sched_yield();
    }
}

int main(void) {
    alarm(10);
    assert(bs_sync_wait_on_address(words, 1, 4, 0) == 0);
    assert(bs_sync_wait_on_address_with_timeout((uintptr_t)words, 0, 4, 0,
                                               OS_CLOCK_MACH_ABSOLUTE_TIME, 1000000) == -1);
    assert(errno == ETIMEDOUT);
    assert(bs_sync_wake_by_address_any(words, 4, 0) == -1 && errno == ENOENT);
    for (int round = 0; round < 100; ++round) {
        pthread_t threads[4];
        for (int i = 0; i < 4; ++i)
            assert(!pthread_create(&threads[i], NULL, worker, &words[i == 3]));
        expect_waiters(&words[0], 3);
        expect_waiters(&words[1], 1);
        assert(!bs_sync_wake_by_address_any(words, 4, 0));
        expect_waiters(&words[0], 2);
        assert(!bs_sync_wake_by_address_all(words, 4, 0));
        assert(!bs_sync_wake_by_address_any(&words[1], 4, 0));
        for (int i = 0; i < 4; ++i) assert(!pthread_join(threads[i], NULL));
        assert(!waiting);
    }
    puts("Legacy waits: compare, timeout, wake one/all and address separation passed");
}
