#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Build the vocoder for the web voice pack builder: core/mbe's full-rate codec for WebAssembly (imbe_wasm.c), from
the sources imbe_tool is built from (voicepack.vocoder_sources). Needs clang with the wasm32 target and wasm-ld; no C
library, since the codec is fixed point and wasm/string.c gives the three functions it uses.

  python3 tools/voice/imbe_wasm.py [--out build/voice/imbe.wasm]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import voicepack as vp  # noqa: E402

OUT = vp.BUILD_DIR / "imbe.wasm"
FLAGS = ["--target=wasm32", "-O2", "-ffreestanding", "-nostdlib", "-Wall", "-Wextra", "-Werror",
	 "-I", str(HERE / "wasm"), "-I", str(vp.ROOT / "core" / "mbe"), "-I", str(vp.ROOT / "core")]


def clang():
	return shutil.which("clang")


def build(out=OUT):
	"""Build out unless it is newer than every source; return its path. Raises RuntimeError without clang."""
	out = Path(out)
	srcs = [HERE / "imbe_wasm.c"] + vp.vocoder_sources()
	deps = srcs + vp.vocoder_headers() + [HERE / "wasm" / "string.c", HERE / "wasm" / "string.h", Path(__file__)]
	if out.exists() and out.stat().st_mtime >= max(d.stat().st_mtime for d in deps):
		return out
	cc = clang()
	if not cc:
		raise RuntimeError("the WebAssembly vocoder needs clang (with the wasm32 target) and wasm-ld")
	out.parent.mkdir(parents=True, exist_ok=True)
	with tempfile.TemporaryDirectory() as d:
		objs = []
		for i, src in enumerate([HERE / "wasm" / "string.c"] + srcs):
			obj = Path(d) / f"{i}.o"
			extra = ["-fno-builtin"] if src.parent.name == "wasm" else []
			r = subprocess.run([cc] + FLAGS + extra + ["-c", str(src), "-o", str(obj)], capture_output=True, text=True)
			if r.returncode:
				raise RuntimeError(f"compiling {src.name} failed:\n{r.stderr}")
			objs.append(str(obj))
		# no entry point: the page calls the exports; the stack is the default 64 KB, ample for one frame
		r = subprocess.run([cc, "--target=wasm32", "-nostdlib", "-Wl,--no-entry", "-Wl,--strip-all", "-o", str(out)]
				   + objs, capture_output=True, text=True)
		if r.returncode:
			raise RuntimeError("linking imbe.wasm failed:\n" + r.stderr)
	return out


def main():
	ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	ap.add_argument("--out", default=str(OUT), help="where to write the .wasm (default %(default)s)")
	try:
		out = build(ap.parse_args().out)
	except RuntimeError as e:
		sys.exit(str(e))
	print(f"{out}: {out.stat().st_size} bytes")


if __name__ == "__main__":
	main()
