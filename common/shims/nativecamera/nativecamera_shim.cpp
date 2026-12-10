/*
 * Copyright (C) 2026 The LineageOS Project
 *
 * SPDX-License-Identifier: Apache-2.0
 */

// libgui shim for FYT's /system/bin/nativecamera (Android 10 blob, 64-bit) on Android 14.
// Loaded with LD_PRELOAD by the fyt_nativecamera service in init.fyt.rc. See README.md in this
// directory for which symbols are exported, why, and what is not verified.
//
// Two object-layout problems besides the missing symbols:
//  - nativecamera allocates SurfaceComposerClient itself (operator new(72)), the Android 10 size.
//    Android 14's SurfaceComposerClient is larger (it has a ReleaseCallbackThread member). So the
//    shim builds its own small RefBase object (QClient) in those 72 bytes and keeps a real Android
//    14 SurfaceComposerClient inside it.
//  - Android 10's Transaction constructor and destructor were inline, so nativecamera builds
//    Android-10-layout Transaction objects on its own stack. The shim keeps one real Android 14
//    Transaction per such object in a side table.
// nativecamera also exports its own (weak) copy of the Android 10 Transaction vtable, and the
// dynamic linker looks in the executable first, so Android 14 Transactions built by libgui in this
// process can end up with the Android 10 vtable. The shim's Transaction constructors put the
// libgui vtable back.

#define LOG_TAG "nativecamera_shim"

#include <dlfcn.h>
#include <inttypes.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>

#include <memory>
#include <new>
#include <mutex>
#include <unordered_map>
#include <vector>

#include <gui/LayerMetadata.h>
#include <gui/Surface.h>
#include <gui/SurfaceComposerClient.h>
#include <gui/SurfaceControl.h>
#include <log/log.h>
#include <ui/DisplayMode.h>
#include <ui/DisplayState.h>
#include <ui/Rect.h>
#include <ui/StaticDisplayInfo.h>
#include <utils/Errors.h>
#include <utils/RefBase.h>
#include <utils/String8.h>
#include <utils/StrongPointer.h>

#define SHIM_EXPORT __attribute__((used, visibility("default"), noinline))

using android::BAD_VALUE;
using android::IBinder;
using android::LayerMetadata;
using android::NO_ERROR;
using android::NO_INIT;
using android::PhysicalDisplayId;
using android::PixelFormat;
using android::Rect;
using android::RefBase;
using android::sp;
using android::status_t;
using android::String8;
using android::Surface;
using android::SurfaceComposerClient;
using android::SurfaceControl;
using Txn = android::SurfaceComposerClient::Transaction;

// Not in an anonymous namespace: a type with internal linkage in an exported function's signature
// would give that function internal linkage, and it would not be exported.
namespace fyt_shim {

// ---------------------------------------------------------------------------------------------
// Android 10 layouts nativecamera uses (offsets read from nativecamera's own inline code)
// ---------------------------------------------------------------------------------------------

// android-10 frameworks/native libs/ui/include/ui/DisplayInfo.h. nativecamera's inline
// DisplayInfo() writes w@0 h@4 xdpi@8 ydpi@0xc fps@0x10 density@0x14 orientation@0x18
// secure@0x19 appVsyncOffset@0x20 presentationDeadline@0x28 viewportW@0x30 viewportH@0x34.
struct QDisplayInfo {
    uint32_t w;
    uint32_t h;
    float xdpi;
    float ydpi;
    float fps;
    float density;
    uint8_t orientation;
    bool secure;
    int64_t appVsyncOffset;
    int64_t presentationDeadline;
    uint32_t viewportW;
    uint32_t viewportH;
};
static_assert(offsetof(QDisplayInfo, fps) == 0x10, "Q DisplayInfo layout");
static_assert(offsetof(QDisplayInfo, orientation) == 0x18, "Q DisplayInfo layout");
static_assert(offsetof(QDisplayInfo, secure) == 0x19, "Q DisplayInfo layout");
static_assert(offsetof(QDisplayInfo, appVsyncOffset) == 0x20, "Q DisplayInfo layout");
static_assert(offsetof(QDisplayInfo, viewportH) == 0x34, "Q DisplayInfo layout");
static_assert(sizeof(QDisplayInfo) == 0x38, "Q DisplayInfo layout");

}  // namespace fyt_shim

