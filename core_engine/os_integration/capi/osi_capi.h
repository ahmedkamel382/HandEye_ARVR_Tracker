/* C interface to the Engineer 5 OS-integration library, for the HandEye
 * tester (tester/handeye_tester.py, loaded with ctypes) and any other tool
 * that cannot link C++ directly.
 *
 * It wraps the same osi::OsController the engine uses, so a test drives the
 * real mapping, gesture, click-stabilisation and SendInput code.
 * Plain C types only; every function is safe to call with a null handle.
 * A handle must not be used by two threads at the same time (the controller
 * is not thread-safe): share one only behind a lock, as tester/osi_capi.py does.
 */
#ifndef OSI_CAPI_H
#define OSI_CAPI_H

#include <stdint.h>

#ifdef _WIN32
#define OSI_API __declspec(dllexport)
#else
#define OSI_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define OSI_CAPI_VERSION 5 /* 5: 7-class hand model, scrolling; 4: osi_filter_create_ex; 3: osi_set_clicks_enabled; 2: osi_filter_update/reset */
#define OSI_MAX_ACTIONS 8
#define OSI_MAX_EVENTS 256

/* Output modes for osi_create. */
#define OSI_OUTPUT_RECORD 0 /* events are only recorded (dry run): the mouse is never touched */
#define OSI_OUTPUT_MOUSE 1  /* events go to Windows through SendInput, and are recorded too */

/* Tracker freshness, same meaning as osi::TrackerState. */
#define OSI_TRACKED 0
#define OSI_HELD 1
#define OSI_LOST 2

/* Results of osi_filter_update, same meaning as core::FilterOutcome. */
#define OSI_FILTER_INVALID 0  /* no valid output, and the filter was reset */
#define OSI_FILTER_OK 1       /* (x, y) holds the smoothed point */
#define OSI_FILTER_REJECTED 2 /* timestamp not newer: history intact, (x, y) untouched */

/* Action types in osi_report.actions (osi::ActionType). */
#define OSI_ACTION_BUTTON_DOWN 0
#define OSI_ACTION_BUTTON_UP 1
#define OSI_ACTION_CLICK 2
#define OSI_ACTION_TOGGLE_PAUSE 3
#define OSI_ACTION_SCROLL_UP 4
#define OSI_ACTION_SCROLL_DOWN 5

/* osi_report.hand_model (osi::HandModel). */
#define OSI_HAND_MODEL_UNKNOWN 0 /* no gesture seen yet */
#define OSI_HAND_MODEL_3CLASS 1  /* states 0, 1 pinch, 2 fist */
#define OSI_HAND_MODEL_HAND7 2   /* states 0, 101..106 */

/* Event kinds from osi_drain_events (osi::SinkEvent::Kind). */
#define OSI_EVENT_MOVE 0
#define OSI_EVENT_DOWN 1
#define OSI_EVENT_UP 2
#define OSI_EVENT_CLICK 3
#define OSI_EVENT_SCROLL 4

typedef struct osi_tracker {
    int32_t has_point; /* 0 = no point this frame */
    double x;          /* normalised 0..1 */
    double y;
    int32_t state;     /* raw tracker state integer */
    int32_t tracking;  /* OSI_TRACKED / OSI_HELD / OSI_LOST */
} osi_tracker;

typedef struct osi_report {
    int32_t processed;        /* 0 = timestamp rejected */
    int32_t source;           /* 0 none, 1 hand, 2 gaze */
    int32_t has_cursor;
    int32_t cursor_x;         /* virtual-desktop pixels */
    int32_t cursor_y;
    int32_t moved;
    int32_t action_count;
    int32_t action_type[OSI_MAX_ACTIONS];
    int32_t action_button[OSI_MAX_ACTIONS]; /* 0 left, 1 right, 2 middle */
    int32_t pause_toggled;
    int32_t active;
    int32_t inhibited;
    int32_t injection_failed;
    int32_t release_pending;
    int32_t gaze_calibrating;
    int32_t hand_held;
    int32_t unknown_states;
    int32_t confirmed_hand;   /* debounced gesture after this frame */
    int32_t confirmed_eye;
    /* since version 5 */
    int32_t hand_model;            /* OSI_HAND_MODEL_* */
    int32_t confirmed_hand7;       /* 0 none, 1 palm, 2 fist, 3 dislike, 4 like, 5 peace, 6 one */
    int32_t palm_clicked;
    int32_t hand7_max_hold_fired;  /* the fist held the button too long; it was released */
    int32_t hand7_state_mismatch;  /* a state the 7-class model cannot send; buttons were released */
} osi_report;

