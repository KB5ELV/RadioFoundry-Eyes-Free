// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The S meter on the IARU Region 1 scale (Technical Recommendation R.1): S units 6 dB apart, S9 at -93 dBm (5 uV into
// 50 ohm) from 30 MHz up and -73 dBm (50 uV) below. For the signal report (docs/spec/ui.md 3.1) and rigctld's STRENGTH
#ifndef RADIO_SMETER_H
#define RADIO_SMETER_H

#include <stdint.h>

#define SMETER_S9_DBM		(-93)		// 30 MHz and up
#define SMETER_S9_HF_DBM	(-73)		// below 30 MHz
#define SMETER_HF_END_HZ	30000000u
#define SMETER_UNIT_DB		6
#define SMETER_OVER_MAX_DB	90		// dB over S9 at most, as a meter's scale ends

// S9's level at a frequency
static inline int16_t smeter_s9_dbm(uint32_t hz)
{
	return hz < SMETER_HF_END_HZ ? SMETER_S9_HF_DBM : SMETER_S9_DBM;
}

// A level as the nearest S unit, 0 to 9; *over_db the dB over S9 in whole tens ("S9 plus 20"), 0 below S9 + 10 dB
static inline uint8_t smeter_units(int16_t dbm, uint32_t hz, uint8_t *over_db)
{
	int32_t d = (int32_t)dbm - smeter_s9_dbm(hz);
	*over_db = d >= 10 ? (uint8_t)(d >= SMETER_OVER_MAX_DB ? SMETER_OVER_MAX_DB : d / 10 * 10) : 0u;
	if (d >= 0) {
		return 9;
	}
	int32_t s = 9 - (SMETER_UNIT_DB / 2 - d) / SMETER_UNIT_DB;
	return s < 0 ? 0u : (uint8_t)s;
}

#endif
