// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The menu readout (core/ui/ui_voice.c, docs/spec/voice-prompts.md 5.1) on the simulated UI: after each key, what the
// player was asked to say. The player is a fake that keeps the texts; radio/voice.c has its own test
#include <stdio.h>
#include <string.h>
#include "sim/ui_sim.h"
#include "ui/ui_app.h"
#include "ui/ui_voice.h"
#include "ui/ui_nav.h"
#include "radio/voice.h"
#include "config.h"
#include "board.h"
#include "hal_input.h"
#include "settings/settings.h"
#include "radio/scan.h"
#include "ui/ui_svc.h"
#include "codeplug/codeplug_modes.h"

static int checks, failures;
#define CHECK(cond)                                                                                                \
	do {                                                                                                       \
		checks++;                                                                                          \
		if (!(cond)) {                                                                                     \
			failures++;                                                                                \
			printf("FAIL %s:%d: %s (said: \"%s\")\n", __FILE__, __LINE__, #cond, said);                \
		}                                                                                                  \
	} while (0)

// --- the fake player: what was queued since the last key, "|" between texts ---
static char said[2048];	// a page of diagnostics on the tallest screen
static bool ready = true, busy, talking;

static bool phonetic;
static voice_pack_state_t pack_state = VOICE_PACK_OK;
static int beeps;	// ui_svc_beep calls (the stub's hook)

static bool pending;	// the pack still being checked
static uint8_t last_beep = 0xFF;
static int cues;	// tone cues among them (UI_BEEP_CUE_*), and the last
static uint8_t last_cue = 0xFF;

static uint8_t morse_wpm;	// voice_set_morse: 0 speech
static uint16_t morse_hz;

bool voice_ready(void) { return ready; }
bool voice_pack_pending(void) { return pending; }
void voice_set_phonetic(bool on) { phonetic = on; }
void voice_set_morse(uint8_t wpm, uint16_t hz) { morse_wpm = wpm; morse_hz = hz; }
void voice_get_stats(voice_stats_t *out)
{
	memset(out, 0, sizeof *out);
	out->pack = (uint8_t)pack_state;
}
bool voice_queued(void) { return busy; }
bool voice_busy(void) { return talking; }	// the audio side: the brief readout's window counts at once
static int stops;	// voice_stop calls
static uint32_t mark;
uint32_t voice_mark(void) { return mark; }
void voice_stop(void) { busy = false; said[0] = 0; stops++; mark++; }	// the queue flushed
bool voice_say(const char *text)
{
	if (!ready)
		return false;
	mark++;
	size_t n = strlen(said);
	snprintf(said + n, sizeof said - n, "%s%s", n != 0 ? "|" : "", text);
	return true;
}

// As ui.c: a key stops the speech, the UI handles it, then the readout says what changed
static void after_key(void)
{
	said[0] = 0;
	ui_voice_key_done();
	ui_voice_tick();	// the pass after it: a channel the key changed
}

static void run(const char *script)
{
	char err[160];
	said[0] = 0;
	if (!sim_run(script, err, sizeof err)) {
		failures++;
		printf("FAIL script \"%s\": %s\n", script, err);
	}
}

// As run, without forgetting what was said so far
static void run_keep(const char *script)
{
	char kept[sizeof said];
	strcpy(kept, said);
	run(script);
	CHECK(said[0] == 0);	// no key in it
	strcpy(said, kept);
}

static const char *screen(void);

// An event from the radio, and the UI pass that takes it
static void notify(uint8_t kind, bool ok, uint8_t index)
{
	ui_event_t e;
	memset(&e, 0, sizeof e);
	e.kind = kind;
	e.ok = ok;
	e.index = index;
	e.id = 9991234;
	strcpy(e.name, "Joe");
	ui_notify(&e);
	run("wait:100");
	ui_voice_tick();
}

// Messages (5.1): who sent one and what became of ours, said from the banner once the radio is quiet
static void test_messages(void)
{
	radio_view_t *v = (radio_view_t *)sim_view();
	run("back back back wait:9000");
	v->state = RS_IDLE;
	ui_voice_tick();

	// One arrives: still receiving, then our acknowledgment, then said once, the sender and not the text
	said[0] = 0;
	v->state = RS_RX;
	ui_voice_tick();
	run("msg:9991234,Meet_at_the_north_lot");
	ui_voice_tick();
	CHECK(said[0] == 0);
	v->state = RS_IDLE;
	run("wait:200");
	ui_voice_tick();
	CHECK(said[0] == 0);	// quiet, but not for long enough
	v->state = RS_TX;
	run("wait:200");
	ui_voice_tick();
	v->state = RS_IDLE;
	run("wait:200");
	ui_voice_tick();
	CHECK(said[0] == 0);
	run("wait:400");
	ui_voice_tick();
	CHECK(strncmp(said, "Message from ", 13) == 0 && strchr(said, '|') == NULL && strstr(said, "north") == NULL);
	char from[sizeof said];
	strcpy(from, said);

	// The second acknowledgment cuts it: said again after. Said to its end: not again
	talking = true;
	ui_voice_tick();
	v->state = RS_TX;
	said[0] = 0;
	ui_voice_tick();
	talking = false;
	v->state = RS_IDLE;
	ui_voice_tick();
	CHECK(said[0] == 0);
	run("wait:600");
	ui_voice_tick();
	CHECK(strcmp(said, from) == 0);
	ui_voice_tick();
	v->state = RS_TX;
	ui_voice_tick();
	v->state = RS_IDLE;
	run("wait:600");
	ui_voice_tick();
	CHECK(said[0] == 0);

	// What became of ours: delivered, sent to a talkgroup, no answer and what to do
	notify(UI_EV_MESSAGE_SENT, true, 0);
	CHECK(strcmp(said, "Delivered to Joe") == 0);
	notify(UI_EV_MESSAGE_SENT, true, 1);
	CHECK(strcmp(said, "Sent to Joe") == 0);
	notify(UI_EV_MESSAGE_SENT, false, 0);
	CHECK(strcmp(said, "No answer from Joe|Not delivered: send again") == 0);
	notify(UI_EV_MESSAGE_SENT, false, 0);	// the same result again is news too
	CHECK(strncmp(said, "No answer from Joe|", 19) == 0);

	// A call longer than the banner: said after the call
	v->state = RS_RX;
	ui_voice_tick();
	notify(UI_EV_MESSAGE_SENT, true, 0);
	run("wait:9000");
	ui_voice_tick();
	CHECK(said[0] == 0 && sim_view()->state == RS_RX);
	v->state = RS_IDLE;
	run("wait:600");
	ui_voice_tick();
	CHECK(strcmp(said, "Delivered to Joe") == 0);

	// Opened before it was said: the message is read, its banner isn't
	v->state = RS_RX;
	ui_voice_tick();
	run("msg:9991234,On_my_way");
	ui_voice_tick();
	run("ctx");
	CHECK(strcmp(screen(), "message") == 0 && strstr(said, "On my way") != NULL);
	v->state = RS_IDLE;
	run("wait:600");
	ui_voice_tick();
	CHECK(said[0] == 0);
	run("back back back");

	// Off says nothing, and not later either; Status is enough, for other banners too
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	notify(UI_EV_MESSAGE_SENT, true, 0);
	CHECK(said[0] == 0);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_STATUS);
	ui_voice_tick();
	CHECK(said[0] == 0);
	notify(UI_EV_MESSAGE_SENT, true, 0);
	CHECK(strcmp(said, "Delivered to Joe") == 0);
	run("wait:600");
	notify(UI_EV_HOTSPOT_STARTED, true, 0);
	CHECK(strcmp(said, "Hotspot started by host|OK stops it") == 0);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	run("back wait:9000");
}

// UI passes with no key, as the radio's: ms of them, 100 ms apart
static void passes(unsigned ms)
{
	for (unsigned t = 0; t < ms; t += 100) {
		run_keep("wait:100");
		ui_voice_tick();
	}
}

