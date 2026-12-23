// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Voice prompts keyed as Morse code (core/radio/voice_morse.c, docs/spec/voice-prompts.md 14): what each text a prompt
// says goes as; the Morse characters it may use (core/radio/morse.c); and the S meter the signal report reads
// (core/radio/smeter.h)
#include <stdio.h>
#include <string.h>
#include "radio/morse.h"
#include "radio/smeter.h"
#include "radio/voice_morse.h"

static int failures, checks;

#define CHECK(cond)                                                                                                \
	do {                                                                                                       \
		checks++;                                                                                          \
		if (!(cond)) {                                                                                     \
			failures++;                                                                                \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                                     \
		}                                                                                                  \
	} while (0)

static char out[VOICE_MORSE_TEXT_MAX];

// The text as voice_morse_text writes it, its length checked against the string
static const char *mt(const char *s)
{
	size_t n = voice_morse_text(s, out, sizeof out);
	if (n != strlen(out)) {
		failures++;
		printf("FAIL %s: length %zu, wrote \"%s\"\n", s, n, out);
	}
	return out;
}

static void test_text(void)
{
	// The screen's text: upper case, one space between words, what Morse lacks left out
	CHECK(strcmp(mt("Brightness  100%"), "BRIGHTNESS 100") == 0);
	CHECK(strcmp(mt("Speaker + air"), "SPEAKER + AIR") == 0);
	CHECK(strcmp(mt("A&B #1"), "AB 1") == 0);
	CHECK(strcmp(mt("  Valley "), "VALLEY") == 0);
	CHECK(strcmp(mt("Talkaround/Rev"), "TALKAROUND/REV") == 0);
	CHECK(voice_morse_text("#", out, sizeof out) == 0 && out[0] == 0);
	CHECK(voice_morse_text("", out, sizeof out) == 0);
	CHECK(voice_morse_text(NULL, out, sizeof out) == 0 && out[0] == 0);
	// Control codes, icons (0x80..0x9F) and a Chinese catalog's three-byte characters part words
	CHECK(strcmp(mt("14min\x1d" "ago"), "14MIN AGO") == 0);
	CHECK(strcmp(mt("A\x81" "B"), "A B") == 0);
	CHECK(strcmp(mt("\xe4\xb8\xad" "5W"), "5W") == 0);
	// Latin-1 letters without their accents; the signs that aren't letters left out
	CHECK(strcmp(mt("Caf\xe9 Espa\xf1" "a \xc5" "land \xdf"), "CAFE ESPANA ALAND S") == 0);
	CHECK(strcmp(mt("2\xd7" "3"), "23") == 0);
	// Numbers: a frequency's zeros at the end of its decimals dropped, an address or a version left whole
	CHECK(strcmp(mt("438.500000"), "438.5") == 0);
	CHECK(strcmp(mt("145.000"), "145") == 0);
	CHECK(strcmp(mt("-1.50"), "-1.5") == 0);
	CHECK(strcmp(mt("192.168.0.10"), "192.168.0.10") == 0);
	CHECK(strcmp(mt("v1.20a"), "V1.20A") == 0);
	// The punctuation the screen ends a word with: left out, a long character in Morse
	CHECK(strcmp(mt("Saved."), "SAVED") == 0);
	CHECK(strcmp(mt("Not delivered: send again"), "NOT DELIVERED SEND AGAIN") == 0);
	CHECK(strcmp(mt("Saving..."), "SAVING") == 0);
	CHECK(strcmp(mt("Can't transmit, No callsign set"), "CAN'T TRANSMIT NO CALLSIGN SET") == 0);
	CHECK(strcmp(mt("145."), "145") == 0);
	CHECK(strcmp(mt("Prev - Next"), "PREV - NEXT") == 0);
}

static void test_abbreviations(void)
{
	// The radio's words as operators send them
	CHECK(strcmp(mt("Power"), "PWR") == 0);
	CHECK(strcmp(mt("power"), "PWR") == 0);
	CHECK(strcmp(mt("channel 3"), "CH 3") == 0);
	CHECK(strcmp(mt("talkgroup 3100"), "TG 3100") == 0);
	CHECK(strcmp(mt("private 9991234"), "PC 9991234") == 0);
	CHECK(strcmp(mt("timeslot 2"), "TS 2") == 0);
	CHECK(strcmp(mt("color code 1"), "CC 1") == 0);
	CHECK(strcmp(mt("color 1"), "COLOR 1") == 0);		// only the whole key
	CHECK(strcmp(mt("battery 72 percent"), "BAT 72") == 0);
	CHECK(strcmp(mt("battery low"), "BAT LOW") == 0);
	CHECK(strcmp(mt("percent"), "") == 0);
	CHECK(strcmp(mt("transmit 146.52"), "TX 146.52") == 0);
	CHECK(strcmp(mt("transmit 88.5 receive 67.0"), "TX 88.5 RX 67") == 0);	// the Tone tile, a tone each side
	CHECK(strcmp(mt("Powerful"), "POWERFUL") == 0);		// a word that starts like one is not it
	// A sign joins its number: an offset, the dB over S9
	CHECK(strcmp(mt("plus 5 megahertz"), "+5 MHZ") == 0);
	CHECK(strcmp(mt("minus 600 kilohertz"), "-600 KHZ") == 0);
	CHECK(strcmp(mt("plus 30 dB"), "+30 DB") == 0);
	CHECK(strcmp(mt("plus side"), "+ SIDE") == 0);
	CHECK(strcmp(mt("-63 dBm"), "-63 DBM") == 0);
	CHECK(strcmp(mt("S9"), "S9") == 0);
	// The editor's names of the characters it types, as the characters; the same words in a text stay words
	CHECK(strcmp(mt("comma"), ",") == 0);
	CHECK(strcmp(mt("question mark"), "?") == 0);
	CHECK(strcmp(mt("at"), "@") == 0);
	CHECK(strcmp(mt("open bracket"), "(") == 0);
	CHECK(strcmp(mt("at home"), "AT HOME") == 0);
	CHECK(strcmp(mt("space"), "SPACE") == 0);
}

