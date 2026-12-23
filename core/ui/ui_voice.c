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
static uint8_t more_window;	// quiet UI passes after the brief readout in which the key gives the full one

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
static void ready_signal(void);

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

// Home's channel: "VFO" and the frequency, or the channel's place in the zone and its name ("3, Valley"); the zone
// first when it is new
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

void ui_voice_tick(void)
{
	player_sync();	// before anything asks voice_ready: Morse code needs no pack
	ready_signal();
	if (more_window != 0 && !voice_busy()) {
		more_window--;	// counted from the end of the brief readout
	}
	const radio_view_t *v = ui_view();
	if (v == NULL) {
		toast_say();
		return;
	}
	events(v);
	banner_say(v);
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
		voice_stop();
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
		voice_stop();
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

// A message that arrived ("Message from Joe") and the result of something sent ("Delivered to Joe"; "No answer from
// Joe", "Not delivered: send again"), from the banner, at Status and above. Not caused by a key, so it waits for the
// radio to be quiet (5.2), and starts again if a transmission cut it: a message can take two acknowledgments, 1.5 s
// apart
static struct {
	uint8_t seen;		// the last banner taken (ui_st.banner_seq)
	bool due;		// still to be said
	bool text;		// its second line too: why a send failed. Not a message's own words
	bool saying;
	bool up;		// on the screen at the last pass
	uint32_t active_ms;	// the radio last received or transmitted
} bn;

static void banner_say(const radio_view_t *v)
{
	const ui_banner_t *b = &ui_st.banner;
	if (ui_st.banner_seq != bn.seen) {
		bn.seen = ui_st.banner_seq;
		bn.text = b->kind == UI_BANNER_RESULT;
		bn.due = bn.text || b->kind == UI_BANNER_MESSAGE || b->kind == UI_BANNER_APRS_MESSAGE;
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
	if (!bn.due || ui_st.now_ms - bn.active_ms < UI_VOICE_BANNER_QUIET_MS) {
		return;
	}
	bn.due = false;
	if (!voice_ready() || level() < SETTINGS_VOICE_STATUS) {
		return;
	}
	say_shown(b->title);
	if (bn.text) {
		say_shown(b->text);
	}
	bn.saying = true;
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

static uint8_t follow;	// UI passes left to watch the focused row's value after a key (ui_voice_tick)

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
		sbuf_t b;
		sb_init(&b, it->label, sizeof it->label);
		sb_chr(&b, label[0]);
		sb_str(&b, ", ");
		sb_str(&b, label[0] != 0 ? label + 1 : "");
	} else if (list && focus < n) {
		d->item(focus, it);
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
			if (!sat.due) {
				voice_stop();
			}
			say_row(&it, false);
		}
	}
	sat.due = false;
	return true;
}
#endif

void ui_voice_key_done(void)
{
	const radio_view_t *v = ui_view();
	const ui_frame_t *f = ui_frame();
	const ui_scr_def_t *d = f->scr < SCR_COUNT ? ui_scr[f->scr] : NULL;
	uint8_t depth = ui_depth();
	bn.saying = false;	// the key stopped it
	if (bn.up && ui_st.banner.kind == UI_BANNER_NONE) {
		bn.due = false;	// the key opened or closed the banner before it was said
	}
	bool screen = !said.valid || said.scr != f->scr || said.depth != depth || said.arg != f->arg;
	// Queued: the key queued speech of its own (the status readout). Not voice_busy: right after the key's
	// voice_stop the audio side may not have dropped the frames it was cut from yet, and the row would go unsaid
	bool speak = voice_ready() && !voice_queued() && level() >= SETTINGS_VOICE_MENUS;
	said.valid = true;
	said.scr = f->scr;
	said.depth = depth;
	said.arg = f->arg;
	if (text_key_done(screen, speak) || entry_key_done(speak)) {
		answer = false;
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
		answer = false;
		said.focus = 0;
		said.row = id;
		said.value = 0;
		return;
	}
	bool quick = f->scr == SCR_QUICK;
	uint16_t n, focus;
	ui_item_t it;
	bool list = focused_row(f, d, v, &n, &focus, &it);
	uint32_t row = hash(it.label), value = hash(it.value);
#if CONFIG_SATELLITE_TLE
	if (f->scr == SCR_SATELLITE) {
		value = satellite_key_done(screen || row != said.row, speak, value);
		it.value[0] = 0;
	}
#endif
	answer = false;
	if (speak) {
		if (screen) {
			if (quick) {
				say_shown(TR(QUICK_TITLE, "Quick"));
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
			if (list && n == 0 && d->empty != TR_NONE) {
				say_shown(tr(d->empty));
			} else if (list && focus < n) {
				say_row(&it, true);
			}
		} else if (list && focus < n && (focus != said.focus || row != said.row)) {
			say_row(&it, true);
			if (level() >= SETTINGS_VOICE_VERBOSE) {
				char buf[16];	// "3 of 12"
				sbuf_t b;
				sb_init(&b, buf, sizeof buf);
				sb_u32(&b, (uint32_t)focus + 1u, 1);
				sb_str(&b, " of ");
				sb_u32(&b, n, 1);
				(void)voice_say(buf);
			}
		} else if (list && focus < n && value != said.value && ui_st.toast_seq == toast_seen) {
			// A key that changed the value and toasted (the Mode tile: "VFO: YSF") is answered by its toast:
			// the value here may still be the old one, the radio core applying the change a pass later
			say_row(&it, false);
		}
	}
	said.focus = focus;
	said.row = row;
	said.value = value;
	// A value the radio core applies a pass or more after the key (a quick tile's TX frequency) is said when it
	// lands; a toast already answered for one (the Mode tile)
	follow = list && focus < n && ui_st.toast_seq == toast_seen ? UI_VOICE_FOLLOW_PASSES : 0;
}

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
	uint32_t value = hash(it.value);
	if (value != said.value) {
		said.value = value;
		follow = 0;	// once: a row that keeps changing (a meter) isn't followed
		if (voice_ready() && level() >= SETTINGS_VOICE_MENUS) {
			voice_stop();	// what was said of the old value
			say_row(&it, false);
		}
	}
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
		more_window = 0;
		return true;	// each time: the key again gives the antenna's next direction, not the channel
	}
#endif
	const channel_t *ch = &v->ch;
	if (!full && more_window == 0) {
		// Brief: the mode, the channel ("3, Valley", or "VFO" and the frequency) and the power; the key again while
		// it speaks or soon after goes on to the full readout
		(void)voice_say(ui_mode_name(ch->mode));
		say_home(v, false);
		(void)voice_say("power");
		(void)voice_say(ui_power_name(v->power, ch->tx_hz));
		more_window = UI_VOICE_MORE_PASSES;
		return true;
	}
	more_window = 0;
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
