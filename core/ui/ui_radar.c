// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The radar (docs/spec/aprs.md 10): the stations heard with a position, as a rose, north up, our own position at the
// center. A station is a dot where its bearing and distance put it, the nearest inside; the ranges are the rings'
// labels, picked so the outermost station still fits. The APRS station list (SCR_APRS_HEARD) has the same facts as
// rows, so a station too close to another to tell apart is still readable there.
//
// The rose is the GPS screen's own construction (ui_gps.c): a rim, rings, the four cardinals with N on top, fixed
// point angles from a 16 entry table (no libm on the radio). Nothing is kept: every draw reads the service again.
#include "config.h"
#if CONFIG_APRS_RX
#include <string.h>
#include "ui_nav.h"
#include "ui_svc_aprs.h"
#include "fmt.h"
#include "i18n.h"

// How many stations a draw looks at: the list itself holds APRS_STATIONS_MAX, and a screen of dots beyond this reads
// as one smear anyway. The nearest win when there are more, which is what the rings are scaled to
#define RADAR_MAX	24u

typedef struct {
	uint32_t m;		// distance from us
	uint16_t deg;		// bearing, degrees from north
	bool had_pos;
} radar_pt_t;

// A point's sine and cosine in 256ths, from the table the GPS screen's isin uses (6 degree steps, linearly
// interpolated): no libm on the radio
static int radar_sin(int deg)
{
	static const int16_t tab[16] = { 0, 27, 53, 79, 104, 128, 150, 171, 190, 207, 222, 234, 243, 250, 255, 256 };
	int d = deg % 360;
	if (d < 0) {
		d += 360;
	}
	int q = d / 90, i = (d % 90) * 16 / 90 % 16;
	int v = tab[i];
	if (q == 1 || q == 3) {
		v = tab[(15 - i) % 16];
	}
	return q >= 2 ? -v : v;
}

// A ring, the way ui_gps.c's is: eight pixels a step, no libm
static void radar_circle(int cx, int cy, int r, color_t c)
{
	int x = r, y = 0, err = 1 - r;
	while (x >= y) {
		gfx_pixel(cx + x, cy + y, c);
		gfx_pixel(cx + y, cy + x, c);
		gfx_pixel(cx - y, cy + x, c);
		gfx_pixel(cx - x, cy + y, c);
		gfx_pixel(cx - x, cy - y, c);
		gfx_pixel(cx - y, cy - x, c);
		gfx_pixel(cx + y, cy - x, c);
		gfx_pixel(cx + x, cy - y, c);
		y++;
		if (err < 0) {
			err += 2 * y + 1;
		} else {
			x--;
			err += 2 * (y - x) + 1;
		}
	}
}

// The distance the outermost ring stands for: a round number at or past the farthest station, so the labels read
// "1 km" and "5 km" rather than the exact reach. 0 when no station has one
static uint32_t radar_scale(uint32_t farthest_m)
{
	static const uint32_t steps[] = { 100u, 200u, 500u, 1000u, 2000u, 5000u, 10000u, 20000u, 50000u, 100000u,
					  200000u, 500000u };
	for (unsigned i = 0; i < sizeof steps / sizeof steps[0]; i++) {
		if (farthest_m <= steps[i]) {
			return steps[i];
		}
	}
	return steps[sizeof steps / sizeof steps[0] - 1u];
}

// Gather the stations with a position we can place: their range and bearing from us. The list is the service's, in
// the order it keeps (most recent first), so a screen with more than RADAR_MAX of them shows what it looked at
static uint8_t radar_points(radar_pt_t *out, uint8_t max, uint32_t *farthest)
{
	uint8_t n = ui_svc_aprs_station_count();
	uint8_t got = 0;
	*farthest = 0;
	for (uint8_t i = 0; i < n && got < max; i++) {
		aprs_station_t s;
		if (!ui_svc_aprs_station(i, &s) || !s.has_pos) {
			continue;
		}
		uint32_t m;
		uint16_t deg;
		if (!ui_svc_aprs_range(&s, &m, &deg)) {
			continue;	// we have no position of our own: nothing to place it against
		}
		out[got].m = m;
		out[got].deg = deg;
		out[got].had_pos = true;
		if (m > *farthest) {
			*farthest = m;
		}
		got++;
	}
	return got;
}

static void radar_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	int w = gfx_width(), h = gfx_height();
	gfx_clear(ui_col.bg);
	// The hint row stays at the bottom (ui_draw), so the rose gets the rest
	int hint = L->hint_y;
	int cx = w / 2;
	int cy = (h - (L->hint_y > 0 ? L->small->h + 2 : 0)) / 2;
	int r = (cy < cx ? cy : cx) - 2;
	if (r < 12) {
		// Too small for a rose: say so rather than draw an unreadable one
		gfx_text(L->small, 2, 2, tr(TRN(RADAR_TOO_SMALL, "No room for a radar")), ui_col.fg);
		return;
	}
	radar_pt_t pts[RADAR_MAX];
	uint32_t far_m = 0;
	uint8_t n = radar_points(pts, RADAR_MAX, &far_m);
	uint32_t scale = radar_scale(far_m);
	char buf[24];
	sbuf_t b;
	// The rim, the half ring and the cardinals
	radar_circle(cx, cy, r, ui_col.line);
	radar_circle(cx, cy, r / 2, ui_col.line);
	gfx_vline(cx, cy - r + 1, 3, ui_col.line);
	gfx_vline(cx, cy + r - 2, 3, ui_col.line);
	gfx_hline(cx - r + 1, cy, 3, ui_col.line);
	gfx_hline(cx + r - 2, cy, 3, ui_col.line);
	gfx_text(L->tiny, cx + 1, cy - r - L->tiny->h + 1, "N", ui_col.dim);
	// The scale, in the corner: the outermost ring's distance
	if (n != 0) {
		sb_init(&b, buf, sizeof buf);
		sb_range_short(&b, scale);
		gfx_text(L->tiny, 1, hint > 0 ? hint - L->tiny->h - 1 : h - L->tiny->h - 1, buf, ui_col.dim);
	}
	// A dot per station, at its bearing and distance, the nearest inside. One too far for the picked scale sits on
	// the rim rather than off it
	for (uint8_t i = 0; i < n; i++) {
		uint32_t d = pts[i].m >= scale ? (uint32_t)r - 1u : (uint32_t)r * pts[i].m / (scale != 0 ? scale : 1u);
		int dx = radar_sin((int)pts[i].deg), dy = -radar_sin((int)pts[i].deg + 90);
		int x = cx + dx * (int)d / 256, y = cy + dy * (int)d / 256;
		gfx_fill(x - 1, y - 1, 3, 3, ui_col.tx);
	}
	// Our own position at the center, always set: the call sign of what we are is on Home
	gfx_fill(cx - 1, cy - 1, 3, 3, ui_col.focus);
	if (n == 0) {
		const char *why = far_m == 0 && ui_svc_aprs_station_count() != 0 ? tr(TRN(RADAR_WHY_NO_FIX,
			"No position of our own")) : tr(TRN(RADAR_WHY_NONE, "No stations with a position"));
		gfx_text(L->small, 2, 2, why, ui_col.dim);
	}
}

static bool radar_key(const input_event_t *ev)
{
	(void)ev;
	return false;	// a page: Back is the frame's
}

const ui_scr_def_t ui_radar_screen = {
	.name = "radar", .flags = SF_FIELD, .key = radar_key, .draw = radar_draw,
};
#endif
