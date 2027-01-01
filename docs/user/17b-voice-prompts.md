<!-- SPDX-License-Identifier: MIT -->

# Voice prompts

The radio can speak: the menus as you move through them, the channel as it changes, the status on demand, and short
confirmations. It plays recordings from a **voice pack** installed in the radio's data flash, made on a computer with a
speech synthesizer. Nothing is synthesized on the radio. The design is in
[docs/spec/voice-prompts.md](../spec/voice-prompts.md).

> **Not every radio has this.** It needs a build with voice prompts and room in the data flash for the pack. The
> radio reference says which of your radios does, which key speaks the status, and anything particular to the radio
> ([Radio reference](23-radios.md)).

## Getting started

1. Install a firmware built with voice prompts.
2. On Windows or a Mac, use the [Voice Pack Builder](#voice-pack-builder) to make and install a pack.
   You can also [make a pack on the command line](#making-a-pack) and write it with this command.

   ```
   rfoundry voice write voice-en.rfvp --board <your radio>
   ```

   The radio restarts when the write is done. A radio programmed over a serial cable is found when that is the only
   USB-serial cable on the computer. With more than one, add `--port` and the cable's port.
3. Voice prompts start **Off**. Hold **#** while switching the radio on. After about a second the radio says "Voice
   prompts, menus". Let go: it says "saved" and starts talking.

A firmware built with voice prompts makes room for them on a radio that is nearly full: the screen is two-tone, and a
few things an operator listening rather than looking doesn't use are left out. Which ones, by radio:
[the radio's page](23-radios.md).

## Levels

| Level | What is said |
|---|---|
| Off | Nothing, the status key included |
| Status | The status key, the channel when it changes, a scan's stops, battery warnings, confirmations, emergencies, and anything else the radio shows by itself |
| Menus | Status, and every move in the menus: each screen's title, the focused row and its value |
| Verbose | Menus, each row's place in its list ("3 of 12"), and what the keys do on some screens |

Set the level in **Settings > Sound > Voice prompts**, or without the screen at power-on:

1. Hold **#** while switching the radio on.
2. The radio says "Voice prompts, menus", then every 2 seconds the next level: verbose, status, off, and round again.
3. Let go when you hear the one you want. The radio says "saved".

PTT while holding cancels and stores nothing. Without a voice pack the levels are beeps: one for Menus, two for
Verbose, three for Status, an error tone for Off. A settings reset keeps the level.

**Ready signal** (**Settings > Sound**): when the radio has started and checked its voice pack, it plays two rising
notes (Tone, the default), says "ready" (Voice), or nothing (Off). An error tone instead means there is no working
pack: the radio won't speak. At voice level Off there is no ready signal either.

**Phonetic spelling** (**Settings > Sound**, under Voice prompts) says letters as "alpha, bravo" instead of "a, b":
callsigns, single letters and names the pack has no recording for.

## What is said

Any key stops what is being said and the radio answers the new key, so you never wait for it to finish. With voice
prompts on, a key works with the screen dark too: the first press isn't spent only on waking the display.

| Where | What you hear |
|---|---|
| A menu or list | On opening: the title, then the focused row ("Display, Brightness, 100%"). Up / Down: the row, its label then its value. A change: the new value. A dimmed row adds "unavailable"; an empty list says so |
| Home | "home" when you come back to it. A new channel, from a key or the channel knob: its place in the zone and its name ("3, Valley"); a new zone first says "zone" and its name. The VFO: "VFO" and the frequency. On a channel outside the radio's bands, "Can't tune this frequency" follows: nothing can be heard there |
| Quick settings (**\***) | "Quick", then the focused tile with its key's digit, name and value ("5, Power, High"). When the transmit and receive tones differ, the Tone tile says both ("transmit 100, receive 67"). A tile you change says the new value, or the tile's confirmation ("VFO: YSF") |
| Typing a name or message | On opening: the mode and the text so far. Each key: the character it typed, or the next one in its place as you press the key again. Back: "deleted" and the character. **#**: the new mode ("numbers") |
| Typing a frequency | Each digit, and "deleted" for Back. OK: the new frequency |
| Typing a number into a row (a frequency, an ID, a position) | On opening: "numbers" and what is there, or "empty". Then each digit, "deleted" and the digit for Back, and the whole value when you leave the row |
| Find, and digits typed into a list | The digit, then the first row that is left. When nothing fits, "No match: Back deletes a key" |
| Confirmations | The short messages the screen shows ("Saved to channel", "Save busy: try again"), after what the key said |
| Monitor toggle (a [key you set](17-settings.md#keys-key-8)) | On FM, "Monitor, On" or "Monitor, Off". On DMR, "Digital monitor on" or "Digital monitor off". On P25, NXDN and YSF, that it is for FM only |
| Scan | Starting and stopping with the key: its confirmation. Stopping on a signal: the channel. Ending by itself: where it ended |
| Dual watch | The channel you selected when it changes, not the receiver's hops between the two |
| Satellite passes | The name, the time until the pass and its highest elevation ("ISS, in 1 hour 23 minutes elevation 45 degrees"). While the radio works them out, "Predicting passes", then the first pass |
| A satellite's screen | The name and what tracking does, or why it can't start ("No frequencies", "Dual watch on"). "Visible" when the satellite comes up and "Below horizon" when it sets, without a key. The status key gives its direction ([Satellites by ear](#satellites-by-ear)) |
| Battery | "battery low" and "battery critical", with the percent, once each |
| Transmit refused | When PTT gets only an error beep: once you let go, the reason and what to do ("Can't transmit, No callsign set, Set callsign in My radio") |
| Messages | A message arriving: "Message from" and the sender, after the message tone. Press **#** within 8 seconds to open the message and hear its beginning. A message you sent: "Delivered to", "Sent to" or "No answer from" and the name. The radio waits until a call ends before it speaks |
| Radio check, call alert and zone sharing | The result of what you sent, such as "No answer from" and the name |
| Emergency | "Emergency" and who sent it, at once, even over a call. If you transmit before it is finished, the radio says it again afterward |
| Incoming private call on a trunked system | Who calls and "Press PTT to answer", at once. For a call from the telephone network, the caller's number, or "Phone line" when the system didn't send one |
| Call alert, private call, a zone or channel sent to you | Who it is from, after the call ends |
| Questions the radio asks by itself | The whole question and the first answer, for example after a crash or when a Bluetooth device wants to connect |
| Switching off and key lock | "Switching off in 1 min, Any key keeps it on". When the keys lock by themselves, "Keys locked" and how to unlock them |
| GPS | The fix, satellites, position, altitude, speed and time. **Up** and **Down** change the page (Status, Sky, Signal, Grid) and read it. "3D Fix" or "Searching" is said without a key when that changes |
| Volume and Freq Trim | The value on opening, then each step |
| About and a message opened in full | Every line on the screen, then the lines that come into view as you scroll |
| Hotspot mode | The state, the frequency and the last call when it starts, and "Hotspot stopped" at the end |
| The end of a call | Who called, if you turn that on ([Who called](#who-called)) |
| The status key | The mode, the channel ("FM, 3, Valley") and the power. Press it again while it speaks or within a few seconds for the full status: the zone or VFO, channel, mode, frequency and offset, the talk target, timeslot and color code (DMR), tone and squelch level (FM), NAC (P25), RAN and rate (NXDN) or receive DG-ID (YSF), power, scan or dual watch, battery and the last caller. **Actions > Speak status** in the menu gives the full status at once. On the GPS, About, Emergency and similar screens, and in hotspot mode, the key reads that screen again |

Numbers are read as numbers ("146.52" is "one four six point five two"), a value with its unit written short as the
number then the letters ("+7.6M": "plus seven point six M"), and callsigns letter by letter.

## Who called

Turn on **Settings > Sound > Say callers** to hear who called after each DMR, P25, NXDN or YSF call. The radio waits
until the call has ended, then says the caller's name from your contacts, or everything the DMR ID database has about
them, such as the callsign, name and town. If it has neither, it says the talker alias, the callsign or the ID. After a
private call to you it adds "Private to you".

The radio doesn't repeat the same caller within a minute, and it stays quiet if you press PTT before it has spoken. If
a new call comes in while it is still saying the name, it stops so you can hear the call, and names the new caller
after it. Say callers is off at first, because on a busy talkgroup the names fill the pauses between calls.

## Tone cues

Turn on **Settings > Sound > Tone cues** to hear short tones as you move through menus and change settings. They work
with spoken prompts or without them, and they don't need a voice pack.

| Tone | Meaning |
|---|---|
| Two high tones | You reached the first row of a list |
| Two low tones | You reached the last row of a list |
| One tone, low to high | The setting you changed is now at that place among its choices |
| Two notes falling an octave | The keys are locked. You also hear this if you press a key while they're locked |
| Two notes rising an octave | The keys are unlocked |
| The error tone | You pressed Up or Down at the end of a number that doesn't wrap around, such as Default power |

A setting's tone rises with its place among its choices. Off is the lowest tone and On the highest. For a setting with
three choices, such as Low, Medium and High, the tones are low, middle and high. A number, such as Brightness, gets a
higher tone the closer it is to its highest value. The tones play at the **Tone volume**.

The tones cover the Settings menus, the channel editor, the Quick menu tiles and the power key. A repeater offset sounds
low for minus, middle for simplex and high for plus. Tone cues are in builds with voice prompts.

With the setting off you can still ask: press the status key twice for the full status, which ends with the last caller,
or open **OK**, **3** (Recent).

The radio spells the name letter by letter, as it does the names of your zones, channels and contacts. A voice pack is
the same for everyone, so it has no recordings of your names. Words that are in the pack anyway are said whole.

## Morse code

If you read Morse code, the radio can send its prompts as Morse code instead of speech. Set **Settings > Sound >
Prompts as** to **Morse code**. The radio then sends everything it would say, at the same [level](#levels), as a Morse
tone. Morse code doesn't need a voice pack, so it works with any firmware built with voice prompts, even before you
install a pack.

| Setting (**Settings > Sound**) | Values | Default |
|---|---|---|
| Prompts as | Speech, Morse code | Speech |
| Morse speed | 5 to 40 WPM | 20 WPM |
| Morse pitch | 400 to 1000 Hz | 700 Hz |

The radio sends what the screen shows, in capitals, with a few changes that keep it short:

| On the screen or in speech | In Morse code |
|---|---|
| Power, Channel, Talkgroup, Timeslot, Color code, Battery | PWR, CH, TG, TS, CC, BAT |
| Transmit, Receive | TX, RX |
| Megahertz, kilohertz | MHZ, KHZ |
| Hours, minutes, degrees | H, MIN, DEG |
| A satellite rises in, sets in | AOS, LOS |
| Elevation, maximum elevation, azimuth | EL, MAX EL, AZ |
| A frequency such as 438.500 | 438.5 |
| An offset such as plus 5 megahertz | +5 MHZ |
| A percentage such as 72% | 72 |
| A letter with an accent, such as É | E |
| A full stop, comma or colon at the end of a word | Nothing |

For example, the status key's short readout on an FM channel is FM 3 VALLEY PWR HIGH. Any key stops the Morse code,
just as it stops speech, and the radio answers the new key right away.

When you hold **#** at power-on to choose the level, the levels are sent in Morse code too, and the next level starts
after the previous one has been sent. With the ready signal set to Voice, the radio sends READY.

## Signal report

To check the signal you receive, set a key to **Signal report** in **Settings > Keys**. Each press shows the level on
the S meter and in dBm, such as "S9+10dB, -83 dBm" or "S4, -120 dBm". With voice prompts on, the radio reads it out:
"S 9, plus 10 D B, minus 83 D B M", or S9+10DB -83 DBM in Morse code. From 30 MHz up, S9 is -93 dBm and each S unit
is 6 dB.

On FM the reading is the signal on the channel at that moment, with the squelch open or closed, so on a quiet channel
it gives the noise level. While you transmit there is nothing to measure, and the radio shows "No signal reading".

## Satellites by ear

You can follow a satellite's pass without the screen. [Satellite tracking](18-satellite.md) explains how to load
satellites and what the radio needs to predict their passes.

1. Open **OK**, **6** (Tools), then **Satellite**. The radio says "Predicting passes", then the first pass.
2. Choose a pass with **Up** and **Down**, and press **OK** to track it. The radio says the satellite's name, then
   "Below horizon" if it isn't up yet.
3. Press the status key to hear when the satellite rises, at which azimuth, and how high it gets. Turn your antenna
   to that azimuth.
4. When the radio says "Visible", the satellite is up. Press the status key as often as you like to hear its elevation
   and azimuth now, how long until it sets, and the receive and transmit frequencies.
5. Press **Back** to stop tracking. The radio says "Tracking stopped" and returns to your channel or VFO.

If the radio says "Dual watch on", "Scan on" or "Hotspot on" in step 2, that mode keeps tracking off. Turn it off, then
press **OK** on the satellite again.

Azimuth is counted in degrees from true north, clockwise: 90 is east, 180 is south and 270 is west. Elevation is 0 at
the horizon and 90 overhead. While you're on a satellite's screen the status key always reads the satellite. To hear
the channel or the battery, go back to Home first.

In Morse code the same readout is short: ISS EL 33 DEG AZ 60 DEG LOS 8 MIN RX 145.7988 TX 437.8036.

## Received audio

A prompt plays over a call: the received audio is turned down 12 dB while it speaks and comes back after. On some
radios FM is muted instead while a prompt speaks, as their FM audio doesn't pass through the radio's own mixing; the
radio reference says which. PTT silences a prompt at once.

## Voice Pack Builder

The Voice Pack Builder makes a pack from a voice installed on your computer, lets you listen to and correct each
prompt, and writes the pack to the radio. It works with NVDA, JAWS and VoiceOver.

**On Windows**, run the standalone `RadioFoundryVoiceBuilder.exe`. If you use the ZIP, extract the entire archive
and keep the `_internal` folder beside the program. Both versions include the encoder and the tools for writing the
pack. The program isn't signed yet, so Windows may warn about it:

- **"Windows protected your PC"** (SmartScreen): select **More info**, then **Run anyway**.
- **"Part of this app has been blocked"** (Smart App Control, on Windows 11): it blocks unsigned programs with no
  way to allow just this one. Run the builder from source instead until a signed version exists.

To run from source or build either version, see [Building the app](../dev/voice-languages.md#building-the-app).

**On a Mac**, download the ZIP for your Mac: Apple silicon or Intel. To check which you have, open **About This Mac**
from the Apple menu. A Mac with Apple silicon lists a **Chip**, and an Intel Mac lists a **Processor**. Open the ZIP,
then move the **RadioFoundry Voice Builder** app from its folder to your Applications folder. The folder's README.txt
sums up how to use the app. The app includes the encoder and the tools for
writing the pack.

The app isn't signed yet, so macOS stops it the first time you open it:

- **macOS 15 Sequoia and later:** open the app and close the warning. Then open **System Settings**, go to **Privacy &
  Security**, and select **Open Anyway** below the message about RadioFoundry Voice Builder. Confirm with your
  password, then select **Open Anyway** once more.
- **macOS 14 and earlier:** Control-click the app, choose **Open**, then select **Open** in the warning.
- **From Terminal**, on any version: `xattr -dr com.apple.quarantine "/Applications/RadioFoundry Voice Builder.app"`.

After that, the app opens normally.

To run the builder from source instead, install the Xcode command line tools once (`xcode-select --install`), then
run these commands in Terminal from a copy of RadioFoundry:

```
python3 -m pip install -r tools/voice/requirements.txt
python3 tools/voice_builder.py
```

The voices are the Mac's own, the ones VoiceOver uses, including Eloquence and the enhanced and premium voices you
have downloaded. Apple's voices are for your own use, so build your own pack rather than sharing one. On a Mac, the
shortcuts below use the Command key where they say Ctrl, except Ctrl+Tab, and the F keys may need the Fn key.

### Make and listen to a pack

1. Leave the radio's menus in English. On the **Build** page, choose the language you want to hear and a voice
   that speaks it. The included Polish, Croatian, Slovenian and Russian texts are drafts. Have a native speaker
   review them before use.
2. Choose an installed voice. If you've just installed one, select **Refresh voices**. On Windows these are the
   SAPI 5 voices, RHVoice voices installed for Windows among them; a voice installed only as an NVDA add-on may be
   missing. On a Mac they are the system voices.
3. Press **Ctrl+F** and search by English menu text or pronunciation. Press **Enter** to move to the results.
   Use the arrow keys to select a prompt, then **Tab** to edit **Spoken text**. **Add phrase** lets you enter a
   name exactly as the radio displays it, then choose how the radio should say it.
4. Press **F5** to hear the prompt through the radio codec or **F6** to hear it before encoding. Adjust **Speech
   rate** and the pauses before and after each recording. To use your own recording, put a PCM WAV file in the
   **WAV folder** with the exact **Recording filename** shown for the selected prompt. It takes priority over speech
   synthesis. Clear the folder field to use the voice for every prompt.
5. Press **Ctrl+S** to save your edits as a TSV file. Use **Ctrl+T** to open a saved translation. Keep this file if
   you want to edit the words later. The pack contains audio and lookup keys.
6. Press **Ctrl+B** and choose where to save the `.rfvp` file. The builder includes every prompt, even when the
   search shows only a few. Press **F8** to read the progress report. **Escape** cancels a build after the current
   prompt and keeps the previous file.

Use **Tab** and **Shift+Tab** to move between controls, **Ctrl+Tab** to switch pages, **Escape** to stop a preview
and **F1** for help. Check the voice's license before sharing a pack.

### Check and install a pack

1. The **Radio** page opens after a build. You can also press **Ctrl+O** to open an existing pack without a
   synthesizer. To hear a recording, enter a single label such as `Settings` in **Screen text** and press **F5**.
2. Select your radio model and choose **Check file offline**. This checks the file and available space without
   connecting to a radio. The list includes models with space reserved for a voice pack.
3. Connect only the selected radio and start it normally with RadioFoundry running. Leave **Serial port** blank
   for automatic detection or enter the port, such as `COM3` on Windows or `/dev/cu.usbmodem101` on a Mac.
4. Choose **Write to radio**. Check the model, port and file in the confirmation dialog before you agree to replace
   the installed pack. Keep the cable connected until the operation finishes and the radio restarts.
5. To check an installed pack, choose **Compare with radio**. This reads the voice area and restarts the radio.
   If prompts are off, [choose a level](#levels) at power-on.

### If something goes wrong

The builder writes each error, with the details a developer needs, to a log file. Attach it to a
[voice prompts issue](https://github.com/KB5ELV/radiofoundry-eyes-free/issues/new?template=voice_prompts.yml). Press
**F1** to see where the log is.

| Computer | Log file |
|---|---|
| Windows | `%LOCALAPPDATA%\RadioFoundry\voice-builder.log` |
| Mac | `~/Library/Logs/RadioFoundry/voice-builder.log` |

## Making a pack

`tools/voicepack.py` makes the pack from the radio's own texts and a word list, with a speech synthesizer on the
computer, and puts every recording through the radio's voice codec, so what you hear when auditioning is what the radio
plays. Rebuild the pack after updating the firmware when the release notes say the pack gains words: a pack built
before spells a new word out letter by letter.

| Synthesizer | How | Sound |
|---|---|---|
| Kokoro (the default) | `python3 tools/voicepack.py build --voice bf_emma`; Python with `kokoro` installed | Natural |
| Windows SAPI 5 | Run `python tools/voicepack.py sapi-voices` and use `--engine sapi --voice "name"` with the name or ID from the list. Adjust the rate with `--sapi-rate` from −10 to 10 | Depends on the installed voice |
| RHVoice | `--engine rhvoice --voice slt` (or `alan`); RHVoice's `RHVoice-test` on the computer ([below](#rhvoice-in-a-linux-container)) | Plainer and crisp, made for screen readers |
| eSpeak NG | `--engine espeak`; `espeak-ng` on the computer | Robotic, small |

`audition` makes sample phrases for each voice of a synthesizer to choose by ear:

```
python3 tools/voicepack.py audition
python3 tools/voicepack.py audition --engine rhvoice
```

Each recording keeps 40 ms of quiet before and after its speech, so the codec doesn't clip a word's first or last
sound. If a voice's words sound cut off at the start or end, give it more: `--lead 80 --tail 150` (in ms) on `build`
or `audition`, or the two pause settings in the Voice Pack Builder.

`check voice-en.rfvp --say "Battery low"` plays a phrase as the radio would, and `check voice-en.rfvp --all` writes the
whole pack out as audio files to listen through.

A pack in another language, with the screen translated or left in English, is in
[Voice packs in other languages](../dev/voice-languages.md).

A voice has a license of its own, and a pack made with it carries it. A pack for yourself is fine with any of these;
read the voice's license before sharing one ([docs/spec/voice-prompts.md](../spec/voice-prompts.md), section 7.1).

### RHVoice in a Linux container

RHVoice's English voices come ready-made for Linux. On a Mac (or anywhere without them), run them in a Debian
container with Docker, from the RadioFoundry folder:

```
docker run --rm -it -v "$PWD":/w -w /w debian:trixie bash
sed -i 's/Components: main/Components: main non-free/' /etc/apt/sources.list.d/debian.sources
apt update
apt install -y rhvoice rhvoice-english python3 python3-numpy gcc
python3 tools/voicepack.py build --engine rhvoice --voice slt
exit
```

The pack, `voice-en.rfvp`, is in the RadioFoundry folder; write it to the radio from the computer as above. A new
container starts empty, so the `apt` lines are needed each time.

## When it doesn't speak

| What happens | Why, and what to do |
|---|---|
| Only beeps | No pack, or the pack is damaged: write it again. At power-on the **#** levels are beeps too |
| Silent, keys beep | The level is Off: hold **#** at power-on |
| A word is spelled out | The pack is older than the firmware: rebuild it. Names from your codeplug are always spelled, except for words the pack has |
| The computer can't find the radio after you listened | Some radios mute the speaker while the programming cable is in; the radio reference says which. Switch the radio off before taking the cable out or putting it back |
