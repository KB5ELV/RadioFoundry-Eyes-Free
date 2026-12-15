<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The RadioFoundry Authors -->

# A voice pack app

Design note for a desktop app that builds a voice pack ([voice-prompts.md](../spec/voice-prompts.md)) and writes it
to the radio, for operators who would rather not use a terminal. It is written first for blind and low-vision
operators, so it is built to work with a screen reader from the start. Status: proposed, not started.

## One app, every computer

One app for Windows, macOS and Linux, not one per system. The screens, the pack, the checks and the radio write are
the same everywhere; only the list of voices differs, because each system has its own speech voices.

| | Windows | macOS | Linux |
|---|---|---|---|
| System voices | SAPI 5 (RHVoice, eSpeak, Microsoft, and the voices screen readers install) | `say` (the system voices, Eloquence and the enhanced and premium voices included) | RHVoice, eSpeak |
| Screen readers to test | NVDA, JAWS, Narrator | VoiceOver | Orca |
| Other engines | Piper, Kokoro | Piper, Kokoro | Piper, Kokoro |

## A front end, not a second builder

The app does no audio, encoding or pack work of its own. `tools/voicepack.py` does all of it: the radio's English
keys, the translation mappings, the trimming and levels, the vocoder, the pack format and its checks. The app calls it.
A fix or a new voice in `voicepack.py` then reaches the command line and the app at once, and a pack from the app is
the same as one from the terminal.

`voicepack.py` needs these first. Each is useful on the command line too, and each gets a test in
`tools/rfoundry/tests/test_voicepack.py`:

| Change | Why |
|---|---|
| A library API: `build(options, progress, cancel) -> result`, beside `main()` | The app calls it in a worker thread; `progress(done, total, text)` drives its progress bar, `cancel()` stops between entries. `main()` becomes a thin wrapper |
| `voices(engine, lang) -> [(id, name, license)]` | The app's voice list. `say -v '?'` on macOS, the SAPI token list on Windows, the installed RHVoice voices |
| A `sapi` engine (Windows) | System voices, RHVoice's among them, with no Docker or WSL |
| A `piper` engine | Piper by model file, instead of `--engine cmd`. Piper has many languages, not all |
| `sample(engine, voice, text) -> wav` | A few prompts through the vocoder, to listen before building (as `audition`) |
| A built `imbe_tool` per system shipped with the app | Today the vocoder is compiled on first use, which needs a C compiler |

## Screens

One window, one task per step, in this order. Every step can be done again without starting over.

1. **Language.** The radio's screen language, and the language to speak. Different ones use a mapping in
   `tools/voice/translate/` ([voice-languages.md](voice-languages.md), Route B); the app lists those that cover the
   screen and says which are drafts.
2. **Voice.** The engines and voices on this computer for the spoken language, each with its license. A Play button
   speaks the letters, digits and a few radio words through the vocoder. Lead and tail silence, with the defaults.
3. **Build.** A progress bar that a screen reader announces at least every 10%, the time left, and Cancel. At the end,
   the pack's size and entry count, and any entry that couldn't be spoken, by name.
4. **Write to radio.** Finds the radio, says which one, checks the pack fits it, writes it through `rfoundry voice
   write`, and says when the radio has it. Writing nothing until the operator confirms.
5. **Save.** The pack as a `.rfvp` file, with a text file beside it naming the voice, its maker and its license.

## Accessibility

| Rule | How |
|---|---|
| Native controls | wxPython: real Windows and Cocoa controls, which NVDA, JAWS and VoiceOver read. Not Tkinter, which screen readers mostly can't |
| Every control has a name | A label tied to the control, not text beside it |
| Keyboard only | Every action has a key, Tab order follows the screen, Enter starts the step |
| Status in words | Progress, success and errors are text in a status line the screen reader announces, never only a sound or a color |
| No surprise focus | Focus moves only when a step ends, to its result |
| Errors say what to do | "No radio answered: switch it on and connect the cable", not an exception |
| Tested by users | Each release checked with NVDA, JAWS and VoiceOver by blind testers before it ships |

## Licenses

The app is MIT, with the SPDX header on every file. wxPython's license (the wxWindows Library Licence) allows that.
Nothing GPL goes into the app or its download; an engine under the GPL is used as the user's installed program. Each
voice's license is shown when it is picked and written beside the pack: some allow sharing a pack, some only personal
use ([voice-prompts.md](../spec/voice-prompts.md) 7.1). The clean-room rules in [CLEANROOM.md](../CLEANROOM.md) hold
for the app too.

## Where it goes

| Path | What |
|---|---|
| `tools/voicepack.py` | The library API and the new engines |
| `tools/voicepack_app/` | The app: wxPython, no pack logic |
| `tools/rfoundry/tests/test_voicepack.py` | Tests of the API and engines, run by CI |
| `docs/user/17b-voice-prompts.md` | How to use the app, once it exists |

Each system's app is packaged with PyInstaller, Python and the built `imbe_tool` inside, so the user installs nothing
else.

## Order of work

1. The library API and `voices()` in `voicepack.py`, with tests.
2. The `sapi` engine, tested on Windows, and the `say` voices listed on macOS.
3. The app's five screens, on one system, checked with its screen reader.
4. The other systems, and packages for each.
5. The `piper` engine and its voices.

Work goes on a branch and comes back as a pull request, reviewed before it is merged.
