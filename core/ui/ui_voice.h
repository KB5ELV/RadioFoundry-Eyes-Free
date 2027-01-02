// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The status readout (CONFIG_VOICE, docs/spec/voice-prompts.md 6)
#ifndef UI_VOICE_H
#define UI_VOICE_H
#include <stdbool.h>
#include <stdint.h>

#include "config.h"

// Say what the radio is set to. Full: zone, channel, mode, frequency, offset, talk target or tone, timeslot and color
// code, power, scan, battery. Not full (the status key): the brief one, mode, channel and power, unless it was said
// within UI_VOICE_MORE_MS (from the end of the speech), so the key again goes on to the full one. A time, not UI passes:
// those come up to five times as often while a scan runs (gfx_idle_ms). What was being said stops first. On a
// satellite's screen, not full is that satellite's status (ui_satellite_status), each time. False with no usable voice
// pack, or at level Off
#define UI_VOICE_MORE_MS	5000u
bool ui_voice_status(bool full);

// After a key was handled (a press, long press or repeat): say what it changed on the screen (docs/spec/voice-prompts.md
// 5.1). A new screen: its title, then the focused row (or the empty text); the focus moved: the row, label then value;
// only the value changed: the value; on Home, a new channel: its name, and that the radio can't tune
// to it. Nothing when the key already queued speech (the status readout) or nothing changed
void ui_voice_key_done(void);
// UI passes after a key the focused row's value is watched for a change the radio core applies late (ui_voice_tick)
#define UI_VOICE_FOLLOW_PASSES	20u
// A cue this long after a change that retunes or reroutes the audio (dual watch, Monitor, bandwidth): a beep begun
// with it is cut short: on a radio only the key beep was heard, and 250 ms later the cue plays
#define UI_VOICE_CUE_SETTLE_MS	250u
// UI passes a new channel holds in dual watch before it is said (ui_voice_tick)
#define UI_VOICE_DUAL_PASSES	4u
// How long the radio neither receives nor transmits before a banner is said: the acknowledgment of a message goes out
// shortly after the message, and prompts stop while the radio transmits (ui_voice_tick)
#define UI_VOICE_BANNER_QUIET_MS	500u
// The same caller isn't named again within this time (5.5): one over in pieces, or a station calling several times
#define UI_VOICE_CALLER_AGAIN_MS	60000u

// With voice prompts on (Status and above, a pack installed) a key acts with the screen dark: the first press doesn't
// only wake the display, as an operator who can't see it can't tell it was eaten. False without CONFIG_VOICE
#if CONFIG_VOICE
bool ui_voice_keys_live(void);
// A screen's key handler: the key asked the radio core for something, and the row shows the answer. It is said even when
// it is the one already said (a satellite whose tracking is refused twice)
void ui_voice_answer(void);
// A side key is about to ask the radio core to latch FM's monitor open, or to close it: the new state is said once the
// view has it ("Monitor, On"). Called before the request, as it notes the state until then
void ui_voice_monitor(void);
// How long after a key a satellite's tracking state is said: the radio core takes the key a pass or more later, and the
// state shown until then is the old one
#define UI_VOICE_ANSWER_MS	400u
// Say text, which stays valid, once the radio is quiet, as a banner is: news that has none (the keys locked by themselves)
void ui_voice_note(const char *text);
// A value's place for tone cues (ui_item_t.cue, 0 = none), played if cues are on: for a change answered by a toast,
// which the list's own cue leaves to the toast (the power level, from a key or the Quick tile)
void ui_voice_cue(uint8_t cue);
// The same, ms later: after a retune the change asked for (dual watch on or off), which cuts a beep started with it
void ui_voice_cue_after(uint8_t cue, uint32_t ms);
// A Quick tile was pressed: its value is watched for UI_VOICE_FOLLOW_PASSES, and when it changes its cue plays
// UI_VOICE_CUE_SETTLE_MS later, unless another cue played since (the power toast's). For the tiles a toast answers
// (Bandwidth, VOX, Privacy), whose list cue the toast leaves out, and Monitor, which reroutes the audio
void ui_voice_quick_watch(int tile);
// A key that can't go further: a value at the end of its range that doesn't wrap (Settings > Default power). The error
// tone, if cues are on, after the key's own beep
void ui_voice_cue_limit(void);
// The text editor's state when it is the top screen (ui_menus.c): the text, its length in bytes and the mode, 0 ABC,
// 1 123, 2 abc, 3 pinyin. False on any other screen
bool ui_text_state(const char **text, uint8_t *len, uint8_t *mode);
#else
static inline bool ui_voice_keys_live(void) { return false; }
static inline void ui_voice_answer(void) { }
static inline void ui_voice_monitor(void) { }
static inline void ui_voice_note(const char *text) { (void)text; }
static inline void ui_voice_cue(uint8_t cue) { (void)cue; }
static inline void ui_voice_cue_after(uint8_t cue, uint32_t ms) { (void)cue; (void)ms; }
static inline void ui_voice_quick_watch(int tile) { (void)tile; }
static inline void ui_voice_cue_limit(void) {}
#endif

// Every UI pass: a new toast is said (after what the key said), and a channel or VFO frequency that changed (a key, the channel knob, a host) is said, at Status and
// above and on any screen, as the knob turns the channel wherever the operator is; not while a scan runs. Banners are said
// once the radio is quiet, and so is a screen that opened with no key; an emergency and an incoming call at once
void ui_voice_tick(void);

// The voice key held at power-on (docs/spec/voice-prompts.md 8.1): the UI task calls this with the raw keys
// (input_raw_keys) every few ms after the splash, until it returns false. The first call returns false at once unless
// the voice key is held without PTT; then the levels are said in turn, one every UI_VOICE_BOOT_STEP_MS and never before
// the last one has been said and UI_VOICE_BOOT_AFTER_MS more have passed (Morse code), the one said last is stored when
// the key is released ("saved"), and PTT cancels. Without a pack each level is a count of beeps. The caller drops the
// key's events afterwards
#define UI_VOICE_BOOT_STEP_MS	2000u
#define UI_VOICE_BOOT_AFTER_MS	500u
#define UI_VOICE_BOOT_BEEP_MS	250u
#define UI_VOICE_BOOT_WAIT_MS	3000u	// at most this long for the pack check before the first level
bool ui_voice_boot_step(uint32_t now_ms, uint32_t raw);
void ui_voice_boot_reset(void);	// as at power-on (tests)

#endif
