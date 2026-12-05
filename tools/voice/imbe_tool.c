// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The full-rate vocoder of core/mbe on the host, for tools/voicepack.py (docs/spec/voice-prompts.md 7).
//
//   imbe_tool enc < speech.s16 > frames.imbe	8 kHz 16-bit little endian mono in, 11-byte frames out (one per 160
//						samples; a short last block is padded with silence)
//   imbe_tool dec < frames.imbe > speech.s16	frames in, what the radio's decoder plays out
//
// Built by voicepack.py with the host's C compiler: cc -O2 -I core/mbe -I core -o imbe_tool imbe_tool.c
// core/mbe/imbe*.c core/mbe/mbe_*.c -lm (the full-rate codec, as tests/host/Makefile builds it)
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "imbe.h"
#include "mbe_est.h"

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

static int encode(void)
{
	static imbe_state_t qs;
	static mbe_est_state_t est;
	static mbe_params_t p;
	static int32_t buf[MBE_BUF_WORDS];
	imbe_enc_mem_t m = { &qs, &est, &p, buf };
	int16_t pcm[MBE_FRAME_LEN];
	uint8_t le[2 * MBE_FRAME_LEN], out[IMBE_BYTES];
	size_t n;

	imbe_enc_init(&m);
	while ((n = fread(le, 1, sizeof le, stdin)) > 0) {
		memset(pcm, 0, sizeof pcm);
		for (size_t i = 0; i + 1 < n; i += 2)
			pcm[i / 2] = (int16_t)(le[i] | le[i + 1] << 8);
		imbe_enc_frame(&m, pcm, out);
		if (fwrite(out, 1, IMBE_BYTES, stdout) != IMBE_BYTES)
			return 1;
	}
	return 0;
}

static int decode(void)
{
	static imbe_dec_state_t ds;
	static mbe_params_t dp;
	static mbe_state_t ms;
	static mbe_frame_t prev, cur;
	static int32_t buf[MBE_BUF_WORDS];
	imbe_mem_t m = { &ds, &dp, { &ms, &prev, &cur, buf } };
	uint8_t in[IMBE_BYTES], le[2 * MBE_FRAME_LEN];
	int16_t pcm[MBE_FRAME_LEN];

	imbe_dec_init(&m);
	while (fread(in, 1, IMBE_BYTES, stdin) == IMBE_BYTES) {
		imbe_dec_frame(&m, in, 0, pcm);
		for (int i = 0; i < MBE_FRAME_LEN; i++) {
			le[2 * i] = (uint8_t)(pcm[i] & 0xFF);
			le[2 * i + 1] = (uint8_t)((uint16_t)pcm[i] >> 8);
		}
		if (fwrite(le, 1, sizeof le, stdout) != sizeof le)
			return 1;
	}
	return 0;
}

int main(int argc, char **argv)
{
#ifdef _WIN32
	_setmode(_fileno(stdin), _O_BINARY);
	_setmode(_fileno(stdout), _O_BINARY);
#endif
	if (argc == 2 && !strcmp(argv[1], "enc"))
		return encode();
	if (argc == 2 && !strcmp(argv[1], "dec"))
		return decode();
	fprintf(stderr, "usage: imbe_tool enc|dec < in > out\n");
	return 2;
}
