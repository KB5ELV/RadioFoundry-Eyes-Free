<!-- SPDX-License-Identifier: MIT -->
<!-- Copyright (c) 2026 The RadioFoundry Authors -->

# Voice packs in other languages

How to make a voice pack ([voice-prompts.md](../spec/voice-prompts.md)) that speaks a language other than English,
and what the radio does with it. For building and writing a pack, see the user manual's
[Voice prompts](../user/17b-voice-prompts.md).

## How the radio finds what to say

The radio never synthesizes speech. It looks up recordings by the **text it is about to say**: a menu row's label
as the screen shows it, a value, a word it put together itself ("battery low", "zone"), a number, a letter. Each
recording in the pack has a key, the text normalized (lowercase, spaces collapsed, a trailing `:`, `.`, `>` or `…`
dropped), and the radio looks the same normalized text up.

So a pack is a table from **the text the radio has** to **a recording of what it should sound like**. The key is
always what the radio has; the recording can say anything. That gives two routes to another language.

| Route | The screen | The pack's keys | Use when |
|---|---|---|---|
| A: a translated firmware | in the language | the translation, from its catalog | the radio has the language ([translating.md](translating.md)) |
| B: English screen, spoken translation | English | the English texts | the radio has no translation for the language yet |

### Route A: the firmware's own language

A build with a language (`CONFIG_LANG_ES` and its siblings) shows that language's texts, so the pack must carry
them. `voicepack.py build --lang es` takes every text from `core/ui/lang/es.po` and speaks each one as written,
with `tools/voice/say.es.txt`'s pronunciation rules applied if that file exists. The radio's own words (below) come
from `tools/voice/vocab.es.txt`. Without one, the build warns and numbers and letters are missing.

### Route B: English on screen, another language spoken

The keys stay English and the recordings speak the other language. A **mapping** in `tools/voice/translate/` gives
each English text the screen shows, a tab, and what the voice says:

```
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
Settings	Поставки
Sound	Звук
battery low	Слаба батерија
100	сто
```

Build with it and a voice for the language; `--lang` is the pack's language:

```
python3 tools/voicepack.py build --lang mk --engine rhvoice --voice <a Macedonian voice> --translate tools/voice/translate/mk.tsv --out voice-mk.rfvp
```

| Rule | Why |
|---|---|
| Every English text needs a line | Anything left out would be spoken in English. The build stops and names the missing ones (the first 20), and a test checks each mapping in `tools/voice/translate/` |
| A line the screen has no text for is an entry of its own | A whole number said the language's own way (`100`, `25`), which the radio looks up first ([Numbers](#numbers)) |
| `#` with no tab is a comment | Some of the radio's texts start with `#` (`# newest  Back`): with a tab, it's an entry |
| The letter-A rule is English only | Another language's `A` is said as written |
| A line is never a single consonant | Alone, it is read as the letter's name: Polish `z` (of) becomes "zet". Write the word's longer form (`ze`, `we`). Inside a phrase (`Rozmowa z`), the short form is read as a word |

The `--translate` route and `mk.tsv` are Zvonimir Stanecic's (zvonimirek222@yandex.com), with thanks to Dorota
Krać, who made his first tests possible. To start a language, copy a mapping and replace the right column. After a firmware update, rebuild: new texts are
named as missing. `mk.tsv` is Macedonian. `pl.tsv` (Polish), `hr.tsv` (Croatian), `sl.tsv` (Slovenian) and `ru.tsv`
(Russian) are drafts that a native speaker must check before use.

A **word list** (`--words`, vocab format: `key | spoken`) still works with either route. Its entries win over the
others for the same key, for a few words said differently: a place or club name. A word from the list needs no line in
the mapping.

## The radio's own words

Besides the screen's texts, the radio puts some speech together itself. `tools/voice/vocab.en.txt` lists every word
it looks up; a language needs each of them, with the key unchanged:

