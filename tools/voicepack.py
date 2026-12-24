#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Voice prompt clips for the radio (docs/spec/voice-prompts.md 7): pick a voice by ear, then build the pack.

    tools/voicepack.py audition                     a few sample prompts in several Kokoro voices, each through the
                                                    radio's own vocoder, one WAV per voice in voice-audition/; each
                                                    file starts with the voice saying its own name
    tools/voicepack.py audition --voices am_michael,bf_emma --phrases my_phrases.txt
    tools/voicepack.py audition --letters           the letters A to Z instead, as the pack says them, each alone
    tools/voicepack.py audition --clean             also write each voice before the vocoder, to hear what it costs
    tools/voicepack.py build                        every menu string and the vocabulary, as voice-en.rfvp: the file
                                                    `rfoundry voice write` puts on the radio
    tools/voicepack.py build --lang es              the Spanish pack, from core/ui/lang/es.po
    tools/voicepack.py sapi-voices                  list the SAPI 5 voices available to this Windows Python
    tools/voicepack.py build --engine sapi --voice "Microsoft Zira Desktop - English (United States)"
    tools/voicepack.py build --audition out/        also every entry as the radio will play it, one WAV each
    tools/voicepack.py check voice-en.rfvp --say Settings --say "Power high"
                                                    read a pack back as the radio will, and write those entries as
                                                    WAVs to listen to
    tools/voicepack.py check voice-en.rfvp --all    the whole pack as the radio plays it: voice-listen/part01.wav and
                                                    on, 100 recordings each, and list.txt with each one's start time
                                                    and text, to proofread by ear
    tools/voicepack.py build --lang mk --engine rhvoice --voice kiko --translate tools/voice/translate/mk.tsv
                                                    a pack spoken in Macedonian for a screen in English: each line
                                                    of the mapping is the English the screen shows, a tab, the
                                                    Macedonian the voice says
    tools/voicepack.py build --recorded mine/       a WAV in mine/ named like an entry's key (spaces as _) replaces
                                                    the synthesized one: a recorded voice, one clip at a time

Engines (--engine):
    kokoro      default. pip install kokoro soundfile (Apache 2.0 code and weights). The first run downloads the model.
    sapi        Windows SAPI 5 (pip install pywin32), including system installations of RHVoice. Use --sapi-rate
                to adjust the speed. Each voice has its own license.
    espeak      espeak-ng on the PATH. Robotic, but quick to install, for trying the tools.
    rhvoice     RHVoice (RHVoice-test, or the snap's rhvoice.test) on the PATH; --voice slt (default) or alan. Each
                voice has its own license (alan is CC BY-SA 4.0 as packaged, the RHVoice Lab voices CC BY-NC-ND):
                read it before sharing a pack (docs/spec/voice-prompts.md 7.1).
    say         macOS's say command: any voice in System Settings > Accessibility > Spoken Content, by name (--voice
                Samantha). Apple's voices are for personal use: a pack made with them is not for sharing.
    cmd         any command: --tts 'piper -m en_US-hfc_male-medium.onnx -f {out}' reads the text on stdin and writes
                the WAV {out}; {text} in the command is replaced by the text too. A voice's license must allow the pack
                to be redistributed before CI ships it (7.1).

