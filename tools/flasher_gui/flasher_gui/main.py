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
import os
import sys
import threading
import traceback

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy,
                               QTabWidget, QVBoxLayout, QWidget)

from .changelog import (MAINTAINER, MAINTAINER_URL, RELEASES, REPO, VERSION_LATEST, as_text, current, release_url)
from .payload import builds as load_builds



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

        self.setWindowTitle("RadioFoundry 烧录工具")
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
        title = QLabel("RadioFoundry 烧录工具")
        f = title.font()
        f.setPointSize(f.pointSize() + 5)
        f.setBold(True)
        title.setFont(f)
        head.addWidget(title)
        head.addStretch(1)
        who = QLabel('维护 / maintained by <a href="%s">%s</a>（非官方 fork 构建 / unofficial fork build）'
                     % (MAINTAINER_URL, MAINTAINER))
        who.setOpenExternalLinks(True)
        who.setTextFormat(Qt.RichText)
        who.setStyleSheet("color: #666;")
        head.addWidget(who)
        v.addLayout(head)

        self.subtitle = QLabel("正在检查内置固件…")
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
        self.tabs.addTab(flash_page, "烧录")

        self._build_release_page()
        self.stock_path = None
        self._set_busy(False)

    def _build_flash_page(self, v):
        # The build to write. A flasher that carries more than one offers them here, because the radios that share a
        # bootloader identity (two boards can answer the same USB ids) cannot be told apart from the device alone.
        model_row = QHBoxLayout()
        model_label = QLabel("烧录哪个型号：")
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(360)
        self.model_combo.currentIndexChanged.connect(self.on_model_changed)
        model_row.addWidget(model_label)
        model_row.addWidget(self.model_combo, 1)
        v.addLayout(model_row)
        self.model_combo.setEnabled(False)

        self.state_label = QLabel("电台：尚未检查")
        self.state_label.setWordWrap(True)
        v.addWidget(self.state_label)

        self.hint_label = QLabel("")
        self.hint_label.setWordWrap(True)
        self.hint_label.setTextFormat(Qt.RichText)
        v.addWidget(self.hint_label)

        row = QHBoxLayout()
        self.stock_check = QCheckBox("我有原厂固件文件，用来取码片（DMR 语音需要）")
        self.stock_check.toggled.connect(self.on_stock_toggled)
        row.addWidget(self.stock_check)
        row.addStretch(1)
        v.addLayout(row)

        stock_row = QHBoxLayout()
        self.stock_label = QLabel("未选择")
        self.stock_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.stock_label.setStyleSheet("color: #666;")
        self.stock_button = QPushButton("选择原厂固件…")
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
        self.check_button = QPushButton("重新检查电台")
        self.check_button.clicked.connect(self.check_radio)
        buttons.addWidget(self.check_button)
        self.font_button = QPushButton("烧字库")
        self.font_button.setToolTip("把全量汉字字库写进电台的数据 flash。固件刷完之后做一次，"
                                    "之后信道名里任何汉字都能显示")
        self.font_button.clicked.connect(self.burn_font)
        self.font_button.setEnabled(False)
        buttons.addWidget(self.font_button)
        self.start_button = QPushButton("开始烧录")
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
            self.release_combo.addItem("%s  %s  (%s)" % (r["version"], r["title"], r["date"]), r["version"])
        cur = current()
        if cur is not None:
            self.release_combo.setCurrentIndex(RELEASES.index(cur))
        self.release_combo.currentIndexChanged.connect(self.show_release)
        top.addWidget(QLabel("版本："))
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
        all_button = QPushButton("打开全部发布页")
        all_button.clicked.connect(lambda: self._open_url(REPO + "/releases"))
        links.addWidget(all_button)
        v.addLayout(links)

        self.tabs.addTab(page, "更新日志")
        self.show_release()

    @Slot()
    def show_release(self, *_):
        r = self._selected_release()
        if r is None:
            self.release_text.setPlainText("这个程序没有内置更新日志。")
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

    # --- the build this executable carries ---
    def load_payload(self):
        try:
            self.builds = [b for b in load_builds() if b.exists()]
        except Exception as e:
            self.subtitle.setText("内置固件缺失，这个程序不完整")
            self.state_label.setText(str(e))
            self.start_button.setEnabled(False)
            return
        if not self.builds:
            self.subtitle.setText("这个程序没有内置固件（从源码运行，或包坏了）")
            self.start_button.setEnabled(False)
            return
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for b in self.builds:
            # The version and the git short hash matter here: a user reporting a crash on "the flasher" has to be able
            # to say which build they ran without opening the log.
            self.model_combo.addItem("%s - %s - git %s" % (b.board_name, b.version, b.git or "?"))
        self.model_combo.setCurrentIndex(0)
        self.model_combo.blockSignals(False)
        self.model_combo.setEnabled(len(self.builds) > 1)
        self.build = self.builds[0]
        self.subtitle.setText(("这个程序带了 %d 个型号的固件，都是 %s" % (len(self.builds), self.build.version))
                              if len(self.builds) > 1
                              else "内置固件：%s %s（git %s）" % (self.build.board_name, self.build.version,
                                                                self.build.git or "?"))
        self.setWindowTitle("RadioFoundry 烧录工具 %s - %s" % (MAINTAINER, VERSION_LATEST))
        # The font button is on for a board whose build reads its glyphs from the data flash (CONFIG_CJK_FONT_IN_FLASH);
        # a build that carries the face in its image, or an English-only build, has nothing to burn.
        from .payload import font_blob
        self.font_button.setEnabled(font_blob() is not None and self._board_uses_flash_face())
        # The first radio check is deferred to showEvent: it touches serial ports and USB, and doing that while the
        # window is still being built holds up its first paint.
        self._pending_check = True

    def _board_uses_flash_face(self):
        """True when the chosen build keeps its glyphs in the data flash: the manifest's features say so."""
        import json
        try:
            with open(self.build.manifest, encoding="utf-8") as f:
                m = json.load(f)
            # the manifest keeps the switch list as one comma-separated string, as make print-config prints it
            feats = (m.get("features") or "").split(",")
            return "CJK_FONT_IN_FLASH" in feats
        except Exception:
            return False

    @Slot(int)
    def on_model_changed(self, index):
        if 0 <= index < len(self.builds):
            self.build = self.builds[index]
            from .payload import font_blob
            self.font_button.setEnabled(font_blob() is not None and self._board_uses_flash_face())
            self._state("电台：尚未检查", "busy")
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
        self._state("电台：正在检查…", "busy")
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
                self._state("电台：连接的是 %s，不是当前选中的 %s" % (b.name, self.build.board_name), "bad")
                self._hint("<b>选中的型号装不进去。</b>这台是 %s：请在下面「烧录哪个型号」里选它，"
                           "或者换一台 %s。" % (b.name, self.build.board_name))
                self.start_button.setEnabled(False)
                return
            codec = probe.get("codec")
            has_codec = codec not in (None, "", "absent")
            self._state("电台：已连接（%s，RadioFoundry %s，码片%s）"
                        % (b.name if b else "?", probe.get("git"), "可用" if has_codec else "缺失"),
                        "ok" if has_codec else "warn")
            if has_codec:
                self._hint("可以直接开始：刷写会保留电台里的码片。")
            else:
                self._hint("这台电台<b>没有码片</b>。DMR 语音会没有声音：请勾选下面那一项，选一个原厂固件文件。")
            self.start_button.setEnabled(True)
            return
        if boot_board is not None:
            try:
                name = boards_get(boot_board).name
            except Exception:
                name = boot_board
            self._state("电台：已在 bootloader 里（%s）" % name, "ok")
            self._hint("可以直接开始。刷写过程会检查码片：如果电台里没有码片，会提示你选一个原厂固件文件。")
            self.start_button.setEnabled(True)
        else:
            if why and ("pyusb" in why or "libusb" in why or "No module named" in why):
                # The program cannot look for the radio at all. Saying "no radio found" here sends the user to the
                # cable and the bootloader steps for a problem that is inside this executable.
                self._state("电台：无法检查（这个程序缺 USB 支持）", "bad")
                self._hint("<b>这个程序不完整，它没带 USB 驱动。</b>插不插电台都查不到。"
                           "这不是你操作的问题：请换一个重新打包的版本，并把这个提示告诉发布者。"
                           "<br><br><span style='color:#666;'>%s</span>" % _esc(why))
                self.start_button.setEnabled(False)
                return
            if advice:
                # The radio is on the cable and Windows gave it no COM port. The steps below are for a radio that is
                # switched off, and this one is switched on and answering USB: they would send the user round in a circle.
                drv = getattr(self, "_driver", None)
                fix = ("右键那个设备 → 卸载设备 → <b>勾上「删除此设备的驱动程序」</b> → 卸载，然后拔掉数据线重新插上。"
                       "Windows 会把它装回成 <b>USB 串行设备</b>，这时才出现 COM 号。"
                       "<br><br>如果拔插后还是这样：设备管理器 → 那个设备 → 更新驱动程序 → 浏览我的电脑 → "
                       "让我从列表里选 → <b>端口 (COM 和 LPT)</b> → <b>USB 串行设备</b>。")
                if drv == "winusb":  # the service name Windows reports for Zadig's binding
                    # The one that looks healthy: Zadig bound WinUSB to the debug link device instead of, or as well as,
                    # the bootloader's 0483:DF11. Nothing warns about it and no COM port appears.
                    why_not = ("设备管理器里不会有黄色感叹号，因为驱动<b>装上了，只是装错了</b>："
                               "WinUSB 是给 bootloader 用的，它不产生 COM 口。"
                               "多半是 Zadig 里给 <b>1FC9:0094</b> 装了 WinUSB，应该是给 <b>0483:DF11</b> 装。")
                else:
                    why_not = ("设备管理器里不一定有黄色感叹号：驱动可能装上了，但不是串口驱动，所以没有 COM 口。")
                self._state("电台：在数据线上，但没有串口", "warn")
                self._hint("<b>电台连上了，但 Windows 给它的不是串口驱动。</b>工具看得到 USB 设备，"
                           "却没有可以对话的口。<br><br>%s<br><br>%s" % (why_not, fix))
                self.start_button.setEnabled(True)
                return
            self._state("电台：未找到", "warn")
            self._hint("请让电台进入 bootloader：关机，按住 <b>PTT</b> 和上面那个侧键（SK1），"
                       "同时用音量旋钮开机。屏幕保持全黑。然后点「重新检查电台」。")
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
            self.stock_label.setText("未选择")
            self.stock_label.setStyleSheet("color: #666;")

    def pick_stock(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择原厂固件文件", "",
                                              "固件文件 (*.bin *.BIN);;所有文件 (*)")
        if not path:
            return
        # Check the file against the chosen model here, not when the user has already put the radio in its bootloader.
        # rfoundry refuses a file for another radio either way; doing it in the file dialog is the difference between
        # "this is the wrong file, here is the right one" and a run that ends on a key error.
        why = self._stock_problem(path)
        if why:
            QMessageBox.warning(self, "这个文件不能用在这台电台上", why)
            self.stock_path = None
            self.stock_label.setText("未选择")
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
                return msg + "\n\n点「确定」重新选择，或者取消勾选这一项。"
            return None

    # --- the run ---
    def start(self):
        if self.thread is not None:
            return
        if self.stock_check.isChecked() and not self.stock_path:
            QMessageBox.warning(self, "还要选文件", "勾选了原厂固件，但还没有选文件。\n"
                                                    "点「选择原厂固件…」，或者取消勾选。")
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
                NL = chr(10)
                r = QMessageBox.question(
                    self, "还没有密钥",
                    ("这个工具还没有 %s 的引导程序密钥。" + NL*2 +
                     "密钥只有两处来源：电台正在跑 RadioFoundry 时读出来，或者从原厂固件文件里取。" + NL*2 +
                     "现在没有原厂文件，电台也没有在运行 RadioFoundry。" + NL*2 +
                     "建议：先让电台开机进系统，点「重新检查电台」，工具会先把密钥存下来；"
                     "或者勾选「我有原厂固件文件」。" + NL*2 +
                     "仍然继续的话，刷写会失败在「needs its 1024-byte key」。") % self.build.board_name,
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
            self.append("先把电台的引导程序密钥读出来存好：刷写会替换掉现在这个能回答的固件，"
                        "之后刷写就不用再找原厂文件了。")
            try:
                self._run_key_step(key_argv)
            except Exception as e:
                self.append("密钥没读到（%s）。继续刷写，但工具可能需要原厂固件文件。" % e)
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
            self._state("电台：刷写完成", "ok")
            self._hint("已写入并校验。可以拔掉数据线，打开电台。")
            QMessageBox.information(self, "完成", "刷写完成，已校验。\n\n可以拔掉数据线，打开电台。")
        else:
            self.progress.setValue(0)
            self._state("电台：刷写失败（见下面的日志）", "bad")
            self._hint("失败原因在下面的日志里。常见原因：没进 bootloader、数据线只能充电、"
                       "或没有码片又没有选原厂固件。改好后点「开始烧录」重试。")

    @Slot(str)
    def on_failed(self, tb):
        self.thread = None
        self._set_busy(False)
        self.append(tb)
        self._state("电台：出错了（见下面的日志）", "bad")
        QMessageBox.critical(self, "出错", "工具内部出错，详情见日志。\n\n请把日志发给发布这个工具的人。")

    def burn_font(self):
        """Write the full GB2312 face into the radio's data flash.

        The full face is 176 KB of bitmaps, which the 720 KB application region cannot hold (it is already 98 % full
        with this build), so it lives in the data flash and the firmware reads each glyph from there. rfoundry font does
        the work through the flash stub, which means the radio must be RUNNING RadioFoundry with stub entry -- a radio
        in its bootloader cannot be reached this way. Hence the order: flash the image, let it boot, then burn the font.
        """
        if self.thread is not None or self.build is None:
            return
        from .payload import font_blob
        blob = font_blob()
        if blob is None:
            QMessageBox.information(self, "这个工具没有字库",
                                    "这个包没有带字库文件，所以只能刷固件。\n\n"
                                    "字库是单独的文件（cjk.bin），发布时一起放在包里。")
            return
        if not self._radio_running():
            QMessageBox.warning(self, "先把固件刷好",
                                "烧字库需要电台正在运行 RadioFoundry，并且用数据线连着电脑。\n\n"
                                "如果电台现在在 bootloader 里，先点「开始烧录」刷固件，"
                                "等电台开机之后再回来点「烧字库」。")
            return
        # rfoundry font takes no --yes: it writes the row and verifies it without asking, and argparse rejects an
        # argument the subcommand does not declare (a run against the radio failed on exactly that).
        # The port is passed: rfoundry font's own fallback finds the radio, but here the check above already knows one
        # answered, and passing it keeps the two from disagreeing about which port that was.
        port = self._running_port()
        argv = ["font", blob, "--board", self.build.board] + (["--port", port] if port else [])
        self.log.clear()
        self.progress.setValue(0)
        self._set_busy(True)
        self.append("$ rfoundry " + " ".join(argv))
        self.append("字库 176 KB，写进数据 flash。只写有变化的扇区，写完会读回来核对。")
        self.thread = FlashThread(argv, self.bridge)
        self.thread.done.connect(self.on_font_done)
        self.thread.failed.connect(self.on_failed)
        self.thread.start()

    @Slot(int)
    def on_font_done(self, rc):
        self.thread = None
        self._set_busy(False)
        if rc == 0:
            self.progress.setValue(100)
            self._state("字库：已写入", "ok")
            self._hint("全量汉字字库已写进电台。信道名里任何 GB2312 汉字都能显示了。")
            QMessageBox.information(self, "字库完成", "字库已写入并校验。\n\n现在可以断开数据线。")
        else:
            self.progress.setValue(0)
            self._state("字库：写入失败（见下面日志）", "bad")
            self._hint("常见原因：电台不在运行 RadioFoundry、或数据线只能充电。")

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
        self.stock_check.setEnabled(not busy)
        self.stock_button.setEnabled(not busy and self.stock_check.isChecked())
        self.start_button.setText("正在烧录…" if busy else "开始烧录")
        # The font button needs a blob to write and a board that reads it from the data flash. Enabling it just because
        # nothing is running offered a button whose only answer was a dialog saying there is nothing to burn.
        from .payload import font_blob
        self.font_button.setEnabled(not busy and self.build is not None and font_blob() is not None
                                    and self._board_uses_flash_face())

    # --- the questions cmd_flash asks ---
    @Slot(str, bool)
    def on_ask(self, question, default):
        box = QMessageBox(self)
        box.setWindowTitle("确认")
        box.setText(question)
        box.setIcon(QMessageBox.Question)
        yes = box.addButton("继续", QMessageBox.YesRole)
        no = box.addButton("取消", QMessageBox.NoRole)
        box.setDefaultButton(yes if default else no)
        box.exec()
        self.bridge.answer(box.clickedButton() is yes)

    @Slot(str)
    def on_notice(self, text):
        box = QMessageBox(self)
        box.setWindowTitle("下一步")
        box.setText(text)
        box.setIcon(QMessageBox.Information)
        box.addButton("确定", QMessageBox.AcceptRole)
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
            r = QMessageBox.question(self, "正在烧录", "正在烧录，现在关掉会让电台停在半写完的状态。\n"
                                                      "确定要关吗？",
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
    app = QApplication(sys.argv if argv is None else argv)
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
            path = "(could not be written)"
        try:
            QMessageBox.critical(None, "出错了",
                                 "程序出错了。\n\n把下面这段发给发布者（日志：%s）：\n\n%s"
                                 % (path, text[-1500:]))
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
        box.setWindowTitle("启动失败")
        box.setIcon(QMessageBox.Critical)
        box.setText("这个程序启动时出错了，所以窗口刚出现就关了。\n\n"
                    "把下面这段发给发布者，或者发到 github.com/xunyuw/RadioFoundry/issues。\n\n"
                    "日志：%s" % path)
        box.setDetailedText(tb)
        box.exec()
        raise
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
