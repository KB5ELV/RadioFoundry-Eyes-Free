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

// The pack (voice-prompts.md 3.2): a 24-byte header, the index (hash, word) sorted by hash, the frames
#define PACK_HDR	24u
#define PACK_MAGIC	0x50564652u	// "RFVP", little endian
#define PACK_VERSION	1u
#define INDEX_BYTES	8u
#define WORD_FIRST(w)	((w) & 0xFFFFFu)
#define WORD_COUNT(w)	((w) >> 20)

#define PLAN_MAX	96u	// entries queued: a status readout is some 40
#define RING		24u	// frames read ahead: 480 ms, more than the UI task's longest wait between passes
#define CHECK_BUDGET	(32u * 1024u)	// pack bytes checked per UI pass while the CRC runs: some 3 s for 1 MB
#define DUCK_SHIFT	2	// received audio under a prompt: 1/4, 12 dB down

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

// --- audio side's ---
static uint8_t cut_seen;
static volatile bool talking;
static imbe_dec_state_t dec_state;
static mbe_params_t dec_params;
static mbe_state_t dec_mbe;
static mbe_frame_t dec_prev, dec_cur;
static int32_t dec_buf[MBE_BUF_WORDS];
static const imbe_mem_t dec = { &dec_state, &dec_params, { &dec_mbe, &dec_prev, &dec_cur, dec_buf } };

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
	return pack_state == VOICE_PACK_OK;
}

void voice_set_phonetic(bool on)
{
	phonetic = on;
}

bool voice_say(const char *text)
{
	uint32_t w[48];
	voice_text_opts_t o = { phonetic };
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
	return pack_state == VOICE_PACK_UNREAD || pack_state == VOICE_PACK_CHECKING;
}

bool voice_queued(void)
{
	return pending != 0;
}

bool voice_busy(void)
{
	return pending != 0 || ring_rd != ring_wr || talking;
}

bool voice_mix(int16_t *spk)
{
	uint8_t seq = cut_seq;
	if (seq != cut_seen) {
		cut_seen = seq;
		ring_rd = cut_at;
		talking = false;
	}
	if (tx_quiet) {
		ring_rd = ring_wr;
		talking = false;
		return false;
	}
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
}

#endif
