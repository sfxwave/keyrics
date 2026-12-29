// Copyright 2026 sfxwave
// SPDX-License-Identifier: GPL-2.0-or-later
RGB_MATRIX_EFFECT(KEYRICS_BARS)
RGB_MATRIX_EFFECT(KEYRICS_LYRICS)

#ifdef RGB_MATRIX_CUSTOM_EFFECT_IMPLS
#    include "keyrics.h"

#    define KR_IDLE_MS 1500      // no music for this long: a slow wave
#    define KR_LYRIC_IDLE_MS 5000 // no words for this long: gentle breathing
#    define KR_LETTER_MS 70      // time between letters appearing
#    define KR_MAX_ROWS 8

// ---- where the keys are: read once from the board's own LED map

static uint8_t kr_n_rows, kr_row_top[KR_MAX_ROWS], kr_x0, kr_x1;

static bool kr_is_key(uint8_t i) {
    return !(g_led_config.flags[i] & LED_FLAG_UNDERGLOW);
}

static void kr_measure(void) {
    uint8_t used[32] = {0}; // one bit per y
    kr_x0 = 255;
    for (uint8_t i = 0; i < RGB_MATRIX_LED_COUNT; i++) {
        if (!kr_is_key(i)) continue;
        used[g_led_config.point[i].y / 8] |= 1 << (g_led_config.point[i].y % 8);
        kr_x0 = MIN(kr_x0, g_led_config.point[i].x);
        kr_x1 = MAX(kr_x1, g_led_config.point[i].x);
    }
    int16_t last = -100;
    for (uint16_t y = 0; y < 256; y++) {
        if (!(used[y / 8] & (1 << (y % 8)))) continue;
        // keys a few units lower (arrows, wide keys) belong to the same row
        if ((int16_t)y - last >= 6 && kr_n_rows < KR_MAX_ROWS) {
            kr_row_top[kr_n_rows++] = y;
            last = y;
        }
    }
    if (!kr_n_rows) kr_n_rows = 1;
}

static uint8_t kr_x(uint8_t i) { // 0-224 across the keys
    uint8_t x = g_led_config.point[i].x;
    if (kr_x1 <= kr_x0 || x <= kr_x0) return 0;
    return MIN((uint16_t)(x - kr_x0) * 224 / (kr_x1 - kr_x0), 224);
}

static uint8_t kr_row(uint8_t i) { // 0 = bottom row
    uint8_t r = 0;
    while (r + 1 < kr_n_rows && g_led_config.point[i].y >= kr_row_top[r + 1]) r++;
    return kr_n_rows - 1 - r;
}

static uint8_t kr_col(uint8_t x) {
    return MIN(((uint16_t)x * KR_BANDS + 112) / 225, KR_BANDS - 1);
}

// ---- sung words, shared by both effects

static uint8_t  kr_glow[RGB_MATRIX_LED_COUNT], kr_glow_hue[RGB_MATRIX_LED_COUNT];
static uint16_t kr_word_tick;
static uint32_t kr_fade;

static void kr_update_words(bool init) {
    uint16_t now = timer_read();
    uint16_t dt  = TIMER_DIFF_16(now, kr_word_tick);
    kr_word_tick = now;
    if (init || kr.clear) {
        memset(kr_glow, 0, sizeof(kr_glow));
        kr.clear = false;
    }
    kr_fade += (uint32_t)dt * (48 + rgb_matrix_config.speed * 2);
    uint8_t fade = MIN(kr_fade >> 6, 255);
    kr_fade &= 63;
    for (uint8_t i = 0; i < RGB_MATRIX_LED_COUNT; i++) kr_glow[i] = qsub8(kr_glow[i], fade);

    if (!kr.n_letters) return;
    uint32_t elapsed = timer_elapsed32(kr.word_start);
    if (elapsed > kr.word_ms) {
        kr.n_letters = 0;
        return;
    }
    uint32_t step = MIN(KR_LETTER_MS, kr.word_ms / kr.n_letters);
    for (uint8_t k = 0; k < kr.n_letters; k++) {
        uint8_t led = kr.letters[k];
        if (led == NO_LED || led >= RGB_MATRIX_LED_COUNT || elapsed < k * step) continue;
        kr_glow[led]     = 255;
        kr_glow_hue[led] = (kr.word_no % 5) * 14; // neighbouring words get different colours
    }
}

// ---- bars

static uint8_t  kr_shown[KR_BANDS];
static uint16_t kr_bar_tick;
static uint32_t kr_fall;

