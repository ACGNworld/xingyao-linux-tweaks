#!/usr/bin/env python3
"""Install PTL speaker tuning locally. Do not redistribute OEM tuning files."""
import argparse
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
CONF = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
DATA = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "easyeffects"
DB = CONF / "easyeffects/db"
UNIT = CONF / "systemd/user/xingyao-speakers.service"
BACKUP = CONF / "xingyao/speaker-backup"
SINK = "alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__Speaker__sink"
PRESET = "星耀 PTL - 全能均衡"
PROFILES = {"natural": "星耀 PTL - 自然", "warm": "星耀 PTL - 温暖", "balanced": PRESET}
FLAT = "星耀 PTL - 直通"
KERNEL = "xingyao-1d05c008"
IRS_SHA = "c2b22dcad0a243411d7e8fd6ac28cafec1a1d3e43588a2b93c44fd2cc7d7cee2"
PRESET_SHA = "f15ac82c0a2f98e504910de5fed5f5d5acbdc26939f35e6a38f6c4049393b914"


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args):
    sp.run(args, check=True)


def kernel(cab):
    if not cab:
        return (ROOT / "upstream/integrations/audio/mechrevo-star14-nahimic-raw-f32.irs").read_bytes()
    raw = sp.check_output(["bsdtar", "-xOf", cab, "/Devices/1D05C008_InternalSpeakers.nsx"])
    root = ET.fromstring(raw)
    channels = []
    for side in ("FL", "FR"):
        data = root.findtext(f".//kSet_DeviceOptimizationFilter{side}/Value")
        check(data, f"缺少 {side} 校正数据")
        channels.append(struct.unpack("<2048f", base64.b64decode(data)))
    samples = b"".join(struct.pack("<ff", *frame) for frame in zip(*channels))
    return (struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + len(samples), b"WAVEfmt ",
                        16, 3, 2, 48000, 384000, 8, 32, b"data", len(samples)) + samples)


def tuned(original, warm=False):
    """Keep the OEM FIR. Reduce gain and compression after speaker correction."""
    preset = copy.deepcopy(original)
    out = preset["output"]
    # Keep sub-bass out of the drivers. No synthetic bass or de-essing in natural.
    for plugin in ("bass_enhancer#0", "deesser#0"):
        if warm and plugin == "bass_enhancer#0":
            out[plugin].update(amount=-10.0, harmonics=3.0)
            continue
        out["plugins_order"].remove(plugin)
        del out[plugin]
    eq = out["equalizer#0"]
    eq["pitch-left"] = eq["pitch-right"] = 0.0
    # The FIR itself has a strong 10–12 kHz lift. Avoid an extra treble shelf.
    bands = [
        (250, 3.5 if warm else 2.0, 2.02, 0.71),
        (1250, -2.5, 2.0, 0.71),
        (1414, 1.5 if warm else 2.0, 0.45, 2.75),
        (3200, 0.5 if warm else 1.0, 1.1, 1.24),
        (8000, -1.5 if warm else 0.0, 0.707, 1.92),
    ]
    for channel in ("left", "right"):
        for i, (freq, gain, q, width) in enumerate(bands):
            eq[channel][f"band{i}"].update(frequency=float(freq), gain=gain, q=q, width=width)
    comp = out["multiband_compressor#0"]
    comp["output-gain"] = 0.0
    # Maintain stronger excursion control below 200 Hz and relax the mids.
    for i, (threshold, ratio, attack, release, makeup) in enumerate([
        (-24, 4.0, 8, 140, 1.0),
        (-20, 2.2, 14, 120, 2.0),
        (-18, 1.5, 18, 120, 1.5),
        (-18, 1.6, 12, 100, 1.0),
    ]):
        comp[f"band{i}"].update({
            "attack-threshold": float(threshold), "release-threshold": float(threshold - 6),
            "attack-time": float(attack), "release-time": float(release),
            "ratio": ratio, "makeup": makeup,
        })
    return preset


def output_files(cab, profile="natural"):
    ir = kernel(cab)
    check(hashlib.sha256(ir).hexdigest() == IRS_SHA, "卷积核与已验证版本不同，停止安装")
    raw = (ROOT / "upstream/integrations/audio/output/机械革命原厂-全能均衡.json").read_bytes()
    check(hashlib.sha256(raw).hexdigest() == PRESET_SHA, "参考预设已变更，请核对参考仓库版本")
    preset = json.loads(raw)
    preset["output"]["convolver#0"]["kernel-name"] = KERNEL
    flat = {"output": {"blocklist": [], "plugins_order": []}}
    files = {DATA / "irs" / f"{KERNEL}.irs": ir}
    for name, settings in ((PRESET, preset), (FLAT, flat),
                           (PROFILES["natural"], tuned(preset)),
                           (PROFILES["warm"], tuned(preset, warm=True))):
        files[DATA / "output" / f"{name}.json"] = json.dumps(settings, indent=2).encode()
    # EasyEffects initially reports the UCM sink with an empty route.
    for route in ("", "Speaker"):
        entry = {"device": SINK, "device-description": "Xingyao PTL Speaker",
                 "device-profile": route, "preset-name": PROFILES[profile]}
        files[DATA / "autoload/output" / f"{SINK}:{route}.json"] = json.dumps(entry).encode()
    return files


