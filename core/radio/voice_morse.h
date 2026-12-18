// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// Voice prompts keyed as Morse code (CONFIG_VOICE_CW, docs/spec/voice-prompts.md 14): the text a prompt says, as the
// characters Morse code has. Pure: the host tests run it without audio.
#ifndef RADIO_VOICE_MORSE_H
#define RADIO_VOICE_MORSE_H
#include <stddef.h>

// The longest text voice_morse_text writes, its NUL included: longer is cut at a word
#define VOICE_MORSE_TEXT_MAX	96u

// s, as the screen shows it, into out (cap bytes, NUL included) as Morse text: upper case letters, digits and the
// punctuation morse_code has, words one space apart. A Latin-1 letter loses its accent (É: E); any other character
// is left out, and control codes and icons part words. A number's zeros at the end of its decimals are dropped, as an
// operator reads a frequency (438.500: 438.5). The radio's own words go as the abbreviations operators use (power:
// PWR, channel: CH, the table in voice_morse.c), and the name of a character the text editor says as the character
// itself (comma: ","). The length written, 0 for nothing to key
size_t voice_morse_text(const char *s, char *out, size_t cap);

#endif
