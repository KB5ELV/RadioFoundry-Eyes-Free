// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The status readout (CONFIG_VOICE, docs/spec/voice-prompts.md 6)
#ifndef UI_VOICE_H
#define UI_VOICE_H
#include <stdbool.h>

// Say what the radio is set to: zone, channel, mode, frequency, offset, talk target or tone, timeslot and color code,
// power, scan, battery. What was being said stops first. False with no usable voice pack
bool ui_voice_status(void);

// After a key was handled (a press, long press or repeat): say what it changed on the screen (docs/spec/voice-prompts.md
// 5.1). A new screen: its title, then the focused row (or the empty text); the focus moved: the row, label then value;
// only the value changed: the value; on Home, a new channel: its name. Nothing when the key already queued speech
// (the status readout) or nothing changed
void ui_voice_key_done(void);

#endif
