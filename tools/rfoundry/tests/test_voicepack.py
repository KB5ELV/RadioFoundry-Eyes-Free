#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""A voice pack tools/voicepack.py writes is one `rfoundry voice write` takes, and a damaged one is refused before
anything is written (docs/spec/voice-prompts.md 3.2)."""
import os
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "rfoundry"))
import voicepack
from rfoundry import cli

ROOM = 0x200000


def pack(entries):
    """A pack from [(hashes, frame bytes)], as voicepack.py build writes it."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "p.rfvp")
        voicepack.write_pack(path, "en", entries, phonetic=False)
        with open(path, "rb") as f:
            return f.read()


class VoicePackTest(unittest.TestCase):
    def setUp(self):
        self.good = pack([([voicepack.fnv1a("settings")], bytes(11 * 3)),
                  ([voicepack.fnv1a("a zone"), voicepack.fnv1a("zone")], bytes(range(11)) * 2)])

    def test_a_written_pack_is_taken(self):
        self.assertEqual(cli.voice_pack_problems(self.good, ROOM), [])
        self.assertEqual(self.good[:4], b"RFVP")
        self.assertEqual(struct.unpack_from("<HH", self.good, 4), (1, 3))	# version 1, three keys

    def test_the_index_is_sorted_and_shares_frames(self):
        words = [struct.unpack_from("<II", self.good, 24 + 8 * i) for i in range(3)]
        self.assertEqual([h for h, _ in words], sorted(h for h, _ in words))
        zone = {h: w for h, w in words}
        self.assertEqual(zone[voicepack.fnv1a("a zone")], zone[voicepack.fnv1a("zone")])	# one recording, two keys

    def test_not_a_pack(self):
        self.assertIn("not a voice pack", cli.voice_pack_problems(b"hello world" * 4, ROOM)[0])

    def test_another_version(self):
        bad = self.good[:4] + struct.pack("<H", 2) + self.good[6:]
        self.assertIn("format version 2", cli.voice_pack_problems(bad, ROOM)[0])

    def test_language_tag_is_ascii_and_zero_padded(self):
        for tag in (b"", b"\xff", b"en\0GB", b"../foo"):
            bad = self.good[:8] + tag.ljust(8, b"\0") + self.good[16:]
            self.assertIn("language tag", cli.voice_pack_problems(bad, ROOM)[0])

    def test_damaged(self):
        bad = bytearray(self.good)
        bad[-1] ^= 0xFF
        self.assertTrue(any("CRC" in p for p in cli.voice_pack_problems(bytes(bad), ROOM)))

    def test_cut_short(self):
        self.assertTrue(cli.voice_pack_problems(self.good[:-11], ROOM))

    def test_an_entry_past_the_frames(self):
        body = bytearray(self.good[24:])
        struct.pack_into("<I", body, 4, (1 << 20) | 99)	# the first entry: 1 frame at frame 99
        bad = self.good[:20] + struct.pack("<I", zlib.crc32(bytes(body))) + bytes(body)
        self.assertTrue(any("past the frames" in p for p in cli.voice_pack_problems(bad, ROOM)))

    def test_too_big_for_the_row(self):
        self.assertTrue(any("holds" in p for p in cli.voice_pack_problems(self.good, len(self.good) - 1)))

    def test_empty_unsorted_or_ambiguous_index(self):
        for entries, reason in (([], "no keys"), ([([1], b"")], "no frames"),
                                ([([1, 1], bytes(11))], "unique")):
            with self.subTest(reason=reason):
                self.assertIn(reason, cli.voice_pack_problems(pack(entries), ROOM)[0])
        body = self.good[32:40] + self.good[24:32] + self.good[40:]
        swapped = self.good[:20] + struct.pack("<I", zlib.crc32(body)) + body
        self.assertIn("ascending", cli.voice_pack_problems(swapped, ROOM)[0])

    def test_the_radio_stops_its_crc_at_the_last_indexed_frame(self):
        for extra in (b"x", bytes(11)):
            body = self.good[24:] + extra
            over = self.good[:20] + struct.pack("<I", zlib.crc32(body)) + body
            self.assertIn("last frame", cli.voice_pack_problems(over, ROOM)[0])


