# 星耀控制 · P916F-PTL

面向机械革命星耀 14 Intel 版、CachyOS 和 KDE Plasma Wayland。`xingyao-ctl tray`
在一个普通用户进程里提供托盘、Fn 提示和电源联动。右键打开设置。

## 构建与运行

需要 Rust stable、KDE 的 `kscreen-doctor`、`qdbus6`、`powerprofilesctl`、
`journalctl`（当前用户须能读取内核日志）、`wpctl`、`rfkill`、`setpriv`、`notify-send`。
安装和限充还需要 `sudo`、`pkexec` 与桌面授权代理。

```sh
cargo build --locked --release
./target/release/xingyao-ctl status
./target/release/xingyao-ctl monitor   # 打印新发生的厂商按键码，Ctrl+C 结束
./target/release/xingyao-ctl tray      # 会自动应用当前供电方案
```

默认在启动、插拔电源稳定约 2 秒后切换：插电 120 Hz + 性能，电池 60 Hz + 节能。
蓝色星芒表示插电，绿色表示电池供电。菜单勾选项显示当前档位、刷新率以及最近一次限充回读。
修改当前方案或重新开启自动切换也会应用方案。手动调整只影响当前状态。
只改变启用中的 eDP 内屏，保留分辨率；默认同步系统与厂商性能模式。
托盘退出会停止自动切换、OSD 和联动，不回滚已应用状态。

```sh
./install.sh     # 普通用户运行；安装后立即启动托盘并启用登录自启
./uninstall.sh   # 保留配置、限充记录和硬件状态
```

安装写入 `/usr/local/bin/xingyao-ctl`、`/usr/local/libexec/xingyao-charge`、
用户级 `xingyao.service` 和系统级 `xingyao-charge.service`。安装前先退出手动运行的托盘。
卸载前如需解除限充，请先执行 `xingyao-ctl charge off`。

### Arch 本地打包（与脚本安装二选一）

完整检出项目后在 `packaging/arch` 内运行 `makepkg -s`，需要 Cargo 或已在 PATH 中的 rustup
（使用用户级 rustup 且已满足运行依赖时，可用 `makepkg -d`）。不要在项目根目录运行 makepkg。
如果从脚本版迁移，先运行 `./uninstall.sh`；用 `pacman -U` 安装生成的包后，指定允许访问档位接口的桌面用户：

```sh
sudo mkdir -p /etc/systemd/system/xingyao-mode.socket.d
printf '[Socket]\nSocketUser=%s\n' "$(id -u)" | sudo tee /etc/systemd/system/xingyao-mode.socket.d/user.conf
sudo systemctl daemon-reload
sudo systemctl enable --now xingyao-mode.socket
sudo systemctl enable xingyao-charge.service
systemctl --user daemon-reload
systemctl --user enable --now xingyao.service
```

## 命令

