# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Stock TYT codeplug -> RadioFoundry image (rfoundry/codeplug_stock.py): the synthetic UV380 stock codeplug the site's
tests build (site/tests/stockfix.mjs) converts to the same image the codeplug editor's converter makes.

    python3 -m unittest discover -s tools/rfoundry/tests -v        (tools/ci.sh runs this)
"""
import hashlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from rfoundry import codeplug_stock as cs  # noqa: E402

# The hash of the image the editor's stock_tyt.js + model.js make from the same fixture (site/tests/stockfix.mjs):
# a byte-for-byte cross-check of the Python port, recorded rather than run (Node is not a test dependency).
JS_SHA256 = "ca2fec71cd6f4da2a8c42f6a990d98d2a3df9bafb6efa31534b7bc75fe69901d"


def fixture():
    L = cs.STOCK["tyt-uv380"]
    b = bytearray(b"\xFF" * L["size"])

    def text(off, chars, t):
        b[off:off + 2 * chars] = b"\x00" * (2 * chars)
        for i, ch in enumerate(t[:chars]):
            b[off + 2 * i] = ord(ch) & 0xFF
            b[off + 2 * i + 1] = ord(ch) >> 8

    for i in range(L["nChannels"]):		# the stock software's unused records
        a = L["channels"] + i * 64
        b[a:a + 0x0F] = b"\x00" * 0x0F
        b[a] = 0x43
        b[a + 0x20:a + 0x40] = b"\x00" * 0x20
    for i in range(L["nContacts"]):
        a = L["contacts"] + i * 36
        b[a:a + 4] = bytes([0xFF, 0xFF, 0xFF, 0xC0])
        b[a + 4:a + 36] = b"\x00" * 32
    b[L["lists"]:L["lists"] + L["nLists"] * 96] = b"\x00" * (L["nLists"] * 96)
    b[L["zones"]:L["zones"] + L["nZones"] * 64] = b"\x00" * (L["nZones"] * 64)
    b[L["zoneExt"]:L["zoneExt"] + L["nZones"] * 224] = b"\x00" * (L["nZones"] * 224)
    text(0x20B0, 16, "Q0TST Radio")
    b[0x2084:0x2087] = bytes([9990123 & 0xFF, (9990123 >> 8) & 0xFF, (9990123 >> 16) & 0xFF])
    text(0x2040, 10, "Hello")
    text(0x2054, 10, "World")

    def contact(n, name, id_, kind):
        a = L["contacts"] + (n - 1) * 36
        b[a:a + 4] = bytes([id_ & 0xFF, (id_ >> 8) & 0xFF, (id_ >> 16) & 0xFF,
                            0xC0 | {"group": 1, "private": 2, "all": 3}[kind]])
        text(a + 4, 16, name)

    contact(1, "TG 91", 91, "group")
    contact(2, "Echo", 9990, "private")
    contact(3, "All", 0xFFFFFF, "all")
    contact(5, "TG 3100", 3100, "group")

    def lst(n, name, members):
        a = L["lists"] + (n - 1) * 96
        text(a, 16, name)
        for i, x in enumerate(members):
            b[a + 0x20 + 2 * i] = x & 0xFF
            b[a + 0x21 + 2 * i] = x >> 8

    lst(1, "Local", [1, 5])
    lst(3, "Echo list", [2, 4])

    def channel(n, name, mode, rx, tx=None, wide=False, cc=0, ts=1, contact_=0, list_=0, high=False,
                tot=0, rx_only=False, vox=False, scan=0, rx_tone="", tx_tone=""):
        a = L["channels"] + (n - 1) * 64
        r = bytearray(64)
        r[0] = (2 if mode == "dmr" else 1) | (0x08 if wide else 0) | 0x60
        r[1] = (cc << 4) | ((2 if ts == 2 else 1) << 2) | (0x02 if rx_only else 0)
        r[4] = (0x20 if high else 0) | (0x10 if vox else 0) | 0x04
        r[6:8] = bytes([contact_ & 0xFF, contact_ >> 8])
        r[8] = tot // 15
        r[0x0A] = scan
        r[0x0C] = list_
        r[0x0F] = 0xFF
        cs._put_freq(r, 0x10, rx)
        cs._put_freq(r, 0x14, tx if tx is not None else rx)
        cs._put_tone(r, 0x18, rx_tone)
        cs._put_tone(r, 0x1A, tx_tone)
        text_r = bytearray(32)
        for i, ch in enumerate(name[:16]):
            text_r[2 * i] = ord(ch) & 0xFF
            text_r[2 * i + 1] = ord(ch) >> 8
        r[0x20:0x40] = text_r
        b[a:a + 64] = r

    channel(1, "Repeater", "dmr", 439562500, 431962500, cc=7, ts=2, contact_=1, list_=1, high=True, tot=60)
    channel(2, "Simplex", "fm", 446006250, wide=True, rx_tone="67.0", tx_tone="D754I", vox=True, tot=0)
    channel(4, "Listen", "dmr", 145000000, rx_only=True, cc=1, contact_=3, list_=3, scan=1)

    def zone(n, name, a_list, b_list=()):
        a = L["zones"] + (n - 1) * 64
        x = L["zoneExt"] + (n - 1) * 224
        text(a, 16, name)
        for i, c in enumerate(a_list[:16]):
            b[a + 0x20 + 2 * i] = c & 0xFF
            b[a + 0x21 + 2 * i] = c >> 8
        for i, c in enumerate(a_list[16:]):
            b[x + 2 * i] = c & 0xFF
            b[x + 2 * i + 1] = c >> 8
        for i, c in enumerate(b_list):
            b[x + 0x60 + 2 * i] = c & 0xFF
            b[x + 0x61 + 2 * i] = c >> 8

    zone(1, "Home", [[1, 2, 4][i % 3] for i in range(20)])
    zone(2, "Both", [1], [2, 4, 3])
    return b


class Convert(unittest.TestCase):
    def test_detects_the_uv380_layout(self):
        self.assertEqual(cs.detect(fixture()), "tyt-uv380")

    def test_image_matches_the_editors_converter(self):
        b = fixture()
        img, counts, notes = cs.convert(b, "tyt-uv380")
        self.assertEqual(counts, {"channels": 3, "contacts": 4, "rxLists": 2, "zones": 3})
        self.assertEqual(notes, {"tot_off": 2, "scan_lists": 1, "shortened": 1})
        self.assertEqual(hashlib.sha256(bytes(img)).hexdigest(), JS_SHA256)

    def test_overlay_keeps_the_radios_vfo_and_settings(self):
        conv, _, _ = cs.convert(fixture(), "tyt-uv380")
        cur = bytearray(bytes([0x11]) * cs.SPAN)
        cur[cs.VFO[0]:cs.VFO[0] + cs.CH_SIZE] = bytes([0x22]) * cs.CH_SIZE
        cur[0xE000:0xF000] = bytes([0x33]) * 0x1000
        cur[0x604B:0x6060] = bytes([0x44]) * 0x15
        out = cs.overlay(cur, conv)
        self.assertEqual(out[cs.VFO[0]:cs.VFO[0] + cs.CH_SIZE], bytes([0x22]) * cs.CH_SIZE)
        self.assertEqual(out[0xE000:0xF000], bytes([0x33]) * 0x1000)
        self.assertEqual(out[0x604B:0x6060], bytes([0x44]) * 0x15)
        addr = cs._channel_addr(1)
        self.assertEqual(out[addr:addr + cs.CH_SIZE], conv[addr:addr + cs.CH_SIZE])

    def test_migrate_by_content(self):
        b = fixture()
        self.assertIsNotNone(cs.migrate(b, "dm1701"))
        self.assertIsNone(cs.migrate(b"\xFF" * 0x40000, "dm1701"))


if __name__ == "__main__":
    unittest.main()
