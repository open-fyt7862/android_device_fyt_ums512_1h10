// SPDX-License-Identifier: Apache-2.0
// Bounded kernel-module loader for Android init (init-selinux.md §3.1).

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace {

#ifndef FYT_MODULE_DIR
#define FYT_MODULE_DIR "/vendor/lib/modules"
#endif
#ifndef FYT_MODPROBE_PATH
#define FYT_MODPROBE_PATH "/vendor/bin/modprobe"
#endif
#ifndef FYT_PROC_MODULES_PATH
#define FYT_PROC_MODULES_PATH "/proc/modules"
#endif
#ifndef FYT_SYS_MODULE_PATH
#define FYT_SYS_MODULE_PATH "/sys/module"
#endif
#ifndef FYT_KMSG_PATH
#define FYT_KMSG_PATH "/dev/kmsg"
#endif

constexpr std::string_view kModuleDir = FYT_MODULE_DIR;
constexpr std::string_view kModprobe = FYT_MODPROBE_PATH;
constexpr std::string_view kProcModules = FYT_PROC_MODULES_PATH;
constexpr std::string_view kSysModule = FYT_SYS_MODULE_PATH;
constexpr std::string_view kKmsg = FYT_KMSG_PATH;
constexpr int kMinimumDeadlineSeconds = 1;
constexpr int kMaximumDeadlineSeconds = 300;
constexpr std::size_t kMaximumModules = 1024;
constexpr std::size_t kMaximumModuleNameLength = 255;

void Log(const std::string& message) {
    const int fd = open(kKmsg.data(), O_WRONLY | O_CLOEXEC | O_APPEND);
    const std::string line = "fyt-modload: " + message + "\n";
    if (fd >= 0) {
        (void)write(fd, line.data(), line.size());
        (void)close(fd);
    } else {
        (void)write(STDERR_FILENO, line.data(), line.size());
    }
}

bool IsSafeModuleName(std::string_view value) {
    if (value.empty() || value.front() == '-') {
        return false;
    }
    for (const char ch : value) {
        const bool alpha_numeric = (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
                                   (ch >= '0' && ch <= '9');
        if (!alpha_numeric && ch != '_' && ch != '-') {
            return false;
        }
    }
    return true;
}

bool IsAllowedListName(std::string_view value) {
    return value == "m0.list" || value == "m1.list" || value == "m2.list";
}

bool ParseDeadline(std::string_view text, int* value) {
    int parsed = 0;
    const auto result = std::from_chars(text.data(), text.data() + text.size(), parsed);
    if (result.ec != std::errc{} || result.ptr != text.data() + text.size() ||
        parsed < kMinimumDeadlineSeconds || parsed > kMaximumDeadlineSeconds) {
        return false;
    }
    *value = parsed;
    return true;
}

bool ReadModuleNames(const std::string& list_name, std::vector<std::string>* modules) {
    const std::string path = std::string(kModuleDir) + "/" + list_name;
    std::ifstream input(path);
    if (!input) {
        Log("cannot open " + path + ": " + std::strerror(errno));
        return false;
    }

    std::string line;
    while (std::getline(input, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (line.empty()) {
            continue;
        }
        if (line.size() > kMaximumModuleNameLength || !IsSafeModuleName(line)) {
            Log("invalid module name in " + list_name);
            return false;
        }
        if (modules->size() == kMaximumModules) {
            Log("too many modules in " + list_name);
            return false;
        }
        modules->push_back(line);
    }
    if (input.bad()) {
        Log("read failed for " + path);
        return false;
    }
    if (modules->empty()) {
        Log("no modules in " + list_name);
        return false;
    }
    return true;
}

int OpenPidFd(pid_t pid) {
#if defined(SYS_pidfd_open)
    return static_cast<int>(syscall(SYS_pidfd_open, pid, 0U));
#else
    (void)pid;
    errno = ENOSYS;
    return -1;
#endif
}

pid_t StartModprobe(const std::vector<std::string>& modules) {
    const pid_t pid = fork();
    if (pid != 0) {
        return pid;
    }

    std::vector<char*> argv;
    argv.reserve(modules.size() + 5U);
    argv.push_back(const_cast<char*>(kModprobe.data()));
    argv.push_back(const_cast<char*>("-a"));
    argv.push_back(const_cast<char*>("-d"));
    argv.push_back(const_cast<char*>(kModuleDir.data()));
    for (const std::string& module : modules) {
        argv.push_back(const_cast<char*>(module.c_str()));
    }
    argv.push_back(nullptr);

    execv(kModprobe.data(), argv.data());
    const int saved_errno = errno;
    char buffer[256];
    const int length = std::snprintf(buffer, sizeof(buffer),
                                     "fyt-modload: exec %s failed: %s\n", kModprobe.data(),
                                     std::strerror(saved_errno));
    if (length > 0) {
        const std::size_t count = static_cast<std::size_t>(length) < sizeof(buffer)
                                      ? static_cast<std::size_t>(length)
                                      : sizeof(buffer) - 1U;
        (void)write(STDERR_FILENO, buffer, count);
    }
    _exit(127);
}

enum class WaitOutcome {
    kCompleted,
    kTimedOut,
    kMonitorError,
};

int64_t BoottimeMilliseconds() {
    struct timespec now = {};
    if (clock_gettime(CLOCK_BOOTTIME, &now) != 0) {
        return -1;
    }
    return static_cast<int64_t>(now.tv_sec) * 1000 +
           static_cast<int64_t>(now.tv_nsec) / 1000000;
}

void LogChildStatus(const std::string& list_name, int status) {
    if (WIFEXITED(status)) {
        Log(list_name + " modprobe exit " + std::to_string(WEXITSTATUS(status)));
    } else if (WIFSIGNALED(status)) {
        Log(list_name + " modprobe signal " + std::to_string(WTERMSIG(status)));
    } else {
        Log(list_name + " modprobe ended with unknown status");
    }
}

WaitOutcome WaitWithoutPidFd(pid_t child, int64_t deadline_ms, const std::string& list_name) {
    for (;;) {
        int status = 0;
        const pid_t waited = waitpid(child, &status, WNOHANG);
        if (waited == child) {
            LogChildStatus(list_name, status);
            return WaitOutcome::kCompleted;
        }
        if (waited < 0 && errno != EINTR) {
            Log(list_name + " waitpid fallback failed: " + std::strerror(errno));
            return WaitOutcome::kMonitorError;
        }
        const int64_t now_ms = BoottimeMilliseconds();
        if (now_ms < 0) {
            Log(list_name + " clock_gettime fallback failed: " + std::strerror(errno));
            return WaitOutcome::kMonitorError;
        }
        if (now_ms >= deadline_ms) {
            return WaitOutcome::kTimedOut;
        }
        struct timespec pause = {};
        pause.tv_nsec = 10 * 1000 * 1000;
        struct timespec requested = pause;
        struct timespec remainder = {};
        int sleep_result = nanosleep(&requested, &remainder);
        while (sleep_result < 0 && errno == EINTR) {
            requested = remainder;
            sleep_result = nanosleep(&requested, &remainder);
        }
        if (sleep_result < 0) {
            Log(list_name + " nanosleep fallback failed: " + std::strerror(errno));
            return WaitOutcome::kMonitorError;
        }
    }
}

WaitOutcome WaitBounded(pid_t child, int deadline_seconds, const std::string& list_name) {
    const int64_t start_ms = BoottimeMilliseconds();
    if (start_ms < 0) {
        Log(list_name + " clock_gettime failed: " + std::strerror(errno));
        return WaitOutcome::kMonitorError;
    }
    const int64_t deadline_ms = start_ms + static_cast<int64_t>(deadline_seconds) * 1000;

    const int pid_fd = OpenPidFd(child);
    if (pid_fd < 0) {
        Log(list_name + " pidfd_open failed; using bounded waitpid fallback: " +
            std::strerror(errno));
        return WaitWithoutPidFd(child, deadline_ms, list_name);
    }

    struct pollfd descriptor = {};
    descriptor.fd = pid_fd;
    descriptor.events = POLLIN;
    int result = -1;
    for (;;) {
        const int64_t now_ms = BoottimeMilliseconds();
        if (now_ms < 0) {
            Log(list_name + " clock_gettime failed: " + std::strerror(errno));
            (void)close(pid_fd);
            return WaitOutcome::kMonitorError;
        }
        const int64_t remaining_ms = deadline_ms - now_ms;
        if (remaining_ms <= 0) {
            result = 0;
            break;
        }
        result = poll(&descriptor, 1, static_cast<int>(remaining_ms));
        if (result >= 0 || errno != EINTR) {
            break;
        }
    }

    if (result == 0) {
        (void)close(pid_fd);
        return WaitOutcome::kTimedOut;
    }
    if (result < 0) {
        Log(list_name + " poll failed: " + std::strerror(errno));
        (void)close(pid_fd);
        return WaitOutcome::kMonitorError;
    }
    if ((descriptor.revents & POLLIN) == 0) {
        Log(list_name + " pidfd poll returned unexpected events " +
            std::to_string(descriptor.revents));
        (void)close(pid_fd);
        return WaitOutcome::kMonitorError;
    }

    int status = 0;
    pid_t waited;
    do {
        waited = waitpid(child, &status, 0);
    } while (waited < 0 && errno == EINTR);
    (void)close(pid_fd);

    if (waited < 0) {
        Log(list_name + " waitpid failed: " + std::strerror(errno));
        return WaitOutcome::kMonitorError;
    }
    LogChildStatus(list_name, status);
    return WaitOutcome::kCompleted;
}

void LogModuleStates(const std::string& list_name, const std::vector<std::string>& modules) {
    std::unordered_map<std::string, std::string> states;
    std::ifstream proc{std::string(kProcModules)};
    std::string line;
    while (std::getline(proc, line)) {
        std::istringstream fields(line);
        std::string name;
        std::string ignored;
        std::string state;
        if (fields >> name >> ignored >> ignored >> ignored >> state) {
            states[name] = state;
        }
    }
    if (!proc.eof()) {
        Log(list_name + " cannot read " + std::string(kProcModules));
    }

    for (const std::string& module : modules) {
        std::string kernel_name = module;
        std::replace(kernel_name.begin(), kernel_name.end(), '-', '_');
        const std::string path = std::string(kSysModule) + "/" + kernel_name;
        if (access(path.c_str(), F_OK) != 0) {
            Log(list_name + " missing module after load attempt: " + module);
            continue;
        }
        const auto state = states.find(kernel_name);
        if (state == states.end()) {
            Log(list_name + " module not live after load attempt: " + module + " (state unavailable)");
        } else if (state->second != "Live") {
            Log(list_name + " module not live after load attempt: " + module + " (" + state->second + ")");
        }
    }
}

}  // namespace

int main(int argc, char** argv) {
    // This helper is an init ordering bound. Every failure is logged, but none may stop init.
    if (argc != 3) {
        Log("usage: fyt-modload <deadline_s> <list>");
        return 0;
    }

    int deadline_seconds = 0;
    if (!ParseDeadline(argv[1], &deadline_seconds)) {
        Log("invalid deadline");
        return 0;
    }
    const std::string list_name(argv[2]);
    if (!IsAllowedListName(list_name)) {
        Log("invalid list name");
        return 0;
    }

    std::vector<std::string> modules;
    if (!ReadModuleNames(list_name, &modules)) {
        return 0;
    }

    const pid_t child = StartModprobe(modules);
    if (child < 0) {
        Log(list_name + " fork failed: " + std::strerror(errno));
        return 0;
    }
    const WaitOutcome outcome = WaitBounded(child, deadline_seconds, list_name);
    if (outcome == WaitOutcome::kTimedOut) {
        Log(list_name + " timeout after " + std::to_string(deadline_seconds) +
            " s; Android init will kill the modprobe process group, so later modules may be skipped");
    } else if (outcome == WaitOutcome::kMonitorError) {
        Log(list_name + " monitor failed; Android init will kill the modprobe process group");
    }
    LogModuleStates(list_name, modules);
    return 0;
}