Needs Python 3.9+, numpy, and a C compiler (cc, gcc or clang) to build tools/voice/imbe_tool from core/mbe, which this
does by itself the first time.
"""

import argparse
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import warnings
import wave
import zlib
from pathlib import Path

import numpy as np

# PyTorch's warnings about how Kokoro's model is written, none about the speech: torch.jit.script deprecated (repeated
# for every entry), weight_norm deprecated, and LSTM dropout with one layer (dropout only acts in training)
warnings.filterwarnings("ignore", message=r".*torch\.jit\.script.*", category=FutureWarning)
warnings.filterwarnings("ignore", message=r".*torch\.nn\.utils\.weight_norm.*", category=FutureWarning)
warnings.filterwarnings("ignore", message=r"dropout option adds dropout after all but last recurrent layer.*",
			category=UserWarning)

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
VOICE_DIR = ROOT / "tools" / "voice"
LANG_DIR = ROOT / "core" / "ui" / "lang"
BUILD_DIR = ROOT / "build" / "voice"

RATE = 8000
FRAME = 160			# samples per vocoder frame, 20 ms
FRAME_BYTES = 11
MAX_FRAMES = 4095		# an entry's frame count is 12 bits: 81.9 s
PAD_LEAD = 0.040		# sound kept before an entry's speech starts and after it ends: the vocoder smears a word cut
PAD_TAIL = 0.040		# close at either edge into an extra sound ("herdn" for "heard"); 40 ms each held up on the radio
FADE_S = 0.015			# raised-cosine fade at the outer edges, so neither starts or stops on a step
TARGET_RMS = 0.10		# the speech level of every entry, -20 dBFS
BAND = (300.0, 3400.0)

# Kokoro's language codes and a voice to start from, by the firmware's language code
KOKORO_LANG = {"en": "a", "en-gb": "b", "es": "e", "fr": "f", "it": "i", "pt": "p", "hi": "h", "ja": "j", "zh": "z"}
KOKORO_DEFAULT = {"en": "bf_emma", "en-gb": "bf_emma", "es": "ef_dora", "fr": "ff_siwis", "it": "if_sara",
		  "pt": "pf_dora", "hi": "hf_alpha", "ja": "jf_alpha", "zh": "zf_xiaobei"}
# Voices worth comparing first in English: women's and men's, US and UK. --voices picks any others
AUDITION_EN = ["af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma", "bm_george"]
RHVOICE_DEFAULT = "slt"
RHVOICE_AUDITION = ["slt", "alan"]	# English voices not from RHVoice Lab (7.1: each its own license)

AUDITION_PHRASES_EN = [
	"Voice prompts, menus",
	"Settings",
	"Sound",
	"Zone Local. Channel 3, Houston repeater",
	"DMR, talkgroup 3100, timeslot 2, color code 1",
	"four four four point nine two five",
	"plus five megahertz",
	"FM, CTCSS tone one zero three point five",
	"Power high",
	"Battery 72 percent",
	"Kilo Bravo Five Echo Lima Victor",
	"Scan on",
	"Saved",
]

# ---- text -----------------------------------------------------------------------------------------------------------


# The sharing icons a text can have beside its words. Not the satellite arrows, which are words (say.en.txt: "rises in")
ICONS = re.compile("[\u2912\u2913]")


def normalize(text):
	"""The key the firmware looks a text up by (3.1): lower case, spaces collapsed, trailing : ... > . removed."""
	# voice_normalize() folds ASCII only. Changing a capital with a diacritic changes the hash of a name.
	t = re.sub(r"[ \t\r\n]+", " ", text).lstrip(" ").rstrip(" :.>…")
	return re.sub("[A-Z]", lambda m: m[0].lower(), t)


def screen_bytes(text):
	"""Text as the screen holds it: a Latin-1 letter is one byte (docs/dev/translating.md), the rest UTF-8."""
	return b"".join(c.encode("latin-1" if 0xA0 <= ord(c) <= 0xFF else "utf-8") for c in text)


def fnv1a(text):
	h = 0x811C9DC5
	for b in screen_bytes(text):
		h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
	return h


def read_po(path):
	"""(msgid, msgstr) pairs of a gettext catalog; the header entry and obsolete entries are left out."""
	pairs, cur, field = [], {}, None

	def unq(s):
		return bytes(s[1:-1], "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")

	def flush():
		if cur.get("msgid"):
			pairs.append((cur["msgid"], cur.get("msgstr", "")))
		cur.clear()

	for line in path.read_text(encoding="utf-8").splitlines():
		line = line.strip()
		if not line or line.startswith("#"):
			if not line:
				flush()
			continue
		m = re.match(r'^(msgctxt|msgid|msgstr)\s+(".*")$', line)
		if m:
			if m.group(1) == "msgctxt" or (m.group(1) == "msgid" and "msgid" in cur):
				flush()
			field = m.group(1)
			cur[field] = unq(m.group(2))
		elif line.startswith('"') and field:
			cur[field] = cur.get(field, "") + unq(line)
	flush()
	return pairs


def read_say(lang):
	path = VOICE_DIR / f"say.{lang}.txt"
	rules = []
	if path.exists():
		for line in path.read_text(encoding="utf-8").splitlines():
			line = "" if line.lstrip().startswith("#") else line.strip()	# whole-line comments only: # can be a rule
			if " =" in line or line.endswith("="):
				w, s = line.split("=", 1) if not line.startswith("= ") else ("=", line[2:])
				rules.append((w.strip(), s.strip()))
	rules.sort(key=lambda r: -len(r[0]))
	return rules


DIGIT_WORDS = "zero one two three four five six seven eight nine".split()


def say_range(m):
	"""0-9 is "zero to nine": a voice reads the dash as nothing, and drops a 0 that starts a text."""
	a, b = m.group(1), m.group(2)
	return f"{DIGIT_WORDS[int(a)] if len(a) == 1 else a} to {DIGIT_WORDS[int(b)] if len(b) == 1 else b}"


def apply_say(text, rules):
	"""Every rule in one pass, longest first, so a rule's output is never rewritten by another (C W stays C W). A rule
	that starts or ends with a letter or digit matches whole words only; one of symbols (/, +/-, *) matches anywhere.
	Then number ranges (1-9) are read as ranges."""
	if rules:
		table = dict(rules)
		alts = []
		for w, _ in rules:
			alts.append(("(?<![\\w-])" if re.match(r"\w", w) else "") + re.escape(w) +
				    ("(?![\\w-])" if re.search(r"\w$", w) else ""))
		# a symbol's spoken form is a word of its own: TX/RX is "transmit or receive", not "transmitorreceive"
		text = re.sub("(" + "|".join(alts) + ")",
			      lambda m: table[m.group(1)] if re.match(r"\w", m.group(1)) else f" {table[m.group(1)]} ", text)
		text = re.sub(r"\s+([,.;:])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()
	return re.sub(r"(?<![\w.])(\d+)-(\d+)(?![\w.])", say_range, text)


# A lone capital A is the letter: spelled out by the say list ("A P R S"), a label ("Talk on A", "category A", "A
# zone": side A's zone), the vocabulary's letter. A voice reads it as the word "a", so it is written as the letter's
# sound: Kokoro's markup gives it exactly, other engines get "eh", which an audition found sounds the same
LONE_A = re.compile(r"(?<![\w'])A(?![\w'-])")


def spell_letter_a(text, engine):
	sound = "[A](/\u02c8A/)" if engine == "kokoro" else "eh"
	return LONE_A.sub(sound, text)


def strip_markup(text):
	"""Kokoro's pronunciation markup, [word](/phonemes/), as the plain word, for an engine that would read it aloud."""
	return re.sub(r"\[([^\]]+)\]\(/[^)]*/\)", r"\1", text)


def read_vocab(path):
	out = []
	for line in path.read_text(encoding="utf-8").splitlines():
		line = line.strip()
		if not line or line.startswith("#"):
			continue
		key, _, spoken = line.partition("|")
		out.append((key.strip(), spoken.strip() or key.strip()))
	return out