// The satellite screens (5.3): the pass list in words, the detail screen, which draws itself, and no chatter from Doppler
static void test_satellites(void)
{
	radio_view_t *v = (radio_view_t *)sim_view();

	// The list while the passes are predicted: how that goes, then the first pass once it is done, with no key
	run("back back back wait:9000 satpredict");
	run("ok 6 9");
	CHECK(strcmp(screen(), "satellite-passes") == 0);
	CHECK(strncmp(said, "Next passes|TLE age|1 day|Predicting passes", 43) == 0);
	passes(500);
	CHECK(strcmp(said, "Next passes|TLE age|1 day|Predicting passes") == 0);	// once, not at each step of it
	run("satdone");
	ui_voice_tick();
	CHECK(strcmp(said, "ISS|in 14 minutes elevation 36 degrees") == 0);
	passes(500);
	CHECK(strcmp(said, "ISS|in 14 minutes elevation 36 degrees") == 0);
	run("down down down");
	CHECK(strcmp(said, "AO-91|in 1 hour 11 minutes elevation 41 degrees") == 0);
	run("up up up");
	CHECK(strcmp(said, "ISS|in 14 minutes elevation 36 degrees") == 0);

	// No pass, and no satellites at all
	run("back satnopasses");
	run("9");
	CHECK(strstr(said, "|No passes in next 24h") != NULL);
	run("back back back");
	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	run("satempty ok 6 9");
	CHECK(strcmp(said, "Next passes|No TLEs: load from site") == 0);
	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);

	// The detail screen: its title and the satellite at once, the tracking state when the radio core has taken the key
	v = (radio_view_t *)sim_view();
	run("vfokey satfuturepass ok 6 9");
	passes(1000);
	run("ok");
	CHECK(strcmp(screen(), "satellite") == 0);
	CHECK(strcmp(said, "Satellite|ISS") == 0);
	passes(600);
	CHECK(strcmp(said, "Satellite|ISS|Below horizon") == 0);
	passes(1000);
	CHECK(strcmp(said, "Satellite|ISS|Below horizon") == 0);

	// The status key before the pass: when and where it comes up; the key again gives the same, not the channel
	CHECK(ui_voice_status(false));
	CHECK(strcmp(said, "ISS|rises in 2 minutes|azimuth 180 degrees|maximum elevation 36 degrees|sets in 3 minutes|"
		     "receive 144.9988|transmit 435.0036") == 0);
	said[0] = 0;
	CHECK(ui_voice_status(false) && strncmp(said, "ISS|rises in", 12) == 0);

	// Doppler moves the VFO: not a new channel
	CHECK(v->vfo);
	const uint32_t vfo_hz = v->ch.rx_hz;
	said[0] = 0;
	v->ch.rx_hz = 144998800;
	passes(300);
	v->ch.rx_hz = 144998700;
	passes(1000);
	CHECK(said[0] == 0);

	// It comes up: said with no key, once. The status key then gives the antenna's direction
	run("satrise");
	ui_voice_tick();
	CHECK(strcmp(said, "Visible") == 0);
	passes(500);
	CHECK(strcmp(said, "Visible") == 0);
	CHECK(ui_voice_status(false));
	CHECK(strcmp(said, "ISS|elevation 33 degrees|azimuth 60 degrees|sets in 1 hour 32 minutes|receive 144.9988|"
		     "transmit 435.0036") == 0);
	run("satset");
	ui_voice_tick();
	CHECK(strcmp(said, "Below horizon") == 0);

	// Another satellite while this one is tracked, then back
	run("down");
	CHECK(strcmp(said, "NOAA 19") == 0);
	passes(600);
	CHECK(strcmp(said, "NOAA 19|Tracking Other satellite") == 0);
	run("up");
	passes(600);
	CHECK(strcmp(said, "ISS|Below horizon") == 0);

	// OK stops it, and starts it
	run("ok");
	CHECK(said[0] == 0);
	v->ch.rx_hz = vfo_hz;	// as the radio core puts it back
	passes(1000);
	CHECK(strcmp(said, "Tracking Off") == 0);
	CHECK(ui_voice_status(false) && strcmp(said, "ISS|Tracking Off") == 0);
	run("ok");
	v->ch.rx_hz = 144998700;
	passes(600);
	CHECK(strcmp(said, "Below horizon") == 0);

	// Back: tracking stops with its toast, and the VFO's old frequency coming back isn't said as a new channel
	run("back");
	v->ch.rx_hz = vfo_hz;
	passes(1000);
	CHECK(strstr(said, "|Tracking stopped") != NULL && strstr(said, "VFO") == NULL);

	// Straight to Home: its frequency is said once it is the VFO's own again
	run("ok");
	passes(600);
	v->ch.rx_hz = 144998800;
	run("long:back");
	CHECK(strcmp(screen(), "home") == 0);
	CHECK(strcmp(said, "home|Tracking stopped") == 0);
	v->ch.rx_hz = vfo_hz;
	passes(1000);
	CHECK(strncmp(said, "home|Tracking stopped|VFO|146.52", 32) == 0);
	passes(500);
	CHECK(strstr(strstr(said, "VFO") + 1, "VFO") == NULL);	// once

	// Tracking refused: why, and again when OK is pressed again
	run("satnofreq ok 6 9");
	passes(300);
	run("ok");
	passes(600);
	CHECK(strcmp(said, "Satellite|ISS|No frequencies") == 0);
	run("ok");
	passes(600);
	CHECK(strcmp(said, "No frequencies") == 0);
	CHECK(ui_voice_status(false) && strcmp(said, "ISS|No frequencies") == 0);
	said[0] = 0;
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_STATUS);	// the answer to OK is said at Status too
	run("ok");
	passes(600);
	CHECK(strcmp(said, "No frequencies") == 0);
	run("down");
	passes(600);
	CHECK(said[0] == 0);	// but not a move
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_VERBOSE);
	run("down");
	CHECK(strcmp(said, "SO-50|3 of 5") == 0);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);

	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	run("wait:100");
	ui_voice_key_done();
	said[0] = 0;
}

static const char *screen(void)
{
	ui_app_status_t s;
	ui_app_status(&s);
	return s.screen;
}

// A new radio on Home, at this level, with nothing left to say
static radio_view_t *fresh(uint8_t level)
{
	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, level);
	ui_svc_setting_set(UI_SET_VOICE_CALLER, 0);
	run("wait:100");
	ui_voice_key_done();
	passes(1000);
	said[0] = 0;
	return (radio_view_t *)sim_view();
}

// said is exactly this
static bool is(const char *text)
{
	return strcmp(said, text) == 0;
}

// A mode that keeps satellite tracking off: named on OK, and its end said with no key while the satellite's screen is open
static void test_satellite_modes(void)
{
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("dldual:5 wait:3000 ok 6 9");
	passes(300);
	run("ok");
	passes(600);
	CHECK(is("Satellite|ISS|Dual watch on"));
	run("ok");
	passes(600);
	CHECK(is("Dual watch on"));
	CHECK(ui_voice_status(false) && is("ISS|Dual watch on"));
	said[0] = 0;
	run_keep("dlstop");
	passes(1000);
	CHECK(is("Tracking Off|Dual watch off: on A"));

	// A scan ends by itself: where it stopped isn't cut by the new tracking state
	radio_view_t *v = fresh(SETTINGS_VOICE_MENUS);
	run("ok 6 1 wait:3000 ok 6 9");
	passes(300);
	run("ok");
	passes(600);
	CHECK(is("Satellite|ISS|Scan on"));
	said[0] = 0;
	v->scan = SCAN_OFF;
	passes(1000);
	CHECK(is("3|COUNTY DMR|Tracking Off"));
}

// The last text said is this one
static bool ends(const char *text)
{
	const char *last = strrchr(said, '|');
	return last != NULL && strcmp(last + 1, text) == 0;
}

// What is said with no key while ms pass
static bool after(unsigned ms, const char *text)
{
	said[0] = 0;
	passes(ms);
	return is(text);
}

// The status key: what the brief readout says now
static bool status(const char *text)
{
	said[0] = 0;
	return ui_voice_status(false) && is(text);
}

