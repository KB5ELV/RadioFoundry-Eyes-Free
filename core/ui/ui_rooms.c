// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Tools > Rooms (docs/spec/ysf-modem.md 6.4): the Wires-X node this Fusion channel hears, the room it is in, and the
// commands a radio sends it: its status, a room to join or to leave, its room list and a search. A command is a short
// data transmission the radio core keys by itself; the node's reply arrives in the YSF view's wx. The list's rows are
// the node's (node, room, the commands) and the page of rooms it sent.
#include <string.h>
#include "ui_nav.h"
#include "ui_svc.h"
#include "fmt.h"
#include "i18n.h"
#include "config.h"
#include "ysf/ysf_wx.h"

#if CONFIG_YSF && CONFIG_YSF_WX

// The services when Fusion isn't running here (and in the UI simulator): a node that never answered
#define WEAK __attribute__((weak))
WEAK bool ui_svc_ysf_wx(uint8_t cmd, uint32_t arg, const char *text)
{
	(void)cmd;
	(void)arg;
	(void)text;
	return false;
}
WEAK const ysf_wx_t *ui_svc_ysf_wx_reply(void)
{
	static const ysf_wx_t none;
	return &none;		// a node that never answered
}

enum {
	RM_DEST,	// the callsign this radio calls (the Room tile's value), typed here
	RM_STATUS,	// asks the node's status: the node's own page
	RM_NODE_ID, RM_NODE_CALL, RM_NODE_NAME,
	RM_ROOM_ID, RM_ROOM_NAME,	// the room the node is in, as it said
	RM_SAVED_ROOM,	// the room this page joins again (the codeplug's station record)
	RM_SAVE_ROOM,	// stores the room the node is in
	RM_CONNECT,	// the room the page connects to (typed on the page)
	RM_DISCONNECT,
	RM_LIST,	// the room list: its own page
	RM_SEARCH,	// a search's text, then its result
	RM_COUNT,
};

static uint8_t room_digits[6];	// the room ID being typed, most significant first
static uint8_t room_len;
static char room_search[YSF_WX_TEXT_LEN + 1];
static uint16_t room_page;	// the list's first entry, 1-based
static bool room_listing;	// the page shows the list, not the node
static char room_dest[YSF_CALLSIGN_LEN + 1];	// the destination being typed

static const radio_ysf_view_t *room_view(void)
{
	const radio_view_t *v = ui_view();
	return &v->ysf;
}

// The node's last reply: the radio module's copy, read here rather than copied (it is over a kilobyte and the view is
// copied four times in the image). NULL before the first reply
static const ysf_wx_t *room_reply = &(const ysf_wx_t){ 0 };

static void room_read(void)
{
	const ysf_wx_t *r = ui_svc_ysf_wx_reply();

	if (r != NULL) {
		room_reply = r;
	}
}

static bool room_waiting(void)
{
	const radio_ysf_view_t *y = room_view();
	return y->wx_pending || y->wx_asked != YSF_WX_NONE;
}

// A command that couldn't go: off a Fusion channel, or one already waiting
static void room_refused(void)
{
	ui_toast(room_view()->on ? TR(YSF_WX_WHY_BUSY, "Rooms: waiting for the node") :
		TR(YSF_WX_WHY_NOT_FUSION, "Rooms: on a Fusion channel"));
}

static void room_ask(uint8_t cmd, uint32_t arg, const char *text)
{
	if (!ui_svc_ysf_wx(cmd, arg, text)) {
		room_refused();
	}
}

// The room ID typed so far, 0 when none
static uint32_t room_id_typed(void)
{
	uint32_t v = 0;
	for (uint8_t i = 0; i < room_len; i++) {
		v = v * 10u + (uint32_t)(room_digits[i] - '0');
	}
	return v;
}

// A room ID as the node writes it ("12345"), 0 when there are no digits
static uint32_t room_id_of(const char *s)
{
	uint32_t v = 0;
	for (; s != NULL && *s >= '0' && *s <= '9'; s++) {
		v = v * 10u + (uint32_t)(*s - '0');
	}
	return v;
}

static uint16_t rooms_count(void)
{
	room_read();
	return room_listing ? room_reply->rooms : (uint16_t)RM_COUNT;
}

// The search's text was kept: ask the node and show its result as a list
static void room_search_kept(void)
{
	if (room_search[0] != 0) {
		room_listing = true;
		room_page = 1;
		room_ask(YSF_WX_SEARCH, room_page, room_search);
	}
}

