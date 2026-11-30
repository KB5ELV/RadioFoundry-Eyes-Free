<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The RadioFoundry Authors -->

# Adding Yaesu System Fusion to a radio

How Fusion reaches a board, written so the next one can follow the same path. It reads as the story of one port
because that is where the route was found and proven; nothing in the code below belongs to that board — it is the
generic layer plus three board facts. Which boards have it is in [feature-matrix.md](../feature-matrix.md).

The short version: **Fusion has two routes to the air, and a board needs exactly one of them.** Which one it has
decides almost everything else.

## 1. The two routes

`radio_ysf_fits()` (`core/radio/radio_ysf.c`) asks two questions and is satisfied by either:

```c
bool radio_ysf_fits(void)
{
	tap = board.audio_tap;
#if CONFIG_YSF_AIR
	return path_ok() || air_ok();
#else
	return path_ok();
#endif
}
```

| Route | What the board must give | Switch |
|---|---|---|
| **Flat FM tap** | `board.audio_tap` with `AUDIO_TAP_FM_RX_RAW` and `AUDIO_TAP_FM_TX_FLAT`: the unfiltered discriminator in, and the modulator without pre-emphasis or compressor out | `CONFIG_YSF` |
| **The chip's FM copy** | `board.air` (a physical-layer provider) plus `board.baseband` (its FM copy into the soft modem), and `stm32_hrc_dmr_board_t.air_tap = true` | `CONFIG_YSF` + `CONFIG_YSF_AIR` |

Most boards have neither and stop here. The ones with an HR_C6000 usually have the second.

## 2. Why the obvious routes do not work

Two dead ends cost the most time, so they come first.

**The chip's own correlator will not find Fusion's sync.** The HR_C6000 correlator takes a 24-symbol sync of outer
symbols only. Fusion's sync is 20 symbols and **7 of them are inner**. No arrangement of the pattern makes the
correlator accept it: the failure is structural, not a tuning problem.

**The 160 px class's `audio_tap` is not a flat tap.** It carries `AUDIO_TAP_DMR | AUDIO_TAP_FM_RX`, which is DMR
voice and *de-emphasized* FM receive — no `FM_RX_RAW` (the discriminator before the voice filter) and no
`FM_TX_FLAT` (the modulator without pre-emphasis). Fusion's first route needs both, so `path_ok()` is false on every
board of the family.

What is left is the chip's FM copy: the HR_C6000's receive RAM holds the unfiltered discriminator at 8 kHz, and the
core's soft modem (`core/air/air_softmodem.c`) demodulates it. That path already carried P25 and NXDN, so it was known
to work — Fusion only had to describe itself to it.

## 3. The profile

The whole of Fusion's geometry lives in one constant, `ysf_air_mode` (`core/ysf/ysf_air.c`). It says nothing about a
board: a provider that fits it serves it.

| Field | Value | Where it comes from |
|---|---|---|
| `sym_rate` | 4800 | 480 symbols a frame, 100 ms |
| `levels`, `shape`, `shape_param` | 4, `AIR_SHAPE_C4FM`, 20 | the standard's table; the chip's pulse is close enough that `AIR_FIT_SHAPE_APPROX` is accepted |
| `dev_outer_hz` | **2700** | see below — this one is not free |
| `timing` | `AIR_TIMING_CONTINUOUS` | no TDMA slots |
| `bw` | `RADIO_BW_25K` | the wide setting's outer symbols peak near 4 kHz |
| `sync_every_syms` | `YSF_FRAME_DIBITS` | the sync opens every frame |
| `nsyncs` | 1, `max_errs` 3 | the 20-dibit `YSF_SYNC`, `D4 71 C9 63 4D` on air |
| `idle` | `0x5F` | a run-dry must not forge a sync |

**`dev_outer_hz = 2700` is the field to get right.** A stock Fusion radio decides its symbols against the *outer*
level, so a transmission at any other deviation reads there as the wrong levels. The number was verified on air
against a real radio:

- 2700 Hz — decoded at both ends
- 1800 Hz — decoded by our radio and by **nothing** at the far end

