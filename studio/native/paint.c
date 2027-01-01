/* The slowest part of drawing shapes for an export, in C: laying colours over each other, one pixel at a time.

   studio/shapes.py has the same sums in Python (Canvas), used when this has not been built. The two must give exactly
   the same picture: change them together. tests/test_native.py compares them.

   scripts/build_native.py turns this file into a library. It uses nothing but plain C, so there is nothing to install. */

#include <stdint.h>

#ifdef _WIN32
#define SHARED __declspec(dllexport)
#else
#define SHARED __attribute__((visibility("default")))
#endif

/* Raise this number, and VERSION in __init__.py, when a function below changes what it takes. */
SHARED int paint_version(void) { return 1; }

/* Colour a picture through a mask. `pixels` is the whole picture, `width` pixels wide, four numbers a pixel. The mask's
   corner is at left, top; only the part from x0, y0 up to x1, y1 is coloured, and that must lie inside both. */
SHARED void paint_lay(float *pixels, int width, const uint8_t *mask, int mask_width, int x0, int y0, int x1, int y1,
                      int left, int top, float solid, float red, float green, float blue) {
    for (int y = y0; y < y1; y++) {
        float *p = pixels + 4 * ((int64_t)y * width + x0);
        const uint8_t *m = mask + (int64_t)(y - top) * mask_width + (x0 - left);
        for (int x = x0; x < x1; x++, p += 4, m++) {
            if (!*m) continue; /* nothing here: most of a mask is empty */
            float a = (float)*m * solid, rest = 1.0f - a;
            p[0] = p[0] * rest + a * red;
            p[1] = p[1] * rest + a * green;
            p[2] = p[2] * rest + a * blue;
            p[3] = p[3] * rest + a * 255.0f;
        }
    }
}

static uint8_t whole(float v) {
    v += 0.5f;
    return v <= 0.0f ? 0 : v >= 255.0f ? 255 : (uint8_t)v;
}

/* Turn one part of that picture into ordinary see-through colours (RGBA). `out` starts out empty (all zero). */
SHARED void paint_rgba(const float *pixels, uint8_t *out, int width, int x0, int y0, int x1, int y1) {
    for (int y = y0; y < y1; y++) {
        const float *p = pixels + 4 * ((int64_t)y * width + x0);
        uint8_t *q = out + 4 * ((int64_t)y * width + x0);
        for (int x = x0; x < x1; x++, p += 4, q += 4) {
            float solid = p[3];
            if (solid == 0.0f) continue;
            float k = 255.0f / (solid > 1.0f ? solid : 1.0f);
            q[0] = whole(p[0] * k);
            q[1] = whole(p[1] * k);
            q[2] = whole(p[2] * k);
            q[3] = whole(solid);
        }
    }
}
