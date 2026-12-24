// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Text to voice pack entries (docs/spec/voice-prompts.md 3.1, 4): what the screen shows, said with the pack's
// recordings. A pack is keyed by a hash of the normalized text an entry speaks; text with no entry of its own is said
// word by word from the vocabulary every pack carries (numbers, letters, units, radio words), and anything else spelled.
//
// Pure: the pack is reached through a lookup callback, so the host tests run this without flash or audio.
#ifndef RADIO_VOICE_TEXT_H
#define RADIO_VOICE_TEXT_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// The key text is looked up by (voice-prompts.md 3.1): ASCII lower case, runs of white space as one space, ends
// trimmed, and trailing ':' '.' '>' and '...' (U+2026) dropped. tools/voicepack.py normalize() is the same
size_t voice_normalize(const char *s, char *out, size_t cap);
// FNV-1a, 32 bits, of len bytes
uint32_t voice_hash(const char *s, size_t len);
// The key's hash for text as the screen shows it: voice_normalize, then voice_hash
uint32_t voice_key(const char *s);

// The pack's entry for a hash: its index word (bits 0-19 the first frame, 20-31 the count), false when the pack has
// no such entry
typedef bool (*voice_lookup_t)(uint32_t hash, uint32_t *word, void *ctx);

// A Latin-1 letter without its accent, in upper case ('\xF3' is 'O'); 0 for one with no plain letter; any other
// character as it is
char voice_unaccent(char c);

typedef struct {
	bool phonetic;		// letters spelled with the phonetic alphabet (Alfa, Bravo) where the pack has it
} voice_text_opts_t;

// The entries that say s, in order, into out (up to max); the count written. A text the pack has whole is one entry;
// otherwise each word: a number read as a number ("72": seventy two, "438.500": four three eight point five), a word
// the pack has, a letter-digit mix (a callsign) or an unknown word spelled character by character, an accented letter as
// the plain one. Characters with no entry are skipped
size_t voice_text_resolve(const char *s, const voice_text_opts_t *o, voice_lookup_t lookup, void *ctx, uint32_t *out,
			  size_t max);

#endif