// Banners (5.1) and screens that open with no key (5.4)
static void test_opened(void)
{
	// An emergency: at once, over the call that brought it, at Status too; the status key says it again, OK takes it
	radio_view_t *v = fresh(SETTINGS_VOICE_STATUS);
	v->state = RS_RX;
	run("emergency:9995555,Joe");
	ui_voice_tick();
	CHECK(strcmp(screen(), "emergency") == 0 && is("Emergency|Joe"));
	CHECK(after(2000, ""));		// once
	CHECK(status("Emergency|Joe"));

	// A transmission cuts it: all of it again after. A battery warning meanwhile doesn't stop it
	v->state = RS_IDLE;
	run("back");
	run("emergency:9995555,Joe");
	ui_voice_tick();
	CHECK(is("Emergency|Joe"));
	talking = true;
	v->battery = RADIO_BATT_LOW;
	v->battery_pct = 15;
	ui_voice_tick();
	CHECK(is("Emergency|Joe|battery low|15 percent"));
	v->state = RS_TX;
	said[0] = 0;
	ui_voice_tick();
	talking = false;
	ui_voice_tick();
	CHECK(said[0] == 0);
	v->state = RS_IDLE;
	ui_voice_tick();
	CHECK(is("Emergency|Joe"));
	ui_voice_tick();
	v->state = RS_TX;	// said to its end: not again
	ui_voice_tick();
	v->state = RS_IDLE;
	CHECK(after(1000, ""));

	// Without a name its ID, the keys at Verbose; Off stays silent, and later too
	(void)fresh(SETTINGS_VOICE_VERBOSE);
	run("emergency:9995555");
	ui_voice_tick();
	CHECK(strncmp(said, "Emergency|", 10) == 0 && strstr(said, "OK acknowledge") != NULL);
	run("ok");
	CHECK(strncmp(said, "home|", 5) == 0 && strstr(said, "Emergency acknowledged") != NULL);
	(void)fresh(SETTINGS_VOICE_OFF);
	run("emergency:9995555,Joe");
	ui_voice_tick();
	CHECK(said[0] == 0);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	CHECK(after(1000, ""));

	// An incoming private call on a trunked system: who, and how to answer. The ring ends: where the operator is
	v = fresh(SETTINGS_VOICE_MENUS);
	run("t3ring:9991234");
	ui_voice_tick();
	CHECK(strcmp(screen(), "incoming-call") == 0);
	CHECK(strncmp(said, "Incoming private call|", 22) == 0 && strstr(said, "|Press PTT to answer") != NULL);
	run("t3ring:0");
	passes(1000);
	CHECK(strncmp(said, "home|", 5) == 0);
#if CONFIG_DMR_TRUNK_GW
	// One from the telephone line: the caller's number, or that it is the line, never the gateway's ID
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("t3 dlpos:3 t3cli:8005551212 t3ring:16776896");
	ui_voice_tick();
	CHECK(is("Incoming private call|8005551212|Press PTT to answer"));
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("t3 dlpos:3 t3ring:16776896");
	ui_voice_tick();
	CHECK(is("Incoming private call|Phone line|Press PTT to answer"));
#endif

	// Banners: a call alert (what PTT does at Verbose only), a zone offered, the radio that couldn't switch off
	(void)fresh(SETTINGS_VOICE_STATUS);
	run("alert:9991234,Joe");
	passes(700);
	CHECK(is("Call alert from Joe"));
	(void)fresh(SETTINGS_VOICE_VERBOSE);
	run("alert:9991234,Joe");
	passes(700);
	CHECK(is("Call alert from Joe|PTT replies"));
	(void)fresh(SETTINGS_VOICE_STATUS);
	run("zoneoffer:9991234");
	passes(700);
	CHECK(strncmp(said, "Zone from ", 10) == 0 && strstr(said, "channels") != NULL);
	(void)fresh(SETTINGS_VOICE_STATUS);
	run("offfailed");
	passes(700);
	CHECK(is("Couldn't switch off|Turn the knob off"));

	// The keys locking by themselves: how to unlock, with no banner or toast on the screen
	(void)fresh(SETTINGS_VOICE_STATUS);
	run("autolock:5");
	passes(6500);
	CHECK(strncmp(said, "Keys locked: hold ", 18) == 0);
	CHECK(after(3000, ""));
	(void)fresh(SETTINGS_VOICE_MENUS);

#if CONFIG_HOTSPOT
	// Hotspot mode covers every screen: said when it starts, for the status key, and when it stops
	(void)fresh(SETTINGS_VOICE_STATUS);
	run("hotspot:on");
	passes(500);
	CHECK(strncmp(said, "Hotspot|", 8) == 0 && strstr(said, " MHz") != NULL);
	CHECK(after(2000, ""));
	said[0] = 0;
	CHECK(ui_voice_status(false) && strncmp(said, "Hotspot|", 8) == 0);
	run("hotspot:off");
	passes(500);
	CHECK(is("Hotspot stopped"));
#endif
}

// Typing into a row, Find and a list's filter (5.1): what the key typed, not the whole text again
static void test_typing(void)
{
	// The RX frequency of a channel: its editor opens, digits, Back, OK
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("ok 5 ok down down down");
	const char *mhz = strchr(said, '|');
	CHECK(mhz != NULL && strchr(mhz, '.') != NULL);
	run("ok");
	CHECK(is("numbers|empty"));
	run("4");
	CHECK(is("4"));
	run("4");
	CHECK(is("4"));		// the same digit again too
	run("6");
	run("0");		// the point comes in by itself
	CHECK(is("0"));
	run("7");
	run("back");
	CHECK(is("deleted|7"));
	run("7");
	CHECK(is("7"));
	run("5");
	run("ok");
	CHECK(is("446.075"));
	run("ok");		// opened and left without a change: both are said
	CHECK(is("numbers|empty"));
	run("ok");
	CHECK(strstr(said, "446.075") != NULL);

	// Find: the digit, then the first row that is left
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("ok 5");
	run("5");
	CHECK(strstr(said, "Find: |5|") != NULL || strncmp(said, "5|", 2) == 0);

	// A filter that nothing matches says so once; Back: the digit it took, and the row that is there again
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("ok 1");
	CHECK(strcmp(screen(), "contacts") == 0);
	run("8");
	CHECK(is("8|USA|TG 3100"));
	run("8");
	CHECK(is("8|No match: Back deletes a key"));
	run("back");
	CHECK(is("deleted|8|USA|TG 3100"));
	(void)fresh(SETTINGS_VOICE_MENUS);
}

// Recent: a row's age changes by itself, which isn't news (5.1)
static void test_recent(void)
{
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("call:9991234,91,g");
	passes(1500);
	run("ok 3");
	CHECK(strcmp(screen(), "recent") == 0 && said[0] != 0);
	CHECK(after(4000, ""));
}

// Screens that draw themselves (5.4)
static void test_drawn(void)
{
	char once[sizeof said];

	// GPS: the state, a page a key; a fix that comes with no key is said, the numbers that keep changing aren't
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("gps:search ok 6 2");
	CHECK(strcmp(screen(), "gps") == 0 && strncmp(said, "GPS|", 4) == 0 && strstr(said, "Searching") != NULL);
	CHECK(after(3000, ""));
	run_keep("gps:fix");
	passes(1500);
	CHECK(strstr(said, "3D Fix") != NULL);
	CHECK(after(3000, ""));
	run("down");
	strcpy(once, said);
	CHECK(strncmp(said, "Sky|", 4) == 0);
	said[0] = 0;
	CHECK(ui_voice_status(false) && strncmp(said, "GPS|Sky|", 8) == 0);	// the status key: this screen, not the channel
	run("down");
	CHECK(said[0] != 0 && !is(once));
	run("back back");

	// The volume screen: its title once, then each level; that it closes by itself isn't said
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("softvol volkey");
	CHECK(strncmp(said, "Volume|", 7) == 0);
	run("up");
	CHECK(said[0] >= '1' && said[0] <= '9' && strchr(said, '|') == NULL);
	CHECK(after(6000, "") && strcmp(screen(), "home") == 0);

	// Freq Trim
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("trim ok 7 up ok up ok");
	CHECK(is("Freq Trim|0.0 ppm"));
	run("up");
	CHECK(strstr(said, "ppm") != NULL && strstr(said, "Freq Trim") == NULL && !is("0.0 ppm"));

	// About: all that is on the screen, then the lines that come into view
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("ok 7 0 down ok");
	CHECK(strcmp(screen(), "about") == 0 && strncmp(said, "About|", 6) == 0);
	run("down");
	CHECK(said[0] != 0 && strstr(said, "About|") == NULL);

	// Diagnostics: a page's lines, each whole to its last character, are the ones the screen shows, however many rows
	// a line takes, and paging says every line once. With the version warning above them there are fewer
	for (int g = 0; g < 2 * sim_geom_count; g++) {
		sim_reset(&sim_geoms[g / 2], SIM_MAP_K);
		ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
		run(g % 2 != 0 ? "variant diaglines ok 6 7" : "diaglines ok 6 7");
		CHECK(strcmp(screen(), "diag") == 0 && strncmp(said, "Diagnostics|", 12) == 0);
		int line = 0;
		for (int page = 0; line < SIM_DIAG_LINES && page < SIM_DIAG_LINES; page++) {
			char tag[16], script[40], err[300];
			int first = line;
			for (; line < SIM_DIAG_LINES; line++) {
				snprintf(tag, sizeof tag, "L%02d", line);
				if (strstr(said, tag) == NULL)
					break;
			}
			snprintf(tag, sizeof tag, "L%02d", first > 0 ? first - 1 : SIM_DIAG_LINES);
			CHECK(line > first && strstr(said, tag) == NULL);
			// The screen shows the last line said, and not the one after it. Below the warning a 64 pixel screen has
			// one row left and cuts the line there: said whole all the same
			snprintf(script, sizeof script, "expect:shows=L%02d", line - 1);
			CHECK((g % 2 != 0 && line - first == 1) || sim_run(script, err, sizeof err));
			snprintf(script, sizeof script, "expect:hides=L%02d", line);
			CHECK(sim_run(script, err, sizeof err));
			run("quick");
		}
		CHECK(line == SIM_DIAG_LINES);
	}

	// A message is read whole, a long one in pieces cut between words
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("msg:9991234,Meet_at_the_north_lot_at_nine_and_bring_the_two_spare_batteries_with_the_long_cable");
	passes(1500);
	CHECK(strstr(said, "Meet") == NULL);	// the banner: only who
	run("ctx");
	CHECK(strstr(said, "Meet at the north lot at nine and bring the ") != NULL && strstr(said, "|two spare ") != NULL &&
	      strstr(said, "long cable") != NULL);
	(void)fresh(SETTINGS_VOICE_MENUS);
}

