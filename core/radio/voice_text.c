// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Text to voice pack entries (voice_text.h, docs/spec/voice-prompts.md 4)
#include "radio/voice_text.h"

#include <string.h>

static bool is_space(char c)
{
	return c == ' ' || c == '\t' || c == '\n' || c == '\r';
}

static bool is_digit(char c)
{
	return c >= '0' && c <= '9';
}

static bool is_alpha(char c)
{
	return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

static char lower(char c)
{
	return c >= 'A' && c <= 'Z' ? (char)(c - 'A' + 'a') : c;
}

char voice_unaccent(char c)
{
	static const char latin1[] = "AAAAAAACEEEEIIIIDNOOOOO\0OUUUUY\0S" "AAAAAAACEEEEIIIIDNOOOOO\0OUUUUY\0Y";
	return (uint8_t)c >= 0xC0u ? latin1[(uint8_t)c - 0xC0u] : c;
}

// A three-byte UTF-8 character at p (a Chinese catalog's or name's), told from Latin-1 as the text layer does (gfx.c)
static bool is_wide(const char *p)
{
	return ((uint8_t)p[0] & 0xF0u) == 0xE0u && ((uint8_t)p[1] & 0xC0u) == 0x80u && ((uint8_t)p[2] & 0xC0u) == 0x80u;
}

// A letter at p, an accented one too: a name has it as one Latin-1 byte
static bool is_letter(const char *p)
{
	return (uint8_t)*p >= 0xC0u ? !is_wide(p) && voice_unaccent(*p) != 0 : is_alpha(*p);
}

size_t voice_normalize(const char *s, char *out, size_t cap)
{
	size_t n = 0;
	bool space = false;
	if (cap == 0) {
		return 0;
	}
	for (; *s != 0; s++) {
		if (is_space(*s)) {
			space = n > 0;
			continue;
		}
		if (space && n + 1 < cap) {
			out[n++] = ' ';
		}
		space = false;
		if (n + 1 < cap) {
			out[n++] = lower(*s);
		}
	}
	// Trailing ':' '.' '>' and the ellipsis (UTF-8 E2 80 A6), and the spaces between them, as the screen adds them
	for (;;) {
		if (n > 0 && (out[n - 1] == ':' || out[n - 1] == '.' || out[n - 1] == '>' || out[n - 1] == ' ')) {
			n--;
		} else if (n >= 3 && (uint8_t)out[n - 3] == 0xE2u && (uint8_t)out[n - 2] == 0x80u &&
			   (uint8_t)out[n - 1] == 0xA6u) {
			n -= 3;
		} else {
			break;
		}
	}
	out[n] = 0;
	return n;
}

uint32_t voice_hash(const char *s, size_t len)
{
	uint32_t h = 0x811C9DC5u;
	for (size_t i = 0; i < len; i++) {
		h = (h ^ (uint8_t)s[i]) * 0x01000193u;
	}
	return h;
}

uint32_t voice_key(const char *s)
{
	char k[192];	// the longest catalog text with room to spare: a longer one hashes cut, and is said word by word
	return voice_hash(k, voice_normalize(s, k, sizeof k));
}

typedef struct {
	const voice_text_opts_t *o;
	voice_lookup_t lookup;
	void *ctx;
	uint32_t *out;
	size_t max, n;
} res_t;

// The entry for a key text, if the pack has it
static bool say_key(res_t *r, const char *key)
{
	uint32_t w;
	if (r->n >= r->max || !r->lookup(voice_key(key), &w, r->ctx)) {
		return false;
	}
	r->out[r->n++] = w;
	return true;
}

static const char *const phonetic[26] = {
	"alfa", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliett", "kilo", "lima",
	"mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey",
	"x-ray", "yankee", "zulu",
};

// One character spelled: a digit by its number, a letter by its name or its phonetic word
static void say_char(res_t *r, char c)
{
	c = voice_unaccent(c);
	char k[2] = { lower(c), 0 };
	if (is_alpha(c) && r->o != NULL && r->o->phonetic && say_key(r, phonetic[k[0] - 'a'])) {
		return;
	}
	if (is_digit(c) || is_alpha(c)) {
		(void)say_key(r, k);
		return;
	}
	switch (c) {
	case '+': (void)say_key(r, "plus"); break;
	case '*': (void)say_key(r, "star"); break;
	case '#': (void)say_key(r, "hash"); break;
	case '%': (void)say_key(r, "percent"); break;
	default: break;		// punctuation: a pause is in the recordings, nothing to say
	}
}

static void say_digits(res_t *r, const char *s, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		say_char(r, s[i]);
	}
}

