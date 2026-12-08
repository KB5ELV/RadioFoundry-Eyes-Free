// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Voice prompts (CONFIG_VOICE, docs/spec/voice-prompts.md): text said from the voice pack `rfoundry voice write` put in
// the flash map's voice area, decoded with the full-rate MBE decoder (core/mbe) and played through the beep engine's
// stream, so prompts and beeps never fight over the speaker.
//
// Threading, chosen so no flash access is in the radio task (an erase on the data flash takes up to 400 ms, and the
// radio task must never wait for one):
//   UI task:    voice_say / voice_stop queue text; voice_poll (every UI pass) finds the pack, checks its CRC, looks the
//               text up and reads its frames ahead into a ring, all under the storage lock
//   radio task: voice_service starts the beep engine's stream while there is something to say, and silences prompts
//               while the radio transmits
//   audio:      voice_mix decodes one frame a block into the speaker block, received audio under it 12 dB down
// Each handoff has one producer and one consumer (indices and sequence counters, no locks).
#ifndef RADIO_VOICE_H
#define RADIO_VOICE_H
#include <stdbool.h>
#include <stdint.h>
#include "config.h"

typedef struct {
	uint32_t said;		// texts queued (voice_say)
	uint32_t entries;	// pack entries played
	uint32_t missing;	// texts with nothing in the pack to say them (no entry, no word, no letter)
	uint32_t frames;	// frames decoded
	uint32_t underruns;	// blocks with an entry under way and no frame read ahead
	uint32_t stops;		// voice_stop and transmissions that cut speech
	uint32_t last_hash;	// the key of the last text queued (voice_key)
	uint16_t keys;		// the pack's keys, 0 without a pack
	uint8_t pack;		// voice_pack_state_t
} voice_stats_t;

typedef enum {
	VOICE_PACK_UNREAD,	// not looked at yet
	VOICE_PACK_NONE,	// no voice area, or nothing that is a pack in it
	VOICE_PACK_CHECKING,	// a pack's header is good, its CRC being checked
	VOICE_PACK_OK,		// ready
	VOICE_PACK_BAD,		// its CRC or its index is wrong: rewrite it (rfoundry voice write)
} voice_pack_state_t;

#if CONFIG_VOICE
// UI task. Queue text to say after what is queued (false: no usable pack, or the queue is full)
bool voice_say(const char *text);
// UI task. Drop what is queued and stop what is playing: a key press, so speech never lags the operator
void voice_stop(void);
// UI task, every pass: the pack, the lookups and the reading ahead
void voice_poll(void);
// UI task: forget the pack and look at the voice area again at the next voice_poll (a new pack written, the tests)
void voice_rescan(void);

// UI task: read the pack from the next voice_poll on. Until the first call the pack is not touched: the radio starts
// without reading the voice area (a check of an MD-UV380 with a pack written stopped its USB link at start-up, cause
// not yet known; this keeps the start-up as it was without a pack until the readout is asked for)
void voice_open(void);
// UI task: spell letters with the phonetic alphabet
void voice_set_phonetic(bool on);
// Any task: a usable pack is in the flash
bool voice_ready(void);
// Radio task, every poll: shared, the DMR voice stream runs and mixes prompts in (as beep_service); quiet, the radio
// transmits (prompts stop); level 1..100 as a beep's
void voice_service(bool shared, bool quiet, uint8_t level);
// Audio side (the beep engine's callbacks): add the prompt's next block, received audio ducked. True while speaking
bool voice_mix(int16_t *spk);
// Any task: something is queued, read ahead or playing
bool voice_busy(void);
void voice_get_stats(voice_stats_t *out);
#else
static inline bool voice_mix(int16_t *spk) { (void)spk; return false; }
static inline bool voice_busy(void) { return false; }
#endif

#endif