// The Monitor toggle key (5.1): on FM what the monitor is now, on any screen; the other modes' toast says it
static void test_monitor_key(void)
{
	static const uint8_t levels[] = { SETTINGS_VOICE_STATUS, SETTINGS_VOICE_MENUS };
	for (unsigned i = 0; i < sizeof levels; i++) {
		(void)fresh(levels[i]);
		run("dlmode:fm monkey");
		passes(300);
		CHECK(sim_view()->monitor && is("Monitor|On"));
		CHECK(after(3000, ""));		// once
		run("monkey");
		passes(300);
		CHECK(!sim_view()->monitor && is("Monitor|Off"));
		CHECK(after(3000, ""));
	}
	// In a menu the row the focus is on isn't said again
	run("ok 7");
	run("monkey");
	passes(300);
	CHECK(strcmp(screen(), "home") != 0 && is("Monitor|On"));
	run("monkey back back");

	// The Monitor key held says nothing, nor does a channel change that ends the latch say "Off"
	radio_view_t *v = fresh(SETTINGS_VOICE_MENUS);
	run("dlmode:fm mondown");
	passes(300);
	CHECK(sim_view()->monitor && is(""));
	run("monup monkey");
	passes(300);
	CHECK(is("Monitor|On"));
	run("up");
	v->monitor = false;	// tune() ends the latch, which the simulator leaves on
	passes(1500);
	CHECK(said[0] != 0 && strstr(said, "Monitor") == NULL && strstr(said, "Off") == NULL);

	(void)fresh(SETTINGS_VOICE_MENUS);
	run("dlmode:dmr monkey");
	passes(300);
	CHECK(is("Digital monitor on"));
	(void)fresh(SETTINGS_VOICE_MENUS);
	run("dlmode:p25 monkey");
	passes(300);
	CHECK(is("FM only: this is a P25 channel"));
	(void)fresh(SETTINGS_VOICE_OFF);
	run("dlmode:fm monkey");
	passes(300);
	CHECK(sim_view()->monitor && is(""));
	(void)fresh(SETTINGS_VOICE_MENUS);
}

// A channel outside the radio's bands is silent: said with the channel wherever it is said, as Home shows it
static void test_off_band(void)
{
	static const char why[] = "Can't tune this frequency";
	static const uint8_t levels[] = { SETTINGS_VOICE_STATUS, SETTINGS_VOICE_MENUS };
	for (unsigned i = 0; i < sizeof levels; i++) {
		// The knob on to it: the place, the name and why nothing is heard, once
		(void)fresh(levels[i]);
		run("offband:on dlpos:4 wait:100");
		ui_voice_tick();
		CHECK(strncmp(said, "4|", 2) == 0 && ends(why));
		CHECK(after(3000, ""));
		// The status key, brief then full: there after the frequency
		CHECK(ui_voice_status(false) && strstr(said, why) != NULL && strstr(said, "|power|") != NULL);
		said[0] = 0;
		CHECK(ui_voice_status(false) && strstr(said, "|Can't tune this frequency|") != NULL &&
		      strstr(said, "channel ") != NULL);
		// On to a channel in the bands: its name alone
		run("offband:off dlpos:2 wait:100");
		said[0] = 0;
		ui_voice_tick();
		CHECK(strncmp(said, "2|", 2) == 0 && strstr(said, why) == NULL);
	}

	// Back on Home, and the VFO on such a frequency
	radio_view_t *v = fresh(SETTINGS_VOICE_MENUS);
	run("offband:on ok");
	run("back");
	CHECK(strncmp(said, "home|", 5) == 0 && ends(why));
	run("vfokey");	// the key's toast last
	CHECK(v->vfo && is("VFO|146.520000|Can't tune this frequency|VFO"));

	// No channel at all (an empty codeplug): nothing to tune, as on the screen
	v = fresh(SETTINGS_VOICE_MENUS);
	const uint32_t hz = v->ch.rx_hz;
	v->rx_off_band = true;
	v->ch.rx_hz = 0;
	CHECK(ui_voice_status(false) && strstr(said, why) == NULL);
	v->ch.rx_hz = hz;

	// Off says nothing
	(void)fresh(SETTINGS_VOICE_OFF);
	run("offband:on dlpos:4 wait:100");
	ui_voice_tick();
	CHECK(is(""));
	(void)fresh(SETTINGS_VOICE_MENUS);
}

// Who called (5.5): after the call, when the setting is on
// The full status readout on P25, NXDN and YSF: the channel's code where FM has the tone. Dual watch isn't "scan on"
static void test_status_code(void)
{
	radio_view_t *v = fresh(SETTINGS_VOICE_STATUS);
	const channel_t was = v->ch;
	v->ch.tx_tone.type = TONE_NONE;
	v->ch.mode = RADIO_MODE_P25;
	v->p25.rx_nac = 0x293;
	CHECK(ui_voice_status(true) && strstr(said, "|NAC 2 9 3|power|") != NULL);
	v->p25.rx_nac = 0xF7E;
	CHECK(ui_voice_status(true) && strstr(said, "|NAC F 7 E|power|") != NULL);
	v->ch.kind = CODEPLUG_KIND_P25_TRUNK;
	CHECK(ui_voice_status(true) && strstr(said, "NAC") == NULL);
	v->ch.kind = was.kind;

	v->ch.mode = RADIO_MODE_NXDN;
	v->nxdn.tx_ran = 12;
	v->nxdn.flags |= RADIO_NXDN_9600;
	CHECK(ui_voice_status(true) && strstr(said, "|RAN 12|9600 bit/s|power|") != NULL);
	v->nxdn.flags &= (uint8_t)~RADIO_NXDN_9600;
	CHECK(ui_voice_status(true) && strstr(said, "|RAN 12|4800 bit/s|power|") != NULL);

	v->ch.mode = RADIO_MODE_YSF;
	v->ysf.rx_dgid = 5;
	CHECK(ui_voice_status(true) && strstr(said, "|RX DG-ID 5|power|") != NULL);

	v->ch.mode = RADIO_MODE_FM;
	CHECK(ui_voice_status(true) && strstr(said, "NAC") == NULL && strstr(said, "RAN") == NULL &&
	      strstr(said, "DG-ID") == NULL);
	v->ch = was;

	uint8_t scan = v->scan;
	v->scan = SCAN_DUAL;
	CHECK(ui_voice_status(true) && strstr(said, "|Dual watch on") != NULL && strstr(said, "scan on") == NULL);
	v->scan = SCAN_ZONE;
	CHECK(ui_voice_status(true) && strstr(said, "|scan on") != NULL && strstr(said, "Dual watch") == NULL);
	v->scan = scan;
}

// The full status readout on FM: the squelch level in use after the tone, as the Quick menu's tile shows it
static void test_status_squelch(void)
{
	radio_view_t *v = fresh(SETTINGS_VOICE_STATUS);
	run("down");	// from the DMR channel it starts on to an FM one
	CHECK(v->ch.mode == RADIO_MODE_FM);
	v->squelch = 7;
	v->ch.tx_tone = (subtone_t){ TONE_CTCSS, 1000 };
	CHECK(ui_voice_status(true) && strstr(said, "|tone 100.0|Squelch|7|power|") != NULL);
	v->ch.tx_tone.type = TONE_NONE;	// no tone: the squelch all the same
	CHECK(ui_voice_status(true) && strstr(said, "tone") == NULL && strstr(said, "|Squelch|7|power|") != NULL);
	v->squelch = 0;		// always open
	CHECK(ui_voice_status(true) && strstr(said, "|Squelch|0|power|") != NULL);

	// Not in the brief readout, nor in a mode the level doesn't belong to
	v = fresh(SETTINGS_VOICE_STATUS);
	run("down");
	const channel_t was = v->ch;
	CHECK(v->ch.mode == RADIO_MODE_FM);
	CHECK(ui_voice_status(false) && strstr(said, "|power|") != NULL && strstr(said, "Squelch") == NULL);
	static const uint8_t others[] = { RADIO_MODE_DMR, RADIO_MODE_P25, RADIO_MODE_NXDN, RADIO_MODE_YSF };
	for (unsigned i = 0; i < sizeof others; i++) {
		v->ch.mode = others[i];
		CHECK(ui_voice_status(true) && strstr(said, "|power|") != NULL && strstr(said, "Squelch") == NULL);
	}
	v->ch = was;

	// A channel with its own level, then one on the radio's default
	v = fresh(SETTINGS_VOICE_STATUS);
	run("down chsq:0,2 up down expect:sq=2");
	CHECK(v->ch.mode == RADIO_MODE_FM && ui_voice_status(true) && strstr(said, "|Squelch|2|power|") != NULL);
	run("down expect:sq=5");
	CHECK(v->ch.mode == RADIO_MODE_FM && ui_voice_status(true) && strstr(said, "|Squelch|5|power|") != NULL);
	(void)fresh(SETTINGS_VOICE_MENUS);
}

