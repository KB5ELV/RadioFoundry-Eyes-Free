#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Build the standalone Windows EXE and portable ZIP. See docs/dev/voice-languages.md."""
from importlib import metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import voicepack as vp

NAME = "RadioFoundryVoiceBuilder"
OUT = ROOT / "build/voice-windows"


def python_license():
	"""Python's LICENSE.txt: beside python.exe on Windows, in lib/python3.x elsewhere"""
	base = Path(sys.base_prefix)
	for path in (base / "LICENSE.txt", base / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "LICENSE.txt"):
		if path.is_file():
			return path
	raise RuntimeError("Python's LICENSE.txt was not found; use a python.org or setup-python build.")


def notices(dest, packages=("numpy", "wxPython", "pywin32", "pyinstaller")):
	"""The licenses of everything bundled, into dest: the app's own and each package's from its wheel"""
	for name in ("LICENSE", "AUTHORS", "tools/voice/README.txt"):
		shutil.copy(ROOT / name, dest)
	licenses = dest / "licenses"
	licenses.mkdir()
	shutil.copy(ROOT / "LICENSES/ISC.txt", licenses)
	shutil.copy(python_license(), licenses / "Python.txt")
	# The pySerial 3.5 wheel omits its BSD notice. Use the project's BSD template and the upstream attribution.
	bsd = (ROOT / "LICENSES/BSD-3-Clause.txt").read_text(encoding="utf-8")
	(licenses / "pyserial.txt").write_text(bsd.replace("<year> <owner>.", "2001-2020 Chris Liechti <cliechti@gmx.net>\n"
						       "All Rights Reserved."), encoding="utf-8")
	for name in packages:
		dist = metadata.distribution(name)
		folder = licenses / f"{name}-{dist.version}"
		for item in dist.files:
			if item.parts[0].endswith(".dist-info") and item.name.lower().startswith(("license", "copying")):
				path = folder.joinpath(*item.parts[1:])
				path.parent.mkdir(parents=True, exist_ok=True)
				shutil.copyfile(item.locate(), path)
		if not folder.exists():
			raise RuntimeError(f"Install a wheel with license files for {name}.")


def main():
	if sys.platform != "win32":
		sys.exit("Build the Windows application on Windows.")
	OUT.mkdir(parents=True, exist_ok=True)
	work = OUT / "work"
	work.mkdir(exist_ok=True)
	args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--noupx",
		"--name", NAME, "--distpath", str(OUT), "--workpath", str(work), "--specpath", str(work),
		"--paths", "tools", "--paths", "tools/rfoundry", "--paths", "stub",
		"--add-binary", f"{vp.imbe_tool()}:tools/voice"]
	for module in ("stubtool", "f4stub", "serial.tools.list_ports", "win32com.client", "pythoncom", "pywintypes"):
		args.extend(["--hidden-import", module])
	# The builder uses the serial voice command only. Omit the other TTS engines and DFU dependencies.
	for module in ("kokoro", "usb", "libusb_package", "certifi", "serial.tools.list_ports_osx"):
		args.extend(["--exclude-module", module])
	for pattern, folder in (("core/ui/lang/es.po", "core/ui/lang"), ("tools/voice/say.en.txt", "tools/voice"),
				("tools/voice/vocab.en.txt", "tools/voice"), ("tools/voice/translate/*.tsv", "tools/voice/translate"),
				("tools/rfoundry/rfoundry/registry.json", "rfoundry"),
				("tools/rfoundry/rfoundry/codec_maps", "rfoundry/codec_maps")):
		args.extend(["--add-data", f"{ROOT / pattern}:{folder}"])
	env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "cache"))
	app = OUT / NAME
	subprocess.run(args + ["--onedir", "tools/voice_builder.py"], check=True, cwd=ROOT, env=env)
	notices(app)
	print(shutil.make_archive(str(app), "zip", OUT, NAME), flush=True)

	# Embed the same notices in the standalone executable without including the directory build itself.
	for name in ("LICENSE", "AUTHORS", "README.txt", "licenses"):
		folder = name if (app / name).is_dir() else "."
		args.extend(["--add-data", f"{app / name}:{folder}"])
	subprocess.run(args + ["--onefile", "tools/voice_builder.py"], check=True, cwd=ROOT, env=env)
	print(app.with_suffix(".exe"))


if __name__ == "__main__":
	main()
