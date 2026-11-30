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
MAINTAINER = "BI4AOQ"
MAINTAINER_URL = "https://github.com/xunyuw"

VERSION_LATEST = "v26.11.9-bi4aoq"

# One dict per release: version (the tag's version), title (one line), date (ISO, published), notes (the bullets).
RELEASES = [
    {
        "version": "v26.11.9-bi4aoq",
        "title": "修：固件刷好了却报「刷写失败」",
        "date": "2026-11-30",
        "notes": [
            "上一版的镜像里记的是 git unknown（打包时树上没有 .git），清单里写的却是真实提交号，"
            "刷完后校验对不上，于是报「刷写失败」——其实固件写进去了、也校验过、电台正常重启",
            "现在镜像里记的是真实提交号；万一再遇到 unknown，只警告不判失败",
            "只有电台报的是另一个真实构建时才算失败——那才是真的刷错了",
            "修：MD-380 构建不过（station_call 的声明被 CONFIG_APRS_RX 包住了）",
        ],
    },
    {
        "version": "v26.11.8-bi4aoq",
        "title": "修：「在数据线上，但没有串口」的提示指错了地方",
        "date": "2026-11-30",
        "notes": [
            "上一版让你去找「带警告标记的设备」，但 Zadig 把 WinUSB 装到 1FC9:0094 时，设备管理器里是正常的、没有感叹号",
            "现在会读出 Windows 实际绑的驱动：是 WinUSB 就直接告诉你「驱动装上了但装错了」，并给出卸载重装的步骤",
            "正确的做法：设备管理器 → 那个设备 → 卸载 → 勾「删除此设备的驱动程序」→ 拔插，Windows 会装成 USB 串行设备",
        ],
    },
    {
        "version": "v26.11.7-bi4aoq",
        "title": "修：「电台在数据线上但没有串口」，和一闪而过的弹框",
        "date": "2026-11-30",
        "notes": [
            "新电脑上电台开着、驱动看着也装了，工具却说「未找到」：Windows 没给 1FC9:0094 绑串口驱动，"
            "设备在 USB 上看得见、却没有 COM 号。现在会直接说「在数据线上，但没有串口」，并给出装驱动的路径",
            "检查电台时如果程序出错，不再无声消失：错误会写进 flasher-crash.txt 并弹窗显示",
            "给错型号的原厂文件、bootloader 步骤弹窗等上一版的改动都在",
        ],
    },
    {
        "version": "v26.11.6-bi4aoq",
        "title": "修：工具总是显示「电台未找到」",
        "date": "2026-11-29",
        "notes": [
            "v26.11.5 的 exe 没带 USB 依赖（pyusb、libusb、pyserial），所以它永远查不到电台——"
            "窗口里的「未找到」其实是程序缺东西，不是你没插好",
            "这一版把 USB 依赖打进包里；打包脚本以后缺依赖会直接拒绝打包，不会再生出这样的包",
            "检查失败和真的没电台现在分开显示：前者红色「无法检查」，后者黄色「未找到」并给你进 bootloader 的步骤",
        ],
    },
    {
        "version": "v26.11.5-bi4aoq",
        "title": "界面里的版本更新，和给错型号的原厂文件",
        "date": "2026-11-29",
        "notes": [
            "新增「更新日志」页：每个版本改了什么、对应哪个 GitHub 发布页，都在窗口里",
            "给错型号的原厂固件现在直接拒绝，并说明该用哪个文件，不再等到「needs its 1024-byte key」",
            "错误信息不再把另一个型号的文件说成本机的固件",
            "电台状态按颜色区分：可以刷（绿）、需要处理（黄）、不能刷（红）",
            "型号下拉框直接显示版本号和 git 短哈希；窗口可以自由缩放",
        ],
    },
    {
        "version": "v26.11.4-bi4aoq",
        "title": "开机屏幕等核心就绪",
        "date": "2026-11-29",
        "notes": [
            "开机屏幕不再固定 1 秒：等电台核心跑完第一次 poll 才进主界面（DM-1701 至少 2.5 秒，最多 8 秒）",
            "修：第一屏信道不对、刚开机按 PTT 提示 DMR modem not running",
            "修：刷写报 needs its 1024-byte key——工具现在先读并保存引导程序密钥再刷",
            "修：烧字库报 unrecognized arguments: --yes，并且包里补上了 stubtool",
            "修：图形工具双击闪退（'NoneType' object has no attribute 'isatty'）",
        ],
    },
    {
        "version": "v26.11.3-bi4aoq",
        "title": "四个型号、全量中文、图形烧录工具",
        "date": "2026-11-29",
        "notes": [
            "图形烧录工具支持 DM-1701、MD-UV380、MD-380、MD-9600（四者共用同一个 USB 标识，所以先选型号）",
            "全量 GB2312 字库 7447 字，写进数据 flash：刷完固件后点「烧字库」",
            "修：release.py 用默认配置生成清单，带中文的镜像被写成「中文关闭」",
            "修：字库生成器把全量表误写进内嵌形态，DM-1701 中文版超出应用区 158 KB",
        ],
    },
    {
        "version": "v26.11.2-bi4aoq",
        "title": "DM-1701：Fusion + 中文",
        "date": "2026-11-29",
        "notes": [
            "DM-1701 默认开启 Fusion（YSF）：DN 语音、呼号、DG-ID、房间号",
            "中文界面（约 800 个界面用字，字形编在镜像里）",
            "第一个图形烧录工具：固件装在程序里，双击就能刷",
            "Fusion 在这台电台上还没有实测",
        ],
    },
    {
        "version": "v26.11-bi4aoq",
        "title": "第一个 fork 构建",
        "date": "2026-11-27",
        "notes": [
            "在 RadioFoundry v26.11 之上的第一个非官方构建",
            "APRS 发送、雷达页、听到的电台列表",
        ],
    },
]


# The releases that were withdrawn: their tools were broken or too old, and the pages are gone. The changelog still
# lists what they changed — that history is what a tester reads — but it links the releases list instead of a page that
# now answers 404.
WITHDRAWN = {"v26.11-bi4aoq", "v26.11.2-bi4aoq", "v26.11.3-bi4aoq", "v26.11.4-bi4aoq",
             "v26.11.5-bi4aoq", "v26.11.6-bi4aoq", "v26.11.7-bi4aoq", "v26.11.8-bi4aoq"}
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
    """One release as the plain text the log pane shows: title, version, date, bullets."""
    import textwrap
    lines = ["%s  %s" % (entry["version"], entry["title"]), "发布：%s" % entry["date"], ""]
    for n in entry["notes"]:
        lines += textwrap.wrap(n, width, initial_indent="  - ", subsequent_indent="    ")
    url = release_url(entry["version"])
    lines += ["", url]
    if entry["version"] in WITHDRAWN:
        lines += ["（这个发布已从仓库删除，改动记录保留在这里）"]
    return "\n".join(lines)


def all_text(width=78):
    """Every release, newest first, separated by a rule: what the page shows before anything is selected."""
    return ("\n\n" + "-" * width + "\n\n").join(as_text(r, width) for r in RELEASES)


def tree_root():
    """The checkout this file is in, for a developer running it unpackaged (package.py embeds the module anyway)."""
    here = os.path.abspath(__file__)
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(here))))