static void test_callers(void)
{
	// Off, the default: nothing after a call, but the full status readout ends with who it was
	radio_view_t *v = fresh(SETTINGS_VOICE_STATUS);
	run("rx:9991234,91,g");
	passes(500);
	run("rxend");
	CHECK(after(2000, ""));
	CHECK(ui_voice_status(true));
	const char *last = strstr(said, "|Last caller|");
	CHECK(last != NULL);
	char name[40];
	snprintf(name, sizeof name, "%s", last != NULL ? last + 13 : "");
	CHECK(name[0] != 0 && strcmp(name, "9991234") != 0);	// a contact: by name

	// On: not over the call, once it is quiet, once. The same station again soon isn't named again, another is
	ui_svc_setting_set(UI_SET_VOICE_CALLER, 1);
	run("rx:9991234,91,g");
	CHECK(v->state == RS_RX);
	CHECK(after(1000, ""));
	run("rxend");
	passes(100);
	CHECK(said[0] == 0);
	CHECK(after(1000, name));
	CHECK(after(2000, ""));
	run("rx:9991234,91,g");
	passes(500);
	run("rxend");
	CHECK(after(1500, ""));
	run("rx:9990077,91,g,Q1ZZZ_Ann");	// not a contact: the talker alias
	passes(500);
	run("rxend");
	CHECK(after(1500, "Q1ZZZ Ann"));
	run("rx:9990078,91,g");			// nor an alias: the ID
	passes(500);
	run("rxend");
	CHECK(after(1500, "9990078"));
	run("rx:9991234,91,g");
	passes(500);
	run("rxend");
	CHECK(after(1500, name));
	run_keep("wait:61000");			// the same one a minute later is news
	run("rx:9991234,91,g");
	passes(500);
	run("rxend");
	CHECK(after(1500, name));

	// Not a contact, but in the ID database: its whole text, not the 16 characters a contact name holds, after the
	// call and as the full status readout's last caller
	run("rx:3100008,91,g");			// 48 characters, the longest
	passes(500);
	run("rxend");
	CHECK(after(1500, "DL1ABC Maximilianus Oberschleissheimerstrasse BY"));
	CHECK(ui_voice_status(true));
	CHECK(strstr(said, "|Last caller|DL1ABC Maximilianus Oberschleissheimerstrasse BY") != NULL);

	// A new call cuts the name still being said, and its own caller is named after it. The same station too, though
	// it was named within the minute: it wasn't heard whole
	for (int i = 0; i < 2; i++) {
		if (i == 0) {
			run_keep("wait:61000");
			run("rx:3100008,91,g");
			passes(500);
			run("rxend");
			talking = true;			// from here on it is being said
			CHECK(after(1500, "DL1ABC Maximilianus Oberschleissheimerstrasse BY"));
		}
		int n = stops;
		passes(300);
		CHECK(stops == n);			// no call: said to the end
		run("rx:9991234,91,g");
		ui_voice_tick();
		CHECK(stops == n + 1);
		talking = false;
		passes(500);
		CHECK(stops == n + 1 && said[0] == 0);	// once
		run("rxend");
		talking = true;
		CHECK(after(1500, name));
	}
	// Not a call that isn't played, nor what a key asked for since
	int kept = stops;
	run("rx:9990077,91,g");
	v->dmr.state = RDMR_RX_OTHER;
	ui_voice_tick();
	CHECK(stops == kept);
	run("rxend");
	CHECK(ui_voice_status(false));
	kept = stops;
	run("rx:9990077,91,g");
	ui_voice_tick();
	CHECK(stops == kept);
	talking = false;
	run("rxend");
	passes(1500);

	// A private call to us says so
	run("rx:9990078,0,p");
	passes(500);
	run("rxend");
	passes(1500);
	CHECK(strstr(said, "9990078|Private to you") != NULL);

	// The operator answers at once: not named. A call we don't play isn't either
	run("rx:9990077,91,g,Q1ZZZ_Ann");
	passes(500);
	run("rxend");
	v->state = RS_TX;
	ui_voice_tick();
	v->state = RS_IDLE;
	CHECK(after(1500, ""));
	run("rx:9990079,91,g");
	v->dmr.state = RDMR_RX_OTHER;
	passes(500);
	run("rxend");
	CHECK(after(1500, ""));

	// Off says nothing of it, and not later
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	run("rx:9990077,91,g,Q1ZZZ_Ann");
	passes(500);
	run("rxend");
	CHECK(after(1500, ""));
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_STATUS);
	CHECK(after(1500, ""));

	// YSF by callsign, not our own call coming back; P25 by ID
	v = fresh(SETTINGS_VOICE_STATUS);
	ui_svc_setting_set(UI_SET_VOICE_CALLER, 1);
	run("dlmode:ysf");
	CHECK(v->ch.mode == RADIO_MODE_YSF);
	run("ysfrx:N1ABC,0");
	passes(500);
	run("ysfend");
	CHECK(after(1500, "N1ABC"));
	run("ysfrx:N1ABD,0,e");
	passes(500);
	run("ysfend");
	CHECK(after(1500, ""));
	run("dlmode:p25");
	CHECK(v->ch.mode == RADIO_MODE_P25);
	passes(1000);
	run("p25rx:1234567,1");
	passes(500);
	run("p25rxend");
	talking = true;
	CHECK(after(1500, "1234567"));
	kept = stops;
	run("p25rx:1234568,2,o");		// another talkgroup's: not heard, so the name goes on
	ui_voice_tick();
	CHECK(stops == kept);
	run("p25rxend");
	run("p25rx:1234568,1");
	ui_voice_tick();
	CHECK(stops == kept + 1);
	talking = false;
	run("p25rxend");
	(void)fresh(SETTINGS_VOICE_MENUS);
}

static void beep_hook(uint8_t beep, uint32_t now_ms)
{
	(void)now_ms;
	last_beep = beep;
	beeps++;
	if (beep >= UI_BEEP_CUE_1 && beep <= UI_BEEP_CUE_UNLOCKED) {
		cues++;
		last_cue = beep;
	}
}

// The voice key at power-on (8.1): '#' is bit 3 and PTT bit 0 of a made-up keymap
static const keymap_entry_t test_keys[] = {
	{ 0, ACT_PTT, ACT_PTT, true, false, 0 },
	{ 3, ACT_CONTEXT, ACT_CONTEXT, false, false, '#' },
};
#define HASH	(1u << 3)
#define PTT	(1u << 0)

