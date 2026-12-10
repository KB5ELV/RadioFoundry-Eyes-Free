// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The pinyin input method (CONFIG_PINYIN): a radio keypad types Latin letters, and this turns a prefix of them into
// the characters a Chinese name can hold. The tables come from tools/pinyin_table.py; this file is the search over
// them and stays small on purpose (core/ui/pinyin.c holds the walk).
//
// The editor (core/ui/ui_menus.c, text_key_fn) collects the letters into its own buffer while the mode is PINYIN, asks
// pinyin_candidates() for the characters those letters can spell, shows them on a line of their own, and writes the
// one picked as its 3-byte UTF-8 into the name.
#ifndef UI_PINYIN_H
#define UI_PINYIN_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

// A reading in a fixed field: the longest is "zhuang" (6 letters) plus its NUL, padded to 8
#define PINYIN_SYLLABLE_BYTES	8
// The most letters a reading can have before the editor stops taking them: "zhuang"
#define PINYIN_LETTERS_MAX	6

#if CONFIG_PINYIN

// One character with a reading: its code point and the index of its reading in pinyin_syllable
typedef struct {
	uint16_t cp;
	uint16_t syllable;
} pinyin_entry_t;

// The generated table (core/ui/pinyin_data.c) carries both shapes and CONFIG_PINYIN_IN_FLASH picks one: the tables in
// this image, or their address in the data flash. The order a T9 digit run walks the readings in is small enough to
// stay in the image either way (1,600 B for 400 readings): the most used character's reading first, so 64 offers 你
// before 秘.
#if CONFIG_PINYIN_IN_FLASH
extern const uint32_t pinyin_addr;
#else
extern const char pinyin_syllable[][PINYIN_SYLLABLE_BYTES];
extern const pinyin_entry_t pinyin_entry[];
#endif
extern const uint16_t pinyin_syllable_count;
extern const uint16_t pinyin_entry_count;
// The readings by how used their most frequent character is: the T9 walk's order (core/ui/pinyin.c)
extern const uint16_t pinyin_syllable_order[];

// The characters whose reading starts with `prefix`, from `from` (0 for the first page): their code points into `out`,
// up to `cap`, and the count on this page. *next is where the following page starts, or 0 when there is none.
// An empty prefix has no candidates (the editor shows the plain modes until a letter is typed).
uint16_t pinyin_candidates(const char *prefix, uint16_t from, uint16_t *out, uint16_t cap, uint16_t *next);

// T9: the same, for a run of keypad digits. A key stands for any of its letters (2 abc .. 9 wxyz), so "7464" finds
// every character whose reading starts with p/i/n/g on those keys -- ping, and qing's neighbours on other keys.
// digits[] holds 2..9, n how many. Same paging as pinyin_candidates.
uint16_t pinyin_candidates_t9(const uint8_t *digits, uint8_t n, uint16_t from, uint16_t *out, uint16_t cap,
			      uint16_t *next);

// The readings a run of keypad digits can spell, in the bar's order (a reading exactly as long as the run first, then
// the ones the run only begins, each most used character's first). One run usually spells several -- 7464 is ping and
// qing -- and the editor lets the user pick one before it shows that reading's characters. `out` holds indices into
// pinyin_syllable (what pinyin_syllable_text() and pinyin_candidates_reading() take), up to `cap`, and *next is where
// the following page starts, or 0 when there is none.
uint16_t pinyin_readings_t9(const uint8_t *digits, uint8_t n, uint16_t from, uint16_t *out, uint16_t cap,
			    uint16_t *next);

// A reading's letters, NUL terminated, into `out` (PINYIN_SYLLABLE_BYTES bytes)
void pinyin_syllable_text(uint16_t syllable, char *out);

// The characters of one reading, most used first: what the bar offers once a reading is picked. Same paging as
// pinyin_candidates.
uint16_t pinyin_candidates_reading(uint16_t syllable, uint16_t from, uint16_t *out, uint16_t cap, uint16_t *next);

// How many characters the whole GB2312 set has a reading for: the size of the table, for tests and the UI's counts
uint16_t pinyin_count(void);

#endif

#endif
