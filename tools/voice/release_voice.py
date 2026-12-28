#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Build and package the voice firmware of every radio with a voice build: each board.toml whose [ci] extra has an
entry named "voice", built with that entry's switches, once for each value of each of its [[build_options]]. Each
image goes through tools/release.py, so it gets its .json and its SHA256SUMS line, as a release's images do.

  python3 tools/voice/release_voice.py --version main-voice4 [--toolchain arm] [--out build/voice-release]
                                       [--run tools/docker/csky-toolchain/run.sh]

--toolchain picks the boards built with that toolchain (tools/boards.py list); --run runs each make through a
command, as the C-SKY image's run.sh. The .github/workflows/voice-firmware.yml workflow runs it for each toolchain.
"""
import argparse
import glob
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def voice_make(board):
	"""The voice entry's make arguments, or None for a board without one"""
	with open(ROOT / "boards" / board / "board.toml", "rb") as f:
		toml = tomllib.load(f)
	for extra in toml.get("ci", {}).get("extra", []):
		if extra.get("name") == "voice":
			return list(extra["make"]), toml.get("build_options", [])
	return None, []


def variants(options):
	"""The builds of one board: the default (no option), then each other value of each build option"""
	out = [[]]
	for opt in options:
		for value in opt["values"][1:]:
			out.append([f"{opt['name']}={value['id']}"])
	return out


def boards(toolchain):
	args = [sys.executable, str(ROOT / "tools/boards.py"), "list"] + (["--toolchain", toolchain] if toolchain else [])
	return subprocess.run(args, check=True, capture_output=True, text=True, cwd=ROOT).stdout.split()


def main():
	ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
	ap.add_argument("--version", required=True, help="the version in the file names, e.g. main-voice4")
	ap.add_argument("--toolchain", help="only the boards built with this toolchain (arm, csky)")
	ap.add_argument("--out", default=str(ROOT / "build/voice-release"))
	ap.add_argument("--run", default="", help="a command to run each make through (the C-SKY image's run.sh)")
	ap.add_argument("--jobs", default=str(os.cpu_count() or 2))
	args = ap.parse_args()
	run = shlex.split(args.run)
	out = Path(args.out)
	out.mkdir(parents=True, exist_ok=True)
	built = 0
	for board in boards(args.toolchain):
		make, options = voice_make(board)
		if make is None:
			continue
		for option in variants(options):
			name = board + "".join("-" + o.split("=", 1)[1] for o in option)
			build = f"build/voice-{name}"
			cmd = run + ["make", "-s", f"-j{args.jobs}", f"BOARD={board}", f"BUILD={build}"] + make + option
			r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
			log = r.stdout + r.stderr
			(out / f"{name}.log").write_text(log)
			warnings = log.count("warning:")
			if r.returncode or warnings:
				sys.exit(f"{name}: the build {'failed' if r.returncode else f'has {warnings} warnings'}; see {name}.log")
			config = subprocess.run(run + ["make", "-s", f"BOARD={board}", f"BUILD={build}", "print-config"]
						+ make + option, cwd=ROOT, check=True, capture_output=True, text=True).stdout
			features = ",".join(w.split("=", 1)[0] for w in config.split() if w.endswith("=y"))
			bins = [b for b in glob.glob(str(ROOT / build / "rfoundry_*.bin"))
				if not b.endswith(("_codec.bin", "_install.bin"))]
			if len(bins) != 1:
				sys.exit(f"{name}: expected one image in {build}, found {len(bins)}")
			rel = [sys.executable, str(ROOT / "tools/release.py"), "--board", board, "--version", args.version,
			       "--bin", bins[0], "--out", str(out), "--features", features]
			for o in option:
				rel += ["--build-option", o]
			subprocess.run(rel, cwd=ROOT, check=True)
			size = [line.strip() for line in log.splitlines() if line.strip().startswith(("FLASH:", "RAM:"))]
			print(f"{name}: {'; '.join(size)}")
			shutil.rmtree(ROOT / build, ignore_errors=True)
			built += 1
	if not built:
		sys.exit("no board with a voice build" + (f" on the {args.toolchain} toolchain" if args.toolchain else ""))


if __name__ == "__main__":
	main()
