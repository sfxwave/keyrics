// Runs the real effect code from keyrics/rgb_matrix_module.inc on a computer, for the tests and the pictures.
// SPDX-License-Identifier: GPL-2.0-or-later
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "../keyrics/keyrics.h"

#define RGB_MATRIX_LED_COUNT 128
#define LED_FLAG_UNDERGLOW 2
#define NO_LED 255
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#define MAX(a, b) ((a) > (b) ? (a) : (b))
typedef struct { uint8_t h, s, v; } hsv_t;
typedef struct { uint8_t r, g, b; } rgb_t;
typedef struct { bool init; } effect_params_t;
static struct { struct { uint8_t x, y; } point[RGB_MATRIX_LED_COUNT]; uint8_t flags[RGB_MATRIX_LED_COUNT]; } g_led_config;
static struct { hsv_t hsv; uint8_t speed; } rgb_matrix_config = {{170, 255, 255}, 127};
static uint8_t  out[RGB_MATRIX_LED_COUNT][3];
static uint32_t ms;
keyrics_t kr = {.curve = 1, .spread = 6, .words_on = 1, .words_hue = 60, .words_sat = 120};

static uint16_t timer_read(void) { return ms; }
static uint32_t timer_elapsed32(uint32_t t) { return ms - t; }
#define TIMER_DIFF_16(a, b) ((uint16_t)((a) - (b)))
static uint8_t scale8(uint8_t i, uint8_t s) { return ((uint16_t)i * (1 + (uint16_t)s)) >> 8; }
static uint8_t qsub8(uint8_t a, uint8_t b) { return a > b ? a - b : 0; }
static uint8_t qadd8(uint8_t a, uint8_t b) { return a + b > 255 ? 255 : a + b; }
static uint8_t lerp8by8(uint8_t a, uint8_t b, uint8_t f) { return b > a ? a + scale8(b - a, f) : a - scale8(a - b, f); }
static uint8_t sin8(uint8_t t) { // close enough to lib8tion's
    int x = t & 127, v = x * (128 - x) * 127 / 4096;
    return t < 128 ? 128 + v : 128 - v;
}
static rgb_t rgb_matrix_hsv_to_rgb(hsv_t c) { // QMK's hsv_to_rgb
    if (!c.s) return (rgb_t){c.v, c.v, c.v};
    uint16_t h = c.h, s = c.s, v = c.v;
    uint8_t  region = h * 6 / 255, rest = (h * 2 - region * 85) * 3;
    uint8_t  p = (v * (255 - s)) >> 8, q = (v * (255 - ((s * rest) >> 8))) >> 8, t = (v * (255 - ((s * (255 - rest)) >> 8))) >> 8;
    switch (region) {
        case 6: case 0: return (rgb_t){v, t, p};
        case 1: return (rgb_t){q, v, p};
        case 2: return (rgb_t){p, v, t};
        case 3: return (rgb_t){p, q, v};
        case 4: return (rgb_t){t, p, v};
        default: return (rgb_t){v, p, q};
    }
}
static void rgb_matrix_set_color(int i, uint8_t r, uint8_t g, uint8_t b) { out[i][0] = r, out[i][1] = g, out[i][2] = b; }
#define RGB_MATRIX_USE_LIMITS(a, b) uint8_t a = 0, b = RGB_MATRIX_LED_COUNT
#define RGB_MATRIX_TEST_LED_FLAGS()
#define rgb_matrix_check_finished_leds(n) ((n) < RGB_MATRIX_LED_COUNT)
#define RGB_MATRIX_EFFECT(name)
#define RGB_MATRIX_CUSTOM_EFFECT_IMPLS
#include "../keyrics/rgb_matrix_module.inc"

void board(const uint8_t *xy, uint8_t n) { // LEDs past n are underglow, which must not disturb the rows
    memset(&g_led_config, 0, sizeof(g_led_config));
    memset(g_led_config.flags, LED_FLAG_UNDERGLOW, sizeof(g_led_config.flags));
    for (uint8_t i = 0; i < n; i++) {
        g_led_config.point[i].x = xy[2 * i], g_led_config.point[i].y = xy[2 * i + 1], g_led_config.flags[i] = 4;
    }
    kr_n_rows = kr_x1 = 0;
    ms = 100000;
}
void levels(const uint8_t *v) { memcpy(kr.levels, v, KR_BANDS); kr.last_frame = ms; }
void word(const uint8_t *leds, uint8_t n, uint16_t len) {
    memcpy(kr.letters, leds, n);
    kr.n_letters = n, kr.word_ms = len, kr.word_start = ms, kr.word_no++;
}
void ripple(uint8_t x, uint8_t strength) {
    static uint8_t next;
    kr.ripples[next++ % KR_RIPPLES] = (kr_ripple_t){ms, x, strength, 0, 8, 36};
}
void look(uint8_t floor, uint8_t spread) { kr.floor = floor, kr.spread = spread; }
int  rows(void) { return kr_n_rows; }
int  row_of(uint8_t i) { return kr_row(i); }
const uint8_t *draw(int lyrics, uint32_t step) {
    static int last = -1;
    ms += step;
    effect_params_t p = {last != lyrics};
    last = lyrics;
    if (lyrics) KEYRICS_LYRICS(&p); else KEYRICS_BARS(&p);
    return out[0];
}