static void rooms_item(uint16_t i, ui_item_t *it)
{
	const ysf_wx_t *w = room_reply;	// rooms_count read it already this draw
	sbuf_t b;
	sb_init(&b, it->value, sizeof it->value);

	if (room_listing) {
		// A room's row: its ID and name, and how many are in it
		if (i >= w->rooms) {
			return;
		}
		const ysf_wx_room_t *r = &w->room[i];
		// The name, and how many are in it in brackets: the value is drawn right-aligned against the label, so a
		// leading space alone would close up ("room one07")
		sb_str(&b, r->name[0] != '\0' ? r->name : r->id);
		if (r->users != 0) {
			sb_str(&b, " (");
			sb_u32(&b, r->users, 1);
			sb_chr(&b, ')');
		}
		str_copy(it->label, sizeof it->label, r->id);
		return;
	}

	static const tr_id_t labels[RM_COUNT] = {
		TRN(YSF_ROOMS_ROW_DEST, "Talk to"), TRN(YSF_WX_ROW_STATUS, "Refresh"),
		TRN(YSF_WX_ROW_NODE_ID, "Node ID"), TRN(YSF_WX_ROW_NODE, "Node"),
		TRN(YSF_WX_ROW_NODE_NAME, "Node name"), TRN(YSF_WX_ROW_ROOM_ID, "Room ID"), TRN(YSF_WX_ROW_ROOM, "Room"),
		TRN(YSF_WX_ROW_SAVED_ROOM, "Saved room"), TRN(YSF_WX_ROW_SAVE_ROOM, "Save room"),
		TRN(YSF_WX_ROW_CONNECT, "Connect"), TRN(YSF_WX_ROW_DISCONNECT, "Disconnect"), TRN(YSF_WX_ROW_LIST, "Room list"),
		TRN(YSF_WX_ROW_SEARCH, "Search"),
	};
	if (i >= RM_COUNT) {
		return;
	}
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	switch (i) {
	case RM_DEST:
		// The destination this radio calls, which the Room tile shows: what a Pi-Star YSF2DMR maps to a talk group, so
		// the tile's old callsign page lives here now (the tile opens this page)
		sb_str(&b, room_view()->tx_dest[0] != 0 ? room_view()->tx_dest : TR(VALUE_NONE, "None"));
		break;
	case RM_STATUS:
		sb_str(&b, room_waiting() ? TR(YSF_WX_VALUE_WAITING, "Waiting...") : w->node_call);
		it->num = '0';
		break;
	case RM_NODE_ID:
		sb_str(&b, w->node_id);
		break;
	case RM_NODE_CALL:
		sb_str(&b, w->node_call);
		break;
	case RM_NODE_NAME:
		sb_str(&b, w->node_name);
		break;
	case RM_ROOM_ID:
		sb_str(&b, w->room_id);
		break;
	case RM_ROOM_NAME:
		// In no room: the state the reply gave ("No room" for a node that said so)
		sb_str(&b, w->connected ? w->room_name : w->serial != 0 ? TR(YSF_WX_VALUE_NO_ROOM, "No room") :
			TR(YSF_WX_VALUE_UNKNOWN, "Unknown"));
		break;
	case RM_SAVED_ROOM: {
		// The room this page joins again, written by Save room or a CPS: five digits as the node writes them
		uint32_t id = ui_svc_ysf_room_get();
		it->flags |= id != 0 ? 0u : UI_ITEM_DIM;
		if (id != 0) {
			sb_u32(&b, id, 5);
		} else {
			sb_str(&b, TR(VALUE_NONE, "None"));
		}
		break;
	}
	case RM_SAVE_ROOM:
		it->flags |= w->connected ? 0u : UI_ITEM_DIM;
		break;
	case RM_CONNECT:
		if (room_len != 0) {
			it->flags |= UI_ITEM_EDIT;
			for (uint8_t k = 0; k < room_len; k++) {
				sb_chr(&b, (char)room_digits[k]);
			}
			sb_chr(&b, '_');
		} else {
			sb_str(&b, TR(YSF_WX_VALUE_TYPE_ID, "Type an ID"));
		}
		break;
	case RM_DISCONNECT:
		it->flags |= w->connected ? 0u : UI_ITEM_DIM;
		break;
	case RM_LIST:
		if (w->serial != 0 && w->kind == YSF_WX_ALL) {
			sb_u32(&b, w->rooms_total, 1);
			sb_chr(&b, ' ');
			sb_str(&b, TR(YSF_WX_VALUE_ROOMS, "rooms"));
		}
		break;
	case RM_SEARCH:
		if (room_search[0] != '\0') {
			sb_str(&b, room_search);
		} else {
			sb_str(&b, TR(YSF_WX_VALUE_TYPE_TEXT, "Type text"));
		}
		break;
	default:
		break;
	}
}

