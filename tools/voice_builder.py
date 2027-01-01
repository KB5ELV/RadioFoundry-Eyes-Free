#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""RadioFoundry Voice Pack Builder, for Windows and macOS. See docs/user/17b-voice-prompts.md."""
import io
from pathlib import Path
import re
import sys
import threading
import wave

# tools/ci.sh runs every tool's --self-test, on machines without the window toolkit: there the builder's is skipped, not
# failed. A packaged app always has it, so its self-test (package_windows.py, package_mac.py) still runs in full
if "--self-test" in sys.argv[1:]:
	try:
		import wx  # noqa: F401
	except ImportError:
		print("voice_builder: self-test skipped, wxPython is not installed (tools/voice/requirements.txt)")
		sys.exit(0)

import wx  # noqa: E402
import wx.adv  # noqa: E402
from wx.lib.scrolledpanel import ScrolledPanel  # noqa: E402

from voice import builder, desktop  # noqa: E402
import voicepack as vp  # noqa: E402

TITLE = "RadioFoundry Voice Pack Builder"
PACKS = "RadioFoundry voice packs (*.rfvp)|*.rfvp"
MAPPINGS = "Spoken translations (*.tsv)|*.tsv"
CTRL = "Command" if desktop.MAC else "Ctrl"
HELP = """Use Tab and Shift+Tab to move between controls and Ctrl+Tab to switch pages.

Build a pack for a radio with English menus. Choose a spoken language and a matching voice installed on this computer. On Windows these are the SAPI 5 voices, RHVoice voices installed for Windows among them; a voice installed only as a screen reader add-on may be unavailable. On a Mac they are the system voices, the Eloquence and enhanced voices among them.

Ctrl+F finds a prompt by screen text or pronunciation. Use the arrow keys in the list, then Tab to edit what the radio says. F5 plays the prompt through the radio codec. F6 plays it before encoding. Escape stops playback or cancels a build. F8 moves to the status and progress report.

Ctrl+S saves your pronunciations as a TSV file. Ctrl+T opens one. Ctrl+B builds the whole pack, including prompts outside the search results. Check the voice's license before sharing a pack.

Ctrl+O opens an existing pack. On the Radio page, F5 plays the text you enter from that file. Check file works offline. Compare and Write require a radio running RadioFoundry with voice prompts. Keep it connected until the operation finishes and the radio restarts.

If something goes wrong, the builder writes the details to {log}. Attach that file to a bug report.""".replace("Ctrl+", CTRL + "+").replace(CTRL + "+Tab", "Ctrl+Tab").format(log=desktop.log_path())
# On a Mac, wx gives the Command key the shortcuts written with Ctrl; Ctrl+Tab still switches pages


class Canceled(Exception):
	pass


class Report(io.StringIO):
	def __init__(self, show):
		super().__init__()
		self.show = show

	def write(self, text):
		n = super().write(text)
		if "\n" in text:
			wx.CallAfter(self.show, self.getvalue().strip())
		return n


def language_name(code):
	info = wx.Locale.FindLanguageInfo(code)
	return f"{info.Description} ({code})" if info else code


