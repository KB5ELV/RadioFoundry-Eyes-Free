// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Voice prompts keyed as Morse code: text to Morse characters (voice_morse.h)
#include "config.h"
#if CONFIG_VOICE_CW	// the whole file
#include "radio/voice_morse.h"

#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "radio/morse.h"
#include "radio/voice_text.h"

// Latin-1 0xC0..0xFF without their accents. 0 for a character that isn't a letter (× ÷) or has no Latin one (Þ þ)
static const char latin1[] = "AAAAAAACEEEEIIIIDNOOOOO\0OUUUUY\0S" "AAAAAAACEEEEIIIIDNOOOOO\0OUUUUY\0Y";

typedef struct {
	const char *from, *to;
} abbr_t;

// Whole texts: the names the text editor says for the characters it types (ui_voice.c say_char), keyed as the
// character itself. Keys normalized as voice_normalize does
static const abbr_t whole[] = {
	{ "comma", "," }, { "apostrophe", "'" }, { "open bracket", "(" }, { "close bracket", ")" }, { "at", "@" },
	{ "question mark", "?" },
};

// Words of the Morse text, as operators abbreviate them on the air and the screen shows them (TG, TS, CC). "" leaves
// the word out: "72 percent" goes as 72, as "72%" does
static const abbr_t words[] = {
	{ "CHANNEL", "CH" }, { "TALKGROUP", "TG" }, { "TIMESLOT", "TS" }, { "COLOR CODE", "CC" }, { "PRIVATE", "PC" },
	{ "POWER", "PWR" }, { "BATTERY", "BAT" }, { "PERCENT", "" }, { "MEGAHERTZ", "MHZ" }, { "KILOHERTZ", "KHZ" },
	{ "TRANSMIT", "TX" }, { "RECEIVE", "RX" }, { "PLUS", "+" }, { "MINUS", "-" },
	{ "HOUR", "H" }, { "HOURS", "H" }, { "MINUTE", "MIN" }, { "MINUTES", "MIN" },
#if CONFIG_SATELLITE_TLE	// a pass (ui_satellite.c): AOS and LOS, acquisition and loss of signal
	{ "DEGREE", "DEG" }, { "DEGREES", "DEG" }, { "ELEVATION", "EL" }, { "MAXIMUM ELEVATION", "MAX EL" },
	{ "AZIMUTH", "AZ" }, { "RISES IN", "AOS" }, { "SETS IN", "LOS" },
#endif
};

// A character as Morse has it: an upper case letter, a digit or punctuation morse_code knows; ' ' for what parts
// words (a space, a control code, an icon); 0 for what is left out
static char fold(unsigned char c)
{
	if (c == ' ' || c == 0xA0u || c < 0x20u || (c >= 0x80u && c < 0xA0u)) {
		return ' ';
	}
	if (c >= 0xC0u) {
		return latin1[c - 0xC0u];
	}
	if (c >= 'a' && c <= 'z') {
		return (char)(c - 'a' + 'A');
	}
	return c < 0x80u && morse_code((char)c) != 0 ? (char)c : 0;
}

// The length of a word to key: a number with a point (438.500000, -1.50) without the zeros at the end of its
// decimals, nor the point when no decimal is left; and the punctuation the screen ends a word with ("Saved.", "Zone:",
// "Not delivered: send", "Saving...") left out, which Morse sends as long characters. A word of punctuation alone
// ("-") stays
static size_t word_len(const char *w, size_t len)
{
	while (len > 1u && (w[len - 1] == '.' || w[len - 1] == ',' || w[len - 1] == ':')) {
		len--;
	}
	size_t i = len != 0 && (w[0] == '+' || w[0] == '-') ? 1u : 0u;
	size_t first = i;
	while (i < len && w[i] >= '0' && w[i] <= '9') {
		i++;
	}
	if (i == first || i >= len || w[i] != '.') {
		return len;
	}
	size_t point = i++;
	size_t frac = i;
	while (i < len && w[i] >= '0' && w[i] <= '9') {
		i++;
	}
	if (i == frac || i != len) {
		return len;		// not a plain number: an address (192.168.0.10), a version
	}
	while (len > frac && w[len - 1] == '0') {
		len--;
	}
	return len == frac ? point : len;
}