// A whole number with an entry of its own ("100", "72"): a pack whose language doesn't build a number from its parts
// lists it (Macedonian 100 is "sto", not "eden sto"; German 72 "zweiundsiebzig")
static bool say_whole(res_t *r, unsigned v)
{
	char k[4];
	size_t n = v >= 100 ? 3 : v >= 10 ? 2 : 1;
	k[n] = 0;
	for (size_t i = n; i > 0; i--, v /= 10u) {
		k[i - 1] = (char)('0' + v % 10u);
	}
	return say_key(r, k);
}

// 0-99 as words: "7", "13", "40", "72" = "70" "2", unless the pack has "72"
static void say_small(res_t *r, unsigned v)
{
	char k[4];
	if (v >= 20 && v % 10 != 0 && say_whole(r, v)) {
		return;
	}
	if (v < 20 || v % 10 == 0) {
		k[0] = v >= 10 ? (char)('0' + v / 10) : (char)('0' + v);
		k[1] = v >= 10 ? (char)('0' + v % 10) : 0;
		k[2] = 0;
		(void)say_key(r, k);
		return;
	}
	k[0] = (char)('0' + v / 10);
	k[1] = '0';
	k[2] = 0;
	(void)say_key(r, k);
	k[0] = (char)('0' + v % 10);
	k[1] = 0;
	(void)say_key(r, k);
}

// A number: up to three digits as words ("seventy two", "three hundred five"; a whole number or its hundreds the pack
// has as one entry are said as that, say_whole), more digit by digit (an ID, a
// talkgroup). With a decimal part, a whole part of three digits or more is digit by digit too, as operators read a
// frequency ("four three eight point five"); a shorter one is a number ("twelve point five" kHz, "eighty eight point
// five" Hz); then "point" and the decimals, digit by digit, without their trailing zeros
static void say_number(res_t *r, const char *s, size_t len)
{
	size_t dot = len;
	for (size_t i = 0; i < len; i++) {
		if (s[i] == '.') {
			dot = i;
			break;
		}
	}
	size_t frac = dot < len ? len - dot - 1 : 0;
	while (frac > 0 && s[dot + frac] == '0') {
		frac--;
	}
	if (dot > 3 || (dot < len && dot == 3)) {
		say_digits(r, s, dot);
	} else {
		unsigned v = 0;
		for (size_t i = 0; i < dot; i++) {
			v = v * 10u + (unsigned)(s[i] - '0');
		}
		if (v >= 100 && say_whole(r, v)) {
			v = 0;		// the pack has the whole number
		} else if (v >= 100) {
			// The hundreds as the pack has them ("300"), else the digit and "hundred"
			if (!say_whole(r, v / 100u * 100u)) {
				char k[2] = { (char)('0' + v / 100), 0 };
				(void)say_key(r, k);
				(void)say_key(r, "hundred");
			}
			v %= 100;
			if (v != 0) {
				say_small(r, v);
			}
		} else {
			say_small(r, v);
		}
	}
	if (frac > 0) {
		(void)say_key(r, "point");
		say_digits(r, s + dot + 1, frac);
	}
}

// The longest run of two to PHRASE_MAX words from p, one space between them, that has an entry of its own ("for
// now", "color code" inside a longer text): said, and its end returned; NULL when none has
#define PHRASE_MAX	4

