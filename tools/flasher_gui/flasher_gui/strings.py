# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The window's own text, in the language the system is in.

rfoundry's text is English and stays English: it is what the CLI prints and what the tests read. The window is a
different audience, and this module is the one place its words live, so a change to a sentence is a change in one table
rather than in a widget.

Two languages, chosen once when the window starts: Chinese for a system set to Chinese, English for everything else. The
keys name where the text appears; a format string takes the values its caller passes. Anything a caller passes that is
itself a sentence (a board name, a filename) stays as it is.

A missing key raises: a window that silently shows a key name is harder to notice than one that fails at the first
launch, and package.py runs the window's own tests before it builds.
"""
import locale
import os

# Which language the window speaks. Set by pick_language() at start-up; "en" until then, so a test or a crash before
# start-up still has text.
LANG = "en"


def pick_language(langs=None):
    """'zh' for a Chinese system, else 'en'. langs: a locale name list to decide from, for a test; the system's own
    settings are read when it is None.

    Qt's QLocale would be the obvious source and is what the window uses when it can (main.py asks it): this fallback
    exists because the message boxes and the crash report also run before the QApplication is up, and because a test has
    no system to ask."""
    global LANG
    if langs is None:
        langs = []
        try:
            from PySide6.QtCore import QLocale
            langs.append(QLocale.system().name())
        except Exception:
            pass
        for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
            v = os.environ.get(var)
            if v:
                langs.append(v)
        try:
            langs.append(locale.getlocale()[0] or "")
        except Exception:
            pass
    for name in langs:
        n = (name or "").replace("-", "_").lower()
        if n.startswith("zh") or n.startswith("chinese"):
            LANG = "zh"
            return LANG
    LANG = "en"
    return LANG


def set_language(lang):
    """Pin the language (a window started with --lang zh, or a test)."""
    global LANG
    LANG = "zh" if str(lang).lower().startswith("zh") else "en"
    return LANG


# The text, by key. %s / %d take the caller's values; the two languages must use the same ones in the same order.
TEXT = {
    # --- the frame of the window ---
    "title": ("RadioFoundry flasher", "RadioFoundry 烧录工具"),
    "title_versioned": ("RadioFoundry flasher %s - %s", "RadioFoundry 烧录工具 %s - %s"),
    "tab.flash": ("Flash", "烧录"),
    "tab.releases": ("Release notes", "更新日志"),
    "maintainer": ("maintained by %s (unofficial fork build)", "维护 %s（非官方 fork 构建）"),
    "subtitle.checking": ("Reading the firmware in this program...", "正在检查内置固件…"),
    "subtitle.missing": ("The firmware is missing: this program is incomplete", "内置固件缺失，这个程序不完整"),
    "subtitle.none": ("This program carries no firmware (run from source, or a broken pack)",
                      "这个程序没有内置固件（从源码运行，或包坏了）"),
    "subtitle.multi": ("This program carries %d radios' firmware, all %s",
                       "这个程序带了 %d 个型号的固件，都是 %s"),
    "subtitle.one": ("Firmware inside: %s %s (git %s)", "内置固件：%s %s（git %s）"),
    "subtitle.custom": ("Firmware file: %s (%s)", "固件文件：%s（%s）"),
    "model.label": ("Which radio:", "烧录哪个型号："),
    "button.custom": ("Firmware file...", "自定义固件…"),
    "custom.entry": ("Custom: %s (%s)", "自定义：%s（%s）"),
    "backup.dialog": ("Save the radio's backup", "保存电台备份"),
    "backup.filter": ("Backup files (*.zip)", "备份文件 (*.zip)"),
    "restore.dialog": ("Choose a backup to write back", "选择要写回的备份"),
    "restore.filter": ("Backup files (*.zip)", "备份文件 (*.zip)"),
    "custom.dialog": ("Choose a firmware image", "选择固件文件"),
    "custom.filter": ("RadioFoundry images (*.bin);;All files (*)", "RadioFoundry 镜像 (*.bin);;所有文件 (*)"),
    "custom.model.title": ("Which radio is this image for?", "这个固件是给哪个型号的？"),
    "custom.model.prompt": ("%s has no .json manifest next to it, so this tool cannot tell which radio it is for.\n\n"
                            "Choose the model the image was built for. The flash cannot verify the image against a "
                            "manifest.",
                            "%s 旁边没有 .json 清单，工具无法判断它是哪个型号的。\n\n"
                            "请选择这个固件对应的型号。刷写时无法用清单校验这个镜像。"),
    "custom.bad": ("That firmware file cannot be used:\n\n%s", "这个固件文件不能用：\n\n%s"),
    "custom.mismatch": ("the image does not match its .json manifest (the SHA-256 differs)",
                        "镜像和它的 .json 清单对不上（SHA-256 不一致）"),
    "custom.stock.title": ("That is an official firmware file", "这是原厂固件文件"),
    "custom.stock.body": ("This is not a RadioFoundry image. Use it below, as the stock file the DMR codec comes from.",
                          "这不是 RadioFoundry 镜像。请在下面把它当作原厂固件，用来取 DMR 码片。"),

    # --- the radio's state, one line, coloured ---
    "state.unchecked": ("Radio: not checked yet", "电台：尚未检查"),
    "state.checking": ("Radio: checking...", "电台：正在检查…"),
    "state.connected": ("Radio: connected (%s, RadioFoundry %s, codec %s)", "电台：已连接（%s，RadioFoundry %s，码片%s）"),
    "state.codec_ok": ("usable", "可用"),
    "state.codec_missing": ("missing", "缺失"),
    "state.wrong_model": ("Radio: connected is %s, not the selected %s", "电台：连接的是 %s，不是当前选中的 %s"),
    "state.bootloader": ("Radio: in its bootloader (%s)", "电台：已在 bootloader 里（%s）"),
    "state.not_found": ("Radio: not found", "电台：未找到"),
    "state.no_usb": ("Radio: cannot check (this program has no USB support)", "电台：无法检查（这个程序缺 USB 支持）"),
    "state.no_port": ("Radio: on the cable, but no serial port", "电台：在数据线上，但没有串口"),
    "state.done": ("Radio: written and verified", "电台：刷写完成"),
    "state.failed": ("Radio: the flash failed (see the log below)", "电台：刷写失败（见下面的日志）"),
    "state.error": ("Radio: an error (see the log below)", "电台：出错了（见下面的日志）"),
    "state.font_ok": ("Glyphs: written", "字库：已写入"),
    "state.backup_busy": ("Radio: reading it into a backup...", "电台：正在读取并生成备份…"),
    "state.backup_ok": ("Backup: saved", "备份：已保存"),
    "state.backup_fail": ("Backup: the read failed (see the log below)", "备份：读取失败（见下面日志）"),
    "state.restore_busy": ("Radio: writing the backup back...", "电台：正在写回备份…"),
    "state.restore_ok": ("Radio: backup restored", "电台：备份已恢复"),
    "state.restore_fail": ("Radio: the restore failed (see the log below)", "电台：恢复失败（见下面日志）"),
    "state.font_fail": ("Glyphs: the write failed (see the log below)", "字库：写入失败（见下面日志）"),

    # --- the hints under the state ---
    "hint.wrong_model": (
        "<b>The selected model cannot be installed.</b> This radio is %s: choose it above, or connect a %s.",
        "<b>选中的型号装不进去。</b>这台是 %s：请在下面「烧录哪个型号」里选它，或者换一台 %s。"),
    "hint.codec_ok": ("You can start: the flash keeps the radio's codec.",
                      "可以直接开始：刷写会保留电台里的码片。"),
    "hint.codec_missing": ("This radio has <b>no codec</b>. DMR voice will have no audio: tick the stock-file box below "
                          "and choose a stock firmware file.",
                          "这台电台<b>没有码片</b>。DMR 语音会没有声音：请勾选下面那一项，选一个原厂固件文件。"),
    "hint.bootloader": ("You can start. The flash checks the codec: if the radio has none, it asks for a stock file.",
                        "可以直接开始。刷写过程会检查码片：如果电台里没有码片，会提示你选一个原厂固件文件。"),
    "hint.not_found": ("Put the radio in its bootloader: switch it off, hold <b>PTT</b> and the side key just above it "
                       "(SK1), then switch on with the volume knob. The screen stays dark. Then press \"Check the radio "
                       "again\".",
                       "请让电台进入 bootloader：关机，按住 <b>PTT</b> 和上面那个侧键（SK1），"
                       "同时用音量旋钮开机。屏幕保持全黑。然后点「重新检查电台」。"),
    "hint.no_usb": ("<b>This program is incomplete: it has no USB driver.</b> It cannot find a radio whether one is "
                    "plugged in or not. That is not something you did: take a build that was packaged correctly and "
                    "tell whoever published this one.<br><br><span style='color:#666;'>%s</span>",
                    "<b>这个程序不完整，它没带 USB 驱动。</b>插不插电台都查不到。"
                    "这不是你操作的问题：请换一个重新打包的版本，并把这个提示告诉发布者。"
                    "<br><br><span style='color:#666;'>%s</span>"),
    "hint.no_port": ("<b>The radio is on the cable, but Windows gave it no serial driver.</b> The tool sees the USB "
                     "device and has no port to talk to.<br><br>%s<br><br>%s",
                     "<b>电台连上了，但 Windows 给它的不是串口驱动。</b>工具看得到 USB 设备，"
                     "却没有可以对话的口。<br><br>%s<br><br>%s"),
    "hint.no_port.linux": (
        "<b>The radio is on the cable and answers USB, but this computer would not let the program open its serial "
        "port.</b> On Linux that is a permission: your user needs the dialout group. Run "
        "<code>sudo usermod -aG dialout $USER</code>, log in again, and press \"Check the radio again\". If the "
        "bootloader cannot be opened when the flash starts, rfoundry prints the udev rule for it; add that and "
        "replug the radio.",
        "<b>电台已连上并能在 USB 上应答，但这台电脑不允许程序打开它的串口。</b>"
        "Linux 上这是权限问题：需要把用户加入 dialout 组。执行 "
        "<code>sudo usermod -aG dialout $USER</code>，重新登录后点「重新检查电台」。"
        "如果开始烧录时打不开 bootloader，rfoundry 会打印对应的 udev 规则；添加后重新插拔电台。"),
    "hint.no_port.winusb": (
        "There will be no warning mark in Device Manager, because the driver <b>is installed, just the wrong one</b>: "
        "WinUSB is for the bootloader and carries no COM port. Zadig most likely installed WinUSB for <b>1FC9:0094</b> "
        "where it belongs to <b>0483:DF11</b>.",
        "设备管理器里不会有黄色感叹号，因为驱动<b>装上了，只是装错了</b>："
        "WinUSB 是给 bootloader 用的，它不产生 COM 口。"
        "多半是 Zadig 里给 <b>1FC9:0094</b> 装了 WinUSB，应该是给 <b>0483:DF11</b> 装。"),
    "hint.no_port.other": (
        "Device Manager does not necessarily show a warning mark: the driver may be installed, just not a serial one, "
        "which is why there is no COM port.",
        "设备管理器里不一定有黄色感叹号：驱动可能装上了，但不是串口驱动，所以没有 COM 口。"),
    "hint.no_port.fix": (
        "Right-click the device -> Uninstall device -> <b>tick \"Delete the driver software for this device\"</b> -> "
        "uninstall, then unplug and replug the cable. Windows then binds <b>USB Serial Device</b> and the COM number "
        "appears.<br><br>If it comes back the same: Device Manager -> that device -> Update driver -> Browse my computer "
        "-> Let me pick from a list -> <b>Ports (COM &amp; LPT)</b> -> <b>USB Serial Device</b>.",
        "右键那个设备 → 卸载设备 → <b>勾上「删除此设备的驱动程序」</b> → 卸载，然后拔掉数据线重新插上。"
        "Windows 会把它装回成 <b>USB 串行设备</b>，这时才出现 COM 号。"
        "<br><br>如果拔插后还是这样：设备管理器 → 那个设备 → 更新驱动程序 → 浏览我的电脑 → "
        "让我从列表里选 → <b>端口 (COM 和 LPT)</b> → <b>USB 串行设备</b>。"),
    "hint.done": ("Written and verified. Unplug the cable and switch the radio on.", "已写入并校验。可以拔掉数据线，打开电台。"),
    "hint.failed": ("The reason is in the log below. The usual ones: not in its bootloader, a charge-only cable, or no "
                    "codec and no stock file. Fix it and press Start again.",
                    "失败原因在下面的日志里。常见原因：没进 bootloader、数据线只能充电、"
                    "或没有码片又没有选原厂固件。改好后点「开始烧录」重试。"),
    "hint.font_ok": ("The full Chinese glyph set and the pinyin tables are in the radio. Any GB2312 character in a "
                     "channel name now draws, and Chinese is typed with pinyin.",
                     "全量汉字字库和拼音表已写进电台。信道名里任何 GB2312 汉字都能显示，也能用拼音输入中文。"),
    "hint.font_fail": ("The usual causes: the radio is not running RadioFoundry, or the cable is charge-only.",
                       "常见原因：电台不在运行 RadioFoundry、或数据线只能充电。"),

    "dialog.backup.need.title": ("The radio is not running RadioFoundry", "电台没有运行 RadioFoundry"),
    "dialog.backup.need.body": ("A backup is read over the radio's debug link, so switch the radio on with "
                                "RadioFoundry running and connect the cable.",
                                "备份通过电台的调试链路读取。请让电台运行 RadioFoundry 并连上数据线。"),
    "dialog.backup.done.title": ("Backup saved", "备份已保存"),
    "dialog.backup.done.body": ("%s" + chr(10) * 2 + "Keep it private: it holds the radio's calibration.",
                                "%s" + chr(10) * 2 + "请妥善保管：其中包含电台的校准数据。"),
    "restore.confirm.title": ("Write the backup back?", "写回这个备份？"),
    "restore.confirm.body": ("%s erases the radio's firmware and writes the backup's, then restores its codeplug and "
                             "settings. Continue?", "%s 会擦除电台固件并写入备份里的固件，然后恢复电台频率和设置。"
                             "继续吗？"),
    "dialog.restore.done.title": ("Backup restored", "备份已恢复"),
    "dialog.restore.done.body": ("The radio restarts with the backup's firmware, codeplug and settings.",
                                 "电台会带着备份里的固件、电台频率和设置重启。"),

    "hint.backup_busy": ("Reading the firmware, the codeplug and the calibration. Do not unplug the radio.",
                         "正在读取固件、电台频率和校准。不要拔下电台。"),
    "hint.backup_ok": ("The file holds the firmware, the codeplug and the calibration. Keep it private: it holds your "
                       "radio's calibration.", "文件里有固件、电台频率和校准。请妥善保管：它包含电台的校准数据。"),
    "hint.backup_fail": ("The usual causes: the radio does not run RadioFoundry, or its build has no stub entry.",
                         "常见原因：电台没有运行 RadioFoundry，或它的构建没有 stub entry。"),
    "hint.restore_busy": ("Writing the backup back. Do not unplug the radio until it says it finished.",
                          "正在写回备份。在提示完成之前不要拔下电台。"),
    "hint.restore_ok": ("The radio restarts with the backup's firmware, codeplug and settings.",
                        "电台会带着备份里的固件、电台频率和设置重启。"),
    "hint.restore_fail": ("Nothing else was changed. The log below says which step failed; the bootloader is never "
                          "written, so a restore can be run again.", "其他内容没有改动。下面的日志会说明哪一步失败；"
                          "引导程序不会被写入，所以可以重新恢复。"),

    # --- the codec source ---
    "stock.check": ("I have a stock firmware file, to take the codec from (DMR voice needs it)",
                    "我有原厂固件文件，用来取码片（DMR 语音需要）"),
    "stock.none": ("not chosen", "未选择"),
    "stock.choose": ("Choose a stock file...", "选择原厂固件…"),
    "stock.dialog": ("Choose a stock firmware file", "选择原厂固件文件"),
    "stock.filter": ("Firmware files (*.bin *.BIN);;All files (*)", "固件文件 (*.bin *.BIN);;所有文件 (*)"),
    "stock.wrong_model.title": ("That file cannot be used for this radio", "这个文件不能用在这台电台上"),
    "stock.wrong_model.retry": ("\n\nPress OK to choose again, or untick that box.",
                                "\n\n点「确定」重新选择，或者取消勾选这一项。"),

    # --- the buttons ---
    "button.backup": ("Back Up...", "备份…"),
    "button.restore": ("Restore...", "恢复…"),
    "button.check": ("Check the radio again", "重新检查电台"),
    "button.font": ("Write the glyphs", "烧字库"),
    "button.start": ("Start flashing", "开始烧录"),
    "button.start.busy": ("Flashing...", "正在烧录…"),
    "button.ok": ("OK", "确定"),
    "button.continue": ("Continue", "继续"),
    "button.cancel": ("Cancel", "取消"),
    "button.choose": ("Choose...", "选择…"),
    "button.open_releases": ("Open all releases", "打开全部发布页"),

    # --- the dialogs ---
    "dialog.confirm": ("Confirm", "确认"),
    "dialog.next": ("Next", "下一步"),
    "dialog.error": ("Error", "出错"),
    "dialog.start_failed": ("Could not start", "启动失败"),
    "dialog.stock.title": ("No file yet", "还要选文件"),
    "dialog.stock.body": ("The stock-file box is ticked but no file is chosen.\n\nPress \"Choose a stock file...\", or "
                          "untick the box.",
                          "勾选了原厂固件，但还没有选文件。\n点「选择原厂固件…」，或者取消勾选。"),
    "dialog.no_key.title": ("No key yet", "还没有密钥"),
    "dialog.no_key.body": (
        "This tool has no bootloader key for the %s.\n\n"
        "The key comes from two places: read from the radio while RadioFoundry runs on it, or taken from a stock "
        "firmware file.\n\n"
        "There is no stock file now, and the radio is not running RadioFoundry.\n\n"
        "Suggested: switch the radio on into its system, press \"Check the radio again\", and the tool saves the key "
        "first; or tick \"I have a stock firmware file\".\n\n"
        "Carrying on anyway, the flash will stop at \"needs its 1024-byte key\".",
        "这个工具还没有 %s 的引导程序密钥。\n\n"
        "密钥只有两处来源：电台正在跑 RadioFoundry 时读出来，或者从原厂固件文件里取。\n\n"
        "现在没有原厂文件，电台也没有在运行 RadioFoundry。\n\n"
        "建议：先让电台开机进系统，点「重新检查电台」，工具会先把密钥存下来；"
        "或者勾选「我有原厂固件文件」。\n\n"
        "仍然继续的话，刷写会失败在「needs its 1024-byte key」。"),
    "dialog.done.title": ("Done", "完成"),
    "dialog.done.body": ("Written and verified.\n\nUnplug the cable and switch the radio on.",
                         "刷写完成，已校验。\n\n可以拔掉数据线，打开电台。"),
    "dialog.error.body": ("The program failed inside. The details are in the log.\n\nSend the log to whoever published "
                          "this tool.",
                          "工具内部出错，详情见日志。\n\n请把日志发给发布这个工具的人。"),
    "dialog.crash.body": ("The program failed.\n\nSend this to whoever published it (log: %s):\n\n%s",
                          "程序出错了。\n\n把下面这段发给发布者（日志：%s）：\n\n%s"),
    "dialog.start_failed.body": ("This program failed as it started, which is why the window closed at once.\n\nSend "
                                 "this to whoever published it, or open an issue at "
                                 "github.com/xunyuw/RadioFoundry/issues.\n\nLog: %s",
                                 "这个程序启动时出错了，所以窗口刚出现就关了。\n\n"
                                 "把下面这段发给发布者，或者发到 github.com/xunyuw/RadioFoundry/issues。\n\n"
                                 "日志：%s"),
    "dialog.busy.title": ("Flashing", "正在烧录"),
    "dialog.busy.body": ("A flash is running. Closing now leaves the radio half written.\n\nClose anyway?",
                         "正在烧录，现在关掉会让电台停在半写完的状态。\n\n确定要关吗？"),
    "dialog.font.none.title": ("This pack has no glyph set", "这个工具没有字库"),
    "dialog.font.none.body": ("This pack carries no glyph file, so it can only flash firmware.\n\nThe glyph set is a "
                              "separate file (cjk.bin), put in the pack when it is published.",
                              "这个包没有带字库文件，所以只能刷固件。\n\n"
                              "字库是单独的文件（cjk.bin），发布时一起放在包里。"),
    "dialog.font.order.title": ("Flash the firmware first", "先把固件刷好"),
    "dialog.font.order.body": ("Writing the glyphs needs the radio running RadioFoundry, connected by the cable.\n\n"
                               "If it is in its bootloader now, press \"Start flashing\" first and come back to "
                               "\"Write the glyphs\" once it has booted.",
                               "烧字库需要电台正在运行 RadioFoundry，并且用数据线连着电脑。\n\n"
                               "如果电台现在在 bootloader 里，先点「开始烧录」刷固件，"
                               "等电台开机之后再回来点「烧字库」。"),
    "dialog.font.done.title": ("Glyphs written", "字库完成"),
    "dialog.font.done.body": ("The glyph set and the pinyin tables were written and verified.\n\nYou can "
                              "disconnect the cable now.",
                              "字库和拼音表已写入并校验。\n\n现在可以断开数据线。"),

    # --- the log pane's own lines ---
    "log.key_step": ("Reading and saving the bootloader key first: the flash replaces the firmware that answers.",
                     "先把电台的引导程序密钥读出来存好：刷写会替换掉现在这个能回答的固件，"
                     "之后刷写就不用再找原厂文件了。"),
    "log.key_failed": ("The key was not read (%s). Carrying on; the flash may still want a stock file.",
                       "密钥没读到（%s）。继续刷写，但工具可能需要原厂固件文件。"),
    "log.font_size": ("Glyphs and pinyin: 176 KB + 32 KB into the data flash. Only changed sectors are written, "
                      "then read back and checked.",
                      "字库 176 KB 加拼音表 32 KB，写进数据 flash。只写有变化的扇区，写完会读回来核对。"),
    "log.font_tooltip": ("Write the full Chinese glyph set and the pinyin tables into the radio's data flash. Do it "
                         "once after flashing; after that any Chinese character in a channel name draws and Chinese is "
                         "typed with pinyin.",
                         "把全量汉字字库和拼音表写进电台的数据 flash。固件刷完之后做一次，之后信道名里任何汉字都能显示，"
                         "也能在电台上用拼音输入中文"),

    # --- the release page ---
    "release.version": ("Version:", "版本："),
    "release.none": ("This program carries no release notes.", "这个程序没有内置更新日志。"),
    "release.published": ("Published: %s", "发布：%s"),
    "release.withdrawn": ("(this release was withdrawn from the repository; its notes stay here)",
                          "（这个发布已从仓库删除，改动记录保留在这里）"),

    # --- the theme of the state line ---
    "theme.ok": ("You can start.", "可以直接开始。"),

    # --- crash and packaging ---
    "crash.cannot_write": ("(could not be written)", "（无法写入）"),
}


def S(key, *args):
    """The text for key in the window's language, with args formatted in. A key this table does not have raises: see
    the module's docstring."""
    en, zh = TEXT[key]
    text = zh if LANG == "zh" else en
    return text % args if args else text
