// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The status readout (CONFIG_VOICE, docs/spec/voice-prompts.md 6): long USER_3 and Actions > Speak status say what
// the radio is set to, from the view the Home screen draws. Each part is a text the voice pack says: whole when it
// has it, else word by word (radio/voice_text.h)
#include "config.h"
#if CONFIG_VOICE	// the whole file
#include "ui_voice.h"

#include "fmt.h"
#include "ui_nav.h"
#include "ui_screens.h"
#include "ui_svc.h"
#include "radio/voice.h"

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

bool ui_voice_status(void)
{
	const radio_view_t *v = ui_view();
	if (v == NULL || !voice_ready()) {
		voice_open();	// the first press reads the pack; the next one speaks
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
