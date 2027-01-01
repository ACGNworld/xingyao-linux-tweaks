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

实机为 P916F-PTL、Intel Panther Lake、ALC256，PCI 子系统 `1d05:c008`，
声卡 `sofhdadsp`，拓扑 `sof-hda-generic-2ch.tplg`。本机 `alsa-ucm-conf 1.2.16.1`
在 `HiFi-sof.conf` 中对空的 `spkvol` 和 `hpvol` 执行初始化，导致存在音量控件时跳过。
修复前从声卡回读到 IIR、FIR、DRC 全部直通，DRC 开关关闭。
脚本按 [ALSA 上游配置](https://github.com/alsa-project/alsa-ucm-conf/blob/master/ucm2/Intel/sof-hda-dsp/HiFi-sof.conf)
修正两处判断；已修复的系统版本保留原判断。耳机使用系统直通参数，关闭扬声器 DRC。

`audio/sof_eq.py` 按 [SOF IIR 数据格式](https://github.com/thesofproject/sof/blob/main/src/include/user/eq.h)
生成 324 字节的双声道共用响应。八个串联二阶滤波器包含 150 Hz 高通，保留 500–800 Hz
相对厚度并衰减 2–5 kHz 的突出频段。生成时检查量化后的极点和各级频响余量。
扬声器使用 `eq_fir/pass.bin` 和 `drc/speaker_default.bin`，不叠加软件卷积或多段压缩。
这套均衡参考机内麦克风相对测量，无法代替校准麦克风测得的绝对频响，也未复刻厂商专有算法。

核验时，`check` 逐字节比对声卡 `Post Mixer Analog Playback` 的三个 TLV 和 DRC 开关。
插入耳机后模拟通道可能已切换，请拔下耳机再检查。离线回归测试：`python tests/speakers.py`。