def alternates(text):
	"""A text alternate {a|b|c} (docs/dev/translating.md): the radio shows the first choice that fits, the same choice
	for every group of the string. Every version the screen can show, fullest first."""
	grp = r"\{([^{}]*\|[^{}]*)\}"
	groups = re.findall(grp, text)
	if not groups:
		return [text]
	out = []
	for i in range(max(g.count("|") + 1 for g in groups)):
		v = re.sub(grp, lambda m: m.group(1).split("|")[min(i, m.group(1).count("|"))], text)
		if v not in out:
			out.append(v)
	return out


def collect(lang, words=None):
	"""Every entry the pack carries, as (keys, spoken text, text as shown): the menu strings, with say.<lang>.txt applied, and the
	vocabulary, whose spoken forms are used as written. A string with text alternates has a key for each version the
	screen can show, all spoken as the fullest. English comes from a catalog's msgids, which are the source's English."""
	rules = read_say(lang.split("-")[0])
	po = LANG_DIR / f"{'es' if lang.startswith('en') else lang}.po"
	if not po.exists():
		sys.exit(f"no catalog {po}")
	texts = []
	for msgid, msgstr in read_po(po):
		shown = msgid if lang.startswith("en") else (msgstr or msgid)
		for piece in shown.split("%"):	# a format string: each fixed piece is an entry
			if not re.search(r"[A-Za-zÀ-￿]", re.sub(r"\{[a-z_]+\}", "", piece)):
				continue
			versions = alternates(piece)
			texts.append((versions, apply_say(versions[0].strip(" :>.…"), rules), versions[0].strip()))
	base = lang.split("-")[0]
	for path in [VOICE_DIR / f"vocab.{base}.txt"]:
		if path.exists():
			texts += [([k], s, k) for k, s in read_vocab(path)]
		else:
			print(f"note: no {path.name}: numbers and letters will be missing", file=sys.stderr)
	# --words first: the first entry for a key wins, and the word list is how a pack speaks a text its own way (a
	# translation for a language the screen doesn't have, a place name said right)
	if words:
		texts = [([k], s, k) for k, s in read_vocab(Path(words))] + texts
	entries, seen = [], {}
	for shown, spoken, label in texts:
		keys = []
		for key in dict.fromkeys(normalize(t) for t in shown):
			if not key:
				continue
			h = fnv1a(key)
			if h in seen:
				if seen[h] != key:
					sys.exit(f"hash collision: {seen[h]!r} and {key!r}")
				continue
			seen[h] = key
			keys.append(key)
		if keys:
			entries.append((keys, spoken, label))
	# The radio leaves the icons out before it looks a text up (ui_voice.c say_shown): "\u2913 Zone from" is "zone from".
	# After the others, so a text the screen has without the icon keeps its own entry
	for keys, _, _ in entries:
		for key in [normalize(ICONS.sub(" ", k)) for k in keys if ICONS.search(k)]:
			if key and fnv1a(key) not in seen:
				seen[fnv1a(key)] = key
				keys.append(key)
	return entries


def read_mapping(path, template=None):
	"""A translation mapping (tools/voice/translate/): one line an entry, the text as the screen shows it, a tab, the
	text the voice says. A line starting "#" with no tab is a comment; a line with one is an entry, as some of the
	radio's own texts start with "#" ("# newest  Back"). Blank lines are skipped."""
	tr = {}
	for n, line in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
		if not line.strip() or (line.startswith("#") and "\t" not in line):
			if template is not None:
				template.append((None, line))
			continue
		if line.count("\t") != 1:
			sys.exit(f"{path}:{n}: not 'shown<TAB>spoken': {line!r}")
		shown, spoken = line.split("\t")
		if not shown.strip():
			sys.exit(f"{path}:{n}: missing screen text")
		if not spoken.strip():
			sys.exit(f"{path}:{n}: {shown!r} has no spoken text")
		if shown in tr:
			sys.exit(f"{path}:{n}: repeated screen text {shown!r}")
		if template is not None:
			template.append((shown, spoken))
		tr[shown] = spoken
	return tr


def write_mapping(path, entries, template=None):
	"""Save a spoken translation. Short screen variants can share the same full label."""
	texts = {label: spoken for _, spoken, label in entries}
	for shown, spoken in texts.items():
		if not shown.strip() or not spoken.strip() or re.search(r"[\t\r\n]", shown + spoken):
			raise ValueError(f"Enter a single line of spoken text for {shown!r} without tabs.")
	# Keep the original order, translator credit, notes and lines that alias an existing key.
	lines = [] if template else ["# SPDX-License-Identifier: MIT", "# Copyright (c) 2026 The RadioFoundry Authors"]
	for shown, original in template or ():
		lines.append(original if shown is None else f"{shown}\t{texts.pop(shown, original)}")
	lines.extend(f"{shown}\t{spoken}" for shown, spoken in texts.items())
	Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def translate(entries, tr):
	"""A pack spoken in another language under the screen's keys (docs/spec/voice-prompts.md 3.1: the radio looks a
	prompt up by the text it shows): each entry's spoken text from the mapping, and a mapping line the screen has no
	entry for as an entry of its own, keyed by its text (a whole number the language says its own way, "100" as one
	word, which the radio looks up before building a number from its parts). Returns (entries, missing labels)."""
	known = {label for _, _, label in entries}
	missing = [label for _, _, label in entries if label not in tr]
	out = [(keys, tr[label], label) for keys, _, label in entries if label in tr]
	seen = {fnv1a(k): k for keys, _, _ in entries for k in keys}
	for label, spoken in tr.items():
		key = normalize(label)
		if label in known or not key:
			continue
		h = fnv1a(key)
		if h in seen:
			if seen[h] != key:
				sys.exit(f"hash collision: {seen[h]!r} and {key!r}")
			continue
		seen[h] = key
		out.append(([key], spoken, label))
	return out, missing


