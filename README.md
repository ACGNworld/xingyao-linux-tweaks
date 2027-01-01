# xingyao-ptl-ctl · 星耀控制

面向机械革命星耀 14 Intel 版、CachyOS 和 KDE Plasma Wayland。`xingyao-ptl-ctl tray`
在一个普通用户进程里提供托盘、Fn 提示和电源联动。右键打开设置。

## Arch / CachyOS 软件包（仅主程序）

适用于机械革命星耀 14 Intel 版 P916F-PTL、BIOS 1.00、KDE Plasma Wayland。
与脚本版 `core` 二选一。迁移前运行 `./uninstall.sh core`；旧版本地包
`xingyao-ctl` 请通过 pacman 移除。服务名、偏好和限充记录保持不变。

在 AUR 收录后可用 `paru -S xingyao-ptl-ctl`。也可以从本仓库构建发布版：

```sh
cd packaging/arch
makepkg -si
```

安装后，在 KDE 桌面终端以普通用户执行：

```sh
xingyao-ptl-ctl setup
xingyao-ptl-ctl status
```

`setup` 会检查硬件和会话，通过 sudo 将档位接口授权给当前用户，启动档位接口和托盘，
启用开机恢复限充。每台机器仅配置一个桌面用户。托盘启动会应用当前供电方案。
音频和指纹组件仍可用脚本单独安装。卸载前如需解除限充，先执行 `xingyao-ptl-ctl charge off`。

```sh
xingyao-ptl-ctl setup --remove
sudo pacman -Rns xingyao-ptl-ctl
```

## 新机快速安装（脚本版）

适用于 **星耀 14 Intel 版 P916F-PTL，CachyOS + KDE Plasma Wayland**。先完成系统更新并重启，
在 KDE 桌面终端中以普通用户运行。安装音频组件前请拔下耳机、停止播放和录音、退出 EasyEffects。

```sh
sudo pacman -S --needed git
git clone https://github.com/ACGNworld/xingyao-linux-tweaks.git
cd xingyao-linux-tweaks
./install.sh
```

选择 **1 推荐安装**，核对组件和依赖后输入 `y`。缺少 Python 时启动脚本先调用 pacman；
后续按所选组件补装缺少的包，首次 Rust 构建需要联网。安装过程中可能提示输入 sudo 密码或确认安装包。
不用手动运行下方的构建、打包和各组件安装命令。

| 编号 | 组件 | 推荐安装 | 条件 |
| --- | --- | --- | --- |
| 1 | `core` 托盘、Fn 提示、电源与刷新率、性能联动、限充 | 是 | BIOS 1.00，不能与 Arch 包版主程序混装 |
| 2 | `headphones` 耳机检测、插入切换和拔出恢复 | 是 | Realtek ALC256 `1d05:c008`，SOF |
| 3 | `speakers` 内置扬声器 EQ 与动态处理 | 是 | 同上，SOF IPC4；安装时临时选择内置扬声器 |
| 4 | `fingerprint` 锁屏立即监听指纹 | 否 | FocalTech `2808:1579`、已录入指纹、已核对的锁屏文件 |

选择 **2 自定义安装** 可输入多个编号（例如 `1 2`）。主程序功能共用托盘，安装后右键配置。
指纹补丁会修改所有用户的 KDE 锁屏界面，请先在 KDE 中录入并验证指纹，详见下方指纹说明。
如缺少 SOF 固件，按提示安装并重启后重新运行安装器。跳过或失败的组件会单独列出，
已成功的组件继续保留。再次运行安装命令可修复缺失的文件或服务。

### 更新、检查和卸载

```sh
./install.sh --dry-run                    # 预览推荐安装，不修改系统
./install.sh status                       # 查看硬件、组件、服务和当前输出
./install.sh install headphones speakers  # 仅安装或更新指定组件
./install.sh install fingerprint          # 单独安装锁屏补丁
git pull --ff-only                        # 获取仓库更新
./install.sh update                       # 用当前代码更新已检测到的组件
./uninstall.sh headphones                 # 只移除耳机自动切换
./uninstall.sh                            # 确认后移除检测到的所有脚本版组件
```

也可以在菜单选择 **3 更新、4 检查、5 卸载**。命令行安装、更新和卸载都支持 `--dry-run`。
`-y` 只跳过安装器自身的确认。卸载会停用相关服务、移除程序和音频配置、还原能安全识别的锁屏文件；
保留系统依赖、托盘偏好、限充记录、锁屏备份和当前硬件状态。如需解除限充，卸载前先执行
`xingyao-ptl-ctl charge off`。系统服务及锁屏修改影响整台电脑，用户服务仅处理当前用户。

## 手动构建与运行

需要 Rust stable、KDE 的 `kscreen-doctor`、`qdbus6`、`powerprofilesctl`、
`journalctl`（当前用户须能读取内核日志）、`wpctl`、`rfkill`、`setpriv`、`notify-send`。
安装和限充还需要 `sudo`、`pkexec` 与桌面授权代理。

