// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The GPS a Fusion over carries (docs/spec/ysf-modem.md 5): the 20 bytes of a DN transmission's FN 6 and FN 7, split
// ten each, as the frame layer's short DCH units deliver them. Written from the field layout of the short GPS frame
// YSFGateway and Pi-Star relays, which is the de facto format Yaesu radios send.
//
// Integer only: the radio has no libm, and the fields are degrees and hundredths of a minute, which is what the
// position layer's 1e-7 degrees convert to with one multiply and one divide.
#include <string.h>
#include "config.h"
#include "ysf/ysf_gps.h"

#if CONFIG_YSF_GPS

// The header of a short GPS frame (bytes 0-1), and what an unpacked frame must end with
#define YSF_GPS_HDR0		0x22u
#define YSF_GPS_HDR1		0x62u
#define YSF_GPS_HDR0_ALT	0x47u	// what a radio fills bytes 0-1 with when it sends the long form of the same frame
#define YSF_GPS_ETX		0x03u
#define YSF_GPS_CHECKSUM_AT	18u
#define YSF_GPS_TAIL_AT		19u

// Degrees, minutes, hundredths of a minute to 1e-7 degrees: deg * 1e7 + (min * 100 + frac) * 1667
// (1e7 / 6000 = 1666.67, rounded up: at most 0.5e-7 of error over a full degree of minutes, 3 m at the equator)
#define YSF_GPS_MIN_TO_1E7	1667

static bool checksum_ok(const uint8_t b[YSF_GPS_LEN])
{
	uint32_t sum = 0;
	for (unsigned i = 0; i < YSF_GPS_CHECKSUM_AT; i++) {
		sum += b[i];
	}
	return (uint8_t)sum == b[YSF_GPS_CHECKSUM_AT];
}

// A latitude field: degrees, minutes and hundredths, the hemisphere in the top bit of the hundredths byte
static bool dm(uint8_t deg_b, uint8_t min_b, uint8_t frac_b, unsigned max_deg, int32_t *out)
{
	unsigned d = deg_b & 0x7Fu, m = min_b & 0x3Fu, f = frac_b & 0x7Fu;
	if (d > max_deg || m >= 60u || f >= 100u) {
		return false;
	}
	int32_t v = (int32_t)d * 10000000 + (int32_t)(m * 100u + f) * YSF_GPS_MIN_TO_1E7;
	*out = (frac_b & 0x80u) != 0 ? -v : v;
	return true;
}

// A longitude field: one byte of degrees cannot hold 180, so bit 7 of the degrees byte is the field's hundreds (100
// added), and the hemisphere is the top bit of the hundredths byte as for latitude
static bool dm_lon(uint8_t deg_b, uint8_t min_b, uint8_t frac_b, int32_t *out)
{
	unsigned d = (unsigned)(deg_b & 0x7Fu) + ((deg_b & 0x80u) != 0 ? 100u : 0u);
	unsigned m = min_b & 0x3Fu, f = frac_b & 0x7Fu;
	if (d > 180u || m >= 60u || f >= 100u) {
		return false;
	}
	int32_t v = (int32_t)d * 10000000 + (int32_t)(m * 100u + f) * YSF_GPS_MIN_TO_1E7;
	*out = (frac_b & 0x80u) != 0 ? -v : v;
	return true;
}

bool ysf_gps_decode(const uint8_t fn6[YSF_GPS_CHUNK], const uint8_t fn7[YSF_GPS_CHUNK], ysf_gps_t *out)
{
	uint8_t b[YSF_GPS_LEN];
	memcpy(&b[0], fn6, YSF_GPS_CHUNK);
	memcpy(&b[YSF_GPS_CHUNK], fn7, YSF_GPS_CHUNK);

	if ((b[0] != YSF_GPS_HDR0 && b[0] != YSF_GPS_HDR0_ALT) || b[1] != YSF_GPS_HDR1 ||
	    b[YSF_GPS_CHECKSUM_AT - 1u] != YSF_GPS_ETX || !checksum_ok(b)) {
		return false;
	}
	if (b[3] == 0x00u) {
		return false;	// the frame says the radio has no fix
	}
	// Bytes 5-7 latitude, 8-10 longitude, each with its hemisphere in the top bit of the hundredths byte
	if (!dm(b[5], b[6], b[7], 90u, &out->lat) || !dm_lon(b[8], b[9], b[10], &out->lon)) {
		return false;
	}
	out->speed_kt = b[11] == 0xFFu ? YSF_GPS_NONE : b[11];
	uint16_t course = (uint16_t)(((uint16_t)b[12] << 8) | b[13]);
	out->course = (b[12] == 0xFFu && b[13] == 0xFFu) || course >= 360u ? YSF_GPS_NONE : course;
	out->radio_id = b[4];
	out->seq = b[2];
	return true;
}