def pack_entries(lang, words=None, mapping=None, screen="en", template=None):
	if not mapping:
		return collect(lang, words)
	tr = read_mapping(mapping, template)
	if words:
		tr.update(read_vocab(Path(words)))	# a word said its own way needs no line in the mapping
	entries, missing = translate(collect(screen, words), tr)
	if missing:
		sys.exit(f"{mapping}: no translation for {len(missing)} entries (add a line for each): "
			 + ", ".join(map(repr, missing[:20])) + (" ..." if len(missing) > 20 else ""))
	return entries

# ---- audio ----------------------------------------------------------------------------------------------------------


def read_wav(path):
	with wave.open(str(path), "rb") as w:
		ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
		raw = w.readframes(n)
	if width == 1:
		x = (np.frombuffer(raw, np.uint8).astype(np.float64) - 128) / 128
	elif width == 2:
		x = np.frombuffer(raw, "<i2").astype(np.float64) / 32768
	elif width == 3:
		b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
		x = ((b[:, 0] | b[:, 1] << 8 | b[:, 2] << 16) << 8 >> 8).astype(np.float64) / 8388608
	else:
		x = np.frombuffer(raw, "<i4").astype(np.float64) / 2147483648
	return x.reshape(-1, ch).mean(axis=1), sr


def write_wav(path, x, sr=RATE):
	pcm = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2")
	with wave.open(os.fspath(path) if isinstance(path, Path) else path, "wb") as w:
		w.setnchannels(1)
		w.setsampwidth(2)
		w.setframerate(sr)
		w.writeframes(pcm.tobytes())


def wav_bytes(x):
	out = io.BytesIO()
	write_wav(out, x)
	return out.getvalue()


def to_8k(x, sr):
	"""Resample to 8 kHz and band-limit to the radio's 300-3400 Hz in one FFT, with soft band edges."""
	pad = int(0.1 * sr)
	x = np.concatenate([np.zeros(pad), x, np.zeros(pad)])
	n_out = int(round(len(x) * RATE / sr))
	X = np.fft.rfft(x)
	Y = np.zeros(n_out // 2 + 1, complex)
	k = min(len(X), len(Y))
	Y[:k] = X[:k]
	f = np.arange(len(Y)) * RATE / n_out
	lo = np.clip((f - BAND[0] + 100) / 200, 0, 1)		# 200-400 Hz ramp up
	hi = np.clip((BAND[1] + 200 - f) / 400, 0, 1)		# 3200-3600 Hz ramp down
	y = np.fft.irfft(Y * lo * hi, n_out) * (n_out / len(x))
	p = int(round(pad * RATE / sr))
	return y[p:len(y) - p]


def trim_and_level(x, lead=None, tail=None):
	"""Silence trimmed to PAD_LEAD before the speech and PAD_TAIL after it (windows within 50 dB of the loudest count
	as speech, so a word's quiet ending stays), edges faded, and the speech brought to TARGET_RMS."""
	win = RATE // 100
	n = len(x) // win
	if n == 0:
		return x
	rms = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(axis=1))
	thr = max(rms.max() * 10 ** (-50 / 20), 1e-5)
	act = np.nonzero(rms > thr)[0]
	if len(act) == 0:
		return np.zeros(0)
	a = act[0] * win - int((PAD_LEAD if lead is None else lead) * RATE)
	b = (act[-1] + 1) * win + int((PAD_TAIL if tail is None else tail) * RATE)
	y = np.concatenate([np.zeros(max(-a, 0)), x[max(a, 0):min(b, len(x))], np.zeros(max(b - len(x), 0))])
	f = min(int(FADE_S * RATE), len(y) // 2)
	ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(f) / f)
	y[:f] *= ramp
	y[-f:] *= ramp[::-1]
	speech = rms[act]
	y *= TARGET_RMS / max(np.sqrt((speech ** 2).mean()), 1e-6)
	peak = np.abs(y).max()
	return y * (0.95 / peak) if peak > 0.95 else y


# ---- the vocoder ----------------------------------------------------------------------------------------------------


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def compiler():
	cc = os.environ.get("CC") or next((c for c in ("cc", "gcc", "clang") if shutil.which(c)), None)
	if cc or os.name != "nt":
		return cc
	# Visual Studio's optional LLVM tools are not on the normal Windows PATH.
	vswhere = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft Visual Studio/Installer/vswhere.exe"
	if vswhere.is_file():
		r = subprocess.run([str(vswhere), "-products", "*", "-utf8", "-find", r"VC\Tools\Llvm\x64\bin\clang.exe"],
				   capture_output=True, encoding="utf-8", creationflags=NO_WINDOW)
		return next((p for p in r.stdout.splitlines() if Path(p).is_file()), None)


def vocoder_sources():
	"""core/mbe's full-rate codec, as tests/host/Makefile builds it: imbe*.c and the MBE core (mbe_*.c), not
	mbe2400*.c. imbe_tool and the WebAssembly build (voice/imbe_wasm.py) both compile these"""
	mbe = ROOT / "core" / "mbe"
	return sorted(mbe.glob("imbe*.c")) + sorted(mbe.glob("mbe_*.c"))


def vocoder_headers():
	return list((ROOT / "core" / "mbe").glob("*.h")) + [ROOT / "core/config.h", ROOT / "core/dsp/fxp.h"]


