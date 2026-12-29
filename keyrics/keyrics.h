// Copyright 2026 sfxwave
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <stdbool.h>
#include <stdint.h>

/*
 * The protocol. Programs on the computer can include this file too: it needs nothing from QMK.
 *
 * Send raw HID reports (usage page 0xFF60, usage 0x61) of KR_REPORT_SIZE bytes, filled up with zeros:
 *   KR_COMMAND, one of kr_command_t, then what is listed there.
 * KR_CMD_STATUS, KR_CMD_SHOW and KR_CMD_HIDE are answered with
 *   KR_COMMAND, the same command, kr_show_t shown now, KR_VERSION, 'K', 'R', number of LEDs
 * A keyboard without keyrics answers 0xFF or nothing. Other programs may see the answer too, so check the first two bytes.
 */
#define KR_VERSION 7
#define KR_REPORT_SIZE 32
#define KR_COMMAND 0xF0 // an id VIA doesn't use

#define KR_BANDS 15
#define KR_MAX_LETTERS 24

typedef enum {
    KR_CMD_LEVELS          = 0x01, // KR_BANDS bar levels, 0-255, left to right. Send about 60 times a second
    KR_CMD_STATUS          = 0x02, // nothing. Answers
    KR_CMD_SHOW            = 0x03, // kr_show_t. Answers. Not saved, so it's gone after unplugging
    KR_CMD_HIDE            = 0x04, // nothing: back to the effect from before. Answers
    KR_CMD_WORD            = 0x05, // ms high byte, ms low byte, number of letters, HID keycode of each letter
    KR_CMD_FORGET_WORD     = 0x06, // nothing. After a seek, a pause or a new song
    KR_CMD_LOOK            = 0x10, // whiteness of loud bars, glow behind them, 1 for curved levels, hue step per column
    KR_CMD_RIPPLE          = 0x11, // x (0-224), strength, hue shift, speed, width
    KR_CMD_WORDS_OVER_BARS = 0x12, // 1 on or 0 off, hue shift, saturation
} kr_command_t;

typedef enum {
    KR_SHOW_OFF    = 0,
    KR_SHOW_BARS   = 1,
    KR_SHOW_LYRICS = 2,
} kr_show_t;

/* The rest is for the firmware. */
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
