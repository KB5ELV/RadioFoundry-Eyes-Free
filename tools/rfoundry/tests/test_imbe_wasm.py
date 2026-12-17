# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The web voice pack builder's vocoder (tools/voice/imbe_wasm.py, tools/voice/web/imbe.js) gives imbe_tool's frames
and speech byte for byte. Needs clang with the wasm32 target and Node; skipped without them"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "voice"))
import voicepack  # noqa: E402
import imbe_wasm  # noqa: E402

RUN = """
import { readFileSync, writeFileSync } from "node:fs";
import { loadVocoder } from %s;
const [wasm, mode, src, dst] = process.argv.slice(2);
const v = await loadVocoder(readFileSync(wasm));
writeFileSync(dst, v[mode](new Uint8Array(readFileSync(src))));
"""


def wasm_target():
    cc = imbe_wasm.clang()
    if not cc or not shutil.which("wasm-ld"):
        return False
    r = subprocess.run([cc, "-print-targets"], capture_output=True, text=True)
    return "wasm32" in r.stdout


@unittest.skipUnless(shutil.which("node") and wasm_target(), "needs Node and clang with the wasm32 target")
class WasmVocoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import numpy as np
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.wasm = imbe_wasm.build(d / "imbe.wasm")
        cls.run_js = d / "run.mjs"
        cls.run_js.write_text(RUN % repr((ROOT / "tools/voice/web/imbe.js").as_uri()))
        x = voicepack.to_8k(*voicepack.read_wav(ROOT / "tests/data/voice/ten_second_countdown.wav"))
        # an odd tail of 50 samples: the last frame is padded with silence, as imbe_tool pads it
        cls.pcm = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2").tobytes()[:-220]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def node(self, mode, data):
        d = Path(self.tmp.name)
        (d / "in").write_bytes(data)
        subprocess.run(["node", str(self.run_js), str(self.wasm), mode, str(d / "in"), str(d / "out")], check=True)
        return (d / "out").read_bytes()

    def test_no_imports(self):
        r = subprocess.run(["node", "-e", "const m = new WebAssembly.Module(require('fs').readFileSync(%r));"
                            "console.log(WebAssembly.Module.imports(m).length)" % str(self.wasm)],
                           capture_output=True, text=True, check=True)
        self.assertEqual(r.stdout.strip(), "0")

    def test_encode_matches_imbe_tool(self):
        ref = voicepack.tool_encode(self.pcm)
        self.assertGreater(len(ref), 400 * voicepack.FRAME_BYTES)
        self.assertEqual(self.node("encode", self.pcm), ref)

    def test_decode_matches_imbe_tool(self):
        frames = voicepack.tool_encode(self.pcm)
        self.assertEqual(self.node("decode", frames), voicepack.tool_decode(frames))


if __name__ == "__main__":
    unittest.main()