```sh
cargo build --locked --release
./target/release/xingyao-ptl-ctl status
./target/release/xingyao-ptl-ctl monitor   # 打印新发生的厂商按键码，Ctrl+C 结束
./target/release/xingyao-ptl-ctl tray      # 会自动应用当前供电方案
```

默认在启动、插拔电源稳定约 2 秒后切换：插电 120 Hz + 性能，电池 60 Hz + 节能。
蓝色星芒表示插电，绿色表示电池供电。菜单勾选项显示当前档位、刷新率以及最近一次限充回读。
修改当前方案或重新开启自动切换也会应用方案。手动调整只影响当前状态。
只改变启用中的 eDP 内屏，保留分辨率；默认同步系统与厂商性能模式。
托盘退出会停止自动切换、OSD 和联动，不回滚已应用状态。

只安装主程序可运行 `./install.sh install core`。安装写入 `/usr/local/bin/xingyao-ptl-ctl`、
`/usr/local/libexec/xingyao-{charge,mode}`、用户级 `xingyao.service` 和系统级限充与性能服务。
安装前先退出手动运行的托盘。

## 命令

```sh
xingyao-ptl-ctl config                  # 查看有效配置，首次修改后生成 ~/.config/xingyao/config.toml
xingyao-ptl-ctl config auto off         # on 恢复自动切换
xingyao-ptl-ctl config delay 2          # 0 / 1 / 2 / 3 / 5 / 10 秒
xingyao-ptl-ctl config ac 120 balanced
xingyao-ptl-ctl config battery 60 power-saver
xingyao-ptl-ctl config osd off
xingyao-ptl-ctl config sync off         # 关闭双向联动，on 恢复
xingyao-ptl-ctl profile get
xingyao-ptl-ctl profile ec              # 从固件回读当前档位
xingyao-ptl-ctl profile set performance
xingyao-ptl-ctl refresh get
xingyao-ptl-ctl refresh set 60
xingyao-ptl-ctl refresh toggle
xingyao-ptl-ctl service status
journalctl --user -u xingyao.service
```

Fn 键通过 Huawei WMI 设备对应的内核日志识别。键盘灯、触控板、Fn 锁、麦克风、
飞行模式和刷新率只做提示。麦克风显示默认输入源静音状态，飞行模式按无线设备软件阻止状态推断。
自动电源切换、双向联动和 OSD 可分别关闭。

## P916F-PTL BIOS 1.00 性能联动

| Fn+X 事件 | EC FTVL / ODV0 | 本机 DTT APAT 策略 | KDE |
|---|---|---|---|
| 0x41 | 1 | 4 Office | 节能 |
| 0x42 | 2 | 2 Balance | 均衡 |
| 0x43 | 3 | 5 Performance | 性能 |

映射来自本机 DSDT `_Q16` 和 Intel DTT `data_vault` 的 APCT/APAT。见[实机记录与功耗短测](docs/hardware.md)。
`xingyao-mode.socket` 只允许安装用户连接，按需启动 `/usr/local/libexec/xingyao-mode`。
助手仅接受查询及三档预设，通过 `huawei_wmi` 的 debugfs 调用 WMAA 03/09 GPFM、
03/0A SPFM，并回读 FTVL 校验。要求匹配主板及 BIOS 版本，不要并行使用其他 WMI 调试工具。
托盘用 `odvp0` 和 `platform_profile` 变化触发同步，重新启用同步时优先采用系统档位。
托盘退出后 KDE 与 Fn+X 的自动联动暂停，CLI 仍可同时设置两侧。
此功能不写 RAPL 功耗限制；固件策略表里的功耗目标不代表 Linux 当前实际限制。

## 充电

仅适用 `MECHREVO` 的 `XINGYAO Series-P916F-PTL`。Linux 实机已验证设置、关闭、恢复和回读。
先在安装后执行 `xingyao-ptl-ctl charge status`，核对与 Windows 是否一致。即使查询也需要向
PMC2 发送命令。普通 `status` 读取 EC 性能档位，限充信息只读本次启动的 `/run/xingyao-charge` 缓存；
打开菜单不轮询 PMC2。如需刷新请选择“查询当前上限”。不要同时运行其他 EC 控制工具。

- `xingyao-ptl-ctl charge set 80`：支持 60、70、80、85、90、95，T2 固定为 100。
- `xingyao-ptl-ctl charge off`：关闭限充。
- `xingyao-ptl-ctl charge restore`：按 `/var/lib/xingyao/limit` 恢复。仅在设置或关闭并校验成功后保存，开机存在记录才恢复。双系统下可能覆盖后来在 Windows 修改的值。

托盘与 CLI 均通过 `pkexec` 调用独立助手。端口超时或校验失败会中止；可能已有部分参数生效，需重新核对。

## 内置扬声器校正（可选，原生 Intel SOF）

