# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Backup bundles (rfoundry/backup.py), and the backup and restore commands' plans: the rfoundry-backup/1 zip, its
README, the folder and legacy forms, the SHA-256 check every restore reads before it writes, the parts each board's
loader reads, and the RESTORE plan (protected sectors and the bootloader are never written).

    python3 -m unittest discover -s tools/rfoundry/tests -v        (tools/ci.sh runs this)
"""
import io
import os
import sys
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from rfoundry import backup, boards  # noqa: E402

# The boards whose loader serves each family: one with the STM32F4 stub, one with the HR_C7000 stub. Picked by
# capability, so a new radio joins the tests without an edit.
F4 = next(b for b in boards.BOARDS.values() if (b.stub or {}).get("tool") == "f4stub")
C7 = next(b for b in boards.BOARDS.values() if (b.stub or {}).get("tool") == "stubtool")
OTHER = next(b for b in boards.BOARDS.values() if b.id != F4.id)

META = {"radio": {"board": "testboard", "name": "Test Radio", "model": "TestRadio",
                  "uid": "0123456789abcdef", "version": "v1"},
        "firmware_now": {"kind": "rfoundry", "git": "abc12345", "codec": "keep"}}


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
        self.assertEqual(doc["radio"]["board"], "testboard")
        self.assertEqual(doc["tool"], {"site": "abc123", "url": "https://example.org"})
        self.assertEqual([p["file"] for p in doc["parts"]], ["internal-flash.bin", "security-registers.bin"])
        self.assertEqual(got["internal-flash.bin"], b"\x01" * 64)
        self.assertFalse(doc["parts"][1]["complete"])
        self.assertEqual(doc["parts"][0]["addr"], "0x800C000")

    def test_readme_names_the_parts_and_the_radio(self):
        blob = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            text = z.read("README.txt").decode()
        self.assertIn("Test Radio", text)
        self.assertIn("internal-flash.bin: internal-flash at 0x800C000, 64 bytes", text)
        self.assertIn("(incomplete read)", text)
        self.assertIn("Do not share it", text)

    def test_nested_folder(self):
        inner = backup.make_bundle(META, parts())
        with zipfile.ZipFile(io.BytesIO(inner)) as z:
            files = {n: z.read(n) for n in z.namelist()}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, data in files.items():
                z.writestr("TestRadio_Backup/" + n, data)
            z.writestr("__MACOSX/._backup.json", b"x")
        doc, got = backup.open_bundle(buf.getvalue())
        self.assertEqual(got["internal-flash.bin"], b"\x01" * 64)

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
        self.assertEqual(backup.bundle_name(META, when), "TestRadio_Backup_2026-12-10.zip")

    def test_describe(self):
        self.assertIn("RadioFoundry abc12345", backup.describe_firmware({"kind": "rfoundry", "git": "abc12345"}))
        self.assertIn("stock", backup.describe_firmware({"kind": "stock", "version": "V02.06"}))
        self.assertEqual(backup.describe_firmware(None), "unknown")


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
    """cmd_backup: the parts per family and what, and a bundle made from a loader's files."""

    def setUp(self):
        sys.path.insert(0, os.path.dirname(HERE))
        from rfoundry import cli, serialflash
        self.cli, self.serialflash = cli, serialflash

    def test_plans(self):
        f4 = {p["what"]: p for p in self.cli._backup_parts(boards.get(F4.id), "everything")}
        self.assertEqual(sorted(f4), ["internal-flash", "security-registers", "spi-flash"])
        self.assertEqual(f4["internal-flash"]["lo"], F4.app_base - F4.rom_base)
        self.assertEqual(f4["internal-flash"]["hi"], F4.flash_end - F4.rom_base)
        self.assertEqual(f4["spi-flash"]["hi"], F4.backup["spi_size"])
        c7 = {p["what"]: p for p in self.cli._backup_parts(boards.get(C7.id), "everything")}
        data = "c7000-data" if C7.backup["spi_size"] else "c7000-nand"
        self.assertEqual(sorted(c7), sorted(["c7000-progmem", data]))
        self.assertEqual(c7["c7000-progmem"]["hi"], C7.stub["progmem"])

    def test_backup_makes_a_bundle(self):
        import argparse
        import tempfile
        from unittest import mock
        fake = FakeLoader()
        with tempfile.TemporaryDirectory() as tmp:
            args = argparse.Namespace(board=None, no_probe=False, port=None, what="everything", dry_run=False,
                                      out=tmp, stock_installed=None, wait=120)
            probe = {"board": F4.debuglink_names[0], "git": "abc12345", "codec": "present",
                     "features": "FM,STUB_ENTRY", "uid": "0123456789abcdef"}
            with mock.patch.object(self.cli, "get_probe", return_value=probe), \
                    mock.patch.object(self.serialflash, "tool", return_value=fake):
                rc = self.cli.cmd_backup(args)
            self.assertEqual(rc, 0)
            self.assertEqual(fake.argv[:3], ["--rfoundry-enter", "--board", F4.id])
            files = os.listdir(tmp)
            self.assertEqual(len(files), 1)
            self.assertTrue(files[0].endswith(".zip"))
            blob = open(os.path.join(tmp, files[0]), "rb").read()
            doc, got = backup.open_bundle(blob)
            self.assertEqual(doc["radio"]["board"], F4.id)
            self.assertEqual(doc["radio"]["uid"], "0123456789abcdef")
            self.assertEqual(len(got["internal-flash.bin"]), F4.flash_end - F4.app_base)
            self.assertEqual(len(got["spi-flash.bin"]), F4.backup["spi_size"])
            self.assertEqual(len(got["security-registers.bin"]), 768)
            self.assertEqual(doc["firmware_now"]["git"], "abc12345")

    def test_c7_backup_needs_a_port(self):
        import argparse
        args = argparse.Namespace(board=C7.id, no_probe=True, port=None, what="everything", dry_run=False,
                                  out=None, stock_installed=None, wait=120)
        with self.assertRaises(self.cli.UsageError):
            self.cli.cmd_backup(args)


