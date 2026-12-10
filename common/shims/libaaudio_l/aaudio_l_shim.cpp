/*
 * SPDX-FileCopyrightText: 2026 The LineageOS Project
 * SPDX-License-Identifier: Apache-2.0
 */

// libaaudio_l.so for carlink's CarPlay plugin on Android 14.
//
// carlink's libcarplay_plugin_r14g.so NEEDs "libaaudio_l.so". FYT ships its own copy of the Android 10
// AAudio library under that name; that copy does not link on Android 14 (it uses libaudioclient and
// PlayerBase interfaces that changed). This library takes its place. It NEEDs the Android 14
// libaaudio.so, so the 17 public AAudio functions the plugin imports resolve there, and it adds the
// two functions FYT added to its copy, which libaaudio.so does not have:
//
//   AAudioStreamBuilder_setOutputPreset(builder, int32_t)
//       FYT's copy keeps the value in the builder and passes it as the audio_stream_type_t of the
//       AudioTrack it opens (with no audio attributes). Android 14 AAudio cannot take a stream type,
//       so the value is turned into the usage that Android 14's default audio policy maps that stream
//       type to (EngineDefaultConfig.h), and set with the public AAudioStreamBuilder_setUsage().
//   AAudioStream_setVolume(stream, float)
//       FYT's copy forwards to aaudio::AudioStream::setDuckAndMuteVolume(float). Android 14 has the
//       same method in libaaudio_internal.so (core/AudioStream.cpp), with the same mangled name.

#include <stdint.h>

#include <aaudio/AAudio.h>
#include <android/log.h>

#define SHIM_TAG "libaaudio_l_shim"

// aaudio::AudioStream::setDuckAndMuteVolume(float), exported by Android 14 libaaudio_internal.so.
// An AAudioStream* is the aaudio::AudioStream* itself (AAudioAudio.cpp: convertAAudioStreamToAudioStream
// is a plain cast), and a non-virtual member function takes `this` as its first argument, so it is
// declared here as a free function with the member's symbol name instead of pulling in the internal
// AAudio headers.
extern "C++" void AudioStream_setDuckAndMuteVolume(AAudioStream* self, float volume) __asm__(
        "_ZN6aaudio11AudioStream20setDuckAndMuteVolumeEf");

namespace {

// Legacy audio_stream_type_t values (system/media audio-hal-enums.h).
enum LegacyStream : int32_t {
    kStreamDefault = -1,
    kStreamVoiceCall = 0,
    kStreamSystem = 1,
    kStreamRing = 2,
    kStreamMusic = 3,
    kStreamAlarm = 4,
    kStreamNotification = 5,
    kStreamDtmf = 8,
    kStreamAccessibility = 10,
};

// Usage for each stream type, as in Android 14 frameworks/av
// services/audiopolicy/engine/common/src/EngineDefaultConfig.h (first attributes entry per stream).
// Returns 0 for "keep the AAudio default" (AAUDIO_USAGE_MEDIA).
aaudio_usage_t UsageForLegacyStream(int32_t stream) {
    switch (stream) {
        case kStreamVoiceCall:
            return AAUDIO_USAGE_VOICE_COMMUNICATION;
        case kStreamSystem:
            return AAUDIO_USAGE_ASSISTANCE_SONIFICATION;
        case kStreamRing:
            return AAUDIO_USAGE_NOTIFICATION_RINGTONE;
        case kStreamAlarm:
            return AAUDIO_USAGE_ALARM;
        case kStreamNotification:
            return AAUDIO_USAGE_NOTIFICATION;
        case kStreamDtmf:
            return AAUDIO_USAGE_VOICE_COMMUNICATION_SIGNALLING;
        case kStreamAccessibility:
            return AAUDIO_USAGE_ASSISTANCE_ACCESSIBILITY;
        case kStreamDefault:
        case kStreamMusic:
            return AAUDIO_USAGE_MEDIA;
        default:
            return 0;
    }
}

}  // namespace

extern "C" {

__attribute__((visibility("default"))) void AAudioStreamBuilder_setOutputPreset(
        AAudioStreamBuilder* builder, int32_t legacyStreamType) {
    aaudio_usage_t usage = UsageForLegacyStream(legacyStreamType);
    if (usage == 0) {
        __android_log_print(ANDROID_LOG_WARN, SHIM_TAG,
                            "setOutputPreset: stream type %d has no mapping, using media",
                            legacyStreamType);
        usage = AAUDIO_USAGE_MEDIA;
    }
    AAudioStreamBuilder_setUsage(builder, usage);
    if (usage == AAUDIO_USAGE_VOICE_COMMUNICATION ||
        usage == AAUDIO_USAGE_VOICE_COMMUNICATION_SIGNALLING) {
        AAudioStreamBuilder_setContentType(builder, AAUDIO_CONTENT_TYPE_SPEECH);
    }
}

__attribute__((visibility("default"))) void AAudioStream_setVolume(AAudioStream* stream,
                                                                   float volume) {
    if (stream == nullptr) return;
    AudioStream_setDuckAndMuteVolume(stream, volume);
}

}  // extern "C"
