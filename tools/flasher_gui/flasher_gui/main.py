# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""A desktop front end for flashing one radio's build: docs/dev/flasher-gui.md.

The command line tool (rfoundry, tools/rfoundry) already settles every decision this screen shows: which board the
image is for, whether the codec can be kept, how the sectors are planned and what gets checked afterwards. This window
is a shell around cmd_flash: it finds the radio, says what it is going to do, and runs the same code the CLI runs. It
holds no flashing logic of its own, so the two can never disagree about how a radio is written.

What it adds over the CLI is the part a user without a terminal needs: the image and its manifest travel inside the
executable, the radio's state is read before anything is asked, and only the questions whose answer changes what is
written ever reach the screen.
"""
import argparse
import hashlib
import json
import os
import sys
import threading
import traceback

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
                               QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
                               QTabWidget, QVBoxLayout, QWidget)

from .changelog import (MAINTAINER, MAINTAINER_URL, RELEASES, REPO, VERSION_LATEST, as_text, current, release_url)
from .payload import Build, builds as load_builds
from .strings import S, pick_language, set_language



def payload_dir():
    """Where the embedded image and manifest live: the PyInstaller payload, or the package directory."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def boards_get(board_id):
    """The board, by the name the debug link reports (its product name as well as its id)."""
    from rfoundry import boards
    return boards.get(board_id)


class CheckThread(QThread):
    """One read of the radio's state, off the UI thread.

    Emits (probe, bootloader_board_id): probe is the debug link's answer or None; bootloader_board_id names the board
    whose bootloader answered over USB, or is None. Both None means no radio answered.
    """

    result = Signal(object, object, object, object)	# probe, bootloader board id, why it failed, on the cable but no port

    def run(self):
        try:
            self._run()
        except BaseException as e:
            # A QThread that raises ends with the traceback on stderr, and a --windowed program has no stderr: the
            # window would sit on "checking..." forever. Whatever went wrong becomes the answer instead.
            try:
                self.result.emit(None, None, "check: %s: %s" % (type(e).__name__, e), None)
            except Exception:
                pass

    def _run(self):
        probe = None
        boot_board = None
        # A check that failed and a radio that is not there look the same on screen ("no radio") and are very different
        # things to a user: one means plug the radio in, the other means this program is missing its USB stack. Keep
        # the reason and say it.
        why = None
        advice = None
        try:
            from rfoundry import debuglink
            probe = debuglink.probe()
        except Exception as e:
            probe = None
            why = "debug link: %s" % e
        if probe is None and why is None:
            # The radio can be plugged in and still give no port: Windows bound no serial driver to it. That looks
            # exactly like an unplugged radio from inside the tool, and the two need different things from the user.
            try:
                from rfoundry import debuglink
                # None: could not tell; True: on the cable with no COM port; the driver name when it could be read
                _, advice, driver = debuglink.port_state()
                if advice:
                    self._driver = driver
            except Exception:
                advice = None
        if probe is None:
            try:
                from rfoundry import boards, dfu
                usb = dfu.import_usb()
                for b in boards.by():
                    if getattr(b, "dfu_ids", None) and dfu.find(usb, b):
                        boot_board = b.id
                        break
            except Exception as e:
                boot_board = None
                why = why or "USB: %s" % e
        # Anything raised above leaves the thread with nothing emitted and the window still saying "checking...", which
        # reads as a hang. A last catch turns an unexpected failure into a line the window can show.
        try:
            self.result.emit(probe, boot_board, why, advice)
        except Exception as e:
            self.result.emit(None, None, "check: %s" % e, None)




class Bridge(QObject):
    """cmd_flash's questions and its output, on the UI thread.

    cmd_flash prints with cli.say and asks with cli.ask_yes, both of which a window has to answer differently: the
    output goes to the log pane, and a question becomes a dialog. The two are replaced for the length of one flash, so
    the code being run is the code the CLI runs, question for question.
    """

    line = Signal(str)
    ask = Signal(str, bool)			# question, default: answered through answer()
    notice = Signal(str)			# text to read before a wait: one OK button, then the run goes on

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._answer = None
        self._asked = threading.Event()
        self._noticed = threading.Event()

    # --- called on the flash thread ---
    def say(self, msg=""):
        self.line.emit(str(msg))

    def inform(self, board, steps, wait_s):
        """Shown as a dialog and waited on: the bootloader steps are something to read before the wait starts, and the
        countdown would otherwise run out while the radio is still switched off.

        rfoundry passes the board and its own English steps; zh.bootloader_prompt words them for a Chinese reader when it
        knows the board, and falls back to rfoundry's lines when it does not."""
        from .zh import bootloader_prompt
        self._noticed.clear()
        self.notice.emit(bootloader_prompt(board.name, board.id, wait_s, steps))
        self._noticed.wait(timeout=900.0)

    def ask_yes(self, question, default=False):
        with self._lock:
            self._answer = None
        self._asked.clear()
        self.ask.emit(question, bool(default))
        # A window that was closed, or a flash the user cancelled, must not hang the thread: the default is the answer
        # cmd_flash would have taken with no terminal, so the run continues exactly as a `rfoundry flash --yes` would
        self._asked.wait(timeout=600.0)
        with self._lock:
            return default if self._answer is None else self._answer

    # --- on the UI thread ---
    @Slot(bool)
    def answer(self, yes):
        with self._lock:
            self._answer = bool(yes)
        self._asked.set()

    @Slot()
    def seen(self):
        self._noticed.set()


