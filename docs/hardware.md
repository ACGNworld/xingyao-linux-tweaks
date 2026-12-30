# P916F-PTL 实机记录

基线：MECHREVO XINGYAO Series-P916F-PTL，BIOS 1.00，Core Ultra X7 358H，CachyOS 7.4.0-6-cachyos，KDE Wayland。

## 事件与接口

- DSDT `\_SB.PC00.LPCB.Q_EC._Q16` 将 `FTVL` 写入 `ODV0` 并通知 IETM 和 WMI1。
  本机捕获到 `41 → 42 → 43 → 41` 的十六进制事件序列。当前 `huawei_wmi` 通过 `Unknown key pressed` 日志上报。
- `\_SB.WMI1.WMAA` 的 `GPFM` 读取 `FTVL`。`SPFM` 先修改 `ODV0` 再调用 `SECD`；
  因此 `odvp0` 只适合触发检查，设置后用 `GPFM` 确认。三个预设均测试过两个方向。
- 本机 `SSDT21` 中的 `ODVP` 将 ODV0 暴露给 Intel 动态调优。`INTC10D4:00/data_vault`
  的 GDDV 数据从偏移 148 开始为 LZMA-alone 压缩的 DPTF 策略。APCT 的 OEM 条件对应 APAT 的策略编号，
  不要直接把策略编号当作 EC 参数。合盖策略另列。
- 限充：Linux 实机读回 70/100，改为 80/100，关闭，恢复 70/100，均再次查询确认。
  在已有 70% 状态下启动 `xingyao-charge.service` 成功。未测试电池耗尽后的冷启动或完整充放电周期。

## 插电三档短测

CPU 0 上固定一个忙循环线程，每档切换后等 2 秒，采样 4 秒。封装功耗按 RAPL `energy_uj` 差值和实际间隔计算；
CPU 0 的 `scaling_cur_freq` 和 coretemp Package 温度每 250 ms 采样一次。顺序为节能、均衡、性能。

| EC / DTT | 固件 PL1 范围 / PL2 (W) | Linux EPP | 封装均值 (W) | CPU 0 均频 (GHz) | 峰温 (°C) |
|---|---|---|---:|---:|---:|
| 1 / Office | 20–28 / 35 | power | 2.37 | 1.57 | 41 |
| 2 / Balance | 28–35 / 40 | balance_performance | 9.35 | 4.64 | 59 |
| 3 / Performance | 38–42 / 45 | performance | 9.55 | 4.68 | 60 |

三档的 `intel-rapl:0` 及 `intel-rapl-mmio:0` 都显示 PL1 40 W、PL2 65 W。当前系统没有
`thermald.service`，IETM `current_uuid` 为 INVALID、`available_uuids` 为 UNKNOWN。
本测试同时切换 EC 与 KDE，无法单独归因于 EC。单线程短测未触及功耗限制，不能说明持续多核负载下的性能，
也不能证明其他固件温控机制无效。未安装 thermald 或写入 RAPL；本机 thermald 对 OEM 策略的支持仍未验证。

## 内置扬声器

Windows `Driver/Package/17.Nahimic` 与 DriverStore 的 `NH3ProductSettings.cab` SHA-256 一致。
`Devices/1D05C008_InternalSpeakers.nsx` 指定 250 Hz 低频增强中心，500–4000 Hz 人声带，
并启用设备级动态控制和主限幅。`AudioProfiles/Music.nsx` 关闭场景压缩、立体声扩展和环绕；
设备级保护仍独立存在。Linux 的两套新预设参考这些设置，不等同于 Windows 专有 APO。
全能均衡预设在 900–4500 Hz 使用 -32 dB 阈值、3:1 压缩和 +8 dB 补偿。
自然和温暖版改为 -18 dB、1.5:1、+1.5 dB，并去掉多段压缩器的 +4.5 dB 总增益。

数字链路对比：48 kHz 双声道同相白噪声，同一秒样本分别乘 0.03、0.30，输入相差 20 dB；
从临时虚拟输出的 monitor 读取稳态 0.5 秒 RMS。全能均衡、自然、温暖的两段输出分别相差
13.84、17.15、17.88 dB。数值只反映该信号下的压缩程度，不代表扬声器实测频响或声压。
