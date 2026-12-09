// SPDX-License-Identifier: Apache-2.0
// Absolute CLOCK_BOOTTIME audio-start deadline (init-selinux.md §3.1).

#include <android-base/properties.h>
#include <fcntl.h>
#include <time.h>
#include <unistd.h>

#include <cerrno>
#include <cstring>
#include <string>

namespace {

constexpr time_t kAudioDeadlineSeconds = 30;
constexpr char kAudioDeadlineProperty[] = "vendor.fyt.deadline.audio";

void Log(const std::string& message) {
    const int fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    const std::string line = "fyt-deadline: " + message + "\n";
    if (fd >= 0) {
        (void)write(fd, line.data(), line.size());
        (void)close(fd);
    } else {
        (void)write(STDERR_FILENO, line.data(), line.size());
    }
}

bool SleepUntilAudioDeadline() {
    struct timespec deadline = {};
    deadline.tv_sec = kAudioDeadlineSeconds;
    int result;
    do {
        result = clock_nanosleep(CLOCK_BOOTTIME, TIMER_ABSTIME, &deadline, nullptr);
    } while (result == EINTR);
    if (result != 0) {
        Log("clock_nanosleep failed: " + std::string(std::strerror(result)));
        return false;
    }
    return true;
}

}  // namespace

int main() {
    if (!SleepUntilAudioDeadline()) {
        Log("deadline sleep failed; publishing the fail-safe property immediately");
    }

    unsigned int attempts = 0;
    int retry_ms = 100;
    while (!android::base::SetProperty(kAudioDeadlineProperty, "1")) {
        ++attempts;
        if (attempts == 1U || retry_ms == 10000) {
            Log("failed to set " + std::string(kAudioDeadlineProperty) + "; retrying in " +
                std::to_string(retry_ms) + " ms");
        }
        struct timespec pause = {};
        pause.tv_sec = retry_ms / 1000;
        pause.tv_nsec = static_cast<long>(retry_ms % 1000) * 1000L * 1000L;
        struct timespec remainder = {};
        int result = nanosleep(&pause, &remainder);
        while (result < 0 && errno == EINTR) {
            pause = remainder;
            result = nanosleep(&pause, &remainder);
        }
        retry_ms = retry_ms < 5000 ? retry_ms * 2 : 10000;
    }
    Log("audio deadline reached at CLOCK_BOOTTIME 30 s");
    return 0;
}