// The simulator defines board writable (sim/ui_sim.c); board.h declares it const for the firmware
static void test_boot_key(void)
{
	((board_t *)&board)->keymap = test_keys;
	((board_t *)&board)->keymap_len = 2;
	uint32_t t = 10000;

	// Held 5 s: menus, verbose, status, then released: status stored, "saved"
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	said[0] = 0;
	CHECK(ui_voice_boot_step(t, HASH));
	CHECK(strcmp(said, "Voice prompts|menus") == 0);
	for (uint32_t ms = 0; ms < 3000; ms += 10) {
		CHECK(ui_voice_boot_step(t + ms, HASH));
	}
	CHECK(strcmp(said, "verbose") == 0);	// each level flushes the one before
	for (uint32_t ms = 3000; ms < 5000; ms += 10) {
		CHECK(ui_voice_boot_step(t + ms, HASH));
	}
	CHECK(strcmp(said, "status") == 0);
	CHECK(!ui_voice_boot_step(t + 5010, 0));
	CHECK(ui_svc_setting_get(UI_SET_VOICE_PROMPTS) == SETTINGS_VOICE_STATUS);
	CHECK(strcmp(said, "saved") == 0);
	CHECK(!ui_voice_boot_step(t + 6000, HASH));	// once per start

	// Not held, or held with PTT (the bootloader's combination): nothing, nothing stored
	ui_voice_boot_reset();
	CHECK(!ui_voice_boot_step(t, 0));
	ui_voice_boot_reset();
	CHECK(!ui_voice_boot_step(t, HASH | PTT));
	ui_voice_boot_reset();
	CHECK(ui_voice_boot_step(t, HASH));
	CHECK(!ui_voice_boot_step(t + 100, HASH | PTT));	// PTT after: cancelled
	CHECK(ui_svc_setting_get(UI_SET_VOICE_PROMPTS) == SETTINGS_VOICE_STATUS);

	// The pack still being checked: the first level waits for it, at most UI_VOICE_BOOT_WAIT_MS
	ui_voice_boot_reset();
	pending = true;
	said[0] = 0;
	CHECK(ui_voice_boot_step(t, HASH));
	CHECK(said[0] == 0);
	pending = false;
	CHECK(ui_voice_boot_step(t + 50, HASH));
	CHECK(strcmp(said, "Voice prompts|menus") == 0);
	CHECK(!ui_voice_boot_step(t + 100, PTT | HASH));

	// A level still being said (Morse code at a slow speed): the next one waits for it, then UI_VOICE_BOOT_AFTER_MS
	ui_voice_boot_reset();
	CHECK(ui_voice_boot_step(t, HASH));
	talking = true;
	for (uint32_t ms = 10; ms < 3000; ms += 10) {
		CHECK(ui_voice_boot_step(t + ms, HASH));
	}
	CHECK(strcmp(said, "Voice prompts|menus") == 0);
	talking = false;
	CHECK(ui_voice_boot_step(t + 3000 + UI_VOICE_BOOT_AFTER_MS - 20, HASH));
	CHECK(strcmp(said, "Voice prompts|menus") == 0);
	CHECK(ui_voice_boot_step(t + 3000 + UI_VOICE_BOOT_AFTER_MS, HASH));
	CHECK(strcmp(said, "verbose") == 0);
	CHECK(!ui_voice_boot_step(t + 4000, PTT | HASH));

	// No pack: a count of beeps (Verbose two), and a beep for "saved"
	ui_voice_boot_reset();
	ready = false;
	beeps = 0;
	uint32_t ms;
	for (ms = 0; ms < 2600; ms += 10) {
		CHECK(ui_voice_boot_step(t + ms, HASH));
	}
	CHECK(beeps == 1 + 2);
	CHECK(!ui_voice_boot_step(t + ms, 0));
	CHECK(beeps == 4);
	CHECK(ui_svc_setting_get(UI_SET_VOICE_PROMPTS) == SETTINGS_VOICE_VERBOSE);
	ready = true;

	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	((board_t *)&board)->keymap = NULL;
	((board_t *)&board)->keymap_len = 0;
}