static void kr_update_bars(void) {
    uint16_t now = timer_read();
    kr_fall += (uint32_t)TIMER_DIFF_16(now, kr_bar_tick) * (64 + rgb_matrix_config.speed);
    kr_bar_tick   = now;
    uint16_t fall = kr_fall >> 8;
    kr_fall &= 255;
    bool playing = timer_elapsed32(kr.last_frame) < KR_IDLE_MS;
    for (uint8_t c = 0; c < KR_BANDS; c++) {
        uint8_t target = playing ? kr.levels[c] : scale8(sin8((uint8_t)(now / 24) + c * 24), 70);
        kr_shown[c]    = target >= kr_shown[c] || kr_shown[c] - target <= fall ? target : kr_shown[c] - fall;
    }
}

// Brightness of a ripple at (x, y): a ring that widens and fades.
static uint8_t kr_ripple_at(const kr_ripple_t *r, uint8_t x, uint8_t y) {
    if (!r->strength) return 0;
    uint32_t radius = timer_elapsed32(r->t0) * r->speed / 16;
    uint16_t life   = 240 + r->width;
    if (radius > life) return 0;
    uint16_t ax   = abs((int16_t)x - r->x);
    uint16_t ay   = abs((int16_t)y - 32) * 2;
    uint16_t dist = ax > ay ? ax + ay / 2 : ay + ax / 2;
    uint16_t off  = dist > radius ? dist - radius : radius - dist;
    if (off >= r->width) return 0;
    return scale8(scale8(255 - off * 255UL / r->width, 255 - radius * 255 / life), r->strength);
}

static bool KEYRICS_BARS(effect_params_t *params) {
    RGB_MATRIX_USE_LIMITS(led_min, led_max);
    if (led_min == 0) {
        if (!kr_n_rows) kr_measure();
        kr_update_bars();
        if (kr.words_on) kr_update_words(params->init);
    }
    hsv_t base = rgb_matrix_config.hsv;
    for (uint8_t i = led_min; i < led_max; i++) {
        RGB_MATRIX_TEST_LED_FLAGS();
        uint8_t  x = kr_x(i), col = kr_col(x), row = kr_row(i);
        uint16_t height = (uint16_t)kr_shown[col] * kr_n_rows, below = row * 256;
        uint8_t  fill = height <= below ? 0 : MIN(height - below, 255);
        if (kr.curve && fill) fill = 255 - scale8(255 - fill, 255 - fill);

        uint8_t floor = scale8(base.v, kr.floor);
        hsv_t   hsv   = {base.h + col * kr.spread + row * 14, qsub8(base.s, scale8(kr.boost, scale8(fill, kr_shown[col]))), floor + scale8(base.v - floor, fill)};
        rgb_t   rgb   = rgb_matrix_hsv_to_rgb(hsv);

        for (uint8_t k = 0; k < KR_RIPPLES; k++) {
            uint8_t a = kr_ripple_at(&kr.ripples[k], x, g_led_config.point[i].y);
            if (!a) continue;
            hsv_t ring = {base.h + kr_col(kr.ripples[k].x) * kr.spread + kr.ripples[k].hue, base.s, scale8(base.v, a)};
            rgb_t add  = rgb_matrix_hsv_to_rgb(ring);
            rgb.r      = qadd8(rgb.r, add.r);
            rgb.g      = qadd8(rgb.g, add.g);
            rgb.b      = qadd8(rgb.b, add.b);
        }

        uint8_t g = kr.words_on ? kr_glow[i] : 0;
        if (g) {
            hsv_t word   = {base.h + kr.words_hue + kr_glow_hue[i] / 2, scale8(kr.words_sat, 255 - scale8(g, 90)), base.v};
            rgb_t letter = rgb_matrix_hsv_to_rgb(word);
            rgb.r        = lerp8by8(rgb.r, letter.r, g);
            rgb.g        = lerp8by8(rgb.g, letter.g, g);
            rgb.b        = lerp8by8(rgb.b, letter.b, g);
        }
        rgb_matrix_set_color(i, rgb.r, rgb.g, rgb.b);
    }
    return rgb_matrix_check_finished_leds(led_max);
}

static bool KEYRICS_LYRICS(effect_params_t *params) {
    RGB_MATRIX_USE_LIMITS(led_min, led_max);
    if (led_min == 0) kr_update_words(params->init);

    hsv_t   base  = rgb_matrix_config.hsv;
    uint8_t floor = base.v / 14;
    if (timer_elapsed32(kr.word_start) > KR_LYRIC_IDLE_MS) floor = scale8(base.v / 8, 40 + scale8(sin8(timer_read() / 16), 215));
    for (uint8_t i = led_min; i < led_max; i++) {
        RGB_MATRIX_TEST_LED_FLAGS();
        uint8_t g   = kr_glow[i];
        hsv_t   hsv = {base.h + (g ? kr_glow_hue[i] : 0), scale8(base.s, 255 - scale8(g, 70)), floor + scale8(base.v - floor, g)};
        rgb_t   rgb = rgb_matrix_hsv_to_rgb(hsv);
        rgb_matrix_set_color(i, rgb.r, rgb.g, rgb.b);
    }
    return rgb_matrix_check_finished_leds(led_max);
}
#endif
