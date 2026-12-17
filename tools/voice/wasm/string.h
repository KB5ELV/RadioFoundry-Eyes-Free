// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
//
// The C library core/mbe needs, for its WebAssembly build (imbe_wasm.c): it is fixed point and uses only these
#ifndef RFOUNDRY_WASM_STRING_H
#define RFOUNDRY_WASM_STRING_H
#include <stddef.h>

void *memset(void *dst, int c, size_t n);
void *memcpy(void *restrict dst, const void *restrict src, size_t n);
void *memmove(void *dst, const void *src, size_t n);

#endif