def field(row, parent, label, kind=wx.TextCtrl, stretch=1, **kwargs):
	row.Add(wx.StaticText(parent, label=label), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
	# On Windows, Tab skips a single-line, read-only edit control. Let the user read and copy these values.
	if kwargs.get("style") == wx.TE_READONLY:
		kwargs.update(style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_NO_VSCROLL, size=parent.FromDIP((-1, 42)))
	control = kind(parent, name=label.replace("&", ""), **kwargs)
	row.Add(control, stretch, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
	return control


class NumberChoice(wx.Choice):
	"""A number picked from a list, for macOS: there VoiceOver reads it with its label and the arrow keys step it,
	where a spin control has no label of its own and sends VoiceOver's focus back to its text field after each step.
	Value reads and sets the number, as a spin control's does. The largest is at the top, so the up arrow gives more,
	as a spin control's up arrow does"""
	def __init__(self, parent, name, min, max, initial, step=1, unit="", normal=None):
		self.values = list(range(min, max + 1, step))[::-1]
		def text(v):
			t = f"{v} {unit}".strip()
			return f"{t} (normal)" if v == normal else t
		super().__init__(parent, name=name, choices=[text(v) for v in self.values])
		self.Value = initial

	@property
	def Value(self):
		return self.values[self.GetSelection()]

	@Value.setter
	def Value(self, value):
		self.SetSelection(min(range(len(self.values)), key=lambda i: abs(self.values[i] - value)))


def number(row, parent, label, min, max, initial, step, unit="", normal=None):
	"""A labeled number: a spin control, or on macOS a list of steps (NumberChoice)"""
	if desktop.MAC:
		return field(row, parent, label, NumberChoice, min=min, max=max, initial=initial, step=step, unit=unit,
			     normal=normal)
	return field(row, parent, f"{label} ({unit})" if unit else label, wx.SpinCtrl, min=min, max=max, initial=initial)


def row(container):
	line = wx.BoxSizer(wx.HORIZONTAL)
	container.Add(line, 0, wx.EXPAND | wx.ALL, 5)
	return line


class Window(wx.Frame):
	def __init__(self):
		super().__init__(None, title=TITLE)
		self.busy = self.cancel = self.sound = self.pack = None
		self.player = desktop.Player()
		self.languages = list(builder.languages().items())
		self.boards = builder.radios()
		self.prompts = builder.Prompts("en")
		self.current = None
		self.voice_list = []
		self.shortcuts = []
		panel = wx.Panel(self)
		layout = wx.BoxSizer(wx.VERTICAL)
		self.book = wx.Notebook(panel)
		self._editor()
		self._radio()
		layout.Add(self.book, 1, wx.EXPAND | wx.ALL, 8)
		line = row(layout)
		self.gauge = wx.Gauge(panel, name="Build progress")
		line.Add(self.gauge, 1, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
		self.stop = self.button(line, panel, "Stop (Esc)", self.on_stop)
		self.stop.Disable()
		self.button(line, panel, "Help (F1)", self.help)
		layout.Add(wx.StaticText(panel, label="Status and progress (F8)"), 0, wx.LEFT, 8)
		self.status = wx.TextCtrl(panel, name="Status and progress", style=wx.TE_READONLY | wx.TE_MULTILINE,
					 size=self.FromDIP((-1, 76)))
		layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
		panel.SetSizer(layout)
		self.bind_keys()
		if desktop.MAC:
			self.mac_menus()
		self.Bind(wx.EVT_CLOSE, self.on_close)
		self.SetMinSize(self.FromDIP((520, 420)))
		self.SetSize(self.FromDIP((840, 730)))
		if self.Size.height > wx.GetClientDisplayRect().height:
			self.Maximize()
		self.Center()
		self.load_prompts(self.prompts, 0)
		self.refresh_voices()
		self.language.SetFocus()

	def button(self, line, parent, label, fn):
		b = wx.Button(parent, label=label, name=label.replace("&", ""))
		b.Bind(wx.EVT_BUTTON, lambda event: self.invoke(fn))
		line.Add(b, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 6)
		return b

	def _editor(self):
		page = ScrolledPanel(self.book)
		self.book.AddPage(page, "Build")
		layout = wx.BoxSizer(wx.VERTICAL)
		line = row(layout)
		names = [language_name(c) + (" (draft)" if builder.is_draft(p) else "") for c, p in self.languages]
		self.language = field(line, page, "Spoken &language", wx.Choice, choices=names)
		self.language.Bind(wx.EVT_CHOICE, self.change_language)
		self.button(line, page, "Open TSV… (Ctrl+T)", self.open_mapping)
		self.button(line, page, "Save TSV… (Ctrl+S)", self.save_mapping)
		line = row(layout)
		self.voice = field(line, page, "&Voice", wx.Choice)
		self.button(line, page, "Refresh voices", self.refresh_voices)
		line = row(layout)
		self.rate = number(line, page, "Speech &rate", -10, 10, 0, 1, normal=0)
		self.lead = number(line, page, "Pause before", 0, 500, 40, 10, "ms")
		self.tail = number(line, page, "Pause after", 0, 500, 40, 10, "ms")
		line = row(layout)
		self.recordings = field(line, page, "&WAV folder (optional)")
		self.button(line, page, "Browse…", self.browse_recordings)
		line = row(layout)
		self.find = field(line, page, "&Find (Ctrl+F)", style=wx.TE_PROCESS_ENTER)
		self.find.Bind(wx.EVT_TEXT, lambda event: self.filter())
		self.find.Bind(wx.EVT_TEXT_ENTER, lambda event: self.listing.SetFocus())
		self.button(line, page, "&Add phrase…", self.add_phrase)
		self.count = wx.StaticText(page, label="&Prompts for English menus")
		layout.Add(self.count, 0, wx.LEFT | wx.TOP, 5)
		self.listing = wx.ListBox(page, name="Prompts for English menus", style=wx.LB_SINGLE | wx.LB_HSCROLL,
					  size=self.FromDIP((400, 130)))
		self.listing.Bind(wx.EVT_LISTBOX, lambda event: self.select())
		self.listing.Bind(wx.EVT_LISTBOX_DCLICK, lambda event: self.invoke(self.preview))
		layout.Add(self.listing, 1, wx.EXPAND | wx.ALL, 5)
		self.spoken = field(row(layout), page, "&Spoken text")
		self.spoken.Bind(wx.EVT_TEXT, self.edit)
		self.filename = field(row(layout), page, "Recording filename", style=wx.TE_READONLY)
		line = row(layout)
		self.button(line, page, "Radio preview (F5)", self.preview)
		self.button(line, page, "Before encoding (F6)", lambda: self.preview(False))
		self.button(line, page, "Undo text edit", self.undo)
		line.AddStretchSpacer()
		self.button(line, page, "&Build pack… (Ctrl+B)", self.build)
		page.SetSizer(layout)
		page.SetupScrolling()

	def _radio(self):
		page = ScrolledPanel(self.book)
		self.book.AddPage(page, "Radio")
		layout = wx.BoxSizer(wx.VERTICAL)
		line = row(layout)
		self.path = field(line, page, "Voice &pack", style=wx.TE_READONLY)
		self.button(line, page, "&Open pack… (Ctrl+O)", self.open_pack)
		self.details = field(row(layout), page, "Pack details", style=wx.TE_READONLY)
		line = row(layout)
		self.phrase = field(line, page, "&Screen text", value="Settings", style=wx.TE_PROCESS_ENTER)
		self.phrase.Bind(wx.EVT_TEXT_ENTER, lambda event: self.invoke(self.preview))
		self.button(line, page, "Play from file (F5)", self.preview)
		layout.AddSpacer(16)
		self.board = field(row(layout), page, "Radio &model", wx.Choice,
				   choices=["Choose your radio"] + [b.name for b in self.boards])
		self.board.SetSelection(0)
		self.port = field(row(layout), page, "Serial por&t (optional)")
		self.port.SetHint(desktop.PORT_HINT)
		help_text = wx.StaticText(page, label="Check the file before connecting the radio. To compare or write, turn on "
					       "the radio normally with RadioFoundry running. Both operations restart it. "
					       "Keep the cable connected until the operation finishes.")
		help_text.Wrap(self.FromDIP(540))
		layout.Add(help_text, 0, wx.ALL, 8)
		line = row(layout)
		self.button(line, page, "Check &file offline", lambda: self.transfer("validate"))
		self.button(line, page, "&Compare with radio…", lambda: self.transfer("compare"))
		self.button(line, page, "&Write to radio…", lambda: self.transfer("write"))
		page.SetSizer(layout)
		page.SetupScrolling()

	def bind_keys(self):
		bindings = []
		for key, fn in [("F", self.focus_find), ("T", self.open_mapping), ("S", self.save_mapping),
				("O", self.open_pack), ("B", self.build), (wx.WXK_F5, self.preview),
				(wx.WXK_F6, lambda: self.preview(False)), (wx.WXK_F8, self.focus_status),
				(wx.WXK_ESCAPE, self.on_stop), (wx.WXK_F1, self.help)]:
			item = wx.NewIdRef()
			self.shortcuts.append(item)
			self.Bind(wx.EVT_MENU, lambda event, f=fn: self.invoke(f), id=item)
			if isinstance(key, str):
				bindings.append((wx.ACCEL_CTRL, ord(key), int(item)))
			else:
				bindings.append((wx.ACCEL_NORMAL, key, int(item)))
		self.SetAcceleratorTable(wx.AcceleratorTable(bindings))

	def mac_menus(self):
		"""A Mac app's menu bar: Quit (Command-Q, moved to the app menu by wxWidgets) goes through on_close, as the close
		button does, and the Edit menu gives the text fields Command-X, C, V and A, which macOS takes from the menu.
		Windows keeps the window without menus, its own keys doing the same"""
		bar = wx.MenuBar()
		file = wx.Menu()
		file.Append(wx.ID_CLOSE, "Close Window\tCtrl+W")
		file.Append(wx.ID_EXIT, "Quit RadioFoundry Voice Builder\tCtrl+Q")
		bar.Append(file, "&File")
		edit = wx.Menu()
		for item in (wx.ID_UNDO, wx.ID_REDO, None, wx.ID_CUT, wx.ID_COPY, wx.ID_PASTE, wx.ID_SELECTALL):
			if item is None:
				edit.AppendSeparator()
			else:
				edit.Append(item)	# a text field handles the stock ids itself
		bar.Append(edit, "&Edit")
		help = wx.Menu()
		help.Append(wx.ID_HELP, "Voice Pack Builder Help")	# F1 is in the accelerator table already
		bar.Append(help, "&Help")
		self.SetMenuBar(bar)
		self.Bind(wx.EVT_MENU, lambda event: self.Close(), id=wx.ID_EXIT)
		self.Bind(wx.EVT_MENU, lambda event: self.Close(), id=wx.ID_CLOSE)
		self.Bind(wx.EVT_MENU, lambda event: self.invoke(self.help), id=wx.ID_HELP)

	def invoke(self, fn):
		if self.busy and fn not in (self.on_stop, self.focus_status, self.help):
			return
		try:
			fn()
		except (Exception, SystemExit) as e:
			self.error(str(e))

	def help(self):
		wx.MessageBox(HELP, TITLE, wx.OK | wx.ICON_INFORMATION, self)

	def error(self, message, exc=None):
		desktop.log(message, exc)
		self.report(message)
		wx.MessageBox(message, TITLE, wx.OK | wx.ICON_ERROR, self)

	def report(self, message):
		self.status.ChangeValue(message)
		self.status.SetInsertionPointEnd()
		desktop.announce(self.status, message)

	def focus_status(self):
		self.status.SetFocus()
		self.status.SelectAll()

	def focus_find(self):
		self.book.SetSelection(0)
		self.find.SetFocus()
		self.find.SelectAll()

	def refresh_voices(self):
		old = self.voice.GetSelection()
		previous = self.voice_list[old].id if old != wx.NOT_FOUND else ""
		try:
			self.voice_list = desktop.voices()
		except Exception as e:
			self.voice_list = []
			self.voice.Clear()
			self.report(f"The {desktop.VOICES} voices could not be listed. Check your installation and refresh voices. {e}")
			return
		names = [f"{v.name} ({v.language})" if v.language else v.name for v in self.voice_list]
		self.voice.Set([name if names.count(name) == 1 else f"{name} – {v.id}" for name, v in zip(names, self.voice_list)])
		self.select_voice(previous)

	def select_voice(self, previous=""):
		if not self.voice_list:
			self.report(f"Install a {desktop.VOICES} voice and select Refresh voices. You can still open and write packs.")
			return
		lang = self.prompts.lang.split("-")[0]
		match = next((i for i, v in enumerate(self.voice_list) if v.language.lower().split("-")[0] == lang), None)
		match = next((i for i, v in enumerate(self.voice_list) if v.language.lower() == self.prompts.lang), match)
		which = next((i for i, v in enumerate(self.voice_list) if v.id == previous), match)
		if which is None:
			self.voice.SetSelection(wx.NOT_FOUND)
			self.report(f"No matching voice found for {language_name(lang)}. Choose a voice or install one and refresh.")
		else:
			self.voice.SetSelection(which)
			self.report(f"{len(self.prompts.entries):,} prompts. {self.voice.GetStringSelection()}. Press F5 to listen.")

	def load_prompts(self, prompts, selection):
		self.prompts = prompts
		self.language_index = selection
		self.language.SetSelection(selection)
		self.find.ChangeValue("")
		self.current = None
		self.filter()
		self.select_voice()
		self.book.SetSelection(0)

	def change_language(self, event):
		index = self.language.GetSelection()
		if index in (wx.NOT_FOUND, self.language_index):
			return
		self.language.SetSelection(self.language_index)

		def switch():
			if self.discard():
				code, path = self.languages[index]
				self.load_prompts(builder.Prompts(code, path), index)

		self.invoke(switch)

	def filter(self):
		self.results = list(self.prompts.find(self.find.Value))
		labels = []
		for i in self.results:
			keys, _, label = self.prompts.entry(i)
			labels.append(label if keys[0] == vp.normalize(label) else f"{label} ({keys[0]})")
		self.count.SetLabel(f"&Prompts for English menus ({len(labels):,} of {len(self.prompts.entries):,})")
		self.listing.Freeze()
		try:
			self.listing.Set(labels)
			if self.results:
				index = self.results.index(self.current) if self.current in self.results else 0
				self.listing.SetSelection(index)
		finally:
			self.listing.Thaw()
		self.select()

	def select(self):
		index = self.listing.GetSelection()
		self.current = self.results[index] if index != wx.NOT_FOUND else None
		self.spoken.Enable(self.current is not None)
		if self.current is None:
			self.spoken.ChangeValue("")
			self.filename.ChangeValue("")
			return
		_, spoken, _ = self.prompts.entry(self.current)
		self.spoken.ChangeValue(spoken)
		self.filename.ChangeValue(self.prompts.filenames[self.current])

	def edit(self, event):
		if self.current is not None:
			self.prompts.edit(self.current, self.spoken.Value)

	def undo(self):
		if self.current is not None:
			self.spoken.SetValue(self.prompts.entries[self.current][1])
			self.spoken.SetFocus()

	def add_phrase(self):
		with wx.TextEntryDialog(self, "Enter the text as the radio shows it.", "Add phrase") as dialog:
			if dialog.ShowModal() == wx.ID_OK:
				self.prompts.add(dialog.Value)
				self.current = len(self.prompts.entries) - 1
				self.find.ChangeValue("")
				self.filter()
				self.spoken.SetFocus()
				self.spoken.SelectAll()

	def discard(self):
		if not self.prompts.changed:
			return True
		answer = wx.MessageBox("Save your changes to a translation file before continuing?",
							   TITLE, wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION, self)
		return answer == wx.NO or (answer == wx.YES and self.save_mapping())

	def choose(self, title, wildcard, filename=""):
		style = wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT if filename else wx.FD_OPEN | wx.FD_FILE_MUST_EXIST
		with wx.FileDialog(self, title, defaultFile=filename, wildcard=wildcard, style=style) as dialog:
			if dialog.ShowModal() == wx.ID_OK:
				return Path(dialog.GetPath())

	def browse_recordings(self):
		with wx.DirDialog(self, "Choose a folder of recorded WAV files", style=wx.DD_DIR_MUST_EXIST) as dialog:
			if dialog.ShowModal() == wx.ID_OK:
				self.recordings.SetValue(dialog.GetPath())

	def save_mapping(self):
		path = self.choose("Save spoken translation", MAPPINGS, f"{self.prompts.lang}.tsv")
		if not path:
			return False
		self.prompts.save(path)
		self.language_index = self.mapping_index(self.prompts.lang, path)
		self.language.SetSelection(self.language_index)
		self.report(f"Saved the spoken translation to {path}.")
		return True

	def mapping_index(self, code, path):
		# A personal translation and the built-in language must both remain selectable.
		if (code, path) not in self.languages:
			self.languages.append((code, path))
			self.language.Append(f"{language_name(code)} – {path}")
		return self.languages.index((code, path))

	def open_mapping(self):
		if not self.discard():
			return
		path = self.choose("Open spoken translation for English menus", MAPPINGS)
		if not path:
			return
		code = path.stem if re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z]{2})?", path.stem) else self.prompts.lang
		with wx.TextEntryDialog(self, "Enter the spoken language code, such as en or pl.", "Spoken language", code) as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			prompts = builder.Prompts(dialog.Value.strip(), path)
		self.load_prompts(prompts, self.mapping_index(prompts.lang, path))

	def settings(self):
		i = self.voice.GetSelection()
		if i == wx.NOT_FOUND:
			raise ValueError("Choose a voice on the Build page.")
		folder = self.recordings.Value.strip()
		return builder.Settings(self.prompts.lang, self.voice_list[i].id, self.rate.Value, self.lead.Value,
								self.tail.Value, Path(folder) if folder else None)

	def preview(self, radio=True):
		if self.book.GetSelection() == 1:
			if not radio:
				self.report("Use F5 to hear this pack. F6 plays the original speech on the Build page.")
				return
			if not self.pack:
				raise ValueError("Open or build a voice pack first.")
			self.pack.check_file()
			text = self.phrase.Value
			self.start("Decoding the recording…", lambda: self.pack.preview(text), self.play)
		else:
			if self.current is None:
				raise ValueError("Select a prompt first.")
			entry = self.prompts.entry(self.current)
			filename, settings = self.prompts.filenames[self.current], self.settings()
			self.start("Preparing the preview…", lambda: settings.preview(entry, filename, radio), self.play)

	def play(self, data):
		with wave.open(io.BytesIO(data), "rb") as wav:
			duration = wav.getnframes() * 1000 // wav.getframerate()
		self.player.play(data)
		self.sound = True
		self.playback_timer = wx.CallLater(duration + 250, self.playback_ended)
		self.stop.Enable()
		self.report("Playing the preview. Press Escape to stop.")

	def playback_ended(self):
		self.player.stop()
		self.sound = None
		self.stop.Disable()
		self.report("Preview finished.")

	def build(self):
		self.book.SetSelection(0)
		settings = self.settings()
		entries = self.prompts.snapshot()
		path = self.choose("Build voice pack", PACKS, f"voice-{settings.lang}.rfvp")
		if not path:
			return
		self.start("Building the voice pack…", lambda: settings.build(path, entries, self.progress),
				   self.built, cancelable=True)

	def progress(self, done, total, key):
		if self.cancel.is_set():
			raise Canceled()
		if done % 10 == 0 or done == total:
			wx.CallAfter(self.show_progress, done, total, key)

	def show_progress(self, done, total, key):
		percent = done * 100 // total
		self.gauge.SetValue(percent)
		if not self.cancel.is_set():
			self.report(f"{percent}%. Built {done:,} of {total:,} prompts. {key}")

	def built(self, pack):
		self.set_pack(pack)
		wx.MessageBox(f"Saved {pack.path}.\n{pack.summary}.\n\nYou can play and check this pack on the Radio page.",
					  TITLE, wx.OK | wx.ICON_INFORMATION, self)

	def open_pack(self):
		path = self.choose("Open voice pack", PACKS)
		if path:
			self.set_pack(builder.Pack(path))

	def set_pack(self, pack):
		self.pack = pack
		self.path.ChangeValue(str(pack.path))
		self.details.ChangeValue(pack.summary)
		self.book.SetSelection(1)
		self.phrase.SetFocus()
		self.phrase.SelectAll()
		self.report(f"Loaded {pack.path.name}. {pack.summary}. Press F5 to listen.")

	def transfer(self, action):
		if not self.pack:
			raise ValueError("Open or build a voice pack first.")
		index = self.board.GetSelection()
		board = self.boards[index - 1] if index > 0 else None
		port = self.port.Value.strip()
		pack = self.pack
		pack.check_file()
		pack.check_target(board, port)
		if action != "validate":
			if action == "write":
				question = "Replace the voice pack on this radio?"
				if builder.is_draft(builder.languages().get(pack.lang)):
					question += "\nIf you used the included draft translation, have a native speaker review it first."
			else:
				question = "Compare the installed voice pack with this file? This only reads the radio."
			target = port or "automatic port detection"
			message = (f"{question}\n\n{board.name}, {target}\n{pack.path}\n{pack.summary}\n\n"
					   "Connect only the selected radio. Keep it connected until it restarts.")
			if wx.MessageBox(message, TITLE, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
				return
		log = Report(self.report)
		result = {"validate": "The file passed all checks and fits the selected radio. No radio was contacted.",
				  "compare": "The voice pack on the radio matches this file.",
				  "write": "The radio verified the voice pack. To enable prompts, hold # while switching the radio on."}

		def finished(_):
			self.report(log.getvalue().strip() + "\n" + result[action])
			wx.MessageBox(result[action], TITLE, wx.OK | wx.ICON_INFORMATION, self)

		self.start("Checking the file…" if action == "validate" else "Keep the radio connected until it restarts.",
				   lambda: pack.transfer(board, port, action, log), finished)

	def start(self, message, work, success, cancelable=False):
		self.on_stop()
		self.busy = message
		self.cancel = threading.Event() if cancelable else None
		self.focus = wx.Window.FindFocus()
		self.book.Disable()
		self.stop.Enable(cancelable)
		self.gauge.SetValue(0)
		self.report(message)
		if cancelable:
			self.stop.SetFocus()

		def worker():
			try:
				with desktop.speech_thread():
					value = work()
			except Canceled:
				wx.CallAfter(self.finish, self.report, "Build canceled. The previous file is unchanged.")
			except (Exception, SystemExit) as e:
				desktop.log(f"{message}: {e!r}", e)
				wx.CallAfter(self.finish, self.error, str(e) or type(e).__name__)
			else:
				wx.CallAfter(self.finish, success, value)

		threading.Thread(target=worker).start()

	def finish(self, callback, value):
		self.busy = self.cancel = None
		self.book.Enable()
		self.stop.Disable()
		if self.focus:
			self.focus.SetFocus()
		self.invoke(lambda: callback(value))

	def on_stop(self):
		if self.cancel:
			self.cancel.set()
			self.stop.Disable()
			self.report("Canceling after the current prompt…")
		if self.sound:
			self.playback_timer.Stop()
			self.player.stop()
			self.sound = None
			self.stop.Disable()
			self.report("Playback stopped.")

	def on_close(self, event):
		if self.busy:
			self.on_stop()
			if not self.cancel:
				wx.MessageBox("Wait for the current operation to finish before closing the builder.",
							  TITLE, wx.OK | wx.ICON_INFORMATION, self)
			event.Veto()
			return
		self.on_stop()
		try:
			if self.discard():
				event.Skip()
				return
		except (Exception, SystemExit) as e:
			self.error(str(e))
		event.Veto()


def self_test(report):
	"""Test the installed application without playing audio or connecting to a radio."""
	import tempfile
	import traceback

	with report.open("w", encoding="utf-8") as log:
		try:
			frame = Window()
			for code, path in frame.languages:
				prompts = builder.Prompts(code, path)
				print(code, len(prompts.snapshot()), "prompts", file=log)
			if not frame.voice_list:
				raise RuntimeError(frame.status.Value)
			if frame.voice.GetSelection() == wx.NOT_FOUND:
				frame.voice.SetSelection(0)
			print(frame.voice.GetStringSelection(), file=log)
			with tempfile.TemporaryDirectory() as folder:
				entries = [e for e in frame.prompts.snapshot() if e[2] in ("Settings", "Sound")]
				pack = frame.settings().build(Path(folder) / "test.rfvp", entries, None)
				frame.set_pack(builder.Pack(pack.path))
				wav = frame.pack.preview("Settings")
				if (desktop.WINDOWS and not wx.adv.Sound().CreateFromData(wav)) or not any(wav[44:]):
					raise RuntimeError("The decoded preview is empty or invalid.")
				print(frame.pack.summary, file=log)
				for board in frame.boards:
					out = io.StringIO()
					frame.pack.transfer(board, "", "validate", out)
					print(out.getvalue(), file=log)
			# A dry run loads stubtool but stops before these imports on the real serial path.
			import f4stub, serial.tools.list_ports
			# The tool that finds a programming cable when the port is left blank. This only lists the ports.
			builder.cli.serialflash.tool("serial_loader").list_cables()
			frame.Destroy()
			print("PASS", file=log)
		except (Exception, SystemExit):
			traceback.print_exc(file=log)
			return 1
	return 0


def unexpected(kind, exc):
	"""An error nothing caught: written to the log, and the user told where it is, so a bug report can carry it"""
	desktop.log(f"Unexpected error ({kind})", exc)
	message = (f"Something unexpected went wrong: {exc}\n\nThe details are in {desktop.log_path()}. "
		   "Please attach that file to a bug report.")
	if wx.GetApp() is not None:
		wx.CallAfter(wx.MessageBox, message, TITLE, wx.OK | wx.ICON_ERROR)


def main():
	sys.excepthook = lambda t, e, tb: unexpected("main", e)
	threading.excepthook = lambda a: unexpected("worker", a.exc_value)
	app = wx.App(False)
	if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
		return self_test(Path(sys.argv[2]))
	frame = Window()
	frame.Show()
	if len(sys.argv) == 2:
		wx.CallAfter(frame.invoke, lambda: frame.set_pack(builder.Pack(Path(sys.argv[1]))))
	app.MainLoop()


if __name__ == "__main__":
	sys.exit(main())
