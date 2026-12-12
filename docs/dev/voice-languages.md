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

The keys stay English and the recordings speak the other language. Write a **word list** with each English text
and what it should say:

```
# Macedonian, spoken (vocab format: key | spoken)
Settings | Поставки
Sound | Звук
Voice prompts | Гласовни пораки
battery low | слаба батерија
100 | сто
```

and build with it and a voice for the language:

```
python3 tools/voicepack.py build --words mk-words.txt --engine rhvoice --voice <a Macedonian voice> --out voice-mk.rfvp
```

A word list's entries win over the menu strings' and the vocabulary's for the same key, so only what needs another
sound needs a line. Anything left out is spoken in English by the chosen voice, which usually sounds wrong: listen
through the whole pack (`check voice-mk.rfvp --all`) to find what's left. The English texts are the catalogs'
`msgid`s, so `core/ui/lang/es.po` (any catalog) lists every one, and `tools/voice/vocab.en.txt` the radio's own
words.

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
