# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The Windows builder without a desktop, synthesizer or radio."""
import io
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import voicepack as vp
from voice import builder, sapi


class SapiTest(unittest.TestCase):
    def test_sapi_gets_the_spoken_language_and_rate(self):
        args = SimpleNamespace(engine="sapi", sapi_rate=3)
        with patch.object(sapi, "Synthesizer") as factory:
            engine = vp.Engine(args, "pl")
            for text in ("A", "[Kanał](/kana/)"):
                engine.say(text, "id2")
            factory.assert_called_once_with(3)
            self.assertEqual([c.args for c in factory.return_value.say.call_args_list],
                             [("A", "id2"), ("Kanał", "id2")])
            vp.Engine(args, "en").say("A", "id1")
            factory.return_value.say.assert_called_with("eh", "id1")

    def test_select_by_id_and_keep_only_this_prompts_pcm(self):
        # Two voices can have the same localized description. Never silently pick the first one.
        voices = [(sapi.Voice("Name", "id1", "en"), 1), (sapi.Voice("Name", "id2", "pl"), 2)]
        calls = []
        speaker = SimpleNamespace(Speak=lambda text, flags: calls.append((text, flags)))
        streams = [SimpleNamespace(Format=SimpleNamespace(), GetData=lambda: b"\x00\x40\x00\xC0"),
                   SimpleNamespace(Format=SimpleNamespace(), GetData=lambda: b"")]
        with patch.object(sapi, "_tokens", return_value=voices), \
                patch.object(sapi, "_dispatch", side_effect=[speaker] + streams):
            engine = sapi.Synthesizer(-3)
            for name in ("Name", "absent"):
                with self.assertRaisesRegex(RuntimeError, "unique"):
                    engine._render("example", name)
            x, rate = engine._render("<text>", "ID2")
            self.assertEqual((rate, x.tolist()), (22050, [0.5, -0.5]))
            self.assertEqual((speaker.Voice, speaker.Rate), (2, -3))
            self.assertEqual(calls, [("<text>", sapi.SVSFIsNotXML)])
            self.assertIsNone(engine._render("silent", "id2"))
            self.assertIs(speaker.AudioOutputStream, streams[1])
            self.assertEqual(streams[1].Format.Type, sapi.SAFT22kHz16BitMono)
            self.assertFalse(speaker.AllowAudioOutputFormatChangesOnNextSet)

    @unittest.skipIf(sys.platform == "win32", "SAPI is available on Windows")
    def test_explain_missing_windows_support(self):
        with self.assertRaisesRegex(RuntimeError, "Windows"):
            sapi.voices()


class FileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "voice test.rfvp"


