// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The voice prompt player (core/radio/voice.c, docs/spec/voice-prompts.md 3, 5): a pack in a simulated flash is found
// and checked, text is looked up and read ahead, frames decode into the speaker with received audio ducked, and a
// key or a transmission stops it. And keyed as Morse code (14), with no pack
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "board.h"
#include "mbe/imbe.h"
#include "mbe/mbe_est.h"
#include "radio/beep.h"
#include "radio/morse.h"
#include "radio/voice.h"
#include "radio/voice_text.h"
#include "storage/storage.h"
#include "sim/sim_flash.h"

static int failures, checks;

#define CHECK(cond)                                                                                                \
	do {                                                                                                       \
		checks++;                                                                                          \
		if (!(cond)) {                                                                                     \
			failures++;                                                                                \
			printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);                                     \
		}                                                                                                  \
	} while (0)

void storage_lock(void) { }
void storage_unlock(void) { }
void storage_quick_lock(void) { }
void storage_quick_unlock(void) { }

static int stream_needs;
void beep_stream_need(bool shared) { (void)shared; stream_needs++; }

// The beep engine's tone generator (beep.c) as a stand-in: amp for each sample of a step with a tone, 0 for one
// without, so a test sees each element's first and last sample
static uint16_t gen_hz;		// the last tone's pitch
void beep_gen_start(beep_gen_t *g, const beep_seg_t *s, uint8_t n, int32_t amp_q15)
{
	memset(g, 0, sizeof *g);
	g->seg = s;
	g->n = n;
	g->amp = amp_q15;
	g->left = n != 0 ? (uint32_t)s->ms * (AUDIO_RATE_HZ / 1000u) : 0u;
	if (n != 0 && s->hz != 0) {
		gen_hz = s->hz;
	}
}
bool beep_gen_block(beep_gen_t *g, int16_t *pcm, unsigned count)
{
	for (unsigned k = 0; k < count; k++) {
		pcm[k] = g->left != 0 && g->seg->hz != 0 ? (int16_t)g->amp : 0;
		g->left -= g->left != 0 ? 1u : 0u;
	}
	return g->left != 0;
}

#define FLASH_SIZE	0x40000u
#define VOICE_ADDR	0x20000u
#define VOICE_SIZE	0x20000u
static band_t test_band = { .lo_hz = 10000000u, .hi_hz = 999999999u, .tx = true };
static const hal_flash_map_t map = {
	.settings_addr = 0x01000u, .settings_size = 0x02000u, .journal_addr = 0x03000u,
	.openfw_eeprom = 0, .openfw_flash = 0x08000u, .openfw_end = 0x10000u,
	.voice_addr = VOICE_ADDR, .voice_size = VOICE_SIZE,
};
const board_t board = { .name = "voice-test", .bands = &test_band, .band_count = 1u, .flash = &sim_flash };

// --- A pack, built as tools/voicepack.py builds one ---

typedef struct {
	const char *key;
	int frames;
	bool loud;		// a voiced sound, else silence frames
} entry_t;

static const entry_t entries[] = {
	{ "settings", 5, true }, { "zone", 3, false }, { "battery", 2, true }, { "percent", 2, true },
	{ "70", 1, true }, { "2", 1, true }, { "long", 30, true },
};
#define ENTRIES	(sizeof entries / sizeof entries[0])

static uint8_t loud[IMBE_BYTES];

// One voiced frame from the encoder: a buzz at 125 Hz, so it decodes to sound
static void make_loud(void)
{
	static imbe_state_t qs;
	static mbe_est_state_t est;
	static mbe_params_t p;
	static int32_t buf[MBE_BUF_WORDS];
	imbe_enc_mem_t m = { &qs, &est, &p, buf };
	int16_t pcm[MBE_FRAME_LEN];
	imbe_enc_init(&m);
	for (int f = 0; f < 6; f++) {
		for (int i = 0; i < MBE_FRAME_LEN; i++) {
			int t = f * MBE_FRAME_LEN + i;
			pcm[i] = (int16_t)((t % 64) < 8 ? 8000 : -1000);
		}
		imbe_enc_frame(&m, pcm, loud);
	}
}

static void put32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)v;
	p[1] = (uint8_t)(v >> 8);
	p[2] = (uint8_t)(v >> 16);
	p[3] = (uint8_t)(v >> 24);
}

static uint32_t pack_len;

