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
#include "codeplug/codeplug_modes.h"
#include "radio/voice.h"
#include "radio/voice_text.h"
#include "radio/scan.h"
#include "radio/tones.h"
#include "settings/settings.h"
#include "board.h"
#include "hal_input.h"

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

// What opens a P25, NXDN or YSF channel, where FM has the tone: the NAC, the RAN and rate, or the DG-ID heard, as Home's
// chips show them
static void say_code(const radio_view_t *v)
{
#if CONFIG_P25
	if (v->ch.mode == RADIO_MODE_P25 && v->ch.kind != CODEPLUG_KIND_P25_TRUNK) {	// trunked: the system's own
		char buf[12];
		sbuf_t b;
		sb_init(&b, buf, sizeof buf);
		sb_str(&b, "NAC");
		for (int sh = 8; sh >= 0; sh -= 4) {	// digit by digit, as operators read one: not "two hundred ..."
			sb_chr(&b, ' ');
			sb_hex(&b, ((uint32_t)v->p25.rx_nac >> sh) & 0xFu, 1);
		}
		(void)voice_say(buf);
	}
#endif
#if CONFIG_NXDN
	if (v->ch.mode == RADIO_MODE_NXDN) {
		say_num("RAN", v->nxdn.tx_ran);
		(void)voice_say((v->nxdn.flags & RADIO_NXDN_9600) != 0 ? "9600 bit/s" : "4800 bit/s");
	}
#endif
#if CONFIG_YSF
	if (v->ch.mode == RADIO_MODE_YSF) {
		say_num("RX DG-ID", v->ysf.rx_dgid);
	}
#endif
	(void)v;
}

// --- the level (8) ---

// The player's options from the settings: phonetic spelling, and Morse code with its speed and pitch (section 14)
static void player_sync(void)
{
	voice_set_phonetic(ui_svc_setting_get(UI_SET_VOICE_PHONETIC) != 0);
#if CONFIG_VOICE_CW
	voice_set_morse(ui_svc_setting_get(UI_SET_VOICE_MORSE) != 0 ? (uint8_t)ui_svc_setting_get(UI_SET_MORSE_WPM) : 0u,
			(uint16_t)ui_svc_setting_get(UI_SET_MORSE_PITCH));
#endif
}

// The stored level, SETTINGS_VOICE_*, with the player's options handed to it
static uint8_t level(void)
{
	player_sync();
	return (uint8_t)ui_svc_setting_get(UI_SET_VOICE_PROMPTS);
}

static bool ready_done;	// the ready signal was given this start (ready_signal)
static bool more_open;		// the brief readout was just given: the key gives the full one (UI_VOICE_MORE_MS)
static uint32_t more_ms;	// when it was last still being said (ui_st.now_ms)

// --- the voice key at power-on (8.1) ---

// The levels in the order the key steps through them, and their beeps without a pack (Off: one error beep)
static const uint8_t boot_order[] = { SETTINGS_VOICE_MENUS, SETTINGS_VOICE_VERBOSE, SETTINGS_VOICE_STATUS,
				      SETTINGS_VOICE_OFF };
static const char *const boot_names[] = { "off", "status", "menus", "verbose" };	// by level

static struct {
	uint8_t state;		// 0 not started, 1 stepping, 2 done
	uint8_t step;		// boot_order index said last
	uint8_t beeps;		// left to sound for it (no pack)
	uint32_t key, ptt;	// raw key bits
	uint32_t next_ms;	// the next level is said then
	uint32_t beep_ms;	// the next beep then
	uint32_t busy_ms;	// the player was last heard then
} boot;

// The voice key: the key whose DTMF digit is '#' (a keypad radio's bottom right), PTT the keys that key it
static void boot_keys(void)
{
	for (uint8_t i = 0; i < board.keymap_len; i++) {
		const keymap_entry_t *m = &board.keymap[i];
		if (m->dtmf == '#') {
			boot.key |= 1u << m->bit;
		}
		if (m->short_action == ACT_PTT) {
			boot.ptt |= 1u << m->bit;
		}
	}
}

static void boot_say(uint32_t now_ms)
{
	uint8_t l = boot_order[boot.step];
	voice_stop();
	if (voice_ready()) {
		if (boot.step == 0) {
			(void)voice_say("Voice prompts");
		}
		(void)voice_say(boot_names[l]);
	} else if (l == SETTINGS_VOICE_OFF) {
		ui_svc_beep(UI_BEEP_ERROR);
	} else {
		boot.beeps = boot.step + 1u;	// Menus 1, Verbose 2, Status 3
		boot.beep_ms = now_ms;
	}
	boot.next_ms = now_ms + UI_VOICE_BOOT_STEP_MS;
}

void ui_voice_boot_reset(void)
{
	memset(&boot, 0, sizeof boot);
	ready_done = false;
}

bool ui_voice_boot_step(uint32_t now_ms, uint32_t raw)
{
	if (boot.state == 0) {
		if (boot.key == 0) {
			boot_keys();
			boot.next_ms = now_ms + UI_VOICE_BOOT_WAIT_MS;
		}
		if (boot.key == 0 || (raw & boot.key) == 0 || (raw & boot.ptt) != 0) {
			boot.state = 2;
			return false;
		}
		player_sync();	// Morse code needs no pack, and speaks at once
		if (voice_pack_pending() && (int32_t)(now_ms - boot.next_ms) < 0) {
			return true;	// the pack is still being checked (the caller polls it): speak, not beep
		}
		boot.state = 1;
		boot.step = 0;
		boot_say(now_ms);
		return true;
	}
	if (boot.state != 1) {
		return false;
	}
	if ((raw & boot.ptt) != 0) {	// PTT with it: cancelled, nothing stored
		voice_stop();
		boot.state = 2;
		return false;
	}
	if ((raw & boot.key) == 0) {	// released: the level said last is stored
		(void)ui_svc_setting_set(UI_SET_VOICE_PROMPTS, boot_order[boot.step]);
		voice_stop();
		if (voice_ready()) {
			(void)voice_say("saved");
		} else {
			ui_svc_beep(UI_BEEP_KEY);
		}
		boot.state = 2;
		return false;
	}
	if (boot.beeps != 0 && (int32_t)(now_ms - boot.beep_ms) >= 0) {
		ui_svc_beep(UI_BEEP_KEY);
		boot.beeps--;
		boot.beep_ms = now_ms + UI_VOICE_BOOT_BEEP_MS;
	}
	if (voice_busy()) {
		boot.busy_ms = now_ms;
	}
	// The next level once the last one has been said: Morse code at a slow speed takes longer than the step
	if ((int32_t)(now_ms - boot.next_ms) >= 0 && now_ms - boot.busy_ms >= UI_VOICE_BOOT_AFTER_MS) {
		boot.step = (uint8_t)((boot.step + 1u) % sizeof boot_order);
		boot_say(now_ms);
	}
	return true;
}