using fyt_shim::QDisplayInfo;

namespace {

// Android 10 Transaction: vptr@0, ..., mDesiredPresentTime@0x90 (the inline constructor stores
// -1 there), mStatus@0xb8. Only the inline destructor touches the object after construction, and
// it does not read mDesiredPresentTime, so the shim keeps its side-table generation number there.
constexpr size_t kQTxnCookieOffset = 0x90;
constexpr int64_t kQTxnFreshCookie = -1;

// nativecamera calls operator new(0x48) before SurfaceComposerClient::SurfaceComposerClient().
constexpr size_t kQClientAllocSize = 0x48;

// Itanium ABI: the vptr points 16 bytes into the vtable (offset-to-top, typeinfo).
constexpr size_t kVtableAddressPoint = 2 * sizeof(void*);

constexpr const char* kTxnVtable = "_ZTVN7android21SurfaceComposerClient11TransactionE";
constexpr const char* kDisplayStateVectorVtable = "_ZTVN7android12SortedVectorINS_12DisplayStateEEE";

// ---------------------------------------------------------------------------------------------
// The real libgui functions. The shim exports names that libgui also exports, so every call to
// one of those names from inside this process (from libgui itself too) lands in the shim first.
// The shim reaches libgui's own definitions only through these pointers.
// ---------------------------------------------------------------------------------------------

using CtorFn = void (*)(void*);
using CopyCtorFn = void (*)(void*, const void*);
using SetPositionFn = void* (*)(void*, const sp<SurfaceControl>&, float, float);
using ShowFn = void* (*)(void*, const sp<SurfaceControl>&);
using SetCropFn = void* (*)(void*, const sp<SurfaceControl>&, const Rect&);
using SetLayerFn = void* (*)(void*, const sp<SurfaceControl>&, int32_t);
using InitCheckFn = status_t (*)(const void*);
using DisposeFn = void (*)(void*);

struct Real {
    uintptr_t exeBase = 0;
    const void* qTxnVptr = nullptr;     // nativecamera's own Android 10 Transaction vtable
    const void* txnVptr = nullptr;      // libgui's Transaction vtable
    const void* qDsVecVptr = nullptr;   // nativecamera's SortedVector<DisplayState> vtable
    const void* dsVecVptr = nullptr;    // libgui's (null if libgui does not export one)
    CtorFn txnC1 = nullptr;
    CtorFn txnC2 = nullptr;
    CopyCtorFn txnCopyC1 = nullptr;
    CopyCtorFn txnCopyC2 = nullptr;
    SetPositionFn setPosition = nullptr;
    ShowFn show = nullptr;
    SetCropFn setCrop = nullptr;
    SetLayerFn setLayer = nullptr;
    CtorFn clientC1 = nullptr;
    InitCheckFn initCheck = nullptr;
    DisposeFn dispose = nullptr;
};

void* mustSym(void* handle, const char* name) {
    void* p = dlsym(handle, name);
    LOG_ALWAYS_FATAL_IF(p == nullptr, "libgui symbol %s not found: %s", name, dlerror());
    return p;
}

const void* addressPoint(const void* vtable) {
    return vtable ? static_cast<const char*>(vtable) + kVtableAddressPoint : nullptr;
}

const Real& real() {
    static const Real r = [] {
        Real x;
        // libgui is already loaded (nativecamera and the shim both need it). dlsym on its handle
        // searches libgui first, then its own dependencies, never the executable.
        void* gui = dlopen("libgui.so", RTLD_NOW | RTLD_NOLOAD);
        LOG_ALWAYS_FATAL_IF(gui == nullptr, "libgui.so not loaded: %s", dlerror());
        void* exe = dlopen(nullptr, RTLD_NOW);

        x.txnC1 = reinterpret_cast<CtorFn>(mustSym(gui, "_ZN7android21SurfaceComposerClient11TransactionC1Ev"));
        // Base-object constructors: clang normally emits C1 as an alias of C2 and exports both.
        // Looked up without failing; only needed if something calls them.
        x.txnC2 = reinterpret_cast<CtorFn>(dlsym(gui, "_ZN7android21SurfaceComposerClient11TransactionC2Ev"));
        x.txnCopyC1 = reinterpret_cast<CopyCtorFn>(
                mustSym(gui, "_ZN7android21SurfaceComposerClient11TransactionC1ERKS1_"));
        x.txnCopyC2 = reinterpret_cast<CopyCtorFn>(
                dlsym(gui, "_ZN7android21SurfaceComposerClient11TransactionC2ERKS1_"));
        x.setPosition = reinterpret_cast<SetPositionFn>(mustSym(
                gui, "_ZN7android21SurfaceComposerClient11Transaction11setPositionERKNS_2spINS_14SurfaceControlEEEff"));
        x.show = reinterpret_cast<ShowFn>(mustSym(
                gui, "_ZN7android21SurfaceComposerClient11Transaction4showERKNS_2spINS_14SurfaceControlEEE"));
        x.setCrop = reinterpret_cast<SetCropFn>(mustSym(
                gui, "_ZN7android21SurfaceComposerClient11Transaction7setCropERKNS_2spINS_14SurfaceControlEEERKNS_4RectE"));
        x.setLayer = reinterpret_cast<SetLayerFn>(mustSym(
                gui, "_ZN7android21SurfaceComposerClient11Transaction8setLayerERKNS_2spINS_14SurfaceControlEEEi"));
        x.clientC1 = reinterpret_cast<CtorFn>(mustSym(gui, "_ZN7android21SurfaceComposerClientC1Ev"));
        x.initCheck = reinterpret_cast<InitCheckFn>(mustSym(gui, "_ZNK7android21SurfaceComposerClient9initCheckEv"));
        x.dispose = reinterpret_cast<DisposeFn>(mustSym(gui, "_ZN7android21SurfaceComposerClient7disposeEv"));

        x.txnVptr = addressPoint(mustSym(gui, kTxnVtable));
        x.dsVecVptr = addressPoint(dlsym(gui, kDisplayStateVectorVtable));

        // The executable's load base, from its entry point.
        Dl_info exeInfo;
        if (dladdr(reinterpret_cast<void*>(getauxval(AT_ENTRY)), &exeInfo) != 0) {
            x.exeBase = reinterpret_cast<uintptr_t>(exeInfo.dli_fbase);
        }
        auto inExe = [&x](const void* p) {
            Dl_info info;
            return p != nullptr && x.exeBase != 0 && dladdr(p, &info) != 0 &&
                   reinterpret_cast<uintptr_t>(info.dli_fbase) == x.exeBase;
        };
        if (exe != nullptr) {
            // dlsym on the executable's handle searches the executable first; only a definition
            // inside the executable counts (else the lookup fell through to libgui).
            const void* qTxnVtable = dlsym(exe, kTxnVtable);
            const void* qDsVecVtable = dlsym(exe, kDisplayStateVectorVtable);
            if (inExe(qTxnVtable)) {
                x.qTxnVptr = addressPoint(qTxnVtable);
            }
            if (inExe(qDsVecVtable)) {
                x.qDsVecVptr = addressPoint(qDsVecVtable);
            }
        }
        LOG_ALWAYS_FATAL_IF(x.qTxnVptr == nullptr,
                            "the executable does not export the Android 10 Transaction vtable: "
                            "this shim is only for FYT's nativecamera");
        ALOGI("libgui shim active (exe base %#" PRIxPTR ")", x.exeBase);
        return x;
    }();
    return r;
}

bool calledFromExe(const void* returnAddress) {
    Dl_info info;
    return dladdr(returnAddress, &info) != 0 &&
           reinterpret_cast<uintptr_t>(info.dli_fbase) == real().exeBase;
}

const void* vptrOf(const void* object) {
    return *static_cast<const void* const*>(object);
}

// Gives the shim the address of Transaction's protected mDisplayStates member.
struct TxnPeek : Txn {
    static void* displayStates(Txn* t) { return &static_cast<TxnPeek*>(t)->mDisplayStates; }
};

// After a real Android 14 Transaction constructor ran: if the dynamic linker bound libgui's
// vtable references to nativecamera's Android 10 copies, put libgui's vtables back.
void fixTxnVtables(void* object) {
    const Real& r = real();
    void** vptr = static_cast<void**>(object);
    if (*vptr == r.qTxnVptr) {
        *vptr = const_cast<void*>(r.txnVptr);
    }
    if (r.qDsVecVptr != nullptr && r.dsVecVptr != nullptr) {
        void** dsVptr = static_cast<void**>(TxnPeek::displayStates(static_cast<Txn*>(object)));
        if (*dsVptr == r.qDsVecVptr) {
            *dsVptr = const_cast<void*>(r.dsVecVptr);
        }
    }
}

// ---------------------------------------------------------------------------------------------
// Android 10 Transaction objects -> real Android 14 Transactions
// ---------------------------------------------------------------------------------------------

struct QTxnEntry {
    int64_t generation;
    std::unique_ptr<Txn> txn;
};

std::mutex gTxnMutex;
std::unordered_map<const void*, QTxnEntry> gTxns;  // keyed by the Android 10 object's address
int64_t gNextGeneration = 1;

// The Android 10 inline destructor can't be intercepted, so entries are never erased. A new
// Android 10 object at the same address (the inline constructor stored -1 in the cookie slot)
// replaces the old entry. The table holds at most one entry per address nativecamera ever used.
Txn* txnFor(void* qTxn) {
    int64_t* cookie = reinterpret_cast<int64_t*>(static_cast<char*>(qTxn) + kQTxnCookieOffset);
    std::lock_guard<std::mutex> lock(gTxnMutex);
    auto it = gTxns.find(qTxn);
    if (it != gTxns.end() && *cookie != kQTxnFreshCookie && *cookie == it->second.generation) {
        return it->second.txn.get();
    }
    QTxnEntry entry{gNextGeneration++, std::make_unique<Txn>()};
    *cookie = entry.generation;
    Txn* txn = entry.txn.get();
    gTxns[qTxn] = std::move(entry);
    return txn;
}

// An Android 10 Transaction: nativecamera's own vtable and called from nativecamera. A libgui
// Transaction that still has the Android 10 vtable (constructor not intercepted) is fixed here.
bool isQTxn(void* object, const void* returnAddress) {
    if (vptrOf(object) != real().qTxnVptr) {
        return false;
    }
    if (calledFromExe(returnAddress)) {
        return true;
    }
    ALOGW("libgui Transaction %p had nativecamera's vtable; fixed", object);
    fixTxnVtables(object);
    return false;
}

// ---------------------------------------------------------------------------------------------
// SurfaceComposerClient in nativecamera's 72-byte allocation
// ---------------------------------------------------------------------------------------------

const void* gQClientVptr = nullptr;

class QClient final : public RefBase {
  public:
    QClient() { gQClientVptr = vptrOf(this); }
    sp<SurfaceComposerClient> client;

