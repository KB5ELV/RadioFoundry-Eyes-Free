// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The status readout (CONFIG_VOICE, docs/spec/voice-prompts.md 6): long USER_3 and Actions > Speak status say what
// the radio is set to, from the view the Home screen draws. Each part is a text the voice pack says: whole when it
// has it, else word by word (radio/voice_text.h)
#include "config.h"
#if CONFIG_VOICE	// the whole file
#include "ui_voice.h"

#include <string.h>

#include "fmt.h"
#include "font.h"
#include "i18n.h"
#include "ui_nav.h"
#include "ui_screens.h"
#include "ui_svc.h"
#include "radio/voice.h"
#include "radio/voice_text.h"

// "438.5" from 438500000: the decimals the frequency has (voice_text drops the trailing zeros)
static void sb_mhz(sbuf_t *b, uint32_t hz)
{
	sb_u32(b, hz / 1000000u, 1);
	sb_chr(b, '.');
	sb_u32(b, hz % 1000000u, 6);
}

static void say_freq(const char *what, uint32_t hz)
{
	char buf[32];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	if (what != NULL) {
		sb_str(&b, what);
		sb_chr(&b, ' ');
	}
	sb_mhz(&b, hz);
	(void)voice_say(buf);
}

// The transmit side, when it isn't the receive frequency: an offset a repeater uses ("plus 5 megahertz", "minus 600
// kilohertz"), else the transmit frequency itself
static void say_split(const channel_t *ch)
{
	if (ch->rx_only || ch->tx_hz == 0 || ch->tx_hz == ch->rx_hz) {
		return;
	}
	uint32_t d = ch->tx_hz > ch->rx_hz ? ch->tx_hz - ch->rx_hz : ch->rx_hz - ch->tx_hz;
	char buf[40];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	if (d <= 10000000u && d % 1000u == 0) {
		sb_str(&b, ch->tx_hz > ch->rx_hz ? "plus " : "minus ");
		if (d % 1000000u == 0) {
			sb_u32(&b, d / 1000000u, 1);
			sb_str(&b, " megahertz");
		} else {
			sb_u32(&b, d / 1000u, 1);
			sb_str(&b, " kilohertz");
		}
		(void)voice_say(buf);
	} else {
		say_freq("transmit", ch->tx_hz);
	}
}

static void say_num(const char *what, uint32_t v)
{
	char buf[32];
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	sb_str(&b, what);
	sb_chr(&b, ' ');
	sb_u32(&b, v, 1);
	(void)voice_say(buf);
}

// --- the screens (5.1) ---

// What was last said about the screen: compared after the next key
static struct {
	bool valid;
	uint8_t scr, depth;
	uint16_t arg, focus;
	uint32_t row, value;	// the focused row's label and value (hashes); on Home, the channel's
} said;

static uint32_t hash(const char *s)
{
	return voice_hash(s, strlen(s));
}

// Say text as the screen shows it: the first of its text alternates (font.h), control codes and icons left out
static void say_shown(const char *text)
{
	char buf[48];
	size_t n = 0;
	bool alt = false;
	for (const char *p = text; *p != 0 && n + 1 < sizeof buf; p++) {
		char c = *p;
		if (c == TEXT_ALT_OPEN[0]) {
			alt = true;		// the first alternate is said
		} else if (c == TEXT_ALT_NEXT[0] && alt) {
			while (*p != 0 && *p != TEXT_ALT_CLOSE[0]) {
				p++;		// the shorter ones are skipped
			}
			if (*p == 0) {
				break;
			}
			alt = false;
		} else if (c == TEXT_ALT_CLOSE[0]) {
			alt = false;
		} else {
			buf[n++] = (unsigned char)c < 0x20u || ((unsigned char)c >= 0x80u && (unsigned char)c < 0xA0u) ? ' ' : c;
		}
	}
	buf[n] = 0;
	if (n != 0) {
		(void)voice_say(buf);
	}
}

static void say_row(const ui_item_t *it, bool label)
{
	if (label) {
		say_shown(it->label);
	}
	say_shown(it->value);
	if (it->flags & UI_ITEM_DIM) {
		(void)voice_say("unavailable");
	}
}