def imbe_tool():
	if getattr(sys, "frozen", False):	# built by package_windows.py or package_mac.py
		return VOICE_DIR / ("imbe_tool.exe" if os.name == "nt" else "imbe_tool")
	# One build per system and processor: the same checkout is used from macOS and from a Linux container (RHVoice
	# under Docker), and a tool built for one won't run on the other ("Exec format error")
	import platform
	plat = "%s-%s" % (platform.system().lower(), platform.machine().lower())
	exe = BUILD_DIR / plat / ("imbe_tool.exe" if os.name == "nt" else "imbe_tool")
	srcs = [VOICE_DIR / "imbe_tool.c"] + vocoder_sources()
	deps = srcs + vocoder_headers()
	if exe.exists() and exe.stat().st_mtime >= max(s.stat().st_mtime for s in deps):
		return exe
	cc = compiler()
	if not cc:
		sys.exit("need a C compiler (cc, gcc or clang) to build the vocoder from core/mbe")
	exe.parent.mkdir(parents=True, exist_ok=True)
	cmd = [cc, "-O2", "-I", str(ROOT / "core" / "mbe"), "-I", str(ROOT / "core"), "-o", str(exe)] + \
		[str(s) for s in srcs]
	if os.name != "nt":	# the Windows C runtime includes the math functions
		cmd.append("-lm")
	r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW)
	if r.returncode:
		sys.exit("building the vocoder failed:\n" + r.stderr)
	return exe


def tool_encode(pcm):
	return subprocess.run([str(imbe_tool()), "enc"], input=pcm, capture_output=True, check=True,
			      creationflags=NO_WINDOW).stdout


def tool_decode(frames):
	return subprocess.run([str(imbe_tool()), "dec"], input=frames, capture_output=True, check=True,
			      creationflags=NO_WINDOW).stdout


# The vocoder: 8 kHz 16-bit PCM (little-endian bytes) to frames and back. imbe_tool, built here from core/mbe, unless
# use_vocoder gives another build of the same code: the web page's WebAssembly one, where no program can be started
VOCODER = [tool_encode, tool_decode]


def use_vocoder(enc, dec):
	"""Make enc(pcm) -> frames and dec(frames) -> pcm the vocoder for encode and decode (both bytes, as imbe_tool's)."""
	VOCODER[:] = [enc, dec]


def encode(x):
	pcm = np.clip(np.round(x * 32767), -32768, 32767).astype("<i2").tobytes()
	return bytes(VOCODER[0](pcm))


def decode(frames):
	return np.frombuffer(bytes(VOCODER[1](bytes(frames))), "<i2").astype(np.float64) / 32768

# ---- engines --------------------------------------------------------------------------------------------------------


class Engine:
	"""The speech engine args.engine names. With speak, a Python function speak(text, voice) -> (samples, rate) or
	None does the speaking instead (the web page's RHVoice or Piper), and args.engine only picks the text rules"""
	def __init__(self, args, lang, speak=None):
		self.args, self.lang, self.kokoro = args, lang, {}
		self.sapi, self.speak = None, speak

	def say(self, text, voice):
		"""Speech as (samples, rate), or None."""
		e = self.args.engine
		if self.lang.startswith("en"):	# an English letter A; another language's "A" is its own
			text = spell_letter_a(text, e)
		if e != "kokoro":
			text = strip_markup(text)
		if self.speak:
			r = self.speak(text, voice)
			return None if r is None else (np.asarray(r[0], dtype=np.float64), int(r[1]))
		if e == "kokoro":
			return self._kokoro(text, voice)
		if e == "sapi":
			from voice import sapi
			if self.sapi is None:
				self.sapi = sapi.Synthesizer(self.args.sapi_rate)
			return self.sapi.say(text, voice)
		with tempfile.TemporaryDirectory() as d:
			out = Path(d) / "out.wav"
			if e == "espeak":
				exe = shutil.which("espeak-ng") or shutil.which("espeak")
				if not exe:
					sys.exit("espeak-ng is not on the PATH")
				cmd = [exe, "-v", voice or self.lang, "-w", str(out), text]
				r = subprocess.run(cmd, capture_output=True)
			elif e == "rhvoice":
				exe = shutil.which("RHVoice-test") or shutil.which("rhvoice.test")
				if not exe:
					sys.exit("RHVoice isn't on the PATH (RHVoice-test, or rhvoice.test from its snap)")
				cmd = [exe, "-p", voice or RHVOICE_DEFAULT, "-o", str(out)]
				r = subprocess.run(cmd, input=text.encode("utf-8"), capture_output=True)
			elif e == "say":
				exe = shutil.which("say")
				if not exe:
					sys.exit("say is macOS's: not on this computer")
				cmd = [exe, "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@22050"]
				cmd += ["-v", voice] if voice else []
				speed = getattr(self.args, "speed", 1.0)
				if speed != 1.0:	# say's usual rate is about 175 words a minute
					cmd += ["-r", str(round(175 * speed))]
				r = subprocess.run(cmd + [text], capture_output=True)
			else:
				if not self.args.tts:
					sys.exit("--engine cmd needs --tts 'command ... {out}'")
				cmd = self.args.tts.replace("{out}", str(out)).replace("{text}", text.replace("'", ""))
				r = subprocess.run(cmd, shell=True, input=text.encode("utf-8"), capture_output=True)
			if r.returncode or not out.exists():
				print(f"  failed: {text!r}: {r.stderr.decode(errors='replace').strip()[:200]}", file=sys.stderr)
				return None
			return read_wav(out)

	def _kokoro(self, text, voice):
		# A Kokoro voice's first letter is its accent's language code (bf_emma: b, British English); speaking it in
		# another code's pronunciation rules reads every word in the wrong accent. Otherwise the pack's language decides
		code = KOKORO_LANG.get(self.lang) or KOKORO_LANG.get(self.lang.split("-")[0])
		if voice and re.match(r"^[a-z][fm]_", voice) and voice[0] in KOKORO_LANG.values():
			code = voice[0]
		if not code:
			sys.exit(f"Kokoro has no language {self.lang}")
		if code not in self.kokoro:
			try:
				from kokoro import KPipeline
			except ImportError:
				sys.exit("Kokoro isn't installed: pip install kokoro soundfile (or --engine espeak / cmd)")
			self.kokoro[code] = KPipeline(lang_code=code)
		parts = [np.asarray(a, dtype=np.float64) for _, _, a in self.kokoro[code](text, voice=voice, speed=self.args.speed)]
		return (np.concatenate(parts), 24000) if parts else None