typedef struct {
	char *p;
	size_t n, cap;
	bool full;
	bool join;		// the next word follows the last without a space (a sign before its number)
} out_t;

// A word after the ones written, a space between; none once a word didn't fit (the text is cut at a word)
static void emit(out_t *o, const char *w, size_t len)
{
	if (len == 0 || o->full) {
		return;
	}
	size_t space = o->n != 0 && !o->join ? 1u : 0u;
	if (o->n + space + len + 1u > o->cap) {
		o->full = true;
		return;
	}
	if (space != 0) {
		o->p[o->n++] = ' ';
	}
	memcpy(o->p + o->n, w, len);
	o->n += len;
	o->p[o->n] = 0;
	o->join = false;
}

size_t voice_morse_text(const char *s, char *out, size_t cap)
{
	if (cap == 0) {
		return 0;
	}
	out[0] = 0;
	if (s == NULL) {
		return 0;
	}
	out_t o = { out, 0, cap, false, false };
	char key[24];
	(void)voice_normalize(s, key, sizeof key);
	for (size_t i = 0; i < sizeof whole / sizeof whole[0]; i++) {
		if (strcmp(key, whole[i].from) == 0) {
			emit(&o, whole[i].to, strlen(whole[i].to));
			return o.n;
		}
	}
	// The text folded to Morse's characters, words one space apart
	char t[VOICE_MORSE_TEXT_MAX];
	size_t n = 0;
	const unsigned char *p = (const unsigned char *)s;
	for (; *p != 0 && n + 1u < sizeof t; p++) {
		char c;
		if (*p >= 0xE0u && *p <= 0xEFu && (p[1] & 0xC0u) == 0x80u && (p[2] & 0xC0u) == 0x80u) {
			c = ' ';	// a three-byte UTF-8 character (a Chinese catalog's, gfx.c): no Morse, it parts words
			p += 2;
		} else {
			c = fold(*p);
		}
		if (c == ' ' && (n == 0 || t[n - 1] == ' ')) {
			continue;
		}
		if (c != 0) {
			t[n++] = c;
		}
	}
	if (*p != 0 && fold(*p) != ' ') {
		while (n != 0 && t[n - 1] != ' ') {
			n--;		// full inside a word: the text is cut before it
		}
	}
	while (n != 0 && t[n - 1] == ' ') {
		n--;
	}
	t[n] = 0;
	// Word by word: an abbreviation for the longest key that starts here, else the word itself
	size_t i = 0;
	while (i < n && !o.full) {
		const abbr_t *a = NULL;
		size_t alen = 0;
		for (size_t k = 0; k < sizeof words / sizeof words[0]; k++) {
			size_t kl = strlen(words[k].from);
			if (kl > alen && strncmp(t + i, words[k].from, kl) == 0 && (t[i + kl] == ' ' || t[i + kl] == 0)) {
				a = &words[k];
				alen = kl;
			}
		}
		size_t end;
		if (a != NULL) {
			end = i + alen;
			emit(&o, a->to, strlen(a->to));
			if ((a->to[0] == '+' || a->to[0] == '-') && a->to[1] == 0 && t[end] == ' ' && t[end + 1] >= '0' &&
			    t[end + 1] <= '9') {
				o.join = true;	// "plus 5 megahertz": +5 MHZ
			}
		} else {
			end = i;
			while (end < n && t[end] != ' ') {
				end++;
			}
			emit(&o, t + i, word_len(t + i, end - i));
		}
		i = end < n ? end + 1u : n;
	}
	return o.n;
}

#endif	// CONFIG_VOICE_CW