  private:
    // Android 10 connected to SurfaceFlinger in onFirstRef too; the real client does it in its
    // own onFirstRef when the sp below takes the first reference.
    void onFirstRef() override { client = sp<SurfaceComposerClient>::make(); }
};
static_assert(sizeof(QClient) <= kQClientAllocSize, "QClient must fit nativecamera's allocation");

QClient* asQClient(const void* object) {
    return (gQClientVptr != nullptr && vptrOf(object) == gQClientVptr)
            ? static_cast<QClient*>(const_cast<RefBase*>(static_cast<const RefBase*>(object)))
            : nullptr;
}

SurfaceComposerClient* realClient(void* object) {
    if (QClient* q = asQClient(object)) {
        return q->client.get();
    }
    return static_cast<SurfaceComposerClient*>(object);
}

std::vector<PhysicalDisplayId> displayIds() {
    return SurfaceComposerClient::getPhysicalDisplayIds();
}

__attribute__((constructor)) void dropPreloadForChildren() {
    // Keep LD_PRELOAD out of anything nativecamera might start.
    unsetenv("LD_PRELOAD");
}

}  // namespace

// =============================================================================================
// Exported symbols. Each asm label is the exact mangled name nativecamera imports from libgui
// (see README.md), or a libgui constructor the shim has to wrap.
// =============================================================================================