def clip(engine, spoken, voice, lead=None, tail=None):
	r = engine.say(spoken, voice)
	if r is None:
		return None
	return trim_and_level(to_8k(*r), lead, tail)

# ---- commands -------------------------------------------------------------------------------------------------------


def audition_letters(lang):
	"""The letters A to Z as a pack in lang says them, from its word list (vocab.<lang>.txt): the clips a voice gets
	wrong most often, short and said alone"""
	path = VOICE_DIR / f"vocab.{lang.split('-')[0]}.txt"
	if not path.exists():
		sys.exit(f"{path.name}: no word list for {lang}, so no letters to say")
	said = {k: v for k, v in read_vocab(path) if len(k) == 1 and k.isalpha()}
	return [said[c] for c in "abcdefghijklmnopqrstuvwxyz" if c in said]


def cmd_audition(args):
	lang = args.lang
	rules = read_say(lang.split("-")[0])
	if args.voices:
		voices = args.voices.split(",")
	elif args.engine == "kokoro":
		voices = AUDITION_EN if lang.startswith("en") else [KOKORO_DEFAULT.get(lang, "")]
	elif args.engine == "rhvoice" and lang.startswith("en"):
		voices = RHVOICE_AUDITION
	else:
		voices = [args.voice or ""]
	phrases = AUDITION_PHRASES_EN
	if args.phrases:
		phrases = [l.strip() for l in Path(args.phrases).read_text(encoding="utf-8").splitlines() if l.strip()]
	elif args.letters:
		phrases = audition_letters(lang)
	out = Path(args.out)
	out.mkdir(parents=True, exist_ok=True)
	engine = Engine(args, lang)
	gap = np.zeros(int(0.4 * RATE))
	for v in voices:
		name = v or args.engine
		if args.engine == "sapi":
			# A token ID is a registry path. Keep it out of the filename and the spoken introduction.
			name = re.sub(r'[<>:"/|?*]', "_", name.rsplit("\\", 1)[-1])
		print(f"{name}:")
		radio, clean = [], []
		intro = "Voice " + name.replace("_", " ")
		for text in [intro] + phrases:
			x = clip(engine, apply_say(text, rules), v)
			if x is None:
				continue
			frames = encode(x)
			radio += [decode(frames), gap]
			clean += [x, gap]
			print(f"  {len(frames) // FRAME_BYTES * 20 / 1000:4.1f} s  {text}")
		if not radio:
			print("  nothing came out: is the voice name right?", file=sys.stderr)
			continue
		write_wav(out / f"{name}.wav", np.concatenate(radio))
		if args.clean:
			write_wav(out / f"{name}-clean.wav", np.concatenate(clean))
	print(f"in {out.resolve()}")


def write_pack(path, lang, entries, phonetic):
	"""The pack image (3.2), little endian: header, index sorted by hash, frames. entries: (hashes, frames); every hash
	of an entry points at the same frames. An index word: bits 0-19 the first frame's number, bits 20-31 the count."""
	data, index, at = bytearray(), [], 0
	for hashes, frames in entries:
		n = len(frames) // FRAME_BYTES
		index += [(h, at | n << 20) for h in hashes]
		data += frames
		at += n
	if at >= 1 << 20:
		sys.exit("pack too large: over 1,048,575 frames")
	index.sort()
	body = b"".join(struct.pack("<II", h, w) for h, w in index) + bytes(data)
	header = b"RFVP" + struct.pack("<HH", 1, len(index)) + lang.encode("ascii")[:8].ljust(8, b"\0") + \
		struct.pack("<II", 1 if phonetic else 0, zlib.crc32(body))
	Path(path).write_bytes(header + body)
	return len(header) + len(body), len(index)


def recording_name(key, number):
	stem = re.sub(r"[^\w-]+", "_", key).strip("_")[:80] or f"entry{number}"
	# The same recordings directory can move between Windows and other hosts.
	if re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", stem, re.I):
		stem = "_" + stem
	return stem + ".wav"


def recording_names(entries):
	"""Leave the plain name to its exact key. 'Open' and '# Open' must not use the same WAV."""
	names, owners = [], {}
	for i, (keys, _, _) in enumerate(entries):
		name = recording_name(keys[0], i + 1)
		names.append(name)
		if name.casefold() not in owners or keys[0].replace(" ", "_") == name[:-4]:
			owners[name.casefold()] = i
	for i, name in enumerate(names):
		if owners[name.casefold()] != i:
			names[i] = f"{name[:-4]}~{fnv1a(entries[i][0][0]):08x}.wav"
	return names


def prompt_clip(engine, spoken, voice, recording=None, lead=None, tail=None):
	"""The same recording override, band limiting, gain and timing for a single preview and a whole pack."""
	if recording and recording.is_file():
		return trim_and_level(to_8k(*read_wav(recording)), lead, tail), True
	return clip(engine, spoken, voice, lead, tail), False


