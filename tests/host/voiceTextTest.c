// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Text to voice pack entries (core/radio/voice_text.c, docs/spec/voice-prompts.md 3.1, 4): the keys match
// tools/voicepack.py's, and what has no entry of its own is said from the vocabulary
#include <stdio.h>
#include <string.h>
#include "radio/voice_text.h"

static int failures, checks;

#define CHECK(cond)                                                                                                \
	do {                                                                                                       \
		checks++;                                                                                          \
		if (!(cond)) {                                                                                     \
			failures++;                                                                                \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                                     \
		}                                                                                                  \
	} while (0)

// A pack's keys: an entry's word is its index here, so a result reads back as the texts said
static const char *const pack[] = {
	"settings", "power high", "voice prompts", "zone", "channel", "talkgroup", "timeslot", "color code", "battery",
	"percent", "point", "hundred", "minus", "plus", "star", "hash", "repeater", "megahertz",
	"0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14", "15", "16", "17", "18", "19",
	"20", "30", "40", "50", "60", "70", "80", "90",
	"a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m", "n", "o", "p", "q", "r", "s", "t", "u", "v",
	"w", "x", "y", "z", "kilo", "bravo", "echo", "lima", "victor", "p25", "c4fm", "for now", "transmit", "receive",
};
#define PACK_N	(sizeof pack / sizeof pack[0])

// A language that doesn't build these from their parts (Macedonian 100 is "sto", 300 "trista"; German 72 is one
// word): its pack lists them, looked up while extra is set. With them, two names with accents
static const char *const pack_extra[] = { "100", "300", "72", "krak\xF3w", "nowa huta \xC9st" };
#define EXTRA_N	(sizeof pack_extra / sizeof pack_extra[0])
static bool extra;

static int lookups;

static bool lookup(uint32_t hash, uint32_t *word, void *ctx)
{
	(void)ctx;
	lookups++;
	for (uint32_t i = 0; i < PACK_N; i++) {
		if (voice_key(pack[i]) == hash) {
			*word = i;
			return true;
		}
	}
	for (uint32_t i = 0; extra && i < EXTRA_N; i++) {
		if (voice_key(pack_extra[i]) == hash) {
			*word = PACK_N + i;
			return true;
		}
	}
	return false;
}

// What s says, as the pack's texts joined by '|'
static const char *say(const char *s, bool phonetic)
{
	static char buf[512];
	uint32_t w[64];
	voice_text_opts_t o = { phonetic };
	size_t n = voice_text_resolve(s, &o, lookup, NULL, w, 64);
	buf[0] = 0;
	for (size_t i = 0; i < n; i++) {
		if (i > 0) {
			strcat(buf, "|");
		}
		strcat(buf, w[i] < PACK_N ? pack[w[i]] : w[i] < PACK_N + EXTRA_N ? pack_extra[w[i] - PACK_N] : "?");
	}
	return buf;
}

#define SAYS(text, want)                                                                                           \
	do {                                                                                                       \
		const char *got = say(text, false);                                                               \
		checks++;                                                                                          \
		if (strcmp(got, want) != 0) {                                                                      \
			failures++;                                                                                \
			printf("FAIL %s:%d: \"%s\" said \"%s\", want \"%s\"\n", __FILE__, __LINE__, text, got, want);   \
		}                                                                                                  \
	} while (0)

static void test_keys_match_voicepack(void)
{
	// tools/voicepack.py: fnv1a(normalize(text)), for the same texts
	CHECK(voice_key("Settings") == 0x68067b08u);
	CHECK(voice_key("  Power   High: ") == 0x3018880au);
	CHECK(voice_key("Scan\xE2\x80\xA6") == 0xece838e8u);	// "Scan..." with the ellipsis character
	CHECK(voice_key("Zone >") == 0x0390dc47u);
	CHECK(voice_key("Battery 72 percent.") == 0xa9ea0cf2u);
	CHECK(voice_key("KB5ELV") == 0xc6578308u);
	CHECK(voice_key("voice prompts") == 0x4560d09eu);
	CHECK(voice_key("Krak\xF3w") == 0x25a8aa7au);	// "Kraków" as a name field has it, one byte a letter
	char out[32];
	CHECK(voice_normalize("  A  b:\xE2\x80\xA6 > ", out, sizeof out) == 3 && strcmp(out, "a b") == 0);
	CHECK(voice_normalize("", out, sizeof out) == 0 && out[0] == 0);
	CHECK(voice_normalize("abcdef", out, 4) == 3 && strcmp(out, "abc") == 0);	// cut to the room
}