// The pack into the voice area: header, index sorted by hash, frames
static void write_pack(void)
{
	uint8_t *p = &sim_flash_data[VOICE_ADDR];
	uint32_t hash[ENTRIES], word[ENTRIES];
	uint32_t first = 0;
	uint32_t data = 24u + 8u * ENTRIES;
	for (uint32_t i = 0; i < ENTRIES; i++) {
		hash[i] = voice_key(entries[i].key);
		word[i] = first | (uint32_t)entries[i].frames << 20;
		for (int f = 0; f < entries[i].frames; f++) {
			memcpy(&p[data + (first + (uint32_t)f) * IMBE_BYTES], entries[i].loud ? loud : imbe_silence, IMBE_BYTES);
		}
		first += (uint32_t)entries[i].frames;
	}
	// sorted by hash (a few entries: a selection sort)
	for (uint32_t i = 0; i < ENTRIES; i++) {
		for (uint32_t j = i + 1; j < ENTRIES; j++) {
			if (hash[j] < hash[i]) {
				uint32_t t = hash[i]; hash[i] = hash[j]; hash[j] = t;
				t = word[i]; word[i] = word[j]; word[j] = t;
			}
		}
	}
	for (uint32_t i = 0; i < ENTRIES; i++) {
		put32(&p[24 + 8 * i], hash[i]);
		put32(&p[24 + 8 * i + 4], word[i]);
	}
	pack_len = data + first * IMBE_BYTES;
	memcpy(p, "RFVP", 4);
	p[4] = 1;
	p[5] = 0;
	p[6] = (uint8_t)ENTRIES;
	p[7] = 0;
	memcpy(&p[8], "en\0\0\0\0\0\0", 8);
	put32(&p[16], 0);
	put32(&p[20], storage_crc32(0, &p[24], pack_len - 24u));
}

static voice_stats_t st(void)
{
	voice_stats_t s;
	voice_get_stats(&s);
	return s;
}

static void open_pack(void)
{
	voice_rescan();
	for (int i = 0; i < 100 && !voice_ready() && st().pack != VOICE_PACK_BAD && st().pack != VOICE_PACK_NONE; i++) {
		voice_poll();
	}
}

// Mix blocks until the player stops speaking (or max blocks); the blocks it spoke
static int play(int max, int16_t fill, int32_t *energy)
{
	int n = 0;
	int16_t spk[AUDIO_BLOCK_SAMPLES];
	*energy = 0;
	for (int b = 0; b < max; b++) {
		voice_poll();
		for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
			spk[i] = fill;
		}
		if (!voice_mix(spk)) {
			if (!voice_busy()) {
				break;
			}
			continue;
		}
		n++;
		for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
			int32_t d = spk[i] - fill / 4;
			*energy += d < 0 ? -d : d;
		}
	}
	return n;
}

static void test_no_pack(void)
{
	open_pack();
	CHECK(st().pack == VOICE_PACK_NONE);
	CHECK(!voice_ready());
	CHECK(!voice_say("settings"));
	CHECK(!voice_busy());
}

static void test_pack_found_and_checked(void)
{
	write_pack();
	voice_rescan();
	CHECK(voice_pack_pending());	// the UI polls often until it isn't
	voice_poll();
	CHECK(st().pack == VOICE_PACK_CHECKING || st().pack == VOICE_PACK_OK);
	open_pack();
	CHECK(voice_ready());
	CHECK(!voice_pack_pending());
	CHECK(st().keys == ENTRIES);
}

static void test_says_a_text(void)
{
	int32_t e;
	stream_needs = 0;
	CHECK(voice_say("Settings"));
	voice_service(false, false, 50);
	CHECK(voice_busy());
	CHECK(stream_needs == 1);			// the beep's stream asked for
	uint32_t frames = st().frames;
	CHECK(play(50, 0, &e) == 5);			// the entry's five frames, one a block
	CHECK(st().frames - frames == 5u);
	CHECK(e > 0);					// it sounded
	CHECK(!voice_busy());
	voice_service(false, false, 50);
	CHECK(stream_needs == 1);			// nothing more to say: not asked again
}

static void test_ducks_received_audio(void)
{
	int16_t spk[AUDIO_BLOCK_SAMPLES];
	CHECK(voice_say("zone"));			// three silence frames
	voice_poll();
	for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
		spk[i] = 4000;
	}
	CHECK(voice_mix(spk));
	bool ducked = true;
	for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
		ducked = ducked && spk[i] > 900 && spk[i] < 1100;
	}
	CHECK(ducked);					// 12 dB down under the prompt
	CHECK(voice_queued() || voice_busy());
	voice_stop();
	// A key's stop: the audio side hasn't dropped its frames yet, so the player is still busy, but nothing is
	// queued, so the key's own readout is spoken (ui_voice_key_done went silent on this)
	CHECK(voice_busy() && !voice_queued());
	uint32_t mark = voice_mark();
	voice_poll();
	CHECK(voice_mark() == mark);			// playing on changes nothing
	CHECK(voice_say("zone"));
	CHECK(voice_mark() != mark);
	CHECK(voice_queued());
	mark = voice_mark();
	voice_stop();
	CHECK(voice_mark() != mark);
	CHECK(voice_say("zone"));
	voice_stop();
	for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
		spk[i] = 4000;
	}
	CHECK(!voice_mix(spk));
	CHECK(spk[0] == 4000);				// no prompt: untouched
}