// ---- SurfaceComposerClient --------------------------------------------------------------------

// android::SurfaceComposerClient::SurfaceComposerClient()
SHIM_EXPORT void shim_SurfaceComposerClient_ctor(void* self)
        __asm__("_ZN7android21SurfaceComposerClientC1Ev");
void shim_SurfaceComposerClient_ctor(void* self) {
    if (calledFromExe(__builtin_return_address(0))) {
        new (self) QClient();
        return;
    }
    real().clientC1(self);
}

// android::SurfaceComposerClient::initCheck() const
SHIM_EXPORT status_t shim_SurfaceComposerClient_initCheck(const void* self)
        __asm__("_ZNK7android21SurfaceComposerClient9initCheckEv");
status_t shim_SurfaceComposerClient_initCheck(const void* self) {
    if (QClient* q = asQClient(self)) {
        return q->client != nullptr ? real().initCheck(q->client.get()) : NO_INIT;
    }
    return real().initCheck(self);
}

// android::SurfaceComposerClient::dispose()
SHIM_EXPORT void shim_SurfaceComposerClient_dispose(void* self)
        __asm__("_ZN7android21SurfaceComposerClient7disposeEv");
void shim_SurfaceComposerClient_dispose(void* self) {
    if (QClient* q = asQClient(self)) {
        if (q->client != nullptr) {
            real().dispose(q->client.get());
        }
        return;
    }
    real().dispose(self);
}

