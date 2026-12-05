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


if __name__ == "__main__":
    unittest.main()