def build_pack(out, entries, engine, voice, rec=None, aud=None, lead=None, tail=None, progress=None, strict=False):
	"""Render and write one pack. A caller can stop between prompts by raising from progress."""
	if aud:
		aud.mkdir(parents=True, exist_ok=True)
	packed, failed, long_, secs, recorded = [], [], [], 0.0, 0
	names = recording_names(entries)
	for i, (keys, spoken, _) in enumerate(entries, 1):
		key = keys[0]
		if progress:
			progress(i - 1, len(entries), key)
		fname = names[i - 1]
		x, used = prompt_clip(engine, spoken, voice, rec / fname if rec else None, lead, tail)
		recorded += used
		if x is None or len(x) == 0:
			if strict:
				raise ValueError(f"No speech for {key!r}. Change its spoken text or recording and try again.")
			failed.append(key)
			continue
		frames = encode(x)
		if len(frames) // FRAME_BYTES > MAX_FRAMES:
			if strict:
				raise ValueError(f"The prompt {key!r} is longer than 81.9 seconds. Shorten it and try again.")
			long_.append(key)
			continue
		packed.append(([fnv1a(k) for k in keys], frames))
		secs += len(frames) // FRAME_BYTES * 0.02
		if aud:
			write_wav(aud / fname, decode(frames))
	if progress:
		progress(len(entries), len(entries), "")
	if not packed:
		raise ValueError("The voice produced no recordings. Check the voice and the spoken text.")
	size, nkeys = write_pack(out, engine.lang, packed, phonetic=any(k[0] == "bravo" for k, _, _ in entries))
	return size, nkeys, len(packed), secs, recorded, failed, long_


def cmd_build(args):
	lang = args.lang
	voice = args.voice or (KOKORO_DEFAULT.get(lang) if args.engine == "kokoro" else
			       RHVOICE_DEFAULT if args.engine == "rhvoice" else "")
	entries = pack_entries(lang, args.words, args.translate, args.screen)
	if args.limit:
		entries = entries[:args.limit]
	out = args.out or f"voice-{lang}.rfvp"

	def progress(i, total, key):
		if i and (i % 50 == 0 or i == total):
			print(f"{i}/{total}", file=sys.stderr)

	size, nkeys, count, secs, recorded, failed, long_ = build_pack(
		out, entries, Engine(args, lang), voice, Path(args.recorded) if args.recorded else None,
		Path(args.audition) if args.audition else None, progress=progress)
	print(f"{out}: {count} recordings under {nkeys} keys, {secs:.0f} s of speech, {size / 1024:.0f} KB"
	      + (f", {recorded} recorded" if recorded else ""))
	if failed:
		print(f"not spoken ({len(failed)}): " + ", ".join(failed[:20]) + (" ..." if len(failed) > 20 else ""))
	if long_:
		print(f"over 81.9 s, left out ({len(long_)}): " + ", ".join(long_[:20]))


