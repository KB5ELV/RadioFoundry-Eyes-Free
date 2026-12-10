# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Backup bundles (rfoundry/backup.py): the rfoundry-backup/1 zip, its README, the folder and legacy forms, and the
SHA-256 check every restore reads before it writes.

    python3 -m unittest discover -s tools/rfoundry/tests -v        (tools/ci.sh runs this)
"""
import io
import os
import sys
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from rfoundry import backup  # noqa: E402

META = {"radio": {"board": "dm1701", "name": "Baofeng DM-1701", "model": "DM-1701", "uid": "0123456789abcdef",
                  "version": "v26.12.23-bi4aoq"},
        "firmware_now": {"kind": "rfoundry", "git": "00c6c2a9", "codec": "keep"}}


def parts():
    return [
        {"file": "internal-flash.bin", "what": "internal-flash", "addr": 0x0800C000, "data": b"\x01" * 64,
         "complete": True},
        {"file": "security-registers.bin", "what": "security-registers", "addr": 0x1000, "data": b"\x02" * 768,
         "complete": False},
    ]


class Bundle(unittest.TestCase):
    def test_round_trip(self):
        blob = backup.make_bundle(META, parts(), site={"git": "abc123", "url": "https://example.org"})
        doc, got = backup.open_bundle(blob)
        self.assertEqual(doc["format"], backup.FORMAT)
        self.assertEqual(doc["radio"]["board"], "dm1701")
        self.assertEqual(doc["tool"], {"site": "abc123", "url": "https://example.org"})
        self.assertEqual([p["file"] for p in doc["parts"]], ["internal-flash.bin", "security-registers.bin"])
        self.assertEqual(got["internal-flash.bin"], b"\x01" * 64)
        self.assertFalse(doc["parts"][1]["complete"])
        self.assertEqual(doc["parts"][0]["addr"], "0x800C000")

    def test_readme_names_the_parts_and_the_radio(self):
        blob = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            text = z.read("README.txt").decode()
        self.assertIn("Baofeng DM-1701", text)
        self.assertIn("internal-flash.bin: internal-flash at 0x800C000, 64 bytes", text)
        self.assertIn("(incomplete read)", text)
        self.assertIn("Do not share it", text)

    def test_nested_folder_and_legacy_id(self):
        # a bundle unpacked by macOS and zipped again: one folder, __MACOSX beside it
        inner = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(inner)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, data in files.items():
                z.writestr("DM-1701_Backup/" + n, data)
            z.writestr("__MACOSX/._backup.json", b"x")
        doc, got = backup.open_bundle(buf.getvalue())
        self.assertEqual(got["internal-flash.bin"], b"\x01" * 64)

        doc["format"] = backup.LEGACY_FORMAT
        legacy = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(legacy)) as z:
            doc0 = __import__("json").loads(z.read("backup.json"))
        self.assertEqual(doc0["format"], backup.FORMAT)	# the writer always makes the current id

    def test_tampered_part_is_refused(self):
        blob = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        files["internal-flash.bin"] = b"\x03" * 64
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, data in files.items():
                z.writestr(n, data)
        with self.assertRaises(backup.BackupError) as e:
            backup.open_bundle(buf.getvalue())
        self.assertIn("changed since the backup was written", str(e.exception))

    def test_not_a_backup(self):
        with self.assertRaises(backup.BackupError):
            backup.open_bundle(b"not a zip")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("readme.txt", b"hello")
        with self.assertRaises(backup.BackupError) as e:
            backup.open_bundle(buf.getvalue())
        self.assertIn("no single backup.json", str(e.exception))

    def test_name(self):
        import datetime
        when = datetime.datetime(2026, 12, 10)
        self.assertEqual(backup.bundle_name(META, when), "DM1701_Backup_2026-12-10.zip")
        self.assertEqual(backup.bundle_name(META, when).count("_"), 2)

    def test_describe(self):
        self.assertIn("RadioFoundry 00c6c2a9", backup.describe_firmware({"kind": "rfoundry", "git": "00c6c2a9"}))
        self.assertIn("stock", backup.describe_firmware({"kind": "stock", "version": "V02.06"}))
        self.assertEqual(backup.describe_firmware(None), "unknown")


if __name__ == "__main__":
    unittest.main()


class FakeLoader:
    """A stubtool stand-in: writes the file each read option names, filled with a byte, sized by its range (or 768 for
    the security registers). Records the argv for the test."""

    def __init__(self):
        self.argv = []

    def main(self, argv, raise_errors=False):
        self.argv = list(argv)
        i = 0
        while i < len(argv):
            a = argv[i]
            if a in ("--progmem", "--q128", "--nand", "--secreg"):
                path = argv[i + 1]
                if a == "--secreg":
                    n = 768
                else:
                    lo, hi = argv[i + 3].split(":")
                    n = int(hi) - int(lo)
                with open(path, "wb") as f:
                    f.write(bytes([0x5A]) * n)
            i += 1
        return 0


class BackupCommand(unittest.TestCase):
    """cmd_backup: the plan per board and what, and a bundle made from a loader's files."""

    def setUp(self):
        sys.path.insert(0, os.path.dirname(HERE))
        from rfoundry import cli, serialflash
        self.cli, self.serialflash = cli, serialflash

    def test_plans(self):
        from rfoundry import boards
        f4 = {p["what"]: p for p in self.cli._backup_parts(boards.get("dm1701"), "everything")}
        self.assertEqual(sorted(f4), ["internal-flash", "security-registers", "spi-flash"])
        self.assertEqual(f4["internal-flash"]["lo"], 0xC000)
        self.assertEqual(f4["internal-flash"]["hi"], 0x100000)
        self.assertEqual(f4["spi-flash"]["hi"], 0x1000000)
        c7 = {p["what"]: p for p in self.cli._backup_parts(boards.get("dm32"), "everything")}
        self.assertEqual(sorted(c7), ["c7000-data", "c7000-progmem"])
        self.assertEqual(c7["c7000-progmem"]["hi"], 0x100000)

    def test_backup_makes_a_bundle(self):
        import argparse
        import tempfile
        from unittest import mock
        from rfoundry import boards
        fake = FakeLoader()
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(board=None, no_probe=False, port=None, what="everything", dry_run=False,
                                      out=tmp, stock_installed=None, wait=120)
            probe = {"board": "DM-1701", "git": "abc12345", "codec": "present", "features": "FM,STUB_ENTRY",
                     "uid": "0123456789abcdef"}
            with mock.patch.object(self.cli, "get_probe", return_value=probe), \
                    mock.patch.object(self.serialflash, "tool", return_value=fake):
                rc = self.cli.cmd_backup(args)
            self.assertEqual(rc, 0)
            self.assertEqual(fake.argv[:3], ["--rfoundry-enter", "--board", "dm1701"])
            files = os.listdir(tmp)
            self.assertEqual(len(files), 1)
            self.assertTrue(files[0].startswith("DM1701_Backup_"))
            blob = open(os.path.join(tmp, files[0]), "rb").read()
            doc, parts = backup.open_bundle(blob)
            self.assertEqual(doc["radio"]["board"], "dm1701")
            self.assertEqual(doc["radio"]["uid"], "0123456789abcdef")
            self.assertEqual(len(parts["internal-flash.bin"]), 0x100000 - 0xC000)
            self.assertEqual(len(parts["spi-flash.bin"]), 0x1000000)
            self.assertEqual(len(parts["security-registers.bin"]), 768)
            self.assertEqual(doc["firmware_now"]["git"], "abc12345")

    def test_c7_backup_needs_a_port(self):
        import argparse
        from rfoundry import boards
        args = argparse.Namespace(board="dm32", no_probe=True, port=None, what="everything", dry_run=False,
                                  out=None, stock_installed=None, wait=120)
        with self.assertRaises(self.cli.UsageError):
            self.cli.cmd_backup(args)