int main(void)
{
	sim_set_key_hook(after_key);
	sim_set_beep_hook(beep_hook);
	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	run("wait:100");
	ui_voice_key_done();	// the first look: Home
	said[0] = 0;

	// Into a list: the title, then the focused row
	run("ok");
	CHECK(strcmp(screen(), "home") != 0);
	CHECK(said[0] != 0);
	char opened[sizeof said];
	strcpy(opened, said);

	// The focus moves: the row only, no title
	run("down");
	CHECK(said[0] != 0);
	CHECK(strncmp(said, opened, strlen(said)) != 0 || strlen(said) < strlen(opened));
	char row[sizeof said];
	strcpy(row, said);

	// Back up and down again: the same row says the same
	run("up down");
	CHECK(strcmp(said, row) == 0);

	// Back to Home: "home" and the channel
	run("back");
	CHECK(strncmp(said, "home|", 5) == 0);

	// On Home a new channel is said; the same channel again is not
	run("down");
	CHECK(said[0] != 0 && strncmp(said, "home", 4) != 0);
	run("long:mon");	// a key that changes nothing on screen
	CHECK(said[0] == 0);

	// The channel knob (another task asks the radio for a zone position, no key): said on any screen
	run("dlpos:3 wait:100");
	ui_voice_tick();
	CHECK(said[0] != 0);
	char knob[sizeof said];
	strcpy(knob, said);
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] == 0);	// once
	run("ok");
	run("dlpos:1 wait:100");
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] != 0 && strcmp(said, knob) != 0);
	run("back");

	// The channel's place in the zone, then its name; a new zone first says the zone
	run("back back back dlpos:2 wait:100");
	ui_voice_tick();
	said[0] = 0;
	run("dlpos:4 wait:100");
	ui_voice_tick();
	CHECK(strncmp(said, "5|", 2) == 0 || strncmp(said, "4|", 2) == 0);
	said[0] = 0;
	run("zone+ wait:200");
	CHECK(strncmp(said, "zone|", 5) == 0);

	// A key set to power says the new level, as the Quick tile does (it was silent: no toast)
	uint8_t level = sim_view()->power;
	run("powerkey wait:200");
	CHECK(sim_view()->power != level);
	CHECK(strncmp(said, "Power ", 6) == 0);	// the toast, "Power 3W"

	// A key set to signal report (ui.md 3.1): its toast is said, the reading word by word
	run("signalkey wait:200");
	CHECK(strcmp(said, "S9, -95 dBm") == 0);
	radio_view_t *sv = (radio_view_t *)sim_view();
	sv->rssi_dbm = -63;
	run("signalkey wait:200");
	CHECK(strcmp(said, "S9+30dB, -63 dBm") == 0);
	sv->state = RS_TX;	// nothing to measure
	run("signalkey wait:200");
	CHECK(strcmp(said, "No signal reading") == 0);
	sv->state = RS_IDLE;
	sv->rssi_dbm = -95;

	// Prompts as Morse code (14): every pass hands the player the speed and the pitch, and 0 for speech
	CHECK(morse_wpm == 0);
	ui_svc_setting_set(UI_SET_VOICE_MORSE, 1);
	ui_svc_setting_set(UI_SET_MORSE_WPM, 25);
	ui_svc_setting_set(UI_SET_MORSE_PITCH, 650);
	ui_voice_tick();
	CHECK(morse_wpm == 25 && morse_hz == 650);
	ui_svc_setting_set(UI_SET_VOICE_MORSE, 0);
	ui_voice_tick();
	CHECK(morse_wpm == 0);
	ui_svc_setting_set(UI_SET_MORSE_WPM, 20);
	ui_svc_setting_set(UI_SET_MORSE_PITCH, 700);
	said[0] = 0;

	// Dual watch is a scan in the view, but the channel it keeps is still said when it changes
	run("dualkey wait:200");
	CHECK(sim_view()->scan == SCAN_DUAL);
	uint16_t before = sim_view()->channel_number;
	run("down wait:200");
	CHECK(sim_view()->channel_number != before);
	CHECK(said[0] == 0);	// not yet: a new channel holds UI_VOICE_DUAL_PASSES passes first
	for (unsigned i = 0; i < UI_VOICE_DUAL_PASSES; i++) {
		ui_voice_tick();
	}
	CHECK(said[0] != 0);
	said[0] = 0;
	for (unsigned i = 0; i < 10; i++) {
		ui_voice_tick();
	}
	CHECK(said[0] == 0);	// once
	run("dualkey wait:200");

	// Quick settings: drawn as tiles, read as a list of them with each tile's key
	run("back back back quick");
	CHECK(strncmp(said, "Quick|", 6) == 0 && strstr(said, ", ") != NULL);
	run("down");
	CHECK(said[0] >= '1' && said[0] <= '9' && said[1] == ',');
	run("up");
	CHECK(strncmp(said, "1, ", 3) == 0);
	run("down ok");	// Squelch: OK edits it, Up changes it, and only the new value is said
	run("up");
	CHECK(said[0] != 0 && strchr(said, ',') == NULL);
	run("back back");

	// The Tone tile: tones that differ are said by side in words, not as shown ("T100.0 R67.0" would be spelled)
	{
		channel_t *ch = &((radio_view_t *)sim_view())->ch;
		const channel_t was = *ch;
		const subtone_t none = { TONE_NONE, 0 }, t100 = { TONE_CTCSS, 1000 }, t67 = { TONE_CTCSS, 670 },
			d023 = { TONE_DCS, 023 };
		CHECK(ch->mode == RADIO_MODE_FM);
		ch->tx_tone = t100;
		ch->rx_tone = t67;
		run("quick down down");
		CHECK(strcmp(said, "3, Tone|transmit 100.0 receive 67.0") == 0);
		run("ok");	// the editor: the TX tone alone, then both again once it closes
		CHECK(strstr(said, "100.0") != NULL && strstr(said, "receive") == NULL);
		run("ok");
		CHECK(strstr(said, "transmit 100.0 receive 67.0") != NULL);
		ch->tx_tone = none;
		run("up down");
		CHECK(strcmp(said, "3, Tone|receive 67.0") == 0);
		ch->tx_tone = d023;
		ch->rx_tone = none;
		run("up down");
		CHECK(strcmp(said, "3, Tone|transmit D023N") == 0);
		ch->tx_tone = ch->rx_tone = t100;	// the same both ways: the tone alone, as shown
		run("up down");
		CHECK(strcmp(said, "3, Tone|100.0") == 0);
		*ch = was;
		run("back back");
	}

	// The text editor: the mode and the text on opening, then each character, a deletion and a new mode
	run("back back back ok 5 ok ok");	// Channels, the channel, its Name row
	CHECK(strcmp(screen(), "text") == 0);
	CHECK(strncmp(said, "capitals|", 9) == 0 && strlen(said) > 9);
	run("2");	// a key's first letter
	CHECK(strcmp(said, "A") == 0);
	run("2");	// within the multi-tap time: the next letter in its place
	CHECK(strcmp(said, "B") == 0);
	run("wait:1500 0");
	CHECK(strcmp(said, "space") == 0);
	run("back");
	CHECK(strcmp(said, "deleted|space") == 0);
	run("ctx");
	CHECK(strcmp(said, "numbers") == 0);
	run("7");
	CHECK(strcmp(said, "7") == 0);
	run("ctx");
	CHECK(strcmp(said, "lower case") == 0);
	run("back back back back back back back back back back back back back back back back back back back back back");
	run("back back back");

	// A frequency typed in the VFO: each digit, and "deleted" for Back
	run("back back back vfokey");
	run("1");
	CHECK(strcmp(said, "1") == 0);
	run("4");
	CHECK(strcmp(said, "4") == 0);
	run("back");
	CHECK(strcmp(said, "deleted") == 0);
	run("back back vfokey");

	// A toast is said, the same one again too, after what the key said
	said[0] = 0;
	ui_toast("Saved to channel");
	ui_voice_tick();
	CHECK(strcmp(said, "Saved to channel") == 0);
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] == 0);
	ui_toast("Saved to channel");
	ui_voice_tick();
	CHECK(strcmp(said, "Saved to channel") == 0);
	run("long:ok");		// Home's hold: save the temporary changes, with its own toast
	CHECK(said[0] != 0);

	// A value that changes a pass after the key (the radio core's, on the radio): said when it lands, once
	run("back back back back ok up ok down ok");	// Settings > Display, on Brightness
	CHECK(strstr(said, "Brightness") != NULL);
	run("down up");				// a key, nothing changed by it
	said[0] = 0;
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 40);	// the change landing after the key
	ui_voice_tick();
	CHECK(strstr(said, "40") != NULL && strstr(said, "Brightness") == NULL);
	said[0] = 0;
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 60);	// once only: a meter would chatter
	ui_voice_tick();
	CHECK(said[0] == 0);

	// Tone cues (voice-prompts.md 15): none while off
	cues = 0;
	run("up down");
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 30);
	ui_voice_tick();
	CHECK(cues == 0);
	ui_svc_setting_set(UI_SET_VOICE_CUES, 1);
	// A key onto the list's first row: two high tones; onto its last: two low ones (up from the first wraps)
	{
		const ui_frame_t *fr = ui_frame();
		uint16_t rows = ui_scr[fr->scr]->count();
		CHECK(rows > 2);
		while (ui_frame()->focus != 1) {
			run("down");
		}
		cues = 0;
		run("up");
		CHECK(ui_frame()->focus == 0 && cues == 1 && last_cue == UI_BEEP_CUE_TOP);
		run("up");
		CHECK(ui_frame()->focus == rows - 1 && cues == 2 && last_cue == UI_BEEP_CUE_BOTTOM);
		cues = 0;
		run("up");	// a row between: no cue
		CHECK(cues == 0);
		while (strstr(said, "Brightness") == NULL) {
			run("down");
		}
	}
	// A value's place in its range: the lowest and highest pitch at its ends, the middle between (10..100 %)
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 10);
	ui_voice_tick();
	CHECK(last_cue == UI_BEEP_CUE_1);
	run("down up");
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 100);
	ui_voice_tick();
	CHECK(last_cue == UI_BEEP_CUE_5);
	run("down up");
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 60);
	ui_voice_tick();
	CHECK(last_cue == UI_BEEP_CUE_3);
	// A number held at its end (it doesn't wrap): the error tone after the key's beep; a step back in range: none
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 100);
	run("down up ok");	// edit Brightness at 100
	last_beep = 0xFF;
	run("up");
	CHECK(last_beep == UI_BEEP_ERROR);
	run("down");
	CHECK(last_beep != UI_BEEP_ERROR);
	run("ok");	// stores 90
	CHECK(ui_svc_setting_get(UI_SET_BRIGHTNESS) == 90);
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 100);
	ui_svc_setting_set(UI_SET_VOICE_CUES, 0);
	run("down up ok");
	last_beep = 0xFF;
	run("up");	// off: the key's beep only
	CHECK(last_beep != UI_BEEP_ERROR);
	run("ok");
	ui_svc_setting_set(UI_SET_VOICE_CUES, 1);
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 60);
	run("down up");
	// With speech off too: cues are their own setting
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	run("down up");
	cues = 0;
	ui_svc_setting_set(UI_SET_BRIGHTNESS, 100);
	ui_voice_tick();
	CHECK(cues == 1 && last_cue == UI_BEEP_CUE_5);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);
	run("long:back");	// Home
	CHECK(ui_depth() == 0);
	// The key lock: an octave down to lock, the same again for a key while locked, an octave up to unlock
	cues = 0;
	run("long:quick");
	CHECK(ui_st.locked && cues == 1 && last_cue == UI_BEEP_CUE_LOCKED);
	run("down");
	CHECK(ui_st.locked && cues == 2 && last_cue == UI_BEEP_CUE_LOCKED);
	run("long:quick");
	CHECK(!ui_st.locked && cues == 3 && last_cue == UI_BEEP_CUE_UNLOCKED);
	// The power key: its toast answers, with the new level's place among the radio's levels
	if (board.power_count >= 2) {
		cues = 0;
		run("powerkey wait:200");
		CHECK(cues == 1 && last_cue == UI_BEEP_CUE_1 + ui_cue_of(sim_view()->power, board.power_count) - UI_CUE_LOW);
	}
	// The Quick tiles' places: the power level among the radio's, an on/off tile at its ends
	for (int t = 0; t < UI_QUICK_TILES; t++) {
		if (ui_quick_kind(t, sim_view()) == QT_POWER) {
			CHECK(ui_quick_cue(t, sim_view(), &ui_st) == ui_cue_of(sim_view()->power, board.power_count));
		}
		if (ui_quick_kind(t, sim_view()) == QT_VOX) {
			CHECK(ui_quick_cue(t, sim_view(), &ui_st) == (sim_view()->vox_on ? UI_CUE_HIGH : UI_CUE_LOW));
		}
	}
	// Quick tiles a toast answers (Bandwidth, VOX) or that reroute the audio (Monitor): watched, and cued once each
	// time once the value lands, at its new place
	{
		const uint8_t kinds[] = { QT_BANDWIDTH, QT_VOX, QT_MONITOR };
		for (size_t k = 0; k < sizeof kinds; k++) {
			int t = -1;
			for (int i = 0; i < UI_QUICK_TILES; i++) {
				if (ui_quick_kind(i, sim_view()) == kinds[k]) {
					t = i;
				}
			}
			if (t < 0) {
				continue;
			}
			char keys[32];
			snprintf(keys, sizeof keys, "quick %d wait:400", t + 1);
			for (int round = 0; round < 2; round++) {
				uint8_t was = ui_quick_cue(t, sim_view(), &ui_st);
				run("long:back");
				cues = 0;
				run(keys);
				uint8_t after = ui_quick_cue(t, sim_view(), &ui_st);
				CHECK(after != was && after != 0);
				CHECK(cues == 1 && last_cue == UI_BEEP_CUE_1 + after - UI_CUE_LOW);
			}
		}
		run("long:back");
	}
#if CONFIG_DUAL_WATCH
	// Dual watch from Quick's tile 7: on and off as a toggle's, though Quick closes and the toast answers
	cues = 0;
	run("quick 7 wait:200");
	CHECK(ui_st.dual.on && cues == 1 && last_cue == UI_BEEP_CUE_5);
	run("quick 7 wait:200");
	CHECK(!ui_st.dual.on && cues == 2 && last_cue == UI_BEEP_CUE_1);
	run("long:back");
