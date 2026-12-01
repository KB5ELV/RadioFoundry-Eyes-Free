# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
# DM-1701 feature defaults (config/features.mk lists them all). 720 KB for code and read-only data: flash sectors 3-9,
# 0x0800C000 to 0x080BFFFF; the codec runs in place in sectors 10 and 11, which the app never links into
# (boards/dm1701/memory.ld, docs/spec/codec-dm1701.md). docs/feature-matrix.md has the image's size
# 160x120 display. The fault trace, the large font and LTO follow the platform (platform/stm32f4/config.mk)
# Safe area: the lens hides about 5 px left and right (bench, 2026-10-09). Top and bottom are 0: the 5 px there were
# dead space on the radio (owner, 2026-10-11). Left and right stay 5 until checked on the radio the same way
CONFIG_DISPLAY_INSET ?= 5
CONFIG_DISPLAY_INSET_TOP ?= 0
CONFIG_DISPLAY_INSET_BOTTOM ?= 0
# APRS receive takes the HR_C6000's FM receive audio from the I2S stream (docs/spec/aprs.md 5.3). The iGate (RF to
# APRS-IS through tools/aprs_gate.py, 1.9 KB) is off by default
CONFIG_APRS_IGATE ?= n
MAXIMAL_VARS := LTO=1
# Left out of tools/ci.sh's maximal configuration: PPP stands in for the USB network adapter on UART-only radios
# (docs/spec/ppp.md), and this one has the adapter; the APRS iGate is off by default (above); French, off by
# default, so that the maximal build keeps satellite tracking and still fits the app region; Chinese stays out too
# (its glyph table does not fit beside the rest). The split duplex repeater is the one hotspot feature Fusion's RAM
# gives up (below), so the maximal build leaves it off rather than failing the region: FLASH 17,344 B and RAM 2,548 B
# over with it on (measured 2026-11-29). The GPS switches are off by default here (below) and left out of the maximal
# build too: it turns every switch on, and the module driver, the sky view and the satellite tracker are 55 KB of an
# application region this board fills; APRS is still on, sending the position set by hand
MAXIMAL_SKIP := NET_PPP APRS_IGATE LANG_FR LANG_ZH LANG_DEFAULT_ZH HOTSPOT_SPLIT GPS GPS_SKY SATELLITE_TLE DMR_GPS DMR_LRRP

# What the radio's hardware can't do, one switch per line with the reason (tools/boards.py checks there is one;
# docs/build-config.md, "Unsupported, not written, unconfirmed"): ci's maximal configuration leaves these off
BOARD_UNSUPPORTED += FONT_XL	# the 160x120 panel is too small for the large font (it is for 240 px and wider)
BOARD_UNSUPPORTED += FONT_BIG	# the 9x18 font is drawn only on panels 220 px and wider; this one is 160x120
CONFIG_AM_RX ?= n
BOARD_UNSUPPORTED += AM_RX	# no air band receiver: the AT1846S is FM only (docs/spec/airband-and-broadcast.md)
CONFIG_BCAST_FM ?= n
BOARD_UNSUPPORTED += BCAST_FM	# no broadcast receiver (docs/spec/airband-and-broadcast.md)
BOARD_UNSUPPORTED += NAND_STORAGE	# the data flash is a 16 MB SPI NOR (docs/spec/hardware-dm1701.md, the overview)
BOARD_UNSUPPORTED += VIBRATE	# no vibration motor (docs/user/23-radios.md, What the DM-1701 lacks)
BOARD_UNSUPPORTED += FAULT_TRACE	# needs a host UART: the host port is USB, and the one UART is the GPS line
# No GPS from the factory; an owner can fit a module on PA10/PA9 (hardware-dm1701.md 14.2), but the application region
# cannot hold the driver, the NMEA parsing, the sky view and the satellite tracker beside the rest: 55 KB measured
# 2026-12-01, and the region is full. APRS stays on and keeps working: with CONFIG_GPS off it sends the position set by
# hand (core/position, Settings > My radio) and none when there is none. A build of one's own turns CONFIG_GPS and
# GPS_SKY back on (CONFIG_GPS ?= y in config.mk) for a radio with a module fitted
CONFIG_GPS ?= n
BOARD_UNSUPPORTED += GPS	# no module from the factory, and no room in the region for a fitted one's driver
CONFIG_GPS_SKY ?= n
BOARD_UNSUPPORTED += GPS_SKY	# the sky view is GPS's, and there is no GPS
CONFIG_SATELLITE_TLE ?= n
BOARD_UNSUPPORTED += SATELLITE_TLE	# satellites need a fix, and there is no GPS
CONFIG_DMR_GPS ?= n
BOARD_UNSUPPORTED += DMR_GPS	# no GPS to report from (the position set by hand still goes over APRS and LRRP)
CONFIG_DMR_LRRP ?= n
BOARD_UNSUPPORTED += DMR_LRRP	# no GPS to report from