// android::SurfaceComposerClient::createSurface(String8 const&, unsigned int, unsigned int, int,
//         unsigned int, SurfaceControl*, LayerMetadata)    [Android 10]
SHIM_EXPORT sp<SurfaceControl> shim_SurfaceComposerClient_createSurface(
        void* self, const String8& name, uint32_t w, uint32_t h, PixelFormat format, uint32_t flags,
        SurfaceControl* parent, LayerMetadata metadata)
        __asm__("_ZN7android21SurfaceComposerClient13createSurfaceERKNS_7String8EjjijPNS_14SurfaceControlENS_13LayerMetadataE");
sp<SurfaceControl> shim_SurfaceComposerClient_createSurface(void* self, const String8& name,
                                                            uint32_t w, uint32_t h,
                                                            PixelFormat format, uint32_t flags,
                                                            SurfaceControl* parent,
                                                            LayerMetadata metadata) {
    SurfaceComposerClient* client = realClient(self);
    if (client == nullptr) {
        ALOGE("createSurface: no SurfaceFlinger connection");
        return nullptr;
    }
    const sp<IBinder> parentHandle = parent != nullptr ? parent->getHandle() : nullptr;
    return client->createSurface(name, w, h, format, static_cast<int32_t>(flags), parentHandle,
                                 metadata, nullptr);
}

// android::SurfaceComposerClient::getInternalDisplayToken()    [Android 10, static]
SHIM_EXPORT sp<IBinder> shim_SurfaceComposerClient_getInternalDisplayToken()
        __asm__("_ZN7android21SurfaceComposerClient23getInternalDisplayTokenEv");
sp<IBinder> shim_SurfaceComposerClient_getInternalDisplayToken() {
    // SurfaceFlinger lists the default (internal) display first (getPhysicalDisplayIdsLocked).
    const std::vector<PhysicalDisplayId> ids = displayIds();
    if (ids.empty()) {
        ALOGE("getInternalDisplayToken: no physical display");
        return nullptr;
    }
    return SurfaceComposerClient::getPhysicalDisplayToken(ids.front());
}

// android::SurfaceComposerClient::getDisplayInfo(sp<IBinder> const&, DisplayInfo*)
//         [Android 10, static]
SHIM_EXPORT status_t shim_SurfaceComposerClient_getDisplayInfo(const sp<IBinder>& display,
                                                               QDisplayInfo* info)
        __asm__("_ZN7android21SurfaceComposerClient14getDisplayInfoERKNS_2spINS_7IBinderEEEPNS_11DisplayInfoE");
