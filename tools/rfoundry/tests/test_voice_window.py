# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""Windows keyboard commands and worker completion. No audio output or radio access."""
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
DESKTOP = sys.platform == "win32" and find_spec("wx") and find_spec("pythoncom")
if DESKTOP:
    import wx
    import voice_builder as gui
    from voice import builder, sapi


@unittest.skipUnless(DESKTOP, "requires wxPython and pywin32 on Windows")
class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = wx.GetApp() or wx.App(False)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "głos.rfvp"
        voices = [sapi.Voice("One", "first", "pl-PL"), sapi.Voice("Two", "second", "en-US")]
        with patch.object(sapi, "voices", return_value=voices):
            self.frame = gui.Window()
        self.addCleanup(self.frame.Destroy)
        self.dialog = patch.object(wx, "MessageBox", return_value=wx.NO)
        self.message = self.dialog.start()
        self.addCleanup(self.dialog.stop)
        radio = patch.object(builder.cli, "main", side_effect=AssertionError("must not contact the radio"))
        self.cli = radio.start()
        self.addCleanup(radio.stop)

    def wait_for_work(self):
        end = time.monotonic() + 5
        while self.frame.busy and time.monotonic() < end:
            self.app.Yield()
            time.sleep(0.005)
        self.assertFalse(self.frame.busy)
        self.assertTrue(self.frame.book.IsEnabled())

    def select_language(self, index):
        self.frame.language.SetSelection(index)
        self.frame.change_language(None)

    def test_keyboard_can_reach_and_copy_read_only_values(self):
        f = self.frame
        for control in (f.filename, f.path, f.details, f.status):
            with self.subTest(control=control.GetName()):
                self.assertTrue(control.AcceptsFocusFromKeyboard())
                self.assertFalse(control.IsEditable())
                self.assertNotEqual(control.GetName(), "text")

    def test_distinguish_duplicate_voice_names_and_choose_the_requested_region(self):
        f = self.frame
        voices = [sapi.Voice("Same", "ID1", "en-US"), sapi.Voice("Same", "ID2", "en-US"),
                  sapi.Voice("British", "ID3", "en-GB")]
        with patch.object(sapi, "voices", return_value=voices):
            f.refresh_voices()
        self.assertEqual(len(set(f.voice.GetStrings())), 3)
        f.prompts.lang = "en-gb"
        f.select_voice()
        self.assertEqual(f.settings().voice, "ID3")

    def test_language_search_edit_and_cancel(self):
        f = self.frame
        self.assertEqual(f.settings().voice, "second")
        index = f.languages.index(("pl", builder.languages()["pl"]))
        self.select_language(index)
        self.assertEqual(f.settings().voice, "first")
        f.find.SetValue("Ustawienia")
        self.assertGreater(len(f.results), 0)
        original = f.spoken.Value
        f.spoken.SetValue("Dźwięk")
        self.assertEqual(f.prompts.entry(f.current)[1], "Dźwięk")
        self.message.return_value = wx.CANCEL
        self.select_language(0)
        self.assertEqual((f.language.Selection, f.spoken.Value), (index, "Dźwięk"))
        f.undo()
        self.assertEqual(f.spoken.Value, original)
        self.assertFalse(f.prompts.changed)
        f.find.SetValue("xyz-no-results")
        self.assertFalse(f.spoken.IsEnabled())

    def test_personal_file_survives_a_switch_and_failed_load(self):
        f = self.frame
        f.spoken.SetValue("Personal phrase")
        path = self.path.with_suffix(".tsv")
        with patch.object(f, "choose", return_value=path):
            self.assertTrue(f.save_mapping())
        personal = f.language.Selection
        self.assertNotEqual(personal, 0)
        self.select_language(0)
        self.assertNotEqual(f.spoken.Value, "Personal phrase")
        self.select_language(personal)
        self.assertEqual(f.spoken.Value, "Personal phrase")
        self.select_language(0)
        f.spoken.SetValue("Unsaved")
        path.write_text("bad", encoding="utf-8")
        self.select_language(personal)
        self.assertEqual((f.language.Selection, f.spoken.Value), (0, "Unsaved"))
        self.assertTrue(f.prompts.changed)
        self.assertIn("shown<TAB>spoken", f.status.Value)

    def load_pack(self):
        gui.vp.write_pack(self.path, "en", [([gui.vp.fnv1a("settings")], bytes(11))], False)
        self.frame.set_pack(builder.Pack(self.path))
        self.frame.board.SetSelection(1)

    def test_no_voices_can_still_use_radio_page(self):
        f = self.frame
        with patch.object(sapi, "voices", return_value=[]):
            f.refresh_voices()
        self.assertIn("Install", f.status.Value)
        with self.assertRaisesRegex(ValueError, "Choose a voice"):
            f.settings()
        with patch.object(sapi, "voices", side_effect=RuntimeError("COM failure")):
            f.refresh_voices()
        self.assertIn("COM failure", f.status.Value)
        self.load_pack()
        self.assertEqual(f.book.Selection, 1)
        self.assertIn(self.path.name, f.path.Value)
        # Dispatch the bound Ctrl+F and F8 menu events without sending keystrokes to the desktop.
        for index in (0, 7):
            event = wx.CommandEvent(wx.EVT_MENU.typeId, int(f.shortcuts[index]))
            self.assertTrue(f.ProcessWindowEvent(event))
        self.assertEqual(f.book.Selection, 0)
        self.assertEqual(f.status.GetStringSelection(), f.status.Value)

    def test_confirmations_default_to_no_and_changed_file_blocks_all_actions(self):
        self.load_pack()
        f = self.frame
        for action in ("compare", "write"):
            f.transfer(action)
            message, _, style, _ = self.message.call_args.args
            self.assertTrue(style & wx.NO_DEFAULT)
            self.assertIn(f.boards[0].name, message)
            self.assertIn(str(self.path), message)
            self.assertFalse(f.busy)
        self.path.write_bytes(b"changed")
        for action in ("validate", "compare", "write"):
            with self.assertRaisesRegex(ValueError, "changed"):
                f.transfer(action)
        self.cli.assert_not_called()

    def test_background_write_cannot_be_interrupted(self):
        self.load_pack()
        f = self.frame
        self.message.return_value = wx.YES
        done = threading.Event()
        with patch.object(f.pack, "transfer", side_effect=lambda *a: done.wait(3)) as transfer:
            f.transfer("write")
            try:
                self.assertFalse(f.book.IsEnabled())
                self.assertFalse(f.stop.IsEnabled())
                event = Mock()
                f.on_close(event)
                event.Veto.assert_called_once()
            finally:
                done.set()
                self.wait_for_work()
            self.assertEqual(transfer.call_args.args[2], "write")
        self.assertIn("verified", f.status.Value)
        self.cli.assert_not_called()

    def test_cancel_and_worker_error_reenable_controls(self):
        f = self.frame
        success = Mock()
        def build():
            f.cancel.wait(3)
            f.progress(1, 2, "hello")
        f.start("Building", build, success, cancelable=True)
        self.assertTrue(f.stop.IsEnabled())
        f.on_stop()
        self.wait_for_work()
        self.assertIn("canceled", f.status.Value)
        f.start("Testing", Mock(side_effect=SystemExit("bad pack")), success)
        self.wait_for_work()
        self.assertIn("bad pack", f.status.Value)
        success.assert_not_called()


@unittest.skipUnless(sys.platform == "darwin" and find_spec("wx"), "requires wxPython on macOS")
class MacMenuTest(unittest.TestCase):
    """The Mac window has the menus a Mac app needs: Quit (Command-Q) through the close checks, and Edit for the text
    fields' Command-X, C, V and A"""

    def setUp(self):
        import wx
        import voice_builder as gui
        self.wx = wx
        self.app = wx.App(False)
        self.frame = gui.Window()

    def tearDown(self):
        self.frame.Destroy()
        self.app.Destroy()

    def test_menus(self):
        wx = self.wx
        bar = self.frame.GetMenuBar()
        self.assertIsNotNone(bar)
        for item in (wx.ID_EXIT, wx.ID_CLOSE, wx.ID_COPY, wx.ID_PASTE, wx.ID_CUT, wx.ID_SELECTALL, wx.ID_HELP):
            self.assertIsNotNone(bar.FindItemById(item), item)

    def test_quit_goes_through_the_close_checks(self):
        wx = self.wx
        with patch.object(self.frame, "Close") as close:
            self.frame.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, wx.ID_EXIT))
        close.assert_called_once_with()
