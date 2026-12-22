#ifndef GESTURE_FOREST_INTERNAL_H
#define GESTURE_FOREST_INTERNAL_H

/* Internal view of the compiled C10 gesture forest (no exports).
 * Same model as DELIVERY\model_c10.pkl, generated with the float32-input
 * rounding fix. The C file uses an identical union Entry layout. */
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

union GestureEntry {
    int missing;
    double fvalue;
    int qvalue;
};

int32_t get_num_target(void);
void get_num_class(int32_t* out);
int32_t get_num_feature(void);
const char* get_threshold_type(void);
const char* get_leaf_output_type(void);
void predict(union GestureEntry* data, int pred_margin, double* result);

#ifdef __cplusplus
}
#endif

#endif
