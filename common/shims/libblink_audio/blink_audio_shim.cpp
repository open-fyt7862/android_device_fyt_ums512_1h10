/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 *
 * libblink_audio: lets FYT's Android 10 Bluetooth daemon /system/bin/blink (32-bit) run against the
 * Android 14 libaudioclient / libmedia. See README.md next to this file for the full analysis.
 *
 * blink allocates the objects itself with the Android 10 sizes and then calls the Android 10
 * constructor on that memory. Two Android 10 assumptions are compiled into blink:
 *   1. RefBase is at offset 0 of AudioTrack / AudioRecord (blink's sp<> calls
 *      RefBase::incStrong(obj) with the object pointer itself). On Android 14 RefBase is a
 *      *virtual* base of both classes (AudioSystem::AudioDeviceCallback : public virtual RefBase),
 *      so it sits at the end of the object instead.
 *   2. blink reads initCheck(), frameCount() and frameSize() inline from fixed offsets.
 * A real Android 14 object placed into blink's block therefore breaks reference counting and those
 * reads, whatever the block size. So the old constructors build a "facade" in blink's block
 * instead: an Android 14 RefBase at offset 0 (same layout as Android 10's RefBase), a strong
 * pointer to a real Android 14 object on the heap, and copies of the three fields at their
 * Android 10 offsets. The methods blink calls on these objects are renamed in blink (blob_fixup in
 * extract-files.sh: namespace "android" -> "fytshim", same length) and implemented here as
 * forwarders. Nothing else in the process sees the renamed names, so no 14 symbol is interposed.
 *
 * MediaPlayer keeps RefBase as a virtual base on both versions (blink finds it through the vtable),
 * blink never reads its fields, and blink's block (0x194) is larger than the Android 14 object, so
 * the old default constructor just constructs a real Android 14 MediaPlayer in place.
 */

#define LOG_TAG "blink_audio_shim"

#include <cstdint>
#include <cstring>
#include <new>
#include <string>

#include <unistd.h>

#include <android/content/AttributionSourceState.h>
#include <log/log.h>
#include <media/AudioRecord.h>
#include <media/AudioSystem.h>
#include <media/AudioTrack.h>
#include <media/mediaplayer.h>
#include <utils/RefBase.h>
#include <utils/String16.h>
#include <utils/String8.h>
#include <utils/StrongPointer.h>

#if defined(__LP64__)
#error "libblink_audio is for the 32-bit blink only: the Android 10 offsets below are arm32 offsets"
#endif

using android::AudioRecord;
using android::AudioSystem;
using android::AudioTrack;
using android::MediaPlayer;
using android::RefBase;
using android::sp;
using android::status_t;
using android::content::AttributionSourceState;

namespace {

// Android 10 arm32 object sizes (blink's operator new argument before each constructor call) and the
// offsets blink reads inline (initCheck / frameCount / frameSize), from blink's disassembly and an
// Android 10 layout model that reproduces those sizes exactly. See README.md.
constexpr size_t kQTrackSize = 0x338;
constexpr size_t kQTrackFrameCount = 0x48;
constexpr size_t kQTrackFrameSize = 0x1bc;
constexpr size_t kQTrackStatus = 0x1c0;

constexpr size_t kQRecordSize = 0x230;
constexpr size_t kQRecordStatus = 0x48;
constexpr size_t kQRecordFrameCount = 0x50;
constexpr size_t kQRecordFrameSize = 0x74;

constexpr size_t kQMediaPlayerSize = 0x194;

constexpr uint32_t kTrackMagic = 0x46595454;   // "FYTT"
constexpr uint32_t kRecordMagic = 0x46595452;  // "FYTR"

// Occupies the whole Android 10 sized block that blink allocated.
template <typename Real, size_t QSize, uint32_t Magic>
class Facade : public RefBase {
  public:
    sp<Real> real;
    uint32_t magic = Magic;

    // Writes a field where blink's inline accessors read it.
    template <typename T>
    void putQ(size_t offset, T value) {
        memcpy(reinterpret_cast<uint8_t*>(this) + offset, &value, sizeof(value));
    }

    static Facade* from(void* self, const char* what) {
        auto* f = static_cast<Facade*>(self);
        LOG_ALWAYS_FATAL_IF(f == nullptr || f->magic != Magic, "%s: %p is not a blink facade", what,
                            self);
        return f;
    }

    // Rest of blink's block; only accessed through putQ().
    uint8_t qRest[QSize - sizeof(RefBase) - sizeof(sp<Real>) - sizeof(uint32_t)];
};

using TrackFacade = Facade<AudioTrack, kQTrackSize, kTrackMagic>;
using RecordFacade = Facade<AudioRecord, kQRecordSize, kRecordMagic>;

static_assert(sizeof(RefBase) == 8, "Android 10 RefBase is vptr + mRefs on arm32");
static_assert(sizeof(TrackFacade) == kQTrackSize, "facade must fill blink's AudioTrack block exactly");
static_assert(sizeof(RecordFacade) == kQRecordSize, "facade must fill blink's AudioRecord block");
static_assert(sizeof(RefBase) + sizeof(sp<AudioTrack>) + sizeof(uint32_t) <= kQTrackFrameCount,
              "facade members must not overlap the mirrored Android 10 fields");
static_assert(sizeof(RefBase) + sizeof(sp<AudioRecord>) + sizeof(uint32_t) <= kQRecordStatus,
              "facade members must not overlap the mirrored Android 10 fields");
static_assert(sizeof(MediaPlayer) <= kQMediaPlayerSize,
              "Android 14 MediaPlayer no longer fits the block blink allocates");

void syncTrack(TrackFacade* f) {
    status_t status = android::NO_INIT;
    size_t frameCount = 0, frameSize = 0;
    if (f->real != nullptr) {
        status = f->real->initCheck();
        frameCount = f->real->frameCount();
        frameSize = f->real->frameSize();
    }
    f->putQ<status_t>(kQTrackStatus, status);
    f->putQ<size_t>(kQTrackFrameCount, frameCount);
    f->putQ<size_t>(kQTrackFrameSize, frameSize);
}

void syncRecord(RecordFacade* f) {
    status_t status = android::NO_INIT;
    size_t frameCount = 0, frameSize = 0;
    if (f->real != nullptr) {
        status = f->real->initCheck();
        frameCount = f->real->frameCount();
        frameSize = f->real->frameSize();
    }
    f->putQ<status_t>(kQRecordStatus, status);
    f->putQ<size_t>(kQRecordFrameCount, frameCount);
    f->putQ<size_t>(kQRecordFrameSize, frameSize);
}

}  // namespace

extern "C" {

// ---------------------------------------------------------------------------------------------
// Android 10 symbols that Android 14 no longer exports (same mangled name as blink imports).
// ARM C++ ABI: complete-object constructors return `this`.
// ---------------------------------------------------------------------------------------------

// android::AudioTrack::AudioTrack(audio_stream_type_t, unsigned int, audio_format_t, unsigned int,
//     unsigned int, audio_output_flags_t, void (*)(int, void*, void*), void*, int, audio_session_t,
//     android::AudioTrack::transfer_type, audio_offload_info_t const*, unsigned int, int,
//     audio_attributes_t const*, bool, float, int)
void* _ZN7android10AudioTrackC1E19audio_stream_type_tj14audio_format_tjj20audio_output_flags_tPFviPvS4_ES4_i15audio_session_tNS0_13transfer_typeEPK20audio_offload_info_tjiPK18audio_attributes_tbfi(
        void* self, audio_stream_type_t streamType, uint32_t sampleRate, audio_format_t format,
        uint32_t channelMask, size_t frameCount, audio_output_flags_t flags,
        void (*cbf)(int, void*, void*), void* user, int32_t notificationFrames,
        audio_session_t sessionId, int transferType, const audio_offload_info_t* offloadInfo,
        uid_t uid, pid_t pid, const audio_attributes_t* pAttributes, bool doNotReconnect,
        float maxRequiredSpeed, audio_port_handle_t selectedDeviceId) {
    auto* f = new (self) TrackFacade();
    sp<AudioTrack> track = sp<AudioTrack>::make();
    // Android 14 keeps this Android 10 style set() (legacy callback, uid/pid) for vendor code;
    // it builds the AttributionSourceState from uid/pid. Same arguments the Android 10 constructor
    // passed to set(): no shared buffer, threadCanCallJava = false.
    status_t status = track->set(streamType, sampleRate, format, channelMask, frameCount, flags, cbf,
                                 user, notificationFrames, nullptr /* sharedBuffer */,
                                 false /* threadCanCallJava */, sessionId,
                                 static_cast<AudioTrack::transfer_type>(transferType), offloadInfo,
                                 uid, pid, pAttributes, doNotReconnect, maxRequiredSpeed,
                                 selectedDeviceId);
    if (status != android::NO_ERROR) {
        ALOGE("AudioTrack set() failed: %d (stream %d, %u Hz, format %#x, mask %#x)", status,
              streamType, sampleRate, format, channelMask);
    }
    f->real = track;
    syncTrack(f);
    return self;
}

// android::AudioRecord::AudioRecord(audio_source_t, unsigned int, audio_format_t, unsigned int,
//     android::String16 const&, unsigned int, void (*)(int, void*, void*), void*, unsigned int,
//     audio_session_t, android::AudioRecord::transfer_type, audio_input_flags_t, unsigned int, int,
//     audio_attributes_t const*, int, audio_microphone_direction_t, float)
void* _ZN7android11AudioRecordC1E14audio_source_tj14audio_format_tjRKNS_8String16EjPFviPvS6_ES6_j15audio_session_tNS0_13transfer_typeE19audio_input_flags_tjiPK18audio_attributes_ti28audio_microphone_direction_tf(
        void* self, audio_source_t inputSource, uint32_t sampleRate, audio_format_t format,
        uint32_t channelMask, const android::String16& opPackageName, size_t frameCount,
        void (*cbf)(int, void*, void*), void* user, uint32_t notificationFrames,
        audio_session_t sessionId, int transferType, audio_input_flags_t flags, uid_t uid, pid_t pid,
        const audio_attributes_t* pAttributes, audio_port_handle_t selectedDeviceId,
        audio_microphone_direction_t selectedMicDirection, float microphoneFieldDimension) {
    auto* f = new (self) RecordFacade();
    if (cbf != nullptr) {
        // Android 14 has no legacy-callback AudioRecord API. blink passes no callback at both of
        // its construction sites (pull mode with read()); refuse anything else instead of guessing.
        ALOGE("AudioRecord with a legacy callback is not supported by this shim (cbf %p user %p)",
              cbf, user);
        syncRecord(f);
        f->putQ<status_t>(kQRecordStatus, android::INVALID_OPERATION);
        return self;
    }
    AttributionSourceState client;
    client.uid = static_cast<int32_t>(uid);  // -1: AudioRecord::set() uses the calling uid/pid
    client.pid = static_cast<int32_t>(pid);
    if (opPackageName.size() > 0) {
        client.packageName = std::string(android::String8(opPackageName).c_str());
    }
    f->real = sp<AudioRecord>::make(inputSource, sampleRate, format,
                                    static_cast<audio_channel_mask_t>(channelMask), client,
                                    frameCount, nullptr /* callback */, notificationFrames,
                                    sessionId,
                                    static_cast<AudioRecord::transfer_type>(transferType), flags,
                                    pAttributes, selectedDeviceId, selectedMicDirection,
                                    microphoneFieldDimension);
    if (f->real->initCheck() != android::NO_ERROR) {
        ALOGE("AudioRecord init failed: %d (source %d, %u Hz, format %#x, mask %#x)",
              f->real->initCheck(), inputSource, sampleRate, format, channelMask);
    }
    syncRecord(f);
    return self;
}

// android::AudioRecord::getMinFrameCount(unsigned int*, unsigned int, audio_format_t, unsigned int)
status_t _ZN7android11AudioRecord16getMinFrameCountEPjj14audio_format_tj(size_t* frameCount,
                                                                         uint32_t sampleRate,
                                                                         audio_format_t format,
                                                                         uint32_t channelMask) {
    return AudioRecord::getMinFrameCount(frameCount, sampleRate, format,
                                         static_cast<audio_channel_mask_t>(channelMask));
}

// android::AudioSystem::setPhoneState(audio_mode_t)
status_t _ZN7android11AudioSystem13setPhoneStateE12audio_mode_t(audio_mode_t state) {
    return AudioSystem::setPhoneState(state, getuid());
}

// android::MediaPlayer::MediaPlayer()
void* _ZN7android11MediaPlayerC1Ev(void* self) {
    new (self) MediaPlayer(AttributionSourceState());
    return self;
}

// ---------------------------------------------------------------------------------------------
// Methods blink calls on the facades. blob_fixup renames blink's imports from "7android" to
// "7fytshim" (same length), so only blink binds to these.
// ---------------------------------------------------------------------------------------------

// fytshim::AudioTrack::start()
status_t _ZN7fytshim10AudioTrack5startEv(void* self) {
    auto* f = TrackFacade::from(self, "AudioTrack::start");
    status_t r = f->real->start();
    syncTrack(f);
    return r;
}

// fytshim::AudioTrack::stop()
void _ZN7fytshim10AudioTrack4stopEv(void* self) {
    TrackFacade::from(self, "AudioTrack::stop")->real->stop();
}

// fytshim::AudioTrack::write(void const*, unsigned int, bool)
ssize_t _ZN7fytshim10AudioTrack5writeEPKvjb(void* self, const void* buffer, size_t size,
                                            bool blocking) {
    auto* f = TrackFacade::from(self, "AudioTrack::write");
    ssize_t r = f->real->write(buffer, size, blocking);
    if (r < 0) syncTrack(f);  // status may have changed (track restore failed)
    return r;
}

// fytshim::AudioTrack::setVolume(float, float)
status_t _ZN7fytshim10AudioTrack9setVolumeEff(void* self, float left, float right) {
    return TrackFacade::from(self, "AudioTrack::setVolume")->real->setVolume(left, right);
}

// fytshim::AudioTrack::stopped() const
bool _ZNK7fytshim10AudioTrack7stoppedEv(const void* self) {
    return TrackFacade::from(const_cast<void*>(self), "AudioTrack::stopped")->real->stopped();
}

// fytshim::AudioTrack::flush()
void _ZN7fytshim10AudioTrack5flushEv(void* self) {
    TrackFacade::from(self, "AudioTrack::flush")->real->flush();
}

// fytshim::AudioRecord::read(void*, unsigned int, bool)
ssize_t _ZN7fytshim11AudioRecord4readEPvjb(void* self, void* buffer, size_t size, bool blocking) {
    auto* f = RecordFacade::from(self, "AudioRecord::read");
    if (f->real == nullptr) return android::INVALID_OPERATION;
    ssize_t r = f->real->read(buffer, size, blocking);
    if (r < 0) syncRecord(f);
    return r;
}

// fytshim::AudioRecord::stop()
void _ZN7fytshim11AudioRecord4stopEv(void* self) {
    auto* f = RecordFacade::from(self, "AudioRecord::stop");
    if (f->real != nullptr) f->real->stop();
}

// fytshim::AudioRecord::start(fytshim::AudioSystem::sync_event_t, audio_session_t)
status_t _ZN7fytshim11AudioRecord5startENS_11AudioSystem12sync_event_tE15audio_session_t(
        void* self, int event, audio_session_t triggerSession) {
    auto* f = RecordFacade::from(self, "AudioRecord::start");
    if (f->real == nullptr) return android::INVALID_OPERATION;
    status_t r = f->real->start(static_cast<AudioSystem::sync_event_t>(event), triggerSession);
    syncRecord(f);
    return r;
}

// fytshim::AudioRecord::stopped() const
bool _ZNK7fytshim11AudioRecord7stoppedEv(const void* self) {
    auto* f = RecordFacade::from(const_cast<void*>(self), "AudioRecord::stopped");
    return f->real == nullptr || f->real->stopped();
}

}  // extern "C"