def listen_all(b, n, data, lang, args):
	"""Every recording in the pack, as the radio plays it, in WAVs of --per entries, with a list of what each says and
	when it starts: a whole pack proofread by ear. The pack holds hashes, not texts, so the texts come from the same
	catalog and vocabulary a build reads (with --words if the build had it)."""
	names = {}
	# A spoken translation can have no firmware catalog of its own. Its hashes are English by default.
	mapping = args.translate
	if not mapping and not lang.startswith("en") and not (LANG_DIR / f"{lang}.po").is_file():
		path = VOICE_DIR / "translate" / f"{lang}.tsv"
		mapping = path if path.is_file() else None
		lang = args.screen
	for keys, _, label in pack_entries(lang, args.words, mapping, args.screen):
		for k in keys:
			names.setdefault(fnv1a(k), label)
	recs = {}
	for i in range(n):
		h, w = struct.unpack_from("<II", b, 24 + 8 * i)
		first, count = w & 0xFFFFF, w >> 20
		if first not in recs:
			recs[first] = (count, names.get(h, f"(not in this tree's catalog: hash {h:08x})"))
		elif h in names and recs[first][1].startswith("(not"):
			recs[first] = (count, names[h])
	out = Path(args.out or "voice-listen")
	out.mkdir(parents=True, exist_ok=True)
	gap = np.zeros(int(0.6 * RATE))
	order = sorted(recs.items())
	lines = []
	for part in range(0, len(order), args.per):
		name = f"part{part // args.per + 1:02d}.wav"
		audio, t = [], 0.0
		lines.append(f"{name}")
		for j, (first, (count, text)) in enumerate(order[part:part + args.per], part + 1):
			raw = b[data + first * FRAME_BYTES:data + (first + count) * FRAME_BYTES]
			x = decode(raw)
			lines.append(f"  {int(t // 60)}:{t % 60:04.1f}  {j}. {text}")
			audio += [x, gap]
			t += (len(x) + len(gap)) / RATE
		write_wav(out / name, np.concatenate(audio))
	(out / "list.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
	print(f"{len(order)} recordings in {(len(order) + args.per - 1) // args.per} files, and list.txt, in {out.resolve()}")


def lookup(b, text):
	"""Return the frames for a screen text in a checked pack or None if the radio has to spell it."""
	n = struct.unpack_from("<H", b, 6)[0]
	data = 24 + 8 * n
	h, lo, hi = fnv1a(normalize(text)), 0, n - 1
	while lo <= hi:
		mid = (lo + hi) // 2
		mh, w = struct.unpack_from("<II", b, 24 + 8 * mid)
		if mh == h:
			first, count = w & 0xFFFFF, w >> 20
			return b[data + first * FRAME_BYTES:data + (first + count) * FRAME_BYTES]
		lo, hi = (mid + 1, hi) if mh < h else (lo, mid - 1)
	return None


def pack_info(b):
	if len(b) < 24 or b[:4] != b"RFVP":
		sys.exit("not a voice pack")
	ver, n = struct.unpack_from("<HH", b, 4)
	lang = b[8:16].rstrip(b"\0").decode("ascii")
	flags, crc = struct.unpack_from("<II", b, 16)
	ok = zlib.crc32(b[24:]) == crc
	data = 24 + 8 * n
	frames = (len(b) - data) // FRAME_BYTES
	return ver, n, lang, flags, ok, data, frames


def cmd_check(args):
	"""Read a pack back as the radio does: header, CRC, a binary search by hash; --say writes an entry's audio."""
	b = Path(args.pack).read_bytes()
	ver, n, lang, flags, ok, data, frames = pack_info(b)
	print(f"version {ver}, language {lang}, {n} keys, {frames * 0.02:.0f} s of speech, {len(b) / 1024:.0f} KB, "
	      f"phonetic {'yes' if flags & 1 else 'no'}, CRC {'OK' if ok else 'BAD'}")
	if not ok:
		sys.exit(1)
	if args.all:
		listen_all(b, n, data, lang, args)
	for text in args.say or []:
		raw = lookup(b, text)
		if raw is None:
			print(f"  {text!r}: not in the pack (the radio would spell it or use the vocabulary)")
			continue
		count = len(raw) // FRAME_BYTES
		out = Path(args.out or ".") / (re.sub(r"[^\w-]+", "_", normalize(text)).strip("_") + ".wav")
		out.parent.mkdir(parents=True, exist_ok=True)
		write_wav(out, decode(raw))
		print(f"  {text!r}: {count * 0.02:.2f} s -> {out}")


def main():
	global PAD_LEAD, PAD_TAIL	# --lead and --tail set them
	ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	sub = ap.add_subparsers(dest="cmd", required=True)
	sub.add_parser("sapi-voices", help="list Windows voices for --engine sapi")
	for name in ("audition", "build"):
		p = sub.add_parser(name)
		p.add_argument("--lang", default="en", help="the firmware's language code: en, en-gb, es, fr, it, zh")
		p.add_argument("--engine", default="kokoro", choices=["kokoro", "sapi", "rhvoice", "say", "espeak", "cmd"])
		p.add_argument("--sapi-rate", type=int, default=0, choices=range(-10, 11), metavar="RATE",
			       help="Windows speech rate, -10 to 10 (default 0)")
		p.add_argument("--tts", help="for --engine cmd: a command that writes the WAV {out}; the text is on stdin")
		p.add_argument("--voice", help="the engine's voice name")
		p.add_argument("--speed", type=float, default=1.0, help="Kokoro's and say's speaking rate, 1.0 normal")
		p.add_argument("--lead", type=int, default=int(PAD_LEAD * 1000),
			       help="ms of quiet kept before each entry's speech (default %(default)s)")
		p.add_argument("--tail", type=int, default=int(PAD_TAIL * 1000),
			       help="ms kept after it (default %(default)s); two entries in a row are tail + lead apart")
	a = sub.choices["audition"]
	a.add_argument("--voices", help="comma-separated voices to compare")
	a.add_argument("--phrases", help="a text file, one phrase a line, instead of the built-in samples")
	a.add_argument("--letters", action="store_true", help="the letters A to Z as the pack says them, instead of the "
		       "samples: where voices differ most")
	a.add_argument("--clean", action="store_true", help="also write each voice before the vocoder")
	a.add_argument("--out", default="voice-audition")
	b = sub.choices["build"]
	b.add_argument("--out", help="the pack file (default voice-<lang>.rfvp)")
	b.add_argument("--words", help="a file of words to carry whole, vocab format (key | spoken): place and club names, "
		       "or what the radio's English texts say in another language. Its entries win over the menu strings' "
		       "and the vocabulary's (docs/dev/voice-languages.md)")
	b.add_argument("--translate", help="a mapping, screen text<TAB>spoken text (tools/voice/translate/): a pack in "
		       "another language for a screen in --screen's, keyed by what the screen shows; --lang is the pack's "
		       "language and the engine's")
	b.add_argument("--screen", default="en", help="with --translate: the screen's language (default en)")
	b.add_argument("--recorded", help="a directory of recorded WAVs that replace synthesized entries")
	b.add_argument("--audition", help="also write every entry, as the radio plays it, to this directory")
	b.add_argument("--limit", type=int, help="only the first N entries: a quick trial")
	c = sub.add_parser("check")
	c.add_argument("pack")
	c.add_argument("--say", action="append", help="a text to look up and write as a WAV; give it more than once")
	c.add_argument("--out", help="where the WAVs go (default: here, or voice-listen/ with --all)")
	c.add_argument("--all", action="store_true",
		       help="every recording, in WAVs of --per entries, with list.txt saying what each says and when")
	c.add_argument("--per", type=int, default=100, help="recordings in each --all file (default 100)")
	c.add_argument("--words", help="the extra words file the pack was built with, to name those entries in list.txt")
	c.add_argument("--translate", help="the spoken translation used for the build, to name entries with --all")
	c.add_argument("--screen", default="en", help="the screen language for a spoken translation (default en)")
	args = ap.parse_args()
	if args.cmd == "sapi-voices":
		from voice import sapi
		for v in sapi.voices():
			print(f"{v.name}\t{v.language}\t{v.id}")
		return
	if args.cmd in ("audition", "build"):
		if not (0 <= args.lead <= 500 and 0 <= args.tail <= 500):
			sys.exit("--lead and --tail are 0 to 500 ms")
		PAD_LEAD, PAD_TAIL = args.lead / 1000, args.tail / 1000
	{"audition": cmd_audition, "build": cmd_build, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
	try:
		main()
	except (RuntimeError, ValueError) as e:
		sys.exit(str(e))