class EditorTest(FileTest):
    def test_round_trip_keeps_translators_notes_and_other_spellings(self):
        for lang, mapping in builder.languages().items():
            if not mapping:
                continue
            with self.subTest(lang=lang):
                prompts = builder.Prompts(lang, mapping)
                path = self.folder / mapping.name
                prompts.save(path)
                self.assertEqual(path.read_text(encoding="utf-8").splitlines(),
                                 mapping.read_text(encoding="utf-8-sig").splitlines())

    def test_custom_phrase_uses_the_firmware_key(self):
        prompts = builder.Prompts("en")
        prompts.add("ŁÓDŹ  FM ...")
        self.assertEqual(prompts.entry(-1)[0], ["ŁÓdŹ fm"])
        with self.assertRaisesRegex(ValueError, "191 bytes"):
            prompts.add("ą" * 96)

    def test_recordings_have_distinct_windows_names(self):
        prompts = builder.Prompts("en")
        prompts.add("COM1")
        names = {keys[0]: name for (keys, _, _), name in zip(prompts.entries, prompts.filenames)}
        self.assertEqual(len(set(n.casefold() for n in names.values())), len(prompts.entries))
        self.assertEqual(names["open"], "open.wav")
        self.assertNotEqual(names["open"], names["# open"])
        self.assertEqual(names["com1"], "_com1.wav")

    def test_save_and_reopen_changes_without_changing_radio_keys(self):
        prompts = builder.Prompts("pl", builder.languages()["pl"])
        indices = [i for i in prompts.find("Ustawienia") if prompts.entry(i)[2] == "Settings"]
        self.assertEqual(len(indices), 1)
        i = indices[0]
        prompts.edit(i, "Zażółć gęślą jaźń")
        self.assertIn(i, prompts.find("GĘŚLĄ"))
        self.assertTrue(prompts.changed)
        prompts.add("My repeater")
        prompts.edit(-1, "Mój przemiennik")
        with self.assertRaisesRegex(ValueError, "already"):
            prompts.add(" MY  repeater... ")
        path = self.folder / "polski.tsv"
        prompts.save(path)
        self.assertFalse(prompts.changed)
        again = builder.Prompts("pl", path)
        self.assertEqual(again.snapshot(), prompts.snapshot())
        self.assertEqual(again.entry(i), (["settings"], "Zażółć gęślą jaźń", "Settings"))
        self.assertEqual(again.entry(-1)[0], ["my repeater"])

    def test_aliases_share_pronunciation_and_undo(self):
        prompts = builder.Prompts("en")
        indices = [i for i in prompts.find("Power") if prompts.entry(i)[2] == "Power"]
        self.assertGreater(len(indices), 1)
        prompts.edit(indices[0], "Power level")
        self.assertEqual(prompts.entry(indices[-1])[1], "Power level")
        prompts.edit(indices[0], "Power")
        self.assertFalse(prompts.changed)

    def test_invalid_or_incomplete_mapping(self):
        path = self.folder / "bad.tsv"
        path.write_text("\ufeffSettings\tTest\n", encoding="utf-8")
        self.assertEqual(vp.read_mapping(path), {"Settings": "Test"})
        with self.assertRaisesRegex(SystemExit, "no translation"):
            builder.Prompts("fr", path)
        path.write_text("Settings\tABC\nSettings\tXYZ\n", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "repeated screen text"):
            builder.Prompts("fr", path)
        path.write_text("Settings\tTest\n", encoding="utf-8")
        for code in ("", "pl/", "abcdefghij", "рус"):
            with self.assertRaisesRegex(ValueError, "language code"):
                builder.Prompts(code, path)
        prompts = builder.Prompts("en")
        for text in ("   ", "Two\tfields", "Two\nlines"):
            prompts.edit(0, text)
            with self.assertRaisesRegex(ValueError, "single line"):
                prompts.save(path)
            self.assertTrue(prompts.changed)
            self.assertEqual(vp.read_mapping(path), {"Settings": "Test"})

    def test_no_silent_fallback_when_recordings_folder_is_missing(self):
        with self.assertRaisesRegex(ValueError, "recordings folder"):
            builder.Settings("en", "id", recordings=self.folder / "missing").engine()
        for settings in (builder.Settings("en", ""), builder.Settings("en", "id", rate=11),
                         builder.Settings("en", "id", tail=-1), builder.Settings("en", "id", lead=501)):
            with self.assertRaises(ValueError):
                settings.engine()

    def test_radio_preview_and_build_use_same_recording_and_vocoder(self):
        name = vp.recording_name("my repeater", 1)
        self.assertEqual(name, "my_repeater.wav")
        vp.write_wav(self.folder / name, np.sin(2 * np.pi * 440 * np.arange(1600) / 16000), 16000)
        settings = builder.Settings("pl", "id", lead=30, tail=60, recordings=self.folder)
        entry = (["my repeater", "my rpt"], "Mój przemiennik", "My repeater")
        progress = []
        with patch.object(vp.Engine, "say", side_effect=AssertionError("must use WAV")), \
                patch.object(vp, "encode", return_value=bytes(22)) as encode, \
                patch.object(vp, "decode", return_value=np.zeros(320)):
            clean = settings.preview(entry, name, radio=False)
            encode.assert_not_called()
            with wave.open(io.BytesIO(clean), "rb") as audio:
                self.assertEqual(audio.getframerate(), vp.RATE)
                self.assertAlmostEqual(audio.getnframes() / vp.RATE, 0.19, delta=0.011)
            preview = settings.preview(entry, name)
            pack = settings.build(self.path, [entry], lambda *a: progress.append(a))
            self.assertEqual(preview, pack.preview(" My  RPT... "))
            np.testing.assert_array_equal(encode.call_args_list[0].args[0], encode.call_args_list[1].args[0])
            self.assertEqual((pack.keys, pack.lang), (2, "pl"))
            self.assertEqual(progress, [(0, 1, "my repeater"), (1, 1, "")])
            with self.assertRaisesRegex(ValueError, "no recording"):
                pack.preview("absent")

    def test_failed_or_canceled_build_preserves_existing_pack(self):
        settings = builder.Settings("en", "id")
        self.path.write_bytes(b"previous")
        entries = [(["settings"], "Settings", "Settings")]
        with patch.object(vp, "prompt_clip", return_value=(None, False)):
            with self.assertRaisesRegex(ValueError, "settings"):
                settings.build(self.path, entries, None)
        with patch.object(vp, "prompt_clip", return_value=(np.ones(160), False)), \
                patch.object(vp, "encode", return_value=bytes(vp.FRAME_BYTES * (vp.MAX_FRAMES + 1))):
            with self.assertRaisesRegex(ValueError, "81.9"):
                settings.build(self.path, entries, None)
        with self.assertRaisesRegex(RuntimeError, "canceled"):
            settings.build(self.path, entries, unittest.mock.Mock(side_effect=RuntimeError("canceled")))
        self.assertEqual(self.path.read_bytes(), b"previous")
        self.assertEqual(list(self.folder.iterdir()), [self.path])


