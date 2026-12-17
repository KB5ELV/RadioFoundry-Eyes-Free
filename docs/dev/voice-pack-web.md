<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The RadioFoundry Authors -->

# A voice pack builder in the browser

Design note for a web page that builds a voice pack ([voice-prompts.md](../spec/voice-prompts.md)) with nothing
installed: the user picks a language and a voice, the page speaks every prompt, encodes it and hands back the pack.
It is the third front end beside `tools/voicepack.py` and the desktop app ([voice-pack-app.md](voice-pack-app.md)).
Status: steps 1 and 2 of the order of work are done; the page is not started.

## What runs where

Everything runs in the user's browser. The site serves static files only, as it does for the web flasher; no prompt
text, audio or pack goes to a server.

| Step | Done by | Notes |
|---|---|---|
| Speech | RHVoice or Piper built for WebAssembly, an outside component | Loaded as is and called through its documented interface: text, voice, rate in; audio out |
| Prompt list, translation mappings, normalize, hashes | `voicepack.py`, run by Pyodide | The same code as the command line, not a copy in JavaScript |
| Trim, level, fade, resample to 8 kHz | `voicepack.py`, run by Pyodide | numpy is in Pyodide |
| Vocoder | `core/mbe` built for WebAssembly: `tools/voice/imbe_wasm.py` builds `imbe.wasm` (29 KB, no imports), `tools/voice/web/imbe.js` loads it | Our own code, the same frames as `imbe_tool` byte for byte (`test_imbe_wasm.py`) |
| The pack file | `voicepack.py`, run by Pyodide | Downloaded as `voice-<lang>.rfvp` |
| Writing it to the radio | First the command line (`rfoundry voice write`); later the web flasher, if it can reach the voice area | |

## One builder

The desktop app's rule holds here: the page does no pack work of its own ([voice-pack-app.md, A front end, not a
second builder](voice-pack-app.md#a-front-end-not-a-second-builder)). `voicepack.py` needs two seams for that, each
useful on the command line too and each with a test:

| Change | Why |
|---|---|
| `Engine(args, lang, speak)`: `speak(text, voice)` returns samples and their rate, or None | The page passes one that calls RHVoice or Piper in JavaScript; `args.engine` still picks the text rules |
| `use_vocoder(enc, dec)`: PCM bytes to frames and back, as `imbe_tool`'s | The page passes the WebAssembly vocoder; the command line keeps `imbe_tool` |

## Voices

The bundle is built with the voices our languages need, each with its license shown when it is picked and written
beside the pack ([voice-prompts.md](../spec/voice-prompts.md) 7.1). A voice whose license allows only personal use
still works: the user builds a pack for their own radio and doesn't share it.

## Licenses and the clean room

| Part | License | How we use it |
|---|---|---|
| The page and `core/mbe` | MIT | Ours |
| Pyodide | MPL 2.0 | Loaded from the site as is |
| RHVoice and its WebAssembly build | LGPL 2.1, as the bundle's author told us (2026-12-16); not yet written in the bundle's repository | Loaded as is, never copied into our tree. We ship it once the license is in that repository |
| The voices | Each voice's own | Shown to the user |

LGPL 2.1 lets an MIT page load the bundle as a separate library. When the site serves it, the site also serves the
license text and a link to the exact source of the build it serves, and keeps the bundle a separate file the user
could replace with their own build. A build we change is published with its changes under LGPL 2.1.

[CLEANROOM.md](../CLEANROOM.md) holds: we use the speech component through its documented interface and don't read
its source or RHVoice's. If making it work seems to need that, the work stops for a decision.

## Accessibility

As the desktop app ([voice-pack-app.md, Accessibility](voice-pack-app.md#accessibility)): every control has a label
tied to it, keyboard only, status in a live region the screen reader announces, focus moves only when a step ends.
Tested with NVDA, JAWS, VoiceOver and Orca before it ships.

## Order of work

1. The two seams in `voicepack.py`, with tests.
2. `core/mbe` built for WebAssembly, its frames checked against `imbe_tool`'s for the same input.
3. The LGPL 2.1 license in the RHVoice bundle's repository, or our own build of it from RHVoice.
4. The page: one language, one voice, a pack the radio plays.
5. The other languages and voices, then writing to the radio from the page.

Work goes on a branch and comes back as a pull request, reviewed before it is merged.