// The destination was typed here: into the channel's record, as the Room tile's own page did before the tile opened
// this one (ui_svc_ysf_dest writes the kind's block and asks for a reload)
static void room_dest_kept(void)
{
	if (!ui_svc_ysf_dest(room_dest)) {
		ui_toast(ui_view()->vfo ? TR(CHAN_TOAST_VFO_SAVES_ITSELF, "VFO settings save automatically") :
			TR(YSF_WX_WHY_DEST_NEEDS_CHANNEL, "Talk to: pick a Fusion channel"));
		return;
	}
	ui_toast(room_dest[0] != 0 ? TR(YSF_WX_TOAST_DEST_SET, "Destination set") : TR(VALUE_NONE, "None"));
	ui_dirty();
}

static void rooms_select(uint16_t i, bool hold)
{
	(void)hold;

	if (room_listing) {
		// A room's row joins it: its ID is the command's argument
		room_read();
		if (i < room_reply->rooms) {
			uint32_t id = room_id_of(room_reply->room[i].id);
			if (id != 0) {
				room_ask(YSF_WX_CONNECT, id, NULL);
				ui_pop();	// back to the node's page, where its room shows
			}
		}
		return;
	}

	switch (i) {
	case RM_DEST:
		str_copy(room_dest, sizeof room_dest, room_view()->tx_dest);
		ui_text_callsign(room_dest, YSF_CALLSIGN_LEN, room_dest_kept);
		break;
	case RM_STATUS:
		room_ask(YSF_WX_DX, 0, NULL);
		break;
	case RM_SAVED_ROOM: {
		uint32_t id = ui_svc_ysf_room_get();
		if (id == 0) {
			ui_toast(TR(YSF_WX_WHY_NO_SAVED_ROOM, "Rooms: no saved room"));
		} else {
			room_ask(YSF_WX_CONNECT, id, NULL);
		}
		break;
	}
	case RM_SAVE_ROOM: {
		// The room the node is in, kept for the next time this page opens: the node chooses rooms, so the radio can
		// only remember one the node named
		room_read();
		uint32_t id = room_reply->connected ? room_id_of(room_reply->room_id) : 0;
		if (id == 0) {
			ui_toast(TR(YSF_WX_WHY_NO_ROOM, "Rooms: join a room first"));
		} else if (!ui_svc_ysf_room_set(id)) {
			ui_toast(TR(YSF_WX_WHY_SAVE_FAILED, "Rooms: could not save"));
		} else {
			ui_toast(TR(YSF_WX_TOAST_ROOM_SAVED, "Room saved"));
			ui_dirty();
		}
		break;
	}
	case RM_CONNECT:
		if (room_len == 0) {
			ui_toast(TR(YSF_WX_WHY_TYPE_ROOM, "Type the room's ID first"));
		} else {
			room_ask(YSF_WX_CONNECT, room_id_typed(), NULL);
			room_len = 0;
		}
		break;
	case RM_DISCONNECT:
		if (room_reply->connected) {
			room_ask(YSF_WX_DISCONNECT, 0, NULL);
		}
		break;
	case RM_LIST:
		room_listing = true;
		room_page = 1;
		room_ask(YSF_WX_ALL, room_page, NULL);
		break;
	case RM_SEARCH:
		// The text page types it; room_search_kept asks for the search when it comes back
		ui_text_search(room_search, YSF_WX_TEXT_LEN, room_search_kept);
		break;
	default:
		break;
	}
}

// The page's keys: with Connect focused, digits type the room's ID and BACK takes one back; elsewhere the list's own
// keys have them (BACK leaves the page)
static bool rooms_key(const input_event_t *ev)
{
	if (room_listing || ui_frame()->focus != RM_CONNECT) {
		return false;	// the rows are the node's: OK joins one, BACK leaves
	}
	if (ev->action == ACT_BACK && ev->gesture == GESTURE_PRESS) {
		if (room_len != 0) {
			room_len--;
			ui_dirty();
			return true;
		}
		return false;	// out of the page
	}
	if (ev->action >= ACT_DIGIT_0 && ev->action <= ACT_DIGIT_9 && ev->gesture == GESTURE_PRESS &&
	    room_len < sizeof room_digits) {
		room_digits[room_len++] = (uint8_t)('0' + (ev->action - ACT_DIGIT_0));
		ui_dirty();
		return true;
	}
	return false;
}

static void rooms_enter(void)
{
	room_listing = false;
}

// The list's page, for a caller that has one to show (the simulator's flows)
void ui_rooms_list(void)
{
	room_listing = true;
}

const ui_scr_def_t ui_rooms_screen = {
	.name = "ysf-rooms", .flags = SF_LIST | SF_FIELD, .prefix = TRN(YSF_ROOMS_TITLE, "YSF Rooms"),
	.hint = TRN(HINT_OK_CHOOSE_BACK, "OK choose  Back"),
	.count = rooms_count, .item = rooms_item, .select = rooms_select,
	.key = rooms_key, .enter = rooms_enter,
	.empty = TRN(YSF_ROOMS_EMPTY, "No rooms: ask the node for its list"),
};

#endif