static const char *say_phrase(res_t *r, const char *p)
{
	const char *ends[PHRASE_MAX];
	int n = 0;
	const char *q = p;
	while (n < PHRASE_MAX) {
		const char *w = q;
		while (is_letter(q) || is_digit(*q) || ((*q == '\'' || *q == '-') && is_letter(q + 1))) {
			q++;
		}
		if (q == w) {
			break;
		}
		ends[n++] = q;
		if (*q != ' ' || !(is_letter(q + 1) || is_digit(q[1]))) {
			break;
		}
		q++;
	}
	for (int k = n; k >= 2; k--) {
		char buf[48];
		size_t len = (size_t)(ends[k - 1] - p);
		if (len >= sizeof buf) {
			continue;
		}
		memcpy(buf, p, len);
		buf[len] = 0;
		if (say_key(r, buf)) {
			return ends[k - 1];
		}
	}
	return NULL;
}

// One word of a text without an entry of its own
static void say_word(res_t *r, const char *s, size_t len)
{
	bool digits = true, letters = true;	// all digits (a number), all letters
	size_t dots = 0;
	for (size_t i = 0; i < len; i++) {
		dots += s[i] == '.';
		digits = digits && (is_digit(s[i]) || s[i] == '.');
		letters = letters && (is_letter(s + i) || s[i] == '\'' || s[i] == '-');
	}
	if (digits && dots <= 1 && is_digit(s[0])) {
		say_number(r, s, len);
		return;
	}
	// A number with letters after it, as a screen writes a value and its unit short ("7.6M", "30s", "2m"): the number,
	// then the letters as a word of their own
	if (is_digit(s[0])) {
		size_t k = 0, kdots = 0;
		while (k < len && (is_digit(s[k]) || (s[k] == '.' && k + 1 < len && is_digit(s[k + 1]) && kdots++ == 0))) {
			k++;
		}
		bool tail = k < len;
		for (size_t i = k; i < len; i++) {
			tail = tail && is_letter(s + i);
		}
		if (tail) {
			say_number(r, s, k);
			say_word(r, s + k, len - k);
			return;
		}
	}
	// A word with an entry of its own: letters ("zone"), or letters and digits that are a name ("P25", "C4FM"); a
	// callsign has none, so it is spelled below
	if (letters || !digits) {
		char k[48];
		if (len < sizeof k) {
			memcpy(k, s, len);
			k[len] = 0;
			if (say_key(r, k)) {
				return;
			}
		}
	}
	say_digits(r, s, len);		// a callsign, an unknown word: character by character
}

size_t voice_text_resolve(const char *s, const voice_text_opts_t *o, voice_lookup_t lookup, void *ctx, uint32_t *out,
			  size_t max)
{
	res_t r = { o, lookup, ctx, out, max, 0 };
	if (s == NULL || lookup == NULL) {
		return 0;
	}
	if (say_key(&r, s)) {
		return r.n;		// the whole text has its recording (a menu label, a setting's value)
	}
	const char *p = s;
	while (*p != 0 && r.n < max) {
		// A word: letters, digits, an apostrophe or hyphen inside it, a decimal point between digits
		if (is_letter(p) || is_digit(*p)) {
			const char *e = say_phrase(&r, p);
			if (e != NULL) {
				p = e;
				continue;
			}
			const char *q = p;
			while (is_letter(q) || is_digit(*q) || ((*q == '\'' || *q == '-') && is_letter(q + 1)) ||
			       (*q == '.' && q > p && is_digit(q[-1]) && is_digit(q[1]))) {
				q++;
			}
			say_word(&r, p, (size_t)(q - p));
			p = q;
		} else if (*p == '-' && is_digit(p[1]) && (p == s || is_space(p[-1]))) {
			(void)say_key(&r, "minus");	// a negative number
			p++;
		} else if (is_wide(p)) {
			p += 3;		// no letter to spell
		} else {
			say_char(&r, *p);
			p++;
		}
	}
	return r.n;
}
