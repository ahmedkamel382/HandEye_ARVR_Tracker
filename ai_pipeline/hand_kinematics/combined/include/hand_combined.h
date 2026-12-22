#ifndef HAND_COMBINED_H
#define HAND_COMBINED_H

#include <stddef.h>
#include <stdint.h>
#include "hand_index_tracker.h"

#ifdef __cplusplus
extern "C" {
#endif

#define HAND_COMBINED_ABI_VERSION 1u

#if defined(_WIN32)
#  if defined(HAND_INDEX_TRACKER_BUILD)
#    define HAND_COMBINED_API __declspec(dllexport)
#  else
#    define HAND_COMBINED_API __declspec(dllimport)
#  endif
#  define HAND_COMBINED_CALL __cdecl
#else
#  if defined(HAND_INDEX_TRACKER_BUILD)
#    define HAND_COMBINED_API __attribute__((visibility("default")))
#  else
#    define HAND_COMBINED_API
#  endif
#  define HAND_COMBINED_CALL
#endif

/* Hand choice: AUTO = first detected, LEFT/RIGHT = MediaPipe handedness in the
 * mirrored (selfie) view. Gesture and tracking can be assigned to different hands. */
typedef enum hand_combined_hand_choice {
    HAND_COMBINED_AUTO = 0,
    HAND_COMBINED_LEFT = 1,
    HAND_COMBINED_RIGHT = 2
} hand_combined_hand_choice;

typedef struct hand_combined_config {
    uint32_t struct_size;
    uint32_t abi_version;
    const char* python_dir;          /* folder with combined_hands.py + hand_features.py */
    const char* site_packages_dir;   /* venv Lib\site-packages with numpy/cv2/mediapipe */
    const char* model_path;          /* hand_landmarker.task */
    float tracking_region[4];        /* (left, top, right, bottom), normalized */
    float smoothing_alpha;           /* (0, 1] */
    float min_hand_detection_confidence;
    float min_hand_presence_confidence;
    float min_tracking_confidence;
    int32_t gesture_hand;            /* AUTO/LEFT/RIGHT */
    int32_t tracking_hand;           /* AUTO/LEFT/RIGHT */
    double rejection_threshold;      /* host-side no_gesture rejection, e.g. 0.75 */
    int32_t debounce_frames;         /* consecutive frames for a gesture label change */
} hand_combined_config;

typedef struct hand_combined_result {
    uint32_t struct_size;
    int32_t gesture_valid;           /* 1 when the gesture hand produced 24 features */
    double p[7];                     /* raw class probabilities, IDs 0..6 */
    int32_t gesture_label;           /* -1 when rejected/invalid, else 0..6 */
    double gesture_confidence;       /* probability of gesture_label */
    int32_t gesture_hand;            /* 0 none, 1 left, 2 right */
    int32_t pointer_valid;
    double x, y;                     /* region-mapped + EMA-smoothed pointer */
    double camera_x, camera_y;       /* raw landmark 8, mirrored frame */
    int32_t tracking_hand;           /* 0 none, 1 left, 2 right */
    int32_t status;                  /* HAND_INDEX_STATUS_* */
} hand_combined_result;

typedef struct hand_index_tracker hand_combined_tracker;

HAND_COMBINED_API const char* HAND_COMBINED_CALL hand_combined_version(void);
HAND_COMBINED_API uint32_t HAND_COMBINED_CALL hand_combined_abi_version(void);
HAND_COMBINED_API const char* HAND_COMBINED_CALL hand_combined_error_string(hand_index_error error);

HAND_COMBINED_API void HAND_COMBINED_CALL hand_combined_config_default(hand_combined_config* config);
HAND_COMBINED_API void HAND_COMBINED_CALL hand_combined_result_init(hand_combined_result* result);

HAND_COMBINED_API hand_index_error HAND_COMBINED_CALL hand_combined_create(
    const hand_combined_config* config,
    hand_combined_tracker** out_tracker,
    char* error_message,
    size_t error_message_capacity);

HAND_COMBINED_API hand_index_error HAND_COMBINED_CALL hand_combined_process_bgr(
    hand_combined_tracker* tracker,
    const uint8_t* bgr_data,
    int32_t width,
    int32_t height,
    int32_t stride_bytes,
    hand_combined_result* out_result,
    char* error_message,
    size_t error_message_capacity);

/* Offline/test helper: classify 24 float64 features with the compiled-in S5
 * forest, bypassing Python/MediaPipe. Same math as hand_gesture_7class_s5.dll. */
HAND_COMBINED_API hand_index_error HAND_COMBINED_CALL hand_combined_predict_features(
    const double* features,
    int32_t feature_count,
    double* out_probabilities,
    char* error_message,
    size_t error_message_capacity);

HAND_COMBINED_API void HAND_COMBINED_CALL hand_combined_destroy(hand_combined_tracker* tracker);

#ifdef __cplusplus
}
#endif

#endif