def select(profile, cab):
    """Also upgrade a previous two-preset install without resetting the EE database."""
    manifest = BACKUP / "files.json"
    check(manifest.is_file() and UNIT.exists(), "请先安装星耀扬声器校正")
    owned = json.loads(manifest.read_text())
    name = PROFILES[profile]
    if cab or not (DATA / "output" / f"{name}.json").exists():
        files = output_files(cab, profile)
        check((DATA / "irs" / f"{KERNEL}.irs").read_bytes() == files[DATA / "irs" / f"{KERNEL}.irs"],
              "当前使用的卷积核与驱动不一致")
        for key in ("natural", "warm"):
            path = DATA / "output" / f"{PROFILES[key]}.json"
            check(not path.exists() or str(path) in owned, f"已有同名预设：{path}")
        for key in ("natural", "warm"):
            path = DATA / "output" / f"{PROFILES[key]}.json"
            path.write_bytes(files[path])
            if str(path) not in owned:
                owned.append(str(path))
        manifest.write_text(json.dumps(owned))
    for route in ("", "Speaker"):
        path = DATA / "autoload/output" / f"{SINK}:{route}.json"
        entry = json.loads(path.read_text())
        check(entry["device"] == SINK, "设备不匹配")
        entry["preset-name"] = name
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry))
        tmp.replace(path)
    run("systemctl", "--user", "start", UNIT.name)
    if sp.check_output(["pactl", "get-default-sink"], text=True).strip() == SINK:
        run("easyeffects", "-l", name)
    print("内置扬声器默认预设：", name)


def install(cab):
    check(Path("/sys/class/dmi/id/board_name").read_text().strip() == "XINGYAO Series-P916F-PTL",
          "只支持 P916F-PTL")
    check(any("Subsystem Id: 0x1d05c008" in p.read_text() for p in Path("/proc/asound").glob("card*/codec#*")),
          "未检测到 1D05C008")
    check(SINK in sp.check_output(["pactl", "list", "short", "sinks"], text=True), "未发现内置扬声器")
    check(not BACKUP.exists() and not UNIT.exists(), "已经安装，请勿重复执行")
    check(sp.run(["pgrep", "-x", "-u", str(os.getuid()), "easyeffects"], stdout=sp.DEVNULL).returncode == 1,
          "请先退出 EasyEffects")
    for tool in ("easyeffects", "kwriteconfig6", "systemctl"):
        check(shutil.which(tool), f"缺少 {tool}")
    files = output_files(cab)
    for path in files:
        check(not path.exists(), f"保留已有文件，取消安装：{path}")
    check(not any((DATA / "autoload/output").glob("*.json")), "已有 EasyEffects 自动加载规则，请手动合并")
    BACKUP.mkdir(parents=True)
    if DB.exists():
        shutil.copytree(DB, BACKUP / "db")
    (BACKUP / "files.json").write_text(json.dumps([str(p) for p in files]))
    for path, data in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    DB.mkdir(parents=True, exist_ok=True)
    # On first construction EasyEffects reads the kernel before applying the preset.
    conv = DB / "convolverrc"
    if not conv.exists():
        conv.write_text(f"[soe][Convolver#0]\nautogain=false\nkernelName={KERNEL}\n")
    for group, key, value in [
        ("Window", "outputAutoloadingUsesFallback", "true"),
        ("Window", "outputAutoloadingFallbackPreset", FLAT),
        ("EffectsPipelines", "processAllInputs", "false"),
        ("EffectsPipelines", "processAllOutputs", "true"),
    ]:
        run("kwriteconfig6", "--file", DB / "easyeffectsrc", "--group", group, "--key", key, value)
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "systemd/xingyao-speakers.service", UNIT)
    run("systemctl", "--user", "daemon-reload")
    run("systemctl", "--user", "enable", "--now", UNIT.name)


def remove():
    manifest = BACKUP / "files.json"
    check(manifest.is_file(), "没有找到本程序的安装记录")
    if UNIT.exists():
        run("systemctl", "--user", "disable", "--now", UNIT.name)
        UNIT.unlink()
        run("systemctl", "--user", "daemon-reload")
    check(sp.run(["pgrep", "-x", "-u", str(os.getuid()), "easyeffects"], stdout=sp.DEVNULL).returncode == 1,
          "请退出其他 EasyEffects 进程，再次执行 remove")
    for path in json.loads(manifest.read_text()):
        Path(path).unlink(missing_ok=True)
    # Keep any settings changed while the service was installed.
    import tempfile
    saved = Path(tempfile.mkdtemp(prefix="speaker-removed-", dir=BACKUP.parent))
    if DB.exists():
        DB.rename(saved / "db")
    if (BACKUP / "db").exists():
        (BACKUP / "db").rename(DB)
    manifest.unlink()
    BACKUP.rmdir()
    print(f"已恢复安装前的 EasyEffects 配置。卸载时的设置保存在 {saved}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "remove", *PROFILES])
    parser.add_argument("--cab", type=Path)
    args = parser.parse_args()
    check(os.getuid() != 0, "请以桌面用户运行")
    if args.action == "install":
        install(args.cab)
    elif args.action == "remove":
        remove()
    else:
        select(args.action, args.cab)