class EngineTest(unittest.TestCase):
    """The RHVoice engine runs RHVoice-test with the voice and the output, the text on stdin (a stand-in here)"""

    def test_rhvoice(self):
        import types
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "RHVoice-test")
            log = os.path.join(d, "log")
            with open(exe, "w") as f:
                f.write("#!%s\nimport sys, wave\na = sys.argv\nopen(%r, 'w').write(a[a.index('-p') + 1] + ':' + "
                        "sys.stdin.read())\nw = wave.open(a[a.index('-o') + 1], 'wb')\nw.setnchannels(1)\n"
                        "w.setsampwidth(2)\nw.setframerate(16000)\nw.writeframes(b'\\x00\\x10' * 1600)\nw.close()\n"
                        % (sys.executable, log))
            os.chmod(exe, 0o755)
            # Windows has no executable shebang scripts. Run the stand-in with this Python on every host.
            run = voicepack.subprocess.run
            with patch.object(voicepack.shutil, "which", return_value=exe), \
                    patch.object(voicepack.subprocess, "run", side_effect=lambda cmd, **kw: run(
                        [sys.executable] + cmd, **kw)):
                args = types.SimpleNamespace(engine="rhvoice", tts=None, speed=1.0)
                x, rate = voicepack.Engine(args, "en").say("Power high", "alan")
            with open(log) as f:
                self.assertEqual(f.read(), "alan:Power high")
            self.assertEqual((len(x), rate), (1600, 16000))


