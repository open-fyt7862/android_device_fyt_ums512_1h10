// Layout model of android::AudioTrack / AudioRecord / MediaPlayer, Android 10 (Q) and Android 14.
// Member lists copied in declaration order from the Q and lineage-21.0 headers; every type replaced by a
// type with the same size/alignment on bionic arm32 (sp<T> = one pointer, wp<T> = two pointers,
// Mutex/Condition = bionic pthread types, enums = int). Compiled with the NDK clang for armv7a/aarch64.
// Q results must reproduce blink's AudioTrack / AudioRecord operator new sizes (0x338 / 0x230) to validate
// the model (MediaPlayer: stock Q libmedia's object is 0x8c; blink over-allocates 0x194).
// Not built. Host check: the compile error lists the sizes, e.g.
//   $NDK/bin/clang++ --target=armv7a-linux-androideabi29 -std=c++17 -fsyntax-only -DV14=1 layout_model.cpp
//   -> Show<1000> Show<856> Show<220> Show<80>   (AudioTrack, AudioRecord, MediaPlayer, AttributionSourceState)
#include <cstdint>
#include <cstddef>
#include <memory>
#include <optional>
#include <string>
#include <vector>
#include <pthread.h>
#include <time.h>
#include <netinet/in.h>

#ifndef V14
#define V14 0
#endif