#endif
	ui_svc_setting_set(UI_SET_VOICE_CUES, 0);
	cues = 0;
	run("long:quick long:quick");	// no cues while off
	CHECK(cues == 0 && !ui_st.locked);

	// The ready signal, once per start when the pack check is done: two rising notes (the stored default, Tone), an
	// error tone without a pack, nothing at Off. (Voice, "ready", is stored past the stub's table)
	ui_voice_boot_reset();
	pending = true;
	beeps = 0;
	ui_voice_tick();
	CHECK(beeps == 0);
	pending = false;
	ui_voice_tick();
	CHECK(beeps == 1 && last_beep == UI_BEEP_READY);
	ui_voice_tick();
	CHECK(beeps == 1);
	ui_voice_boot_reset();
	ready = false;
	ui_voice_tick();
	CHECK(beeps == 2 && last_beep == UI_BEEP_ERROR);
	ready = true;
	ui_voice_boot_reset();
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	ui_voice_tick();
	CHECK(beeps == 2);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);

	// The status key: brief first (mode, channel, power), the key again soon after for the full readout, then brief
	// again once the window has passed
	run("back back back");
	said[0] = 0;
	CHECK(ui_voice_status(false));
	CHECK(strstr(said, "power|") != NULL && strstr(said, "channel ") == NULL && strstr(said, "zone") == NULL);
	char brief[sizeof said];
	strcpy(brief, said);
	said[0] = 0;
	ui_voice_tick();
	CHECK(ui_voice_status(false));
	CHECK(strlen(said) > strlen(brief) && strstr(said, "channel ") != NULL);	// the full one
	said[0] = 0;
	CHECK(ui_voice_status(false) && strcmp(said, brief) == 0);	// and round to brief
	for (unsigned i = 0; i < 300; i++) {
		ui_voice_tick();	// a time, not passes: a scan makes them come faster
	}
	said[0] = 0;
	CHECK(ui_voice_status(false) && strstr(said, "channel ") != NULL);
	said[0] = 0;
	CHECK(ui_voice_status(false) && strcmp(said, brief) == 0);
	talking = true;
	run("wait:6000");
	ui_voice_tick();	// still being said: the time starts at its end
	talking = false;
	run("wait:4000");
	ui_voice_tick();
	said[0] = 0;
	CHECK(ui_voice_status(false) && strstr(said, "channel ") != NULL);
	said[0] = 0;
	CHECK(ui_voice_status(false) && strcmp(said, brief) == 0);
	run("wait:5100");
	ui_voice_tick();
	said[0] = 0;
	CHECK(ui_voice_status(false) && strcmp(said, brief) == 0);	// too late for more: brief again
	said[0] = 0;
	CHECK(ui_voice_status(true) && strstr(said, "channel ") != NULL);	// Actions > Speak status: the full one

	// Events. The simulator's view is the UI's (sim/ui_sim.c), written here as the radio core would
	radio_view_t *ev = (radio_view_t *)sim_view();
	run("back back back");
	ui_voice_tick();

	// The battery going low, then critical: said once each, with the percent
	said[0] = 0;
	ev->battery = RADIO_BATT_LOW;
	ev->battery_pct = 15;
	ui_voice_tick();
	CHECK(strcmp(said, "battery low|15 percent") == 0);
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] == 0);
	ev->battery = RADIO_BATT_CRITICAL;
	ev->battery_pct = 4;
	ui_voice_tick();
	CHECK(strcmp(said, "battery critical|4 percent") == 0);
	said[0] = 0;
	ev->battery = RADIO_BATT_OK;	// charged: nothing, and low again is said again
	ev->battery_pct = 84;
	ui_voice_tick();
	CHECK(said[0] == 0);

	// A scan stopping on a signal says where; moving on doesn't; ending by itself says where it ended
	ev->scan = SCAN_ZONE;
	ev->scan_phase = SCAN_PH_LISTEN;
	ui_voice_tick();
	said[0] = 0;
	ev->scan_phase = SCAN_PH_HOLD;
	ui_voice_tick();
	CHECK(said[0] != 0 && strstr(said, "|") != NULL);	// "3|Valley"
	said[0] = 0;
	ev->scan_phase = SCAN_PH_RESUME;
	ui_voice_tick();
	ev->scan_phase = SCAN_PH_LISTEN;
	ui_voice_tick();
	CHECK(said[0] == 0);
	ev->scan = SCAN_OFF;
	ui_voice_tick();
	CHECK(said[0] != 0);
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] == 0);
	ev->scan_phase = SCAN_PH_LISTEN;

	// A scan moving through the channels is not said channel by channel
	run("scankey");
	const radio_view_t *rv = sim_view();
	CHECK(rv != NULL && rv->scan != 0);
	uint32_t ch = rv->channel_number;
	said[0] = 0;
	run("dlpos:2 wait:100");	// the scan's own step: the simulator doesn't step a scan by itself
	ui_voice_tick();
	CHECK(sim_view()->scan != 0 && sim_view()->channel_number != ch);
	CHECK(said[0] == 0);
	run("scankey back back");

	// A key that queued speech of its own (the status readout) isn't talked over
	busy = true;
	run("ok");
	CHECK(said[0] == 0);
	busy = false;
	run("back");

	// Settings: every row of the first group is said when focused
	run("ok");
	for (int i = 0; i < 6; i++) {
		run("down");
		CHECK(said[0] != 0);
	}
	run("back");

	// No pack: nothing is said, and the next key with one says the screen it is on
	ready = false;
	run("ok");
	CHECK(said[0] == 0);
	ready = true;
	run("down");
	CHECK(said[0] != 0);

	// Keys act on a dark screen with voice on (ui.c): at Status and above, with a pack
	CHECK(ui_voice_keys_live());
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	CHECK(!ui_voice_keys_live());
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_STATUS);
	CHECK(ui_voice_keys_live());
	ready = false;
	CHECK(!ui_voice_keys_live());
	ready = true;
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);

	// The levels: Off says nothing on a key and the status key refuses; Verbose adds the row's place
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_OFF);
	run("ok");
	CHECK(said[0] == 0);
	CHECK(!ui_voice_status(true));
	run("back");
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_STATUS);
	run("ok");
	CHECK(said[0] == 0);	// Status: the status key only
	said[0] = 0;
	CHECK(ui_voice_status(true) && said[0] != 0);
	run("back");
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_VERBOSE);
	run("back back back ok");
	CHECK(strcmp(screen(), "hub") == 0);
	run("down");
	CHECK(strstr(said, "|2 of ") != NULL);
	run("back");
	// (Phonetic spelling is stored by ui_svc_storage.c, past the stub's table: radioCoreTest checks it)
	CHECK(!phonetic);
	ui_svc_setting_set(UI_SET_VOICE_PROMPTS, SETTINGS_VOICE_MENUS);

	// The Mode tile (the VFO's: on a channel tile 4 copies it to the VFO): only its toast, which names the new mode.
	// The tile's value isn't said as well: on the radio it may still show the old mode when the key is done
	run("back back back p25 nxdn ysf quick");
	run("4");		// Copy to VFO
	CHECK(sim_view()->vfo);
	run("quick 4 4 4");	// FM, DMR, P25, NXDN
	run("4");
	ui_voice_tick();
	CHECK(strcmp(said, "VFO: YSF") == 0);
	run("down");	// Up / Down still say the tile, its value as it is now
	CHECK(strncmp(said, "5, ", 3) == 0);
	run("up");
	CHECK(strstr(said, "YSF") != NULL);
	run("back");

	// A refused PTT: Home shows NO TX and why while PTT is held, when the radio core keeps prompts quiet; the reason
	// and what to do are said once PTT is let go
	for (int i = 0; i < 64 && !sim_view()->ch.rx_only; i++)
		radio_req_channel_step(1);	// the simulator's receive-only channel (NOAA weather)
	CHECK(sim_view()->ch.rx_only);
	ui_voice_tick();
	said[0] = 0;
	run("pttdown");
	ui_voice_tick();
	CHECK(sim_view()->state == RS_TX_DENIED && strstr(said, "Can't transmit") == NULL);
	run("pttup");
	ui_voice_tick();
	CHECK(strncmp(said, "Can't transmit|", 15) == 0 && said[15] != 0);	// and the reason
	run("pttup");	// said once, not again on the next pass
	said[0] = 0;
	ui_voice_tick();
	CHECK(said[0] == 0);

	// A question longer than a row is said whole, as its recording is keyed: cut short, it would be spelled
	run("back back back wait:9000");
	{
		static const char ask[] = "Restore factory defaults? Channels stay. This can't be undone.";
		said[0] = 0;
		ui_toast(ask);
		ui_voice_tick();
		CHECK(strcmp(said, ask) == 0);
		run("wait:9000");
	}

	test_messages();
	test_satellites();
	test_satellite_modes();
	test_opened();
	test_typing();
	test_recent();
	test_drawn();
	test_monitor_key();
	test_off_band();
	test_status_code();
	test_status_squelch();
	test_callers();
	test_boot_key();

	printf("# uiVoiceTest %s (%d checks, %d failures)\n", failures ? "FAILED" : "PASSED", checks, failures);
	return failures != 0;
}