- **Numbers**: `0` to `19`, the tens `20` to `90`, `hundred`, `point`, `minus`, `plus`, `percent`.
- **Letters**: `a` to `z`, said by name; and with phonetic spelling on, `alfa` to `zulu` (the key stays the ICAO
  word, the recording can be the language's own spelling alphabet).
- **Units and radio words**: `megahertz`, `zone`, `channel`, `talkgroup`, `timeslot`, `color code`, `power`, `VFO`,
  the modes (`fm`, `dmr`, `p25`, `nxdn`, `ysf`, `c4fm`), and the events (`battery low`, `battery critical`, `home`,
  `deleted`, `space`, ...).
- **Texts outside the catalog**: names the screen never translates (`Bluetooth`), messages written in the code
  (`Already stored`), and the abbreviations and units of values (`TG`, `RX`, `kHz`). Without an entry the radio
  spells them.

### Numbers

Up to three digits, the radio builds a number from those parts: `72` is "70" then "2", `305` is "3", "hundred",
"5". More digits (an ID, a talkgroup) are read digit by digit, and a decimal (a frequency) as its digits, "point",
and the decimals.

A language whose numbers aren't built that way lists the ones that differ as **whole entries**. A whole number with
an entry is said as that, and so are a number's hundreds:

| The language says | The pack lists | The radio says for |
|---|---|---|
| Macedonian 100 is "сто", not "еден сто" | `100 \| сто` | 100: "сто"; 105: "сто", "пет" |
| Macedonian 300 is "триста" | `300 \| триста` | 372: "триста", then 72 |
| German 72 is "zweiundsiebzig" | `72 \| zweiundsiebzig` | 72, and 372's last part |

A language that joins a number's parts with a word (Macedonian "сто и пет") lists the numbers where the join
matters, as whole entries; the percent values 0 to 100 are the ones heard most, in the battery readout.

## Choosing a voice

The engines `voicepack.py` drives, and their languages:

| Engine | Languages |
|---|---|
| Windows SAPI 5 (`--engine sapi`) | Run `python tools/voicepack.py sapi-voices` to list the installed voices, language codes and token IDs |
| Kokoro (`--engine kokoro`) | English, Spanish, French, Italian, Portuguese, Hindi, Japanese, Chinese |
| RHVoice (`--engine rhvoice`) | Its packages: Brazilian Portuguese, Czech, English, Esperanto, Kyrgyz, Macedonian, Polish, Russian, Slovak, Tatar, Ukrainian, Uzbek and more |
| eSpeak NG (`--engine espeak`) | About a hundred, robotic |
| Any program (`--engine cmd --tts "..."`) | Whatever it speaks: it reads the text on stdin and writes the WAV to `{out}` |

A voice's license travels with the pack ([voice-prompts.md](../spec/voice-prompts.md) 7.1): fine for yourself, to
be read before sharing.

## Building the app

The [Voice Pack Builder](../user/17b-voice-prompts.md#voice-pack-builder) uses route B for spoken translations. It
also makes English packs. The desktop app uses wxPython, with the system's voices: SAPI 5 on Windows, `say` on macOS.
What differs by system is in `tools/voice/desktop.py`; the rest is shared ([voice-pack-app.md](voice-pack-app.md)).

### macOS

Install the Xcode command line tools (`xcode-select --install`) for the C compiler the IMBE tool needs, then run from
the repository root:

```
python3 -m pip install -r tools/voice/requirements.txt
python3 tools/voice_builder.py
python3 tools/voice_builder.py --self-test report.txt   # builds a short pack and writes PASS, or the traceback
```

PyObjC (in the requirements) lets VoiceOver announce progress and errors; without it, F8 reads the status.

To build the app, add PyInstaller (`python3 -m pip install "pyinstaller>=6.11,<7"`) and run
`python3 tools/voice/package_mac.py`. It writes `build/voice-mac/RadioFoundry Voice Builder.app` and
`RadioFoundryVoiceBuilder-mac-<apple-silicon|intel>.zip`, for the processor of the Mac that builds it. The ZIP holds
one folder, as the Windows ZIP does: the app beside `README.txt` (from `tools/voice/README-mac.txt`), `LICENSE`,
`AUTHORS` and `licenses/`. The app is signed
ad hoc only, so macOS asks before its first start. The `voice-builder.yml` workflow builds both ZIPs on GitHub's Macs
and self-tests each app.

### Windows

Install RHVoice as a Windows voice to make it available to SAPI. The voice must be visible to the architecture of the Python
interpreter you use to run or package the app.

For a source installation, use a Windows Python with wheels for the packages in `tools/voice/requirements.txt`
(tested with 64-bit Python 3.13). Install Clang or GCC to build the IMBE tool on first use. The build looks on
`PATH` and checks Visual Studio's LLVM tools. You can also set `CC` to the compiler executable. Run these commands
in PowerShell from the repository root.

```powershell
py -3.13 -m venv build/voice-windows-env
$python = '.\build\voice-windows-env\Scripts\python.exe'
& $python -m pip install -r tools/voice/requirements.txt
& $python tools/voicepack.py sapi-voices
& $python tools/voice_builder.py
```

To make a pack from the command line, choose a name or token ID from the list. Use the ID when two names are
identical. The rate ranges from −10 to 10, with 0 for normal speed.

```powershell
& $python tools/voicepack.py build --engine sapi --voice 'Microsoft Paulina Desktop - Polish' --sapi-rate 0 --lang pl --translate tools/voice/translate/pl.tsv --out build/voice-pl.rfvp
```

To run the host tests and build the standalone EXE and portable ZIP, use the same PowerShell session.

```powershell
& $python -X utf8 -m unittest discover -s tools/rfoundry/tests -p 'test_voice*.py'
& $python -m pip install 'pyinstaller>=6.11,<7'
& $python tools/voice/package_windows.py
```

The build creates `RadioFoundryVoiceBuilder.exe` and `RadioFoundryVoiceBuilder.zip` in `build/voice-windows/`.
Both include the host IMBE executable, catalog, translations, serial writer and license notices. Leave voices
and generated packs out of both. Copy the standalone EXE to a new folder and extract the ZIP there. From that
folder, test each version with an installed SAPI 5 voice.

```powershell
Start-Process .\RadioFoundryVoiceBuilder.exe -ArgumentList '--self-test','standalone.txt' -Wait -WindowStyle Hidden
Start-Process .\RadioFoundryVoiceBuilder\RadioFoundryVoiceBuilder.exe -ArgumentList '--self-test','portable.txt' -Wait -WindowStyle Hidden
Get-Content standalone.txt,portable.txt
```

The test loads the editor and its catalogs, builds a short pack, decodes a preview and calls
`rfoundry voice write --dry-run`. It writes `PASS` on success. It neither plays audio nor connects to hardware.

## Checking a pack

- `python3 tools/voicepack.py check voice-mk.rfvp --say Settings` decodes one recording to a WAV file.
- `check voice-mk.rfvp --all` writes every recording, 100 per file, with its start time and screen text in
  `list.txt`. For a personal mapping, pass the same `--translate` and `--screen` options as in the build.
- On the radio, at voice level Verbose, walk the menus: a word spelled out letter by letter is one the pack lacks.