typedef struct osi_event {
    int32_t kind;   /* OSI_EVENT_* */
    int32_t button; /* 0 left, 1 right, 2 middle */
    int32_t x;      /* pixel, for moves */
    int32_t y;      /* wheel movement, for scrolls: 120 is one notch up */
} osi_event;

typedef struct osi_rect {
    int32_t left, top, width, height;
} osi_rect;

OSI_API int32_t osi_version(void);

/* Default settings as INI text. Returns the length written (without the
 * terminator), or the length needed when `capacity` is too small. */
OSI_API int32_t osi_default_settings_ini(char* buffer, int32_t capacity);

/* Creates a controller. `settings_ini` may be NULL or empty for defaults.
 * screen_target: 0 primary monitor, 1 all monitors. Returns NULL on failure
 * and writes the reason to `error` (UTF-8) when given. */
OSI_API void* osi_create(const char* settings_ini, int32_t screen_target, int32_t output_mode,
                         char* error, int32_t error_capacity);
OSI_API void osi_destroy(void* handle);

/* Replaces the settings (INI text). Returns 1 on success; on failure the
 * controller is unchanged and the reason goes to `error`. Malformed lines
 * and bad values are reported as errors so the tester can show them; keys
 * this version does not know are skipped, so files from other versions load. */
OSI_API int32_t osi_apply_settings_ini(void* handle, const char* settings_ini, char* error,
                                       int32_t error_capacity);

OSI_API void osi_set_active(void* handle, int32_t active);
OSI_API void osi_set_inhibited(void* handle, int32_t inhibited);
OSI_API void osi_set_clicks_enabled(void* handle, int32_t enabled);
OSI_API int32_t osi_release_all(void* handle); /* 1 when no button is left down */

/* One frame. Fills `report` (may be NULL). Returns `report->processed`. */
OSI_API int32_t osi_update(void* handle, double timestamp_seconds, const osi_tracker* hand,
                           const osi_tracker* gaze, osi_report* report);

/* Copies and clears the recorded mouse events (oldest first). Returns the count. */
OSI_API int32_t osi_drain_events(void* handle, osi_event* events, int32_t capacity);

/* Mapping target and the whole virtual desktop, in pixels. */
OSI_API int32_t osi_screen_geometry(void* handle, osi_rect* target, osi_rect* desktop);

/* Current Windows cursor position. Returns 0 if unavailable. */
OSI_API int32_t osi_cursor_position(int32_t* x, int32_t* y);

/* Optional 1-Euro smoothing (Engineer 4's dsp_filter, used read-only), so the
 * tester can feed OsController the same kind of stabilised points as the
 * engine. Returns NULL when the library was built without dsp_filter. */
OSI_API void* osi_filter_create(double min_cutoff_hz, double beta, double derivative_cutoff_hz);
OSI_API void* osi_filter_create_ex(double min_cutoff_hz, double beta, double derivative_cutoff_hz,
                                   double speed_deadzone);
OSI_API void osi_filter_destroy(void* filter);
/* Filters one observation in place and says what happened (OSI_FILTER_*).
 * NaN and infinity are invalid; finite values are clamped to 0..1, as the
 * engine's DSP adapter does. (x, y) changes only for OSI_FILTER_OK. */
OSI_API int32_t osi_filter_update(void* filter, double* x, double* y, double timestamp_seconds);
OSI_API void osi_filter_reset(void* filter);
/* Filters one point in place. `valid` = 0 resets the filter (target lost).
 * Returns 1 when (x, y) holds a smoothed point, 0 when there is no output. */
OSI_API int32_t osi_filter_apply(void* filter, double* x, double* y, double timestamp_seconds,
                                 int32_t valid);

#ifdef __cplusplus
}
#endif

#endif /* OSI_CAPI_H */
