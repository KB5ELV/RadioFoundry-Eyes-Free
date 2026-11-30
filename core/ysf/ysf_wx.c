// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Wires-X room commands and replies (ysf_wx.h, docs/spec/ysf-modem.md 6)
#include <string.h>
#include "ysf/ysf_wx.h"

// A command (7.2): a sequence byte, three bytes naming it, 0x27, its parameters in ASCII, space padded as a commercial
// portable sends them, 0x03, then the byte sum of everything before the sum. A reply has 0x26 where a command has 0x27
#define WX_PARAMS	0x27
#define WX_END		0x03

static const uint8_t code[4][3] = {
	{ 0x5D, 0x71, 0x5F },	// status: the node's ID, its callsign, the room it is in
	{ 0x5D, 0x23, 0x5F },	// connect
	{ 0x5D, 0x2A, 0x5F },	// disconnect
	{ 0x5D, 0x66, 0x5F },	// the room list (a search sends this too, with other parameters)
};

// v as n digits, the most significant first, into out
static void digits_put(uint8_t *out, uint32_t v, uint8_t n)
{
	while (n-- != 0) {
		out[n] = (uint8_t)('0' + v % 10u);
		v /= 10u;
	}
}

static uint8_t sum8(const uint8_t *d, uint16_t n)
{
	uint8_t s = 0;

	while (n-- != 0) {
		s = (uint8_t)(s + *d++);
	}
	return s;
}

uint8_t ysf_wx_command(uint8_t cmd, uint32_t arg, const char *text, uint8_t out[YSF_WX_CMD_MAX])
{
	uint8_t n = 0;

	if (cmd > YSF_WX_SEARCH) {
		return 0;
	}
	out[n++] = 0x00;	// the sequence byte: a portable counts its commands, one at a time here
	memcpy(out + n, code[cmd == YSF_WX_SEARCH ? YSF_WX_ALL : cmd], 3);
	n = (uint8_t)(n + 3u);
	out[n++] = WX_PARAMS;
	switch (cmd) {
	case YSF_WX_DX:
	case YSF_WX_DISCONNECT:
		memset(out + n, ' ', 10);
		n = (uint8_t)(n + 10u);
		break;
	case YSF_WX_CONNECT:
		digits_put(out + n, arg % 100000u, 5);	// the room's ID, in a field of ten
		memset(out + n + 5, ' ', 5);
		n = (uint8_t)(n + 10u);
		break;
	case YSF_WX_ALL:
		out[n++] = '0';
		out[n++] = '1';		// the list; the first entry in three digits
		digits_put(out + n, arg >= 1 && arg <= 999 ? arg : 1, 3);
		n = (uint8_t)(n + 3u);
		break;
	case YSF_WX_SEARCH:
		out[n++] = '1';
		out[n++] = '1';		// a search; the first entry in three digits (spaces for the first page)
		if (arg > 1 && arg <= 999) {
			digits_put(out + n, arg, 3);
		} else {
			memset(out + n, ' ', 3);
		}
		n = (uint8_t)(n + 3u);
		for (uint8_t i = 0; i < YSF_WX_TEXT_LEN; i++) {		// the text in 16, upper case, space padded
			char c = text != NULL && *text != '\0' ? *text++ : ' ';

			out[n++] = (uint8_t)(c >= 'a' && c <= 'z' ? c - 'a' + 'A' : c);
		}
		break;
	default:
		break;
	}
	out[n++] = WX_END;
	out[n] = sum8(out, n);
	return (uint8_t)(n + 1u);
}

// --- replies (7.3), parsed as their bytes come ---

#define ROOMS_AT	29u	// a list's first room entry
#define ROOM_LEN	50u
#define BLOCK_BYTES	260u	// a data transmission's first block: FN 1's 20 then 6 x 40
#define NEXT_BYTES	259u	// each later block: FN 1's 19 behind a 0x00, then 6 x 40

// A field as text: printable bytes kept, the rest a space, trailing spaces dropped, NUL terminated
static void text_of(const uint8_t *src, uint8_t n, char *out)
{
	for (uint8_t i = 0; i < n; i++) {
		out[i] = (src[i] >= 0x20 && src[i] < 0x7F) ? (char)src[i] : ' ';
	}
	while (n != 0 && out[n - 1u] == ' ') {
		n--;
	}
	out[n] = '\0';
}

static unsigned digits_of(const uint8_t *src, uint8_t n)
{
	unsigned v = 0;

	while (n-- != 0) {
		if (*src >= '0' && *src <= '9') {
			v = v * 10u + (unsigned)(*src - '0');
		}
		src++;
	}
	return v;
}

// A list's first bytes: 5D 46 5F where a status reply has 5D 52 5F
static bool is_list(const uint8_t *h)
{
	return h[1] == 0x5D && h[2] == 0x46 && h[3] == 0x5F;
}

void ysf_wx_rx_begin(ysf_wx_rx_t *r)
{
	memset(r, 0, offsetof(ysf_wx_rx_t, out));	// the reply being parsed; out keeps the last one taken
	r->on = true;
}

