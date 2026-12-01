# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""The window's Chinese wording for things rfoundry states in English.

rfoundry's own text is the source of truth: the board's bootloader steps come from boards/<radio>/board.toml and the
whole tool prints English, which is what the CLI and the tests read. A radio owner reading a dialog in a flashing tool is
a different audience from a developer reading a make log, so the window says the same thing in Chinese where it shows
it, and falls back to rfoundry's English for a radio this file has no entry for.

Keys are board ids; the steps carry the same numbers as the board's own so a reader can check one against the other.
"""

# The steps, by board id. Each is what the radio's own board.toml says, in the words a Chinese owner uses for the keys
# printed on the radio.
BOOTLOADER_STEPS = {
    "dm1701": [
        "关机，插上写频线。",
        "按住 PTT 和它上方的侧键（SK1）。",
        "按住两个键的同时，用音量旋钮开机。屏幕保持全黑。",
        "松开按键。",
    ],
    "mduv380": [
        "关机，插上写频线。",
        "按住 PTT 和它上方的侧键（SK1）。",
        "按住两个键的同时，用音量旋钮开机。屏幕保持全黑。",
        "松开按键。",
    ],
    "md380": [
        "关机，插上写频线。",
        "按住 PTT 和它上方的侧键。",
        "按住两个键的同时开机。指示灯闪烁，屏幕保持全黑。",
        "松开按键。",
    ],
    "md9600": [
        "断开电台的电源线（只按电源键不够），把 USB 线插到机器后面的 mini-USB 口。",
        "按住 P1 和橙色（报警）键，同时重新接上电源。屏幕不亮，背光每秒闪一次。",
        "松开按键。",
    ],
}


def bootloader_steps(board_id, fallback):
    """The steps for a board this file knows, in the window's language, else the ones rfoundry gave (its board.toml
    lines, English) as one string. A window in English gets rfoundry's own: they are already English, and a second
    wording of them would only be a second thing to keep in step."""
    from .strings import LANG
    if LANG != "zh":
        return fallback
    steps = BOOTLOADER_STEPS.get(board_id)
    if not steps:
        return fallback
    return "\n".join("%d. %s" % (i, s) for i, s in enumerate(steps, 1))


def bootloader_prompt(board_name, board_id, wait_s, fallback):
    """The whole dialog's text: which radio, the steps, and that the wait starts on OK."""
    from .strings import LANG
    step_text = bootloader_steps(board_id, fallback)
    if LANG == "zh":
        return "把 %s 进入 bootloader\n\n%s\n\n按「确定」后开始等待，最多 %d 秒。" % (board_name, step_text, wait_s)
    return "Put the %s in its bootloader\n\n%s\n\nPress OK to start waiting, up to %d s." % (
        board_name, step_text, wait_s)