仅适用于星耀 P916F-PTL（Realtek ALC256，`1D05C008`，SOF IPC4）。通过 ALSA UCM
为内置扬声器加载 48 kHz 八段 IIR 均衡和 SOF 扬声器动态处理，保留系统硬件音量控制。
无需 Windows 驱动文件、EasyEffects 或额外常驻服务。详见[硬件说明](docs/hardware.md#内置扬声器)。

在 PipeWire + WirePlumber 桌面中以普通用户运行。安装和卸载会重启用户的 WirePlumber，
请拔下耳机、选择内置扬声器并停止播放和录音。升级时脚本会停用旧版 `xingyao-speakers.service`，
保留个人预设；若另有 EasyEffects 自启，请先关闭。首次试听从低音量开始。

```sh
sudo pacman -S --needed python alsa-utils alsa-ucm-conf sof-firmware libpulse
python audio/speakers.py install   # 安装或更新
python audio/speakers.py check     # 只读回查声卡 IIR、FIR、DRC
python audio/speakers.py remove    # 恢复系统 UCM
```

配置位于 `~/.local/share/xingyao-audio/sof-ucm2/`，由用户级
`wireplumber.service.d/xingyao-curve.conf` 指定。每次更新 `alsa-ucm-conf` 后建议重新运行
`./install.sh install speakers` 以刷新路由定义。单独卸载用 `./uninstall.sh speakers`。

## 3.5 mm 耳机自动切换（P916F-PTL，独立可选）

本机 Realtek ALC256（`10ec:0256`，子系统 `1d05:c008`）的耳机检测复位位一直置位。
系统服务在开机和睡眠恢复时检查系数 `0x1b`，仅在读到 `0x8a4b` 时清除 bit 15，
写入 `0x0a4b` 并回读。无需改内核。用户服务监听 PipeWire Pulse 事件，通过 ALSA
确认插拔，切换 SOF HiFi 配置，拔出后恢复之前的默认输出。已实测内置扬声器和 HDMI1。

依赖 `python`、`alsa-utils`、`libpulse`、`pipewire-pulse` 和 `wireplumber`。
此功能独立于扬声器 EQ，可用 `./install.sh install headphones` 和 `./uninstall.sh headphones` 单独管理。

**从旧版升级**：仅当曾启用旧版手动模式、尚未恢复插孔检测时，先拔下耳机，
切回内置扬声器并停止播放和录音。用旧版提交中的脚本恢复检测并清理快捷入口，保留 EQ：

```sh
legacy=$(mktemp -d)
git archive 7df50cc audio | tar -x -C "$legacy"
python "$legacy/audio/speakers.py" install --no-manual-headphones
bash "$legacy/audio/shortcuts.sh" remove
```

用 `journalctl -b -u xingyao-jack-detect` 查看寄存器回读，用
`journalctl --user -b -u xingyao-auto-output` 查看切换记录。卸载不会向声卡写回复位位。

## KDE 锁屏直接使用指纹（可选）

本机 FocalTech FT93xx ESS（`2808:1579`）由 `libfprint` 的 `focaltech_moc` 支持。
在 KDE 用户设置中录入指纹，用 `fprintd-list "$USER"` 和 `fprintd-verify` 验证后再应用。
本机 Plasma 6.8.4 在 `Component.onCompleted` 强制显示密码框时可能尚无窗口。
参考上游的 `kde-lock-immediate`，这里只调整原有认证定时器的启动条件，窗口就绪后即使密码框隐藏也能监听。
不更改 PAM、密码校验、登录管理器或指纹模板。锁屏期间持续监听可能增加耗电。

```sh
python -I fingerprint/lockscreen.py check
sudo /usr/bin/python -I fingerprint/lockscreen.py install
# Meta+L 锁屏，等几秒，不碰键鼠，轻触已录入的手指
sudo /usr/bin/python -I fingerprint/lockscreen.py remove  # 需要还原时执行
```

此补丁修改 `plasma-desktop` 包的 `LockScreenUi.qml`，影响使用该锁屏界面的所有用户，
原文件备份在 `/var/lib/xingyao/`。Plasma 升级可能恢复原版。脚本只接受已核对的文件哈希，
遇到新版会停止，不自动重打补丁。与托盘独立安装及卸载。

## 验证和参考

`python tests/setup_components.py` 在临时目录模拟安装、更新和卸载，`python tests/headphones.py`
和 `python tests/speakers.py` 离线测试音频组件。`cargo test --locked` 使用模拟 EC；
`python tests/tray.py` 在 KDE 下临时注册托盘并读取菜单，
不启用自动切换和 Fn 联动。测试前退出正在运行的本程序。

- [Linux P916F-STX 参考项目](https://github.com/dwdcth/mechrevo-xingyao14-linux-tweaks/tree/dd40f0f)：事件表与 PMC2 协议。
- [Windows 参考项目](https://github.com/ACGNworld/xingyao-power-switcher/tree/f497f09)：默认方案、限充预设、关闭及回读步骤。

## 许可证

本项目的原创源码采用 [Mozilla Public License 2.0](LICENSE)（`MPL-2.0`）。
第三方依赖及外部参考项目保留各自的许可证。