// --- the screens (5.1) ---

static uint8_t toast_seen;	// the last toast said (ui_st.toast_seq)
static bool answer;	// the key handled last asked the radio core for something (ui_voice_answer)
static void follow_value(void);
#if CONFIG_SATELLITE_TLE
static bool satellite_tunes(const radio_view_t *v);
static bool satellite_row(void);
#endif
static void events(const radio_view_t *v);
static void banner_say(const radio_view_t *v);
static void caller_say(const radio_view_t *v);
static void screen_self(const radio_view_t *v);
#if CONFIG_HOTSPOT
static void hotspot_say(void);
#endif
static void ready_signal(void);
static void lock_cue(bool key);
static void quick_watch_poll(const radio_view_t *v);

// What was last said about the screen: compared after the next key
static struct {
	bool valid;
	uint8_t scr, depth;
	uint16_t arg, focus;
	uint32_t row, value;	// the focused row's label and value (hashes); on Home, the channel's; on a screen that draws
				// itself, what its speak returned
} said;

static uint32_t hash(const char *s)
{
	return voice_hash(s, strlen(s));
}

// Say buf's first n characters, less a word cut at the end when part is set, and keep that word for the next piece.
// Returns how many characters are kept
static size_t say_piece(char *buf, size_t n, bool part)
{
	size_t cut = n;
	while (part && cut != 0 && buf[cut - 1] != ' ') {
		cut--;
	}
	if (cut == 0) {
		cut = n;	// one long word
	}
	char next = buf[cut];
	buf[cut] = 0;
	if (cut != 0) {
		(void)voice_say(buf);
	}
	buf[cut] = next;
	memmove(buf, buf + cut, n - cut);
	return n - cut;
}

