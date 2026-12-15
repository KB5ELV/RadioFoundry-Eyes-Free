# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""SAPI 5 for voicepack.py. Keep the COM objects on the thread that speaks."""
import locale
import sys
from typing import NamedTuple

import numpy as np

SAFT22kHz16BitMono = 22
SVSFIsNotXML = 16


class Voice(NamedTuple):
	name: str
	id: str
	language: str


def _dispatch(name):
	if sys.platform != "win32":
		raise RuntimeError("SAPI requires Windows.")
	try:
		from win32com.client import Dispatch
	except ImportError as e:
		raise RuntimeError("Install the Windows speech support with python -m pip install pywin32.") from e
	return Dispatch(name)


def _tokens(speaker):
	from pywintypes import com_error

	tokens = speaker.GetVoices()
	for i in range(tokens.Count):
		token = tokens.Item(i)
		try:
			lcid = int(token.GetAttribute("Language").split(";")[0], 16)
			language = locale.windows_locale.get(lcid, "").replace("_", "-")
		except (ValueError, AttributeError, com_error):
			language = ""
		yield Voice(token.GetDescription(), token.Id, language), token


def voices():
	"""Plain values only. A worker reopens the selected token by ID, even for duplicate names."""
	return [v for v, _ in _tokens(_dispatch("SAPI.SpVoice"))]


class Synthesizer:
	def __init__(self, rate):
		self.speaker = _dispatch("SAPI.SpVoice")
		self.tokens = list(_tokens(self.speaker))
		if not self.tokens:
			raise RuntimeError("Install a SAPI 5 voice for this version of Windows and try again.")
		self.rate = rate
		self.selected = object()

	def say(self, text, voice):
		from pywintypes import com_error

		try:
			return self._render(text, voice)
		except com_error as e:
			raise RuntimeError(f"Windows could not speak {text!r} with the selected voice. {e}") from e

	def _render(self, text, voice):
		if voice != self.selected:
			name = (voice or self.speaker.Voice.Id).casefold()
			matches = [t for v, t in self.tokens if name in (v.name.casefold(), v.id.casefold())]
			if len(matches) != 1:
				raise RuntimeError(f"Choose a unique Windows voice name or ID from sapi-voices. Received {voice!r}.")
			self.speaker.Voice = matches[0]
			self.speaker.Rate = self.rate
			self.selected = voice
		# A separate stream per prompt keeps the previous audio out of a short or silent entry.
		stream = _dispatch("SAPI.SpMemoryStream")
		stream.Format.Type = SAFT22kHz16BitMono
		self.speaker.AllowAudioOutputFormatChangesOnNextSet = False
		self.speaker.AudioOutputStream = stream
		self.speaker.Speak(text, SVSFIsNotXML)
		pcm = np.frombuffer(stream.GetData(), "<i2")
		return (pcm.astype(np.float64) / 32768, 22050) if len(pcm) else None