def _esc(text):
    """A message for a Qt rich-text label: the hint labels take HTML, and an exception's text can hold < or &."""
    import html
    return html.escape(str(text))


def _saved_key_exists(board_id):
    """Whether rfoundry already keeps this radio model's bootloader key (rfoundry key --save writes it). A saved key is
    what makes a flash work with neither a running radio nor a stock file, so the pre-check only warns when there is
    none."""
    try:
        from rfoundry import state
        return os.path.isfile(state.key_path(board_id))
    except Exception:
        return False


class _NullInput:
    """sys.stdin for a windowed run: not a terminal, and reading it says so rather than blocking or raising."""

    closed = False
    encoding = "utf-8"

    def isatty(self):
        return False

    def fileno(self):
        return -1

    def read(self, *a):
        return ""

    def readline(self, *a):
        return ""

    def readable(self):
        return False

    def close(self):
        pass


class _LogStream:
    """sys.stdout and sys.stderr for a windowed run: cmd_flash writes its progress to stdout directly, and a None there
    is what stopped the run before it started. Each write is one line in the log pane."""

    encoding = "utf-8"
    errors = "replace"
    closed = False
    is_write = True

    def __init__(self, bridge):
        self.bridge = bridge
        self._buf = ""

    def isatty(self):
        return False

    def fileno(self):
        return -1

    def writable(self):
        return True

    def write(self, text):
        if not text:
            return 0
        self._buf += str(text)
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            self.bridge.line.emit(line.rstrip("\r"))
        return len(text)

    def flush(self):
        if self._buf:
            self.bridge.line.emit(self._buf.rstrip("\r"))
            self._buf = ""

    def close(self):
        self.flush()