// Say text as the screen shows it: the first of its text alternates (font.h), control codes and icons left out, each
// line on its own
static void say_shown(const char *text)
{
	const char *q = text;
	while ((unsigned char)*q >= 0x20u && !((unsigned char)*q >= 0x80u && (unsigned char)*q < 0xA0u)) {
		q++;
	}
	if (*q == 0) {		// nothing to leave out: said as it is, however long (a question is longer than buf)
		if (q != text) {
			(void)voice_say(text);
		}
		return;
	}
	char buf[48];
	size_t n = 0;
	bool alt = false;
	for (const char *p = text; *p != 0; p++) {
		char c = *p;
		if (n + 1 == sizeof buf) {
			n = say_piece(buf, n, true);
		}
		if (c == '\n') {
			n = say_piece(buf, n, false);
		} else if (c == TEXT_ALT_OPEN[0]) {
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
			if (n == 1 && buf[0] == ' ') {
				n = 0;	// an icon before the text ("Zone from Joe")
			}
		}
	}
	(void)say_piece(buf, n, false);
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

// A channel outside the radio's bands is silent and Home says why: so does the readout. Not a synthesizer without lock
// (rx_unlocked), which Home words the same: right after a channel change that is still the last channel's
static void say_off_band(const radio_view_t *v)
{
	if (v->rx_off_band && v->ch.rx_hz != 0) {	// 0: no channel to tune
		say_shown(TR(DENY_WHY_CANT_TUNE, "Can't tune this frequency"));
	}
}

// Home's channel: "VFO" and the frequency, or the channel's place in the zone and its name ("3, Valley"); the zone
// first when it is new, and last that the radio can't tune to it
static void say_home(const radio_view_t *v, bool zone)
{
	if (zone && !v->vfo && v->zone_name[0] != 0) {
		(void)voice_say("zone");
		(void)voice_say(v->zone_name);
	}
	if (v->vfo) {
		(void)voice_say("VFO");
		say_freq(NULL, v->ch.rx_hz);
	} else {
		if (v->zone_size != 0) {
			char buf[8];
			sbuf_t b;
			sb_init(&b, buf, sizeof buf);
			sb_u32(&b, (uint32_t)v->zone_pos + 1u, 1);
			(void)voice_say(buf);
		}
		(void)voice_say(v->ch.name);
	}
	say_off_band(v);
}

// The channel last said or seen (home_id), for ui_voice_tick
static struct {
	bool valid;
	uint32_t id;
	uint16_t zone;
	uint32_t cand;		// dual watch: a new channel seen, not yet held (UI_VOICE_DUAL_PASSES)
	uint8_t held;
} chan;


// A toast ("Saved to channel", "Save busy: try again") is the answer to what was just done: said after it
static void toast_say(void)
{
	if (ui_st.toast_seq == toast_seen) {
		return;
	}
	toast_seen = ui_st.toast_seq;
	if (ui_st.toast != NULL && voice_ready() && level() >= SETTINGS_VOICE_STATUS) {
		say_shown(ui_st.toast);
	}
}

static uint8_t monitor_wait;	// UI passes left for the monitor to change (ui_voice_monitor)
static bool monitor_was;

void ui_voice_monitor(void)
{
	monitor_was = ui_view()->monitor;
	monitor_wait = UI_VOICE_FOLLOW_PASSES;
}

// The Monitor toggle key's answer, at Status and above as a toast is: what the monitor is now, not what was asked
static void monitor_say(const radio_view_t *v)
{
	if (monitor_wait == 0) {
		return;
	}
	monitor_wait--;
	if (v->monitor == monitor_was) {
		return;
	}
	monitor_wait = 0;
	if (voice_ready() && level() >= SETTINGS_VOICE_STATUS) {
		voice_stop();	// on Quick settings its tile may have said "On" already
		say_shown(TR(KEYFN_VALUE_MONITOR, "Monitor"));
		say_shown(v->monitor ? TR(VALUE_ON, "On") : TR(VALUE_OFF, "Off"));
	}
}

void ui_voice_tick(void)
{
	player_sync();	// before anything asks voice_ready: Morse code needs no pack
	ready_signal();
	lock_cue(false);	// a lock by itself; a key's lock is cued in ui_voice_key_done
	quick_watch_poll(ui_view());	// and the baseline for the next key's follower (pass_cues)
	if (more_open) {
		if (voice_busy()) {
			more_ms = ui_st.now_ms;	// counted from the end of the brief readout
		} else if (ui_st.now_ms - more_ms >= UI_VOICE_MORE_MS) {
			more_open = false;
		}
	}
	const radio_view_t *v = ui_view();
	if (v == NULL) {
		toast_say();
		return;
	}
	monitor_say(v);	// first: it answers the key
	events(v);
	banner_say(v);
	caller_say(v);
#if CONFIG_HOTSPOT
	hotspot_say();
#endif
	screen_self(v);
#if CONFIG_DUAL_WATCH
	if (ui_dual_view_off_sel()) {
		// Dual watch, the receiver on its way between the channels: not the operator's channel (Verbose read every
		// hop, and a key could hardly get a word in)
		follow_value();
		toast_say();
		return;
	}
#endif
#if CONFIG_SATELLITE_TLE
	if (satellite_tunes(v)) {	// after a satellite: not a new channel
		follow_value();
		toast_say();
		return;
	}
#endif
	uint32_t id = home_id(v);
	bool zone = chan.valid && v->zone_index != chan.zone;
	bool changed = chan.valid && (id != chan.id || zone);
	if (changed && v->scan == SCAN_DUAL) {
		// Dual watch: a new channel counts once it holds for UI_VOICE_DUAL_PASSES passes. What the receiver's
		// hopping shows for a pass or two is not the operator's channel; a key or the knob's new one holds
		if (id != chan.cand) {
			chan.cand = id;
			chan.held = 0;
		}
		if (++chan.held < UI_VOICE_DUAL_PASSES) {
			follow_value();
			toast_say();
			return;
		}
	}
	chan.held = 0;
	chan.valid = true;
	chan.id = id;
	chan.zone = v->zone_index;
	// A zone or VFO scan moves through the channels on its own: its stops are an event of their own (section 11, step
	// 4). Dual watch (SCAN_DUAL) is a scan too, but its view stays on the selected channel, so a new one is said
	bool scanning = v->scan != SCAN_OFF && v->scan != SCAN_DUAL;
	if (changed && !scanning && voice_ready() && level() >= SETTINGS_VOICE_STATUS) {
		voice_stop();	// a knob turned fast: only the channel it stops on is finished
		say_home(v, zone);
	}
	follow_value();
	toast_say();
}

// --- events (section 11, step 4) ---

static struct {
	bool valid;
	uint8_t scan, phase, battery;
	bool denied;		// PTT was refused: the reason is said when PTT is let go
	char why[48], fix[48];	// taken as it was refused (the radio core silences prompts while PTT is held)
} ev;

static struct {
	bool saying;		// a screen that opened by itself is being said
	bool again;		// a transmission cut it
} self;

// An event stops what is being said, but not who calls for help
static void event_cut(void)
{
	if (!self.saying) {
		voice_stop();
	}
}

// A scan stopping on a signal or ending by itself, and the battery going low or critical: said at Status and above,
// cutting into whatever was said. A scan started or stopped by a key has its toast ("Scanning this zone", "Scan
// stopped"); one that ends on its own (resume Stop, the first signal) says where it is
static void events(const radio_view_t *v)
{
	bool was = ev.valid;
	uint8_t scan = v->scan, phase = v->scan_phase, battery = v->battery;
	bool zone_vfo = scan == SCAN_ZONE || scan == SCAN_VFO;
	bool held = was && zone_vfo && ev.scan == scan && phase == SCAN_PH_HOLD && ev.phase != SCAN_PH_HOLD;
	bool ended = was && scan == SCAN_OFF && (ev.scan == SCAN_ZONE || ev.scan == SCAN_VFO) &&
		     ui_st.toast_seq == toast_seen;	// no toast: not a key's stop
	bool batt = was && battery > ev.battery;
	bool refused = false;
	if (v->state == RS_TX_DENIED && !ev.denied) {
		ev.denied = true;
		(void)ui_deny_text(v, v->tx_deny, ev.why, sizeof ev.why);
		const char *fix = ui_deny_fix(v);
		str_copy(ev.fix, sizeof ev.fix, fix != NULL ? fix : "");
	} else if (v->state != RS_TX_DENIED && ev.denied) {
		ev.denied = false;
		refused = true;
	}
	ev.valid = true;
	ev.scan = scan;
	ev.phase = phase;
	ev.battery = battery;
	if (!voice_ready() || level() < SETTINGS_VOICE_STATUS) {
		return;
	}
	if (held || ended) {
		event_cut();
		say_home(v, false);	// where the scan stopped
		chan.id = home_id(v);	// said: not again as a channel change
		chan.zone = v->zone_index;
	}
	if (refused) {
		// The screen showed NO TX and why while PTT was held; the operator hears it once PTT is let go
		voice_stop();
		say_shown(TR(ACTIVITY_STATE_CANT_TRANSMIT, "Can't transmit"));
		say_shown(ev.why);
		say_shown(ev.fix);
	}
	if (batt) {
		event_cut();
		(void)voice_say(battery >= RADIO_BATT_CRITICAL ? "battery critical" : "battery low");
		if (v->battery_pct != 0) {
			char buf[12];	// "20 percent"
			sbuf_t b;
			sb_init(&b, buf, sizeof buf);
			sb_u32(&b, v->battery_pct, 1);
			sb_str(&b, " percent");
			(void)voice_say(buf);
		}
	}
}

// A banner: a message that arrived ("Message from Joe"), a call alert, a private call, a zone offered, the result of
// something sent ("Delivered to Joe"; "No answer from Joe", "Not delivered: send again"), the radio about to switch off.
// At Status and above. Not caused by a key, so it waits for the radio to be quiet (5.2), and starts again if a
// transmission cut it: a message can take two acknowledgments, 1.5 s apart
static struct {
	uint8_t seen;		// the last banner taken (ui_st.banner_seq)
	bool due;		// still to be said
	bool saying;
	bool up;		// on the screen at the last pass
	uint32_t active_ms;	// the radio last received or transmitted
	const char *note;	// ui_voice_note: said the same way, with no banner
} bn;

void ui_voice_note(const char *text)
{
	bn.note = text;
}

// The banner's second line is said too, but not a message's own words (section 1). What PTT does for a call or an alert
// is a hint: at Verbose only
static bool banner_text(uint8_t kind)
{
	if (kind == UI_BANNER_CALL_ALERT || kind == UI_BANNER_PRIVATE) {
		return level() >= SETTINGS_VOICE_VERBOSE;
	}
	return kind != UI_BANNER_MESSAGE && kind != UI_BANNER_APRS_MESSAGE;
}

// The radio has neither received nor transmitted for a moment: what no key asked for can be said
static bool quiet(void)
{
	return ui_st.now_ms - bn.active_ms >= UI_VOICE_BANNER_QUIET_MS;
}

static void banner_say(const radio_view_t *v)
{
	const ui_banner_t *b = &ui_st.banner;
	if (ui_st.banner_seq != bn.seen) {
		bn.seen = ui_st.banner_seq;
		bn.due = b->kind != UI_BANNER_NONE;
		bn.saying = false;
	}
	bn.up = b->kind != UI_BANNER_NONE;
	if (v->state == RS_RX || v->state == RS_TX) {
		bn.active_ms = ui_st.now_ms;
	}
	if (bn.saying && v->state == RS_TX) {
		bn.saying = false;
		bn.due = true;
	} else if (bn.saying && !voice_busy()) {
		bn.saying = false;
	}
	if ((!bn.due && bn.note == NULL) || !quiet()) {
		return;
	}
	const char *note = bn.note;
	bool due = bn.due;
	bn.note = NULL;
	bn.due = false;
	if (!voice_ready() || level() < SETTINGS_VOICE_STATUS) {
		return;
	}
	if (note != NULL) {
		say_shown(note);
	}
	if (due) {
		say_shown(b->title);
		if (banner_text(b->kind)) {
			say_shown(b->text);
		}
		bn.saying = true;
	}
}

// --- who called (5.5) ---

static struct {
#if CONFIG_DMR
	char text[RADIO_CALLER_TEXT_MAX + 1];	// the last caller heard, "" none yet; the ID database's whole text fits
#else
	char text[32];
#endif
	bool to_us;		// in a private call to us
	bool due;		// to be named once the radio is quiet
	bool saying;		// the name is being said, and nothing after it (voice_mark is still mark)
	uint32_t mark;
	uint32_t named;		// who was named last (hash), and when
	uint32_t named_ms;
} caller;

// A call is heard: the squelch is open, or a digital call is played (not another talkgroup's, nor an encrypted one)
static bool call_played(const radio_view_t *v)
{
	if (v->state != RS_RX) {
		return false;
	}
	switch (v->ch.mode) {
#if CONFIG_DMR
	case RADIO_MODE_DMR: return v->dmr.state == RDMR_RX;
#endif
#if CONFIG_P25
	case RADIO_MODE_P25: return (v->p25.flags & RADIO_P25_PLAYED) != 0;
#endif
#if CONFIG_NXDN
	case RADIO_MODE_NXDN: return (v->nxdn.flags & RADIO_NXDN_PLAYED) != 0;
#endif
#if CONFIG_YSF
	case RADIO_MODE_YSF: return (v->ysf.flags & RADIO_YSF_PLAYED) != 0;
#endif
	default: return true;
	}
}

// After a call the caller's name, talker alias, callsign or ID (Settings > Sound > Say callers), at Status and above.
// Not over a call, whose audio it would cover (the next one cuts it), and not once the operator answers: they know who it
// was
static void caller_say(const radio_view_t *v)
{
	if (caller.saying && (!voice_busy() || voice_mark() != caller.mark)) {
		caller.saying = false;	// said to the end, or a key or an event has spoken since: that isn't cut
	}
	if (caller.saying && call_played(v)) {
		voice_stop();
		caller.saying = false;
		caller.named = 0;	// not heard whole: the same station is named again after this call
	}
	if (ui_caller_heard(v, caller.text, sizeof caller.text, &caller.to_us)) {
		caller.due = true;
		return;
	}
	if (v->state == RS_TX) {
		caller.due = false;
	}
	if (!caller.due || !quiet()) {
		return;
	}
	caller.due = false;
	if (ui_svc_setting_get(UI_SET_VOICE_CALLER) == 0 || !voice_ready() || level() < SETTINGS_VOICE_STATUS) {
		return;
	}
	uint32_t id = hash(caller.text) + caller.to_us;
	if (id == caller.named && ui_st.now_ms - caller.named_ms < UI_VOICE_CALLER_AGAIN_MS) {
		return;
	}
	caller.named = id;
	caller.named_ms = ui_st.now_ms;
	say_shown(caller.text);
	if (caller.to_us) {
		say_shown(TR(CALL_VALUE_PRIVATE_TO_YOU, "Private to you"));
	}
	caller.saying = true;
	caller.mark = voice_mark();
}

// The ready signal (8), once per start when the pack check is done: two rising notes, "ready", or an error tone when
// the pack is missing or damaged, so the operator knows the radio is up and whether it will speak. Nothing at Off

static void ready_signal(void)
{
	if (ready_done || voice_pack_pending()) {
		return;
	}
	ready_done = true;
	uint8_t how = (uint8_t)ui_svc_setting_get(UI_SET_VOICE_READY);
	if (how == SETTINGS_VREADY_OFF || level() == SETTINGS_VOICE_OFF) {
		return;
	}
	if (!voice_ready()) {
		ui_svc_beep(UI_BEEP_ERROR);
	} else if (how == SETTINGS_VREADY_VOICE) {
		(void)voice_say("ready");
	} else {
		ui_svc_beep(UI_BEEP_READY);
	}
}

bool ui_voice_keys_live(void)
{
	return voice_ready() && level() >= SETTINGS_VOICE_STATUS;
}

// --- typing (5.1): the text editor and the digit entry ---

// A character as it is said: a letter by name (the player spells it, phonetically when that's on), punctuation by
// its name
static void say_char(char c)
{
	static const char marks[] = " ,'&()@_!?";
	static const char *const names[] = { "space", "comma", "apostrophe", "ampersand", "open bracket", "close bracket",
					      "at", "underscore", "exclamation mark", "question mark" };
	const char *m = c != 0 ? strchr(marks, c) : NULL;
	if (m != NULL) {
		(void)voice_say(names[m - marks]);
		return;
	}
	char one[2] = { c, 0 };
	(void)voice_say(one);
}

static const char *const text_modes[] = { "capitals", "numbers", "lower case", "pinyin" };

// What was last said of the text being typed
static struct {
	uint8_t len, mode;
	char last;		// its last character
	uint32_t hash;
} typed;

static void typed_note(const char *text, uint8_t len, uint8_t mode)
{
	typed.len = len;
	typed.mode = mode;
	typed.last = len != 0 ? text[len - 1] : 0;
	typed.hash = voice_hash(text, len);
}

// The text editor after a key: on opening, the mode and the text so far; then the character a key typed or stepped
// to, "deleted" and the one Back took, or the new mode. True when it is the top screen
static bool text_key_done(bool screen, bool speak)
{
	const char *text;
	uint8_t len, mode;
	if (!ui_text_state(&text, &len, &mode)) {
		return false;
	}
	if (speak) {
		if (screen) {
			(void)voice_say(text_modes[mode & 3u]);
			if (len != 0) {
				say_shown(text);
			} else {
				(void)voice_say("empty");
			}
		} else if (mode != typed.mode) {
			(void)voice_say(text_modes[mode & 3u]);
		} else if (len < typed.len) {
			(void)voice_say("deleted");
			say_char(typed.last);
		} else if (len != 0 && voice_hash(text, len) != typed.hash) {
			say_char(text[len - 1]);	// typed, or the multi-tap's next letter in its place
		}
	}
	typed_note(text, len, mode);
	return true;
}

// The digit entry (a frequency typed on Home, a quick tile's TX frequency): the digit typed, or "deleted"; nothing
// when it ends
static uint8_t entry_seen;

static bool entry_key_done(bool speak)
{
	uint8_t n = ui_st.entry_len;
	if (n == entry_seen) {
		return false;
	}
	if (speak) {
		if (n > entry_seen && n <= UI_ENTRY_MAX) {
			say_char(ui_st.entry_digits[n - 1u]);
		} else if (n < entry_seen && n != 0) {
			(void)voice_say("deleted");	// to none: OK set it (the new channel or frequency is said) or Back left
		}
	}
	entry_seen = n;
	return n != 0;	// an entry under way says only its digits
}

// The digits typed into a row's editor ("145.5_"), a list's filter or Find
#define ROW_TYPING	0x80u	// ui_item_t.flags, set here only: value holds what was typed so far
static struct {
	bool open;		// a row's editor is open
	bool on;		// ... one that shows what was typed
	char text[20];		// what was typed at the last key
} field;

// Cut a row's value at the first place still to type ("145.5_", "33.7___ N") and mark the row
static void row_typing(ui_item_t *it)
{
	char *p = strchr(it->value, '_');
	if (p != NULL && ((it->flags & UI_ITEM_EDIT) || p[1] == 0)) {	// else a name with one in it
		*p = 0;
		it->flags |= ROW_TYPING;
	}
}

static bool is_mark(char c)
{
	return c == '.' || c == ':' || c == ' ' || c == '-' || c == '/';
}

// The character a key typed or took: the first of s that isn't a mark the editor puts in by itself
static char key_char(const char *s)
{
	const char *p = s;
	while (is_mark(*p)) {
		p++;
	}
	return *p != 0 ? *p : *s;
}

// s is what one key types: a character, with the marks around it
static bool one_key(const char *s)
{
	size_t n = 0;
	for (const char *p = s; *p != 0; p++) {
		n += !is_mark(*p);
	}
	return n == 1 || (n == 0 && s[0] != 0);
}

// What a key did to the text typed: the character it typed, or "deleted" and the one Back took. The rest isn't said
// again; a text that replaced the old one is
static void field_say(const char *t)
{
	const char *was = field.text;
	size_t k = 0;
	while (was[k] != 0 && was[k] == t[k]) {
		k++;
	}
	if (t[k] == 0 && one_key(was + k)) {
		(void)voice_say("deleted");
		say_char(key_char(was + k));
	} else if (t[0] == 0) {
		(void)voice_say("deleted");
	} else if (was[k] == 0 && one_key(t + k)) {
		say_char(key_char(t + k));
	} else if (t[1] == 0) {
		say_char(t[0]);		// typed over the old value
	} else {
		say_shown(t);
	}
}

// The digits typed into a list: Find's, or the filter's
static const char *list_query(const ui_scr_def_t *d)
{
	return (d->flags & SF_FIND) ? ui_find_query() : (d->flags & SF_FILTER) ? ui_filter_text() : "";
}

static uint8_t follow;	// UI passes left to watch the focused row's value after a key (ui_voice_tick)
static uint8_t follow_cues;	// cue_count before its key: a cue played since answered for the key (Monitor's own)
static uint8_t pass_cues;	// cue_count at the end of the last pass or key, so before the next key

// The Tone tile when the sides' tones differ: it shows "T100.0 R67.0", which has no entry and would be spelled
// without its points, so each side that has a tone is named by its word ("transmit 100.0 receive 67.0"; Morse code
// sends TX and RX)
static void tone_sides(const channel_t *ch, char *out, size_t cap)
{
	sbuf_t b;
	sb_init(&b, out, cap);
	if (ch->tx_tone.type != TONE_NONE) {
		sb_str(&b, "transmit ");
		sb_tone(&b, &ch->tx_tone);
	}
	if (ch->rx_tone.type != TONE_NONE) {
		sb_str(&b, ch->tx_tone.type != TONE_NONE ? " receive " : "receive ");
		sb_tone(&b, &ch->rx_tone);
	}
}

// The screen's focused row: true for a list (Quick settings' tiles count as one), with its row count, the focus and
// the row; the row is empty when there is none
static bool focused_row(const ui_frame_t *f, const ui_scr_def_t *d, const radio_view_t *v, uint16_t *n_out,
			uint16_t *focus_out, ui_item_t *it)
{
	bool quick = f->scr == SCR_QUICK;	// drawn as tiles: read as a list of them
	bool list = quick || ((d->flags & SF_LIST) && d->count != NULL && d->item != NULL && d->draw == NULL);
	uint16_t n = quick ? UI_QUICK_TILES : list ? d->count() : 0;
	uint16_t focus = quick ? ui_st.quick_focus : f->focus;
	it->label[0] = it->value[0] = 0;
	it->num = 0;
	it->flags = 0;
	it->cue = 0;
#if CONFIG_SATELLITE_TLE
	if (f->scr == SCR_SATELLITE) {	// draws itself: read as a list of the satellites
		focus = 0;
		*n_out = ui_satellite_spoken(&focus, it);
		*focus_out = focus;
		return true;
	}
	if (f->scr == SCR_SATELLITE_PASSES && focus < n) {
		ui_satellite_pass_spoken(focus, it);
		*n_out = n;
		*focus_out = focus;
		return true;
	}
#endif
	if (quick && focus < n) {
		// The tile's label is its key's digit and its name ("5Power"): said "5, Power" so the key is heard too
		char label[sizeof it->label - 2];
		if (!ui_quick_tile(focus, v, &ui_st, label, sizeof label, it->value, sizeof it->value)) {
			it->flags |= UI_ITEM_DIM;
		}
		if (ui_quick_kind(focus, v) == QT_TONE && !ui_st.quick_edit && !tones_same(&v->ch.tx_tone, &v->ch.rx_tone)) {
			tone_sides(&v->ch, it->value, sizeof it->value);	// editing, it shows the one tone
		}
		it->cue = ui_quick_cue(focus, v, &ui_st);
		sbuf_t b;
		sb_init(&b, it->label, sizeof it->label);
		sb_chr(&b, label[0]);
		sb_str(&b, ", ");
		sb_str(&b, label[0] != 0 ? label + 1 : "");
	} else if (list && focus < n) {
		d->item(focus, it);
		row_typing(it);
	}
	*n_out = n;
	*focus_out = focus;
	return list;
}

void ui_voice_answer(void)
{
	answer = true;
}

#if CONFIG_SATELLITE_TLE
// --- the satellites (5.3) ---

static struct {
	uint8_t tuned;		// UI passes left in which the frequency is still a satellite's
	bool home;		// Home was reached meanwhile: its channel is said once it is back
	bool due;		// the tracking state is said at at_ms, for a key
	uint32_t at_ms;
} sat;

// While a satellite is tracked its Doppler shift moves the VFO's frequency every few seconds, and stopping puts the old
// one back a pass or more later: none of it is a new channel. Then the channel is compared with the one from before
static bool satellite_tunes(const radio_view_t *v)
{
	if (ui_satellite_tracking()) {
		sat.tuned = UI_VOICE_DUAL_PASSES;
		return true;
	}
	if (sat.tuned != 0) {
		sat.tuned--;
		return true;
	}
	if (sat.home) {
		sat.home = false;
		if (ui_depth() == 0 && voice_ready() && level() >= SETTINGS_VOICE_MENUS) {
			say_home(v, false);
			chan.valid = true;
			chan.id = home_id(v);
			chan.zone = v->zone_index;
		}
	}
	return false;
}

// After a key on the detail screen: the name is said now, the tracking state when the radio core has taken the key
// (satellite_row). Returns what to keep as the value said
static uint32_t satellite_key_done(bool moved, bool speak, uint32_t value)
{
	if (answer || (moved && speak)) {
		sat.due = true;
		sat.at_ms = ui_st.now_ms + UI_VOICE_ANSWER_MS;
		return 0;
	}
	return moved ? value : said.value;	// else a change not said yet is still news
}

// Every UI pass on a satellite screen, what changed with no key. Detail: the tracking state ("Visible": it came up), at
// Status and above, as an event. Pass list: how the prediction goes, then the first pass, which gets the focus when it
// is done. True on either screen
static bool satellite_row(void)
{
	const ui_frame_t *f = ui_frame();
	bool detail = f->scr == SCR_SATELLITE;
	if (!detail && f->scr != SCR_SATELLITE_PASSES) {
		return false;
	}
	if (!said.valid || f->scr != said.scr || ui_depth() != said.depth || f->arg != said.arg) {
		return true;	// the key that opened it hasn't been answered yet
	}
	ui_item_t it;
	it.label[0] = it.value[0] = 0;
	it.flags = 0;
	if (!detail) {
		ui_satellite_pass_spoken(f->focus != 0 ? f->focus : 1u, &it);	// row 0 is the elements' age
		uint32_t row = hash(it.label);
		if (it.label[0] != 0 && row != said.row) {	// none while the passes are being replaced
			said.row = row;
			said.value = hash(it.value);
			said.focus = f->focus;
			if (voice_ready() && level() >= SETTINGS_VOICE_MENUS) {
				say_row(&it, true);
			}
		}
		return true;
	}
	uint16_t place;
	if (ui_satellite_spoken(&place, &it) == 0 || (sat.due && (int32_t)(ui_st.now_ms - sat.at_ms) < 0)) {
		return true;
	}
	uint32_t value = hash(it.value);
	if (value != said.value) {
		said.value = value;
		if (voice_ready() && level() >= SETTINGS_VOICE_STATUS) {
			// Rising and setting can't wait; a scan or dual watch that ended is said first, then what it does here
			if (!sat.due && ui_satellite_tracking()) {
				voice_stop();
			}
			say_row(&it, false);
		}
	}
	sat.due = false;
	return true;
}
#endif

// The row's value as compared with the one said: one that changes by itself (an age) never counts as new
static uint32_t row_value(const ui_item_t *it)
{
	return (it->flags & UI_ITEM_LIVE) ? 0 : hash(it->value);
}

static void say_place(uint16_t focus, uint16_t n)
{
	char buf[16];	// "3 of 12"
	sbuf_t b;
	sb_init(&b, buf, sizeof buf);
	sb_u32(&b, (uint32_t)focus + 1u, 1);
	sb_str(&b, " of ");
	sb_u32(&b, n, 1);
	(void)voice_say(buf);
}

// The top screen draws itself: what it says of itself, when it is new or a key changed it. noinline, as list_done: only
// one of the two is on the stack
static __attribute__((noinline)) void page_done(const ui_scr_def_t *d, bool screen, bool speak)
{
	uint32_t page = d->speak(NULL, false);
	if (speak && (screen || page != said.value)) {
		(void)d->speak(say_shown, screen);
		if (screen && !(d->flags & SF_HINT_FN) && d->hint != TR_NONE && level() >= SETTINGS_VOICE_VERBOSE) {
			say_shown(tr(d->hint));
		}
	}
	said.focus = 0;
	said.row = 0;
	said.value = page;
	follow = 0;
}

// Tone cues (Settings > Sound > Tone cues; voice-prompts.md 15), with or without speech: a key that reaches a list's
// first or last row, two high or two low tones; a key that changes a row's value, its place in its choices
// (ui_item_t.cue), lowest to highest pitch
static bool cues(void)
{
	return ui_svc_setting_get(UI_SET_VOICE_CUES) != 0;
}

static uint8_t cue_count;	// value cues played, so a watch knows one already answered (quick_watch_poll)

void ui_voice_cue(uint8_t cue)
{
	if (cues() && cue >= UI_CUE_LOW && cue <= UI_CUE_HIGH) {
		ui_svc_beep((uint8_t)(UI_BEEP_CUE_1 + cue - UI_CUE_LOW));
		cue_count++;
	}
}

void ui_voice_cue_after(uint8_t cue, uint32_t ms)
{
	if (cues() && cue >= UI_CUE_LOW && cue <= UI_CUE_HIGH) {
		ui_svc_beep_after((uint8_t)(UI_BEEP_CUE_1 + cue - UI_CUE_LOW), ms);
		cue_count++;
	}
}

void ui_voice_cue_limit(void)
{
	if (cues()) {
		ui_svc_beep(UI_BEEP_ERROR);
	}
}

static struct {
	uint8_t passes;		// left to watch; 0 = none
	int8_t tile;
	uint8_t cue, count;	// the tile's cue and cue_count when pressed
} qwatch;

void ui_voice_quick_watch(int tile)
{
	qwatch.passes = cues() ? UI_VOICE_FOLLOW_PASSES : 0;
	qwatch.tile = (int8_t)tile;
	qwatch.cue = ui_quick_cue(tile, ui_view(), &ui_st);
	qwatch.count = cue_count;
}

static void quick_watch(const radio_view_t *v);

static void quick_watch_poll(const radio_view_t *v)
{
	quick_watch(v);
	pass_cues = cue_count;	// a key's cues come before the next pass, and its follower counts from here
}

static void quick_watch(const radio_view_t *v)
{
	if (qwatch.passes == 0) {
		return;
	}
	if (cue_count != qwatch.count) {
		qwatch.passes = 0;	// a cue already answered for the press
		return;
	}
	if (follow != 0) {
		return;		// the list follows the focused tile itself, and cues it if it lands meanwhile (follow_value)
	}
	qwatch.passes--;
	uint8_t c = ui_quick_cue(qwatch.tile, v, &ui_st);
	if (c != 0 && c != qwatch.cue) {
		qwatch.passes = 0;
		ui_voice_cue_after(c, UI_VOICE_CUE_SETTLE_MS);
	}
}

static void cue_value(const ui_item_t *it)
{
	ui_voice_cue(it->cue);
}

// The key lock: locked, an octave down; unlocked, an octave up; a key pressed while locked, the locked one again. By
// the lock's state, so a lock by itself (Settings > Display > Auto-lock) is heard too
static bool lock_cued;	// ui_st.locked when last cued

static void lock_cue(bool key)
{
	if (ui_st.locked != lock_cued) {
		lock_cued = ui_st.locked;
		if (cues()) {
			ui_svc_beep(lock_cued ? UI_BEEP_CUE_LOCKED : UI_BEEP_CUE_UNLOCKED);
		}
	} else if (key && ui_st.locked && cues()) {
		ui_svc_beep(UI_BEEP_CUE_LOCKED);
	}
}

// The top screen is a list, or read as one: the focused row, or what a key did to it
static __attribute__((noinline)) void list_done(const ui_frame_t *f, const ui_scr_def_t *d, const radio_view_t *v,
						bool screen, bool speak)
{
	uint16_t n, focus;
	ui_item_t it;
	bool list = focused_row(f, d, v, &n, &focus, &it);
	uint32_t row = hash(it.label), value = row_value(&it);
#if CONFIG_SATELLITE_TLE
	if (f->scr == SCR_SATELLITE) {
		value = satellite_key_done(screen || row != said.row, speak, value);
		it.value[0] = 0;
	}
#endif
	bool typing = (it.flags & ROW_TYPING) != 0, open = typing || (it.flags & UI_ITEM_EDIT);
	const char *query = typing ? "" : list_query(d);
	if (screen) {
		field.on = field.open = false;
		field.text[0] = 0;
	}
	// A digit typed into Find or the filter, or Back: that key, then the row that is left first. A list reached again
	// with its filter still set says only its row
	bool found = !typing && !field.on && strcmp(query, field.text) != 0 && (!screen || query[1] == 0);
	if (speak && found) {
		field_say(query);
	}
	bool moved = screen || found || focus != said.focus || row != said.row;
	if (speak && list && n == 0) {
		if (query[0] != 0) {
			if (screen || found) {
				say_shown(TR(LIST_EMPTY_NO_MATCH, "No match: Back deletes a key"));
			}
		} else if (screen && d->empty != TR_NONE) {
			say_shown(tr(d->empty));
		}
	} else if (speak && list && focus < n) {
		if (moved) {
			say_row(&it, true);
			if (!screen && level() >= SETTINGS_VOICE_VERBOSE) {
				say_place(focus, n);
			}
		} else if ((value != said.value || open != field.open) && ui_st.toast_seq == toast_seen) {
			// The value, also when its editor opened or closed on the same one: nothing else tells. A key that
			// changed the value and toasted (the Mode tile: "VFO: YSF") is answered by its toast: the value
			// here may still be the old one, the radio core applying the change a pass later
			if (field.on && open) {
				field_say(it.value);
			} else if (typing && it.value[0] != 0 && it.value[1] == 0) {
				say_char(it.value[0]);	// a digit opened the editor
			} else if (typing) {
				(void)voice_say(text_modes[1]);	// "numbers": the editor is open, as in the text editor
				(void)voice_say(it.value[0] != 0 ? it.value : "empty");
			} else {
				say_row(&it, false);
			}
		}
	}
	if (list && focus < n && !screen && !found) {
		if (moved && focus != said.focus && n > 1 && (focus == 0 || focus == n - 1)) {
			if (cues()) {
				ui_svc_beep(focus == 0 ? UI_BEEP_CUE_TOP : UI_BEEP_CUE_BOTTOM);
			}
		} else if (!moved && value != said.value && ui_st.toast_seq == toast_seen) {
			cue_value(&it);
		}
	}
	field.on = typing || (field.on && !moved && open);
	field.open = open;
	str_copy(field.text, sizeof field.text, field.on ? it.value : query);
	said.focus = focus;
	said.row = row;
	said.value = value;
	// A value the radio core applies a pass or more after the key (a quick tile's TX frequency) is said when it
	// lands; a toast already answered for one (the Mode tile)
	follow = list && focus < n && ui_st.toast_seq == toast_seen ? UI_VOICE_FOLLOW_PASSES : 0;
	follow_cues = pass_cues;
}

// What the top screen shows, against what was last said of it. speak false: only noted, as if it had been said
static void screen_done(bool speak)
{
	const radio_view_t *v = ui_view();
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	uint8_t depth = ui_depth();
	bool screen = !said.valid || said.scr != f->scr || said.depth != depth || said.arg != f->arg;
	said.valid = true;
	said.scr = f->scr;
	said.depth = depth;
	said.arg = f->arg;
	if (text_key_done(screen, speak) || entry_key_done(speak)) {
		return;
	}
	if (depth == 0 || d == NULL) {
		uint32_t id = v != NULL ? home_id(v) : 0;
		if (speak && v != NULL && screen) {
			(void)voice_say("home");	// a new channel without a new screen: ui_voice_tick says it
#if CONFIG_SATELLITE_TLE
			sat.home = sat.tuned != 0;	// still the satellite's frequency
			if (!sat.home)
#endif
			{
				say_home(v, false);
				chan.valid = true;
				chan.id = id;
				chan.zone = v->zone_index;
			}
		}
		said.focus = 0;
		said.row = id;
		said.value = 0;
		return;
	}
	if (speak && screen) {
		if (f->scr == SCR_QUICK) {
			say_shown(TR(QUICK_TITLE, "Quick"));
		}
		if (d->flags & SF_FIND) {
			say_shown(TR(LIST_TITLE_FIND, "Find: "));	// else "3, Valley" is a channel's place and name
		}
		if (d->prefix != TR_NONE) {
			say_shown(tr(d->prefix));
		}
		if (d->title != NULL) {
			say_shown(d->title());
		}
		if (d->body != NULL) {
			say_shown(d->body());
		}
	}
	if (d->speak != NULL) {
		page_done(d, screen, speak);
	} else {
		list_done(f, d, v, screen, speak);
	}
}

void ui_voice_key_done(void)
{
	lock_cue(true);
	bn.saying = false;	// the key stopped it
	self.saying = false;
	self.again = false;
	if (bn.up && ui_st.banner.kind == UI_BANNER_NONE) {
		bn.due = false;	// the key opened or closed the banner before it was said
	}
	// Queued: the key queued speech of its own (the status readout). Not voice_busy: right after the key's
	// voice_stop the audio side may not have dropped the frames it was cut from yet, and the row would go unsaid
	screen_done(voice_ready() && !voice_queued() && level() >= SETTINGS_VOICE_MENUS);
	answer = false;
	pass_cues = cue_count;
}

// ui_voice_tick: a screen that opened or closed with no key (5.4). An emergency and an incoming call are said at once,
// over a call too, and again after a transmission that cut them; the others wait until the radio is quiet and the last
// prompt has been said. At Status and above, as an event; that one closed, and news on a screen that draws itself (the
// GPS found its position), at Menus and above, as the screens a key opens
static void screen_self(const radio_view_t *v)
{
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	if (voice_pack_pending()) {
		return;		// just started: the crash question waits for the voice
	}
	bool on_air = v->state == RS_RX || v->state == RS_TX;
	if (self.saying && v->state == RS_TX) {
		self.saying = false;
		self.again = true;
	} else if (self.saying && !voice_busy()) {
		self.saying = false;
	}
	bool screen = said.valid ? f->scr != said.scr || ui_depth() != said.depth : ui_depth() != 0;
	bool news = said.valid && !screen && f->arg == said.arg && d != NULL && d->speak != NULL &&
		    d->speak(NULL, false) != said.value;
	if (!screen && !news && !self.again) {
		return;
	}
	bool urgent = f->scr == SCR_EMERGENCY || f->scr == SCR_INCOMING_CALL;
	bool closed = screen && said.valid && ui_depth() < said.depth;
	uint8_t need = urgent || (screen && !closed) || self.again ? SETTINGS_VOICE_STATUS : SETTINGS_VOICE_MENUS;
	// Where the operator is after a screen closed isn't worth saying once a call goes on (PTT answered the incoming
	// call), nor after the volume, which closes a moment after its last key
	if (!voice_ready() || level() < need || (closed && (on_air || said.scr == SCR_VOLUME))) {
		self.again = false;
		screen_done(false);
		return;
	}
	if (v->state == RS_TX || (!urgent && (voice_busy() || !quiet()))) {
		return;
	}
	if (urgent) {
		bn.due = bn.due || bn.saying;	// a banner it cuts is said after it
		bn.saying = false;
		voice_stop();
	}
	if (self.again || news) {
		said.valid = said.valid && !self.again && !urgent;	// all of it: another station calls, or it was cut
	}
	self.again = false;
	screen_done(true);
	self.saying = urgent;
}

#if CONFIG_HOTSPOT
// Hotspot mode covers every screen: said when it starts (a host can start it) and once it runs, and that it stopped,
// unless the toast of the key that stopped it says so. At Status and above
static void hotspot_say(void)
{
	static uint8_t seen;
	uint8_t now = ui_hotspot_speak(NULL);
	if (now == seen) {
		return;
	}
	seen = now;
	if (!voice_ready() || level() < SETTINGS_VOICE_STATUS) {
		return;
	}
	if (now != 0) {
		(void)ui_hotspot_speak(say_shown);
	} else if (ui_st.toast == NULL) {
		say_shown(TR(HOTSPOT_TOAST_STOPPED, "Hotspot stopped"));
	}
}
#endif

// ui_voice_tick: the focused row's value changed after the key, without another: said now
static void follow_value(void)
{
#if CONFIG_SATELLITE_TLE
	if (satellite_row()) {
		follow = 0;
		return;
	}
#endif
	if (follow == 0) {
		return;
	}
	follow--;
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	if (d == NULL || ui_depth() == 0 || f->scr != said.scr || ui_depth() != said.depth || f->arg != said.arg) {
		follow = 0;
		return;
	}
	uint16_t n, focus;
	ui_item_t it;
	if (!focused_row(f, d, ui_view(), &n, &focus, &it) || focus >= n || focus != said.focus ||
	    hash(it.label) != said.row) {
		follow = 0;
		return;
	}
	uint32_t value = row_value(&it);
	if (value != said.value) {
		said.value = value;
		follow = 0;	// once: a row that keeps changing (a meter) isn't followed
		if (cue_count == follow_cues) {
			cue_value(&it);
		}
		if (voice_ready() && level() >= SETTINGS_VOICE_MENUS) {
			voice_stop();	// what was said of the old value
			say_row(&it, false);
		}
	}
}

// The status key on a screen that draws itself: the screen again, as its values are now (the GPS, who calls), each time.
// Not the volume, which closes by itself. False on any other screen
static bool screen_status(void)
{
#if CONFIG_HOTSPOT
	if (ui_hotspot_speak(say_shown) != 0) {
		return true;
	}
#endif
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	if (d == NULL || d->speak == NULL || f->scr == SCR_VOLUME) {
		return false;
	}
	if (d->prefix != TR_NONE) {
		say_shown(tr(d->prefix));
	}
	said.value = d->speak(say_shown, true);
	return true;
}

bool ui_voice_status(bool full)
{
	if (level() == SETTINGS_VOICE_OFF) {
		return false;
	}
	const radio_view_t *v = ui_view();
	if (v == NULL || !voice_ready()) {
		return false;
	}
	voice_stop();
#if CONFIG_SATELLITE_TLE
	if (!full && ui_frame()->scr == SCR_SATELLITE && ui_satellite_status(say_shown)) {
		more_open = false;
		return true;	// each time: the key again gives the antenna's next direction, not the channel
	}
#endif
	if (!full && screen_status()) {
		more_open = false;
		return true;
	}
	const channel_t *ch = &v->ch;
	if (!full && !more_open) {
		// Brief: the mode, the channel ("3, Valley", or "VFO" and the frequency) and the power; the key again while
		// it speaks or soon after goes on to the full readout
		(void)voice_say(ui_mode_name(ch->mode));
		say_home(v, false);
		(void)voice_say("power");
		(void)voice_say(ui_power_name(v->power, ch->tx_hz));
		more_open = true;
		more_ms = ui_st.now_ms;
		return true;
	}
	more_open = false;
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
	say_off_band(v);
	say_split(ch);
	// Who: the talk target and the slot on DMR, the tone and the squelch on FM, the other modes' own code
	if (ch->mode == RADIO_MODE_DMR) {
#if CONFIG_DMR
		if (v->dmr.target_id != 0) {
			say_num(v->dmr.target_private ? "private" : "talkgroup", v->dmr.target_id);
		}
#endif
		say_num("timeslot", ch->timeslot);
		say_num("color code", ch->color_code);
	} else if (ch->mode == RADIO_MODE_FM) {
		char buf[24];
		sbuf_t b;
		if (ch->tx_tone.type != TONE_NONE) {
			sb_init(&b, buf, sizeof buf);
			sb_str(&b, "tone ");
			sb_tone(&b, &ch->tx_tone);
			(void)voice_say(buf);
		}
		// The level in use, as the Quick menu's tile shows it: the channel's own, the radio's or a change not saved
		say_shown(TR(QUICK_LABEL_SQUELCH, TEXT_ALT_OPEN "Squelch" TEXT_ALT_NEXT "SQL" TEXT_ALT_CLOSE));
		sb_init(&b, buf, sizeof buf);
		sb_u32(&b, v->squelch, 1);
		(void)voice_say(buf);
	} else {
		say_code(v);
	}
	// How: power, scan or dual watch, battery
	(void)voice_say("power");
	(void)voice_say(ui_power_name(v->power, ch->tx_hz));
	if (v->scan == SCAN_DUAL) {
		say_shown(TR(DUAL_TOAST_ON, "Dual watch on"));	// a scan in the view, not to the operator
	} else if (v->scan != SCAN_OFF) {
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
	// Who was heard last
	if (caller.text[0] != 0) {
		say_shown(TR(HUB_ROW_LAST_CALLER, "Last caller"));
		say_shown(caller.text);
	}
	return true;
}

#endif