class RadioTest(FileTest):
    def setUp(self):
        super().setUp()
        vp.write_pack(self.path, "en", [([vp.fnv1a("hello")], bytes(11))], False)
        self.pack = builder.Pack(self.path)
        self.board = builder.radios()[0]

    def test_refuse_before_opening_a_port(self):
        with patch.object(builder.cli, "main", side_effect=AssertionError("no transfer")):
            for b in (None, SimpleNamespace(stub={}), SimpleNamespace(stub={"voice": [10, 20]})):
                with self.assertRaises(ValueError):
                    self.pack.transfer(b, "", "write", io.StringIO())
            with self.assertRaisesRegex(ValueError, "serial port"):
                self.pack.transfer(self.board, "--check", "write", io.StringIO())
            with self.assertRaisesRegex(ValueError, "CRC"):
                builder.Pack(self.path, self.pack.data[:-1] + b"X")

    def test_dry_run_calls_real_cli_without_hardware(self):
        log = io.StringIO()
        with patch.object(builder.cli.debuglink, "probe", side_effect=AssertionError("no probe")), \
                patch.object(builder.cli.serialflash.tool("stubtool"), "main", side_effect=AssertionError("no radio")):
            self.pack.transfer(self.board, "", "validate", log)
        self.assertIn("dry run", log.getvalue())
        self.assertIn(self.board.id, log.getvalue())

    def test_check_all_uses_english_screen_keys_for_polish(self):
        vp.write_pack(self.path, "pl", [([vp.fnv1a("settings")], bytes(11))], False)
        args = SimpleNamespace(pack=self.path, all=True, out=self.folder, per=100, say=[], words=None,
                               translate=None, screen="en")
        with patch.object(vp, "decode", return_value=np.zeros(160)), patch("builtins.print"):
            vp.cmd_check(args)
        self.assertIn("Settings", (self.folder / "list.txt").read_text(encoding="utf-8"))

    def test_compare_and_write_use_the_reviewed_bytes_and_clean_up(self):
        self.pack.check_file()
        self.path.write_bytes(b"different")
        with self.assertRaisesRegex(ValueError, "changed or moved"):
            self.pack.check_file()
        paths = []
        lo, hi = self.board.stub["voice"]
        expected = self.pack.data.ljust(hi - lo, b"\xff")

        def radio(args):
            self.assertIn(self.board.id, args)
            self.assertIn("COM7", args)
            if "--q128" in args:
                path = Path(args[args.index("--q128") + 1])
                path.write_bytes(expected)
            else:
                path = Path(args[args.index("--write-q128") + 1])
                self.assertEqual(path.read_bytes(), expected)
            paths.append(path)
            return 0

        with patch.object(builder.cli.serialflash.tool("stubtool"), "main", side_effect=radio), \
                patch.object(builder.cli.debuglink, "probe", side_effect=AssertionError("no probe")):
            for action in ("compare", "write"):
                self.pack.transfer(self.board, "COM7", action, io.StringIO())
        self.assertEqual(len(paths), 2)
        self.assertFalse(any(p.exists() for p in paths))

    def test_propagate_failure_instead_of_claiming_success(self):
        with patch.object(builder.cli, "main", return_value=2):
            with self.assertRaisesRegex(RuntimeError, "code 2"):
                self.pack.transfer(self.board, "COM8", "write", io.StringIO())

    def test_serial_writer_and_readback_on_simulated_flash(self):
        # Run both real command parsers and the SPI writer. Start with the project's monitor simulator
        # already running and replace all serial access, including port discovery during a restart.
        stub = builder.cli.serialflash.tool("stubtool")
        import f4stub
        board = next(b for b in builder.radios() if b.stub["tool"] == "f4stub")
        lo, hi = board.stub["voice"]
        fake = f4stub.FakeF4(bytes(1024 * 1024), spi=b"\xff" * (hi + f4stub.BLOCK),
                             target=f4stub.BOARDS[board.id]["target"])
        fake.spi[lo - 1] = fake.spi[hi - 1] = fake.spi[hi] = 0
        with patch.dict(sys.modules, {"serial": SimpleNamespace()}), \
                patch.object(stub, "open_port", return_value=fake), patch.object(f4stub, "PortFollower"), \
                patch.object(f4stub, "board_from_version", return_value=board.id), \
                patch.object(f4stub.F4Radio, "rfoundry_enter", lambda r, *a, **kw: r.attach()), \
                patch.object(builder.cli.debuglink, "probe", side_effect=AssertionError("no probe")):
            self.pack.transfer(board, "COM7", "write", io.StringIO())
            self.assertEqual(fake.spi[lo:hi], self.pack.data.ljust(hi - lo, b"\xff"))
            self.assertEqual((fake.spi[lo - 1], fake.spi[hi]), (0, 0))
            self.assertEqual(fake.flash, bytes(len(fake.flash)))
            self.pack.transfer(board, "COM7", "compare", io.StringIO())
            fake.spi[lo] ^= 1
            with self.assertRaisesRegex(RuntimeError, "DIFFERS"):
                self.pack.transfer(board, "COM7", "compare", io.StringIO())
            self.assertNotEqual(fake.spi[lo], self.pack.data[0])
            self.assertEqual(fake.resets, 3)

    def test_writer_and_readback_on_simulated_cable_radio(self):
        # The same through stubtool's own radio (a loader that already runs), for each radio written over its
        # programming cable: only the voice row changes
        stub = builder.cli.serialflash.tool("stubtool")
        radios = [b for b in builder.radios() if b.stub["tool"] == "stubtool"]
        self.assertTrue(radios)
        for board in radios:
            with self.subTest(board=board.id):
                lo, hi = board.stub["voice"]
                mark = bytes(range(256)) * 16
                data = b"\xff" * (lo - len(mark)) + mark + b"\xff" * (hi - lo) + mark
                before = data + b"\xff" * (0x1000000 - len(data))
                fake = stub.FakeRadio({"progmem": bytes(range(1, 256)) * 4113 + b"\0" * 361, "q128": before})
                fake.out.clear()
                fake.running = fake.write_op = True
                fake.univ = {"run": 0x30000, "end": stub.univ_layout(stub.stub_univ_image())[1], "board": 0, "flags": 0,
                             "honor": True}
                program = fake.images["progmem"]
                resets = []
                with patch.dict(sys.modules, {"serial": SimpleNamespace()}), \
                        patch.object(stub, "open_port", return_value=fake), patch.object(stub, "settle"), \
                        patch.object(stub, "BAUD_CACHE", str(self.folder / "baud.json")), \
                        patch.object(stub.Radio, "reset_chip", lambda r: resets.append(1)), \
                        patch.object(builder.cli.serialflash, "find_cable", return_value="COM5") as cable, \
                        patch.object(builder.cli.debuglink, "probe", side_effect=AssertionError("no probe")):
                    self.pack.transfer(board, "", "write", io.StringIO())    # the port left blank: the only cable
                    cable.assert_called_once_with()
                    self.assertEqual(fake.images["q128"][lo:hi], self.pack.data.ljust(hi - lo, b"\xff"))
                    self.assertEqual(fake.images["q128"][:lo] + fake.images["q128"][hi:], before[:lo] + before[hi:])
                    self.assertEqual(fake.images["progmem"], program)
                    writes = len(fake.writes)
                    self.pack.transfer(board, "COM5", "compare", io.StringIO())
                    self.pack.transfer(board, "COM5", "write", io.StringIO())    # there already: nothing to write
                    self.assertEqual(len(fake.writes), writes)
                    q = bytearray(fake.images["q128"])
                    q[lo] ^= 1
                    fake.images["q128"] = bytes(q)
                    with self.assertRaisesRegex(RuntimeError, "DIFFERS"):
                        self.pack.transfer(board, "COM5", "compare", io.StringIO())
                self.assertEqual(len(resets), 4)