// 1e-7 degrees to the fields' degrees and hundredths of a minute, with the carry a rounded hundredth can make
static void dm_split(int32_t v, uint8_t *deg, uint8_t *min, uint8_t *frac, bool *negative)
{
	*negative = v < 0;
	uint32_t a = (uint32_t)(v < 0 ? -v : v);
	uint32_t d = a / 10000000u;
	uint32_t rest = a % 10000000u;
	// rest is a fraction of a degree in 1e-7: hundredths of a minute are rest * 60 * 100 / 1e7 = rest * 6 / 10000,
	// rounded by adding half of the divisor
	uint32_t hundredths = (rest * 6u + 5000u) / 10000u;	// 0 .. 6000
	uint32_t m = hundredths / 100u;
	uint32_t f = hundredths % 100u;
	uint32_t dd = d;
	if (m >= 60u) {
		m -= 60u;
		dd++;
	}
	*deg = (uint8_t)dd;
	*min = (uint8_t)m;
	*frac = (uint8_t)f;
}

bool ysf_gps_encode(const ysf_gps_t *in, uint8_t fn6[YSF_GPS_CHUNK], uint8_t fn7[YSF_GPS_CHUNK])
{
	uint8_t b[YSF_GPS_LEN];
	memset(b, 0xFF, sizeof b);
	b[0] = YSF_GPS_HDR0;
	b[1] = YSF_GPS_HDR1;
	b[2] = in->seq;
	b[3] = 0x01u;			// a fix
	b[4] = in->radio_id != 0 ? in->radio_id : YSF_GPS_RADIO_ID_DEFAULT;

	uint8_t d, m, f;
	bool neg;
	if (in->lat < -900000000 || in->lat > 900000000 || in->lon < -1800000000 || in->lon > 1800000000) {
		return false;
	}
	dm_split(in->lat, &d, &m, &f, &neg);
	if (d > 90u) {
		return false;
	}
	b[5] = d;
	b[6] = m;
	b[7] = (uint8_t)(f | (neg ? 0x80u : 0u));

	dm_split(in->lon, &d, &m, &f, &neg);
	if (d > 180u) {
		return false;
	}
	// Longitude past 99 degrees puts its hundreds in bit 7: the field is one byte of degrees
	b[8] = (uint8_t)((d % 100u) | (d >= 100u ? 0x80u : 0u));
	b[9] = m;
	b[10] = (uint8_t)(f | (neg ? 0x80u : 0u));

	b[11] = in->speed_kt == YSF_GPS_NONE || in->speed_kt > 254u ? 0xFFu : (uint8_t)in->speed_kt;
	if (in->course == YSF_GPS_NONE || in->course >= 360u) {
		b[12] = b[13] = 0xFFu;
	} else {
		b[12] = (uint8_t)(in->course >> 8);
		b[13] = (uint8_t)(in->course & 0xFFu);
	}
	b[YSF_GPS_CHECKSUM_AT - 1u] = YSF_GPS_ETX;
	uint32_t sum = 0;
	for (unsigned i = 0; i < YSF_GPS_CHECKSUM_AT; i++) {
		sum += b[i];
	}
	b[YSF_GPS_CHECKSUM_AT] = (uint8_t)sum;
	b[YSF_GPS_TAIL_AT] = 0x00u;

	memcpy(fn6, &b[0], YSF_GPS_CHUNK);
	memcpy(fn7, &b[YSF_GPS_CHUNK], YSF_GPS_CHUNK);
	return true;
}

#endif
