# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""What the voice pack builder needs from the computer it runs on: its speech voices, a thread that may speak, sound
playback, screen reader announcements, the radio's port and an error log. One app for every system
(docs/dev/voice-pack-app.md); only these differ."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from typing import NamedTuple

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
ENGINE = "sapi" if WINDOWS else "say" if MAC else "rhvoice"	# voicepack.py's engine for this system's voices
VOICES = "Windows SAPI 5" if WINDOWS else "macOS" if MAC else "system"
PORT_EXAMPLE = "COM3" if WINDOWS else "/dev/cu.usbmodem101" if MAC else "/dev/ttyACM0"
PORT_HINT = f"For example, {PORT_EXAMPLE}. Leave blank to detect the radio."


class Voice(NamedTuple):
	name: str
	id: str		# what --voice takes: the SAPI token ID, the macOS voice name
	language: str	# BCP 47, "en-US"; "" when the system doesn't say


def voices():
	"""The installed voices this system's engine speaks with."""
	if WINDOWS:
		from voice import sapi
		return sapi.voices()
	if MAC:
		return say_voices(subprocess.run(["say", "-v", "?"], capture_output=True, text=True, check=True).stdout)
	return []	# Linux: RHVoice has no voice list to ask; the command line names the voice


def say_voices(listing):
	"""`say -v '?'`: a name, which can hold spaces and parentheses ("Eddy (English (US))"), the locale, then # and a
	sample sentence"""
	out = []
	for line in listing.splitlines():
		m = re.match(r"(.+?)\s+([a-z]{2,3})[_-]([A-Za-z0-9]+)\s+#", line)
		if m:
			name = m[1].strip()
			out.append(Voice(name, name, f"{m[2]}-{m[3]}"))
	return out


@contextmanager
def speech_thread():
	"""A worker thread that speaks: SAPI's COM objects need the thread set up for them. On macOS, App Nap is held
	off while it works: a build behind other windows would otherwise be slowed to a crawl (each prompt starts say
	and the encoder), as a Terminal build is not"""
	if WINDOWS:
		import pythoncom
		pythoncom.CoInitialize()
		try:
			yield
		finally:
			pythoncom.CoUninitialize()
		return
	token = None
	if MAC:
		try:
			import Foundation
			info = Foundation.NSProcessInfo.processInfo()
			token = info.beginActivityWithOptions_reason_(
				getattr(Foundation, "NSActivityUserInitiated", 0x00FFFFFF), "Building a voice pack")
		except ImportError:
			pass
	try:
		yield
	finally:
		if token is not None:
			info.endActivity_(token)


def port_ok(port):
	"""A port a user may type: COM3, or a device path (/dev/cu.usbmodem101, /dev/ttyACM0)"""
	return bool(re.fullmatch(r"COM[1-9][0-9]*", port, re.IGNORECASE) or re.fullmatch(r"/dev/[\w.\-]+", port))


class Player:
	"""Plays a WAV given as bytes, in the background, and stops it"""
	def __init__(self):
		self.sound = self.proc = self.file = None

	def play(self, data):
		self.stop()
		if WINDOWS:
			import wx.adv
			sound = wx.adv.Sound()
			if not sound.CreateFromData(data) or not sound.Play(wx.adv.SOUND_ASYNC):
				raise RuntimeError("Windows could not play the preview. Check your audio output device.")
			self.sound = sound
			return
		player = shutil.which("afplay") if MAC else shutil.which("paplay") or shutil.which("aplay")
		if not player:
			raise RuntimeError("No sound player found (afplay on macOS, paplay or aplay on Linux).")
		fd, self.file = tempfile.mkstemp(suffix=".wav")
		with os.fdopen(fd, "wb") as f:
			f.write(data)
		self.proc = subprocess.Popen([player, self.file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

	def stop(self):
		if self.sound is not None:
			self.sound.Stop()
			self.sound = None
		if self.proc is not None:
			if self.proc.poll() is None:
				self.proc.terminate()
				self.proc.wait(timeout=2)
			self.proc = None
		if self.file:
			Path(self.file).unlink(missing_ok=True)
			self.file = None


def announce(control, text):
	"""Have the screen reader say a status change, as it does for a live region: a value change event on Windows
	(NVDA and JAWS read the status field), an announcement request on macOS (VoiceOver; needs PyObjC, else the user
	reads the status field with F8)"""
	if WINDOWS:
		import wx
		wx.Accessible.NotifyEvent(wx.ACC_EVENT_OBJECT_VALUECHANGE, control, wx.OBJID_CLIENT, wx.ACC_SELF)
	elif MAC:
		try:
			import AppKit
		except ImportError:
			return
		app = AppKit.NSApplication.sharedApplication()
		AppKit.NSAccessibilityPostNotificationWithUserInfo(
			app.mainWindow() or app, AppKit.NSAccessibilityAnnouncementRequestedNotification,
			{AppKit.NSAccessibilityAnnouncementKey: text,
			 AppKit.NSAccessibilityPriorityKey: AppKit.NSAccessibilityPriorityHigh})


def log_path():
	"""Where the app writes what went wrong, for a bug report"""
	if WINDOWS:
		base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "RadioFoundry"
	elif MAC:
		base = Path.home() / "Library" / "Logs" / "RadioFoundry"
	else:
		base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "radiofoundry"
	return base / "voice-builder.log"


def log(text, exc=None):
	"""Append a dated entry, with the traceback when there is one. Never raises: logging must not hide the error"""
	import datetime
	try:
		path = log_path()
		path.parent.mkdir(parents=True, exist_ok=True)
		with path.open("a", encoding="utf-8") as f:
			f.write(f"--- {datetime.datetime.now().isoformat(timespec='seconds')} {sys.platform} "
				f"Python {sys.version.split()[0]}\n{text}\n")
			if exc is not None:
				f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
	except OSError:
		pass
