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

## 内置扬声器校正（可选）

P916F-PTL 的 Intel SOF + Realtek ALC256 使用子系统 ID `1D05C008`。本机 Windows
驱动中 Nahimic `NH3ProductSettings.cab` 的 `1D05C008_InternalSpeakers.nsx` 左右声道
FIR 与参考项目 `1D05E004` 的卷积核逐样本一致（48 kHz，2048 taps，双声道 float32）。
使用 EasyEffects 8.3.3，默认加载自然预设。三套预设都保留高通、卷积、EQ、多段压缩和限幅。
保留 Intel UCM 路由，不安装 AMD 的麦克风规则，不修改全局 PipeWire 缓冲。

独立安装，以普通桌面用户运行。请先退出 EasyEffects 并关闭其其他自启方式。
脚本备份 `~/.config/easyeffects/db`，会设置输出自动处理、关闭输入自动处理，并为无匹配输出选择直通。
已有其他输出自动加载规则时停止安装。需要以下参考项目中的预设；若本地已有该版本的 `upstream/` 可跳过克隆。

```sh
sudo pacman -S --needed easyeffects calf lsp-plugins-lv2 libpulse libarchive python kconfig procps-ng
git clone https://github.com/dwdcth/mechrevo-xingyao14-linux-tweaks.git upstream
git -C upstream checkout dd40f0f70a3074da05c37849c033e246f2f64df1
python audio/speakers.py install
```

也可在上述安装命令中加 `--cab "/路径/NH3ProductSettings.cab"`，从本机 Windows
`Windows/System32/DriverStore/FileRepository/avolutenh3ext.inf_*/` 或
`Driver/Package/17.Nahimic/Drivers/Extension-*/` 中的驱动提取 FIR。
两种来源均校验相同的 SHA-256。厂商卷积核和预设仅在本地使用，不随此仓库发布。

```sh
python audio/speakers.py natural   # 自然：减少中频压缩，关闭虚拟低音、消齿音
python audio/speakers.py warm      # 温暖：适量低频泛音，收敛高频
python audio/speakers.py balanced  # 原全能均衡：更强的压缩与响度补偿
easyeffects -s                   # 当前预设；非内置扬声器默认加载星耀 PTL - 直通
easyeffects -b 3                 # 2 表示音效已启用
easyeffects -b 1                 # 临时旁路，便于对比；-b 2 恢复
systemctl --user status xingyao-speakers.service
python audio/speakers.py remove  # 单独卸载音效、恢复安装前的设置
```

以上三个脚本命令会更新扬声器的自动加载规则。旧版升级时保留 `upstream/` 并运行一次 `natural`。
也可在 EasyEffects 输出预设中临时切换。首次试听建议从小音量开始，对比时尽量匹配听感响度，
应用及系统音量均不要超过 100%。主程序的卸载脚本不影响这个独立组件。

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
