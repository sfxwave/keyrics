// Copyright 2026 sfxwave
// SPDX-License-Identifier: GPL-2.0-or-later
/*
 * keyrics: music bars and sung words on a per-key RGB keyboard.
 *
 * The computer sends 32-byte raw HID reports. 0xF0 is an id VIA doesn't use.
 *   F0 01 b0..b14             bar levels, 0-255
 *   F0 05 dh dl n k0..kn-1    a word is sung for (dh<<8|dl) ms; k = HID keycodes of its letters
 *   F0 06                     forget the word (seek, pause, new song)
 *   F0 10 boost floor curve spread           look of the bars
 *   F0 11 x strength hue speed width         a ripple starting at x (0-224)
 *   F0 12 on hue sat          words over the bars
 *   F0 02 | F0 03 mode | F0 04               status | show 1 bars or 2 lyrics | back to the old effect
 * The last three reply: F0 cmd mode version 'K' 'R' led-count. Modes set this way are not saved.
 */
#include QMK_KEYBOARD_H
#include <string.h>
#include "keyrics.h"
#include "keymap_introspection.h"
#include "raw_hid.h"

ASSERT_COMMUNITY_MODULES_MIN_API_VERSION(1, 1, 0);

#ifndef RGB_MATRIX_ENABLE
#    error "keyrics needs a keyboard with per-key RGB (RGB_MATRIX_ENABLE)"
#endif

#define KR_CMD 0xF0
#define KR_VERSION 7
#define KR_MODE_BARS RGB_MATRIX_COMMUNITY_MODULE_KEYRICS_BARS
#define KR_MODE_LYRICS RGB_MATRIX_COMMUNITY_MODULE_KEYRICS_LYRICS

keyrics_t kr = {.curve = 1, .spread = 6, .words_on = 1, .words_hue = 60, .words_sat = 120};

static uint8_t previous_mode;

static uint8_t current_mode(void) {
    if (!rgb_matrix_is_enabled()) return 0;
    uint8_t m = rgb_matrix_get_mode();
    return m == KR_MODE_BARS ? 1 : m == KR_MODE_LYRICS ? 2 : 0;
}

static void enter(uint8_t which, bool save) {
    uint8_t target = which == 2 ? KR_MODE_LYRICS : KR_MODE_BARS;
    if (!current_mode()) previous_mode = rgb_matrix_get_mode();
    if (save) {
        rgb_matrix_enable();
        rgb_matrix_mode(target);
    } else {
        rgb_matrix_enable_noeeprom();
        rgb_matrix_mode_noeeprom(target);
    }
}

static void leave(bool save) {
    uint8_t m = previous_mode;
    if (m == 0 || m == KR_MODE_BARS || m == KR_MODE_LYRICS) m = RGB_MATRIX_DEFAULT_MODE;
    if (save) {
        rgb_matrix_mode(m);
    } else {
        rgb_matrix_mode_noeeprom(m);
    }
}

// The LED under the key that types this keycode on the base layer, so other layouts work too.
static uint8_t led_for_keycode(uint8_t kc) {
    uint8_t layer = get_highest_layer(default_layer_state);
    for (uint8_t r = 0; r < MATRIX_ROWS; r++) {
        for (uint8_t c = 0; c < MATRIX_COLS; c++) {
            if (keycode_at_keymap_location(layer, r, c) == kc) return g_led_config.matrix_co[r][c];
        }
    }
    return NO_LED;
}

bool keyrics_command(uint8_t *data, uint8_t length) {
    if (length < 32 || data[0] != KR_CMD) return false;
    switch (data[1]) {
        case 0x01:
            memcpy(kr.levels, data + 2, KR_BANDS);
            kr.last_frame = timer_read32();
            return true;
        case 0x05: {
            uint8_t n = MIN(data[4], MIN(KR_MAX_LETTERS, length - 5));
            for (uint8_t i = 0; i < n; i++) kr.letters[i] = led_for_keycode(data[5 + i]);
            kr.n_letters  = n;
            kr.word_ms    = (uint16_t)data[2] << 8 | data[3];
            kr.word_start = timer_read32();
            kr.word_no++;
            return true;
        }
        case 0x06:
            kr.n_letters = 0;
            kr.clear     = true;
            return true;
        case 0x10:
            kr.boost  = data[2];
            kr.floor  = data[3];
            kr.curve  = data[4];
            kr.spread = data[5];
            return true;
        case 0x11: {
            static uint8_t next;
            kr.ripples[next] = (kr_ripple_t){.t0 = timer_read32(), .x = data[2], .strength = data[3], .hue = data[4], .speed = MAX(data[5], 1), .width = MAX(data[6], 1)};
            next             = (next + 1) % KR_RIPPLES;
            return true;
        }
        case 0x12:
            kr.words_on  = data[2];
            kr.words_hue = data[3];
            kr.words_sat = data[4];
            return true;
        case 0x02:
            break;
        case 0x03:
            enter(data[2], false);
            break;
        case 0x04:
            if (current_mode()) leave(false);
            break;
        default:
            return false;
    }
    data[2] = current_mode();
    data[3] = KR_VERSION;
    data[4] = 'K';
    data[5] = 'R';
    data[6] = RGB_MATRIX_LED_COUNT;
    raw_hid_send(data, length);
    return true;
}

#ifndef KEYRICS_CUSTOM_RAW_HID
#    ifdef VIA_ENABLE
bool via_command_kb(uint8_t *data, uint8_t length) {
    return keyrics_command(data, length);
}
#    else
void raw_hid_receive(uint8_t *data, uint8_t length) {
    keyrics_command(data, length);
}
#    endif
#endif

bool process_record_keyrics(uint16_t keycode, keyrecord_t *record) {
    uint8_t which = keycode == KEYRICS_BARS ? 1 : keycode == KEYRICS_LYRICS ? 2 : 0;
    if (which && record->event.pressed) {
        if (current_mode() == which) {
            leave(true);
        } else {
            enter(which, true);
        }
    }
    return process_record_keyrics_kb(keycode, record) && !which;
}
