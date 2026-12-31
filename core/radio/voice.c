// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Voice prompts (voice.h, docs/spec/voice-prompts.md): the pack reader, the read-ahead and the player
#include "config.h"
#if CONFIG_VOICE	// the whole file
#include "radio/voice.h"

#include <string.h>
#include "board.h"
#include "mbe/imbe.h"
#include "radio/beep.h"
#include "radio/voice_text.h"
#include "storage/storage.h"
#if CONFIG_VOICE_CW
#include "radio/morse.h"
#include "radio/voice_morse.h"
#endif

// The pack (voice-prompts.md 3.2): a 24-byte header, the index (hash, word) sorted by hash, the frames
#define PACK_HDR	24u
#define PACK_MAGIC	0x50564652u	// "RFVP", little endian
#define PACK_VERSION	1u
#define INDEX_BYTES	8u
#define WORD_FIRST(w)	((w) & 0xFFFFFu)
#define WORD_COUNT(w)	((w) >> 20)

#define PLAN_MAX	128u	// entries queued: a full status with spelled names is some 75, its last caller up to 48
#define RING		24u	// frames read ahead: 480 ms, more than the UI task's longest wait between passes
#define CHECK_BUDGET	(32u * 1024u)	// pack bytes checked per UI pass while the CRC runs: some 3 s for 1 MB
#define DUCK_SHIFT	2	// received audio under a prompt: 1/4, 12 dB down
#define CW_RING		256u	// Morse characters queued, a byte index's range: a full status readout is some 120
#define CW_WORD_UNITS	7u	// the gap after each piece of Morse text, ITU-R M.1677-1's word space: what is queued
				// after it, now or later, never runs on

_Static_assert(MBE_FRAME_LEN == AUDIO_BLOCK_SAMPLES, "a pack frame is one audio block");

static voice_stats_t stats;

// --- UI task's ---
static uint8_t pack_state;		// voice_pack_state_t
static uint32_t base, room;		// the voice area
static uint16_t keys;
static uint32_t data_off;		// the frames' offset in the pack
static uint32_t frames_total;
static uint32_t check_at;		// the index scan (an entry number), then the CRC (a byte offset)
static uint32_t crc;
static bool scanned;
static bool phonetic;
static uint32_t plan[PLAN_MAX];		// index words still to read ahead
static uint8_t plan_rd, plan_wr;
static uint32_t cur_first, cur_left;	// the entry being read ahead

// --- UI task to audio ---
static uint8_t ring[RING][IMBE_BYTES];
static volatile uint8_t ring_wr;	// UI writes
static volatile uint8_t ring_rd;	// audio reads
static volatile uint8_t cut_seq;	// voice_stop: the audio side drops what it has read ahead, up to cut_at
static volatile uint8_t cut_at;
static volatile uint32_t pending;	// frames not yet in the ring (plan and cur_left), for voice_busy

// --- radio task to audio and UI ---
static volatile bool tx_quiet;
static volatile uint8_t level = 50;

// --- audio side's (cut_seen read by the UI task too: whether the audio side has taken a cut) ---
static volatile uint8_t cut_seen;
static volatile bool talking;
static imbe_dec_state_t dec_state;
static mbe_params_t dec_params;
static mbe_state_t dec_mbe;
static mbe_frame_t dec_prev, dec_cur;
static int32_t dec_buf[MBE_BUF_WORDS];
static const imbe_mem_t dec = { &dec_state, &dec_params, { &dec_mbe, &dec_prev, &dec_cur, dec_buf } };

#if CONFIG_VOICE_CW
_Static_assert(CW_RING == 256u, "the Morse ring's indices are bytes that wrap with it");
// --- UI task's ---
static uint8_t cw_wpm;			// 0: said from the pack
static bool cw_fresh;			// Morse queued since the last voice_poll: the audio side may take it at once
// --- UI task to audio ---
static volatile char cw_ring[CW_RING];
static volatile uint8_t cw_wr;		// UI writes
static volatile uint8_t cw_rd;		// audio reads
static volatile uint8_t cw_cut_at;	// voice_stop: the audio side drops the characters before this
static volatile uint16_t cw_dot_ms;	// the speed and the pitch, taken up at each element
static volatile uint16_t cw_hz;
// --- audio side's ---
static morse_t cw_m;
static bool cw_keying;			// a piece of the queued text is in cw_m
static beep_gen_t cw_gen;
static beep_seg_t cw_seg;
static uint32_t cw_left;		// samples left of cw_seg
static volatile bool cw_on;		// keying: from a piece's first element to the end of the gap after it

