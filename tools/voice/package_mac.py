#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Build the macOS app (RadioFoundry Voice Builder.app) and its ZIP, for the processor of the Mac it runs on. See
docs/dev/voice-languages.md. The app is signed ad hoc only, as PyInstaller signs it: macOS asks before the first
start (docs/user/17b-voice-prompts.md)."""
import os
import platform
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "voice"))
import voicepack as vp  # noqa: E402
from package_windows import notices  # noqa: E402

NAME = "RadioFoundry Voice Builder"
OUT = ROOT / "build/voice-mac"
ARCH = {"arm64": "apple-silicon", "x86_64": "intel"}


def main():
	if sys.platform != "darwin":
		sys.exit("Build the Mac application on a Mac.")
	arch = ARCH.get(platform.machine(), platform.machine())
	if OUT.exists():
		shutil.rmtree(OUT)
	work = OUT / "work"
	work.mkdir(parents=True)
	notes = OUT / "notices"
	notes.mkdir()
	notices(notes, ("numpy", "wxPython", "pyobjc-core", "pyobjc-framework-Cocoa", "pyinstaller"),
		"tools/voice/README-mac.txt")
	args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
		"--name", NAME, "--osx-bundle-identifier", "org.radiofoundry.voicebuilder",
		"--distpath", str(OUT), "--workpath", str(work), "--specpath", str(work),
		"--paths", "tools", "--paths", "tools/rfoundry", "--paths", "stub",
		"--add-binary", f"{vp.imbe_tool()}:tools/voice"]
	# Foundation and AppKit are imported inside functions (App Nap, VoiceOver announcements), out of the analysis' sight
	for module in ("stubtool", "f4stub", "serial_loader", "serial.tools.list_ports", "Foundation", "AppKit"):
		args.extend(["--hidden-import", module])
	# The builder uses the serial voice command and macOS's own voices. Omit the other engines and DFU dependencies.
	for module in ("kokoro", "usb", "libusb_package", "certifi", "serial.tools.list_ports_windows"):
		args.extend(["--exclude-module", module])
	for pattern, folder in (("core/ui/lang/es.po", "core/ui/lang"), ("tools/voice/say.en.txt", "tools/voice"),
				("tools/voice/vocab.en.txt", "tools/voice"), ("tools/voice/translate/*.tsv", "tools/voice/translate"),
				("tools/rfoundry/rfoundry/registry.json", "rfoundry"),
				("tools/rfoundry/rfoundry/codec_maps", "rfoundry/codec_maps")):
		args.extend(["--add-data", f"{ROOT / pattern}:{folder}"])
	for item in notes.iterdir():
		args.extend(["--add-data", f"{item}:{item.name if item.is_dir() else '.'}"])
	env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"))
	subprocess.run(args + ["tools/voice_builder.py"], check=True, cwd=ROOT, env=env)
	app = OUT / f"{NAME}.app"
	# The ZIP holds one folder, as the Windows one does: the app beside README.txt, LICENSE, AUTHORS and licenses/.
	# ditto keeps the bundle's symbolic links and its ad hoc signature, which a plain copy or zip would break
	folder = OUT / "package" / NAME
	folder.mkdir(parents=True)
	subprocess.run(["ditto", str(app), str(folder / app.name)], check=True)
	for item in notes.iterdir():
		(shutil.copytree if item.is_dir() else shutil.copy)(item, folder / item.name)
	zip_path = OUT / f"RadioFoundryVoiceBuilder-mac-{arch}.zip"
	subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(folder), str(zip_path)], check=True)
	print(app)
	print(zip_path)


if __name__ == "__main__":
	main()