class FunctionHooksTest(unittest.TestCase):
    """The web page's seams: a Python function speaks (Engine's speak) and another vocoder encodes (use_vocoder),
    and build_pack starts no program for either"""

    def test_a_pack_from_functions(self):
        import types
        import numpy as np
        said, pcm_in = [], []

        def speak(text, voice):
            said.append((text, voice))
            t = np.arange(16000 // 4)  # 250 ms of tone at 16 kHz
            return 0.5 * np.sin(2 * np.pi * 300 * t / 16000), 16000

        def enc(pcm):
            pcm_in.append(len(pcm))
            return bytes(len(pcm) // 320 * voicepack.FRAME_BYTES)  # one frame per 20 ms of 8 kHz 16-bit speech

        def dec(frames):
            return bytes(len(frames) // voicepack.FRAME_BYTES * 320)

        old = list(voicepack.VOCODER)
        voicepack.use_vocoder(enc, dec)
        try:
            entries = [(["power high"], "Power high", None), (["a"], "A", None)]
            args = types.SimpleNamespace(engine="rhvoice", tts=None, speed=1.0)
            with tempfile.TemporaryDirectory() as d, \
                    patch.object(voicepack.subprocess, "run", side_effect=AssertionError("started a program")):
                out = os.path.join(d, "voice-en.rfvp")
                size, nkeys, count, *_ = voicepack.build_pack(out, entries, voicepack.Engine(args, "en", speak),
                                                              "alan", strict=True)
                with open(out, "rb") as f:
                    self.assertEqual(f.read(4), b"RFVP")
        finally:
            voicepack.use_vocoder(*old)
        self.assertEqual((nkeys, count), (2, 2))
        self.assertEqual(said, [("Power high", "alan"), ("eh", "alan")])  # the English letter A's rule still applies
        self.assertTrue(all(n % 2 == 0 and n > 0 for n in pcm_in))
        self.assertEqual(voicepack.VOCODER, old)

    def test_no_speech_from_the_function(self):
        import types
        args = types.SimpleNamespace(engine="rhvoice", tts=None, speed=1.0)
        self.assertIsNone(voicepack.Engine(args, "en", lambda text, voice: None).say("Power high", ""))


class TrimTest(unittest.TestCase):
    """--lead and --tail: the quiet kept before and after an entry's speech"""

    def test_pads(self):
        import numpy as np
        rate = voicepack.RATE
        x = np.zeros(rate)  # 1 s: quiet, 200 ms of tone, quiet
        t = np.arange(rate // 5)
        x[rate // 2:rate // 2 + rate // 5] = 0.5 * np.sin(2 * np.pi * 440 * t / rate)
        old = voicepack.PAD_LEAD, voicepack.PAD_TAIL
        try:
            for lead, tail in ((0.080, 0.150), (0.030, 0.060)):
                voicepack.PAD_LEAD, voicepack.PAD_TAIL = lead, tail
                y = voicepack.trim_and_level(x)
                self.assertAlmostEqual(len(y) / rate, 0.2 + lead + tail, delta=0.011)
        finally:
            voicepack.PAD_LEAD, voicepack.PAD_TAIL = old


class WordsTest(unittest.TestCase):
    """--words: its entries win over a menu string's with the same key (a translation for a language the screen
    doesn't have)"""

    def test_words_win(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "words.txt")
            with open(w, "w", encoding="utf-8") as f:
                f.write("# Macedonian\nSettings | Поставки\n100 | сто\nSkopje\n")
            entries = voicepack.collect("en", w)
            spoken = {k: s for keys, s, _ in entries for k in keys}
            self.assertEqual(spoken["settings"], "Поставки")
            self.assertEqual(spoken["100"], "сто")
            self.assertEqual(spoken["skopje"], "Skopje")
            self.assertEqual(sum(1 for keys, _, _ in entries if "settings" in keys), 1)

    def test_words_need_no_line_in_a_mapping(self):
        with tempfile.TemporaryDirectory() as d:
            w = os.path.join(d, "words.txt")
            with open(w, "w", encoding="utf-8") as f:
                f.write("Skopje | Скопје\nSettings | Подесувања\n")
            entries = voicepack.pack_entries("mk", w, os.path.join(ROOT, "tools", "voice", "translate", "mk.tsv"))
            spoken = {k: s for keys, s, _ in entries for k in keys}
            self.assertEqual((spoken["skopje"], spoken["settings"]), ("Скопје", "Подесувања"))


class IconTest(unittest.TestCase):
    """The radio looks a text up without its icons, so its entry has that key too"""

    def test_a_banner_with_an_icon_is_found(self):
        for lang, mapping in (("en", None), ("pl", os.path.join(ROOT, "tools", "voice", "translate", "pl.tsv"))):
            label = {k: label for keys, _, label in voicepack.pack_entries(lang, mapping=mapping) for k in keys}
            self.assertEqual(label["zone from"], "\u2913 Zone from")
            self.assertEqual(label["share zone to"], "\u2912 Share zone to...")
            self.assertNotIn("\u2191", label.get("in", ""))	# the vocabulary's word, not "\u2191 in"


class AccentTest(unittest.TestCase):
    """A key is hashed over the bytes the screen holds: a Latin-1 letter is one byte (docs/spec/voice-prompts.md 3.1)"""

    def test_a_text_is_found_by_the_bytes_the_radio_shows(self):
        # tests/host/voiceTextTest.c has the same key for "Krak\\xF3w"
        self.assertEqual(voicepack.fnv1a("kraków"), 0x25a8aa7a)
        self.assertEqual(voicepack.screen_bytes("ó中"), b"\xf3\xe4\xb8\xad")
        self.assertEqual(voicepack.lookup(pack([([voicepack.fnv1a("kraków")], bytes(11))]), "Kraków"), bytes(11))


class TranslateTest(unittest.TestCase):
    """--translate: the screen's keys, each spoken from the mapping; a line the screen has no entry for is an entry of
    its own; a screen text with no line is reported; comment lines are skipped but a radio text starting "#" is kept"""

    def mapping(self, text):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.tsv")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return voicepack.read_mapping(path)

    def test_mapping(self):
        tr = self.mapping("# SPDX-License-Identifier: MIT\n# a comment\n\nSettings\tПоставки\n"
                          "# newest  Back\tТараба најнови, назад\n100\tсто\n")
        self.assertEqual(tr, {"Settings": "Поставки", "# newest  Back": "Тараба најнови, назад", "100": "сто"})

    def test_translate(self):
        screen = [(["settings"], "Settings", "Settings"), (["zone", "a zone"], "Zone", "Zone"),
                  (["power"], "Power", "Power")]
        out, missing = voicepack.translate(screen, {"Settings": "Поставки", "Zone": "Зона", "100": "сто"})
        self.assertEqual(missing, ["Power"])
        spoken = {k: s for keys, s, _ in out for k in keys}
        self.assertEqual(spoken, {"settings": "Поставки", "zone": "Зона", "a zone": "Зона", "100": "сто"})

    def test_the_shipped_mappings_cover_the_screen(self):
        d = os.path.join(ROOT, "tools", "voice", "translate")
        for name in sorted(os.listdir(d)):
            if name.endswith(".tsv"):
                with self.subTest(name):
                    _, missing = voicepack.translate(voicepack.collect("en"),
                                                     voicepack.read_mapping(os.path.join(d, name)))
                    self.assertEqual(missing, [], "add a line for each to " + name)

    def test_no_shipped_mapping_speaks_a_lone_consonant(self):
        """A voice reads a consonant alone as the letter's name: "zet" for the Polish "z" (of)"""
        d = os.path.join(ROOT, "tools", "voice", "translate")
        for name in sorted(os.listdir(d)):
            if name.endswith(".tsv"):
                with self.subTest(name):
                    tr = voicepack.read_mapping(os.path.join(d, name))
                    lone = {k: s for k, s in tr.items()
                            if len(s.strip(" .,:;…")) == 1 and s.strip(" .,:;…").lower() not in "aeiouаеиоу"}
                    self.assertEqual(lone, {}, "write the word's longer form (ze, we) in " + name)

    def test_letter_a_is_english_only(self):
        import types
        with patch.object(voicepack, "strip_markup", side_effect=StopIteration) as strip:
            for lang in ("hr", "en"):
                with self.assertRaises(StopIteration):
                    voicepack.Engine(types.SimpleNamespace(engine="cmd"), lang).say("A: VFO", None)
        self.assertEqual([c.args[0] for c in strip.call_args_list], ["A: VFO", "eh: VFO"])


class AuditionLettersTest(unittest.TestCase):
    """audition --letters: the 26 letters as the English pack says them, in order, each its capital but Z, which is "zed"""

    def test_letters(self):
        got = voicepack.audition_letters("en")
        self.assertEqual(len(got), 26)
        self.assertEqual((got[0], got[7], got[25]), ("A", "H", "zed"))


if __name__ == "__main__":
    unittest.main()