static void test_word_by_word(void)
{
	int32_t e;
	uint32_t entries_before = st().entries;
	CHECK(voice_say("Battery 72 percent"));		// battery, 70, 2, percent
	CHECK(play(50, 0, &e) == 2 + 1 + 1 + 2);
	CHECK(st().entries - entries_before == 4u);
	uint32_t missing = st().missing;
	CHECK(!voice_say("qqq"));			// no entry, and no letter q in this pack
	CHECK(st().missing == missing + 1u);
}

static void test_longer_than_the_ring(void)
{
	int32_t e;
	CHECK(voice_say("long"));			// 30 frames, more than the read-ahead holds
	uint32_t under = st().underruns;
	CHECK(play(100, 0, &e) == 30);
	CHECK(st().underruns == under);			// read ahead each pass: no gap
}

// A full status readout with every name spelled (some 75 entries), then the last caller's 48 characters: all of it is said
static void test_a_long_readout_fits(void)
{
	int32_t e;
	char t[2 * 48 + 1] = "";
	for (int i = 0; i < 48; i++) {
		memcpy(&t[2 * i], "2 ", 3);		// an entry of one frame each
	}
	CHECK(voice_say(&t[2 * (48 - 37)]) && voice_say(&t[2 * (48 - 38)]));
	CHECK(voice_say(t));
	CHECK(play(200, 0, &e) == 37 + 38 + 48);
}

static void test_a_key_stops_it(void)
{
	int32_t e;
	CHECK(voice_say("long"));
	voice_poll();
	int16_t spk[AUDIO_BLOCK_SAMPLES] = { 0 };
	CHECK(voice_mix(spk));
	voice_stop();
	CHECK(!voice_mix(spk));
	CHECK(!voice_busy());
	CHECK(voice_say("settings"));			// queued right after the stop: it plays
	CHECK(play(50, 0, &e) == 5);
}

static void test_transmit_silences(void)
{
	int16_t spk[AUDIO_BLOCK_SAMPLES] = { 0 };
	CHECK(voice_say("long"));
	voice_poll();
	stream_needs = 0;
	voice_service(false, true, 50);			// PTT
	CHECK(stream_needs == 0);
	CHECK(!voice_mix(spk));
	voice_poll();					// the UI drops what was to be said
	CHECK(!voice_busy());
	voice_service(false, false, 50);
	CHECK(!voice_busy());				// not said after the transmission
}

static void test_damaged_pack(void)
{
	sim_flash_data[VOICE_ADDR + pack_len - 1u] ^= 0x55u;
	open_pack();
	CHECK(st().pack == VOICE_PACK_BAD);
	CHECK(!voice_say("settings"));
	sim_flash_data[VOICE_ADDR + pack_len - 1u] ^= 0x55u;
	sim_flash_data[VOICE_ADDR + 4] = 2;		// another format version
	open_pack();
	CHECK(st().pack == VOICE_PACK_NONE);
	sim_flash_data[VOICE_ADDR + 4] = 1;
	open_pack();
	CHECK(voice_ready());
}

// Key what is queued as Morse code: the runs of tone (positive) and silence (negative), in samples, until the player
// is done. The last run is the gap after the text and the end of its block
#define RUNS_MAX	512
static int runs(int16_t fill, int32_t *out, uint32_t *blocks)
{
	int16_t spk[AUDIO_BLOCK_SAMPLES];
	int n = 0;
	bool on = false;
	int32_t len = 0;
	*blocks = 0;
	for (int b = 0; b < 2000; b++) {
		voice_poll();
		for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
			spk[i] = fill;
		}
		if (!voice_mix(spk)) {
			break;
		}
		(*blocks)++;
		for (int i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
			bool tone = spk[i] != fill / 4;
			if (tone != on && len != 0 && n < RUNS_MAX) {
				out[n++] = on ? len : -len;
				len = 0;
			}
			on = tone;
			len++;
		}
	}
	if (len != 0 && n < RUNS_MAX) {
		out[n++] = on ? len : -len;
	}
	return n;
}

// A text's units, word by word (morse_units keys at most MORSE_TEXT_MAX characters): a word space between words
static int32_t text_units(const char *t)
{
	int32_t u = 0;
	while (*t != 0) {
		size_t w = strcspn(t, " ");
		u += (int32_t)morse_units(t, (uint8_t)w) + (t[w] == ' ' ? 7 : 0);
		t += w + (t[w] == ' ' ? 1u : 0u);
	}
	return u;
}