# Chinese (CONFIG_LANG_ZH, docs/build-config.md): a 12 px cell is the size of the 6x12 font this class already draws
# its words in, so the layout stays as it is in English and no row is lost. The face has two shapes
# (core/ui/cjk_font_data.c, tools/cjkfont.py): the in-image one covers the catalogs' characters and the names list
# (806 glyphs, about 20 KB: a name outside them draws a box); the data-flash one covers every character GB2312 codes
# (7447, 176 KB) at board.toml [flash.stub] font. The 720 KB region cannot hold the GB2312 shape, so this board's
# Chinese builds set CONFIG_CJK_FONT_IN_FLASH and burn the blob once with `rfoundry font`. Off by default like on
# every radio
#
#	make BOARD=dm1701 CONFIG_LANG_ZH=y CONFIG_LANG_DEFAULT_ZH=y CONFIG_CJK_FONT_IN_FLASH=y CONFIG_CJK_CELL=12
#
# board.toml's "chinese" ci extra builds that with the pinyin tables. The web flasher offers Chinese to a browser that
# asks for it (docs/user/02-installing.md); the build fits without dropping Spanish (docs/user/23-radios.md)
CONFIG_CJK_CELL ?= 12

# The boot splash stays up 2.5 s here, against the 1 s default (config/features.mk CONFIG_SPLASH_MS). This board's
# start-up is slower than the others on the platform: the AT1846S asks for 360 ms of datasheet waits in its own init and
# the HR_C6000 for another 12 ms before the first access, both of which run before the radio core is up. With the
# default the first screen was drawn while that was still settling and came out wrong until the next redraw. The wait is
# a plain one: the splash is up before any of it, so the user sees the panel lit for the whole start-up and a key
# pressed then is dropped rather than acted on (core/ui/ui.c, SPLASH_MS)
CONFIG_SPLASH_MS ?= 2500

BOARD_NOT_WRITTEN += DSTAR	# GMSK, and this board has no flat FM transmit tap (docs/spec/dstar-modem.md 1.1)
BOARD_NOT_WRITTEN += YSF_VW	# Voice FR wants the flat tap's full-rate voice path; not written here either

# Fusion is on by default: this board reaches C4FM through its HR_C6000's FM copy, not the flat FM tap Fusion's first
# route needs (docs/spec/ysf-modem.md 1.7), so CONFIG_YSF_AIR carries it. The boards on this platform's shared
# boards/uv380_family glue have had the same route checked both ways on air (docs/testing/ysf-bench.md); not yet
# checked on this radio. It costs about 2.5 KB of flash and 2.5 KB of RAM this radio has little of, so the split duplex
# repeater the hotspot can run is what goes: it needs two radios, and it is the one hotspot feature this board loses.
# 707,380 B of the 720 KB region and 128,848 B of RAM (measured 2026-11-28). A Chinese build with Fusion needs
# CONFIG_SATELLITE_TLE off too: 744,160 B with it on (6,880 B over), 718,480 B with it off.
#
# Follows CONFIG_DMR, not a plain y: Fusion runs on DMR's vocoder and modem, so features.mk refuses YSF without it. A
# build with DMR off (ci's no-DMR, fm-minimal) still gets a YSF of n from here rather than a stop in the makefile
CONFIG_YSF ?= $(CONFIG_DMR)
CONFIG_YSF_AIR ?= $(CONFIG_YSF)
CONFIG_HOTSPOT_SPLIT ?= n