static void test_whole_texts(void)
{
	SAYS("Settings", "settings");
	SAYS("Power High:", "power high");
	SAYS("VOICE PROMPTS", "voice prompts");
	SAYS("Zone", "zone");
}

static void test_numbers_whole(void)
{
	extra = true;
	SAYS("100", "100");		// the pack's own word, not "1 hundred"
	SAYS("105", "100|5");
	SAYS("300", "300");
	SAYS("372", "300|72");
	SAYS("272", "2|hundred|72");	// no "200": the digit and "hundred", then the pack's "72"
	SAYS("72", "72");
	SAYS("74", "70|4");
	extra = false;
}

static void test_numbers(void)
{
	SAYS("7", "7");
	SAYS("13", "13");
	SAYS("40", "40");
	SAYS("72", "70|2");
	SAYS("100", "1|hundred");
	SAYS("305", "3|hundred|5");
	SAYS("3100", "3|1|0|0");			// an ID or a talkgroup: digit by digit
	SAYS("438.500", "4|3|8|point|5");		// a frequency: the whole part by digit, the zeros dropped
	SAYS("103.5", "1|0|3|point|5");
	SAYS("transmit 88.5 receive 67.0", "transmit|80|8|point|5|receive|60|7");	// the Tone tile: tones as numbers
	SAYS("12.5", "12|point|5");			// a VFO step or a bandwidth in kHz (said "one two" before)
	SAYS("6.25", "6|point|2|5");
	SAYS("446.0", "4|4|6");
	SAYS("-5", "minus|5");
	SAYS("+5", "plus|5");
	SAYS("1.2.3", "1|2|3");			// not a number: its characters
}

static void test_words_and_spelling(void)
{
	SAYS("Battery 72 percent", "battery|70|2|percent");
	SAYS("Channel 3, repeater", "channel|3|repeater");
	SAYS("KB5ELV", "k|b|5|e|l|v");			// a callsign: always spelled
	SAYS("Houston", "h|o|u|s|t|o|n");		// a word the pack doesn't have: spelled
	SAYS("talkgroup 3100", "talkgroup|3|1|0|0");
	SAYS("star * hash #", "star|star|hash|hash");
	SAYS("", "");
	// A name of letters and digits with an entry of its own is said as one (a mode said letter by letter before)
	SAYS("P25", "p25");
	SAYS("C4FM for now", "c4fm|for now");		// "for now" is one entry, not "for" and "now"
	SAYS("Set the color code to 7", "s|e|t|t|h|e|color code|t|o|7");	// the longest phrase with an entry
	SAYS("VFO: P25", "v|f|o|p25");
	// A number and its unit written short: the number, then the letters as a word
	SAYS("+7.6M", "plus|7|point|6|m");
	SAYS("30s", "30|s");
	SAYS("1.2.3", "1|2|3");				// not a number: character by character
	CHECK(strcmp(say("KB5ELV", true), "kilo|bravo|5|echo|lima|victor") == 0);
	CHECK(strcmp(say("Ka", true), "kilo|a") == 0);	// a letter without its phonetic word: its name
}

// Names from a codeplug and a translated screen: an accented letter is one Latin-1 byte
static void test_accents(void)
{
	SAYS("Krak\xF3w", "k|r|a|k|o|w");		// spelled with the plain letter, none left out
	SAYS("\xC9" "cho", "e|c|h|o");
	SAYS("\xD7\xF7", "");				// signs, not letters
	SAYS("\xE4\xB8\xAD 7", "7");			// a Chinese character: nothing to spell
	extra = true;
	SAYS("Zone Krak\xF3w", "zone|krak\xF3w");	// an entry of its own is said whole
	SAYS("KB5ELV Nowa Huta \xC9st", "k|b|5|e|l|v|nowa huta \xC9st");
	extra = false;
	CHECK(strcmp(say("\xC9", true), "echo") == 0);
	CHECK(voice_unaccent('\xF3') == 'O' && voice_unaccent('\xDE') == 0 && voice_unaccent('o') == 'o');
}

static void test_room(void)
{
	uint32_t w[3];
	CHECK(voice_text_resolve("KB5ELV", NULL, lookup, NULL, w, 3) == 3);	// stops at max
	CHECK(voice_text_resolve(NULL, NULL, lookup, NULL, w, 3) == 0);
	CHECK(voice_text_resolve("x", NULL, NULL, NULL, w, 3) == 0);
}

int main(void)
{
	test_keys_match_voicepack();
	test_whole_texts();
	test_numbers();
	test_numbers_whole();
	test_words_and_spelling();
	test_accents();
	test_room();
	printf("# voiceTextTest %s (%d checks, %d failures)\n", failures ? "FAILED" : "PASSED", checks, failures);
	return failures ? 1 : 0;
}
