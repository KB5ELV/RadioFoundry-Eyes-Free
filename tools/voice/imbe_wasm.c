// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
//
// The vocoder for the web voice pack builder (docs/dev/voice-pack-web.md): core/mbe's full-rate codec, as imbe_tool
// runs it, built for WebAssembly by imbe_wasm.py. One 20 ms frame a call: the page writes 160 samples to
// imbe_wasm_pcm() and calls imbe_wasm_enc(), which leaves 11 bytes at imbe_wasm_frame(); imbe_wasm_dec() goes the
// other way. Each _init starts a new stream, as a new run of imbe_tool does
#include <stdint.h>
#include <string.h>

#include "imbe.h"
#include "mbe_est.h"

#define EXPORT(name)	__attribute__((export_name(#name)))

static int16_t pcm[MBE_FRAME_LEN];
static uint8_t frame[IMBE_BYTES];

static imbe_state_t qs;
static mbe_est_state_t est;
static mbe_params_t ep;
static int32_t ebuf[MBE_BUF_WORDS];
static imbe_enc_mem_t em = { &qs, &est, &ep, ebuf };

static imbe_dec_state_t ds;
static mbe_params_t dp;
static mbe_state_t ms;
static mbe_frame_t prev, cur;
static int32_t dbuf[MBE_BUF_WORDS];
static imbe_mem_t dm = { &ds, &dp, { &ms, &prev, &cur, dbuf } };

EXPORT(imbe_wasm_pcm) int16_t *imbe_wasm_pcm(void) { return pcm; }
EXPORT(imbe_wasm_frame) uint8_t *imbe_wasm_frame(void) { return frame; }

EXPORT(imbe_wasm_enc_init) void imbe_wasm_enc_init(void) { imbe_enc_init(&em); }
EXPORT(imbe_wasm_enc) void imbe_wasm_enc(void) { imbe_enc_frame(&em, pcm, frame); }

EXPORT(imbe_wasm_dec_init) void imbe_wasm_dec_init(void) { imbe_dec_init(&dm); }
EXPORT(imbe_wasm_dec) void imbe_wasm_dec(void) { imbe_dec_frame(&dm, frame, 0, pcm); }