class RestoreCommand(unittest.TestCase):
    """cmd_restore's plan: the internal flash of an STM32 backup, the program memory of an HR_C7000 one."""

    def setUp(self):
        sys.path.insert(0, os.path.dirname(HERE))
        from rfoundry import cli
        self.cli = cli

    def bundle(self, board_id, part, what, addr, size):
        import tempfile
        f = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
        f.write(backup.make_bundle({"radio": {"board": board_id},
                                    "firmware_now": {"kind": "rfoundry", "git": "x"}},
                                   [{"file": part, "what": what, "addr": addr, "data": b"\xAA" * size,
                                     "complete": True}]))
        f.close()
        return f.name

    def args(self, path, **kw):
        import argparse
        d = dict(file=path, board=None, no_probe=True, port=None, dry_run=True, yes=False, wait=1, key=None,
                 stock=None)
        d.update(kw)
        return argparse.Namespace(**d)

    def test_internal_plan(self):
        path = self.bundle(F4.id, "internal-flash.bin", "internal-flash", F4.app_base, F4.flash_end - F4.app_base)
        try:
            self.assertEqual(self.cli.cmd_restore(self.args(path)), 0)
        finally:
            os.unlink(path)

    def test_c7_plan(self):
        path = self.bundle(C7.id, "program-memory.bin", "c7000-progmem", C7.rom_base, C7.stub["progmem"])
        try:
            self.assertEqual(self.cli.cmd_restore(self.args(path)), 0)
        finally:
            os.unlink(path)

    def test_restore_plan_reaches_the_codec_but_never_the_bootloader(self):
        from rfoundry import plan
        p = plan.make_plan(F4, [(F4.app_base, bytes([0xAA]) * (F4.flash_end - F4.app_base))], plan.RESTORE)
        self.assertTrue(p.erase)
        self.assertTrue(all(s.addr >= F4.app_base for s in p.erase))
        with self.assertRaises(plan.PlanError):
            plan.make_plan(F4, [(F4.rom_base, bytes([0xAA]) * 0x2000)], plan.RESTORE)

    def test_board_mismatch(self):
        path = self.bundle(F4.id, "internal-flash.bin", "internal-flash", F4.app_base, F4.flash_end - F4.app_base)
        try:
            with self.assertRaises(self.cli.UsageError):
                self.cli.cmd_restore(self.args(path, board=OTHER.id))
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