status_t shim_SurfaceComposerClient_getDisplayInfo(const sp<IBinder>& display,
                                                   QDisplayInfo* info) {
    if (display == nullptr || info == nullptr) {
        return BAD_VALUE;
    }
    // Active mode: resolution is already swapped for a 90/270 install orientation, as Android 10
    // swapped w/h for the primary display orientation.
    android::ui::DisplayMode mode;
    status_t err = SurfaceComposerClient::getActiveDisplayMode(display, &mode);
    if (err != NO_ERROR) {
        ALOGE("getDisplayInfo: getActiveDisplayMode failed: %d", err);
        return err;
    }
    info->w = static_cast<uint32_t>(mode.resolution.width);
    info->h = static_cast<uint32_t>(mode.resolution.height);
    info->xdpi = mode.xDpi;
    info->ydpi = mode.yDpi;
    info->fps = mode.peakRefreshRate;
    info->appVsyncOffset = mode.appVsyncOffset;
    info->presentationDeadline = mode.presentationDeadline;

    // Current rotation and layer-stack size. ui::Rotation 0..3 = Android 10 eOrientation 0..3.
    android::ui::DisplayState state;
    if (SurfaceComposerClient::getDisplayState(display, &state) == NO_ERROR) {
        info->orientation = static_cast<uint8_t>(state.orientation);
        info->viewportW = static_cast<uint32_t>(state.layerStackSpaceRect.width);
        info->viewportH = static_cast<uint32_t>(state.layerStackSpaceRect.height);
    } else {
        info->orientation = 0;
        info->viewportW = info->w;
        info->viewportH = info->h;
    }

    // Density (already divided by 160 on both versions) and secure flag.
    info->density = 0.f;
    info->secure = true;  // Android 10 reported every physical display as secure
    for (const PhysicalDisplayId& id : displayIds()) {
        if (SurfaceComposerClient::getPhysicalDisplayToken(id) != display) {
            continue;
        }
        android::ui::StaticDisplayInfo staticInfo;
        if (SurfaceComposerClient::getStaticDisplayInfo(static_cast<int64_t>(id.value),
                                                        &staticInfo) == NO_ERROR) {
            info->density = staticInfo.density;
            info->secure = staticInfo.secure;
        }
        break;
    }
    ALOGI("getDisplayInfo: %ux%u orientation %u density %.2f fps %.1f", info->w, info->h,
          info->orientation, info->density, info->fps);
    return NO_ERROR;
}

// ---- android::LayerMetadata (Android 10 name of android::gui::LayerMetadata) -------------------
//
// nativecamera builds the createSurface metadata argument itself: a 48-byte stack temporary
// (sp+0xbb0), constructed with the imported android::LayerMetadata::LayerMetadata() and destroyed
// by its own inline destructor, which stores &vtable[2] (vtable taken from the GOT, a GLOB_DAT
// relocation, no COPY relocation) into the object and then destroys the map at +8 inline. It
// makes no virtual call on the object. On 14 the class moved to android::gui with the same
// members, so the shim constructs a real android::gui::LayerMetadata in the temporary; the
// createSurface shim then receives a real 14 object. See README.md.

using GuiLayerMetadata = android::gui::LayerMetadata;

// Android 10 layout (from nativecamera: 48-byte stack slot, map at +8, libc++ __hash_table with its
// first node at +0x10 of the map) == Android 14 layout. If any of these fails, don't build: the
// constructor below and the createSurface shim would then need a conversion.
static_assert(sizeof(GuiLayerMetadata) == 48, "gui::LayerMetadata size differs from Android 10's");
static_assert(alignof(GuiLayerMetadata) == 8, "gui::LayerMetadata alignment differs from Android 10's");
static_assert(sizeof(std::unordered_map<uint32_t, std::vector<uint8_t>>) == 40,
              "libc++ unordered_map size differs from Android 10's");

namespace {
// vtable slots of android::gui::LayerMetadata on 14: offset-to-top, typeinfo, D1, D0,
// writeToParcel, readFromParcel, getStability (Parcelable added getStability after Android 10,
// whose LayerMetadata vtable had 6). The exported object is sized for 14's 7.
constexpr size_t kGuiLayerMetadataVtableSlots = 7;
}  // namespace