class FlashThread(QThread):
    """One run of cmd_flash, off the UI thread."""

    done = Signal(int)				# cmd_flash's exit code
    failed = Signal(str)

    def __init__(self, argv, bridge):
        super().__init__()
        self.argv = argv
        self.bridge = bridge
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        from rfoundry import cli as cli_mod
        say_orig, ask_orig, inform_orig = cli_mod.say, cli_mod.ask_yes, cli_mod.inform
        cli_mod.say, cli_mod.ask_yes, cli_mod.inform = self.bridge.say, self.bridge.ask_yes, self.bridge.inform
        # A --windowed executable has no console, so the interpreter hands the program sys.stdin = sys.stdout =
        # sys.stderr = None. cmd_flash asks sys.stdin.isatty() (and asks the terminal, or draws a progress line) and then
        # died with "'NoneType' object has no attribute 'isatty'" before anything reached the radio. The replacements
        # answer every question the CLI puts to a terminal with "no terminal here": not a tty, so its own prompts fall
        # back to the default rather than reading; and their writes go to the log pane through say().
        streams = (sys.stdin, sys.stdout, sys.stderr)
        sys.stdin, sys.stdout, sys.stderr = _NullInput(), _LogStream(self.bridge), _LogStream(self.bridge)
        try:
            rc = cli_mod.main(self.argv)
            self.done.emit(int(rc or 0))
        except SystemExit as e:		# argparse
            self.done.emit(int(e.code or 0))
        except BaseException:
            self.failed.emit(traceback.format_exc())
        finally:
            cli_mod.say, cli_mod.ask_yes, cli_mod.inform = say_orig, ask_orig, inform_orig
            sys.stdin, sys.stdout, sys.stderr = streams


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.builds = []
        self.entries = []	# the payload's builds and, first, a firmware file the user chose from disk
        self.build = None
        self.thread = None
        self._checking = False
        self._check_worker = None
        self.bridge = Bridge()
        self.bridge.line.connect(self.append)
        self.bridge.ask.connect(self.on_ask)
        self.bridge.notice.connect(self.on_notice)
        self._ask_waiting = None
        self._driver = None

        self.setWindowTitle(S("title"))
        self.resize(760, 620)
        self._build_ui()
        self.load_payload()

    # --- layout ---
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(18, 14, 18, 10)
        v.setSpacing(9)

        head = QHBoxLayout()
        title = QLabel(S("title"))
        f = title.font()
        f.setPointSize(f.pointSize() + 5)
        f.setBold(True)
        title.setFont(f)
        head.addWidget(title)
        head.addStretch(1)
        who = QLabel(S("maintainer", '<a href="%s">%s</a>' % (MAINTAINER_URL, MAINTAINER)))
        who.setOpenExternalLinks(True)
        who.setTextFormat(Qt.RichText)
        who.setStyleSheet("color: #666;")
        head.addWidget(who)
        v.addLayout(head)

        self.subtitle = QLabel(S("subtitle.checking"))
        self.subtitle.setWordWrap(True)
        self.subtitle.setStyleSheet("color: #444;")
        v.addWidget(self.subtitle)

        # Two pages: the flash, and what each release changed. The second is what a user looks for after a crash ("did
        # the new one fix this?") and it used to mean a browser, which a radio owner flashing in a basement may not
        # have. Both pages are in the one executable, offline.
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        v.addWidget(self.tabs, 1)

        flash_page = QWidget()
        fv = QVBoxLayout(flash_page)
        fv.setContentsMargins(12, 12, 12, 10)
        fv.setSpacing(9)
        self._build_flash_page(fv)
        self.tabs.addTab(flash_page, S("tab.flash"))

        self._build_release_page()
        self.stock_path = None
        self._set_busy(False)

    def _build_flash_page(self, v):
        # The build to write. A flasher that carries more than one offers them here, because the radios that share a
        # bootloader identity (two boards can answer the same USB ids) cannot be told apart from the device alone.
        model_row = QHBoxLayout()
        model_label = QLabel(S("model.label"))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(360)
        self.model_combo.currentIndexChanged.connect(self.on_model_changed)
        model_row.addWidget(model_label)
        model_row.addWidget(self.model_combo, 1)
        # A build the pack does not carry: the user's own, or one downloaded after this program was made. Its .json
        # manifest, when it is next to the image, names the board; without one the user says which radio it is for.
        self.custom_button = QPushButton(S("button.custom"))
        self.custom_button.clicked.connect(self.pick_custom)
        model_row.addWidget(self.custom_button)
        v.addLayout(model_row)
        self.model_combo.setEnabled(False)

        self.state_label = QLabel(S("state.unchecked"))
        self.state_label.setWordWrap(True)
        v.addWidget(self.state_label)

        self.hint_label = QLabel("")
        self.hint_label.setWordWrap(True)
        self.hint_label.setTextFormat(Qt.RichText)
        v.addWidget(self.hint_label)

        row = QHBoxLayout()
        self.stock_check = QCheckBox(S("stock.check"))
        self.stock_check.toggled.connect(self.on_stock_toggled)
        row.addWidget(self.stock_check)
        row.addStretch(1)
        v.addLayout(row)

        stock_row = QHBoxLayout()
        self.stock_label = QLabel(S("stock.none"))
        self.stock_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.stock_label.setStyleSheet("color: #666;")
        self.stock_button = QPushButton(S("stock.choose"))
        self.stock_button.clicked.connect(self.pick_stock)
        self.stock_button.setEnabled(False)
        stock_row.addWidget(self.stock_label)
        stock_row.addWidget(self.stock_button)
        v.addLayout(stock_row)

        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        v.addWidget(self.progress)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.check_button = QPushButton(S("button.check"))
        self.check_button.clicked.connect(self.check_radio)
        buttons.addWidget(self.check_button)
        self.backup_button = QPushButton(S("button.backup"))
        self.backup_button.clicked.connect(self.back_up)
        buttons.addWidget(self.backup_button)
        self.restore_button = QPushButton(S("button.restore"))
        self.restore_button.clicked.connect(self.restore)
        buttons.addWidget(self.restore_button)
        self.font_button = QPushButton(S("button.font"))
        self.font_button.setToolTip(S("log.font_tooltip"))
        self.font_button.clicked.connect(self.burn_font)
        self.font_button.setEnabled(False)
        buttons.addWidget(self.font_button)
        self.start_button = QPushButton(S("button.start"))
        self.start_button.setDefault(True)
        self.start_button.setMinimumWidth(140)
        self.start_button.clicked.connect(self.start)
        buttons.addWidget(self.start_button)
        v.addLayout(buttons)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(4000)
        font = QFont("Consolas")
        font.setStyleHint(QFont.Monospace)
        font.setPointSize(9)
        self.log.setFont(font)
        v.addWidget(self.log, 1)

    def _build_release_page(self):
        """The releases of this fork, newest first, with what each changed and its GitHub page.

        The notes are the release bodies, kept in flasher_gui/changelog.py so the page works with no network. A user
        whose radio crashed on the last version can read here whether the version in hand is the one that fixed it."""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(12, 12, 12, 10)
        v.setSpacing(8)

        top = QHBoxLayout()
        self.release_combo = QComboBox()
        for r in RELEASES:
            from .strings import LANG
            self.release_combo.addItem("%s  %s  (%s)" % (
                r["version"], r["title"] if LANG == "zh" else r.get("title_en") or r["title"], r["date"]),
                r["version"])
        cur = current()
        if cur is not None:
            self.release_combo.setCurrentIndex(RELEASES.index(cur))
        self.release_combo.currentIndexChanged.connect(self.show_release)
        top.addWidget(QLabel(S("release.version")))
        top.addWidget(self.release_combo, 1)
        v.addLayout(top)

        self.release_text = QPlainTextEdit()
        self.release_text.setReadOnly(True)
        font = QFont("Microsoft YaHei UI")
        font.setStyleHint(QFont.SansSerif)
        font.setPointSize(9)
        self.release_text.setFont(font)
        v.addWidget(self.release_text, 1)

        links = QHBoxLayout()
        self.release_link = QLabel("")
        self.release_link.setOpenExternalLinks(True)
        self.release_link.setTextFormat(Qt.RichText)
        self.release_link.setTextInteractionFlags(Qt.TextBrowserInteraction)
        links.addWidget(self.release_link, 1)
        all_button = QPushButton(S("button.open_releases"))
        all_button.clicked.connect(lambda: self._open_url(REPO + "/releases"))
        links.addWidget(all_button)
        v.addLayout(links)

        self.tabs.addTab(page, S("tab.releases"))
        self.show_release()

    @Slot()
    def show_release(self, *_):
        r = self._selected_release()
        if r is None:
            self.release_text.setPlainText(S("release.none"))
            return
        self.release_text.setPlainText(as_text(r))
        self.release_link.setText('<a href="%s">%s</a>' % (release_url(r["version"]), release_url(r["version"])))

    def _selected_release(self):
        try:
            i = self.release_combo.currentIndex()
        except Exception:
            return None
        return RELEASES[i] if 0 <= i < len(RELEASES) else None

    def _open_url(self, url):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(url))

    # --- the builds this executable carries, and a firmware file the user chose ---
    def load_payload(self):
        try:
            self.builds = [b for b in load_builds() if b.exists()]
        except Exception as e:
            self.subtitle.setText(S("subtitle.missing"))
            self.state_label.setText(str(e))
            self.start_button.setEnabled(False)
            return
        if not self.builds:
            self.subtitle.setText(S("subtitle.none"))
            self.start_button.setEnabled(False)
            return
        self.entries = list(self.builds)
        self._fill_models(0)
        self.setWindowTitle(S("title_versioned", MAINTAINER, VERSION_LATEST))
        self._update_font_button()
        # The first radio check is deferred to showEvent: it touches serial ports and USB, and doing that while the
        # window is still being built holds up its first paint.
        self._pending_check = True

    def _fill_models(self, select=0):
        """The model list: the payload's builds, or the firmware file the user chose first and them after it."""
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for b in self.entries:
            if b.custom:
                self.model_combo.addItem(S("custom.entry", b.board_name, b.version or "?"))
            else:
                # The version and the git short hash matter here: a user reporting a crash on "the flasher" has to be
                # able to say which build they ran without opening the log.
                self.model_combo.addItem("%s - %s - git %s" % (b.board_name, b.version, b.git or "?"))
        if 0 <= select < len(self.entries):
            self.model_combo.setCurrentIndex(select)
        self.model_combo.blockSignals(False)
        self.model_combo.setEnabled(len(self.entries) > 1)
        self.build = self.entries[self.model_combo.currentIndex()]
        self._show_subtitle()

    def _show_subtitle(self):
        if self.build.custom:
            self.subtitle.setText(S("subtitle.custom", self.build.board_name, os.path.basename(self.build.image)))
        elif len(self.builds) > 1:
            self.subtitle.setText(S("subtitle.multi", len(self.builds), self.build.version))
        else:
            self.subtitle.setText(S("subtitle.one", self.build.board_name, self.build.version,
                                     self.build.git or "?"))

    def _update_font_button(self):
        from .payload import font_blob
        self.font_button.setEnabled(font_blob() is not None and self._board_uses_flash_face())

    def _board_uses_flash_face(self):
        """True when the chosen build keeps its glyphs in the data flash: the manifest's features say so. A file
        chosen from disk without a manifest says nothing, so the button stays off rather than writing a face into a
        radio that may not have a table for it."""
        if not self.build.manifest:
            return False
        try:
            with open(self.build.manifest, encoding="utf-8") as f:
                m = json.load(f)
            # the manifest keeps the switch list as one comma-separated string, as make print-config prints it
            feats = (m.get("features") or "").split(",")
            return "CJK_FONT_IN_FLASH" in feats
        except Exception:
            return False

    def pick_custom(self):
        """A firmware file the pack does not carry: its .json next to it names the board, else the user picks one."""
        path, _ = QFileDialog.getOpenFileName(self, S("custom.dialog"), "", S("custom.filter"))
        if not path:
            return
        path = os.path.abspath(path)
        try:
            from rfoundry import stockfw
            with open(path, "rb") as f:
                if f.read(len(stockfw.MAGIC)) == stockfw.MAGIC:
                    QMessageBox.warning(self, S("custom.stock.title"), S("custom.stock.body"))
                    return
        except Exception:
            pass	# not a reason to refuse the file: the flash reports what it is
        man_path = os.path.splitext(path)[0] + ".json"
        has_man = os.path.isfile(man_path)
        board = None
        version = ""
        git = ""
        board_name = ""
        if has_man:
            try:
                with open(man_path, encoding="utf-8") as f:
                    m = json.load(f)
                board = boards_get(m.get("board") or "")
                with open(path, "rb") as f:
                    digest = hashlib.sha256(f.read()).hexdigest()
                want = (m.get("image") or {}).get("sha256")
                if want and digest != want:
                    raise ValueError(S("custom.mismatch"))
                version = m.get("version") or ""
                git = (m.get("git") or "")[:8]
                board_name = board.name
                for opt, val in (m.get("build_options") or {}).items():
                    v = board.build_option(opt, val)
                    if v and v.get("title"):
                        board_name = "%s %s" % (board_name, v["title"])
            except Exception as e:
                QMessageBox.critical(self, S("dialog.error"), S("custom.bad", str(e)))
                return
        else:
            try:
                from rfoundry import boards as boards_mod
                choices = sorted(boards_mod.by(), key=lambda b: b.name)
            except Exception as e:
                QMessageBox.critical(self, S("dialog.error"), str(e))
                return
            labels = [b.name for b in choices]
            label, ok = QInputDialog.getItem(self, S("custom.model.title"),
                                             S("custom.model.prompt", os.path.basename(path)), labels, 0, False)
            if not ok:
                return
            board = choices[labels.index(label)]
            board_name = board.name
        b = Build(path, man_path if has_man else None, board.id, board_name, version, git, custom=True)
        # What the window is about now: the chosen file first, the payload's builds after it
        self.entries = [b] + [x for x in self.builds]
        self._fill_models(0)
        self._state(S("state.unchecked"), "busy")
        self.hint_label.setText("")
        self.check_radio()

    @Slot(int)
    def on_model_changed(self, index):
        if 0 <= index < len(self.entries):
            self.build = self.entries[index]
            self._show_subtitle()
            self._update_font_button()
            self._state(S("state.unchecked"), "busy")
            self.hint_label.setText("")
            self.check_radio()

    # --- radio state ---
    def check_radio(self):
        """Read what the radio is now: running RadioFoundry (codec can be kept), in its bootloader, or not there.

        The probe opens serial ports and walks the USB tree, which takes seconds when a port is wedged: on the UI
        thread that is a window that never paints, and the first check runs as the window opens. So it runs on a
        short-lived thread and posts its answer back through the signal below.
        """
        if self._checking:
            return
        self._checking = True
        self._state(S("state.checking"), "busy")
        self.hint_label.setText("")
        self.check_button.setEnabled(False)
        self._check_worker = CheckThread()
        self._check_worker.result.connect(self.on_checked)
        self._check_worker.start()

    @Slot(object, object, object, object)
    def on_checked(self, probe, board_id, why, advice):
        self._checking = False
        self._check_worker = None
        self.check_button.setEnabled(True)
        self._apply_state(probe, board_id, why, advice)

    def _apply_state(self, probe, boot_board, why=None, advice=None):
        if probe:
            b = probe_board = None
            try:
                b = boards_get(probe.get("board") or "")
            except KeyError:
                b = None
            if b is not None and self.build is not None and b.id != self.build.board:
                # The radio that answered is not the radio this build is for. cmd_flash refuses this too, but only after
                # the user has pressed the button: saying it here is the difference between a red line and a failed run.
                self._state(S("state.wrong_model", b.name, self.build.board_name), "bad")
                self._hint(S("hint.wrong_model", b.name, self.build.board_name))
                self.start_button.setEnabled(False)
                return
            codec = probe.get("codec")
            has_codec = codec not in (None, "", "absent")
            self._state(S("state.connected", b.name if b else "?", probe.get("git"),
                                    S("state.codec_ok") if has_codec else S("state.codec_missing")),
                        "ok" if has_codec else "warn")
            if has_codec:
                self._hint(S("hint.codec_ok"))
            else:
                self._hint(S("hint.codec_missing"))
            self.start_button.setEnabled(True)
            return
        if boot_board is not None:
            try:
                name = boards_get(boot_board).name
            except Exception:
                name = boot_board
            self._state(S("state.bootloader", name), "ok")
            self._hint(S("hint.bootloader"))
            self.start_button.setEnabled(True)
        else:
            if why and ("pyusb" in why or "libusb" in why or "No module named" in why):
                # The program cannot look for the radio at all. Saying "no radio found" here sends the user to the
                # cable and the bootloader steps for a problem that is inside this executable.
                self._state(S("state.no_usb"), "bad")
                self._hint(S("hint.no_usb", _esc(why)))
                self.start_button.setEnabled(False)
                return
            if advice:
                # The radio is on the cable and the computer gave it no serial port. The steps below are for a radio
                # that is switched off, and this one is switched on and answering USB: they would send the user round
                # in a circle. Windows' missing driver and Linux's permission are different fixes.
                self._state(S("state.no_port"), "warn")
                self.start_button.setEnabled(True)
                if sys.platform.startswith("linux"):
                    self._hint(S("hint.no_port.linux"))
                    return
                drv = getattr(self, "_driver", None)
                fix = S("hint.no_port.fix")
                if drv == "winusb":  # the service name Windows reports for Zadig's binding
                    # The one that looks healthy: Zadig bound WinUSB to the debug link device instead of, or as well as,
                    # the bootloader's 0483:DF11. Nothing warns about it and no COM port appears.
                    why_not = S("hint.no_port.winusb")
                else:
                    why_not = S("hint.no_port.other")
                self._hint(S("hint.no_port", why_not, fix))
                return
            self._state(S("state.not_found"), "warn")
            self._hint(S("hint.not_found"))
            self.start_button.setEnabled(True)

    def _bootloader_state(self):
        try:
            from rfoundry import boards, dfu
        except Exception:
            return None
        try:
            usb = dfu.import_usb()
        except Exception:
            return None
        for bid in ([self.build.board] if self.build else []):
            try:
                b = boards.get(bid)
                if dfu.find(usb, b):
                    return b
            except Exception:
                continue
        return None

    def _hint(self, html):
        self.hint_label.setText(html)

    # The radio's state in one line, colored: green when the flash can go ahead, amber when something is missing that
    # the user can still fix (a codec, a bootloader), red when this build will not go onto this radio. A window whose
    # only signal is gray text reads the same at a glance whether it is ready or refusing.
    STATE_STYLE = {
        "ok": "color: #1B5E20; font-weight: bold;",
        "warn": "color: #E65100; font-weight: bold;",
        "bad": "color: #B71C1C; font-weight: bold;",
        "busy": "color: #37474F;",
    }

    def _state(self, text, kind="busy"):
        self.state_label.setText(text)
        self.state_label.setStyleSheet(self.STATE_STYLE.get(kind, ""))

    # --- codec source ---
    def on_stock_toggled(self, on):
        self.stock_button.setEnabled(on)
        if not on:
            self.stock_path = None
            self.stock_label.setText(S("stock.none"))
            self.stock_label.setStyleSheet("color: #666;")

    def pick_stock(self):
        path, _ = QFileDialog.getOpenFileName(self, S("stock.dialog"), "", S("stock.filter"))
        if not path:
            return
        # Check the file against the chosen model here, not when the user has already put the radio in its bootloader.
        # rfoundry refuses a file for another radio either way; doing it in the file dialog is the difference between
        # "this is the wrong file, here is the right one" and a run that ends on a key error.
        why = self._stock_problem(path)
        if why:
            QMessageBox.warning(self, S("stock.wrong_model.title"), why)
            self.stock_path = None
            self.stock_label.setText(S("stock.none"))
            self.stock_label.setStyleSheet("color: #666;")
            return
        self.stock_path = path
        self.stock_label.setText(os.path.basename(path))
        self.stock_label.setStyleSheet("color: #222;")

    def _stock_problem(self, path):
        """Why rfoundry would refuse this stock file for the chosen model, or None. The check is rfoundry's own
        (cli.check_stock_for_board), so the window and the CLI can never disagree about which file is usable."""
        try:
            from rfoundry import boards, cli
            with open(path, "rb") as f:
                data = f.read()
            cli.check_stock_for_board(data, boards.get(self.build.board))
            return None
        except Exception as e:
            # An unknown file is not this check's business: the flash reports it by its own path, and refusing it here
            # would block files whose profile this release does not know yet.
            msg = str(e)
            if "can take neither" in msg:
                return msg + S("stock.wrong_model.retry")
            return None

    # --- the run ---
    def start(self):
        if self.thread is not None:
            return
        if self.stock_check.isChecked() and not self.stock_path:
            QMessageBox.warning(self, S("dialog.stock.title"), S("dialog.stock.body"))
            return
        # The bootloader key first, while the radio can still be talked to. A bootloader has no key of its own to hand
        # out: the key is either derived from a stock file (what --stock does) or read from the radio's own bootloader
        # while RadioFoundry runs on it, and the flash that follows is what replaces that firmware. Saving it here means
        # the next update needs neither the stock file nor a running radio, and it is why this has to happen before the
        # image is written rather than after it fails to find a key.
        key_argv = None
        if not self.stock_path:
            if self._radio_running():
                key_argv = ["key", "--board", self.build.board, "--save"]
            elif not _saved_key_exists(self.build.board):
                # A bootloader holds no key to read, no stock file was given, and nothing was saved on an earlier visit:
                # the flash below can only end in "the bootloader needs its 1024-byte key". Say so now, while the user
                # can still power the radio on and let it answer, rather than after a wait for a bootloader.
                r = QMessageBox.question(self, S("dialog.no_key.title"),
                                         S("dialog.no_key.body", self.build.board_name),
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if r != QMessageBox.Yes:
                    return
        # No --yes: the window answers cmd_flash's questions itself (Bridge turns each into a dialog), and --yes would
        # take the interactive path away, which is what shows the bootloader steps and the erase confirmation.
        argv = ["flash", self.build.image, "--board", self.build.board]
        if self.stock_path:
            argv += ["--stock", self.stock_path]
        self.log.clear()
        self.progress.setValue(0)
        self._set_busy(True)
        if key_argv is not None:
            self.append("$ rfoundry " + " ".join(key_argv))
            self.append(S("log.key_step"))
            try:
                self._run_key_step(key_argv)
            except Exception as e:
                self.append(S("log.key_failed", e))
        self.append("$ rfoundry " + " ".join('"%s"' % a if " " in a else a for a in argv))
        self.thread = FlashThread(argv, self.bridge)
        self.thread.done.connect(self.on_done)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()

    def _run_key_step(self, key_argv):
        """rfoundry key --save, run on this thread: it talks to the radio over the debug link, takes a second, and its
        failure is not fatal (the flash below may still have a stock file or a saved key to work with)."""
        from rfoundry import cli as cli_mod
        say_orig, ask_orig, inform_orig = cli_mod.say, cli_mod.ask_yes, cli_mod.inform
        cli_mod.say, cli_mod.ask_yes, cli_mod.inform = self.bridge.say, self.bridge.ask_yes, self.bridge.inform
        streams = (sys.stdin, sys.stdout, sys.stderr)
        sys.stdin, sys.stdout, sys.stderr = _NullInput(), _LogStream(self.bridge), _LogStream(self.bridge)
        try:
            rc = cli_mod.main(key_argv)
            if rc:
                raise RuntimeError("rfoundry key exited %d" % rc)
        finally:
            cli_mod.say, cli_mod.ask_yes, cli_mod.inform = say_orig, ask_orig, inform_orig
            sys.stdin, sys.stdout, sys.stderr = streams

    @Slot(int)
    def on_done(self, rc):
        self.thread = None
        self._set_busy(False)
        if rc == 0:
            self.progress.setValue(100)
            self._state(S("state.done"), "ok")
            self._hint(S("hint.done"))
            QMessageBox.information(self, S("dialog.done.title"), S("dialog.done.body"))
        else:
            self.progress.setValue(0)
            self._state(S("state.failed"), "bad")
            self._hint(S("hint.failed"))

    @Slot(str)
    def on_failed(self, tb):
        self.thread = None
        self._set_busy(False)
        self.append(tb)
        self._state(S("state.error"), "bad")
        QMessageBox.critical(self, S("dialog.error"), S("dialog.error.body"))

    def burn_font(self):
        """Write the full GB2312 face and the pinyin tables into the radio's data flash.

        The full face is 176 KB of bitmaps, which the application region cannot hold beside the rest of the firmware,
        so it lives in the data flash and the firmware reads each glyph from there; the pinyin tables sit in the row
        after it. Both go through `rfoundry prepare`, which checks the face against the firmware's own index first and
        then writes the rows, so a face from another build never lands on the radio. That needs the radio RUNNING
        RadioFoundry with stub entry -- a radio in its bootloader cannot be reached this way. Hence the order: flash
        the image, let it boot, then write the rows.
        """
        if self.thread is not None or self.build is None:
            return
        from .payload import font_blob, pinyin_blob
        blob = font_blob()
        if blob is None:
            QMessageBox.information(self, S("dialog.font.none.title"), S("dialog.font.none.body"))
            return
        if not self._radio_running():
            QMessageBox.warning(self, S("dialog.font.order.title"), S("dialog.font.order.body"))
            return
        # prepare takes no --yes: it writes the rows and verifies them without asking, and argparse rejects an
        # argument the subcommand does not declare (a run against the radio failed on exactly that).
        # The port is passed: prepare's own fallback finds the radio, but here the check above already knows one
        # answered, and passing it keeps the two from disagreeing about which port that was.
        port = self._running_port()
        pinyin = pinyin_blob()
        argv = ["prepare", "--board", self.build.board, "--font", blob]
        if pinyin is not None:
            argv += ["--pinyin", pinyin]
        argv += (["--port", port] if port else [])
        self.log.clear()
        self.progress.setValue(0)
        self._set_busy(True)
        self.append("$ rfoundry " + " ".join(argv))
        self.append(S("log.font_size"))
        self.thread = FlashThread(argv, self.bridge)
        self.thread.done.connect(self.on_font_done)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()

    def back_up(self):
        """Read the running radio into a backup file (rfoundry backup): the firmware, the codeplug and the calibration.

        The radio must run RadioFoundry with stub entry: the loader is entered over the debug link and reads the
        internal flash and the data flash, then restarts the radio. Nothing is written to the radio."""
        if self.thread is not None:
            return
        if not self._radio_running():
            QMessageBox.warning(self, S("dialog.backup.need.title"), S("dialog.backup.need.body"))
            return
        from rfoundry import backup
        import datetime
        when = datetime.date.today().isoformat()
        path, _ = QFileDialog.getSaveFileName(self, S("backup.dialog"),
                                             os.path.join(backup.default_dir(), "Radio_Backup_%s.zip" % when),
                                             S("backup.filter"))
        if not path:
            return
        argv = ["backup", "--out", path, "--yes"]
        self._backup_path = path
        self.log.clear()
        self.progress.setValue(0)
        self._set_busy(True)
        self._state(S("state.backup_busy"), "busy")
        self._hint(S("hint.backup_busy"))
        self.append("$ rfoundry " + " ".join(argv))
        self.thread = FlashThread(argv, self.bridge)
        self.thread.done.connect(self.on_backup_done)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()

    @Slot(int)
    def on_backup_done(self, rc):
        self.thread = None
        self._set_busy(False)
        if rc == 0:
            self.progress.setValue(100)
            self._state(S("state.backup_ok"), "ok")
            self._hint(S("hint.backup_ok"))
            QMessageBox.information(self, S("dialog.backup.done.title"),
                                    S("dialog.backup.done.body", getattr(self, "_backup_path", "")))
        else:
            self.progress.setValue(0)
            self._state(S("state.backup_fail"), "bad")
            self._hint(S("hint.backup_fail"))

    def restore(self):
        """Write a backup file back (rfoundry restore): the internal flash, then the codeplug and the glyph rows.

        The backup names its radio; the command refuses one for another model. A restore erases the firmware and
        writes the backup's, so it asks first."""
        if self.thread is not None:
            return
        path, _ = QFileDialog.getOpenFileName(self, S("restore.dialog"), "", S("restore.filter"))
        if not path:
            return
        if QMessageBox.question(self, S("restore.confirm.title"),
                                S("restore.confirm.body", os.path.basename(path)),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        argv = ["restore", path, "--yes"]
        self.log.clear()
        self.progress.setValue(0)
        self._set_busy(True)
        self._state(S("state.restore_busy"), "busy")
        self._hint(S("hint.restore_busy"))
        self.append("$ rfoundry " + " ".join(argv))
        self.thread = FlashThread(argv, self.bridge)
        self.thread.done.connect(self.on_restore_done)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()

    @Slot(int)
    def on_restore_done(self, rc):
        self.thread = None
        self._set_busy(False)
        if rc == 0:
            self.progress.setValue(100)
            self._state(S("state.restore_ok"), "ok")
            self._hint(S("hint.restore_ok"))
            QMessageBox.information(self, S("dialog.restore.done.title"), S("dialog.restore.done.body"))
        else:
            self.progress.setValue(0)
            self._state(S("state.restore_fail"), "bad")
            self._hint(S("hint.restore_fail"))

    @Slot(int)
    def on_font_done(self, rc):
        self.thread = None
        self._set_busy(False)
        if rc == 0:
            self.progress.setValue(100)
            self._state(S("state.font_ok"), "ok")
            self._hint(S("hint.font_ok"))
            QMessageBox.information(self, S("dialog.font.done.title"), S("dialog.font.done.body"))
        else:
            self.progress.setValue(0)
            self._state(S("state.font_fail"), "bad")
            self._hint(S("hint.font_fail"))

    def _radio_running(self):
        """True when a radio answered on the debug link just now (a radio in its bootloader answers nothing)."""
        return self._running_port() is not None

    def _running_port(self):
        """The port of a radio that answered just now, or None. One read serves both the question and the command that
        follows it, so the port the window checked is the port it passes on."""
        try:
            from rfoundry import debuglink
            p = debuglink.probe()
            return (p or {}).get("port")
        except Exception:
            return None

    def _set_busy(self, busy):
        self.start_button.setEnabled(not busy)
        self.check_button.setEnabled(not busy)
        self.backup_button.setEnabled(not busy)
        self.restore_button.setEnabled(not busy)
        self.stock_check.setEnabled(not busy)
        self.stock_button.setEnabled(not busy and self.stock_check.isChecked())
        self.start_button.setText(S("button.start.busy") if busy else S("button.start"))
        # The font button needs a blob to write and a board that reads it from the data flash. Enabling it just because
        # nothing is running offered a button whose only answer was a dialog saying there is nothing to burn.
        from .payload import font_blob
        self.font_button.setEnabled(not busy and self.build is not None and font_blob() is not None
                                    and self._board_uses_flash_face())

    # --- the questions cmd_flash asks ---
    @Slot(str, bool)
    def on_ask(self, question, default):
        box = QMessageBox(self)
        box.setWindowTitle(S("dialog.confirm"))
        box.setText(question)
        box.setIcon(QMessageBox.Question)
        yes = box.addButton(S("button.continue"), QMessageBox.YesRole)
        no = box.addButton(S("button.cancel"), QMessageBox.NoRole)
        box.setDefaultButton(yes if default else no)
        box.exec()
        self.bridge.answer(box.clickedButton() is yes)

    @Slot(str)
    def on_notice(self, text):
        box = QMessageBox(self)
        box.setWindowTitle(S("dialog.next"))
        box.setText(text)
        box.setIcon(QMessageBox.Information)
        box.addButton(S("button.ok"), QMessageBox.AcceptRole)
        box.exec()
        self.bridge.seen()

    @Slot(str)
    def append(self, msg):
        self.log.appendPlainText(msg)
        self.log.moveCursor(QTextCursor.End)
        self.progress.setValue(min(95, self.progress.value() + 1))

    def showEvent(self, ev):
        super().showEvent(ev)
        if getattr(self, "_pending_check", False):
            self._pending_check = False
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, self.check_radio)	# after the first paint

    def closeEvent(self, ev):
        if self.thread is not None:
            r = QMessageBox.question(self, S("dialog.busy.title"), S("dialog.busy.body"),
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                ev.ignore()
                return
            self.thread.cancel()
            self.bridge.answer(False)		# release a pending question so the thread can finish
            self.thread.wait(5000)
        if self._check_worker is not None:
            self._check_worker.wait(5000)
        ev.accept()


def _crash_path():
    """Where a crash before the window is up gets written: next to the user's settings, so it survives the process."""
    try:
        from rfoundry import state
        base = os.path.dirname(os.path.abspath(state.key_path("x")))
        os.makedirs(base, exist_ok=True)
        return os.path.join(base, "flasher-crash.txt")
    except Exception:
        return os.path.join(os.path.expanduser("~"), "rfoundry-flasher-crash.txt")


def main(argv=None):
    argv = sys.argv if argv is None else argv
    # Which language the window speaks, decided before the QApplication so the crash dialog can use it too: --lang
    # when it was given (a user whose system is in one language and who wants the other), else the system's own.
    lang = None
    for i, a in enumerate(argv):
        if a == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]
        elif a.startswith("--lang="):
            lang = a.split("=", 1)[1]
    if lang:
        set_language(lang)
    else:
        pick_language()
    app = QApplication(argv)
    app.setApplicationName("RadioFoundry flasher")
    # A crash inside a Qt slot (the radio check runs in one) is printed to stderr and the event loop goes on; a
    # --windowed program has no stderr, so it vanishes silently. This routes every uncaught exception to the log pane
    # and a file, so a crash that closes the window leaves a trace the next run can show.
    def _excepthook(exc_type, exc, tb):
        import traceback
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        path = _crash_path()
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        except Exception:
            path = S("crash.cannot_write")
        try:
            QMessageBox.critical(None, S("dialog.error"),
                                 S("dialog.crash.body", path, text[-1500:]))
        except Exception:
            pass
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = _excepthook
    # A --windowed executable has no console: an exception before the event loop starts shows a window that closes in
    # the same instant, and nothing says why. Write it down and say it, so the next report has the traceback in hand.
    try:
        w = MainWindow()
        w.show()
    except BaseException:
        import traceback
        tb = traceback.format_exc()
        path = _crash_path()
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(tb)
        except Exception:
            path = "(could not be written)"
        box = QMessageBox()
        box.setWindowTitle(S("dialog.start_failed"))
        box.setIcon(QMessageBox.Critical)
        box.setText(S("dialog.start_failed.body", path))
        box.setDetailedText(tb)
        box.exec()
        raise
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
