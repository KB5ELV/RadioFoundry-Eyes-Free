// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The status readout (CONFIG_VOICE, docs/spec/voice-prompts.md 6)
#ifndef UI_VOICE_H
#define UI_VOICE_H
#include <stdbool.h>

// Say what the radio is set to: zone, channel, mode, frequency, offset, talk target or tone, timeslot and color code,
// power, scan, battery. What was being said stops first. False with no usable voice pack
bool ui_voice_status(void);

#endif