class RestoreCommand(unittest.TestCase):
    """cmd_restore's plan: the internal flash of an STM32 backup, the program memory of an HR_C7000 one."""

    def setUp(self):
        sys.path.insert(0, os.path.dirname(HERE))
        from rfoundry import boards, cli
        self.boards, self.cli = boards, cli

    def bundle(self, board_id, part, what, addr, size):
        import tempfile
        f = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
        f.write(backup.make_bundle({"radio": {"board": board_id},
                                    "firmware_now": {"kind": "rfoundry", "git": "x"}},
                                   [{"file": part, "what": what, "addr": addr, "data": b"\xAA" * size, "complete": True}]))
        f.close()
        return f.name

    def args(self, path, **kw):
        import argparse
        d = dict(file=path, board=None, no_probe=True, port=None, dry_run=True, yes=False, wait=1, key=None,
                 stock=None, key_path=None)
        d.update(kw)
        return argparse.Namespace(**d)

    def test_internal_plan(self):
        b = self.boards.get("dm1701")
        path = self.bundle("dm1701", "internal-flash.bin", "internal-flash", b.app_base, b.flash_end - b.app_base)
        try:
            self.assertEqual(self.cli.cmd_restore(self.args(path)), 0)
        finally:
            os.unlink(path)

    def test_c7_plan(self):
        path = self.bundle("dm32", "program-memory.bin", "c7000-progmem", 0x03000000, 0x100000)
        try:
            self.assertEqual(self.cli.cmd_restore(self.args(path)), 0)
        finally:
            os.unlink(path)

    def test_restore_plan_reaches_the_codec_but_never_the_bootloader(self):
        from rfoundry import plan
        b = self.boards.get("dm1701")
        p = plan.make_plan(b, [(b.app_base, bytes([0xAA]) * (b.flash_end - b.app_base))], plan.RESTORE)
        self.assertEqual([s.index for s in p.erase], [3, 4, 5, 6, 7, 8, 9, 10, 11])
        with self.assertRaises(plan.PlanError):
            plan.make_plan(b, [(b.rom_base, bytes([0xAA]) * 0x2000)], plan.RESTORE)

    def test_board_mismatch(self):
        path = self.bundle("dm1701", "internal-flash.bin", "internal-flash", 0x0800C000, 0xF4000)
        try:
            with self.assertRaises(self.cli.UsageError):
                self.cli.cmd_restore(self.args(path, board="dm32"))
        finally:
            os.unlink(path)