class DesktopTest(unittest.TestCase):
    """What differs by system (tools/voice/desktop.py), checked on any host"""

    def test_mac_voices_with_spaces_and_parentheses(self):
        from voice import desktop
        listing = ("Alex                en_US    # Most people recognize me by my voice.\n"
                   "Eddy (English (US)) en_US    # Hello! My name is Eddy.\n"
                   "Zoe (Enhanced)      en_US    # Hello! My name is Zoe.\n"
                   "Zosia               pl_PL    # Witaj, mam na imie Zosia.\n"
                   "no locale here\n")
        got = desktop.say_voices(listing)
        self.assertEqual([v.name for v in got], ["Alex", "Eddy (English (US))", "Zoe (Enhanced)", "Zosia"])
        self.assertEqual((got[1].id, got[3].language), ("Eddy (English (US))", "pl-PL"))

    def test_ports(self):
        from voice import desktop
        for port in ("COM3", "com12", "/dev/cu.usbmodem101", "/dev/ttyACM0"):
            self.assertTrue(desktop.port_ok(port), port)
        for port in ("COM0", "COM", "usbmodem101", "/dev/../etc/passwd", "/dev/cu usb"):
            self.assertFalse(desktop.port_ok(port), port)

    def test_the_log_keeps_the_traceback(self):
        from voice import desktop
        with tempfile.TemporaryDirectory() as d, patch.object(desktop, "log_path",
                                                              return_value=Path(d) / "sub" / "log.txt"):
            try:
                raise RuntimeError("the radio said no")
            except RuntimeError as e:
                desktop.log("Writing the pack", e)
            text = (Path(d) / "sub" / "log.txt").read_text(encoding="utf-8")
        self.assertIn("Writing the pack", text)
        self.assertIn("RuntimeError: the radio said no", text)

    def test_the_mac_engine_gets_the_rate(self):
        settings = builder.Settings("en", "Zoe (Enhanced)", rate=2, engine_name="say")
        engine = settings.engine()
        self.assertEqual(engine.args.engine, "say")
        self.assertAlmostEqual(engine.args.speed, 1.21)


if __name__ == "__main__":
    unittest.main()
