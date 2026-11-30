# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Package rfoundry, the command line tool, as one executable for Windows.

  tools/rfoundry/package.py --version v26.12.1-bi4aoq [--out dist]

The same rfoundry the window runs, with no window: flash, probe, key, merge, font, log and the rest, from a terminal.
One file, no Python to install. The USB stack is bundled the way the window's payload gets it (docs/dev/flasher-gui.md):
pyusb picks its backend by name, and libusb-package carries the DLL dfu.backend() loads by path, so neither is on
PyInstaller's import graph.

Why a terminal tool at all: `rfoundry log --save` reads a radio's crash record into a file a bug report can carry, and
that is the one thing a user with a rebooting radio needs to do. It also covers every other command for an owner who
would rather type one line than click through a window.
"""
import argparse
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PKG = os.path.join(ROOT, "tools", "rfoundry")


def fail(msg):
    print("package-rfoundry: %s" % msg, file=sys.stderr)
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--version", required=True, help="the version the executable reports")
    ap.add_argument("--out", default=os.path.join(ROOT, "dist"), help="where the executable goes (default dist)")
    ap.add_argument("--name", help="the executable's name (default rfoundry-<version>-windows-x86_64)")
    ap.add_argument("--no-build", action="store_true", help="only check what would be packaged")
    a = ap.parse_args(argv)

    # The window's payload needs these too, and a build without them finds no radio at all (only then it says so).
    missing = [m for m in ("usb", "libusb_package", "serial") if importlib.util.find_spec(m) is None]
    if missing:
        return fail("this Python has no %s: the executable would not find a radio. Install rfoundry's requirements "
                    "first (tools/rfoundry/pyproject.toml: pyusb, libusb-package, pyserial)" % ", ".join(missing))
    if a.no_build:
        print("package-rfoundry: %s, %s" % (a.version, PKG))
        return 0

    name = a.name or "rfoundry-%s-windows-x86_64" % a.version
    work = os.path.join(ROOT, "build", "rfoundry-exe")
    os.makedirs(work, exist_ok=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--onefile", "--clean", "--noconfirm",
           "--name", name, "--distpath", a.out, "--workpath", work, "--specpath", work,
           "--paths", PKG,
           # rfoundry loads these by file path (serialflash.tool); bundled as modules, importlib finds them when the
           # checkout does not exist inside the onefile payload.
           "--paths", os.path.join(ROOT, "stub"),
           "--paths", os.path.join(ROOT, "tools"),
           "--hidden-import", "stubtool",
           "--hidden-import", "serial_loader",
           "--hidden-import", "hrc7000_codec",
           # the radio itself
           "--hidden-import", "usb",
           "--hidden-import", "usb.backend.libusb1",
           "--hidden-import", "usb.core",
           "--hidden-import", "usb.util",
           "--hidden-import", "libusb_package",
           "--hidden-import", "serial",
           "--hidden-import", "serial.tools.list_ports",
           "--collect-binaries", "libusb_package",
           # package data read from disk: the board registry and the codec maps
           "--add-data", "%s%s%s" % (os.path.join(PKG, "rfoundry", "registry.json"), os.pathsep, "rfoundry"),
           "--add-data", "%s%s%s" % (os.path.join(PKG, "rfoundry", "codec_maps"), os.pathsep, "rfoundry/codec_maps"),
           # a console program: its output is the point
           os.path.join(PKG, "rfoundry", "__main__.py")]
    print("package-rfoundry: writing %s" % name)
    r = subprocess.run(cmd)
    if r.returncode != 0:
        return fail("PyInstaller failed (%d)" % r.returncode)
    exe = os.path.join(a.out, name + (".exe" if sys.platform == "win32" else ""))
    if not os.path.isfile(exe):
        return fail("%s was not written" % exe)
    print("package-rfoundry: %s (%.1f MB)" % (exe, os.path.getsize(exe) / 1e6))
    return 0


if __name__ == "__main__":
    sys.exit(main())
