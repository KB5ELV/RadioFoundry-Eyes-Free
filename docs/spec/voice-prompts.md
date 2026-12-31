<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The RadioFoundry Authors -->

# Voice prompts

Status: steps 1 and 2 written (section 11): the pack tools (section 7), the voice area and `rfoundry voice write`, the
player and the status readout, heard on one HR_C6000 radio 2026-12-08. The menu readout (5.1) for list
screens and Home's channel, heard 2026-12-08. The settings (8) and the power-on key (8.1) are written, untested on a
radio; "Speak on power-up" isn't. Prompts keyed as Morse code (14) and the signal report (6.1): written 2026-12-18, host
tested, untested on a radio. Writing the pack through the HR_C7000 stub (7.3): written 2026-12-23, host tested,
untested on a radio. Screens that draw themselves or open with no key (5.4), every banner, typing into rows and filters
(5.1) and who called (5.5): written 2026-12-24, host tested, untested on a radio.

## 1. Goals

| Goal | What the operator hears |
|---|---|
| Menus | On entering a screen: its title, then the focused row. On moving the focus: the row's label and value. On changing a value: the new value |
| Status on demand | One key (long USER_3, and Actions > Speak status) reads the current operating parameters (section 6). A board without a USER_3 key gives the readout another key's long press in a voice build; its hardware page names the key |
| Events | Optional: channel, zone and talk target changes, scan stopping on a signal, low battery, a refused transmit, a call's caller after the call ends |
| Radios without a display | A radio with no display becomes usable without a programming cable for everything the keys can reach |

Non-goals: text-to-speech on the radio. A message's words, which no pack has recorded, are said only when the message is
opened: word by word, and spelled where a word has no recording. Packs made for one operator: a pack is universal, the
same file for every radio and codeplug, so the names of zones, channels and contacts are spelled (section 4).

## 2. The codec: full-rate MBE, already in the tree

