<!-- SPDX-License-Identifier: MIT -->

# 安装

**桌面烧录器**用于安装和更新 RadioFoundry。每个发行版页面提供同一个窗口的两个构建：Windows 工具包
（`rfoundry-multi-<version>-windows.zip`）和 Linux 窗口（`rfoundry-flasher-multi-<version>-linux-x86_64`）。
两者都带该发行版的全部镜像、中文字库和拼音表，并通过 USB 写入。它们读取的内容不会离开你的电脑，也不会改动
电台的校准。

命令行工具 **rfoundry** 也在发行版中，可在终端完成同样的工作。它是进阶选项：用于脚本、窗口无法运行的系统，
或本地构建（[进阶：命令行 rfoundry](#advanced-rfoundry-on-the-command-line)）。

项目网站不再提供网页安装器。网站的“安装”页只是这些下载的入口，浏览器里没有要安装的东西。

各机型之间的差异（原厂固件文件、进入引导程序的按键、安装路径）见[电台参考](23-radios.md)中你的电台的“安装”一节。
仍运行厂商原厂固件、且有迁移章节的电台，见[从原厂固件迁移](README.md#moving-from-the-stock-firmware)。

## 你需要什么

| 项目 | 来源 |
|---|---|
| 一台装有 Windows 10/11 或带桌面的 Linux 的电脑 | 窗口：Windows 工具包或 Linux 构建。macOS 使用终端的 rfoundry |
| 发行版的桌面烧录器 | 发行版页面，或项目的“安装”页 |
| 你的电台的原厂固件文件 | 厂商提供的文件，版本需被烧录器识别。你的电台的“安装”一节会说明文件名和获取位置 |
| 电台的 USB 线或编程线 | 随电台附带的线缆 |

发行版固件包含除 AMBE 编解码器之外的一切。烧录器会保留电台中已有的编解码器，或从你电脑上的原厂固件文件中取出
并写入电台。原厂文件还为烧录器提供电台引导程序所需的密钥；一旦电台运行 RadioFoundry，烧录器就改为从电台读取
密钥。文件都用 SHA-256 校验，未知文件会被拒绝。

刷写前，先用你现在的程序（厂商 CPS 或 qdmr）备份电台当前的电台频率。RadioFoundry 使用的电台频率布局与原厂
固件不同。以后若要回到原厂固件，需要这份备份，也需要厂商的固件文件。桌面烧录器只写固件，不备份或恢复电台。

## 用桌面烧录器安装

1. **下载**发行版的 Windows 工具包或 Linux 窗口。Windows 解压工具包；可执行文件里带着全部镜像、字库和拼音表。
   Linux 对下载的文件执行 `chmod +x`。
2. **Windows：安装一次引导程序驱动**（[见下](#windows-the-bootloader-driver)）。Linux 不需要驱动。
3. **把电台置于引导程序**（[你电台的按键](23-radios.md)）：关机，按住按键，接上线缆并开机。屏幕保持全黑。
4. **运行烧录器。** 它会列出该构建携带的电台。按机身标签选择准确的机型和功率版本：有些电台的 USB 身份相同，
   在电脑看来完全一样，选择决定写入哪个镜像。
5. **没有可保留的编解码器时，提供原厂固件文件**（刚从原厂固件来的电台）。烧录器会保留电台中已有的编解码器；
   否则从文件合并。两者都没有时，它会在写入前说明 DMR 语音会关闭：FM 可用，DMR 呼叫没有声音。
6. **开始烧录**，在窗口提示完成之前不要拔下电台。电台会重启进入 RadioFoundry。
7. **字库放在数据 flash 的电台的中文**（`CJK_FONT_IN_FLASH`、`PINYIN_IN_FLASH`，见[功能矩阵](../feature-matrix.md)）。
   固件正常启动后，在同一个窗口里执行 **写字库（Write the glyphs）**：文件就在可执行文件里，它会一次写入两行。
   其他带屏幕的型号把字库放在镜像里。

从原厂固件安装的电台仍保留原厂固件的电台频率。安装完成后窗口会读取它，转换其中的信道、联系人、接收组列表和区域，
写入 RadioFoundry 的电台频率。电台在 USB 调试链路上没有应答（即运行原厂固件）时才会运行；`--no-migrate` 可关闭。
支持转换 UV380 家族和 256 KB MD 家族的原厂布局。无法识别的原厂电台频率会原样保留；
[电台频率编辑器](04-programming.md#the-codeplug-editor)可以转换它。

然后继续[首次启动](03-first-boot.md)。

### 从其他开源固件转来

桌面烧录器不能通过其他开源固件读取电台。请像从原厂固件来的电台一样，从你的原厂固件文件中取得编解码器和引导程序
密钥。那个固件自己的工具所做的备份仍属于那个固件；如果可能回退，请保留它。

### 更新 RadioFoundry

运行新发行版的窗口，刷写正在运行 RadioFoundry 的电台。烧录器先通过 USB 读取已安装的版本和编解码器，保留它找到
的编解码器，只写 RadioFoundry 自己的扇区：信道、设置和校准都会保留。电台已经运行 RadioFoundry 时无需按住任何
按键；窗口会引导完成这一步。

### 备份与恢复

窗口里的 **Back Up...（备份）** 会把电台读入一个 `.zip`（`rfoundry-backup/1`）：固件及其码片、含电台频率和设置的
数据 flash，以及出厂校准。它在 RadioFoundry 正常运行时通过 USB 读取；电台的构建需要有 stub entry。
**Restore...（恢复）** 把该文件写回：通过 bootloader 写内部 flash（绝不写 bootloader 本身），再通过 USB 写回
电台频率和中文字库行。它会先询问，因为会擦除固件。终端的 `rfoundry backup` 和 `rfoundry restore` 做同样的事。

备份请妥善保管：其中包含电台的校准和电台频率。恢复会保留电台自己的 VFO 和设置区。要让电台回到原厂固件，仍按
上文使用厂商的升级工具和文件。

## Windows：引导程序驱动

Windows 没有适用于通过 USB 刷写的电台 USB 引导程序的驱动，因此在你安装驱动之前，桌面烧录器和 rfoundry 都无法
打开它。每台电脑只需用 Zadig 做一次：

1. 从 [zadig.akeo.ie](https://zadig.akeo.ie) 下载 Zadig 并运行。无需安装。
2. 把电台置于引导程序（按键见其[电台参考](23-radios.md)一节）并插上。
3. 在 Zadig 列表中选择 **Digital Radio in USB mode**。USB ID 框会显示 `0483` `DF11`。若未列出，选择
   **Options > List All Devices**。
4. 选择 **WinUSB** 作为驱动（绿色箭头右侧），点击 **Install Driver**（或 **Replace Driver**）。等待 Zadig
   提示成功。
5. 拔下电台，重新置于引导程序并再次连接。

只有引导程序需要这个驱动。电台运行 RadioFoundry 后，其串口无需驱动即可工作。

使用相同 USB ID 的厂商工具（厂商升级工具或 CPS）需要装回它们自己的驱动。请在设备管理器中卸载该设备，勾选
**删除此设备的驱动程序软件**，然后重新插入。

## Linux

窗口运行在带 X11 或 Wayland 的桌面上。电台不需要驱动；如果窗口提示电台在 USB 上但没有串口，请把用户加入
`dialout` 组（`sudo usermod -aG dialout $USER`，然后重新登录），引导程序则需要 rfoundry 打印的 udev 规则。
较老的发行版可能要先安装 Qt 的 xcb 库（Debian 和 Ubuntu 上是 `libxcb-cursor0`），窗口才能打开。

## 进阶：命令行 rfoundry

每个发行版都附带 **rfoundry**，每个系统一个文件，名为 `rfoundry-<version>-<system>`。也可以用 `pipx install`
安装（[tools/rfoundry/README.md](../../tools/rfoundry/README.md)）。

| 系统 | 一次性设置 |
|---|---|
| Windows | 安装引导程序的驱动（[见上](#windows-the-bootloader-driver)）。Windows 可能会警告 rfoundry 文件未签名 |
| macOS | 在终端中执行：`xattr -d com.apple.quarantine rfoundry-*` 和 `chmod +x rfoundry-*`（文件未签名） |
| Linux | `chmod +x rfoundry-*`。若 rfoundry 提示拒绝访问，它会打印需要添加的 udev 规则。电台运行 RadioFoundry 后，要访问其串口（`rfoundry probe`、更新），请加入 `dialout` 组：`sudo usermod -aG dialout $USER`，然后重新登录 |

示例中称其为 `rfoundry`，原厂文件为 `STOCK.bin`。若不想每次都传入原厂文件，可让 rfoundry 保存密钥：

```
rfoundry key --stock STOCK.bin --save
```

### 刷写

```
rfoundry flash --release latest --stock STOCK.bin
```

有些电台存在一个镜像无法覆盖的硬件版本，例如 UHF 和 VHF 板。它们每个版本一个镜像。rfoundry 会依据已运行
RadioFoundry 的电台报告来选择，否则询问，或接受 `--option BAND=vhf`。你的电台一节会列出其版本。

rfoundry 下载最新发行版、校验、决定编解码器（[见下](#keep-the-codec-or-write-it)），并打印计划：将擦写哪些
闪存扇区，哪些保持不动。加上 `--dry-run` 可只看计划而不触碰电台。然后它会要求你把电台置于引导程序：

1. 关闭电台。
2. 把线缆连接到电台和电脑。
3. 按住电台的引导程序按键并开机。屏幕保持黑屏。
4. 松开按键。

rfoundry 找到引导程序，再询问一次，然后写入。完成后电台重启进入 RadioFoundry，rfoundry 会核对电台报告的内容。

对于只有原厂固件版本才能说明硬件版本的电台，rfoundry 会先提供读取该版本的选项：在进入引导程序之前，让电台正常
开机并连接。RadioFoundry 运行后它会保存该版本，除非电台已有版本。`--no-version-read` 可跳过。安装后电台仍无法
报告版本时，rfoundry 会在终端询问。

### 保留编解码器，或写入它

| 电台运行 | rfoundry 的做法 |
|---|---|
| RadioFoundry，且 DMR 语音正常 | 保留编解码器：只写 RadioFoundry 自己的扇区。它会在你切换到引导程序之前通过 USB 询问正在运行的电台（或先运行 `rfoundry probe`） |
| 其他任何情况，或不确定 | 写入编解码器：优先使用它上次运行 RadioFoundry 时从该电台保存的副本，否则使用原厂文件（`--stock`） |

原厂固件把编解码器放在 RadioFoundry 自己固件所在的位置，因此刚从原厂状态来的电台需要原厂文件一次。之后，
rfoundry 会在你电脑上保存一份编解码器副本。

如果 rfoundry 保留了实际不在电台中的编解码器，也不会出问题：RadioFoundry 在使用前会检查编解码器。FM 可用，
DMR 呼叫会显示“无编解码器：语音关闭”。用 `--stock` 重新刷写即可修复。

### 更新

```
rfoundry flash --release latest
```

### 自行构建

开发者用 `make BOARD=<board>` 构建，并用
`rfoundry flash build/<board>/rfoundry_<board>.bin --board <board>` 刷写（编解码器选择相同）。把原厂文件放进
`codecs/` 后，构建还会生成 `rfoundry_<board>_codec.bin`，其中带有编解码器：
`rfoundry flash build/<board>/rfoundry_<board>_codec.bin` 可在不带 `--board` 的情况下刷写，只有引导程序密钥还需要
`--stock`。见[构建](../dev/building.md)。

### 发行版没有的构建

发行版为每款电台提供完整、业余和商用构建。发行版没有的开关组合无法下载：请从源码构建（见上），中文则可用
*中文包* 里的镜像、字库和拼音表（[从中文包安装](02b-chinese-pack.md)）。

## 没有编解码器（“无编解码器：语音关闭”）

屏幕上显示 DMR 呼叫但没有声音：电台没有可用的编解码器。再次运行桌面烧录器并提供原厂固件文件，或在终端中执行：

```
rfoundry flash --release latest --codec merge --stock STOCK.bin
```

## 出问题时

引导程序位于烧录器从不擦除的闪存区域，因此你总能重新开始：把电台置于引导程序并重新刷写。刷写后电台一直黑屏时，
也照此处理。另见[故障排查](20-troubleshooting.md#installing)。

**电台停留在更新模式：** 刷写因拔线中断，可能让电台停留在加载器，此时电源开关可能无效。关闭再打开电台；若电源
开关无效，取出电池几秒。厂商的升级工具也能把它重启。

**编程线：** 使用 CH340 芯片的线缆可能不可靠。若失败，请改用 FTDI、CP210x 或 PL2303 芯片的线缆，并直接插到电脑
而不是经过集线器。

**窗口的日志**会显示烧录器做了什么、为什么拒绝某个文件。电台自身重启时，用 `rfoundry log` 读取电台的崩溃日志。

## 回到原厂固件

1. 把电台置于引导程序，或置于厂商的更新模式。
2. 运行厂商的固件升级工具，载入你的原厂固件文件。适用于你电台的任意版本均可。
3. 用厂商 CPS 写入你的电台频率备份。原厂固件无法读取 RadioFoundry 使用过的电台频率。

[电台参考](23-radios.md)中你的电台一节会说明适用哪种方式。