// Morse code (14): no pack needed; each text keyed at the speed to the sample, a word space after it, in the pitch
static void test_morse(void)
{
	int32_t r[RUNS_MAX];
	uint32_t blocks;
	const int32_t dot = 480;	// 20 WPM: 60 ms, 480 samples
	sim_flash_create(FLASH_SIZE, &map);	// no pack at all
	open_pack();
	CHECK(!voice_ready());
	voice_set_morse(20, 700);
	CHECK(voice_ready() && !voice_pack_pending() && st().morse == 20);

	// "Power" goes as PWR (.--. .-- .-.), the received audio 12 dB down under it all
	CHECK(voice_say("Power"));
	CHECK(voice_queued() && voice_busy());
	voice_poll();
	CHECK(voice_queued());				// until the audio side takes it
	stream_needs = 0;
	voice_service(false, false, 50);
	CHECK(stream_needs == 1);
	static const int8_t pwr[] = { 1, -1, 3, -1, 3, -1, 1, -3, 1, -1, 3, -1, 3, -3, 1, -1, 3, -1, 1 };
	int n = runs(4000, r, &blocks);
	CHECK(n == (int)sizeof pwr + 1);
	for (int i = 0; i < (int)sizeof pwr && i < n; i++) {
		CHECK(r[i] == pwr[i] * dot);
	}
	CHECK(n > 0 && r[n - 1] <= -7 * dot);		// the word space after the text
	CHECK(gen_hz == 700);
	CHECK(!voice_busy() && !voice_queued());

	// Two texts: one word space between them, as inside a text. A frequency's zeros dropped, megahertz as MHZ
	static const char text[] = "VFO 145.5 MHZ";
	CHECK(voice_say("VFO") && voice_say("145.500000 megahertz"));
	n = runs(0, r, &blocks);
	int32_t total = 0;
	for (int i = 0; i < n - 1; i++) {
		total += r[i] < 0 ? -r[i] : r[i];
	}
	CHECK(total == text_units(text) * dot);

	// Longer than a morse_t holds: cut at a word, each word whole, the same timing
	static const char line[] = "ZONE LOCAL CH 3 VALLEY REPEATER ON THE HILL WEST";
	CHECK(voice_say("zone Local channel 3 Valley repeater on the hill west"));
	n = runs(0, r, &blocks);
	total = 0;
	for (int i = 0; i < n - 1; i++) {
		total += r[i] < 0 ? -r[i] : r[i];
	}
	CHECK(strlen(line) > MORSE_TEXT_MAX && total == text_units(line) * dot);
	CHECK(st().morse_chars != 0);

	// A key stops it: nothing more is keyed, and what is queued after the stop is
	int16_t spk[AUDIO_BLOCK_SAMPLES] = { 0 };
	CHECK(voice_say("settings"));
	CHECK(voice_mix(spk));
	voice_stop();
	CHECK(voice_busy() && !voice_queued());		// the audio side hasn't taken the cut yet
	CHECK(!voice_mix(spk) && !voice_busy());
	CHECK(voice_say("E"));
	n = runs(0, r, &blocks);
	CHECK(n == 2 && r[0] == dot);

	// A transmission silences it, and drops it
	CHECK(voice_say("settings"));
	CHECK(voice_mix(spk));
	voice_service(false, true, 50);
	CHECK(!voice_mix(spk));
	voice_poll();
	voice_service(false, false, 50);
	CHECK(!voice_busy());

	// The speed and the pitch: 40 WPM is a 30 ms dot
	voice_set_morse(40, 600);
	CHECK(voice_say("T"));
	n = runs(0, r, &blocks);
	CHECK(n == 2 && r[0] == 3 * 240 && gen_hz == 600);

	// Back to speech: from the pack (none here), and what Morse had queued is dropped
	CHECK(voice_say("settings"));
	voice_set_morse(0, 600);
	CHECK(!voice_ready() && !voice_say("settings"));
	CHECK(!voice_mix(spk) && !voice_busy());
	sim_flash_free();
}

int main(void)
{
	make_loud();
	sim_flash_create(FLASH_SIZE, &map);
	test_no_pack();
	test_pack_found_and_checked();
	test_says_a_text();
	test_ducks_received_audio();
	test_word_by_word();
	test_longer_than_the_ring();
	test_a_long_readout_fits();
	test_a_key_stops_it();
	test_transmit_silences();
	test_damaged_pack();
	sim_flash_free();
	test_morse();
	printf("# voicePlayerTest %s (%d checks, %d failures)\n", failures ? "FAILED" : "PASSED", checks, failures);
	return failures ? 1 : 0;
}
