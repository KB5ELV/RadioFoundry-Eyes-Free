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

The `--translate` route and `mk.tsv` are Zvonimir Stanecic's (zvonimirek222@yandex.com), with thanks to Dorota
Krać, who made his first tests possible. To start a language, copy a mapping and replace the right column. After a firmware update, rebuild: new texts are
named as missing. `mk.tsv` is Macedonian. `pl.tsv` and `hr.tsv` are drafts that a native speaker must check
before use.

A **word list** (`--words`, vocab format: `key | spoken`) still works with either route. Its entries win over the
others for the same key, for a few words said differently: a place or club name.

## The radio's own words

Besides the screen's texts, the radio puts some speech together itself. `tools/voice/vocab.en.txt` lists every word
it looks up; a language needs each of them, with the key unchanged:

- **Numbers**: `0` to `19`, the tens `20` to `90`, `hundred`, `point`, `minus`, `plus`, `percent`.
- **Letters**: `a` to `z`, said by name; and with phonetic spelling on, `alfa` to `zulu` (the key stays the ICAO
  word, the recording can be the language's own spelling alphabet).
- **Units and radio words**: `megahertz`, `zone`, `channel`, `talkgroup`, `timeslot`, `color code`, `power`, `VFO`,
  the modes (`fm`, `dmr`, `p25`, `nxdn`, `ysf`, `c4fm`), and the events (`battery low`, `battery critical`, `home`,
  `deleted`, `space`, ...).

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
| Kokoro (`--engine kokoro`) | English, Spanish, French, Italian, Portuguese, Hindi, Japanese, Chinese |
| RHVoice (`--engine rhvoice`) | Its packages: Brazilian Portuguese, Czech, English, Esperanto, Kyrgyz, Macedonian, Polish, Russian, Slovak, Tatar, Ukrainian, Uzbek and more |
| eSpeak NG (`--engine espeak`) | About a hundred, robotic |
| Any program (`--engine cmd --tts "..."`) | Whatever it speaks: it reads the text on stdin and writes the WAV to `{out}` |

A voice's license travels with the pack ([voice-prompts.md](../spec/voice-prompts.md) 7.1): fine for yourself, to
be read before sharing.

## Checking a pack

- `python3 tools/voicepack.py check voice-mk.rfvp --say "Battery 100 percent"` plays a phrase as the radio would.
- `check voice-mk.rfvp --all` writes every entry out, 100 to a file, with a `list.txt` of what each says.
- On the radio, at voice level Verbose, walk the menus: a word spelled out letter by letter is one the pack lacks.