// vtable for android::LayerMetadata. nativecamera only takes its address (GOT) and writes
// &vtable[2] into an object it is destroying; nothing calls through it. Filled at load time with a
// copy of libgui's android::gui::LayerMetadata vtable, so an object carrying it is still a valid
// 14 LayerMetadata.
// Writable data (filled below), STT_OBJECT, 56 bytes. nativecamera has no COPY relocation for it,
// so its size is not fixed by the executable.
extern "C" __attribute__((used, visibility("default"))) void*
        shim_q_LayerMetadata_vtable[kGuiLayerMetadataVtableSlots] __asm__("_ZTVN7android13LayerMetadataE") = {};

namespace {
// Runs when the preloaded shim is initialised: after libgui (a dependency of the shim), before
// nativecamera's own code.
__attribute__((constructor)) void fillQLayerMetadataVtable() {
    const void* vtable = dlsym(RTLD_DEFAULT, "_ZTVN7android3gui13LayerMetadataE");
    if (vtable == nullptr) {
        // Not exported: read the vtable from a real object (vptr is &vtable[2]).
        GuiLayerMetadata probe;
        vtable = static_cast<const char*>(vptrOf(&probe)) - kVtableAddressPoint;
    }
    memcpy(shim_q_LayerMetadata_vtable, vtable, sizeof(shim_q_LayerMetadata_vtable));
}
}  // namespace

// android::LayerMetadata::LayerMetadata()    [Android 10; android::gui::LayerMetadata on 14]
SHIM_EXPORT void shim_LayerMetadata_C1(void* self) __asm__("_ZN7android13LayerMetadataC1Ev");
void shim_LayerMetadata_C1(void* self) {
    new (self) GuiLayerMetadata();
}

SHIM_EXPORT void shim_LayerMetadata_C2(void* self) __asm__("_ZN7android13LayerMetadataC2Ev");
void shim_LayerMetadata_C2(void* self) {
    new (self) GuiLayerMetadata();
}

// ---- SurfaceControl ---------------------------------------------------------------------------

// android::SurfaceControl::getSurface() const    [Android 10; non-const on 14]
SHIM_EXPORT sp<Surface> shim_SurfaceControl_getSurface(const SurfaceControl* self)
        __asm__("_ZNK7android14SurfaceControl10getSurfaceEv");
sp<Surface> shim_SurfaceControl_getSurface(const SurfaceControl* self) {
    return const_cast<SurfaceControl*>(self)->getSurface();
}

// ---- Transaction constructors (libgui's own, wrapped to fix the vtable) -----------------------

SHIM_EXPORT void shim_Transaction_C1(void* self)
        __asm__("_ZN7android21SurfaceComposerClient11TransactionC1Ev");
void shim_Transaction_C1(void* self) {
    real().txnC1(self);
    fixTxnVtables(self);
}

SHIM_EXPORT void shim_Transaction_C2(void* self)
        __asm__("_ZN7android21SurfaceComposerClient11TransactionC2Ev");
void shim_Transaction_C2(void* self) {
    LOG_ALWAYS_FATAL_IF(real().txnC2 == nullptr, "libgui has no Transaction C2 constructor");
    real().txnC2(self);
    fixTxnVtables(self);
}

SHIM_EXPORT void shim_Transaction_copy_C1(void* self, const void* other)
        __asm__("_ZN7android21SurfaceComposerClient11TransactionC1ERKS1_");
void shim_Transaction_copy_C1(void* self, const void* other) {
    real().txnCopyC1(self, other);
    fixTxnVtables(self);
}

SHIM_EXPORT void shim_Transaction_copy_C2(void* self, const void* other)
        __asm__("_ZN7android21SurfaceComposerClient11TransactionC2ERKS1_");
void shim_Transaction_copy_C2(void* self, const void* other) {
    LOG_ALWAYS_FATAL_IF(real().txnCopyC2 == nullptr, "libgui has no Transaction C2 copy constructor");
    real().txnCopyC2(self, other);
    fixTxnVtables(self);
}