Prompts are stored as full-rate MBE frames (TIA-102.BABA, 88 bits = 11 bytes per 20 ms) and decoded by `core/mbe`, the
decoder P25 already uses on `main` (`CONFIG_IMBE` follows `CONFIG_P25`). Fusion's Voice FR uses it too, in the
experimental Fusion pull requests (#999, #1358), which aren't merged yet.

| Option | Bytes / s | Codec on the radio | Verdict |
|---|---|---|---|
| Full-rate MBE (`core/mbe`) | 550 | already built with `CONFIG_P25` (default on with DMR); ISC and MIT | **Use this** |
| AMBE+2 (the OpenGD77 voice prompt file, open-firmware-cps.md 7.6) | 450 | the stock codec, which releases don't ship; making the files needs an AMBE encoder | Rejected as the native format (section 9) |
| IMA ADPCM, 8 kHz | 4,000 | ~1 KB of new code | 7x the flash; no better on a radio speaker |
| 16-bit PCM | 16,000 | none | Far too large |
| eSpeak-class synthesis on the radio | 0 | ~200 KB+ code and a voice, GPL | Doesn't fit, and is GPL |

Why it fits:

- **No proprietary codec.** It plays on a radio with no stock codec loaded, and an FM-only build can carry it.
- **The encoder is in the tree too** (`core/mbe/imbe_enc.c`), so the host tool builds packs from any WAV with no
  outside codec.
- **CPU.** The Fusion work (ysf-modem.md 4.3 in its pull requests, not on `main` yet) measured the decoder on the
  CK803S at 8.7 % of 168 MHz on average and 3.8 ms for the worst frame of a 20 ms block. The Cortex-M4 radios have a
  32 x 32 -> 64 multiply and should do better (to be measured).
- **Code size.** Close to zero wherever `CONFIG_IMBE` is already on. A build without P25 (or, once merged, Voice FR)
  pulls in `core/mbe`, about 16 KB.

## 3. The voice pack

A pack is a separate image written to the data flash, as the CJK font is (`rfoundry font`). It is not part of the
firmware image, so one firmware serves every language and voice.

### 3.1 Keyed by text, not by string index

A `tr_id_t` is an index in a translated build and the English text itself in an English-only build (i18n.h). Its number
also changes whenever the catalog changes. So a pack is keyed by a 32-bit FNV-1a hash of the **normalized screen
text**. The radio lowercases ASCII letters, collapses spaces, tabs and line breaks to a single space and removes
trailing `:`, `…`, `>` and `.`. It preserves non-ASCII letters as written. The hash is over the bytes the screen holds:
a Latin-1 letter (U+00A0 to U+00FF) is one byte, any other character is UTF-8
([translating.md](../dev/translating.md)). Text alternates have separate keys (3.2). The radio leaves icons out before it
looks a text up, so a text shown with a sharing icon also has the key without it (`⤓ Zone from`: `zone from`).

What that gets us:

- The menu hook (section 5) needs only the strings a row shows, not the `tr_id_t` behind them. No screen needs a
  change.
- A pack keeps working across firmware versions. A string that changed is no longer found and falls back to spelling
  (section 4).
- A language pack is keyed by its own translated texts (from `core/ui/lang/<lang>.po`). The radio looks up whatever it
  shows, in whatever language it shows it.

### 3.2 Layout

| Offset | Size | Content |
|---|---|---|
| 0 | 4 | Magic `RFVP` |
| 4 | 2 | Format version (1) |
| 6 | 2 | Key count N |
| 8 | 8 | Language tag, ASCII, zero-padded (`en`, `es`, `zh`) |
| 16 | 4 | Flags: bit 0 the pack has the phonetic alphabet |
| 20 | 4 | CRC-32 (zlib's) of everything after the header |
| 24 | 8 x N | Index, sorted by hash: hash (u32), then a u32 whose bits 0-19 are the first frame's number from the data start and bits 20-31 the frame count (max 4,095 = 81.9 s) |
| 24 + 8N | 11 x F | The frames, 11 bytes each, as `imbe_dec_frame` takes them |

All fields are little endian. Several keys can point at the same frames: a string with text alternates (`{a|b}`,
docs/dev/translating.md) has a key for each version the screen can show, all spoken as the fullest version.

The radio finds an entry with a binary search over the index, read in pieces from flash. 1,300 keys cost about 11
reads of 8 bytes each. No RAM table is needed. `tools/voicepack.py check` does the same search on the host.

### 3.3 Size

The catalog has 1,243 strings (3,762 words). At about 1.1 s per string after silence is trimmed, plus about 150
vocabulary entries (section 4):

| | Estimate |
|---|---|
| Speech | ~1,550 s |
| Frames, at 11 B / 20 ms | ~850 KB |
| Index | ~11 KB |
| **One language** | **~0.9 MB** |

Radios with 16 MB of NOR or with NAND have room for several languages. A 2 MB data flash has room for one pack after
its other areas, which needs checking against the board's map. Each board adds a `voice_addr` / `voice_size` area to
its `hal_flash_map_t` (settings-store.md); a board without the area dims the setting as today.

## 4. Speaking text that can't be prerecorded

The vocabulary entries are in every pack:

| Group | Entries |
|---|---|
| Digits and numbers | 0-19, 20-90 by tens, hundred, thousand, point, minus, plus |
| Letters | A-Z by name; with the phonetic flag, Alfa-Zulu too |
| Units | megahertz, kilohertz, hertz, watts, milliwatts, volts, percent, decibels, seconds, minutes, kilometers, miles |
| Radio words | channel, zone, VFO, talkgroup, private, timeslot, color code, FM, DMR, P25, NXDN, Fusion, D-STAR, simplex, repeater, offset, receive, transmit, scan, battery, low, high, on, off |
| Symbols | star, hash, slash, dash, dot |

`voice_say_text(const char *s)` turns a string into prompts in this order:

1. The whole normalized string, if the pack has it (every menu label, value and title).
2. Otherwise word by word: a number is spoken as a number (up to three digits from the pack's 0-19, tens and
   "hundred"; a whole number, or its hundreds, the pack has as one entry is spoken as that, for a language whose
   numbers aren't built from parts: Macedonian 100 is "сто", not "еден сто"; "438.500" says "four three eight point five"; trailing
   zeros are dropped after the point, as operators read frequencies); the longest run of up to four words the pack has
   as one entry is spoken whole ("Timeslot 2 for now" says "timeslot", "2", "for now"); a word the pack has is spoken whole, letters
   and digits too ("P25", "C4FM"); a number with letters after it, a value with its unit written short, is the
   number and then the letters ("+7.6M": "plus seven point six M"); anything else is spelled letter by letter.
3. Callsigns (a letter-digit mix such as `KB5ELV`, which the pack has no entry for) are always spelled: by letter name ("kay bee five ee ell vee"), or
   with the phonetic alphabet ("Kilo Bravo Five Echo Lima Victor") if Settings > Sound > Phonetic spelling is on. Digits
   are always plain ("five", "nine"), never the ITU forms ("fife", "niner").
4. An accented Latin-1 letter is a letter: a word with one is looked up as written, and spelled with the plain letter
   ("Kraków": "K R A K O W"). A Chinese character has no letter and is skipped.

So a channel named "Houston Repeater" is spoken "Houston" (spelled, unless the pack has the word), "repeater". A pack
built with a list of extra words (local place names, club names) speaks them whole.

## 5. Where it plugs in

| Layer | New or changed | What it does |
|---|---|---|
| `core/radio/voice.c`, `voice.h` (new, `CONFIG_VOICE`) | new | The pack reader and the player. The UI task does every flash access: `voice_say` looks text up (a binary search of the index), `voice_poll` checks the pack's CRC at start and reads frames ahead into a 24-frame (480 ms) ring, all under the storage lock, so the radio task never waits for an erase. `voice_service` in the radio task starts the beep's stream and silences prompts while it transmits; `voice_mix` in the audio callback decodes one frame per 20 ms block |
| `core/radio/voice_text.c` (new) | new | The string to prompts layer of section 4 |
| `core/radio/voice_morse.c` (new, `CONFIG_VOICE_CW`) | new | The string to Morse characters layer of section 14; the player keys them |
| `core/radio/beep.c` | small change | Prompts follow the beep player's stream ownership: their own stream when idle, mixed in through `ambeVoiceSetMixer` while DMR voice streams, and the prompt FIFO in FM on boards with `prompt_fifo`. A beep and a prompt share one mixer, the prompt after the beep |
| `core/ui/ui.c` | small change | After each input event, compare (screen, focus, row label, row value) with what was last spoken, and speak only what changed (section 5.1) |
| `core/ui/ui_app.c`, `ui_menus.c` | small change | Long USER_3 and `A_SPEAK` call `voice_say_status()` instead of the toast; the toast stays for builds without `CONFIG_VOICE` |
| Screens with their own `draw` | per screen | A `speak` callback in the screen table (`ui_scr_def_t`), next to `draw`, for what the list rows don't cover (5.4) |
| `core/settings` | append | `voice_level`, `voice_flags` (phonetic, speak on boot), appended to the UI page as the store's rules require |
| `hal/hal_flash.h`, each board's map | append | `voice_addr`, `voice_size` |
| `core/debuglink/debuglink_view*.c` | append | View keys `voice.level`, `voice.pack` (language, entries, CRC OK), `voice.last` (the last text queued), `voice.missing` (lookups that fell back to spelling), `voice.dec_max_us` |
| `tools/rfoundry` | new subcommand | `rfoundry voice write pack.rfvp`, as `rfoundry font`; the web installer gets the same step |
| `tools/voicepack.py` (new) | new | Builds packs (section 7) |

### 5.1 Speaking menus with no per-screen work

Every list screen fills a `ui_item_t` (`label`, `value`) through its `item` function, so the UI can do it all in one
place, after the key has been handled:

| What changed since the last event | Queued, after flushing what was still playing |
|---|---|
| The screen | the title (`prefix`, `name`), then the focused row |
| The focus | the row: its label, then its value; with Verbose, also "3 of 12" |
| Only the value | the value |
| Nothing | nothing (a redraw from a radio event never speaks) |

Any key press flushes the queue first (barge-in), so a fast operator is never behind the speech. The list's `empty`
text is spoken for an empty list. Dimmed rows add "unavailable", and a confirmation screen speaks its body. A text
with nothing to leave out goes to the player whole, however long it is, because a cut text would miss its recording and
be spelled.

As written (`core/ui/ui_voice.c`): the comparison runs after each press, long press and repeat, against what was said
last (the screen, its argument and depth, the focus, and hashes of the focused row's label and value). Text is said as
shown: the first of its text alternates, control codes and icons left out. A key that queued speech of its own (the
status readout) is not talked over. Home says "home" when it is reached. A new channel is said as its place in the zone and its
name ("3, Valley"), a new zone first ("zone, Local"), the VFO as "VFO" and its frequency: on any screen, whatever
changed it (a key, the channel knob, a host), at Status and above, but not while a zone or VFO scan runs; dual watch
keeps saying its selected channel (`ui_voice_tick`, every UI pass). In dual watch a new channel is said once it holds
for `UI_VOICE_DUAL_PASSES` passes, and never while the receiver's own view shows (`ui_dual_view_off_sel`: between the
channels, or the selected one not seen yet): on the radio at Verbose every hop was said, and keys could hardly get a
word in (2026-12-11). A channel outside the radio's bands (`rx_off_band`, [radio-features.md](radio-features.md)
6.2.2) is silent, so wherever the channel is said, "Can't tune this frequency" follows it, as Home shows it
(`say_off_band`). A synthesizer without lock (`rx_unlocked`) has the same words on Home but is said only when PTT is
refused: for a few polls after a channel change the flag is still the last channel's. With voice on (Status and above, a pack) a key acts
with the screen dark rather than only waking it (`ui_voice_keys_live`): the operator can't see that it was eaten. Quick settings, drawn as tiles, is read as a list of them: "Quick", then the focused tile as its key's digit, name
and value ("5, Power, High"); editing one says only the new value. A Tone tile whose transmit and receive tones differ
is read by side ("3, Tone, transmit 100, receive 67"), since the value it shows ("T100.0 R67.0") would be spelled
without its decimal points (`tone_sides`). The text editor says its mode and the text so far when it
opens, then the character each key types or steps to (letters by name, phonetically when that's on; punctuation by
name: "space", "comma"), "deleted" and the character Back took, and a new mode ("numbers"). The digit entry (a
frequency typed on Home, a quick tile's TX frequency) says each digit and "deleted"; where it ends, the new channel or
frequency is said as above. The satellite screens are in 5.3, the other screens that draw themselves in 5.4. A toast ("Saved to channel", "Save busy: try again") is
said after what the key said, at Status and above. A key that changed the focused row's value and toasted is answered
by the toast alone: the radio core applies a change like the Mode tile's a pass later, so the row still showed the old
value when the key was done and the readout said the old mode, then the toast the new one. One with no toast (a quick tile's TX frequency) is watched for
`UI_VOICE_FOLLOW_PASSES` UI passes after the key, and its new value said once when it lands; the comparison at the
key saw nothing changed, and the change was said on the next key instead, one setting behind (`ui_st.toast_seq`, so the same toast twice is said twice).

A side key set to Monitor toggle has no toast on FM: only the screen shows the open squelch. `ui_voice_monitor` marks
the key, and once the view's `monitor` has changed, within `UI_VOICE_FOLLOW_PASSES`, "Monitor" and "On" or "Off" are
said, at Status and above. A latch that ends with a channel change isn't said, nor is the Monitor key while it is held.

Typing into a row (a frequency, an ID, a position), Find and a list's filter says what the key typed, not the whole text
again (`field_say`):

| What the key did | What is said |
|---|---|
| Opened a row's editor | "numbers", then the text so far, or "empty". A digit that opens it is said alone |
| Typed a digit | The digit. The points and spaces the editor adds by itself aren't said |
| Back | "deleted" and the digit it took |
| OK, or Back out of the editor | The row's value, also when it is the same as before |
| Typed into Find or a filter | The digit, then the first row that is left, or "No match: Back deletes a key" |

A row whose value changes by itself, such as an age, has `UI_ITEM_LIVE`: the value is said with the row but never counts
as a change. Without it, Recent and the message list repeated the row after every key.

A message that arrives ("Message from Joe") and the result of something sent ("Delivered to Joe", "Sent to Main Ops",
"No answer from Joe, Not delivered: send again") are said from their banners (`ui_st.banner_seq`, `banner_say`), at
Status and above: the title, and the second line, except a message's: its words are not said (section 1) until the
message is opened. Every other banner is said the same way: a zone offered, the hotspot started by a host, the radio
about to switch off or unable to, a call alert and a private call. For the last two the second line is a hint ("PTT
replies"), said at Verbose. The keys locking by themselves show no banner, so `ui_voice_note` hands over the text
("Keys locked: hold * to unlock"). The results include a radio check's, a call alert's and a shared zone's, which use
the same banner. No key causes them, so they wait until the radio has neither received nor transmitted for
`UI_VOICE_BANNER_QUIET_MS`, at most one waiting: a newer banner replaces it, as on the screen. A transmission that cuts
one has it said again afterward: confirmed TMS messages get two acknowledgments 1.5 s apart ([dmr-data.md](dmr-data.md)
5.1.1). A key stops it, and opening or closing the banner before it was said drops it.

Whether a key queued speech of its own is `voice_queued` (the plan since the key's `voice_stop`), not `voice_busy`:
right after the stop the audio side still holds the frames it was cut from, and a row reached while the last one was
still being said went unsaid (2026-12-11, on the radio).

### 5.2 Who has the speaker

| State | Prompts |
|---|---|
| Idle, FM squelch closed | play |
| Audio being received | a prompt caused by a key press plays at once, over the received audio ducked by 12 dB (the table below); one not caused by a key press (an event) waits until the call ends. An emergency and an incoming trunked call don't wait (5.4) |
| Transmitting (our PTT) | never; the queue is flushed at PTT |

Ducking is the goal on every path; where a path can't do it yet, the prompt interrupts instead: the received audio is
muted, the prompt plays, then the received audio comes back. Either way only the speaker changes. The receiver, the
demodulator and the call layer keep running, so the call's source, talkgroup and timers stay correct and the radio
doesn't lose the call or a scan hold.

| Received audio | Ducking | Fallback |
|---|---|---|
| DMR, NXDN, Fusion DN (the vocoder's PCM passes through the MCU) | the vocoder's block is scaled by 1/4 and the prompt added (`ambe_voice_mixer_t`, which already adds beeps). Nothing new in the audio path | |
| P25, and Fusion VW once its pull requests are merged (decoded by `core/mbe` on the CPU) | the call and the prompt each have a decoder, and both run in the same block: about twice one decoder's CPU. Needs the player's own scratch (2 KB), and `voice.dec_max_us` plus `ysf.vw_dec_max_us` measured together under the block | the call's decode is suspended and its frames dropped; the decoder restarts from `imbe_dec_init` on the next frame |
| FM, where the board's FM audio passes through the MCU | the received block scaled and the prompt added | |
| FM on an HR_C6000 board, whose FM audio goes from the chip to the speaker without the MCU (modem-hrc6000.md 8) | for the prompt, the MCU takes over the FM audio: it reads the chip's FM receive RAM (two 32 ms halves of 8 kHz samples, the source the FM copy reads, 10.6, with the receive filters left on), scales it, adds the prompt and plays the mix through the prompt FIFO, the route beeps and NXDN's FM copy already use. Afterward the chip's feed-through (0x36) comes back. The switches each way shift the audio by about one half (32 ms) | beeps' behavior today: the feed-through is off while the prompt plays, so the two take turns |

The HR_C6000 FM path is the one to prove on a radio: the receive RAM is documented as measured with the filters on
(8.1), but nothing plays from it as speech yet.

The decoder state is ~140 B kept plus 2 KB scratch. On radios with RAM to spare the player gets its own scratch; on a
tight one (a build with ~100 B free) it borrows the mode area while no MBE mode is decoding.

### 5.3 The satellite screens

The pass list shows times and angles short (`1:23 45°`), and the detail screen draws itself, so both have a spoken form
of their own (`ui_satellite_spoken`, `ui_satellite_pass_spoken` in `core/ui/ui_satellite.c`).

| Where | What is said |
|---|---|
| Pass list, on opening | "Next passes", then the first pass, or the age of the elements ("TLE age, 1 day") while there is none to focus |
| Pass list, with no key | At Menus and above, how the prediction goes when that changes: "Predicting passes", then the first pass, "No passes in next 24h" or "GPS/time unavailable". The count of satellites done isn't said |
| A pass | The name, the time and the highest elevation: "ISS, in 1 hour 23 minutes elevation 45 degrees" |
| Detail, on opening and on Up / Down | "Satellite" on opening, the name, then the tracking state |
| Detail, OK | The tracking state: "Waiting for position/time", "Below horizon", "Visible", "Tracking Off", or why tracking could not start ("No frequencies", "Scan on", "Dual watch on", "Hotspot on") |
| Detail, with no key | At Status and above, a new tracking state: "Visible" when the satellite comes up, "Below horizon" when it sets, "Tracking Off" when the scan or dual watch that kept tracking off ends |
| Detail, the status key | The satellite's status (6.2) |

- The radio core takes a key a pass or more after the UI, and the screen shows the old state until then. The state is
  therefore said `UI_VOICE_ANSWER_MS` after the key. `ui_voice_answer` marks a key whose answer is said even when it is
  the same as before, so a second OK on a satellite that can't be tracked isn't met with silence.
- While a satellite is tracked, its Doppler shift moves the frequency every few seconds. That isn't a new channel, so the
  channel readout (5.1) waits until tracking has ended and the old frequency is back (`satellite_tunes`). When Home is
  reached meanwhile, "home" is said at once and the channel follows.

### 5.4 Screens that draw themselves, and screens that open with no key

A screen with its own `draw` gives the readout a `speak` function in its `ui_scr_def_t`. It says what the screen shows,
one text at a time, and returns an ID of what a key can change on it: its page or its value. Called with no `say` it
only returns the ID. A new ID is news and is said; a reading that keeps moving (an age, a signal level) stays out of it.

| Screen | On opening | Then |
|---|---|---|
| GPS | "GPS", then the page: the fix, satellites, position, altitude, speed and time on Status; satellites by system on Sky; the strongest satellites on Signal; the locator on Grid | A new page. With no key, at Menus and above, the fix found or lost |
| Volume | "Volume" and the level | Each level, or "Muted" |
| Freq Trim | The title and the trim ("0.4 ppm") | Each step |
| About, a full message | Every line on the screen | The lines that come into view |
| Diagnostics | The board's lines on the page | The next page |
| Hotspot mode | The state, the frequency and the last call, when it starts and once it runs | "Hotspot stopped" |
| Emergency | "Emergency" and who | |
| Incoming private call | Who calls (from the telephone line, the caller's number, or "Phone line" without one), and "Press PTT to answer" | |

A long text is said line by line, in pieces of up to 47 characters cut between words (`say_piece`), because the screen's
text goes through a buffer that size. At Verbose the screen's hint follows ("OK acknowledge, Back hide").

Every UI pass `screen_self` compares the screen with the one said last, so a screen that opened or closed with no key is
said too:

- An emergency and an incoming call are said at once, over a call too. A transmission that cuts them has them said again
  from the start, and a scan's stop or a battery warning is queued after them instead of cutting them off.
- Any other screen (the crash question, a Bluetooth pairing question) waits until the radio has been quiet for
  `UI_VOICE_BANNER_QUIET_MS` and the last prompt has been said.
- Opening is an event, said at Status and above. Closing and news on the screen need Menus. A screen that closes while a
  call is on the air, and the volume screen timing out, aren't said.

### 5.5 Who called

With Settings > Sound > Say callers on, the radio names the caller once a call has ended (`caller_say`), at Status and
above. `ui_caller_heard` gives the name:

| Mode | What is said |
|---|---|
| DMR | The contact's name or the DMR ID database's whole text (up to 48 characters, as the screen shows it), else the talker alias, else the ID. After a private call to us, also "Private to you" |
| YSF | The callsign |
| P25, NXDN | The ID |

- Only a call that is played counts, and not our own coming back from a hotspot.
- The name comes after `UI_VOICE_BANNER_QUIET_MS` without receiving or transmitting. When the operator answers first,
  it isn't said.
- The same caller isn't named again within `UI_VOICE_CALLER_AGAIN_MS` (one minute), so an over that arrives in pieces is
  named once.
- A call that is played cuts the name of the one before, as spelling a long text takes many seconds. Its own caller is
  named after it, and so is a station whose name was cut, even within the minute. Only the name is cut: once a key or an
  event has spoken after it (`voice_mark`), the call leaves that alone.

The last caller is remembered with the setting off too, for the full status readout (6).

## 6. The status readout

Long USER_3 (and the Actions row) reads the current state in a fixed order and skips what doesn't apply:

| Order | Item | Example |
|---|---|---|
| 1 | Zone and channel, or VFO | "Zone Local. Channel 3, Houston repeater" |
| 2 | Mode | "DMR" |
| 3 | Receive frequency, and when it is outside the radio's bands that it can't be tuned | "four four four point nine two five" |
| 4 | Transmit offset, if split | "plus five megahertz" (or the TX frequency if it isn't a standard offset) |
| 5 | DMR: talk target, timeslot, color code. FM: CTCSS or DCS, then the squelch level. P25: the NAC, digit by digit. NXDN: the RAN and the rate. YSF: the receive DG-ID | "talkgroup 3100, timeslot 2, color code 1" / "tone 103 point 5, squelch 5" / "N A C 2 9 3" / "R A N 1, ninety six hundred bits per second" / "receive D G I D 5" |
| 6 | Power | "power high" |
| 7 | Scan or dual watch, if on | "scan on" / "dual watch on" |
| 8 | Battery | "battery 72 percent" |
| 9 | The last caller heard since the radio started (5.5) | "last caller, Joe Smith" |

A second long press during the readout stops it. With level Brief, only items 1-3 and 5 are read.


As written (2026-12-11): the status key says the brief readout first, the mode, the channel as a channel change says
it ("3, Valley", or "VFO" and the frequency) and the power; the key again while it speaks or within
`UI_VOICE_MORE_PASSES` quiet UI passes after gives the full one above, and round to brief. Actions > Speak status gives
the full one at once (`ui_voice_status(full)`).

As written (2026-12-27): the NAC, RAN and DG-ID are the ones Home's chips show (`say_code`), in dual watch the selected
channel's. A trunked P25 channel has no NAC of its own to say. The squelch is the level in use, as the Quick menu's
tile shows it: the channel's own, else the radio's default, or a change not saved yet. It is said on FM only, with or
without a tone, and 0 is always open. Every word is one packs already had.

On a screen that draws itself (5.4) and in hotspot mode, the status key says that screen again as it is now, each time it
is pressed. The volume screen is the exception, because it closes by itself.

### 6.1 The signal report

A key set to Signal report ([ui.md](ui.md) 3.1) shows the received level as a toast, the S meter and dBm: "S9+20dB,
-73 dBm", "S4, -120 dBm". The toast is said as any toast is (5.1), at Status and above, word by word from the
vocabulary (section 4): "S 9, plus 20 D B, minus 73 D B M". No recording is needed for the readings. In Morse code
(14) it is keyed S9+20DB -73 DBM.

### 6.2 A satellite's status

On the satellite detail screen the status key reads the satellite instead of the channel, every time it is pressed, so
an operator can follow a pass with a directional antenna by ear (`ui_satellite_status`):

| Satellite | What is said |
|---|---|
| Up | The name, "elevation 33 degrees", "azimuth 60 degrees", "sets in 8 minutes", then the receive and transmit frequencies with their Doppler shift |
| Below the horizon | The name, "rises in 14 minutes", the azimuth where it rises, "maximum elevation 36 degrees", when it sets, then the frequencies |
| Tracked, its next pass not predicted yet | The name, the tracking state, "Predicting passes", then the frequencies |
| Not tracked | The name and the tracking state |

Azimuth is in degrees from true north, clockwise. The setting time is left out while it isn't known.

## 7. Making packs

`tools/voicepack.py` (written: `audition`, `build` and `check`, with the vocoder built for the host from `core/mbe` by
`tools/voice/imbe_tool.c`):

1. Collects the texts: every msgid (English) or msgstr of the language's `.po`, and `tools/voice/vocab.<lang>.txt`
   (section 4) and an optional `--words` file. Format strings are split at their placeholders, and each fixed piece
   becomes an entry. Text alternates get a key for each version, spoken as the fullest (3.2). With `--translate`, the
   screen language's entries (`--screen`, default English) keep their keys and take their spoken text from a mapping
   in `tools/voice/translate/`, one `shown<TAB>spoken` line each. A screen text with no line stops the build; a line
   the screen has no text for becomes an entry keyed by its text ([docs/dev/voice-languages.md](../dev/voice-languages.md)).
2. Rewrites each menu text for speech from `tools/voice/say.<lang>.txt`, a committed list of spoken forms: `VFO` -> "V F
   O", `CTCSS` -> "C T C S S", `TX` -> "transmit", `dBm` -> "D B M", `Hz` -> "hertz", `C4FM` -> "C four F M". Rules run
   in one pass, longest first, so one rule's output is never rewritten by another. Vocabulary entries give their spoken
   form themselves and aren't rewritten. Rules also cover symbols (`*` -> "star", `/` -> "or", the share arrows
   dropped) and abbreviations (`Prev`, `Vol`, `10s/dim`); number ranges are read as ranges ("0-9" -> "zero to nine"); a
   lone capital A is read as the letter; and Kokoro's markup, `[word](/phonemes/)`, fixes a word no spelling can
   ("denied"), read as the plain word by other engines.
3. Renders each one with a TTS engine on the host (7.1). A directory of human recordings named by text or key
   (`--recorded DIR`) overrides the TTS one by one, so a volunteer can replace the voice gradually. If several
   keys give the same filename, the plain key keeps the name and the others get `~` and the eight-digit key hash
   before `.wav`. The Windows editor shows the exact name for each entry.
4. Resamples to 8 kHz, band-limits to 300-3,400 Hz, keeps 80 ms before the speech and 150 ms after it (its 10 ms
   windows within 50 dB of the loudest), fades the outer 15 ms, and sets the speech's RMS to -20 dBFS, so menus don't
   jump in loudness. A tighter cut let the vocoder smear a word's ending into an extra sound ("herdn" for "heard").
5. Encodes with `core/mbe/imbe_enc.c` built for the host (as `tests/host` already builds it), and writes the pack.
6. `--audition DIR` also decodes every entry back through `imbe_dec_frame` and writes WAVs: what the radio will play,
   to listen to before flashing. `audition` (without `build`) renders a few sample prompts in several voices, one WAV
   a voice, each starting with the voice saying its own name, to choose a voice by ear. `check PACK --say TEXT` reads
   a pack back as the radio will and writes the entries asked for; `check --all` writes every recording, 100 to a WAV,
   with `list.txt` giving each one's start time and text, to proofread a whole pack by ear.

Measured with a stand-in voice (2026-12-04): the English pack has 1,272 recordings under 1,308 keys, and every entry
comes back from the decoder within 1 dB of the -20 dBFS target. Real voices' timing, so the pack's size, is to be
measured with Kokoro.

Hard rule 2 (no committed audio recordings) stands: packs and their WAVs are build outputs. CI builds the English pack
and attaches it to releases with the firmware, with the engine, model version and SHA-256 recorded in the pack's
release notes so the same pack can be built again. A recorded human voice is published only as a release asset, under
a license its speaker gives.

### 7.1 The voice

What the operator hears has been through 8 kHz, a 4.4 kbit/s vocoder and a small speaker, so a voice is chosen for
clear consonants, a steady mid-range pitch and an even pace, not for natural expression, most of which the vocoder
removes. A voice is chosen by listening to `--audition` output, not to the engine's own samples.

The voice's **license** decides what CI can ship. A pack is redistributed with every release, so the model weights,
and the recordings they were trained on, must allow that.

| Engine | Engine license | Voices | For CI's pack |
|---|---|---|---|
| Windows SAPI 5 (`--engine sapi`) | Windows speech interface | Installed voices, including system installations of RHVoice | Check the selected voice's terms before distributing a pack |
| Kokoro (82M, StyleTTS 2) | Apache 2.0 (the `kokoro` Python package) | Apache 2.0 weights, trained on permissive and public domain audio (its model card); natural sounding; English US and UK and 7 other languages | **Default** |
| Piper | GPL-3.0 since its move to OHF-Voice/piper1-gpl; the old MIT rhasspy/piper is archived | each voice has its own license, and many (lessac and the voices fine-tuned from it) are non-commercial only | Only a voice whose MODEL_CARD is CC0 or CC BY and not fine-tuned from a non-commercial checkpoint |
| RHVoice (`--engine rhvoice`) | LGPL 2.1+ (GPL 3+ with MAGE); run as a program, none of it in the pack | per voice, and not all permissive: Arch Linux packages alan as CC BY-SA 4.0 (a pack made with it is shared under the same terms), Debian ships the English voices in non-free, and the RHVoice Lab voices are CC BY-NC-ND 4.0. Parametric (HTS): plainer than Kokoro, made for screen readers | A personal pack. Shared only after the chosen voice's own license is read; never a Lab voice |
| The operating system's voices (`--engine say` on macOS) | proprietary | for personal use | Not in CI. Allowed for a personal pack |
| Cloud voices (paid AI TTS services) | proprietary | terms vary by service and plan, and change | Not in CI: it would need a paid key, and the pack couldn't be rebuilt by anyone else. Allowed for a personal pack (`--tts`) |
| Human recordings | | the speaker's own license | As an override, or a whole voice, released by its speaker |

Kokoro reads each voice in its own accent: the voice name's first letter is its language code (`bf_emma`: British
English), and `voicepack.py` takes the pronunciation rules from it. The English default is `bf_emma`, chosen by
listening to `audition` output: the higher voices kept their consonants best through the vocoder.

The engines are only run by `voicepack.py` on the host, as a compiler is; none of their code is in the tree or the
firmware, so the GPL of Piper (or of espeak-ng, which some engines use for words their dictionary lacks) doesn't reach
RadioFoundry's code. Any command that reads text and writes a WAV can be plugged in with `--tts`.

### 7.2 Windows Voice Pack Builder

`tools/voice_builder.py` is a wxPython front end to `voicepack.py`. The editor uses the English screen catalog
and vocabulary for every language. A TSV file supplies spoken translations and extra phrases. Saving preserves
translator notes and the order of existing rows. The builder renders a snapshot of the entire list and replaces
the destination only after validating the finished pack. A missing or overlong recording stops the build.

`sapi-voices` lists the SAPI 5 name, language and token ID. Each worker opens the selected token in its own COM
apartment and synthesizes plain Unicode text to a fresh 22,050 Hz, 16-bit mono PCM stream for each prompt.
`--sapi-rate` sets the rate from −10 to 10. Previews and builds share recording overrides, filtering, padding
and gain. The radio preview also encodes and decodes the prompt with the same IMBE tool as the command line.

The Radio page lists boards with a `voice` region in `[flash.stub]`. It calls `rfoundry voice write` with
`--dry-run` for an offline check or `--check` for a readback. The writer checks the header, CRC, a nonempty
index of increasing unique hashes, nonempty frame ranges, the file end and the selected board's capacity.
Comparison and writing require confirmation and use the reviewed pack bytes. Both operations restart the radio.
The editor disables cancellation during transfer. See [Windows build and test instructions](../dev/voice-languages.md#building-the-app).

### 7.3 Writing the pack

`rfoundry voice write` loads the platform's stub into the radio's RAM over the debug link, and the stub writes the
board's voice row (`[flash.stub] voice`): the 4 KB sectors that differ, each checked by CRC. The rest of the row is
erased, so nothing of a longer pack stays behind. Then the radio restarts.

| Radio | Port | What the tool may write |
|---|---|---|
| With its own USB | found by its USB ID | anything but the protected regions (`stubtool.py --write-q128`) |
| On a serial programming cable | the only USB-serial cable, or `--port` | the voice row alone. Any other data flash address is refused before the stub is loaded, because the radio's own data and calibration share the chip |

A write that stops part way leaves the firmware as it was and the stub running: the same command finishes it. A pack
left incomplete fails the radio's CRC check, so the radio doesn't speak from it.

## 8. Settings

| Setting (Settings > Sound) | Values | Default |
|---|---|---|
| Voice prompts | Off; Status (the status key and events only); Menus (+ every menu move); Verbose (+ row numbers, hints and dimmed reasons) | Off, or Menus on a board without a display |
| Phonetic spelling | On, Off | Off |
| Say callers | On, Off (5.5) | Off |
| Tone cues | On, Off (section 15) | Off |
| Speak on power-up | On, Off | Off; On without a display: "RadioFoundry, battery 80 percent, channel ..." |
| Prompt volume | the existing tone volume (`UI_SET_TONE_VOLUME`) | |
| Prompts as | Speech, Morse code (section 14) | Speech |
| Morse speed | 5-40 WPM (section 14) | 20 WPM |
| Morse pitch | 400-1000 Hz, 50 Hz steps (section 14) | 700 Hz |

Without a pack in flash, the level row explains why: "No voice pack: install one with rfoundry voice".

### 8.1 Setting the level with no screen and no computer: a key held at power-on

The operator can always set the level without seeing the screen, the same way every time, on any radio with a pack:

1. Hold the board's voice key (`BOARD_VOICE_BOOT_KEY`) and switch the radio on.
2. If the key is still held 1 s after start, the radio says the first level: "Voice prompts, menus".
3. Keep holding: every 2 s it says the next level, in the order Menus, Verbose, Status, Off, then Menus again.
4. Release the key: the level last spoken is stored, and the radio says "Saved" and starts as usual.

| Radio | Voice key | Why that key |
|---|---|---|
| A radio with a keypad | `#` | Bottom right of the keypad, easy to find by touch. Never part of the board's bootloader entry (each radio's hardware page gives it), which the bootloader checks before RadioFoundry runs; RadioFoundry implements none of the stock firmwares' other power-on combinations |
| A radio with no keypad | the side key the board names, never one used with PTT for its bootloader | |

Details:

- The key is read from the keypad's raw state during start-up, after the settings load and before the input engine
  runs, so the held key never also acts as a key press. PTT held at the same time cancels it, so the bootloader's
  combination and this one can't be confused.
- The levels are spoken even when the stored level is Off: that is the point. Without a pack, each level is a count
  of beeps (one for Menus, two for Verbose, three for Status, one long for Off), and "Saved" is the confirmation beep.
- A key pressed by accident while switching on (a hand gripping the radio) does nothing unless it is still held a
  second later, and even then the radio says what it is doing, so nothing changes without the operator hearing it.
- Resetting the settings (Settings > Advanced > Reset settings, and `codeplug_start_new`) keeps the voice level and
  flags, so a blind operator isn't left with a silent radio after a reset.
- The same setting can be written from a computer: `rfoundry voice level menus`, and the CPS's settings page.

As written: the level is `settings_t.voice_flags` bits 0-1 (`SETTINGS_VOICE_*`), phonetic spelling bit 2 and the
ready signal bits 3-4, Say callers bit 6 and Tone cues bit 7, in a byte appended to page 1 (offset 414), which older records have as 0 (Off, the tone). Builds from before Bluetooth's `bt_flags` kept it at offset 407; a build with voice prompts and without Bluetooth moves it at load ([settings-store.md](settings-store.md) 3). The UI task runs the key (`ui_voice_boot_step`) after the splash, when the radio core is
ready, rather than before the input engine; the key's events are dropped with the splash's. It waits up to 3 s for
the pack check before the first level, so a radio with a pack speaks rather than beeps. The voice key is the keymap
entry whose DTMF digit is `#`; a board without one has no power-on key yet. `rfoundry voice level` and the CPS page
aren't written. The next level comes 2 s after the last, but never before the last has been said and
`UI_VOICE_BOOT_AFTER_MS` (500 ms) more have passed: in Morse code "VOICE PROMPTS MENUS" takes longer than the step.

The ready signal (Settings > Sound > Ready signal, `UI_SET_VOICE_READY`, `settings_t.voice_flags`): once per start, when
the pack check is done (`voice_pack_pending` false), at any level but Off. Tone, the default: two rising notes
(`UI_BEEP_READY`, the beep engine's `BEEP_SYSTEM_BACK`). Voice: "ready". Either way an error tone when the pack is
missing or damaged, so the operator knows whether the radio will speak. Off: nothing.

## 9. OpenGD77 voice prompt files

open-firmware-cps.md 7.6 left open whether to read the OpenGD77 file. This design doesn't depend on it:

- Its frames are AMBE+2 and need the stock codec on the radio. Releases don't ship the codec, and an FM-only build has
  none.
- Entries 88 onward follow another firmware's string order, which is interop data we don't have under the clean-room
  rules (docs/CLEANROOM.md).

A later, optional reader could play its first 88 fixed entries (digits, letters, units) on a radio whose codec is
loaded. That is a separate decision, not part of this.

## 10. Tests

| Test | Checks |
|---|---|
| `tests/host/voicePackTest.c` | header and CRC, binary search, a missing hash, a truncated pack, an entry at the flash area's end |
| `tests/host/voiceTextTest.c` | frequencies, numbers, callsigns (phonetic and not), mixed names, accented letters, the fallback to spelling |
| `tools/rfoundry/tests/test_voicepack.py`, `test_voice_builder.py`, `test_voice_window.py` | the pack's layout and keys, word lists and translations, the Voice Pack Builder |
| `tests/host/voiceMorseTest.c` | the text as Morse characters (section 14.1): folding, numbers, the abbreviations, the cut at a word; ITU punctuation; the S meter (6.1) |
| `tests/host/voicePlayerTest.c`, Morse | with no pack, each element and gap to the sample at the speed and pitch, a word space between texts and after them, texts longer than a piece, a key's stop, a transmission, the switch back to speech |
| `tests/host/uiVoiceTest.c` | what each key, banner, self-opened or self-drawn screen and ended call says on the simulated UI, at each level |
| `uiFlowTest` flows | menu moves queue the expected texts (`said=` from `voice.last`); a redraw queues nothing; a key flushes; PTT flushes |
| SIL | a pack built by `voicepack.py` decodes through `imbe_dec_frame` to PCM whose level matches the target |
| HIL `test_voice.py` (`feature("voice")`) | `voice.pack` reports the installed pack; the status key queues the readout; `voice.dec_max_us` stays under 5,000 on each platform |

## 11. Order of work

1. (Written, 2026-12-05.) Player, pack reader and `rfoundry voice write`; digits and the status readout on one
   HR_C6000 radio and one HR_C7000 radio. This alone gives the button readout.
2. (Written, 2026-12-05.) `voicepack.py` with Kokoro; the English pack in CI still to come.
3. The menu hook (5.1): written 2026-12-08 for list screens and Home's channel (`ui_voice_key_done`, after each press
   in the UI task; `tests/host/uiVoiceTest.c`). The level and phonetic settings (8) and the power-on key (8.1):
   written 2026-12-09.
4. Home and the other drawn screens, then events (channel change, scan hold, battery, caller after a call). Quick
   settings, the text editor and the digit entry: written 2026-12-10 and 11. Channel changes, a scan's stop on a
   signal (its channel), a scan that ends by itself (where it ended; a key's start and stop have their toasts), and the
   battery going low or critical ("battery low, 15 percent"): written 2026-12-11, at Status and above (`events` in
   `ui_voice_tick`). A refused transmit: Home shows NO TX and why while PTT is held, when the radio core keeps prompts
   quiet, so the reason and its fix are taken then and said once PTT is let go ("Can't transmit, No repeater
   answered, Check CC and range"): written 2026-12-14. A message's sender and the result of something sent, from their
   banners (5.1): written 2026-12-17, untested on a radio. The other banners (5.1), the screens that draw themselves or
   open with no key (5.4) and a call's caller (5.5): written 2026-12-24, untested on a radio. The TOT warning is still
   to come.
5. Menus on by default for radios without a display, language packs, the web installer step and recorded voices.

## 12. Making room on a full radio: the voice profile

The player needs about 2.4 KB of RAM and 4-8 KB of flash (estimated). A board whose build has less free than that gets
a `voice` build profile that keeps its digital voice modes and takes the room from the display's colors and from
GPS. Each board's measured figures and choices go on its hardware page.

| Change | RAM | Flash | What the operator loses |
|---|---|---|---|
| Frame buffer at 1 bpp instead of 4 (`GFX_INDEXED=0`, `GFX_FB_BYTES` = width x height / 8) | three quarters of the 4 bpp buffer: -7,680 B at 160 x 128 | small: the palette code goes, a mono row writer comes | colors; the screen is two-tone text, as on the monochrome radios |
| `CONFIG_UI_COLOR=n` | | saves the theme and highlight color settings | Theme, Highlight color and Filled status bar rows |
| `CONFIG_GPS=n`, `CONFIG_GPS_SKY=n`, `CONFIG_DMR_GPS=n`, `CONFIG_DMR_LRRP=n` | | about -42 KB measured on one board | GPS on a radio with a module; APRS still sends a position set by hand (Settings > My radio) |
| `CONFIG_VOICE=y` | about +2,400 B (own decoder scratch) | +4-8 KB, estimated; less where `CONFIG_IMBE` is already on | |

GPS goes in this profile because its room is better spent on speech for the people it is built for. An operator who
wants it builds the profile with `CONFIG_GPS=y CONFIG_GPS_SKY=y`; it costs flash, not RAM.

A board with the room for the player needs no profile: its voice build is `CONFIG_VOICE=y` and nothing else changes.

As written: GPS stays (satellite passes and positions are useful without the screen); the profile takes the room
from what a voice operator can't use: the screen in another language than the pack's (`CONFIG_LANG_*=n`), the GPS sky
view (`CONFIG_GPS_SKY=n`), and the USB network adapter (`CONFIG_USB_NETWORK=n`). Each board's hardware page has its
switches and measured savings.

The screen stays readable for a sighted helper: gfx already draws at 1 bpp (the monochrome radios run that way,
[feature-matrix.md](../feature-matrix.md)), and the UI's monochrome look is the one those radios show. A color panel's
driver needs one addition: a row writer that turns 1-bit rows into two RGB565 colors (`st7735_write_rows_mono`, beside
`st7735_write_rows_indexed`), and the board's display with `.bpp = 1` under the profile.

With RAM to spare, the player gets its own 2 KB scratch, so a prompt can be ducked over a P25 or Voice FR call (5.2).
Whether two decoders fit in one 20 ms block on the board's MCU is measured before that is turned on; until then the
prompt suspends the call's decode. If RAM runs short, the player borrows the call's scratch (5.2) and saves its own
2 KB. If flash runs short, the diagnostics page (`CONFIG_DIAG=n`) and the crash log screen (`CONFIG_CRASH_SCREEN=n`;
the debug link still reads the record) go next.

Build: `make BOARD=<board> PROFILE=voice`, a board.toml extra like `chinese`, built by CI so its size is checked on
every pull request.

The voice images for a test release: `tools/voice/release_voice.py --version <v> [--toolchain arm|csky]` builds the
`voice` extra of every board that has one, once for each value of its build options, and packages each image with
`tools/release.py` (its `.json` and a `SHA256SUMS` line). It fails on a build warning. The `voice-firmware.yml`
workflow runs it for each toolchain, the C-SKY boards in the csky-elf image as CI builds them, and keeps the images as
one artifact.

## 13. Open questions

- A board with a 2 MB data flash: where 0.9 MB goes in its map, or whether its pack has fewer entries.
- Some radios have a stock voice prompt chip (their hardware pages): what it is, and whether it is worth driving. This
  design doesn't need it.
- Decode time on the STM32F4 radios, which hasn't been measured.
- On HR_C6000 radios, ducking FM (5.2): whether the FM receive RAM sounds right as speech with the receive filters
  on, and whether the switch to and from the MCU's mix clicks.

## 14. Morse code

An operator who reads Morse code can have the prompts keyed instead of spoken: Settings > Sound > Prompts as, Morse
code. The same texts go out at the same levels (8), as a tone at a set speed and pitch. No voice pack is needed, so a
radio with a voice build and no pack can use it.

| Setting (Settings > Sound) | Values | Default | Stored |
|---|---|---|---|
| Prompts as | Speech, Morse code | Speech | `voice_flags` bit 5, `SETTINGS_VOICE_MORSE` |
| Morse speed | 5-40 WPM, on the PARIS standard | 20 WPM | `voice_cw_wpm` |
| Morse pitch | 400-1000 Hz, 50 Hz steps | 700 Hz | `voice_cw_pitch`, in 10 Hz |

A factory reset keeps all three, as it keeps the level ([settings-store.md](settings-store.md) 3).

### 14.1 What is keyed

Each text a prompt says (`voice_say`) becomes Morse text (`voice_morse_text`, `core/radio/voice_morse.c`):

| Rule | Example |
|---|---|
| Letters in upper case, digits, and the punctuation of ITU-R M.1677-1 (`. , : ? ' - / ( ) " = + @`) | Valley: VALLEY |
| A Latin-1 letter without its accent; any other character left out, while control codes, icons and a Chinese catalog's characters part words | Café: CAFE; 100%: 100 |
| A number's zeros at the end of its decimals dropped, as an operator reads a frequency | 438.500000: 438.5 |
| The `.`, `,` and `:` the screen ends a word with dropped, long characters in Morse | Saved.: SAVED |
| The radio's own words as operators abbreviate them, and as the screen shows some | power PWR, channel CH, talkgroup TG, timeslot TS, color code CC, private PC, battery BAT, transmit TX, receive RX, megahertz MHZ, kilohertz KHZ, hour H, minute MIN; percent left out |
| A satellite's pass (5.3, 6.2) in the terms satellite operators use | rises in AOS, sets in LOS, elevation EL, maximum elevation MAX EL, azimuth AZ, degrees DEG |
| Plus and minus as `+` and `-`, joined to the number after them | plus 5 megahertz: +5 MHZ |
| The names the text editor says for the characters it types, as the characters | comma `,`, question mark `?`, at `@` |

A text is cut at a word at 95 characters. Each text is followed by a word space (7 units), so texts queued one after
another, or later, never run together. At 20 WPM the brief status readout, FM 3 VALLEY PWR HIGH, takes about 12 s;
any key stops it, as it stops speech.

### 14.2 The keyer

The player (`core/radio/voice.c`) keeps the Morse text in a 256-character ring beside the pack's frames: the UI task
writes it (`voice_say`) and the audio side reads it. The audio side takes the text in pieces of up to 40 characters
(a `morse_t`), cut after a word, steps each with `morse_next` (`core/radio/morse.h`, the CW ID's timing: dot 1 unit,
dash 3, gaps 1, 3 and 7, a dot 1200 / WPM ms) and plays each element through the beep engine's tone generator
(`beep_gen_t`, its 2 ms fades) at a beep's loudness for the tone volume (`BEEP_AMP_PER_LEVEL`). Elements start and end
to the sample, inside the 20 ms blocks. Everything else is the speech path's: the beep stream (5.2), received audio
12 dB down under it, a key stops it (`voice_stop`), PTT drops it, and `voice_queued` and `voice_busy` cover it.

With Morse on, `voice_ready` is true with or without a pack, and `voice_pack_pending` false, so the ready signal and
the power-on key (8.1) don't wait for the pack check. Switching between speech and Morse drops what the other had
queued. The UI hands the settings to the player on every pass (`voice_set_morse`, `player_sync` in
`core/ui/ui_voice.c`). The debug link's `voice.morse` gives the speed in use (0: speech) and `voice.morse_chars` the
characters queued.

Build switch `CONFIG_VOICE_CW`, on with `CONFIG_VOICE` and needing it ([build-config.md](../build-config.md)).

## 15. Tone cues

Short tones that tell where a key left the cursor and what it set, for a user who wants fewer words or none. Settings
> Sound > Tone cues (`SETTINGS_VOICE_CUES`, `voice_flags` bit 7; off by default) turns them on, with or without spoken
prompts and without a voice pack. They play through the beep engine at the tone volume.

| Cue | When | Sound (`core/radio/beep.c`) |
|---|---|---|
| A list's first row | A key moves the focus onto row 0 of a list of two or more | Two tones at 1760 Hz, 45 ms each (`BEEP_CUE_TOP`) |
| A list's last row | A key moves the focus onto the last row, also by wrapping up from the first | Two tones at 330 Hz (`BEEP_CUE_BOTTOM`) |
| A value's place | A key changes the focused row's value, or the value lands a pass later (`follow_value`) | One 70 ms tone, from 523 Hz (lowest) to 1319 Hz (highest) in five steps (`BEEP_CUE_1`..`5`) |
| The power level from its toast | A power key, a side key set to power, or the Quick Power tile (`power_toast` calls `ui_voice_cue`) | The level's place among the radio's levels, as above |
| Dual watch on or off | Each start and stop (`ui_dual.c` calls `ui_voice_cue_after`): the Quick tile, which closes Quick, a side key, a watch that ends by itself. `UI_VOICE_CUE_SETTLE_MS` (250 ms) after the request (`radio_req_beep_after`): the start or stop retunes at once, and a cue begun with it isn't heard | The highest or the lowest value tone |
| Monitor on or off | The Quick tile and a side key (`quick_monitor`), the settle time later: the squelch reroutes the audio | The highest or the lowest value tone |
| A Quick tile a toast answers | Bandwidth, VOX, Timeslot, Send GPS, Digital monitor, Privacy: `ui_voice_quick_watch` watches the pressed tile and cues its new place the settle time after it lands, unless a cue already answered for the press | Its new place |
| A value at its end | Up or Down past the end of a number that doesn't wrap: a Settings number (Default power, Brightness) and the channel editor's TX timeout (`ui_voice_cue_limit`) | The error tone (`BEEP_ERROR`), after the key's own beep |
| The keys locked | A lock by a key or by itself (Auto-lock), and any key pressed while locked | A slurred octave down, 1319 then 659 Hz (`BEEP_CUE_LOCKED`) |
| The keys unlocked | The unlock hold | A slurred octave up, 659 then 1319 Hz (`BEEP_CUE_UNLOCKED`) |

The place comes from the row, not its text, so the cues are the same in every language: `ui_item_t.cue`, 1-5, or 0
for a row without one. `ui_cue_of(k, n)` spreads choice k of n over the five steps: off and on are 1 and 5, three
choices 1, 3 and 5. A Settings row sets it from its type (`set_cue` in `core/ui/ui_menus.c`): a toggle, a list's
choice in its order, a number in its range. The channel editor (`chinfo_cue`) gives the power level, the offset's
direction (minus, simplex, plus), the slot, the color code and its on/off rows; a Quick tile (`ui_quick_cue` in
`core/ui/ui_screens.c`) the power level, the squelch, the offset's direction, the slot, the color code, the DG-IDs,
brightness and its on/off tiles. Another screen that builds its rows itself sets the cue where it fills the row. The
lock cues follow `ui_st.locked`, checked after each key and on each pass. The list's own follower (`follow_value`)
doesn't cue a value when a cue already played for its key (`follow_cues`, from `cue_count` before the key).
A screen opening, a filter's match and a value a toast answers (the Mode tile) get no cue; the voice says those.
`ui_voice.c` plays the cues from the key handling it already does (`list_done`, `follow_value`), so they are in voice
builds only for now (`CONFIG_VOICE`).

Tests: `tests/host/uiVoiceTest.c` (the ends, a value's lowest, middle and highest step, cues with speech off, the lock,
a key while locked and the unlock, the power key, the Power and VOX tiles); the beep reel plays each cue.

