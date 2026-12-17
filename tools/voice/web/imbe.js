// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
//
// The web voice pack builder's vocoder (docs/dev/voice-pack-web.md): imbe.wasm, built by tools/voice/imbe_wasm.py,
// with imbe_tool's interface: 8 kHz 16-bit little-endian PCM in, 11-byte frames out, and back. A last part frame of
// PCM is padded with silence, as imbe_tool pads it. voicepack.use_vocoder takes encode and decode
//
//   const { encode, decode } = await loadVocoder("imbe.wasm");	// a URL, or the file's bytes

const FRAME_BYTES = 11, PCM_BYTES = 320;	// one 20 ms frame: 160 samples

export async function loadVocoder(source) {
	const bytes = typeof source === "string" ? await (await fetch(source)).arrayBuffer() : source;
	const { instance } = await WebAssembly.instantiate(bytes, {});
	const e = instance.exports;
	const mem = () => new Uint8Array(e.memory.buffer);

	function encode(pcm) {
		const out = new Uint8Array(Math.ceil(pcm.length / PCM_BYTES) * FRAME_BYTES);
		e.imbe_wasm_enc_init();
		for (let i = 0, o = 0; i < pcm.length; i += PCM_BYTES, o += FRAME_BYTES) {
			const m = mem(), at = e.imbe_wasm_pcm();
			m.fill(0, at, at + PCM_BYTES);
			m.set(pcm.subarray(i, Math.min(i + PCM_BYTES, pcm.length - pcm.length % 2)), at);
			e.imbe_wasm_enc();
			out.set(mem().subarray(e.imbe_wasm_frame(), e.imbe_wasm_frame() + FRAME_BYTES), o);
		}
		return out;
	}

	function decode(frames) {
		const n = Math.floor(frames.length / FRAME_BYTES), out = new Uint8Array(n * PCM_BYTES);
		e.imbe_wasm_dec_init();
		for (let i = 0; i < n; i++) {
			mem().set(frames.subarray(i * FRAME_BYTES, (i + 1) * FRAME_BYTES), e.imbe_wasm_frame());
			e.imbe_wasm_dec();
			out.set(mem().subarray(e.imbe_wasm_pcm(), e.imbe_wasm_pcm() + PCM_BYTES), i * PCM_BYTES);
		}
		return out;
	}

	return { encode, decode };
}
