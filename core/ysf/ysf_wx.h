// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Wires-X rooms (docs/spec/ysf-modem.md 6): the short data transmissions a radio sends the node it hears (a repeater,
// or a gateway linked to a room network) and the node's replies. A command is bytes into a transmission, a reply is
// the bytes of one parsed as they come (a room list is over a kilobyte, so nothing holds a whole reply). No RTOS and
// no board: the caller keys the radio and carries the bytes.
#ifndef RFOUNDRY_YSF_WX_H
#define RFOUNDRY_YSF_WX_H

#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>

// What a command asks the node
enum {
	YSF_WX_DX = 0,		// the node's status: its ID, its callsign, the room it is in
	YSF_WX_CONNECT,		// join a room by its ID
	YSF_WX_DISCONNECT,	// leave the room
	YSF_WX_ALL,		// the room list, a page at a time
	YSF_WX_SEARCH,		// the room list matching text
	YSF_WX_NONE = 0xFF,
};

#define YSF_WX_CMD_MAX		40u	// a command's bytes, at most
#define YSF_WX_TEXT_LEN		16u	// a search's text, upper case, space padded
// Rooms kept from a page: a node sends up to 20, but no panel shows more than a few at once and the radio's RAM is
// what decides the feature, so the first 8 are kept (296 B less than 20). A page's count still says how many the node
// sent (rooms_total), and a list can be asked for again from a later entry
#define YSF_WX_ROOMS		8u
#define YSF_WX_ROOM_ID_MAX	99999u
#define YSF_WX_HDR		80u	// a reply's first bytes kept: a status reply's fields, a list's header

// cmd's bytes for arg (CONNECT: the room's ID; ALL and SEARCH: the first entry, 1-based; SEARCH: text) into out.
// Returns their count, 0 for no such command
uint8_t ysf_wx_command(uint8_t cmd, uint32_t arg, const char *text, uint8_t out[YSF_WX_CMD_MAX]);

typedef struct {
	char id[6];		// five digits
	char name[17];
	uint8_t users;
} ysf_wx_room_t;

// What the node last said, the room list included (a status reply leaves the list as it was: the screens keep showing
// it while the status changes)
typedef struct {
	uint32_t serial;	// moves at every reply taken, so a screen knows it is new
	uint8_t kind;		// YSF_WX_DX, _CONNECT, _DISCONNECT or _ALL: what the node answered
	bool connected;		// the node is in a room
	char node_id[6], node_call[11], node_name[15];
	char room_id[6], room_name[17];	// "" when the node is in no room
	bool search;		// the list is a search's result
	uint8_t rooms;		// rooms on this page
	uint16_t rooms_total;	// rooms the node knows (a search: the matches)
	ysf_wx_room_t room[YSF_WX_ROOMS];
} ysf_wx_t;

// A reply being received: the bytes of a data transmission's frames in order, parsed as they come. The caller's memory
typedef struct {
	bool on;		// a data transmission is being received
	bool broken;		// a frame was lost: this reply is dropped, no part of it shown
	uint8_t bn, blk;	// the block number last heard, and the blocks counted (BN is two bits)
	uint16_t pos;		// bytes taken so far
	uint8_t sum, prev;	// their byte sum, and the last byte taken
	uint16_t end;		// where a checked end marker was, + 1; 0 for none
	uint8_t hdr[YSF_WX_HDR];	// the reply's first bytes
	uint8_t rec[50];	// the room entry being filled
	ysf_wx_t out;		// what it is parsed into; it keeps the last reply, list too
} ysf_wx_rx_t;

void ysf_wx_rx_begin(ysf_wx_rx_t *r);
// A frame of a data transmission: its FN, BN and FT, the two 20-byte channels (ok bit 0: the first decoded, bit 1 the
// second), and whether it is the transmission's last. True when the reply is whole
bool ysf_wx_rx_frame(ysf_wx_rx_t *r, uint8_t fn, uint8_t bn, uint8_t ft, const uint8_t c1[20], const uint8_t c2[20],
		     uint8_t ok);
// The reply is over (a terminator, or rx_frame said so): true, and r->out filled (its serial not moved), when it
// parsed as a node's reply
bool ysf_wx_rx_end(ysf_wx_rx_t *r);

#endif