2700 sits inside the chip's own receive band (1700–2900 Hz) and inside the transmit pair's checked range
(1050–2400 Hz, scaled by the chip's pulse as `dev_outer_hz / 0.946`).

## 4. What the board adds

Three things, each already in the tree for the boards that have the route and reusable as-is:

```c
// the board's board.c
.baseband = &stm32_hrc_baseband,	// its FM copy (hrc6000_air.c), the soft modem's input
.air      = &stm32_hrc_air,		// the physical-layer provider
```

```c
// boards/uv380_family/radio_uvf.c — the shared DMR glue's view of this board
#if CONFIG_AIR
	.air_tap = true,
	// P25 and NXDN checked on air both ways on a radio of the family: the same chips and code on every one
	.air_verified = true,
#endif
```

`air_tap = true` is what makes the FM copy exist at all: `air_tap()` in `platform/stm32f4/hrc/dmr_glue.c` returns NULL
without it, `air_fit()` then asks only the correlator, and the correlator (section 2) never fits Fusion.

`air_verified` only suppresses `AIR_FIT_UNTESTED`. Set it once the route has been checked on the radio — a radio
running the P25/NXDN path is evidence for the *provider*, not for Fusion's profile.

And the switch:

```make
# boards/<radio>/config.mk
CONFIG_YSF ?= y
CONFIG_YSF_AIR ?= $(CONFIG_YSF)
```

## 5. What it costs

Measured on a multimode build (the exact figures are the board's, in its bring-up record):

| | Flash | RAM |
|---|---|---|
| `CONFIG_YSF` (DN only) | 2,448 B static RAM, engine 952 B shared with D-STAR | |
| `CONFIG_YSF_VW` (Voice FR) | +16,116 B | +4,152 B static (the codec's 3,964 B, lent since PR #833) |

The 2.5 KB of RAM is what makes `CONFIG_HOTSPOT_SPLIT` go on this board: that needs two radios and is the one hotspot
feature it loses. That trade is the board's, not Fusion's.

## 6. The order to do it in

1. **Confirm the route.** `board.baseband != NULL` and `air_tap = true`, or a flat tap with both caps. If neither,
   stop: this board needs a route invented for it first.
2. **Build with `CONFIG_YSF` alone.** It compiles and links; the tile says C4FM and nothing goes on air.
3. **Check receive first.** Tune a channel to a repeater that is transmitting, and watch `ysf.*` in the debug link
   (`docs/spec/debuglink.md`). Receive needs only the soft modem and the frame layer — no calibration.
4. **Then transmit.** Transmit needs the flat path's calibration (`rx_counts_per_khz`, the deviation scale) or the
   air route's `dev_outer_hz`. A wrong deviation sounds fine locally and reads as nothing at the far end.
5. **Check the far end, not just the near one.** The 1800 Hz failure above was invisible on our own screen.

## 7. What the port does not have to write

Everything between the symbols and the user is generic and already there:

- `core/ysf/ysf_frame.c` — FICH, CSD1-3, DCH, the frame sync search
- `core/ysf/ysf_fec.c` — Golay, the DCH de-whitening
- `core/ysf/ysf_engine.c` — the receiver and transmitter state machines
- `core/ysf/ysf_codeplug.c` — the channel records
- `core/radio/radio_ysf.c` — the mode's place in the radio core: when it starts, what it tells the speaker, the tones

A board that fits `ysf_air_mode` gets all of it.

## 8. The traps

Two of these are about the copy handing the framer *packed* symbols instead of a chip's records, and both were found
on air. A port that hits them sees a locked framer and no decoded call.

| Symptom | Cause |
|---|---|
| Tile says C4FM, nothing on air, `ysf.fault=no_path` | Neither route fits: check both caps, or `air_tap`; `ysf.route` says which it picked (0 none, 1 flat, 2 the chip's copy) |
| Receives nothing, `fich_bad` climbing | The sync search found frames but the FICH CRC fails — usually a wrong `dev_outer_hz` |
| Our radio hears its own transmission, the far end does not | Deviation outside the stock radio's decision levels (the 1800 Hz case) |
| Speaker silent in receive, `ysf.rx` moving | The board's FM feed-through is off; the mode needs it on while it runs |
| Framer locks, no callsign ever decoded | The framer's `hard` is **four dibits a byte**, `ysf_engine_rx_dibits` reads one dibit a byte: passing the chunk straight through makes the frame layer read past the buffer on every frame |
| A call that ends on air leaves the receiver stuck in it | The framer stops handing frames once it drops, so the frame layer's own missed-sync count never gets there: the mode's `rx_lost` (`ysf_rx_lost`, `YSF_END_LOST`) has to end the call |
| `AIR_FIT_UNTESTED` in the fit | `air_verified` not set — harmless, but say so in the bring-up notes |

The last two are not board facts: they are what a port sees the first time the copy is used, and the generic layer
already handles both. They are here because a reader chasing "framer locked, nothing decoded" will look at the board
first.
