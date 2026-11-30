// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
/*
 * Host tests for Yaesu System Fusion framing (core/ysf/ysf_fec.c, ysf_frame.c; docs/spec/ysf-modem.md 3, 4): the
 * CRC, whitening, Golay code, FICH, DCH units and V/D mode 2 voice against the vectors of tools/ysf_ref.py (an
 * independent reference written from Yaesu's published standard, tests/vectors/ysf.txt), the decoders against bit
 * errors, and whole transmissions from the transmitter's dibits into the receiver: header callsigns, voice, the
 * terminator, late entry from the DCH, inverted levels, V/D mode 1, a lost signal, noise and a fuzz loop.
 *
 *   make -C tests/host run-ysf
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ysf/ysf_fec.h"
#include "ysf/ysf_frame.h"
#include "ysf/ysf_wx.h"
#include "ysf/ysf_c4fm.h"
#include "fuzz.h"

static int failures = 0;

#define CHECK(cond, ...) do { if (!(cond)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

#ifndef VECTORS
#define VECTORS "../vectors/ysf.txt"
#endif

static size_t unhex(const char *s, uint8_t *out, size_t max)
{
	size_t n = 0;
	while (s[0] && s[1] && n < max) {
		unsigned v;
		if (sscanf(s, "%2x", &v) != 1) {
			break;
		}
		out[n++] = (uint8_t)v;
		s += 2;
	}
	return n;
}

static void to_soft(const uint8_t *air, uint32_t nbits, int8_t strength, uint8_t *soft)
{
	for (uint32_t i = 0; i < nbits; i++) {
		ysf_soft_put(soft, i, ysf_bit(air, i) ? strength : (int8_t)-strength);
	}
}

// The reference's known voice frames: xorshift32 from n (tools/ysf_ref.py voice_pattern)
static void voice_pattern(uint32_t n, uint8_t bits[YSF_VOICE_BITS])
{
	uint32_t x = n * 2654435761u + 12345u;
	for (uint32_t i = 0; i < YSF_VOICE_BITS; i++) {
		x ^= x << 13;
		x ^= x >> 17;
		x ^= x << 5;
		bits[i] = (uint8_t)(x & 1u);
	}
}

static uint64_t rng = 0x9E3779B97F4A7C15ULL;

static uint32_t rnd(void)
{
	rng ^= rng >> 12;
	rng ^= rng << 25;
	rng ^= rng >> 27;
	return (uint32_t)((rng * 0x2545F4914F6CDD1DULL) >> 32);
}

// --- the reference's vectors ---

typedef struct {
	uint32_t next, limit;
} src_t;

static bool pull_pattern(void *ctx, uint8_t bits[YSF_VOICE_BITS])
{
	src_t *s = ctx;
	if (s->limit && s->next >= s->limit) {
		return false;
	}
	voice_pattern(s->next++, bits);
	return true;
}

static void tx_config(ysf_tx_config_t *c, const char *src, const char *dest, src_t *s)
{
	memset(c, 0, sizeof(*c));
	ysf_csd_init(&c->csd, src, dest);
	c->headers = 1;
	c->order = YSF_WHITEN_DATA;
	c->pull = pull_pattern;
	c->ctx = s;
}

// The dibits of a transmission of `frames` V/D 2 frames
static uint32_t tx_stream(uint8_t *dib, uint32_t max, const char *src, const char *dest, uint32_t frames)
{
	ysf_tx_t tx;
	ysf_tx_config_t c;
	src_t s = { 0, 0 };
	tx_config(&c, src, dest, &s);
	ysf_tx_start(&tx, &c);
	uint32_t n = 0;
	int d;
	while ((d = ysf_tx_dibit(&tx)) >= 0 && n < max) {
		dib[n++] = (uint8_t)d;
		// Stop once the voice frames asked for have started (the frame in progress finishes)
		if (tx.state == YSF_TX_VOICE && tx.frames >= 1u + frames && !tx.stop) {
			ysf_tx_stop(&tx);
		}
	}
	return n;
}

// The vectors' "yaesu" over: what a Yaesu radio sends (tools/ysf_ref.py yaesu_transmission), for test_yaesu
static uint8_t yaesu_dib[16384];
static uint32_t yaesu_n, yaesu_preamble, yaesu_frames;

static void test_vectors(void)
{
	FILE *f = fopen(VECTORS, "r");
	CHECK(f != NULL, "no %s", VECTORS);
	if (!f) {
		return;
	}
	static char line[16384];
	int n_crc = 0, n_pn = 0, n_golay = 0, n_fich = 0, n_dch = 0, n_vd2 = 0, n_tx = 0, n_yaesu = 0;
	while (fgets(line, sizeof(line), f)) {
		static char kind[16], a[256], b[256], c[16384];
		if (line[0] == '#') {
			continue;
		}
		int got = sscanf(line, "%15s %255s %255s %16383[^\n]", kind, a, b, c);
		if (got < 2) {
			continue;
		}
		static uint8_t x[2048], y[2048];
		if (strcmp(kind, "crc") == 0) {
			size_t n = unhex(a, x, sizeof(x));
			unsigned want;
			sscanf(b, "%x", &want);
			CHECK(ysf_crc(x, (uint32_t)n * 8u) == want, "crc %s: %04X, want %04X", a, ysf_crc(x, (uint32_t)n * 8u), want);
			n_crc++;
		} else if (strcmp(kind, "pn") == 0) {
			size_t n = unhex(a, x, sizeof(x));
			for (uint32_t i = 0; i < 511u && i / 8u < n; i++) {
				CHECK(ysf_pn_bit(i) == ysf_bit(x, i), "pn bit %u", i);
				CHECK(ysf_pn_bit(i + 511u) == ysf_bit(x, i), "pn period at %u", i);
			}
			memset(y, 0, 64);
			ysf_whiten(y, 511);
			CHECK(memcmp(y, x, 63) == 0, "whiten zeros gives the sequence");
			n_pn++;
		} else if (strcmp(kind, "golay") == 0) {
			unsigned d, cw;
			sscanf(a, "%x", &d);
			sscanf(b, "%x", &cw);
			CHECK(ysf_golay_encode((uint16_t)d) == cw, "golay %03X: %06X, want %06X", d,
			      (unsigned)ysf_golay_encode((uint16_t)d), cw);
			uint16_t v;
			CHECK(ysf_golay_decode(cw, &v) == 0 && v == d, "golay decode clean %03X", d);
			n_golay++;
		} else if (strcmp(kind, "fich") == 0) {
			unsigned v;
			sscanf(a, "%x", &v);
			CHECK(unhex(b, y, sizeof(y)) == YSF_FICH_BITS / 8u, "fich length");
			uint8_t air[YSF_FICH_BITS / 8u];
			ysf_fich_encode(v, air);
			CHECK(memcmp(air, y, sizeof(air)) == 0, "fich encode %08X differs from the reference", v);
			uint8_t soft[YSF_FICH_BITS / 2u];
			to_soft(y, YSF_FICH_BITS, 4, soft);
			uint32_t back;
			ysf_fich_result_t r = ysf_fich_decode(soft, &back);
			CHECK(r.crc_ok && r.golay == 0 && r.corrected == 0 && back == v, "fich decode %08X", v);
			// The fields round trip (bit 15 is reserved: not kept)
			ysf_fich_t fs;
			ysf_fich_unpack(v, &fs);
			CHECK(ysf_fich_pack(&fs) == (v & ~0x8000u), "fich fields %08X", v);
			n_fich++;
		} else if (strcmp(kind, "dch") == 0) {
			ysf_whiten_t order = strcmp(a, "all") == 0 ? YSF_WHITEN_ALL : YSF_WHITEN_DATA;
			size_t n = unhex(b, x, sizeof(x));
			size_t m = unhex(c, y, sizeof(y));
			uint32_t bits = n == YSF_DCH_BYTES_SHORT ? YSF_DCH_BITS_SHORT : YSF_DCH_BITS_LONG;
			CHECK(m == bits / 8u, "dch length");
			uint8_t air[YSF_DCH_BITS_LONG / 8u], soft[YSF_DCH_BITS_LONG / 2u], back[YSF_DCH_BYTES_LONG];
			memset(air, 0, sizeof(air));
			ysf_dch_encode(x, (uint32_t)n, order, air);
			CHECK(memcmp(air, y, m) == 0, "dch %s encode %s differs from the reference", a, b);
			to_soft(y, bits, 4, soft);
			ysf_unit_result_t r = ysf_dch_decode(soft, (uint32_t)n, back);
			CHECK(r.crc_ok && r.order == order && r.corrected == 0 && memcmp(back, x, n) == 0, "dch decode %s %s",
			      a, b);
			n_dch++;
		} else if (strcmp(kind, "vd2") == 0) {
			unhex(a, x, sizeof(x));
			CHECK(unhex(b, y, sizeof(y)) == YSF_VD2_VOICE_BITS / 8u, "vd2 length");
			uint8_t bits[YSF_VOICE_BITS], air[YSF_VD2_VOICE_BITS / 8u], soft[YSF_VD2_VOICE_BITS / 2u];
			for (uint32_t i = 0; i < YSF_VOICE_BITS; i++) {
				bits[i] = ysf_bit(x, i) ? 1u : 0u;
			}
			ysf_vd2_voice_encode(bits, air);
			CHECK(memcmp(air, y, sizeof(air)) == 0, "vd2 encode %s differs from the reference", a);
			uint8_t back[YSF_VOICE_BITS];
			to_soft(y, YSF_VD2_VOICE_BITS, 4, soft);
			CHECK(ysf_vd2_voice_decode(soft, back) == 0 && memcmp(back, bits, sizeof(back)) == 0, "vd2 decode %s", a);
			n_vd2++;
		} else if (strcmp(kind, "tx") == 0) {
			// tx <src> <dest> <headers> <frames> <bits>
			char hdrs[16], frames[16], hex[16384];
			if (sscanf(c, "%15s %15s %16383s", hdrs, frames, hex) != 3) {
				CHECK(false, "tx line");
				continue;
			}
			static uint8_t want[8192], dib[16384];
			size_t m = unhex(hex, want, sizeof(want));
			uint32_t n = tx_stream(dib, sizeof(dib), a, b, (uint32_t)atoi(frames));
			CHECK(n * 2u == m * 8u, "tx length %u dibits, want %u", n, (unsigned)(m * 4u));
			uint32_t bad = 0, first = 0;
			for (uint32_t i = 0; i < n && i * 2u < m * 8u; i++) {
				uint8_t w = (uint8_t)((ysf_bit(want, 2u * i) ? 2u : 0u) | (ysf_bit(want, 2u * i + 1u) ? 1u : 0u));
				if (w != dib[i] && bad++ == 0) {
					first = i;
				}
			}
			CHECK(bad == 0, "tx stream: %u dibits differ from the reference, the first at %u (frame %u)", bad, first,
			      first / YSF_FRAME_DIBITS);
			n_tx++;
		} else if (strcmp(kind, "yaesu") == 0) {
			// yaesu <src> <radio ID> <preamble> <frames> <bits>
			char pre[16], frames[16], hex[16384];
			static uint8_t bits[8192];
			if (sscanf(c, "%15s %15s %16383s", pre, frames, hex) != 3) {
				CHECK(false, "yaesu line");
				continue;
			}
			size_t m = unhex(hex, bits, sizeof(bits));
			yaesu_n = (uint32_t)(m * 4u);
			for (uint32_t i = 0; i < yaesu_n && i < sizeof(yaesu_dib); i++) {
				yaesu_dib[i] = (uint8_t)((ysf_bit(bits, 2u * i) ? 2u : 0u) | (ysf_bit(bits, 2u * i + 1u) ? 1u : 0u));
			}
			yaesu_preamble = (uint32_t)atoi(pre);
			yaesu_frames = (uint32_t)atoi(frames);
			n_yaesu++;
		}
	}
	fclose(f);
	CHECK(n_crc >= 3 && n_pn == 1 && n_golay >= 6 && n_fich >= 6 && n_dch >= 8 && n_vd2 >= 4 && n_tx == 1 &&
	      n_yaesu == 1, "vectors read: crc %d pn %d golay %d fich %d dch %d vd2 %d tx %d yaesu %d", n_crc, n_pn,
	      n_golay, n_fich, n_dch, n_vd2, n_tx, n_yaesu);
}

// --- the decoders against errors ---

static void test_golay(void)
{
	uint32_t wrong = 0, missed4 = 0;
	for (int i = 0; i < 40000; i++) {
		uint16_t d = (uint16_t)(rnd() & 0xFFFu);
		uint32_t cw = ysf_golay_encode(d), e = 0;
		int ne = i % 5;	// 0..4 errors
		while (__builtin_popcount(e) < ne) {
			e |= 1u << (rnd() % 24u);
		}
		uint16_t got;
		int r = ysf_golay_decode(cw ^ e, &got);
		if (ne <= 3) {
			wrong += (uint32_t)(r != ne || got != d);
		} else {
			missed4 += (uint32_t)(r >= 0);	// distance 8: four errors are always detected
		}
	}
	CHECK(wrong == 0, "golay: %u words with three errors or fewer decoded wrong", wrong);
	CHECK(missed4 == 0, "golay: %u words with four errors not detected", missed4);
}

static void test_fich_errors(void)
{
	// Random errors in the 200 coded bits at full confidence (the worst kind for a soft decoder): 12 of them still
	// decode about 96 % of the time (386 of 400 when written)
	uint32_t ok = 0, false_ok = 0;
	for (int i = 0; i < 400; i++) {
		uint32_t v = rnd() & ~0x8000u;
		uint8_t air[YSF_FICH_BITS / 8u], soft[YSF_FICH_BITS / 2u];
		ysf_fich_encode(v, air);
		to_soft(air, YSF_FICH_BITS, 4, soft);
		for (int e = 0; e < 12; e++) {
			uint32_t at = rnd() % YSF_FICH_BITS;
			ysf_soft_put(soft, at, (int8_t)-ysf_soft_get(soft, at));
		}
		uint32_t back;
		ysf_fich_result_t r = ysf_fich_decode(soft, &back);
		ok += (uint32_t)(r.crc_ok && back == v);
		false_ok += (uint32_t)(r.crc_ok && back != v);
	}
	CHECK(ok >= 370, "fich with 12 random errors: %u of 400 decoded", ok);
	CHECK(false_ok == 0, "fich: %u wrong values passed the CRC", false_ok);
	// A 5 ms burst (48 bits) is spread by the interleaver across the code
	uint8_t air[YSF_FICH_BITS / 8u], soft[YSF_FICH_BITS / 2u];
	ysf_fich_encode(0x601D022Au, air);
	to_soft(air, YSF_FICH_BITS, 4, soft);
	for (uint32_t i = 60; i < 84; i++) {
		ysf_soft_put(soft, i, 0);	// erased, as a fade gives
	}
	uint32_t back;
	ysf_fich_result_t r = ysf_fich_decode(soft, &back);
	CHECK(r.crc_ok && back == 0x601D022Au, "fich with 24 erased bits");
	// Noise alone never passes
	uint32_t noise_ok = 0;
	for (int i = 0; i < 2000; i++) {
		for (uint32_t k = 0; k < YSF_FICH_BITS; k++) {
			ysf_soft_put(soft, k, (int8_t)((int)(rnd() % 15u) - 7));
		}
		noise_ok += (uint32_t)ysf_fich_decode(soft, &back).crc_ok;
	}
	CHECK(noise_ok <= 1, "fich: %u of 2000 noise blocks passed the CRC", noise_ok);
}

static void test_dch_errors(void)
{
	const uint8_t d20[] = "N0CALL    G4XYZ     ";
	uint8_t air[YSF_DCH_BITS_LONG / 8u], soft[YSF_DCH_BITS_LONG / 2u], back[YSF_DCH_BYTES_LONG];
	uint32_t ok20 = 0, ok10 = 0;
	// Random full-confidence errors, about 5.5 % of the coded bits: 159 and 182 of 200 decoded when written
	for (int i = 0; i < 200; i++) {
		ysf_dch_encode(d20, 20, YSF_WHITEN_ALL, air);
		to_soft(air, YSF_DCH_BITS_LONG, 4, soft);
		for (int e = 0; e < 20; e++) {
			uint32_t at = rnd() % YSF_DCH_BITS_LONG;
			ysf_soft_put(soft, at, (int8_t)-ysf_soft_get(soft, at));
		}
		ysf_unit_result_t r = ysf_dch_decode(soft, 20, back);
		ok20 += (uint32_t)(r.crc_ok && r.order == YSF_WHITEN_ALL && memcmp(back, d20, 20) == 0);
		ysf_dch_encode(d20, 10, YSF_WHITEN_DATA, air);
		to_soft(air, YSF_DCH_BITS_SHORT, 4, soft);
		for (int e = 0; e < 11; e++) {
			uint32_t at = rnd() % YSF_DCH_BITS_SHORT;
			ysf_soft_put(soft, at, (int8_t)-ysf_soft_get(soft, at));
		}
		r = ysf_dch_decode(soft, 10, back);
		ok10 += (uint32_t)(r.crc_ok && r.order == YSF_WHITEN_DATA && memcmp(back, d20, 10) == 0);
	}
	CHECK(ok20 >= 140, "dch 20 bytes with 20 random errors: %u of 200", ok20);
	CHECK(ok10 >= 170, "dch 10 bytes with 11 random errors: %u of 200", ok10);
}

static void test_vd2_errors(void)
{
	// One error in every protected triple still decodes; the 22 unprotected bits take what comes
	uint8_t bits[YSF_VOICE_BITS], back[YSF_VOICE_BITS], air[YSF_VD2_VOICE_BITS / 8u], soft[YSF_VD2_VOICE_BITS / 2u];
	voice_pattern(99, bits);
	ysf_vd2_voice_encode(bits, air);
	to_soft(air, YSF_VD2_VOICE_BITS, 3, soft);
	// Flip copy i % 3 of triple i: find each S index's air bit by encoding a single-bit difference
	for (uint32_t i = 0; i < 27u; i++) {
		uint32_t j = 3u * i + i % 3u;
		uint32_t k = (j % 26u) * 4u + j / 26u;
		ysf_soft_put(soft, k, (int8_t)-ysf_soft_get(soft, k));
	}
	uint8_t q = ysf_vd2_voice_decode(soft, back);
	CHECK(memcmp(back, bits, 27) == 0 && memcmp(back + 27, bits + 27, 22) == 0, "vd2 with one error a triple");
	CHECK(q == 27, "vd2 quality %u, want 27", q);
}

static void test_callsigns(void)
{
	char cs[YSF_CALLSIGN_LEN], out[YSF_CALLSIGN_LEN + 1];
	ysf_callsign_set(cs, "g4xyz/p");
	ysf_callsign_get(cs, out);
	CHECK(strcmp(out, "G4XYZ/P") == 0, "callsign case: '%s'", out);
	ysf_callsign_set(cs, "LONGERTHANTEN");
	CHECK(memcmp(cs, "LONGERTHAN", 10) == 0, "callsign cut to 10");
	const char bad[YSF_CALLSIGN_LEN] = { 'A', '\n', 'B', (char)0xFF, ' ', ' ', ' ', ' ', ' ', ' ' };
	ysf_callsign_get(bad, out);
	CHECK(strcmp(out, "A B ") == 0 || strcmp(out, "A B") == 0, "callsign from air sanitized: '%s'", out);
}

// --- whole transmissions ---

typedef struct {
	uint32_t frames, firsts, calls, voices, voice_bad, voice72s, ends, losts;
	uint32_t next;		// the voice frame expected next
	bool counting;
	ysf_call_t last;
	uint8_t dt;
	uint8_t v72[9];
#if CONFIG_YSF_GPS
	uint32_t gpss;		// overs that carried a fix
	ysf_gps_t last_gps;
#endif
	uint32_t data_frames;	// data at full rate (a room command)
	uint8_t last_data_ok, last_data_fn;
	uint8_t data[64], data_len;
} rx_result_t;

static void on_frame(void *ctx, const ysf_call_t *call, bool first)
{
	rx_result_t *r = ctx;
	r->frames++;
	r->dt = call->fich.dt;
	if (first) {
		r->firsts++;
		r->counting = call->fich.fi == YSF_FI_HEADER;
		r->next = 0;
	}
}

static void on_call(void *ctx, const ysf_call_t *call)
{
	rx_result_t *r = ctx;
	r->calls++;
	r->last = *call;
}

static void on_voice(void *ctx, const uint8_t bits[YSF_VOICE_BITS], uint8_t q)
{
	rx_result_t *r = ctx;
	r->voices++;
	if (!r->counting) {
		return;
	}
	uint8_t want[YSF_VOICE_BITS];
	voice_pattern(r->next++, want);
	r->voice_bad += (uint32_t)(memcmp(want, bits, sizeof(want)) != 0);
}

static void on_voice72(void *ctx, const uint8_t f[9])
{
	rx_result_t *r = ctx;
	r->voice72s++;
	memcpy(r->v72, f, 9);
}

#if CONFIG_YSF_GPS
static void on_gps(void *ctx, const ysf_gps_t *fix)
{
	rx_result_t *r = ctx;
	r->gpss++;
	r->last_gps = *fix;
}
#endif

static void on_data(void *ctx, uint8_t fn, uint8_t bn, uint8_t ft, const uint8_t c1[20], const uint8_t c2[20], uint8_t ok)
{
	rx_result_t *r = ctx;
	r->data_frames++;
	r->last_data_ok = ok;
	r->last_data_fn = fn;
	if (fn == 1 && (ok & 2u) != 0) {
		for (uint32_t i = 0; i < 20u; i++) {
			if (r->data_len < sizeof r->data) {
				r->data[r->data_len++] = c2[i];
			}
		}
	}
	(void)bn;
	(void)ft;
	(void)c1;
}

static void on_end(void *ctx, ysf_end_t why)
{
	rx_result_t *r = ctx;
	if (why == YSF_END_TERMINATOR) {
		r->ends++;
	} else {
		r->losts++;
	}
	r->counting = false;
}

static void rx_setup(ysf_rx_t *rx, rx_result_t *res)
{
	memset(res, 0, sizeof(*res));
	ysf_rx_cb_t cb = { on_frame, on_call, on_voice, on_voice72,
#if CONFIG_YSF_GPS
			   on_gps,
#endif
			   on_end, res };
	ysf_rx_init(rx, &cb);
	ysf_rx_data(rx, on_data);
}

// Feed dibits as soft symbols of the levels (unit 1000), optionally inverted
static void feed(ysf_rx_t *rx, const uint8_t *dib, uint32_t n, bool invert)
{
	for (uint32_t i = 0; i < n; i++) {
		int lv = ysf_c4fm_level(dib[i]) * 1000;
		ysf_rx_symbol(rx, (int16_t)(invert ? -lv : lv), 1000);
	}
}

static void noise(ysf_rx_t *rx, uint32_t n)
{
	for (uint32_t i = 0; i < n; i++) {
		ysf_rx_symbol(rx, (int16_t)((int)(rnd() % 6001u) - 3000), 1000);
	}
}

static bool call_is(const ysf_call_t *c, const char *src, const char *dest)
{
	char s[11], d[11];
	ysf_callsign_get(c->csd.src, s);
	ysf_callsign_get(c->csd.dest, d);
	return strcmp(s, src) == 0 && strcmp(d, dest) == 0;
}

static void test_stream(void)
{
	static uint8_t dib[YSF_FRAME_DIBITS * 40];
	ysf_rx_t rx;
	rx_result_t res;
	uint32_t n = tx_stream(dib, sizeof(dib), "G4XYZ", "ALL", 13);	// 1 header, 13 V/D 2 frames, the terminator
	CHECK(n == YSF_FRAME_DIBITS * 15u, "stream length %u", n);

	// Clean, after some noise
	rx_setup(&rx, &res);
	noise(&rx, 1000);
	feed(&rx, dib, n, false);
	noise(&rx, 2000);
	CHECK(res.firsts == 1 && res.frames == 15, "clean: %u transmissions, %u frames", res.firsts, res.frames);
	CHECK(res.voices == 65 && res.voice_bad == 0, "clean: %u voice frames, %u wrong", res.voices, res.voice_bad);
	CHECK(res.ends == 1 && res.losts == 0, "clean: end %u lost %u", res.ends, res.losts);
	CHECK(call_is(&res.last, "G4XYZ", "ALL"), "clean: callsigns");
	CHECK((res.last.have & (YSF_HAVE_SRC | YSF_HAVE_DEST)) == (YSF_HAVE_SRC | YSF_HAVE_DEST), "clean: have");
	CHECK(res.dt == YSF_DT_VD2, "clean: mode DN");
	CHECK(rx.fich_bad == 0 && rx.csd_bad == 0 && rx.sync_errors == 0, "clean: fich bad %u csd bad %u sync errors %u",
	      rx.fich_bad, rx.csd_bad, rx.sync_errors);
	CHECK(rx.order_all == 0, "clean: the transmitter's whitening order is the figure's");

	// Inverted levels: found by the sync, decoded the same
	rx_setup(&rx, &res);
	noise(&rx, 777);
	feed(&rx, dib, n, true);
	CHECK(res.voices == 65 && res.voice_bad == 0 && res.ends == 1 && rx.invert, "inverted: %u voices %u bad",
	      res.voices, res.voice_bad);

	// Late entry: from the middle of frame 4; the callsigns come from the DCH (FN 0 dest, FN 1 src)
	rx_setup(&rx, &res);
	feed(&rx, dib + YSF_FRAME_DIBITS * 4u + 123u, n - YSF_FRAME_DIBITS * 4u - 123u, false);
	CHECK(res.firsts == 1 && rx.late_syncs == 1, "late: %u transmissions, late %u", res.firsts, rx.late_syncs);
	CHECK(call_is(&res.last, "G4XYZ", "ALL"), "late: callsigns from the DCH");
	CHECK(res.ends == 1, "late: the terminator");

	// A burst of errors over one frame's FICH: the frame carries on by its place in the rolling pattern
	rx_setup(&rx, &res);
	static uint8_t hit[sizeof(dib)];
	memcpy(hit, dib, n);
	for (uint32_t i = 0; i < 60; i++) {
		hit[YSF_FRAME_DIBITS * 6u + YSF_SYNC_DIBITS + 10u + i] ^= 3u;
	}
	feed(&rx, hit, n, false);
	CHECK(rx.fich_bad == 1 && res.voices == 65 && res.voice_bad == 0 && res.ends == 1,
	      "fich burst: bad %u, voices %u wrong %u", rx.fich_bad, res.voices, res.voice_bad);

	// Lost: the signal stops mid-call; four missed syncs end it
	rx_setup(&rx, &res);
	feed(&rx, dib, YSF_FRAME_DIBITS * 7u + 200u, false);
	noise(&rx, YSF_FRAME_DIBITS * 6u);
	CHECK(res.losts == 1 && res.ends == 0, "lost: %u, ended %u", res.losts, res.ends);

	// Back to back: two transmissions, each found
	rx_setup(&rx, &res);
	feed(&rx, dib, n, false);
	feed(&rx, dib, n, false);
	CHECK(res.firsts == 2 && res.ends == 2 && res.voice_bad == 0, "back to back: %u, ends %u", res.firsts, res.ends);

	// Hard dibits (a chip's own receiver)
	rx_setup(&rx, &res);
	for (uint32_t i = 0; i < n; i++) {
		ysf_rx_dibit(&rx, dib[i]);
	}
	CHECK(res.voices == 65 && res.voice_bad == 0 && res.ends == 1, "hard dibits: %u voices", res.voices);
}

// A Yaesu radio's DN over as an FT-5D sends it (ysf-modem.md 3.5; the vectors' "yaesu" line): its preamble, one
// header, radio ID mode, FT 6 with data at FN 6. The receiver must take the callsigns and the radio ID, play every
// voice frame, and keep the data frame out of the callsign fields, also when that frame's FICH is lost and its place
// in the rolling pattern has to be assumed (FN 6 after FN 5, from the FT the frames carry, not FN 0)
static void yaesu_check(const char *what, const uint8_t *dib, uint32_t n, bool hard, uint32_t want_bad)
{
	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	noise(&rx, 500);
	if (hard) {
		for (uint32_t i = 0; i < n; i++) {
			ysf_rx_dibit(&rx, dib[i]);
		}
	} else {
		feed(&rx, dib, n, false);
	}
	noise(&rx, 500);
	uint32_t frames = yaesu_frames + 2u - want_bad;	// a frame whose FICH failed is carried on, not announced
	CHECK(res.firsts == 1 && rx.late_syncs == 0 && res.frames == frames, "%s: %u transmissions (late %u), %u frames",
	      what, res.firsts, rx.late_syncs, res.frames);
	CHECK(rx.fich_bad == want_bad, "%s: %u FICH bad, want %u", what, rx.fich_bad, want_bad);
	CHECK(res.voices == 5u * yaesu_frames && res.voice_bad == 0 && res.ends == 1, "%s: %u voices, %u wrong, end %u",
	      what, res.voices, res.voice_bad, res.ends);
	const ysf_call_t *c = &res.last;
	CHECK(c->fich.cm == YSF_CM_RADIO_ID && c->fich.ft == 6, "%s: CM %u FT %u", what, c->fich.cm, c->fich.ft);
	CHECK(memcmp(c->csd.dest, "*****E0123", 10) == 0 && memcmp(c->csd.src, "N0CALL    ", 10) == 0,
	      "%s: dest '%.10s' src '%.10s'", what, c->csd.dest, c->csd.src);
	CHECK(memcmp(c->csd.rem[3], "E0123", 5) == 0 && memcmp(c->csd.rem[0], "     ", 5) == 0, "%s: Rem4 '%.5s'", what,
	      c->csd.rem[3]);
	char shown[11];
	ysf_dest_show(c->fich.cm, c->csd.dest, shown);
	CHECK(strcmp(shown, "ALL") == 0, "%s: destination shown as '%s'", what, shown);
}

static void test_yaesu(void)
{
	CHECK(yaesu_n == yaesu_preamble + YSF_FRAME_DIBITS * (yaesu_frames + 2u), "yaesu: %u dibits", yaesu_n);
	yaesu_check("yaesu", yaesu_dib, yaesu_n, false, 0);
	yaesu_check("yaesu hard", yaesu_dib, yaesu_n, true, 0);
	// FN 6's FICH lost (the eighth frame: header, FN 0-6): its data unit has a good CRC, so only the frame number
	// the receiver assumes keeps it out of the destination
	static uint8_t hit[sizeof(yaesu_dib)];
	memcpy(hit, yaesu_dib, yaesu_n);
	uint32_t at6 = yaesu_preamble + YSF_FRAME_DIBITS * 7u + YSF_SYNC_DIBITS;
	for (uint32_t i = 0; i < 60; i++) {
		hit[at6 + 10u + i] ^= 3u;
	}
	yaesu_check("yaesu FN 6 FICH lost", hit, yaesu_n, false, 1);

	// ysf_dest_show: radio ID mode to one station shows its ID; group mode the field itself
	char out[11];
	ysf_dest_show(YSF_CM_RADIO_ID, "E0456E0123", out);
	CHECK(strcmp(out, "E0456") == 0, "dest shown '%s'", out);
	ysf_dest_show(YSF_CM_GROUP, "*****E0123", out);
	CHECK(strcmp(out, "*****E0123") == 0, "group dest shown '%s'", out);
	ysf_dest_show(YSF_CM_GROUP, "ALL       ", out);
	CHECK(strcmp(out, "ALL") == 0, "group ALL shown '%s'", out);
}

// Our transmission in radio ID mode with the preamble (what radio_ysf.c sends to everyone when it has a radio ID):
// the preamble alternates -3 / +3 into the sync, the destination is "*****" and the ID, and it decodes
static void test_preamble_radio_id(void)
{
	ysf_tx_t tx;
	ysf_tx_config_t c;
	src_t s = { 0, 0 };
	tx_config(&c, "N0CALL", "ALL", &s);
	memcpy(c.csd.rem[3], "E0123", 5);
	ysf_csd_radio_id(&c.csd, YSF_RADIO_ID_ALL);
	c.fich.cm = YSF_CM_RADIO_ID;
	c.preamble = 239;	// odd: rounded up, so the last symbol is +3 and the alternation runs into the sync's -3
	ysf_tx_start(&tx, &c);
	static uint8_t dib[YSF_FRAME_DIBITS * 12];
	uint32_t n = 0;
	int d;
	while ((d = ysf_tx_dibit(&tx)) >= 0 && n < sizeof(dib)) {
		dib[n++] = (uint8_t)d;
		if (tx.state == YSF_TX_VOICE && tx.frames >= 8u && !tx.stop) {
			ysf_tx_stop(&tx);
		}
	}
	uint32_t alt = 0;
	for (uint32_t i = 0; i < 240u; i++) {
		alt += (uint32_t)(ysf_c4fm_level(dib[i]) == ((i & 1u) ? 3 : -3));
	}
	CHECK(alt == 240u, "preamble: %u of 240 symbols alternate -3 / +3", alt);
	uint64_t sync = 0;
	for (uint32_t i = 240u; i < 260u; i++) {
		sync = (sync << 2) | dib[i];
	}
	CHECK(sync == YSF_SYNC && n == 240u + YSF_FRAME_DIBITS * 9u, "preamble: the sync follows (%u dibits)", n);
	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	feed(&rx, dib, n, false);
	CHECK(res.firsts == 1 && rx.late_syncs == 0 && rx.syncs == 1 && res.voices == 35 && res.voice_bad == 0 &&
	      res.ends == 1, "preamble: %u syncs, %u transmissions, %u voices %u wrong", rx.syncs, res.firsts, res.voices,
	      res.voice_bad);
	CHECK(res.last.fich.cm == YSF_CM_RADIO_ID && memcmp(res.last.csd.dest, "*****E0123", 10) == 0 &&
	      memcmp(res.last.csd.rem[3], "E0123", 5) == 0, "radio ID mode: CM %u dest '%.10s'", res.last.fich.cm,
	      res.last.csd.dest);
}

static void test_noise(void)
{
	// Ten minutes of noise: syncs within three bits turn up now and then, a FICH never passes
	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	noise(&rx, 4800u * 600u);
	CHECK(res.firsts == 0 && res.voices == 0, "noise: %u transmissions, %u voices (%u syncs)", res.firsts,
	      res.voices, rx.syncs);
	printf("noise: %u false syncs in ten minutes, none with a FICH\n", rx.syncs);
}

static void test_vd1(void)
{
	// A V/D mode 1 frame built from the standard's layout: FICH dt 00, five DCH pieces of the CSD1 unit and five
	// 72-bit codec frames
	uint8_t frame[YSF_FRAME_DIBITS / 4u];
	memset(frame, 0, sizeof(frame));
	for (uint32_t i = 0; i < 40u; i++) {
		ysf_bit_put(frame, i, ((YSF_SYNC >> (39u - i)) & 1u) != 0);
	}
	ysf_fich_t f = { .fi = YSF_FI_COMM, .cs = 2, .fn = 0, .ft = 2, .dt = YSF_DT_VD1 };
	uint8_t air[YSF_DCH_BITS_LONG / 8u];
	ysf_fich_encode(ysf_fich_pack(&f), air);
	for (uint32_t i = 0; i < YSF_FICH_BITS; i++) {
		ysf_bit_put(frame, 40u + i, ysf_bit(air, i));
	}
	ysf_dch_encode((const uint8_t *)"CQ        M0ABC     ", 20, YSF_WHITEN_DATA, air);
	const uint8_t v72[9] = { 0x12, 0x34, 0x56, 0x78, 0x9A, 0xBC, 0xDE, 0xF0, 0x0F };
	for (uint32_t s = 0; s < 5u; s++) {
		for (uint32_t i = 0; i < 72u; i++) {
			ysf_bit_put(frame, 240u + 144u * s + i, ysf_bit(air, 72u * s + i));
			ysf_bit_put(frame, 240u + 144u * s + 72u + i, ysf_bit(v72, i));
		}
	}
	uint8_t dib[YSF_FRAME_DIBITS + YSF_SYNC_DIBITS];
	for (uint32_t i = 0; i < YSF_FRAME_DIBITS; i++) {
		dib[i] = (uint8_t)((ysf_bit(frame, 2u * i) ? 2u : 0u) | (ysf_bit(frame, 2u * i + 1u) ? 1u : 0u));
	}
	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	feed(&rx, dib, YSF_FRAME_DIBITS, false);
	CHECK(res.firsts == 1 && res.dt == YSF_DT_VD1, "vd1: frame");
	CHECK(res.voice72s == 5 && memcmp(res.v72, v72, 9) == 0, "vd1: %u codec frames", res.voice72s);
	CHECK(call_is(&res.last, "M0ABC", "CQ"), "vd1: CSD1 from FN 0");
}

static void test_fuzz(void)
{
	// Random symbols with frames of a real transmission spliced in at random places: no crash, the counters agree
	static uint8_t dib[YSF_FRAME_DIBITS * 20];
	uint32_t n = tx_stream(dib, sizeof(dib), "N0CALL", "ALL", 6);
	fuzz_t fz;
	fuzz_init(&fz, 0x5EED);
	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	for (long it = 0; it < fuzz_iters(3000); it++) {
		uint32_t kind = fuzz_below(&fz, 4);
		if (kind == 0) {
			uint32_t at = fuzz_below(&fz, n), len = fuzz_below(&fz, n - at) + 1u;
			feed(&rx, dib + at, len, fuzz_below(&fz, 2) != 0);
		} else {
			uint32_t len = fuzz_below(&fz, 700);
			for (uint32_t i = 0; i < len; i++) {
				ysf_rx_symbol(&rx, (int16_t)((int)fuzz_below(&fz, 65536) - 32768), (int16_t)fuzz_below(&fz, 4000));
			}
		}
		CHECK(rx.state <= YSF_RX_PAYLOAD && rx.pos <= YSF_PAYLOAD_DIBITS, "fuzz: state %u pos %u", rx.state, rx.pos);
	}
	CHECK(res.ends + res.losts <= res.firsts && res.firsts <= res.ends + res.losts + 1u,
	      "fuzz: %u started, %u ended, %u lost", res.firsts, res.ends, res.losts);
}

// --- the GPS a DN over carries (ysf_gps.h) ---

#if CONFIG_YSF_GPS
static void test_gps(void)
{
	ysf_gps_t g = { .lat = 222800000, .lon = 1141700000, .speed_kt = 12, .course = 275,
			.radio_id = YSF_GPS_RADIO_ID_FT70D, .seq = 1 };
	uint8_t f6[YSF_GPS_CHUNK], f7[YSF_GPS_CHUNK];
	CHECK(ysf_gps_encode(&g, f6, f7), "gps encode");

	// The frame the codec builds, byte for byte: header, seq, fix, model, degrees/minutes/hundredths
	CHECK(f6[0] == 0x22 && f6[1] == 0x62 && f6[2] == 1 && f6[3] == 0x01, "gps header");
	CHECK(f6[4] == YSF_GPS_RADIO_ID_FT70D, "gps model");
	CHECK(f6[5] == 22 && f6[6] == 16 && f6[7] == 80, "gps lat 22 deg 16.80: %u %u %u", f6[5], f6[6], f6[7]);
	// 114.17 east: degrees 114 > 99, so the hundreds go in bit 7 of the degrees byte
	CHECK(f6[8] == (0x80 | 14) && f6[9] == 10 && f7[0] == 20, "gps lon 114 deg 10.20: %02x %u %u", f6[8], f6[9],
	      f7[0]);
	CHECK(f7[1] == 12, "gps speed");
	CHECK(f7[2] == 1 && f7[3] == 19, "gps course 275: %u %u", f7[2], f7[3]);	// 275 = 0x0113
	CHECK(f7[7] == 0x03, "gps ETX");
	CHECK(f7[9] == 0x00, "gps tail");

	ysf_gps_t back;
	CHECK(ysf_gps_decode(f6, f7, &back), "gps decode");
	// 16.8 minutes of a degree is 16.8 / 60 * 1e7 = 2,800,000 exactly; the codec's 1667 per hundredth of a minute
	// gives the same to within a metre
	CHECK(back.lat > 222799000 && back.lat < 222801000, "gps lat back: %d", back.lat);
	CHECK(back.lon > 1141699000 && back.lon < 1141701000, "gps lon back: %d", back.lon);
	CHECK(back.speed_kt == 12 && back.course == 275, "gps speed and course back");
	CHECK(back.radio_id == YSF_GPS_RADIO_ID_FT70D && back.seq == 1, "gps model and seq back");

	// South and west: the hemisphere is the top bit of the hundredths byte
	ysf_gps_t s = { .lat = -229068000, .lon = -431729000, .speed_kt = YSF_GPS_NONE, .course = YSF_GPS_NONE,
			.radio_id = YSF_GPS_RADIO_ID_FT5D, .seq = 2 };
	CHECK(ysf_gps_encode(&s, f6, f7), "gps encode south-west");
	CHECK((f6[7] & 0x80) != 0 && (f7[0] & 0x80) != 0, "gps hemispheres set");
	CHECK(f7[1] == 0xFF && f7[2] == 0xFF && f7[3] == 0xFF, "gps no speed or course");
	ysf_gps_t sback;
	CHECK(ysf_gps_decode(f6, f7, &sback), "gps decode south-west");
	CHECK(sback.lat < 0 && sback.lon < 0, "gps hemispheres back");
	CHECK(sback.speed_kt == YSF_GPS_NONE && sback.course == YSF_GPS_NONE, "gps none back");

	// A frame that is not one: a bad checksum, a missing ETX, the "no fix" flag, a field out of range
	uint8_t b6[YSF_GPS_CHUNK], b7[YSF_GPS_CHUNK];
	CHECK(ysf_gps_encode(&g, b6, b7), "gps encode for the refusals");
	b7[8] ^= 0x01;					// somewhere in the checksum's span
	CHECK(!ysf_gps_decode(b6, b7, &back), "gps bad checksum refused");
	CHECK(ysf_gps_encode(&g, b6, b7), "gps encode again");
	b7[7] = 0x00;
	CHECK(!ysf_gps_decode(b6, b7, &back), "gps missing ETX refused");
	CHECK(ysf_gps_encode(&g, b6, b7), "gps encode again");
	b6[3] = 0x00;
	{	// the fix flag is outside the checksum? no: re-sign the frame so only the flag is wrong
		uint8_t t[YSF_GPS_LEN];
		memcpy(t, b6, YSF_GPS_CHUNK);
		memcpy(t + YSF_GPS_CHUNK, b7, YSF_GPS_CHUNK);
		uint32_t sum = 0;
		for (unsigned i = 0; i < 18; i++) {
			sum += t[i];
		}
		t[18] = (uint8_t)sum;
		memcpy(b6, t, YSF_GPS_CHUNK);
		memcpy(b7, t + YSF_GPS_CHUNK, YSF_GPS_CHUNK);
	}
	CHECK(!ysf_gps_decode(b6, b7, &back), "gps no-fix flag refused");

	// Longitude past the field's 180 and minutes at 60 are refused rather than read as somewhere else
	CHECK(ysf_gps_encode(&g, b6, b7), "gps encode again");
	{
		uint8_t t[YSF_GPS_LEN];
		memcpy(t, b6, YSF_GPS_CHUNK);
		memcpy(t + YSF_GPS_CHUNK, b7, YSF_GPS_CHUNK);
		t[6] = 60;	// latitude minutes
		uint32_t sum = 0;
		for (unsigned i = 0; i < 18; i++) {
			sum += t[i];
		}
		t[18] = (uint8_t)sum;
		memcpy(b6, t, YSF_GPS_CHUNK);
		memcpy(b7, t + YSF_GPS_CHUNK, YSF_GPS_CHUNK);
	}
	CHECK(!ysf_gps_decode(b6, b7, &back), "gps 60 minutes refused");
}

// A whole over that carries our position, through the transmitter and the receiver: the fix comes back where it went,
// and an over without one sends the callsign pairs it always did
static void test_gps_over(void)
{
	static uint8_t dib[YSF_FRAME_DIBITS * 20];
	ysf_tx_t tx;
	ysf_tx_config_t c;
	src_t s = { 0, 0 };
	tx_config(&c, "G4XYZ", "ALL", &s);
	c.gps = true;
	c.fix = (ysf_gps_t){ .lat = 222800000, .lon = 1141700000, .speed_kt = 12, .course = 275,
			     .radio_id = YSF_GPS_RADIO_ID_FT70D, .seq = 7 };
	ysf_tx_start(&tx, &c);
	uint32_t n = 0;
	int d;
	while ((d = ysf_tx_dibit(&tx)) >= 0 && n < sizeof dib) {
		dib[n++] = (uint8_t)d;
		if (tx.state == YSF_TX_VOICE && tx.frames >= 1u + 10u && !tx.stop) {
			ysf_tx_stop(&tx);
		}
	}
	// The over runs to FN 7 (FT 7) rather than the five frames of one without a position
	CHECK(n >= YSF_FRAME_DIBITS * 12u, "gps over: %u dibits", n);

	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	feed(&rx, dib, n, false);
	CHECK(res.firsts == 1 && res.ends == 1, "gps over: %u transmissions, %u ends", res.firsts, res.ends);
	CHECK(res.gpss == 1, "gps over: %u fixes", res.gpss);
	CHECK(res.last_gps.lat > 222799000 && res.last_gps.lat < 222801000, "gps over: lat %d", res.last_gps.lat);
	CHECK(res.last_gps.lon > 1141699000 && res.last_gps.lon < 1141701000, "gps over: lon %d", res.last_gps.lon);
	CHECK(res.last_gps.speed_kt == 12 && res.last_gps.course == 275, "gps over: speed and course");
	CHECK(res.last_gps.seq == 7, "gps over: seq");
	CHECK(call_is(&res.last, "G4XYZ", "ALL"), "gps over: callsigns still there");

	// The same over without one: no fix, and the five-frame pattern back
	ysf_tx_config_t c0;
	tx_config(&c0, "G4XYZ", "ALL", &s);
	ysf_tx_start(&tx, &c0);
	n = 0;
	while ((d = ysf_tx_dibit(&tx)) >= 0 && n < sizeof dib) {
		dib[n++] = (uint8_t)d;
		if (tx.state == YSF_TX_VOICE && tx.frames >= 1u + 10u && !tx.stop) {
			ysf_tx_stop(&tx);
		}
	}
	rx_setup(&rx, &res);
	feed(&rx, dib, n, false);
	CHECK(res.firsts == 1 && res.gpss == 0, "no gps: %u fixes", res.gpss);
}
#endif

static void test_wx_command(void)
{
	uint8_t c[YSF_WX_CMD_MAX];

	// Status (7.2): 00, 5D 71 5F, 27, ten spaces, 03, the byte sum: 17 bytes
	uint8_t n = ysf_wx_command(YSF_WX_DX, 0, NULL, c);
	CHECK(n == 17, "dx: %u bytes", n);
	const uint8_t dx[] = { 0x00, 0x5D, 0x71, 0x5F, 0x27, ' ', ' ', ' ', ' ', ' ', ' ',
			       ' ', ' ', ' ', ' ', 0x03 };
	uint8_t sum = 0;
	for (uint8_t i = 0; i < 16; i++) {
		sum = (uint8_t)(sum + dx[i]);
	}
	CHECK(memcmp(c, dx, 16) == 0, "dx: bytes");
	CHECK(c[16] == sum, "dx: sum %02x, want %02x", c[16], sum);

	// Connect 12345: the ID in five digits and five spaces
	n = ysf_wx_command(YSF_WX_CONNECT, 12345, NULL, c);
	CHECK(n == 17 && memcmp(c + 5, "12345     ", 10) == 0, "connect: '%.10s'", c + 5);

	// The room list's first entry in three digits after "01"
	n = ysf_wx_command(YSF_WX_ALL, 7, NULL, c);
	CHECK(n == 12 && memcmp(c + 5, "01007", 5) == 0, "list: '%.5s'", c + 5);

	// A search: "11", three spaces for the first page, the text in 16 upper case
	n = ysf_wx_command(YSF_WX_SEARCH, 1, "abcd", c);
	CHECK(n == 28 && memcmp(c + 5, "11   ABCD", 9) == 0, "search: '%.9s'", c + 5);

	// Disconnect: ten spaces
	n = ysf_wx_command(YSF_WX_DISCONNECT, 0, NULL, c);
	CHECK(n == 17 && memcmp(c + 5, "          ", 10) == 0, "disconnect");

	CHECK(ysf_wx_command(YSF_WX_NONE, 0, NULL, c) == 0, "no such command");
}

// A node's status reply (7.3): 18 bytes of its position, then its ID, its callsign, its name, its link state, the
// room's ID and name, CR, 03 and the sum
static void status_reply(uint8_t out[100], const char *state, const char *room_id, const char *room_name)
{
	memset(out, ' ', 100);
	out[0] = 0x00;
	out[1] = 0x5D;
	out[2] = 0x52;
	out[3] = 0x5F;
	out[4] = 0x26;
	memcpy(out + 23, "12345", 5);
	memcpy(out + 28, "GB3XX    ", 9);
	memcpy(out + 38, "My Node    ", 11);
	memcpy(out + 52, state, 2);
	memset(out + 54, ' ', 5);
	memcpy(out + 54, room_id, strlen(room_id));
	memset(out + 59, ' ', 16);
	memcpy(out + 59, room_name, strlen(room_name));
	out[75] = '\r';
	out[76] = 0x03;
	uint8_t sum = 0;
	for (uint32_t i = 0; i < 77; i++) {
		sum = (uint8_t)(sum + out[i]);
	}
	out[77] = sum;
}

static void test_wx_reply(void)
{
	ysf_wx_rx_t r;
	uint8_t rep[100];
	uint8_t c1[20], c2[20];

	// A status reply from a commercial node: 0x52 has 18 bytes of position before the fields
	status_reply(rep, "15", "12345", "Room One");
	memset(c1, ' ', 20);
	memset(c2, ' ', 20);
	for (uint32_t i = 0; i < 20; i++) {
		c2[i] = rep[i];
	}
	r.on = false;
	ysf_wx_rx_begin(&r);
	ysf_wx_rx_frame(&r, 1, 0, 3, c1, c2, 3);
	memcpy(c1, rep + 20, 20);
	memcpy(c2, rep + 40, 20);
	ysf_wx_rx_frame(&r, 2, 0, 3, c1, c2, 3);
	memcpy(c1, rep + 60, 20);
	memcpy(c2, rep + 80, 20);
	ysf_wx_rx_frame(&r, 3, 0, 3, c1, c2, 3);
	CHECK(ysf_wx_rx_end(&r), "status: parsed");
	CHECK(r.out.kind == YSF_WX_DX, "status: kind %u", r.out.kind);
	CHECK(r.out.connected, "status: in a room");
	CHECK(strcmp(r.out.node_id, "12345") == 0, "status: node id '%s'", r.out.node_id);
	CHECK(strcmp(r.out.node_call, "GB3XX") == 0, "status: node call '%s'", r.out.node_call);
	CHECK(strcmp(r.out.room_id, "12345") == 0, "status: room id '%s'", r.out.room_id);
	CHECK(strcmp(r.out.room_name, "Room One") == 0, "status: room name '%s'", r.out.room_name);

	// No room: "12"
	status_reply(rep, "12", "", "");
	ysf_wx_rx_begin(&r);
	memset(c1, ' ', 20);
	memset(c2, ' ', 20);
	for (uint32_t i = 0; i < 20; i++) {
		c2[i] = rep[i];
	}
	ysf_wx_rx_frame(&r, 1, 0, 3, c1, c2, 3);
	memcpy(c1, rep + 20, 20);
	memcpy(c2, rep + 40, 20);
	ysf_wx_rx_frame(&r, 2, 0, 3, c1, c2, 3);
	memcpy(c1, rep + 60, 20);
	memcpy(c2, rep + 80, 20);
	ysf_wx_rx_frame(&r, 3, 0, 3, c1, c2, 3);
	CHECK(ysf_wx_rx_end(&r), "no room: parsed");
	CHECK(!r.out.connected, "no room: not connected");
	CHECK(r.out.room_id[0] == '\0', "no room: no room id");

	// A frame lost: the reply is dropped whole
	status_reply(rep, "15", "12345", "Room One");
	ysf_wx_rx_begin(&r);
	memset(c1, ' ', 20);
	memset(c2, ' ', 20);
	for (uint32_t i = 0; i < 20; i++) {
		c2[i] = rep[i];
	}
	ysf_wx_rx_frame(&r, 1, 0, 3, c1, c2, 3);
	ysf_wx_rx_frame(&r, 2, 0, 3, c1, c2, 0);	// both CRCs failed
	CHECK(!ysf_wx_rx_end(&r), "lost frame: dropped");
}

// A room command through the transmitter and the receiver and into the replies' parser (7.1): our DT 1 transmission,
// its FN 0 callsigns, the command's bytes in FN 1 and the terminator
static void test_wx_over(void)
{
	static uint8_t dib[YSF_FRAME_DIBITS * 8];
	uint8_t cmd[YSF_WX_CMD_MAX];
	ysf_tx_t tx;
	ysf_tx_config_t c;
	src_t s = { 0, 0 };

	tx_config(&c, "G4XYZ", "ALL", &s);
	uint8_t n = ysf_wx_command(YSF_WX_CONNECT, 12345, NULL, cmd);
	c.data = true;
	c.payload_len = n;
	memcpy(c.payload, cmd, n);
	ysf_tx_start(&tx, &c);
	uint32_t d_count = 0;
	int d;
	while ((d = ysf_tx_dibit(&tx)) >= 0 && d_count < sizeof dib) {
		dib[d_count++] = (uint8_t)d;
	}
	// The header, FN 0 and FN 1 (17 bytes fit in one) and the terminator: four frames, no stop needed
	CHECK(d_count == YSF_FRAME_DIBITS * 4u, "wx over: %u dibits, %u frames", d_count, tx.frames);
	CHECK(tx.state == YSF_TX_DONE, "wx over: done");

	ysf_rx_t rx;
	rx_result_t res;
	rx_setup(&rx, &res);
	feed(&rx, dib, d_count, false);
	CHECK(res.firsts == 1 && res.ends == 1, "wx over: %u transmissions, %u ends", res.firsts, res.ends);
	CHECK(res.dt == YSF_DT_DATA_FR, "wx over: DT %u", res.dt);
	CHECK(res.data_frames == 2, "wx over: %u data frames", res.data_frames);	// FN 0 and FN 1: the terminator's
	// are the callsigns'
	CHECK(call_is(&res.last, "G4XYZ", "ALL"), "wx over: callsigns");

	// The command's bytes came out of FN 1's second channel
	uint8_t cmd2[YSF_WX_CMD_MAX];
	uint8_t m = ysf_wx_command(YSF_WX_CONNECT, 12345, NULL, cmd2);
	CHECK(m == n, "wx over: command length");
	CHECK(memcmp(res.data, cmd2, n) == 0, "wx over: the command's bytes");
}

int main(void)
{
	test_vectors();
	test_golay();
	test_fich_errors();
	test_dch_errors();
	test_vd2_errors();
	test_callsigns();
	test_stream();
	test_yaesu();
	test_preamble_radio_id();
	test_wx_command();
	test_wx_reply();
	test_wx_over();
#if CONFIG_YSF_GPS
	test_gps();
	test_gps_over();
#endif
	test_noise();
	test_vd1();
	test_fuzz();
	printf("%s ysfTest: %d failure(s)\n", failures ? "FAIL" : "ok", failures);
	return failures ? 1 : 0;
}