// Home's channel: the VFO and its frequency, or the channel's name
static uint32_t home_id(const radio_view_t *v)
{
	return v->vfo ? v->ch.rx_hz ^ 0x80000000u : hash(v->ch.name) ^ v->channel_number;
}

static void say_home(const radio_view_t *v)
{
	if (v->vfo) {
		(void)voice_say("VFO");
		say_freq(NULL, v->ch.rx_hz);
	} else {
		(void)voice_say(v->ch.name);
	}
}

void ui_voice_key_done(void)
{
	const radio_view_t *v = ui_view();
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	uint8_t depth = ui_depth();
	bool screen = !said.valid || said.scr != f->scr || said.depth != depth || said.arg != f->arg;
	bool speak = voice_ready() && !voice_busy();	// busy: the key queued its own speech
	said.valid = true;
	said.scr = f->scr;
	said.depth = depth;
	said.arg = f->arg;
	if (depth == 0 || d == NULL) {
		uint32_t id = v != NULL ? home_id(v) : 0;
		if (speak && v != NULL && (screen || id != said.row)) {
			if (screen) {
				(void)voice_say("home");
			}
			say_home(v);
		}
		said.focus = 0;
		said.row = id;
		said.value = 0;
		return;
	}
	bool list = (d->flags & SF_LIST) && d->count != NULL && d->item != NULL && d->draw == NULL;
	uint16_t n = list ? d->count() : 0;
	ui_item_t it;
	it.label[0] = it.value[0] = 0;
	it.num = 0;
	it.flags = 0;
	if (list && f->focus < n) {
		d->item(f->focus, &it);
	}
	uint32_t row = hash(it.label), value = hash(it.value);
	if (speak) {
		if (screen) {
			if (d->prefix != TR_NONE) {
				say_shown(tr(d->prefix));
			}
			if (d->title != NULL) {
				say_shown(d->title());
			}
			if (d->body != NULL) {
				say_shown(d->body());
			}
			if (list && n == 0 && d->empty != TR_NONE) {
				say_shown(tr(d->empty));
			} else if (list && f->focus < n) {
				say_row(&it, true);
			}
		} else if (list && f->focus < n && (f->focus != said.focus || row != said.row)) {
			say_row(&it, true);
		} else if (list && f->focus < n && value != said.value) {
			say_row(&it, false);
		}
	}
	said.focus = f->focus;
	said.row = row;
	said.value = value;
}

bool ui_voice_status(void)
{
	const radio_view_t *v = ui_view();
	if (v == NULL || !voice_ready()) {
		return false;
	}
	voice_stop();
	const channel_t *ch = &v->ch;
	// Where: the zone and channel, or the VFO
	if (v->vfo) {
		(void)voice_say("VFO");
	} else {
		if (v->zone_name[0] != 0) {
			(void)voice_say("zone");
			(void)voice_say(v->zone_name);
		}
		say_num("channel", v->channel_number);
		(void)voice_say(ch->name);
	}
	// What: the mode and the frequencies
	(void)voice_say(ui_mode_name(ch->mode));
	say_freq(NULL, ch->rx_hz);
	say_split(ch);
	// Who: the talk target and the slot on DMR, the tone on FM
	if (ch->mode == RADIO_MODE_DMR) {
		if (v->dmr.target_id != 0) {
			say_num(v->dmr.target_private ? "private" : "talkgroup", v->dmr.target_id);
		}
		say_num("timeslot", ch->timeslot);
		say_num("color code", ch->color_code);
	} else if (ch->mode == RADIO_MODE_FM && ch->tx_tone.type != TONE_NONE) {
		char buf[24];
		sbuf_t b;
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "tone ");
		sb_tone(&b, &ch->tx_tone);
		(void)voice_say(buf);
	}
	// How: power, scan, battery
	(void)voice_say("power");
	(void)voice_say(ui_power_name(v->power, ch->tx_hz));
	if (v->scan != 0) {
		(void)voice_say("scan on");
	}
	if (v->battery_pct != 0) {
		char buf[24];
		sbuf_t b;
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "battery ");
		sb_u32(&b, v->battery_pct, 1);
		sb_str(&b, " percent");
		(void)voice_say(buf);
	}
	return true;
}

#endif