```sh
xingyao-ctl config                  # 查看有效配置，首次修改后生成 ~/.config/xingyao/config.toml
xingyao-ctl config auto off         # on 恢复自动切换
xingyao-ctl config delay 2          # 0 / 1 / 2 / 3 / 5 / 10 秒
xingyao-ctl config ac 120 balanced
xingyao-ctl config battery 60 power-saver
xingyao-ctl config osd off
xingyao-ctl config sync off         # 关闭双向联动，on 恢复
xingyao-ctl profile get
xingyao-ctl profile ec              # 从固件回读当前档位
xingyao-ctl profile set performance
xingyao-ctl refresh get
xingyao-ctl refresh set 60
xingyao-ctl refresh toggle
xingyao-ctl service status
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
先在安装后执行 `xingyao-ctl charge status`，核对与 Windows 是否一致。即使查询也需要向
PMC2 发送命令。普通 `status` 读取 EC 性能档位，限充信息只读本次启动的 `/run/xingyao-charge` 缓存；
打开菜单不轮询 PMC2。如需刷新请选择“查询当前上限”。不要同时运行其他 EC 控制工具。

- `xingyao-ctl charge set 80`：支持 60、70、80、85、90、95，T2 固定为 100。
- `xingyao-ctl charge off`：关闭限充。
- `xingyao-ctl charge restore`：按 `/var/lib/xingyao/limit` 恢复。仅在设置或关闭并校验成功后保存，开机存在记录才恢复。双系统下可能覆盖后来在 Windows 修改的值。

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
`install` 以刷新路由定义。扬声器组件独立安装，主程序的卸载脚本不处理它。

## 3.5 mm 耳机自动切换（P916F-PTL，独立可选）

本机 Realtek ALC256（`10ec:0256`，子系统 `1d05:c008`）的耳机检测复位位一直置位。
系统服务在开机和睡眠恢复时检查系数 `0x1b`，仅在读到 `0x8a4b` 时清除 bit 15，
写入 `0x0a4b` 并回读。无需改内核。用户服务监听 PipeWire Pulse 事件，通过 ALSA
确认插拔，切换 SOF HiFi 配置，拔出后恢复之前的默认输出。已实测内置扬声器和 HDMI1。

依赖 `python`、`alsa-utils`、`libpulse`、`pipewire-pulse` 和 `wireplumber`。
此功能独立于扬声器 EQ，主程序的安装和卸载脚本不处理它。

**从旧版升级**：仅当曾启用旧版手动模式、尚未恢复插孔检测时，先拔下耳机，
切回内置扬声器并停止播放和录音。用旧版提交中的脚本恢复检测并清理快捷入口，保留 EQ：

```sh
legacy=$(mktemp -d)
git archive 7df50cc audio | tar -x -C "$legacy"
python "$legacy/audio/speakers.py" install --no-manual-headphones
bash "$legacy/audio/shortcuts.sh" remove
```

**安装或更新**：停止播放后在仓库根目录运行。系统服务启动成功后再安装用户服务：

```sh
sudo install -Dm644 audio/jack_detect.py /usr/local/libexec/xingyao-jack-detect.py
sudo install -Dm644 systemd/xingyao-jack-detect.service /etc/systemd/system/xingyao-jack-detect.service
sudo systemctl daemon-reload
sudo systemctl start xingyao-jack-detect.service
sudo systemctl enable xingyao-jack-detect.service
install -Dm644 audio/auto_output.py ~/.local/libexec/xingyao-auto-output.py
install -Dm644 systemd/xingyao-auto-output.service ~/.config/systemd/user/xingyao-auto-output.service
systemctl --user daemon-reload
systemctl --user enable xingyao-auto-output.service
systemctl --user restart xingyao-auto-output.service
```

用 `journalctl -b -u xingyao-jack-detect` 查看寄存器回读，用
`journalctl --user -b -u xingyao-auto-output` 查看切换记录。以下命令移除两个服务，
不向声卡写回复位位，也不影响扬声器 EQ：

```sh
systemctl --user disable --now xingyao-auto-output.service
rm -f ~/.config/systemd/user/xingyao-auto-output.service ~/.local/libexec/xingyao-auto-output.py
rm -f ~/.local/state/xingyao-audio/previous-sink
systemctl --user daemon-reload
sudo systemctl disable --now xingyao-jack-detect.service
sudo rm -f /etc/systemd/system/xingyao-jack-detect.service /usr/local/libexec/xingyao-jack-detect.py
sudo systemctl daemon-reload
```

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

`cargo test --locked` 使用模拟 EC；`python tests/tray.py` 在 KDE 下临时注册托盘并读取菜单，
不启用自动切换和 Fn 联动。测试前退出正在运行的本程序。

- [Linux P916F-STX 参考项目](https://github.com/dwdcth/mechrevo-xingyao14-linux-tweaks/tree/dd40f0f)：事件表与 PMC2 协议。
- [Windows 参考项目](https://github.com/ACGNworld/xingyao-power-switcher/tree/f497f09)：默认方案、限充预设、关闭及回读步骤。
