# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The voice pack builder's work, independent of wx and of the system, and usable in the host tests."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace

import voicepack as vp
from voice import desktop

if not getattr(sys, "frozen", False):
	sys.path.insert(0, str(vp.ROOT / "tools/rfoundry"))
from rfoundry import boards, cli


@contextmanager
def output(path):
	"""A canceled or failed build must never replace a working pack or translation."""
	with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
		tmp = Path(f.name)
	try:
		yield tmp
		tmp.replace(path)
	finally:
		tmp.unlink(missing_ok=True)


def languages():
	return {"en": None, **{p.stem: p for p in sorted((vp.VOICE_DIR / "translate").glob("*.tsv"))}}


def is_draft(path):
	return bool(path and any(s.startswith("# DRAFT:") for s in path.read_text(encoding="utf-8-sig").splitlines()))


class Prompts:
	"""The screen stays in English. Multiple screen variants can have one spoken translation."""
	def __init__(self, lang, mapping=None):
		if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]+)?", lang) or len(lang) > 8:
			raise ValueError("Enter a language code such as en, pl or en-GB, up to eight characters long.")
		self.lang = lang.lower()
		self.template = []
		self.entries = vp.pack_entries(self.lang, mapping=mapping, template=self.template)
		self.filenames = vp.recording_names(self.entries)
		self.edits = {}
		self.saved_count = len(self.entries)

	@property
	def changed(self):
		return bool(self.edits or self.saved_count != len(self.entries))

	def add(self, text):
		text = text.strip()
		key = vp.normalize(text)
		if not key or re.search(r"[\t\r\n]", text):
			raise ValueError("Enter a word or phrase on a single line without tabs.")
		if len(key.encode("utf-8")) >= 192:
			raise ValueError("Shorten the phrase. The radio looks up at most 191 bytes of screen text.")
		if any(key in keys for keys, _, _ in self.entries):
			raise ValueError(f"The radio already has an entry for {text!r}. Find it to edit its pronunciation.")
		added, _ = vp.translate(self.entries, {text: text})
		self.entries.extend(added)
		self.filenames = vp.recording_names(self.entries)

	def entry(self, index):
		keys, spoken, label = self.entries[index]
		return keys, self.edits.get(label, spoken), label

	def edit(self, index, text):
		_, original, label = self.entries[index]
		if text == original:
			self.edits.pop(label, None)
		else:
			self.edits[label] = text

	def find(self, query):
		query = query.strip().casefold()
		for i in range(len(self.entries)):
			keys, spoken, label = self.entry(i)
			if not query or any(query in s.casefold() for s in (label, spoken, *keys)):
				yield i

	def snapshot(self):
		entries = [self.entry(i) for i in range(len(self.entries))]
		for _, spoken, label in entries:
			if not spoken.strip() or re.search(r"[\t\r\n]", spoken):
				raise ValueError(f"Enter a single line of spoken text for {label!r} without tabs.")
		return entries

	def save(self, path):
		entries = self.snapshot()
		with output(path) as tmp:
			vp.write_mapping(tmp, entries, self.template)
		self.entries = entries
		self.edits.clear()
		self.saved_count = len(entries)


@dataclass(frozen=True)
class Settings:
	lang: str
	voice: str
	rate: int = 0
	lead: int = 80
	tail: int = 150
	recordings: Path = None
	engine_name: str = desktop.ENGINE	# sapi on Windows, say on macOS

	def engine(self):
		if not self.voice:
			raise ValueError("Choose an installed voice first.")
		if not -10 <= self.rate <= 10 or not 0 <= self.lead <= 500 or not 0 <= self.tail <= 500:
			raise ValueError("Use a speech rate from -10 to 10 and pauses from 0 to 500 milliseconds.")
		if self.recordings and not self.recordings.is_dir():
			raise ValueError(f"Choose an existing recordings folder or clear the field. {self.recordings}")
		# One rate for both: SAPI's -10 to 10; for say, about 10% faster or slower a step from its usual rate
		return vp.Engine(SimpleNamespace(engine=self.engine_name, sapi_rate=self.rate, speed=1.1 ** self.rate,
						 tts=None), self.lang)

	def preview(self, entry, filename, radio=True):
		_, spoken, label = entry
		if not spoken.strip():
			raise ValueError(f"Enter spoken text for {label!r} before listening.")
		wav = self.recordings / filename if self.recordings else None
		x, _ = vp.prompt_clip(self.engine(), spoken, self.voice, wav, self.lead / 1000, self.tail / 1000)
		if x is None or not len(x):
			raise ValueError(f"No speech for {label!r}. Change its spoken text or recording and try again.")
		return vp.wav_bytes(vp.decode(vp.encode(x)) if radio else x)

	def build(self, path, entries, progress):
		with output(path) as tmp:
			vp.build_pack(tmp, entries, self.engine(), self.voice, rec=self.recordings, lead=self.lead / 1000,
				      tail=self.tail / 1000, progress=progress, strict=True)
			pack = Pack(path, tmp.read_bytes())
		return pack


def radios():
	return [b for b in boards.by() if b.stub and b.stub.get("voice")]


class Pack:
	"""Keep the bytes the user reviewed, even if the original file changes during confirmation."""
	def __init__(self, path, data=None):
		self.path = path
		self.data = path.read_bytes() if data is None else data
		self.validate(len(self.data))
		_, self.keys, self.lang, _, _, _, frames = vp.pack_info(self.data)
		self.summary = f"{self.lang}, {self.keys:,} keys, {frames * 0.02:,.0f} seconds, {len(self.data):,} bytes"

	def validate(self, room):
		problems = cli.voice_pack_problems(self.data, room)
		if problems:
			raise ValueError(f"Cannot use {self.path.name}. " + ". ".join(problems))

	def preview(self, text):
		frames = vp.lookup(self.data, text)
		if not frames:
			raise ValueError(f"This pack has no recording for {text!r}. Enter the text shown on the radio.")
		return vp.wav_bytes(vp.decode(frames))

	def check_file(self):
		if not self.path.is_file() or self.path.read_bytes() != self.data:
			raise ValueError("The file changed or moved. Open the pack again before continuing.")

	def check_target(self, board, port):
		if not board or not board.stub or not board.stub.get("voice"):
			raise ValueError("Choose a radio with space for voice prompts.")
		lo, hi = board.stub["voice"]
		self.validate(hi - lo)
		if port and not desktop.port_ok(port):
			raise ValueError(f"Enter a serial port such as {desktop.PORT_EXAMPLE} or leave it blank for automatic "
					 "detection.")

	def transfer(self, board, port, action, log):
		self.check_target(board, port)
		flags = {"validate": ["--dry-run"], "compare": ["--check"], "write": []}[action]
		with tempfile.TemporaryDirectory() as folder:
			path = Path(folder) / "voice.rfvp"
			path.write_bytes(self.data)
			args = ["voice", "write", str(path), "--board", board.id, *flags]
			if port:
				args.extend(["--port", port])
			# rfoundry and the bundled tools report to the console. The desktop build has no console.
			with redirect_stdout(log), redirect_stderr(log):
				result = cli.main(args)
		if result:
			raise RuntimeError(log.getvalue().strip() or f"rfoundry stopped with code {result}.")