// ---- Transaction methods nativecamera calls ----------------------------------------------------

// Transaction::setPosition(sp<SurfaceControl> const&, float, float)
SHIM_EXPORT void* shim_Transaction_setPosition(void* self, const sp<SurfaceControl>& sc, float x,
                                               float y)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction11setPositionERKNS_2spINS_14SurfaceControlEEEff");
void* shim_Transaction_setPosition(void* self, const sp<SurfaceControl>& sc, float x, float y) {
    if (isQTxn(self, __builtin_return_address(0))) {
        real().setPosition(txnFor(self), sc, x, y);
        return self;
    }
    return real().setPosition(self, sc, x, y);
}

// Transaction::show(sp<SurfaceControl> const&)
SHIM_EXPORT void* shim_Transaction_show(void* self, const sp<SurfaceControl>& sc)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction4showERKNS_2spINS_14SurfaceControlEEE");
void* shim_Transaction_show(void* self, const sp<SurfaceControl>& sc) {
    if (isQTxn(self, __builtin_return_address(0))) {
        real().show(txnFor(self), sc);
        return self;
    }
    return real().show(self, sc);
}

// Transaction::setCrop(sp<SurfaceControl> const&, Rect const&)
// Android 10's setCrop set eCropChanged, which only BufferStateLayer applied; nativecamera's layer
// was a BufferQueue layer, so on the stock system this call changed nothing. Android 14 layers are
// all buffer-state layers and would apply it, so the Android 10 path keeps it a no-op.
SHIM_EXPORT void* shim_Transaction_setCrop(void* self, const sp<SurfaceControl>& sc,
                                           const Rect& crop)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction7setCropERKNS_2spINS_14SurfaceControlEEERKNS_4RectE");
void* shim_Transaction_setCrop(void* self, const sp<SurfaceControl>& sc, const Rect& crop) {
    if (isQTxn(self, __builtin_return_address(0))) {
        (void)txnFor(self);
        return self;
    }
    return real().setCrop(self, sc, crop);
}

// Transaction::setLayer(sp<SurfaceControl> const&, int)
SHIM_EXPORT void* shim_Transaction_setLayer(void* self, const sp<SurfaceControl>& sc, int32_t z)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction8setLayerERKNS_2spINS_14SurfaceControlEEEi");
void* shim_Transaction_setLayer(void* self, const sp<SurfaceControl>& sc, int32_t z) {
    if (isQTxn(self, __builtin_return_address(0))) {
        real().setLayer(txnFor(self), sc, z);
        return self;
    }
    return real().setLayer(self, sc, z);
}

// Transaction::setSize(sp<SurfaceControl> const&, unsigned int, unsigned int)    [Android 10]
// Android 14 has only an inline no-op. On Android 10 a resize made the layer's BufferQueue hand
// out buffers of the new size; the Android 14 equivalent is the default buffer size of the
// SurfaceControl's BLASTBufferQueue.
SHIM_EXPORT void* shim_Transaction_setSize(void* self, const sp<SurfaceControl>& sc, uint32_t w,
                                           uint32_t h)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction7setSizeERKNS_2spINS_14SurfaceControlEEEjj");
void* shim_Transaction_setSize(void* self, const sp<SurfaceControl>& sc, uint32_t w, uint32_t h) {
    if (sc != nullptr && vptrOf(self) == real().qTxnVptr) {
        sc->updateDefaultBufferSize(w, h);
    }
    return self;
}

// Transaction::apply(bool)    [Android 10]
SHIM_EXPORT status_t shim_Transaction_apply(void* self, bool synchronous)
        __asm__("_ZN7android21SurfaceComposerClient11Transaction5applyEb");
status_t shim_Transaction_apply(void* self, bool synchronous) {
    if (vptrOf(self) == real().qTxnVptr) {
        // Android 14 apply() also clears the Transaction, like Android 10's did.
        return txnFor(self)->apply(synchronous, /*oneWay=*/false);
    }
    return static_cast<Txn*>(self)->apply(synchronous, /*oneWay=*/false);
}
