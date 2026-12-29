// Copyright 2026 sfxwave
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define KR_BANDS 15
#define KR_MAX_LETTERS 24
#define KR_RIPPLES 6

typedef struct {
    uint32_t t0;
    uint8_t  x, strength, hue, speed, width;
} kr_ripple_t;

typedef struct {
    // bars
    uint8_t     levels[KR_BANDS];
    uint32_t    last_frame;
    uint8_t     boost, floor, curve, spread;
    kr_ripple_t ripples[KR_RIPPLES];
    // the word being sung
    uint8_t  letters[KR_MAX_LETTERS]; // LED of each letter
    uint8_t  n_letters;
    uint16_t word_ms;
    uint32_t word_start;
    uint8_t  word_no;
    bool     clear;
    // words drawn over the bars
    uint8_t words_on, words_hue, words_sat;
} keyrics_t;

extern keyrics_t kr;

/* Handle one raw HID report. Returns true if it was a keyrics command.
 * Only needed if you define KEYRICS_CUSTOM_RAW_HID and receive reports yourself. */
bool keyrics_command(uint8_t *data, uint8_t length);