static void take(ysf_wx_rx_t *r, uint8_t b)
{
	uint16_t p = r->pos;

	if (p < YSF_WX_HDR) {
		r->hdr[p] = b;
	}
	if (p >= ROOMS_AT && is_list(r->hdr)) {
		// A room entry: '5', its ID, its name in 16, its users in 3, a description, CR
		unsigned j = (unsigned)(p - ROOMS_AT) / ROOM_LEN;
		unsigned i = (unsigned)(p - ROOMS_AT) % ROOM_LEN;

		r->rec[i] = b;
		if (i == ROOM_LEN - 1u && j < YSF_WX_ROOMS) {
			ysf_wx_room_t *room = &r->out.room[j];
			unsigned users = digits_of(r->rec + 22, 3);

			text_of(r->rec + 1, 5, room->id);
			text_of(r->rec + 6, 16, room->name);
			room->users = (uint8_t)(users > 255 ? 255 : users);
		}
	}
	// The end marker: a 0x03 and then the sum of every byte before it (the last such pair counts: the sum may itself
	// be 0x03, and a reply's frames go on past the end, padded)
	if (p != 0 && r->prev == WX_END && b == r->sum) {
		r->end = (uint16_t)(p + 1u);
	}
	r->sum = (uint8_t)(r->sum + b);
	r->prev = b;
	r->pos = (uint16_t)(p + 1u);
}

bool ysf_wx_rx_frame(ysf_wx_rx_t *r, uint8_t fn, uint8_t bn, uint8_t ft, const uint8_t c1[20], const uint8_t c2[20],
		     uint8_t ok)
{
	if (!r->on || fn == 0) {
		return false;	// FN 0 carries the callsigns again
	}
	// Blocks are counted as BN moves on: a reply of five blocks or more wraps its two bits to 0
	if (bn != r->bn) {
		r->blk = (uint8_t)(r->blk + ((bn - r->bn) & 3u));
		r->bn = bn;
	}
	uint16_t at = r->blk == 0 ? 0 : (uint16_t)(BLOCK_BYTES + (r->blk - 1u) * NEXT_BYTES);

	if (fn == 1) {
		// FN 1: the remarks in the first channel, data bytes in the second (a later block's first byte is 0x00)
		if (!(ok & 2u) || r->pos != at) {
			r->broken = true;
		} else {
			for (uint8_t i = r->blk != 0 ? 1u : 0u; i < 20u; i++) {
				take(r, c2[i]);
			}
		}
	} else {
		at = (uint16_t)(at + (r->blk != 0 ? 19u : 20u) + (fn - 2u) * 40u);
		if ((ok & 3u) != 3u || r->pos != at) {
			r->broken = true;
		} else {
			for (uint8_t i = 0; i < 20u; i++) {
				take(r, c1[i]);
			}
			for (uint8_t i = 0; i < 20u; i++) {
				take(r, c2[i]);
			}
		}
	}
	return fn == ft && ft < 7u;
}

bool ysf_wx_rx_end(ysf_wx_rx_t *r)
{
	if (!r->on) {
		return false;
	}
	r->on = false;
	if (r->broken || r->end == 0) {
		return false;
	}
	const uint8_t *h = r->hdr;
	ysf_wx_t *w = &r->out;
	uint16_t end = (uint16_t)(r->end - 1u);		// where the 0x03 is

	if (is_list(h) && end >= ROOMS_AT) {
		// A list and a search's result alike: [7..11] the node's ID, [12..21] its callsign, [22] '1' for a search,
		// [23..24] rooms on the page, [25..27] in all. A node may fill the page to 20 with blank entries (a search
		// with one match came as 20 rows): the page ends at the first entry without an ID, and at its count
		char call[sizeof w->node_call];
		unsigned k = 0;

		// A list names its node by callsign only: another node's name and room are not this one's
		text_of(h + 12, 10, call);
		if (strcmp(call, w->node_call) != 0) {
			w->node_name[0] = w->room_id[0] = w->room_name[0] = '\0';
			w->connected = false;
		}
		w->search = h[22] == '1';
		unsigned n = digits_of(h + 23, 2);
		while (k < n && k < YSF_WX_ROOMS && ROOMS_AT + (k + 1u) * ROOM_LEN <= end && w->room[k].id[0] != '\0') {
			k++;
		}
		w->rooms = (uint8_t)k;
		w->rooms_total = (uint16_t)digits_of(h + 25, 3);
		w->kind = YSF_WX_ALL;
		text_of(h + 7, 5, w->node_id);
		text_of(h + 12, 10, w->node_call);
		return true;
	}
	if (h[1] != 0x5D || h[3] != 0x5F) {
		return false;
	}
	// Status, connect and disconnect, in two layouts: a commercial repeater's node answers 0x52 (status) and 0x42
	// (connect, disconnect) with 18 bytes of its position before its ID; 0x51 and 0x41 have the fields from [5]. Then
	// the node's ID (5), its callsign (10), its name (14), its link state (2), the room's ID (5), its name (16). The
	// state is "12" with no room; a commercial node says "15" in a room, a hotspot gateway "13" linked to a reflector
	// and "10" when a connect failed (no such room; it is then out of any room)
	uint16_t o;

	switch (h[2]) {
	case 0x51: case 0x41: o = 5; break;
	case 0x52: case 0x42: o = 23; break;
	default: return false;
	}
	if (end < o + 52u) {
		return false;
	}
	w->connected = h[o + 29] == '1' && (h[o + 30] == '5' || h[o + 30] == '3');
	w->kind = (h[2] & 0xF0) == 0x50 ? YSF_WX_DX : w->connected ? YSF_WX_CONNECT : YSF_WX_DISCONNECT;
	text_of(h + o, 5, w->node_id);
	text_of(h + o + 5, 10, w->node_call);
	text_of(h + o + 15, 14, w->node_name);
	if (w->connected) {
		text_of(h + o + 31, 5, w->room_id);
		text_of(h + o + 36, 16, w->room_name);
	} else {
		w->room_id[0] = w->room_name[0] = '\0';
	}
	return true;
}
