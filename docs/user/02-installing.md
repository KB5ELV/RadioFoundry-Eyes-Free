<!-- SPDX-License-Identifier: MIT -->

# Installing

The **desktop flasher** installs RadioFoundry and updates it. Each release page carries two builds of the same
window: the Windows pack (`rfoundry-multi-<version>-windows.zip`) and the Linux window
(`rfoundry-flasher-multi-<version>-linux-x86_64`). Both carry every image of the release, the Chinese glyphs and the
pinyin tables, and write over USB. Nothing they read leaves your computer, and nothing here changes the radio's
calibration.

The command line tool **rfoundry**, also in the release, does the same from a terminal. It is the advanced option: use
it for scripts, for a system the window does not run on, or for a local build
([Advanced: rfoundry](#advanced-rfoundry-on-the-command-line)).

The project's site no longer runs a browser installer. Its Install page hands out these downloads; there is nothing to
install in a browser.

What differs from radio to radio (the stock firmware file, the keys that start the bootloader, the install route) is in
your radio's "Installing" section of the [Radio reference](23-radios.md). A radio that runs a manufacturer's stock
firmware and has a migration chapter is covered in [Moving from the stock firmware](README.md#moving-from-the-stock-firmware).

## What you need

| Item | Where it comes from |
|---|---|
| A computer with Windows 10/11 or a desktop Linux | The window: the Windows pack or the Linux build. macOS uses rfoundry in a terminal |
| The release's desktop flasher | The release page, or the project's Install page |
| Your radio's stock firmware file | The manufacturer's file, in a version the flasher recognizes. Your radio's "Installing" section names it and where to find it |
| The radio's USB or programming cable | The cable that came with the radio |

The release firmware has everything except the AMBE codec. The flasher keeps the codec already in your radio, or takes
it out of the stock firmware file on your computer and writes it to the radio. The stock file also gives the flasher
the key the radio's bootloader expects; once the radio runs RadioFoundry, the flasher reads the key from the radio
instead. Files are checked by SHA-256, and unknown files are refused.

Back up the radio's current codeplug before you flash, with the program you use now (the manufacturer's CPS, or qdmr).
RadioFoundry uses a different codeplug layout from the stock firmware. If you go back to stock later, you need that
backup, and you need the manufacturer's firmware file. The desktop flasher does not back up or restore a radio: it
writes firmware only.

## Install with the desktop flasher

1. **Download** the release's Windows pack or Linux window. On Windows, unzip the pack; the executable carries every
   image, the glyphs and the pinyin tables. On Linux, `chmod +x` the downloaded file.
2. **Windows: install the bootloader driver once** ([below](#windows-the-bootloader-driver)). Linux needs no driver.
3. **Put the radio in its bootloader** ([your radio's keys](23-radios.md)): switch it off, hold the keys, connect the
   cable and switch it on. The screen stays dark.
4. **Run the flasher.** It lists the radios its build carries. Pick the exact model and power variant on the radio's
   label: some radios answer the same USB identity, so they look identical to the computer, and the pick decides
   which image is written.
5. **Give it the stock firmware file** when the radio has no codec to keep (a radio coming from its original firmware).
   The flasher keeps a codec already in the radio; otherwise it merges the codec from the file. Without either it says
   before writing that DMR voice will be off: FM works, DMR calls have no audio.
6. **Start the flash** and don't unplug the radio until the window says it finished. The radio restarts into
   RadioFoundry.
7. **Chinese on radios that keep the face in the data flash** (`CJK_FONT_IN_FLASH`, `PINYIN_IN_FLASH`; see the
   [feature matrix](../feature-matrix.md)). After the firmware boots, run the same window's **Write the glyphs** step:
   the files are inside the executable, and it writes both rows in one step. The other radios with a display carry
   the face in the image.

A radio installed over its original firmware still holds that firmware's codeplug. After the install the window reads
it, converts its channels, contacts, RX group lists and zones, and writes them into the RadioFoundry codeplug. It
runs when the radio answered nothing over the USB debug link (it ran its original firmware); `--no-migrate` turns it
off. The UV380-family and the 256 KB MD-family stock layouts are converted. A stock codeplug that is not recognized is
left as it is; the [Codeplug Editor](04-programming.md#the-codeplug-editor) can convert it.

Then continue with [First boot](03-first-boot.md).

### Coming from another open firmware

The desktop flasher cannot read through another open firmware. Take the codec and the bootloader key from your stock
firmware file instead, as for a radio coming from its original firmware. A backup that firmware's own tools made
still belongs to that firmware; keep it if you may go back.

### Updating RadioFoundry

Run the new release's window and flash the radio that runs RadioFoundry. The flasher reads the installed version and
the codec over USB first, keeps the codec it finds, and writes only RadioFoundry's own sectors: channels, settings and
calibration stay. There are no keys to hold when the radio is already running RadioFoundry; the window walks through
the step.

### Backing up and restoring

**Back Up...** in the window reads the radio into a `.zip` the owner keeps (`rfoundry-backup/1`): the firmware and its
codec, the data flash with the codeplug and the settings, and the factory calibration. It runs over USB while
RadioFoundry is on; the radio needs a build with stub entry. **Restore...** writes that file back: the internal flash
through the bootloader (the bootloader itself is never written), then the codeplug and the Chinese glyph rows over USB.
It asks first, because it erases the firmware. `rfoundry backup` and `rfoundry restore` do the same in a terminal.

Keep the backup private: it holds the radio's calibration and its codeplug. A restore keeps the radio's own VFOs and
its settings area. A radio whose original firmware should come back needs the manufacturer's upgrade tool and file, as
above.

## Windows: the bootloader driver

Windows has no driver for the USB bootloader of radios that flash over USB, so neither the desktop flasher nor
rfoundry can open it until you install one. Do this once per computer, with Zadig:

1. Download Zadig from [zadig.akeo.ie](https://zadig.akeo.ie) and run it. It needs no install.
2. Put the radio in its bootloader (your radio's keys are in its [Radio reference](23-radios.md) section) and plug it
   in.
3. In Zadig's list, pick **Digital Radio in USB mode**. The USB ID boxes show `0483` `DF11`. If it isn't listed,
   choose **Options > List All Devices**.
4. Choose **WinUSB** as the driver (to the right of the green arrow) and click **Install Driver** (or **Replace
   Driver**). Wait until Zadig says it succeeded.
5. Unplug the radio, put it back in its bootloader and connect again.

Only the bootloader needs this. The radio's serial port, once it runs RadioFoundry, works without a driver.

Vendor tools that use the same USB ID (the manufacturer's upgrade tool or CPS) need their own driver back. In Device
Manager, uninstall the device with **Delete the driver software for this device** checked, then replug.

## Linux

The window runs on a desktop with X11 or Wayland. It needs no driver for the radio; if it says the radio is on USB but
has no serial port, the user needs the `dialout` group (`sudo usermod -aG dialout $USER`, then log in again), and the
bootloader needs the udev rule `rfoundry` prints. Older distributions may need the Qt xcb library
(`libxcb-cursor0` on Debian and Ubuntu) before the window opens.

## Advanced: rfoundry on the command line

Each release carries **rfoundry**, one file per system, `rfoundry-<version>-<system>`. You can also `pipx install` it
([tools/rfoundry/README.md](../../tools/rfoundry/README.md)).

| System | Once |
|---|---|
| Windows | Install the bootloader's driver ([above](#windows-the-bootloader-driver)). Windows may warn about the unsigned rfoundry file |
| macOS | In Terminal: `xattr -d com.apple.quarantine rfoundry-*` and `chmod +x rfoundry-*` (the file isn't signed) |
| Linux | `chmod +x rfoundry-*`. If rfoundry says access is denied, it prints the udev rule to add. To reach the radio's serial port once it runs RadioFoundry (`rfoundry probe`, updates), join the `dialout` group: `sudo usermod -aG dialout $USER`, then log in again |

The examples call it `rfoundry`, and the stock file `STOCK.bin`. If you'd rather not pass the stock file every time, let
rfoundry keep the key:

```
rfoundry key --stock STOCK.bin --save
```

### Flash

```
rfoundry flash --release latest --stock STOCK.bin
```

Some radios come in hardware versions one image can't cover, such as a UHF and a VHF board. They have one image per
version. rfoundry picks it from what a radio already running RadioFoundry reports, otherwise it asks, or takes
`--option BAND=vhf`. Your radio's section names its versions.

rfoundry downloads the newest release, checks it, decides about the codec ([below](#keep-the-codec-or-write-it)) and
prints a plan: which flash sectors it will erase and write, and which it leaves alone. Add `--dry-run` to see the plan
without touching the radio. Then it asks you to put the radio in its bootloader:

1. Turn the radio off.
2. Connect the cable to the radio and the computer.
3. Hold the radio's bootloader keys and turn it on. The screen stays dark.
4. Release the keys.

rfoundry finds the bootloader, asks once more, and writes. When it finishes, the radio restarts into RadioFoundry, and
rfoundry checks what the radio reports.

On a radio whose hardware revision only its original firmware's version tells, rfoundry first offers to read that
version: connect the radio switched on normally, before you enter the bootloader. It stores the revision once
RadioFoundry runs, unless the radio already holds one. `--no-version-read` skips this. When the radio still can't tell
its revision after the installation, rfoundry asks for it on the terminal.

### Keep the codec, or write it

| The radio runs | rfoundry |
|---|---|
| RadioFoundry, and DMR voice works | Keeps the codec: it writes only RadioFoundry's own sectors. It asks the running radio over USB before you switch it to the bootloader (or run `rfoundry probe` first) |
| Anything else, or you're not sure | Writes the codec: from the copy it saved from this radio the last time it ran RadioFoundry, otherwise from the stock file (`--stock`) |

The stock firmware keeps the codec where RadioFoundry's own firmware goes, so a radio fresh from stock needs the stock
file once. After that, rfoundry keeps a copy of the codec on your computer.

If rfoundry keeps a codec that isn't actually in the radio, nothing breaks: RadioFoundry checks the codec before it
uses it. FM works, and DMR calls show "No codec: voice off". Flash again with `--stock` to fix it.

### Update

```
rfoundry flash --release latest
```

### Building it yourself

Developers build with `make BOARD=<board>` and flash the result with
`rfoundry flash build/<board>/rfoundry_<board>.bin --board <board>` (same codec choices). With the stock file in
`codecs/`, the build also writes `rfoundry_<board>_codec.bin`, which carries the codec: `rfoundry flash
build/<board>/rfoundry_<board>_codec.bin` flashes it with no `--board`, and `--stock` is needed only for the
bootloader key. See [building](../dev/building.md).

### A build the release does not carry

The release carries the Full, Amateur and Commercial builds for each radio. A switch combination no release carries
cannot be downloaded: build it from source (above), or, for Chinese, take the image, the glyphs and the pinyin tables
from a *Chinese pack* ([A Chinese build, from a pack](02b-chinese-pack.md)).

## No codec ("No codec: voice off")

DMR calls show on the screen but there's no audio: the radio has no usable codec. Run the desktop flasher again with
the stock firmware file, or from a terminal:

```
rfoundry flash --release latest --codec merge --stock STOCK.bin
```

## If something goes wrong

The bootloader lives in a part of the flash the flasher never erases, so you can always start over: put the radio in
its bootloader and flash again. If the radio stays dark after flashing, that's what to do. See also
[Troubleshooting](20-troubleshooting.md#installing).

**A radio left in update mode:** a flash interrupted by a cable pull can leave a radio in its loader, where the power
switch may do nothing. Turn it off and on; if the power switch does nothing, take the battery out for a few seconds.
The manufacturer's upgrade tool can also restart it.

**Programming cables:** cables with a CH340 chip can be unreliable. If one fails, try a cable with an FTDI, CP210x or
PL2303 chip, plugged straight into the computer rather than through a hub.

**The window's log** shows what the flasher did and why it refused a file. `rfoundry log` reads the radio's crash log
when the radio itself restarted.

## Going back to the stock firmware

1. Put the radio in its bootloader, or in the manufacturer's update mode.
2. Run the manufacturer's firmware upgrade tool and load your stock firmware file. Any version for your radio works.
3. Write your codeplug backup with the manufacturer's CPS. The stock firmware can't read the codeplug RadioFoundry used.

Your radio's section in the [Radio reference](23-radios.md) says which way applies.
