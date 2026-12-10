<!-- SPDX-License-Identifier: MIT -->

# The flasher window

One window, one executable: it carries a release's images, finds the radio, and runs the same code as `rfoundry`
to write it. What a radio owner sees is in [Installing](../../docs/user/02-installing.md) and on the release page;
this page is how to build it.

`package.py` writes the `BUILD.py` the window reads and runs PyInstaller over `__main__.py`. It needs PySide6,
PyInstaller, and rfoundry's own requirements (pyusb, libusb-package, pyserial). The `--font` and `--pinyin` blobs
add the "Write the glyphs" step; without them the window flashes images and offers no glyph button.

The build names the executable after the platform it runs on: `-windows-x86_64` on Windows, `-linux-x86_64` on
Linux, `-macos-...` on macOS.

## Windows

The release pack is built on Windows:

```
python tools/flasher_gui/package.py --board <image ids> --version <tag> --dist <release images> \
    --out <pack dir> --font build/cjk.bin --pinyin build/pinyin.bin
```

## Linux

Build on Ubuntu 22.04, the glibc the release's `rfoundry` Linux binary is built against, so one binary runs on
22.04 and newer:

```
docker run --rm -v "$PWD:/src" ubuntu:22.04 bash -lc '
  apt-get update -qq && apt-get install -y -qq python3 python3-venv &&
  python3 -m venv /v && /v/bin/pip install -q PySide6 PyInstaller pyusb libusb-package pyserial &&
  cd /src && /v/bin/python tools/flasher_gui/package.py --board <image ids> --version <tag> \
    --dist <release images> --out <pack dir> --font build/cjk.bin --pinyin build/pinyin.bin'
```

The window needs a desktop with X11 or Wayland. On distributions older than about 2023 install the Qt xcb
library (`libxcb-cursor0` on Debian and Ubuntu) if Qt reports a missing platform plugin. The radio needs no
driver on Linux; a serial port that this user may not open is fixed by the udev rule `rfoundry probe` prints, or
by joining the `dialout` group.