static void test_cut(void)
{
	char small[8];
	// What doesn't fit is cut at a word
	CHECK(voice_morse_text("ZONE LOCAL", small, sizeof small) == 4 && strcmp(small, "ZONE") == 0);
	CHECK(voice_morse_text("REPEATERS", small, sizeof small) == 0 && small[0] == 0);
	CHECK(voice_morse_text("A", small, 1) == 0 && small[0] == 0);
	// A long text: the first VOICE_MORSE_TEXT_MAX - 1 characters, cut at a word
	char line[200];
	memset(line, 0, sizeof line);
	for (int i = 0; i < 30; i++) {
		strcat(line, "ABCD ");
	}
	size_t n = voice_morse_text(line, out, sizeof out);
	CHECK(n < VOICE_MORSE_TEXT_MAX && n % 5 == 4 && out[n - 1] == 'D');
	memset(line, 0, sizeof line);
	for (int i = 0; i < 20; i++) {
		strcat(line, "ABCDEFGH ");	// 9 characters a word: the fold is full inside the eleventh
	}
	n = voice_morse_text(line, out, sizeof out);
	CHECK(n == 10 * 9 - 1 && out[n - 1] == 'H');
}

static void test_codes(void)
{
	// ITU-R M.1677-1's punctuation, as the prompts and a CW ID may send it
	CHECK(morse_code('+') == 0x2A && morse_code('@') == 0x5A && morse_code(':') == 0x78);
	CHECK(morse_code('\'') == 0x5E && morse_code('(') == 0x36 && morse_code(')') == 0x6D && morse_code('"') == 0x52);
	CHECK(morse_code('%') == 0 && morse_code('&') == 0 && morse_code('!') == 0);
	CHECK(morse_units("+", 1) == 1 + 1 + 3 + 1 + 1 + 1 + 3 + 1 + 1);
	// morse_next steps the same segments morse_poll keys on a clock
	morse_t m;
	bool key;
	uint8_t units;
	uint32_t total = 0, downs = 0;
	morse_start(&m, "PARIS", 5, MORSE_WPM_DEFAULT, 0);
	while (morse_next(&m, &key, &units)) {
		total += units;
		downs += key ? 1u : 0u;
	}
	CHECK(total == morse_units("PARIS", 5) && downs == 14);
	CHECK(!morse_next(&m, &key, &units));
}

static void test_smeter(void)
{
	uint8_t over;
	const uint32_t uhf = 438500000u, hf = 14200000u;
	// From 30 MHz up S9 is -93 dBm, 6 dB an S unit, the nearest one
	CHECK(smeter_units(-93, uhf, &over) == 9 && over == 0);
	CHECK(smeter_units(-95, uhf, &over) == 9 && over == 0);
	CHECK(smeter_units(-96, uhf, &over) == 8);
	CHECK(smeter_units(-99, uhf, &over) == 8 && over == 0);
	CHECK(smeter_units(-120, uhf, &over) == 4);
	CHECK(smeter_units(-141, uhf, &over) == 1);
	CHECK(smeter_units(-150, uhf, &over) == 0);
	// Over S9 in tens of dB, from S9 + 10
	CHECK(smeter_units(-84, uhf, &over) == 9 && over == 0);
	CHECK(smeter_units(-83, uhf, &over) == 9 && over == 10);
	CHECK(smeter_units(-63, uhf, &over) == 9 && over == 30);
	CHECK(smeter_units(0, uhf, &over) == 9 && over == SMETER_OVER_MAX_DB);
	// Below 30 MHz S9 is -73 dBm
	CHECK(smeter_units(-73, hf, &over) == 9 && over == 0);
	CHECK(smeter_units(-93, hf, &over) == 6);
	CHECK(smeter_s9_dbm(SMETER_HF_END_HZ - 1u) == SMETER_S9_HF_DBM && smeter_s9_dbm(SMETER_HF_END_HZ) == SMETER_S9_DBM);
}

// A satellite's pass (ui_satellite.c) as operators send one: AOS and LOS, EL and AZ
static void test_pass(void)
{
	CHECK(strcmp(mt("in 1 hour 23 minutes elevation 45 degrees"), "IN 1 H 23 MIN EL 45 DEG") == 0);
	CHECK(strcmp(mt("rises in 14 minutes"), "AOS 14 MIN") == 0);
	CHECK(strcmp(mt("sets in 1 minute"), "LOS 1 MIN") == 0);
	CHECK(strcmp(mt("elevation 33 degrees"), "EL 33 DEG") == 0);
	CHECK(strcmp(mt("maximum elevation 36 degrees"), "MAX EL 36 DEG") == 0);
	CHECK(strcmp(mt("azimuth 180 degrees"), "AZ 180 DEG") == 0);
	CHECK(strcmp(mt("receive 144.9988"), "RX 144.9988") == 0);
	CHECK(strcmp(mt("SO-50"), "SO-50") == 0);
}

int main(void)
{
	test_text();
	test_abbreviations();
	test_pass();
	test_cut();
	test_codes();
	test_smeter();
	printf("# voiceMorseTest %s (%d checks, %d failures)\n", failures ? "FAILED" : "PASSED", checks, failures);
	return failures ? 1 : 0;
}
