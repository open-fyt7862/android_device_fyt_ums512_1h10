/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

// Android 10 android::base::MappedFile::FromFd(int fd, off64_t offset, size_t length, int prot)
// for FYT's libls_power_manager_native.so (32 and 64 bit), forwarding to Android 14's
// MappedFile::FromFd(borrowed_fd, off64_t, size_t, int).
//
// Android 14 libbase keeps an int-fd compatibility entry for this function in abi_compatibility.cpp,
// but under the name _ZN10MappedFile6FromFdEilmi / _ZN10MappedFile6FromFdEixmi, which lacks the
// android::base namespace (and has the wrong size_t code on 32-bit), so it does not match what
// Android 10 binaries import. The names below are the ones the blob imports.
//
// Same technique as abi_compatibility.cpp: an extern "C" function whose name is the mangled C++
// name. A static member function and a free function with the same parameters have the same calling
// convention, including the hidden return slot for std::unique_ptr.

#include <memory>

#include <android-base/mapped_file.h>
#include <android-base/unique_fd.h>

#if defined(__LP64__)
// android::base::MappedFile::FromFd(int, long, unsigned long, int)
#define Q_MAPPEDFILE_FROMFD _ZN7android4base10MappedFile6FromFdEilmi
#else
// android::base::MappedFile::FromFd(int, long long, unsigned int, int)
#define Q_MAPPEDFILE_FROMFD _ZN7android4base10MappedFile6FromFdEixji
#endif

#pragma clang diagnostic ignored "-Wreturn-type-c-linkage"
extern "C" __attribute__((visibility("default"))) std::unique_ptr<android::base::MappedFile>
Q_MAPPEDFILE_FROMFD(int fd, off64_t offset, size_t length, int prot) {
    return android::base::MappedFile::FromFd(android::base::borrowed_fd(fd), offset, length, prot);
}