namespace m {
struct RefBase { virtual ~RefBase(); void* mRefs; };
template <class T> struct sp { T* p; };
template <class T> struct wp { T* p; void* r; };
struct Mutex { pthread_mutex_t m; };
struct Condition { pthread_cond_t c; };
using nsecs_t = int64_t;
using E = int;  // any audio_* enum / status_t / handle
template <class T> struct Modulo { T v; };
struct AudioPlaybackRate { float s, p; int sm, fm; };
struct String16 { const char16_t* s; };
struct audio_offload_info_t {
    uint16_t version, size; uint32_t sample_rate; E channel_mask, format, stream_type; uint32_t bit_rate;
    int64_t duration_us; bool has_video, is_streaming; uint32_t bit_width, offload_buffer_size; E usage;
#if V14
    E encapsulation_mode; int32_t content_id, sync_id;
#endif
} __attribute__((aligned(8)));
struct audio_attributes_t { E content_type, usage, source; uint32_t flags; char tags[256]; } __attribute__((packed));
struct audio_config_base_t { uint32_t sr; E cm, fmt; };
struct ExtendedTimestamp { int64_t pos[5]; int64_t t[5]; int64_t tbo[2]; int64_t flushed; };
struct AudioTimestamp { uint32_t pos; struct timespec t; };
struct Parcelable { virtual ~Parcelable(); };
struct AttributionSourceState : Parcelable {
    int32_t pid = -1, uid = -1, deviceId = 0;
    std::optional<std::string> packageName, attributionTag;
    sp<void> token;
    std::optional<std::vector<std::optional<std::string>>> renouncedPermissions;
    std::vector<AttributionSourceState> next;
};

#if V14
struct AudioDeviceCallback : virtual RefBase { virtual void onAudioDeviceUpdate(); };
#else
struct AudioDeviceCallback : RefBase { virtual void onAudioDeviceUpdate(); };
#endif

struct AudioTrack : AudioDeviceCallback {
    sp<void> mAudioTrack, mCblkMemory; void* mCblk; E mOutput;
#if V14
    sp<void> mCblkMemoryObtainBufferRef, mProxyObtainBufferRef;
#endif
    sp<void> mAudioTrackThread; bool mThreadCanCallJava; float mVolume[2]; float mSendLevel;
    uint32_t mSampleRate, mOriginalSampleRate; AudioPlaybackRate mPlaybackRate; float mMaxRequiredSpeed;
    size_t mFrameCount, mReqFrameCount; uint32_t mAfLatency; size_t mAfFrameCount; uint32_t mAfSampleRate;
#if V14
    uint32_t mAfChannelCount; E mAfFormat, mAfTrackFlags;
#endif
    E mFormat;
#if V14
    E mOriginalStreamType;
#endif
    E mStreamType; uint32_t mChannelCount; E mChannelMask; sp<void> mSharedBuffer; E mTransfer;
    audio_offload_info_t mOffloadInfoCopy;
#if !V14
    const audio_offload_info_t* mOffloadInfo;
#endif
    audio_attributes_t mAttributes; size_t mFrameSize; E mStatus; uint32_t mLatency; E mState;
#if V14
    wp<void> mCallback; sp<void> mLegacyCallbackWrapper; std::unique_ptr<int> mSetParams; bool mInitialized;
#else
    void* mCbf; void* mUserData;
#endif
    uint32_t mNotificationFramesReq, mNotificationsPerBufferReq, mNotificationFramesAct; bool mRefreshRemaining;
    int32_t mLoopCount; uint32_t mLoopStart, mLoopEnd; int32_t mLoopCountNotified; uint32_t mRemainingFrames;
    bool mRetryOnPartialBuffer; uint32_t mObservedSequence; Modulo<uint32_t> mMarkerPosition; bool mMarkerReached;
    Modulo<uint32_t> mNewPosition; uint32_t mUpdatePeriod; Modulo<uint32_t> mServer, mPosition, mReleased;
    int64_t mStartFromZeroUs, mStartNs; ExtendedTimestamp mStartEts; AudioTimestamp mStartTs;
    bool b1, b2, b3, b4, b5, b6; AudioTimestamp mPreviousTimestamp; E mPreviousLocation; uint32_t mUnderrunCountOffset;
    int64_t mFramesWritten, mFramesWrittenServerOffset, mFramesWrittenAtRestore; E mFlags, mOrigFlags;
    bool mDoNotReconnect; E mSessionId; int mAuxEffectId; E mPortId;
#if V14
    int mPlayerIId; sp<void> mAudioManager; std::string mLogSessionId;
#endif
    Mutex mLock; int mPreviousPriority; E mPreviousSchedulingGroup; bool mAwaitBoost;
    sp<void> mStaticProxy, mProxy; bool mInUnderrun; uint32_t mPausedPosition; E mSelectedDeviceId, mRoutedDeviceId;
    sp<void> mVolumeHandler; sp<void> mDeathNotifier; uint32_t mSequence;
#if V14
    AttributionSourceState mClientAttributionSource;
#else
    uint32_t mClientUid; int32_t mClientPid;
#endif
    wp<void> mDeviceCallback;
#if V14
    E mDualMonoMode; float mAudioDescriptionMixLeveldB;
#endif
    std::unique_ptr<int> mMediaMetrics;
#if V14
    std::string mMetricsId, mCallerName; sp<void> mAudioTrackCallback;
#endif
};

struct AudioRecord : AudioDeviceCallback {
    sp<void> mAudioRecordThread; Mutex mLock; std::unique_ptr<int> mTracker; bool mActive;
#if V14
    wp<void> mCallback; sp<void> mLegacyCallbackWrapper; bool mInitialized;
#else
    void* mCbf; void* mUserData;
#endif
    uint32_t mNotificationFramesReq, mNotificationFramesAct; bool mRefreshRemaining; uint32_t mRemainingFrames;
    bool mRetryOnPartialBuffer; uint32_t mObservedSequence; Modulo<uint32_t> mMarkerPosition; bool mMarkerReached;
    Modulo<uint32_t> mNewPosition; uint32_t mUpdatePeriod; E mStatus;
#if V14
    AttributionSourceState mClientAttributionSource;
#else
    String16 mOpPackageName;
#endif
    size_t mFrameCount, mReqFrameCount; int64_t mFramesRead, mFramesReadServerOffset; uint32_t mSampleRate;
    E mFormat; uint32_t mChannelCount; size_t mFrameSize; uint32_t mLatency; E mChannelMask, mFlags, mOrigFlags,
    mSessionId, mPortId;
#if V14
    std::string mLogSessionId;
#endif
    E mTransfer; sp<void> mAudioRecord, mCblkMemory; void* mCblk; sp<void> mBufferMemory; E mInput;
    int mPreviousPriority; E mPreviousSchedulingGroup; bool mAwaitBoost; sp<void> mProxy; bool mInOverrun;
#if V14
    ExtendedTimestamp mPreviousTimestamp; bool mTRPR, mTRTR; audio_config_base_t mServerConfig;
    size_t mServerFrameSize, mServerSampleSize; std::unique_ptr<uint8_t[]> mFormatConversionBufRaw;
    struct { size_t fc, sz; void* raw; uint32_t seq; } mFormatConversionBuffer; uint32_t mHalSampleRate,
    mHalChannelCount; E mHalFormat;
#endif
    sp<void> mDeathNotifier; uint32_t mSequence;
#if !V14
    uint32_t mClientUid; int32_t mClientPid;
#endif
    audio_attributes_t mAttributes; E mSelectedDeviceId, mRoutedDeviceId; wp<void> mDeviceCallback;
    E mSelectedMicDirection; float mSelectedMicFieldDimension;
#if V14
    int32_t mMaxSharedAudioHistoryMs; std::string mSharedAudioPackageName; int64_t mSharedAudioStartMs;
#endif
    struct { std::unique_ptr<int> item; nsecs_t c, s, d; int32_t cnt; E err; std::string fn; } mMediaMetrics;
#if V14
    std::string mMetricsId, mCallerName;
#endif
};

struct IInterface : virtual RefBase { virtual void asBinder(); };
struct IMediaPlayerClient : IInterface { virtual void notify(); };
struct IBinder : virtual RefBase { virtual void queryLocalInterface(); };
struct BBinder : IBinder {
#if V14
    void* mExtras; int16_t mStability; bool mParceled, mRecordingOn;
#else
    void* mExtras; void* mReserved0;
#endif
};
struct BnMediaPlayerClient : IMediaPlayerClient, BBinder {};
struct IMediaDeathNotifier : virtual RefBase { virtual void died(); };
struct MediaPlayer : BnMediaPlayerClient, virtual IMediaDeathNotifier {
    sp<void> mPlayer; void* mLockThreadId; Mutex mLock, mNotifyLock; Condition mSignal; sp<void> mListener;
    void* mCookie; E mCurrentState; int mCurrentPosition; E mCurrentSeekMode; int mSeekPosition; E mSeekMode;
    bool mPrepareSync; E mPrepareStatus; E mStreamType; void* mAudioAttributesParcel; bool mLoop;
    float mLeftVolume, mRightVolume; int mVideoWidth, mVideoHeight; E mAudioSessionId; float mSendLevel;
    struct sockaddr_in mRetransmitEndpoint; bool mRetransmitEndpointValid;
#if V14
    const AttributionSourceState mAttributionSource{};
#endif
};
}  // namespace m

template <size_t N> struct Show;
#define SHOW(T) Show<sizeof(m::T)> show_##T;
SHOW(AudioTrack)
SHOW(AudioRecord)
SHOW(MediaPlayer)
SHOW(AttributionSourceState)
