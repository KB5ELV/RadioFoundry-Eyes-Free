# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The issues this fork files on itself, one body per entry.

tools/flasher_gui/file_issues.py posts them with the GitHub API. They live here rather than only on GitHub so the text is
reviewed like code: an issue that describes a bug is a claim, and it should be in the tree that has the fix next to it.
"state": "closed" marks an issue whose fix is already in this branch; the poster closes it as completed and names the
commit.
"""

ISSUES = [
    {
        "title": "flasher: a --stock file for the wrong radio is refused only after the key is looked for",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
## What happens

`rfoundry flash IMAGE --board mduv380 --stock "MD9600-CSV(2571V5)-V26.45.bin"` ends with:

```
error: the TYT MD-UV380 bootloader needs its 1024-byte key
```

That message is about the key, but the file is the problem. An MD-9600 file is a codec source for the DM-1701 only: its
codec profile is the DM-1701's, not the MD-UV380's. The file can give this radio neither its codec nor its key, so the run
should stop on the file.

Worse, the key message hid a key already saved on this computer (`%APPDATA%\\rfoundry\\keys\\mduv380.key`):
`rfoundry flash --board mduv380 --yes --dry-run` without `--stock` succeeds on the same tree.

## Fix

`cli.check_stock_for_board` runs on `flash` (bootloader and stub routes) and `merge`, before any key is derived. When a
file is another radio's *and* its codec profile is not this radio's, it refuses by name:

```
the stock file is MD9600-CSV(2571V5)-V26.45.bin, TYT MD-9600 firmware: the TYT MD-UV380 can take neither its codec
(md9600-s11v2) nor its bootloader key. Give MD-UV380(CSV)-V19.26.bin (or one of the 41 stock files for it), or save the
key once with `rfoundry key --stock FILE --save` and leave --stock off: refusing
```

A file that gives this radio's codec only (an MD-9600 file on a DM-1701) still passes: that is a supported case.

`cli.stock_board` had the same confusion and called an MD-9600 file "DM-1701 firmware", because a profile's `board` is
the radio whose codec it places, not the radio the file is for. It now names the model in the filename.

Tests: `OtherRadioStock.test_a_file_that_helps_neither_codec_nor_key_is_refused_by_name` and
`test_a_file_for_the_codec_alone_still_passes`.

Fixed in this branch, released in v26.11.5-bi4aoq.
""",
    },
    {
        "title": "flasher: the font step passed --yes to `rfoundry font`, and the payload had no stubtool",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
## What happens

The desktop flasher's 烧字库 button ran:

```
rfoundry font C:\\Users\\...\\_MEI000041402\\cjk.bin --board dm1701 --yes
```

and printed `rfoundry: error: unrecognized arguments: --yes`. `font` declares no `--yes`: it writes the row and verifies
it without asking, and argparse rejects an argument a subcommand does not declare.

The same run would have failed one step later anyway. `serialflash.tool` loads `stubtool` **by file path**, so
PyInstaller's import graph never saw it and the onefile payload had no `stub/` at all.

## Fix

- The window no longer passes `--yes` to `font`.
- `package.py` adds `--paths stub`, `--paths tools` and `--hidden-import stubtool,serial_loader,hrc7000_codec`, so all
  three tools rfoundry loads by file are in the payload as modules.

Verified against the windowed onefile build: the three tools import from the payload, and `cmd_font`'s dry run reports
180,224 bytes into 0xF40000–0xF6C000, 44 sectors.

The font write has still never run against a radio. That is the next thing a tester should try.

Fixed in this branch, released in v26.11.4-bi4aoq.
""",
    },
    {
        "title": "flasher: the windowed executable died on 'NoneType' object has no attribute 'isatty'",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
## What happens

Double-clicking the flasher crashed before anything reached the radio, with the log stopping at
"deriving the Baofeng DM-1701 bootloader key":

```
AttributeError: 'NoneType' object has no attribute 'isatty'
```

A `--windowed` PyInstaller program has no console, and the interpreter sets `sys.stdin`, `sys.stdout` and `sys.stderr` to
`None`. `cli.py` asks `sys.stdout.isatty()` to decide whether to draw a progress line.

## Fix

`FlashThread.run` installs `_NullInput` (not a tty, reads return "") and `_LogStream` (each write becomes one line in the
log pane) for the length of the run and restores the three in `finally`. The key step gets the same replacement.

Verified by setting all three to `None` in a `--windowed` build: exit code 2 with a real error message, no traceback.

Fixed in this branch, released in v26.11.4-bi4aoq.
""",
    },
    {
        "title": "release: the manifest described the board's default build, not the image being packaged",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
## What happens

`tools/release.py` read a build's switch list with `make print-config` on the board's *default* configuration. An image
built with `CONFIG_LANG_ZH=y CONFIG_CJK_FONT_IN_FLASH=y` was therefore packaged with a manifest saying Chinese is off.

Everything that reads a manifest believed it: the flasher's font step did not appear for a Chinese build, and the web
flasher's update path offered the wrong thing.

## Fix

`--define CONFIG_X=y` on `release.py`, passed to every `make print-*` goal, so the manifest describes the image that was
built. `test_release_define_describes_the_image` checks that `LANG_ZH` lands in `features` and not in `off`.

Fixed in this branch, released in v26.11.3-bi4aoq.
""",
    },
    {
        "title": "dm1701: the boot splash was a fixed second, shorter than the radio's own start-up",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
## What happens

The first screen was drawn a fixed second after reset, before the radio core had run its first poll. The symptoms a
DM-1701 owner reported:

- the first screen shows the wrong channel
- pressing PTT immediately is refused with "DMR modem not running"
- after 15 seconds or so everything is fine on its own

## Fix

`radio_ready()` (core/radio/radio_task.c) is set after the first `radio_sm_poll`, and the splash in core/ui/ui.c waits
for it: at least `CONFIG_SPLASH_MS` (1 s default, DM-1701 2.5 s) and no more than 8 s, so a core that never reports ready
cannot hold the splash forever.

**Still open:** the 15-second symptom has never been explained from the code. Nothing in the tree has a 15-second timer,
timeout or retry on this path, and the window between `tune()` starting the modem and `dmr_begin()` marking it active is
one poll period. If a radio still needs 15 s after this change, the cause is elsewhere and needs a serial log.

Fixed in this branch, released in v26.11.4-bi4aoq.
""",
    },
    {
        "title": "flasher: the window should show each released version and what it changed, offline",
        "labels": ["enhancement"],
        "state": "closed",
        "body": """\
## What

After a crash, the first question a tester asks is "did the new version fix this?". Answering it meant opening a browser
and finding the fork's release page, which is the wrong thing to ask of someone with a radio in bootloader mode.

## Fix

The window has a 更新日志 page: one entry per release (version, title, date, bullets), the release's GitHub URL, and a
button for the fork's full release list. The notes are `flasher_gui/changelog.py`, so the page works with no network.

`package.py` refuses a version that has no entry: `changelog.check_version(--version)` returns non-None when the notes
stop before the version being packaged, so a release cannot ship with a page that ends at the previous one.

Released in v26.11.5-bi4aoq.
""",
    },
    {
        "title": "flasher: the window needs a maintainer line and a state that reads at a glance",
        "labels": ["enhancement"],
        "state": "closed",
        "body": """\
## What

The window said "RadioFoundry 烧录工具" and nothing else about where it came from, and its radio-state line was the same
gray text whether the radio was ready to flash, missing a codec, or the wrong model. The model list showed only the board
name, so a user reporting a crash could not say which build they ran.

## Fix

- The header names the maintainer (BI4AOQ, linked) and says this is an unofficial fork build.
- The window title carries the maintainer and this pack's version.
- The state line is colored: green when the flash can go, amber when something is missing the user can fix, red when
  this build will not go onto this radio.
- The model list shows board, version and git short hash; the subtitle says the same for a single-build pack.
- The 烧字库 button is enabled only when the payload has a font blob and the chosen build reads glyphs from the data
  flash, instead of being on whenever nothing is running.
- The stock-file picker checks the file against the chosen model the moment it is chosen, through rfoundry's own
  `cli.check_stock_for_board`, so the window and the CLI cannot disagree.

Released in v26.11.5-bi4aoq.
""",
    },
    {
        "title": "test: the release --define test needs make, which a Windows host does not have",
        "labels": ["bug"],
        "state": "closed",
        "body": """\
`tools/rfoundry/tests/test_serialflash.py::Command::test_release_define_describes_the_image` spawns `make` through
`tools/release.py`. On Windows without make, `unittest discover -s tools/rfoundry/tests` fails with
`FileNotFoundError: [WinError 2]` instead of skipping.

ci.sh runs the suite in the WSL build, where make exists, so CI never saw it. It now skips with
`@unittest.skipUnless(shutil.which("make"), ...)` on a host without make.

Fixed in this branch, released in v26.11.5-bi4aoq.
""",
    },
    {
        # The write was run on a TYT MD-UV380 on v26.12.6: entered the stub, 0 sectors written (the row held the
        # blob), 44 verified, and the radio reset out of the stub. Issue #15 is closed; this stays as the record.
        "title": "test on a radio: the font write has never run on hardware",
        "labels": ["help wanted"],
        "state": "closed",
        "body": """\
The 烧字库 step (`rfoundry font cjk.bin --board dm1701`) has been checked only as a dry run: 180,224 bytes into
0xF40000–0xF6C000, 44 sectors, every sector read back. It has not written to a radio.

What a tester needs to do:

1. Flash the v26.11.5-bi4aoq DM-1701 build and let the radio boot.
2. With the radio running RadioFoundry and the cable connected, press 烧字库.
3. Let it finish, disconnect, and open a channel whose name has a rare character (an uncommon surname is a good test).
4. Report whether the name drew, and if not, what the log said.

Please don't attach a stock firmware file, a codec, a bootloader key or a flash dump to this issue.
""",
    },
    {
        "title": "test on a radio: Fusion (YSF) is on by default on the DM-1701 and untested there",
        "labels": ["help wanted"],
        "state": "open",
        "body": """\
`CONFIG_YSF` follows `CONFIG_DMR` on the DM-1701 (v26.11.2-bi4aoq onward). The code path is the shared HR_C6000 FM copy
route the same board family uses, which is checked on air on those radios, but not on the DM-1701 itself.

A crash or reboot when switching to a Fusion channel is the feedback that matters most. Please report:

- which radio, and the version from Settings > Advanced > About
- whether it reboots when switching to the channel, on the first transmit, or on receive
- the crash log (Settings > Advanced > crash log)

Known limits: Voice FR (VW) is not written for this board, and the split duplex hotspot is off because Fusion's RAM takes
it.
""",
    },
]
