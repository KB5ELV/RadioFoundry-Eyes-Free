// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The GPS a Fusion over carries (docs/spec/ysf-modem.md 5): a DN transmission's FN 6 and FN 7, ten bytes each, as a
// short GPS frame. No RTOS, no board: the frame layer hands the two DCH units in and gets the fix, or the fix in and
// gets the units.
#ifndef RFOUNDRY_YSF_GPS_H
#define RFOUNDRY_YSF_GPS_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

#if CONFIG_YSF_GPS

#define YSF_GPS_LEN	20u	// the whole frame
#define YSF_GPS_CHUNK	10u	// FN 6 and FN 7 carry ten bytes each
#define YSF_GPS_NONE	0xFFFFu	// speed or course unknown

// Which radio sent it (byte 4), as the field's own numbers: the receiver only shows it in a debug view
#define YSF_GPS_RADIO_ID_FT1D		0x24u
#define YSF_GPS_RADIO_ID_FTM400D	0x25u
#define YSF_GPS_RADIO_ID_FT2D		0x26u
#define YSF_GPS_RADIO_ID_FT70D		0x28u
#define YSF_GPS_RADIO_ID_FT3D		0x30u
#define YSF_GPS_RADIO_ID_FTM300D	0x31u
#define YSF_GPS_RADIO_ID_FT5D		0x33u
#define YSF_GPS_RADIO_ID_DEFAULT	YSF_GPS_RADIO_ID_FT70D

typedef struct {
	int32_t lat, lon;		// 1e-7 degree, as the position layer holds a fix
	uint16_t speed_kt, course;	// knots, degrees; YSF_GPS_NONE when the frame carries none
	uint8_t radio_id;		// the sending radio's model byte
	uint8_t seq;			// the frame's sequence number
} ysf_gps_t;

// Two short DCH units (FN 6 and FN 7 of one over) to a fix. False when the frame is not one (header, ETX, checksum),
// says there is no fix, or carries a field outside its range
bool ysf_gps_decode(const uint8_t fn6[YSF_GPS_CHUNK], const uint8_t fn7[YSF_GPS_CHUNK], ysf_gps_t *out);
// The same the other way, for a radio that sends its own position
bool ysf_gps_encode(const ysf_gps_t *in, uint8_t fn6[YSF_GPS_CHUNK], uint8_t fn7[YSF_GPS_CHUNK]);

#endif

#endif
