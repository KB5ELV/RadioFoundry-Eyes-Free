# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""What each release of this fork changed, for the window's release page.

The releases live on the fork (github.com/xunyuw/RadioFoundry), tagged v<version>-bi4aoq, and each one's notes are the
release body. This module is the same text kept in the executable so the page works offline: a radio owner who is
flashing in a basement has no reason to need a browser to find out whether the version they hold fixes what they hit.

Newest first. VERSION_LATEST is the version this pack is built as; package.py checks it against --version, so a release
whose notes were forgotten is caught at packaging time rather than shipped as a page that stops one version short.
"""
import os

REPO = "https://github.com/xunyuw/RadioFoundry"
# Two callsigns, one build: BI4AOQ answers in Chinese and VR2WZI in English. The window's header and its title carry
# both, so a radio owner writing in either language knows who to ask.
MAINTAINER = "BI4AOQ / VR2WZI"
MAINTAINER_URL = "https://github.com/xunyuw"

VERSION_LATEST = "v26.12.25-bi4aoq"

# One dict per release: version (the tag's version), title (one line), date (ISO, published), notes (the bullets).
#
# The test builds between v26.11.4 and this one were withdrawn: each packaged a tool with a fault that made the next
# report, and their pages are gone. Their notes are folded into v26.12, which is the build a radio owner should have;
# a page that lists versions nobody can download is a page that wastes a reader's time.
RELEASES = [
    {
        "version": "v26.12.25-bi4aoq",
        "title": "YSF 房间页可以保存房间，下次一键再进",
        "title_en": "The YSF Rooms page keeps a room and joins it again with one OK",
        "date": "2026-12-11",
        "notes": [
            "新：YSF 房间页增加 **Saved room（保存的房间）** 和 **Save room（保存房间）** 两行：在房间里按 "
            "**Save room** 把房间号写进电台频率，之后按 **Saved room** 一键加入，不用再输号码",
            "电台频率编辑器的 Fusion 设置（Radio 标签）新增 **Saved room** 字段，电脑上也能填",
            "房间号存在电台频率的 Fusion 记录里；旧记录读出为「无」，写入时自动加长，不影响呼号和电台 ID",
            "固件代码有变化，10 个镜像都需要重刷；DM-1701 和 MD-UV380 仍要重烧字库和拼音表",
        ],
        "notes_en": [
            "New: the YSF Rooms page has **Saved room** and **Save room** rows: OK on **Save room** keeps the room "
            "the node is in in the codeplug, and OK on **Saved room** joins it again without typing the number",
            "The Codeplug Editor's Fusion settings on the Radio tab have the same **Saved room** field",
            "The room lives in the radio-wide Fusion record; a record written before it reads as none, and a write "
            "extends it without touching the callsign or radio ID",
            "The firmware changed, so all 10 images need a re-flash; DM-1701 and MD-UV380 still need the glyphs and "
            "pinyin tables written again",
        ],
    },
    {
        "version": "v26.12.24-bi4aoq",
        "title": "整机备份/恢复回到桌面工具，安装后自动迁移原厂电台频率",
        "title_en": "Backup and restore are in the desktop tool, and a stock radio's codeplug is migrated after the install",
        "date": "2026-12-10",
        "notes": [
            "新：窗口里的 **Back Up…** 把电台整机读成一个 `.zip`（固件和码片、含电台频率和设置的数据 flash、出厂校准），"
            "**Restore…** 把它写回；终端里是 `rfoundry backup` / `rfoundry restore`",
            "新：从原厂固件安装完成后，自动读取原厂电台频率并迁移信道、联系人、接收组列表和区域"
            "（UV380 家族和 256 KB MD 家族的原厂布局）；DM-32UV 的分页布局还没覆盖",
            "恢复会保留电台自己的 VFO 和设置区；bootloader 永不写入，失败可以重来；恢复前会先询问，"
            "因为要擦除固件",
            "备份包含电台的校准和电台频率，请妥善保管，不要外传",
            "固件代码没有变化；10 个镜像因版本号重编，已在用本固件的电台可以不重刷。Windows 和 Linux 窗口都带新按钮",
        ],
        "notes_en": [
            "New: **Back Up...** in the window reads the whole radio into a `.zip` (firmware and codec, the data flash "
            "with the codeplug and settings, the factory calibration), and **Restore...** writes it back; "
            "`rfoundry backup` / `rfoundry restore` do the same in a terminal",
            "New: after an install over the original firmware, the stock codeplug is read and its channels, contacts, "
            "RX group lists and zones are migrated (the UV380-family and 256 KB MD-family stock layouts); the DM-32UV "
            "paged layout is not covered yet",
            "A restore keeps the radio's own VFOs and settings area; the bootloader is never written, so a failed "
            "restore can be run again; it asks first because it erases the firmware",
            "A backup holds the radio's calibration and codeplug: keep it private",
            "The firmware code is unchanged; the 10 images are rebuilt for the version, so a radio already running this "
            "firmware needs no re-flash. The Windows and Linux windows both carry the new buttons",
        ],
    },
    {
        "version": "v26.12.23-bi4aoq",
        "title": "Fusion 呼号能设了；MD-UV380 波段扩到 136-260 / 370-520 MHz",
        "title_en": "A Fusion callsign is set on the radio; MD-UV380 bands widen to 136-260 / 370-520 MHz",
        "date": "2026-12-09",
        "notes": [
            "修：Fusion（C4FM）发射不带呼号。呼号取自电台频率里的 Fusion 记录，记录为空时用电台名；"
            "此前电台上没有地方设置这个记录，所以记录为空、电台名又不是呼号（中文名会被滤成空格）时，"
            "发射就没有呼号，Fusion 信道还会直接拒绝发射（提示「No callsign set」）",
            "现在「设置 > 我的电台 > DMR ID 和名称」里有 **Fusion 呼号**：这一行显示下一次发射实际会带的呼号"
            "（记录里的，否则电台名），按 OK 就能输入并写入电台频率；清空则退回使用电台名",
            "提示：打给所有人（ALL）的 C4FM 呼叫按 Yaesu 的方式走 radio ID 模式，"
            "把「Fusion 电台 ID」也设上，Yaesu 才会显示主叫",
            "改（来自上游 PR #1539）：MD-UV380 的波段表放宽到 136-260 / 370-520 MHz，收发都可。"
            "滤波器与功放是按出厂波段设计的，边缘的功率、杂散和灵敏度没有实测，发射前请按当地法规确认",
            "这一版改了固件：10 个镜像全部重编，需要重刷（MD-UV380、DM-1701 还要重烧字库和拼音表，"
            "Windows 烧录器一次完成）",
        ],
        "notes_en": [
            "Fix: a Fusion (C4FM) transmission carried no callsign. The source comes from the Fusion record in the "
            "codeplug, and from the radio name when that record is blank; nothing on the radio could set the record, so "
            "a radio with no record and a radio name that is not a callsign (a Chinese name reads as blanks in a "
            "callsign field) went out without one, and a Fusion channel refused PTT with \"No callsign set\"",
            "Settings > My radio > DMR ID and name now has **Fusion callsign**: the row shows the callsign the next over "
            "will carry (the record's, else the radio name), and OK opens the page that writes it. Clearing it goes back "
            "to the radio name",
            "Tip: a C4FM call to ALL goes in radio ID mode as a Yaesu sends it, so set **Fusion radio ID** too and the "
            "Yaesu shows the caller",
            "Changed (upstream PR #1539): the MD-UV380 band table widens to 136-260 / 370-520 MHz, receive and "
            "transmit. The filters and PA are made for the factory bands and the edges are not measured: check your "
            "rules before transmitting there",
            "This release changes the firmware: all 10 images are rebuilt and a radio needs the new one (MD-UV380 and "
            "DM-1701 also need their glyphs and pinyin tables written again; the Windows window does both in one go)",
        ],
    },
    {
        "version": "v26.12.21-bi4aoq",
        "title": "拼音：先选读音，再选字，像手机九键一样",
        "title_en": "Pinyin: pick the reading, then the character, as a phone does",
        "date": "2026-12-06",
        "notes": [
            "改：拼音输入法的横条分成两层。输入数字后先列出这些数字能拼出的**读音**（64 是 ni、mi 等；"
            "7464 是 ping、qing 等），与数字串等长的读音排最前，其余按最常用字排序；OK 打开高亮读音，"
            "横条变成它的候选字（最常用在前，左边标读音），再按 OK 就把字写进名字",
            "改：BACK 逐层退回：候选字 → 读音 → 逐位删数字 → 删名字里的字。方向键和旋钮在本页 8 项内移动，"
            "越过两端才翻页",
            "修：以前第一层按 OK 会把读音编号当成汉字写进名字",
            "这一版改了固件：10 个镜像全部重编，需要重刷（MD-UV380、DM-1701 还要重烧字库和拼音表，"
            "Windows 烧录器一次完成）",
        ],
        "notes_en": [
            "Changed: the pinyin bar is two levels. The digits now list the **readings** those keys spell (64 is ni, "
            "mi and more; 7464 is ping and qing), a reading exactly as long as the run first and the rest by their "
            "most used character; OK opens the highlighted one, the bar becomes its characters (most used first, with "
            "the reading at the left), and OK again writes the picked character into the name",
            "Changed: BACK steps back one level at a time: characters to readings, then a digit at a time, then the "
            "name's last character. The arrows and the knob walk the page's eight entries and turn the page past "
            "either end",
            "Fix: OK at the first level used to write the reading's index into the name as if it were a character",
            "This release changes the firmware: all 10 images are rebuilt and a radio needs the new one (MD-UV380 and "
            "DM-1701 also need their glyphs and pinyin tables written again; the Windows window does both in one go)",
        ],
    },
    {
        "version": "v26.12.20-bi4aoq",
        "title": "修：APRS 的间隔能选 1、2、5 分钟了",
        "title_en": "APRS: the interval reaches 1, 2 and 5 minutes again",
        "date": "2026-12-06",
        "notes": [
            "修：工具 > APRS 的「间隔」选不到 1、2、5 分钟。间隔从 10 分钟往下走到「关」时，"
            "「发送开 + PTT 后发送开 + SmartBeaconing 关 + 间隔为 0」正好等于发送方式里的 PTT，"
            "模式行当场跳成 PTT、间隔行变灰；再切回 Auto 又把间隔写回 10 分钟，所以短间隔永远到不了",
            "现在「间隔」在 1、2、5、10、15、30 分钟之间循环，30 回到 1，不再经过「关」；长按 OK 往回退，"
            "1 退回 30。要关掉自动发送，用上一行「发送方式」选关闭",
            "这一版改了固件：10 个镜像全部重编，需要重刷（上一版 v26.12.19 只改工具，这一版不是）",
        ],
        "notes_en": [
            "Fix: Tools > APRS could not set the interval to 1, 2 or 5 minutes. Stepping it down to Off made the send "
            "mode read as PTT (transmit on, after-PTT on, SmartBeaconing off and an interval of 0 is exactly that "
            "shape), so the mode row changed, the interval row went dim, and the way back to Auto wrote 10 minutes "
            "again: the shorter rates were unreachable",
            "The interval now counts 1, 2, 5, 10, 15 and 30 minutes, wrapping 30 back to 1 and never through Off; a "
            "long OK steps back, and 1 wraps to 30. Turning the beacons off is the Send mode row above it",
            "This release changes the firmware: all 10 images are rebuilt and a radio needs the new one (v26.12.19 "
            "changed the tools only, this one does not)",
        ],
    },
    {
        "version": "v26.12.19-bi4aoq",
        "title": "修订：Windows 上「烧字库」能真正写进去了",
        "title_en": "The glyph write now gets through on Windows",
        "date": "2026-12-06",
        "notes": [
            "修：v26.12.18 的「烧字库」在 Windows 上检查通过后报 "
            "stubtool: could not open port 'COM16': PermissionError(13, '拒绝访问')。prepare 读字库表时打开的调试链路"
            "没有关，Windows 的串口是独占的，stubtool 再打开同一个口就被拒绝（Linux 允许重复打开，所以一直没暴露）",
            "修：字库和拼音表两行的写入，第二行以前用 --rfoundry-enter 再「进入」一次 stub，会超时失败，"
            "结果只写了字库、没写拼音表。现在第一行进入 stub，第二行接上正在运行的 stub（--attach），"
            "端口由 stubtool 按 USB 标识自己找",
            "固件镜像与 v26.12.17 / v26.12.18 完全相同，只换烧录器，不用重刷固件",
        ],
        "notes_en": [
            "Fix: v26.12.18's \"Write the glyphs\" passed its checks on Windows and then failed with "
            "stubtool: could not open port 'COM16': PermissionError(13, 'access denied'). prepare opened the debug "
            "link to read the font table and never closed it; Windows gives a COM port to one handle at a time, so "
            "stubtool's open of the same port was refused (Linux allows the second open, which is why it went unseen)",
            "Fix: the second of the two rows (the pinyin tables) asked the stub that was already running to enter "
            "again (--rfoundry-enter) and timed out, so a DM-1701 or MD-UV380 got its glyphs and never its pinyin. "
            "The first row enters the stub; the next attaches to it (--attach), and stubtool finds its port by USB "
            "identity",
            "The firmware images are the same as v26.12.17's and v26.12.18's; only the window changed, so no radio "
            "needs a reflash",
        ],
    },
    {
        "version": "v26.12.18-bi4aoq",
        "title": "修订：「烧字库」不再报错，字形和固件的索引核对回来了",
        "title_en": "The glyph button works again, and the face is checked against the firmware",
        "date": "2026-12-06",
        "notes": [
            "修：v26.12.17 的「烧字库」每次都失败，窗口里报 TypeError: not enough arguments for format string。"
            "rfoundry prepare 在核对字库和固件时打的那行日志少了一个参数，只要电台回答了字库表就必然崩",
            "修：同一个窗口里「烧字库」可能一个字都不写。打包时只带了 cjk.bin、没带 cjk.bin.json，"
            "prepare 找不到记录就把字库从待写列表里丢掉，最后报 nothing to do。现在记录随包发布，"
            "没有记录时也照样写字库，只在日志里说明核对被跳过",
            "字形和固件的索引核对现在真的会跑：字库的 .json 里有字数和索引哈希，和电台上报的不一致就拒绝写入，"
            "避免把另一版固件的字库写进去、每个字都画错",
            "固件镜像与 v26.12.17 完全相同，只是工具修好了；已经刷过 v26.12.17 的电台不用重刷固件，"
            "装上本版的烧录器点「烧字库」即可",
        ],
        "notes_en": [
            "Fix: v26.12.17's \"Write the glyphs\" failed every time with TypeError: not enough arguments for format "
            "string. The line rfoundry prepare prints when it compares the face with the firmware had one argument "
            "fewer than its format slots, so any radio that answered with its font table crashed it",
            "Fix: the same button could write nothing at all. The pack carried cjk.bin without cjk.bin.json, and "
            "prepare dropped a font blob that had no record, ending in \"nothing to do\". The record now ships with "
            "the window, and a blob without one is still written with a note that the check was skipped",
            "The face is now really checked against the firmware's index: the .json carries the character count and "
            "the index hash, and a mismatch refuses the write instead of putting another build's glyphs on the radio, "
            "where every character would draw wrong",
            "The firmware images are the same as v26.12.17's; only the tools changed. A radio already on v26.12.17 "
            "needs no reflash: install this window and press \"Write the glyphs\"",
        ],
    },
    {
        "version": "v26.12.17-bi4aoq",
        "title": "全型号中文镜像，烧录窗口同时写入拼音表",
        "title_en": "Chinese on every radio, and the window writes the pinyin tables",
        "date": "2026-12-06",
        "notes": [
            "所有带屏幕的型号现在都发布中文镜像：MD-380（UHF 和 VHF）、DM-32UV、DB25-D PRO、DM-1801 Pro、"
            "MD-9600，加上原来的 DM-1701 和 MD-UV380（5 W 和 10 W）。RT10 没有屏幕，不在此列",
            "修：图形烧录器的「烧字库」以前只写字库、不写拼音表，DM-1701 和 MD-UV380 装完后中文能显示、"
            "但拼音输入是坏的。现在一步写入字库和拼音表（rfoundry prepare），并去掉只写字库的做法",
            "字库随屏幕走：160/240 px 的屏幕用 12 像素字库，128x64 的屏幕用 8 像素字库，布局一行都不用挪；"
            "每台中文镜像都带完整 7447 字，任何名字都不会画成方框",
            "MD-380、DB25-D PRO、DM-1801 Pro 的字库和拼音都在镜像里，刷完即用，不再需要数据 flash 那一步",
            "DM-32UV 和 MD-9600 放不下拼音表，发布镜像里没有拼音输入（名字在电脑上编），"
            "其它功能各让出一项：DM-32UV 关卫星跟踪、SNMP、mDNS，MD-9600 关热点和卫星跟踪",
            "发布脚本把中文参数也传给衍生镜像，MD-380 VHF 和 MD-UV380 10 W 不再出现英文镜像",
            "Windows 包：烧录器带本版全部 10 个镜像和拼音表；「烧字库」按钮在中文镜像上一步写两行",
        ],
        "notes_en": [
            "Every radio with a display now releases a Chinese image: the MD-380 (UHF and VHF), DM-32UV, "
            "DB25-D PRO, DM-1801 Pro and MD-9600, beside the DM-1701 and MD-UV380 (5 W and 10 W). The RT10 has no "
            "display and is not part of this",
            "Fix: the flasher window's \"Write the glyphs\" wrote the glyph row only, never the pinyin tables, so a "
            "DM-1701 or MD-UV380 drew Chinese but had dead pinyin entry. It now writes both rows in one step "
            "(rfoundry prepare), and the glyph-only path is gone",
            "The face follows the panel: 12 px on the 160 and 240 px screens, 8 px on a 128x64 one, so no line moves; "
            "every Chinese image carries the whole 7447-character set and no name draws a box",
            "The MD-380, DB25-D PRO and DM-1801 Pro carry the face and the pinyin tables in the image: flash it and "
            "Chinese works, with no data-flash step",
            "The DM-32UV and MD-9600 have no room for pinyin in the release image (names are typed in a codeplug); "
            "each gives up one more feature for the face: satellite tracking, SNMP and mDNS on the DM-32UV, the "
            "hotspot and satellite tracking on the MD-9600",
            "The release script passes the Chinese words to a build option's image too, so the MD-380 VHF and the "
            "MD-UV380 10 W no longer come out English",
            "Windows pack: the flasher carries all 10 images and the pinyin tables; \"Write the glyphs\" writes both "
            "rows in one step on a Chinese image",
        ],
    },
    {
        "version": "v26.12.16-bi4aoq",
        "title": "双守模式下 YSF 信道显示成 P25 的修复",
        "title_en": "A YSF channel in dual watch said P25",
        "date": "2026-12-05",
        "notes": [
            "修：双守模式下，YSF 信道的模式显示成 P25（D-STAR 也是）。现在状态条、双守面板和 B 选择列表按信道"
            "类型显示：YSF、DV、P25、NXDN 等，和 Home 一致",
            "这类信道的记录只是 DMR 占位记录，以前从它推断模式就落到了 P25；现在按类型映射",
            "双守下这类信道也不再显示音调/带宽行（由各自的引擎控制静噪）",
            "Windows 包：图形烧录器带本版全部 10 个型号的镜像（含 MD-380 VHF、MD-UV380 10 W），"
            "并支持「自定义固件…」选择任意 .bin",
        ],
        "notes_en": [
            "Fix: in dual watch, a YSF channel showed P25 as its mode (a D-STAR one did too). The status strip, "
            "the panes and the B picker now show the kind's short name as Home does: YSF, DV, P25, NXDN",
            "The record under such a channel is a DMR stand-in, and deriving the mode from it fell back to P25; "
            "the kind now picks the mode",
            "These channels also show no tone or width row in dual watch: their engine opens the squelch",
            "Windows pack: the flasher carries all 10 radios of this release (including the MD-380 VHF and the "
            "MD-UV380 10 W) and takes any .bin through \"Firmware file...\"",
        ],
    },
    {
        "version": "v26.12.15-bi4aoq",
        "title": "APRS 菜单数字键选错行",
        "title_en": "APRS menu: a digit picked the wrong row",
        "date": "2026-12-05",
        "notes": [
            "修：工具 > APRS 里按数字键选行时，从第 6 行起选中的行和改动的行错开一位。按 6 改的是“智能信标”，"
            "按 7 改的是“间隔”",
            "原因是菜单里的行号按配置跳过了一些项（没有 AFSK 时没有 SSID 行），代码却按下标去对应设置项。"
            "现在数字键改的就是屏幕上标着这个数字的那一行",
        ],
        "notes_en": [
            "Fix: in Tools > APRS, picking a row by its number changed the row above it from the sixth row on. 6 "
            "stepped SmartBeaconing and 7 stepped the interval",
            "The list skips rows a build does not have (no SSID row without AFSK), and the code matched the list "
            "position against the wrong ids. A digit now changes the row it numbers on screen",
        ],
    },
    {
        "version": "v26.12.14-bi4aoq",
        "title": "APRS 定时发送增加 15 分钟",
        "title_en": "A 15-minute APRS beacon interval",
        "date": "2026-12-05",
        "notes": [
            "修：工具 > APRS 的间隔列表从 10 分钟直接跳到 30 分钟，漏了 15 分钟。现在依次是 关、1、2、5、10、"
            "15、30 分钟",
            "已保存的间隔不受影响；只改了菜单里的选择",
        ],
        "notes_en": [
            "Fix: the Tools > APRS interval list went from 10 minutes straight to 30, with no 15 in between. The "
            "choices are now Off, 1, 2, 5, 10, 15 and 30 minutes",
            "A saved interval is not affected; only the menu's choices changed",
        ],
    },
    {
        "version": "v26.12.13-bi4aoq",
        "title": "双守下 YSF 模式发送修复",
        "title_en": "YSF transmit fixed in dual watch",
        "date": "2026-12-05",
        "notes": [
            "修：在普通信道上用 Mode 键临时切到 YSF，再开双守；接收机换到另一路再回来后 YSF 引擎没有启动，"
            "PTT 实际发出去的是 FM 语音。现在临时切换的模式和它的标签一起保留",
            "标成 YSF 的信道本来就不受影响；只有“临时切到 YSF”的信道会出现这个问题",
        ],
        "notes_en": [
            "Fix: a channel switched to YSF for now with the Mode key, watched in dual watch, came back without its "
            "Fusion tag: the YSF engine did not start and PTT sent FM voice. The tag is now kept with the mode",
            "A channel stored as a YSF one was not affected; only a mode chosen for now was",
        ],
    },
    {
        "version": "v26.12.12-bi4aoq",
        "title": "APRS 位置面板：短屏罗盘与完整坐标；调试链路中文名",
        "title_en": "APRS position panels on short screens, and Chinese names over the debug link",
        "date": "2026-12-04",
        "notes": [
            "160×120 屏幕（DM-1701，左右各 5 px 安全区）的 APRS 位置弹窗和台站页面也画罗盘和呼号大字；"
            "方位词过长时自动缩小，两个坐标分两行完整显示",
            "文档和网站上的 APRS 位置截图现在按双方坐标计算距离和方向，不再显示固定的 18.5 km、正北",
            "调试链路读到的区域名、信道名按 UTF-8 解码，中文名不再显示成问号",
            "新增 tools/zone_order.py：通过调试链路读出一个分区里信道的实际顺序",
        ],
        "notes_en": [
            "The APRS position popup and a station's page on 160x120 panels (DM-1701, 5 px inset each side) draw "
            "the compass rose and the large callsign; a long compass word drops a size, and both coordinates "
            "stay whole",
            "The APRS position screenshots now measure the range and way from the coordinates instead of a fixed "
            "18.5 km at north",
            "Region and channel names read over the debug link decode as UTF-8, so Chinese names no longer come "
            "out as question marks",
            "New tools/zone_order.py: reads a zone's channel order over the debug link",
        ],
    },
    {
        "version": "v26.12.11-bi4aoq",
        "title": "拼音输入、关热点、MD-UV380 关 Voice FR",
        "title_en": "Pinyin input, no hotspot, and Voice FR off on the MD-UV380",
        "date": "2026-12-03",
        "notes": [
            "中文固件带上拼音输入法：名字输入框里按数字键打拼音，横条里选字，用的是数据 flash 里的 32 KB 拼音表",
            "热点（MMDVM）两台都关：手持机是在空中用，那块 RAM 给了拼音",
            "MD-UV380 的 Fusion Voice FR（VW）先关掉，释放 3,964 B RAM（发布版 RAM 余量从 620 B 到 4,908 B）",
            "MD-380 的卫星跟踪保持开启",
            "烧录时除了字库，还要写拼音表：rfoundry prepare 或窗口的「烧字库」会一起做",
        ],
        "notes_en": [
            "Pinyin input in the Chinese build: number keys spell the reading in a name field, and the bar above "
            "offers the characters; the tables are 32 KB in the data flash",
            "The hotspot is off on both radios: a handheld is on the air, and that RAM is pinyin's now",
            "Voice FR (VW) is off on the MD-UV380 for now, freeing 3,964 B of RAM (the release image goes from "
            "620 B of margin to 4,908 B)",
            "The MD-380 keeps satellite tracking",
            "The glyph step writes the pinyin tables too: rfoundry prepare, or the window's glyph button",
        ],
    },
    {
        "version": "v26.12.10-bi4aoq",
        "title": "MD-UV380 默认构建的 RAM 修复",
        "title_en": "The MD-UV380 default build fits its RAM again",
        "date": "2026-12-03",
        "notes": [
            "修：MD-UV380 的默认构建（英文、卫星跟踪开）打开房间后 RAM 超出 380 字节，链接失败",
            "房间改为发布配置显式打开（中文构建，卫星跟踪关：130,448/131,068，剩 620 字节）",
            "v26.12.8 的自动发布在文档检查处失败：开关表更新了，同一文件里的\"在电台验证过\"表漏了一格",
            "固件和工具与 v26.12.8 完全相同；已经装了 v26.12.8 的电台不用重刷",
            "v26.12.8 的改动：YSF 房间改名、Room 快捷键直达、中文名上限 5 字、rfoundry log 修复",
        ],
        "notes_en": [
            "Fix: the MD-UV380 default build (English, satellite tracking on) went 380 bytes over its RAM with the rooms on, so it did not link",
            "The rooms are now opened by the release configuration (the Chinese build, satellite tracking off: 130,448 of 131,068, 620 B free)",
            "v26.12.8's automated release failed at the generated-docs check: the feature table was updated, and the "
            "'checked on each radio' table in the same file missed one cell",
            "The images and tools are identical to v26.12.8; a radio already on v26.12.8 needs no reflash",
            "What v26.12.8 changed: YSF Rooms renamed, the Room tile opens it, five Chinese characters per name, and "
            "rfoundry log works again",
        ],
    },
    {
        "version": "v26.12.8-bi4aoq",
        "title": "YSF 房间、Room 快捷键直达、中文名上限、读日志修复",
        "title_en": "YSF Rooms, the Room tile opens it, the Chinese name limit, and a working log tool",
        "date": "2026-12-03",
        "notes": [
            "Tools 里的「房间」改名为「YSF 房间」，页面第一行是「通话对象」（以前 Room 快捷键编辑的就是它）",
            "快捷键 6（Room）在 C4FM 信道上直接打开这个页面；不在 C4FM 时这条菜单变灰，按了只提示需要 C4FM 信道",
            "信道名、联系人名、区域名最多 16 字节：5 个中文或 16 个英文。以前允许输 8 个中文，第 6 个会被切半个字",
            "修复：rfoundry log --save 报 \"'list' object cannot be interpreted as an integer\"，读不到崩溃日志",
            "MD-UV380 的 Wires-X 房间仍然在构建里（中文构建剩余约 600 字节 RAM）",
        ],
        "notes_en": [
            "The Tools page's \"Rooms\" is now \"YSF Rooms\", and its first row is \"Talk to\" (what the Room tile used "
            "to edit)",
            "Quick tile 6 (Room) opens that page on a C4FM channel; off one the row is dimmed and says a Fusion "
            "channel is needed",
            "Channel, contact and zone names stop at 16 bytes: five Chinese characters or sixteen Latin ones. The "
            "editor used to accept eight Chinese, and the sixth was cut mid-character",
            "Fix: \"rfoundry log --save\" failed with \"'list' object cannot be interpreted as an integer\", so the "
            "crash log could not be read at all",
            "The MD-UV380 keeps the Wires-X rooms in its build (about 600 bytes of RAM left in the Chinese build)",
        ],
    },
    {
        "version": "v26.12.6-bi4aoq",
        "title": "修发布流程第二步（固件和工具同 v26.12.4）",
        "title_en": "Second release-build fix (same images and tools as v26.12.4)",
        "date": "2026-12-02",
        "notes": [
            "v26.12.5 的自动发布在 MD-UV380 打包时停下：发布脚本把编译选项当成固件开关传给了打包程序",
            "固件和工具与 v26.12.4 完全相同；已经装了 v26.12.4 的电台不用重刷",
        ],
        "notes_en": [
            "v26.12.5's automated release stopped while packaging the MD-UV380: the release script handed a compiler "
            "setting to the packaging tool as if it were a firmware switch",
            "The images and tools are identical to v26.12.4; a radio already on v26.12.4 needs no reflash",
        ],
    },
    {
        "version": "v26.12.5-bi4aoq",
        "title": "修整发布流程（v26.12.4 的镜像和工具相同）",
        "title_en": "Release build fix (same images and tools as v26.12.4)",
        "date": "2026-12-02",
        "notes": [
            "v26.12.4 的自动发布在打包后失败：发布脚本把中文构建选项当成了固件构建选项，发布文件没能挂上去",
            "固件和工具与 v26.12.4 完全相同，只是发布流程修好了；已经装了 v26.12.4 的电台不用重刷",
            "改动仍是：MD-UV380 的 SK1 短按切 VFO、长按监听；烧字库能写入并自动重启",
        ],
        "notes_en": [
            "v26.12.4's automated release failed after packaging: the release script passed the Chinese build "
            "settings as if they were firmware build options, so the files were never attached",
            "The images and tools are identical to v26.12.4; only the release process is fixed, so a radio already "
            "on v26.12.4 needs no reflash",
            "The changes themselves stay: MD-UV380 SK1 press VFO / hold listen, and the glyph write that enters the "
            "stub and resets the radio when done",
        ],
    },
    {
        "version": "v26.12.4-bi4aoq",
        "title": "SK1 短按切 VFO、长按监听，烧字库修好",
        "title_en": "SK1: press for the VFO, hold to listen; the glyph write works",
        "date": "2026-12-02",
        "notes": [
            "MD-UV380 的 SK1：短按在频道和 VFO 之间切换，按住是监听（FM 开静噪，DMR 收全部通话组），松手即停",
            "复制到 VFO 移到快捷菜单（* 4）",
            "修：烧字库报「stub's USB port did not come back within 20 s」——命令没让工具通过调试链路加载 stub",
            "修：烧完字库后电台卡在烧录界面、关机无效、只能扣电池——stub 没有电源开关，现在写完会自动复位回固件",
        ],
        "notes_en": [
            "MD-UV380 SK1: a press goes between the channel and the VFO, a hold listens (squelch open on FM, every "
            "talkgroup on DMR) and stops when you let go",
            "Copy to VFO moved to the quick settings (* 4)",
            "Fix: the glyph write ended in \"the stub's USB port did not come back within 20 s\" - the command never "
            "told the tool to load the stub over the debug link",
            "Fix: after the write the radio hung on the flashing screen, ignored the power switch and needed a battery "
            "pull - the stub has no power switch, so the write now resets the radio back into its firmware",
        ],
    },

    {
        "version": "v26.12.3-bi4aoq",
        "title": "监听键按住才监听、红键能打断通话、中文全字库",
        "title_en": "Monitor while held, BACK stops a call, and the full Chinese face",
        "date": "2026-12-02",
        "notes": [
            "监听键改成按住才监听：按住时收听全部通话组，一松手就回到本信道，不再一按就一直是开着的",
            "快捷菜单 * 5 仍然是开关式：想一直开着数字监听就用它，或设置里的「新信道默认监听」",
            "设置 > 通话与收听 底部新加只读的「当前数字监听」，和状态栏的 MON 一致：以前那行只是默认值，显示「关」时电台其实在监听",
            "MD-UV380 的 SK1 改回监听键：它原本被设成 VFO/复制到 VFO，和其它所有机型、所有文档都不一致",
            "正在通话时短按红键现在会停止这通电话（提示「通话已停止」），这串语音不会再自动接着放",
            "修：有人说话时短按变成长按（红键不回上一级、SK1 执行了长按功能）——按键扫描被显示总线拖慢时，已经松开的键被当成长按",
            "修：DM-1701/MD-UV380 的中文构建必定带完整字库：7447 个 GB2312 字，任何信道名、联系人、输入的文字都不再出现方框",
            "以前只支持 806 个字（词条和地名表里的），其它字会画方框；现在关掉完整字库会直接构建失败，不会悄悄出个残字库版本",
        ],
        "notes_en": [
            "The monitor key is now hold-to-listen: hold it to hear every talkgroup, let go and the channel's own talkgroup is back. It no longer stays on from one press",
            "Quick tile * 5 is still the latch: use it, or Settings > Monitor new channel, to keep digital monitor on",
            "Settings > Talk & listen has a read-only \"Digital monitor now\" row at the bottom, matched to the strip's MON: the old row was only a default, and said Off while the radio heard all",
            "The MD-UV380's SK1 is the Monitor key again: it had been VFO / Copy to VFO, against every other radio and every document",
            "Pressing BACK while a call plays now stops it (\"Call stopped\"): the rest of that transmission is not played again",
            "Fix: a short press became a long one while someone was talking (BACK did not go back, SK1 ran its long action) - a key already released was taken for a long press when the key scan was held up by the display bus",
            "Fix: Chinese builds of the DM-1701 and MD-UV380 always carry the full face now: all 7447 GB2312 characters, so no channel name, contact or typed message draws a box",
            "It used to cover 806 characters (the catalogs' and the names list); anything else drew a box. Turning the full face off is now a build error rather than a silent half-font image",
        ],
    },

    {
        "version": "v26.12.2-bi4aoq",
        "title": "烧录工具现在有英文界面",
        "title_en": "The flasher now speaks English",
        "date": "2026-12-01",
        "notes": [
            "以前界面全是中文：英文系统的用户拿到工具看不懂。现在按系统语言自动选中文或英文",
            "英文系统的用户：更新日志、进 bootloader 的步骤、所有提示和对话框都是英文",
            "想手动切换：加 --lang zh 或 --lang en 启动",
            "固件和上一版相同，只换工具",
        ],
        "notes_en": [
            "Every word in the window used to be Chinese: a radio owner on an English system could not read the tool",
            "The window now follows the system's language, English or Chinese",
            "To force one: start it with --lang en or --lang zh",
            "The firmware is the same as the last build: only the tool changed",
        ],
    },

    {
        "version": "v26.12.1-bi4aoq",
        "title": "修：点「烧字库」报 error: give PORT",
        "date": "2026-11-30",
        "notes": [
            "点「烧字库」时工具报「rfoundry-flasher-...exe: error: give PORT」，字库写不进去",
            "原因：写字的底层程序需要一个串口参数，界面没有传；现在界面会传上它刚探到的那个口，"
            "命令行不指定 --port 时也会自己找",
            "找不到正在运行 RadioFoundry 的电台时，会直接说清楚要先开机连线上，而不是甩一句 give PORT",
            "固件和上一版完全相同，已经在用 v26.12 的电台不用重刷，只换工具",
        ],
        "title_en": "Fix: \"Write the glyphs\" ended in error: give PORT",
        "notes_en": [
            "Pressing the glyph button ended in \"rfoundry-flasher-...exe: error: give PORT\" and the glyphs were not written",
            "The tool that writes them takes the serial port as its one argument and the window never passed one; the window now passes the port it just probed, and the command line finds the radio itself when --port is absent",
            "With no radio running RadioFoundry it says to switch the radio on and connect the cable, instead of give PORT",
            "The firmware is the same as the last build: a radio on v26.12 needs only the new tool",
        ],
    },
    {
        "version": "v26.12-bi4aoq",
        "title": "四个型号、全量中文、图形烧录工具（正式版）",
        "date": "2026-11-30",
        "notes": [
            "第一个可以放心发出去的版本：测试期间的几版各有一个工具故障，都已修好并合并到这里",
            "图形烧录工具：固件装在程序里，双击就能刷，不用命令行、不用装 Python",
            "四个型号：DM-1701、MD-UV380、MD-380、MD-9600（共用 USB 标识，界面上要选对型号）",
            "DM-1701 和 MD-UV380 支持全量中文：刷完固件后点「烧字库」写进 176 KB 字库，7447 个 GB2312 字",
            "Fusion（YSF）：DN 语音、呼号、DG-ID、房间号；DM-1701 默认开启",
            "APRS：接收时静噪关闭也能解码、听到的电台列表、位置面板区分 APRS 与 DMR 来源",
            "Fusion 有了自己的电台 ID（设置 > 我的电台），发起的呼叫不再借用码片呼号",
            "让电台进 bootloader 的步骤是中文弹窗，点「确定」后才开始倒计时",
            "选错型号的原厂固件会被当场拒绝，并说明该用哪一个",
            "电台连上了却没有串口时，会读出 Windows 绑的驱动并说明怎么改（附 check-usb.ps1 自查）",
            "刷写成功后不再误报「刷写失败」",
        ],
        "title_en": "Four radios, full Chinese, the desktop flasher (first release)",
        "notes_en": [
            "The first build worth handing to someone else: each test build in between had a fault in the tool, all fixed here",
            "The windowed flasher: the firmware is inside it, double-click to flash, no command line and no Python",
            "Four radios: DM-1701, MD-UV380, MD-380, MD-9600 (one USB identity, so the model is chosen in the window)",
            "DM-1701 and MD-UV380 take the full Chinese face: after flashing, \"Write the glyphs\" puts 176 KB and 7447 GB2312 characters into the data flash",
            "Fusion (YSF): DN voice, callsign, DG-ID, room number; on by default on the DM-1701",
            "APRS: decoding with the squelch shut, the stations-heard list, and a position panel that says APRS or DMR",
            "Fusion has a radio ID of its own (Settings > My radio), so a call no longer borrows the codec's callsign",
            "The bootloader steps are a dialog, and the countdown starts after OK",
            "A stock file for the wrong model is refused on the spot, with the right file named",
            "A radio on the cable with no serial port is named as such, with the driver fix (check-usb.ps1 diagnoses it)",
            "A good flash is no longer reported as failed",
        ],
    },
    {
        "version": "v26.11.4-bi4aoq",
        "title": "开机屏幕等核心就绪",
        "date": "2026-11-29",
        "notes": [
            "开机屏幕不再固定 1 秒：等电台核心跑完第一次 poll 才进主界面",
            "修：第一屏信道不对、刚开机按 PTT 提示 DMR modem not running",
            "修：刷写报 needs its 1024-byte key——工具现在先读并保存引导程序密钥再刷",
            "修：烧字库报 unrecognized arguments: --yes",
            "修：图形工具双击闪退",
        ],
        "title_en": "The boot splash waits for the radio core",
        "notes_en": [
            "The splash is no longer a fixed second: it stays until the core has run its first poll",
            "Fix: the first screen showed the wrong channel, and an early PTT said DMR modem not running",
            "Fix: flashing stopped at needs its 1024-byte key; the tool now reads and saves the key first",
            "Fix: Write the glyphs failed with unrecognized arguments: --yes",
            "Fix: the windowed tool vanished at start-up",
        ],
    },
    {
        "version": "v26.11.3-bi4aoq",
        "title": "四个型号、全量中文、图形烧录工具",
        "date": "2026-11-29",
        "notes": [
            "图形烧录工具支持四个型号",
            "全量 GB2312 字库 7447 字，写进数据 flash",
            "修：release.py 用默认配置生成清单，带中文的镜像被写成「中文关闭」",
        ],
        "title_en": "Four radios, the full Chinese face, the desktop flasher",
        "notes_en": [
            "The windowed flasher covers four radios",
            "The full GB2312 face, 7447 glyphs, goes into the data flash",
            "Fix: release.py wrote the board's default switches, so a Chinese image was described as one with Chinese off",
        ],
    },
    {
        "version": "v26.11.2-bi4aoq",
        "title": "DM-1701：Fusion + 中文",
        "date": "2026-11-29",
        "notes": [
            "DM-1701 默认开启 Fusion（YSF）",
            "中文界面（约 800 个界面用字，字形编在镜像里）",
            "第一个图形烧录工具",
        ],
        "title_en": "DM-1701: Fusion and Chinese",
        "notes_en": [
            "Fusion (YSF) is on by default on the DM-1701",
            "A Chinese UI (about 800 UI characters, the glyphs in the image)",
            "The first windowed flasher",
        ],
    },
    {
        "version": "v26.11-bi4aoq",
        "title": "第一个 fork 构建",
        "date": "2026-11-27",
        "notes": [
            "在 RadioFoundry v26.11 之上的第一个非官方构建",
        ],
        "title_en": "The first fork build",
        "notes_en": [
            "The first unofficial build on RadioFoundry v26.11",
        ],
    },
]


# The releases that were withdrawn: their tools were broken or too old, and their pages are gone. The changelog still
# lists what they changed — that history is what a tester reads — but it links the releases list instead of a page that
# answers 404. Everything before v26.12 is in it, the test builds between v26.11.4 and this one included.
WITHDRAWN = {"v26.11-bi4aoq", "v26.11.2-bi4aoq", "v26.11.3-bi4aoq", "v26.11.4-bi4aoq"}
RELEASES_URL = REPO + "/releases"


def release_url(version):
    """The page for a version: its release, or the releases list when it was withdrawn (WITHDRAWN) or never had one."""
    tag = version if "-" in version else "%s-bi4aoq" % version
    if tag in WITHDRAWN:
        return RELEASES_URL
    return "%s/releases/tag/%s" % (REPO, tag)


def current():
    """The entry for the version this pack was built as, else the newest one listed."""
    for r in RELEASES:
        if r["version"] == VERSION_LATEST:
            return r
    return RELEASES[0] if RELEASES else None


def check_version(version):
    """Why the changelog does not cover the version being packaged, or None. package.py refuses on a non-None answer:
    a release built without its notes would open on a page that ends at the previous version."""
    if not version:
        return None
    if any(r["version"] == version for r in RELEASES):
        return None
    return ("tools/flasher_gui/flasher_gui/changelog.py has no notes for %s: add the release's entry and set "
            "VERSION_LATEST, so the window's release page names the version it carries (newest: %s)"
            % (version, RELEASES[0]["version"] if RELEASES else "none"))


def as_text(entry, width=78):
    """One release as the plain text the log pane shows: title, version, date, bullets, in the window's language.

    An entry carries its notes in Chinese; title_en and notes_en are the same in English, for a system that is not in
    Chinese. A note with no English falls back to the Chinese rather than showing nothing, so a release added without
    its translation is still readable."""
    import textwrap
    from .strings import LANG, S
    zh = LANG == "zh"
    title = entry["title"] if zh else entry.get("title_en") or entry["title"]
    notes = entry["notes"] if zh else entry.get("notes_en") or entry["notes"]
    lines = ["%s  %s" % (entry["version"], title), S("release.published", entry["date"]), ""]
    for n in notes:
        lines += textwrap.wrap(n, width, initial_indent="  - ", subsequent_indent="    ")
    url = release_url(entry["version"])
    lines += ["", url]
    if entry["version"] in WITHDRAWN:
        lines += [S("release.withdrawn")]
    return "\n".join(lines)


def all_text(width=78):
    """Every release, newest first, separated by a rule: what the page shows before anything is selected."""
    return ("\n\n" + "-" * width + "\n\n").join(as_text(r, width) for r in RELEASES)


def tree_root():
    """The checkout this file is in, for a developer running it unpackaged (package.py embeds the module anyway)."""
    here = os.path.abspath(__file__)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here))))