// UI task: the first character the audio side has still to key, a cut it hasn't taken yet counted
static uint8_t cw_first(void)
{
	return cut_seen != cut_seq ? cw_cut_at : cw_rd;
}
#endif

static uint32_t get32(const uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static bool rd(uint32_t off, void *buf, uint32_t len)
{
	storage_lock();
	bool ok = board.flash != NULL && board.flash->read(base + off, buf, len);
	storage_unlock();
	return ok;
}

// The header: a pack of our version that fits the area. Then the index is scanned and the CRC checked, a part a pass
static void pack_open(void)
{
	const hal_flash_map_t *m = board.flash != NULL ? board.flash->map : NULL;
	uint8_t h[PACK_HDR];
	pack_state = VOICE_PACK_NONE;
	if (m == NULL || m->voice_size < PACK_HDR) {
		return;
	}
	base = m->voice_addr;
	room = m->voice_size;
	if (!rd(0, h, sizeof h) || get32(h) != PACK_MAGIC || (h[4] | h[5] << 8) != PACK_VERSION) {
		return;
	}
	keys = (uint16_t)(h[6] | h[7] << 8);
	data_off = PACK_HDR + INDEX_BYTES * (uint32_t)keys;
	crc = get32(&h[20]);	// the stored CRC, compared when the check is done
	if (keys == 0 || data_off > room) {
		pack_state = VOICE_PACK_BAD;
		return;
	}
	frames_total = 0;
	check_at = 0;
	scanned = false;
	pack_state = VOICE_PACK_CHECKING;
}

static uint32_t want_crc, run_crc;

// A UI pass's part of the check: the index (each entry inside the area, the frames' total), then the CRC
static void pack_check(void)
{
	uint8_t b[256];
	uint32_t budget = CHECK_BUDGET;
	while (budget > 0 && !scanned) {
		uint32_t n = keys - check_at;
		if (n > sizeof b / INDEX_BYTES) {
			n = sizeof b / INDEX_BYTES;
		}
		if (!rd(PACK_HDR + check_at * INDEX_BYTES, b, n * INDEX_BYTES)) {
			pack_state = VOICE_PACK_BAD;
			return;
		}
		for (uint32_t i = 0; i < n; i++) {
			uint32_t w = get32(&b[i * INDEX_BYTES + 4]);
			uint32_t end = WORD_FIRST(w) + WORD_COUNT(w);
			if (end > frames_total) {
				frames_total = end;
			}
		}
		check_at += n;
		budget -= budget > n * INDEX_BYTES ? n * INDEX_BYTES : budget;
		if (check_at >= keys) {
			if (data_off + frames_total * IMBE_BYTES > room) {
				pack_state = VOICE_PACK_BAD;
				return;
			}
			scanned = true;
			want_crc = crc;
			run_crc = 0;
			check_at = PACK_HDR;
		}
	}
	uint32_t end = data_off + frames_total * IMBE_BYTES;
	while (budget > 0 && scanned && check_at < end) {
		uint32_t n = end - check_at < sizeof b ? end - check_at : sizeof b;
		if (!rd(check_at, b, n)) {
			pack_state = VOICE_PACK_BAD;
			return;
		}
		run_crc = storage_crc32(run_crc, b, n);
		check_at += n;
		budget -= budget > n ? n : budget;
	}
	if (scanned && check_at >= end) {
		pack_state = run_crc == want_crc ? VOICE_PACK_OK : VOICE_PACK_BAD;
		stats.keys = pack_state == VOICE_PACK_OK ? keys : 0;
	}
}

// The index's binary search (voice_text.h's lookup)
static bool lookup(uint32_t hash, uint32_t *word, void *ctx)
{
	(void)ctx;
	uint32_t lo = 0, hi = keys;
	while (lo < hi) {
		uint32_t mid = lo + (hi - lo) / 2u;
		uint8_t e[INDEX_BYTES];
		if (!rd(PACK_HDR + mid * INDEX_BYTES, e, sizeof e)) {
			return false;
		}
		uint32_t h = get32(e);
		if (h == hash) {
			*word = get32(&e[4]);
			return WORD_COUNT(*word) != 0;
		}
		if (h < hash) {
			lo = mid + 1u;
		} else {
			hi = mid;
		}
	}
	return false;
}

static void count_pending(void)
{
	uint32_t n = cur_left;
	for (uint8_t i = plan_rd; i != plan_wr; i = (uint8_t)((i + 1u) % PLAN_MAX)) {
		n += WORD_COUNT(plan[i]);
	}
	pending = n;
}

bool voice_ready(void)
{
#if CONFIG_VOICE_CW
	if (cw_wpm != 0) {
		return true;
	}
#endif
	return pack_state == VOICE_PACK_OK;
}

void voice_set_phonetic(bool on)
{
	phonetic = on;
}

void voice_set_morse(uint8_t wpm, uint16_t hz)
{
#if CONFIG_VOICE_CW
	if ((wpm != 0) != (cw_wpm != 0) && voice_busy()) {
		voice_stop();	// speech and Morse don't mix: what the other queued is dropped
	}
	cw_wpm = wpm;
	cw_dot_ms = morse_dot_ms(wpm != 0 ? wpm : MORSE_WPM_DEFAULT);
	cw_hz = hz;
#else
	(void)wpm;
	(void)hz;
#endif
}

#if CONFIG_VOICE_CW
// The text as Morse characters after what is queued, a space after it. A text that doesn't fit is dropped whole
static bool cw_say(const char *text)
{
	char m[VOICE_MORSE_TEXT_MAX];
	size_t n = voice_morse_text(text, m, sizeof m);
	if (n == 0) {
		stats.missing++;
		return false;
	}
	uint8_t wr = cw_wr;
	if (n + 1u > (uint8_t)(cw_first() - wr - 1u)) {
		return false;	// full: what is queued plays
	}
	for (size_t i = 0; i < n; i++) {
		cw_ring[wr++] = m[i];
	}
	cw_ring[wr++] = ' ';
	cw_wr = wr;
	cw_fresh = true;
	stats.morse_chars += n;
	return true;
}
#endif

bool voice_say(const char *text)
{
	uint32_t w[48];
	voice_text_opts_t o = { phonetic };
#if CONFIG_VOICE_CW
	if (cw_wpm != 0 && text != NULL) {
		stats.said++;
		stats.last_hash = voice_key(text);
		return cw_say(text);
	}
#endif
	if (pack_state != VOICE_PACK_OK || text == NULL) {
		return false;
	}
	stats.said++;
	stats.last_hash = voice_key(text);
	size_t n = voice_text_resolve(text, &o, lookup, NULL, w, sizeof w / sizeof w[0]);
	if (n == 0) {
		stats.missing++;
		return false;
	}
	for (size_t i = 0; i < n; i++) {
		uint8_t next = (uint8_t)((plan_wr + 1u) % PLAN_MAX);
		if (next == plan_rd) {
			break;		// full: the rest of this text is dropped, what is queued plays
		}
		plan[plan_wr] = w[i];
		plan_wr = next;
	}
	count_pending();
	return true;
}

void voice_stop(void)
{
	plan_rd = plan_wr;
	cur_left = 0;
	pending = 0;
	cut_at = ring_wr;
#if CONFIG_VOICE_CW
	cw_cut_at = cw_wr;
	cw_fresh = false;
#endif
	cut_seq = (uint8_t)(cut_seq + 1u);
	stats.stops++;
}

// Fill the ring from the plan: as many frames as it has room for, from the entry under way
static void read_ahead(void)
{
	for (;;) {
		uint8_t wr = ring_wr;
		uint8_t free = (uint8_t)((ring_rd + RING - wr - 1u) % RING);
		if (free == 0) {
			break;
		}
		if (cur_left == 0) {
			if (plan_rd == plan_wr) {
				break;
			}
			cur_first = WORD_FIRST(plan[plan_rd]);
			cur_left = WORD_COUNT(plan[plan_rd]);
			plan_rd = (uint8_t)((plan_rd + 1u) % PLAN_MAX);
			stats.entries++;
			if (cur_first + cur_left > frames_total) {
				cur_left = 0;	// not in this pack (checked at open): skip it
				continue;
			}
		}
		// Up to the ring's end in one read: the slots are contiguous there
		uint32_t n = cur_left;
		uint32_t run = RING - wr;
		if (n > free) {
			n = free;
		}
		if (n > run) {
			n = run;
		}
		if (!rd(data_off + cur_first * IMBE_BYTES, ring[wr], n * IMBE_BYTES)) {
			break;
		}
		cur_first += n;
		cur_left -= n;
		ring_wr = (uint8_t)((wr + n) % RING);
	}
	count_pending();
}

void voice_rescan(void)
{
	voice_stop();
	pack_state = VOICE_PACK_UNREAD;
	stats.keys = 0;
}

void voice_poll(void)
{
	if (pack_state == VOICE_PACK_UNREAD) {
		pack_open();
	}
	if (pack_state == VOICE_PACK_CHECKING) {
		pack_check();
	}
	stats.pack = pack_state;
#if CONFIG_VOICE_CW
	cw_fresh = false;	// the key that queued it has been answered (voice_queued)
	if (tx_quiet && cw_wr != cw_first()) {
		voice_stop();	// the radio transmits: the Morse still to key is dropped, as speech is
	}
#endif
	if (pack_state != VOICE_PACK_OK) {
		return;
	}
	if (tx_quiet && (plan_rd != plan_wr || cur_left != 0 || ring_rd != ring_wr)) {
		voice_stop();		// the radio transmits: what was to be said is dropped, not said after
	}
	if (!tx_quiet) {
		read_ahead();
	}
}

void voice_service(bool shared, bool quiet, uint8_t lvl)
{
	tx_quiet = quiet;
	level = lvl == 0 ? 1 : lvl > 100 ? 100 : lvl;
	if (!quiet && voice_busy()) {
		beep_stream_need(shared);
	}
}

bool voice_pack_pending(void)
{
#if CONFIG_VOICE_CW
	if (cw_wpm != 0) {
		return false;	// Morse code needs no pack
	}
#endif
	return pack_state == VOICE_PACK_UNREAD || pack_state == VOICE_PACK_CHECKING;
}

uint32_t voice_mark(void)
{
	return stats.said + stats.stops;
}

bool voice_queued(void)
{
#if CONFIG_VOICE_CW
	if (cw_fresh || cw_wr != cw_first()) {
		return true;
	}
#endif
	return pending != 0;
}

bool voice_busy(void)
{
#if CONFIG_VOICE_CW
	if (cw_on || cw_rd != cw_wr) {
		return true;
	}
#endif
	return pending != 0 || ring_rd != ring_wr || talking;
}

#if CONFIG_VOICE_CW
static void cw_end(void)
{
	cw_keying = false;
	cw_left = 0;
	cw_on = false;
}

// The next piece of the queued Morse text into cw_m: as much as a morse_t holds, cut after a word when more follows
static void cw_piece(void)
{
	char t[MORSE_TEXT_MAX];
	uint8_t rd = cw_rd, wr = cw_wr;
	uint8_t n = 0, words = 0;
	while (rd != wr && n < MORSE_TEXT_MAX) {
		t[n++] = cw_ring[rd++];
		if (t[n - 1u] == ' ') {
			words = n;
		}
	}
	if (rd != wr && words != 0 && cw_ring[rd] != ' ') {
		rd = (uint8_t)(cw_rd + words);	// it would end inside a word: the word starts the next piece
		n = words;
	}
	cw_rd = rd;
	morse_start(&cw_m, t, n, MORSE_WPM_DEFAULT, 0);	// stepped with morse_next: no clock, the speed is cw_dot_ms
	cw_keying = true;
}

// The Morse text's next segment, an element or a gap, into cw_gen. False when nothing is left to key
static bool cw_next(void)
{
	bool key;
	uint8_t units;
	for (;;) {
		if (cw_keying) {
			if (morse_next(&cw_m, &key, &units)) {
				break;
			}
			cw_keying = false;
			key = false;
			units = CW_WORD_UNITS;
			break;
		}
		if (cw_rd == cw_wr) {
			cw_on = false;
			return false;
		}
		cw_piece();
	}
	cw_seg.hz = key ? cw_hz : 0;
	cw_seg.ms = (uint16_t)(units * cw_dot_ms);
	beep_gen_start(&cw_gen, &cw_seg, 1, (int32_t)level * BEEP_AMP_PER_LEVEL);
	cw_left = (uint32_t)cw_seg.ms * (AUDIO_RATE_HZ / 1000u);
	cw_on = true;
	return true;
}

// A block of Morse: the elements and gaps to the sample, received audio ducked under it as under speech
static bool cw_mix(int16_t *spk)
{
	int16_t pcm[AUDIO_BLOCK_SAMPLES];
	unsigned off = 0;
	while (off < AUDIO_BLOCK_SAMPLES) {
		if (cw_left == 0 && !cw_next()) {
			break;
		}
		unsigned n = AUDIO_BLOCK_SAMPLES - off;
		if (cw_left < n) {
			n = (unsigned)cw_left;
		}
		(void)beep_gen_block(&cw_gen, &pcm[off], n);
		off += n;
		cw_left -= n;
	}
	if (off == 0) {
		return false;
	}
	for (unsigned i = 0; i < AUDIO_BLOCK_SAMPLES; i++) {
		int32_t v = (spk[i] >> DUCK_SHIFT) + (i < off ? pcm[i] : 0);
		spk[i] = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
	}
	return true;
}
#endif

bool voice_mix(int16_t *spk)
{
	uint8_t seq = cut_seq;
	if (seq != cut_seen) {
		ring_rd = cut_at;
		talking = false;
#if CONFIG_VOICE_CW
		cw_rd = cw_cut_at;
		cw_end();
#endif
		cut_seen = seq;		// last: cw_first reads cw_rd once the cut is taken
	}
	if (tx_quiet) {
		ring_rd = ring_wr;
		talking = false;
#if CONFIG_VOICE_CW
		cw_rd = cw_wr;
		cw_end();
#endif
		return false;
	}
#if CONFIG_VOICE_CW
	if (cw_on || cw_rd != cw_wr) {
		return cw_mix(spk);
	}
#endif
	uint8_t r = ring_rd;
	if (r == ring_wr) {
		if (talking && pending != 0) {
			stats.underruns++;	// the read-ahead fell behind: a gap, then the rest
			return false;
		}
		talking = false;
		return false;
	}
	if (!talking) {
		imbe_dec_init(&dec);	// a new utterance: no prediction from the last one
		talking = true;
	}
	int16_t pcm[MBE_FRAME_LEN];
	(void)imbe_dec_frame(&dec, ring[r], 0, pcm);
	ring_rd = (uint8_t)((r + 1u) % RING);
	stats.frames++;
	// The pack's speech is levelled to -20 dBFS: a level of 50 plays it as recorded, 100 at twice that
	int32_t gain = (int32_t)level * 512 / 100;	// Q8
	for (int i = 0; i < MBE_FRAME_LEN; i++) {
		int32_t v = (spk[i] >> DUCK_SHIFT) + ((pcm[i] * gain) >> 8);
		spk[i] = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
	}
	return true;
}

void voice_get_stats(voice_stats_t *out)
{
	*out = stats;
	out->pack = pack_state;
#if CONFIG_VOICE_CW
	out->morse = cw_wpm;
#endif
}

#endif
