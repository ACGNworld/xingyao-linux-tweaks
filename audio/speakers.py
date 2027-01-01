"""Install, verify or remove the P916F-PTL native SOF speaker profile."""
import argparse
import ctypes as c
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from sof_eq import build

CARD = "MECHREVO-XINGYAOSeries-XINGYAOSeries_P916F_PTL"
SINK = "alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__Speaker__sink"
SYSTEM = Path("/usr/share/alsa/ucm2")
BLOBS = SYSTEM / "blobs/sof/ipc4"
PROFILE = Path("Intel/sof-hda-dsp/HiFi-sof.conf")
MANUAL = Path("HDA-manual/HiFi-analog.conf")
MARKER = "# Manual headphone selection on P916F"
DATA = Path.home() / ".local/share/xingyao-audio"
ROOT = DATA / "sof-ucm2"
CONF = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
DROP = CONF / "systemd/user/wireplumber.service.d/xingyao-curve.conf"
ENV = "[Service]\nEnvironment=ALSA_CONFIG_UCM2=%h/.local/share/xingyao-audio/sof-ucm2\n"
LEGACY = "xingyao-speakers.service"
DRC = "Post Mixer Analog Playback DRC switch"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def profile(text):
    # alsa-ucm-conf 1.2.16.1 inverted both "Empty" conditions. Accept fixed releases too.
    for endpoint, var in (("Headphones", "hpvol"), ("Speaker", "spkvol")):
        old = f'True.SectionDevice."{endpoint}"'
        new = f'False.SectionDevice."{endpoint}"'
        text = text.replace(old, new)
        require(text.count(new) == 1 and 'Empty "${var:' + var + '}"' in text,
                "系统 UCM 条件已变更，请检查 HiFi-sof.conf")
    marker = "# Merge this to Speaker subtree in HDA/HiFi-analog.conf"
    require(text.count(marker) == 1 and "endpoint=Speaker drcswitch=on" in text and
            "endpoint=Headphone drcswitch=off" in text, "未知 SOF 路由，停止安装")
    return text.replace(marker, '''If.p916f {
\tCondition {
\t\tType String
\t\tString1 "${CardLongName}"
\t\tString2 "''' + CARD + '''"
\t}
\tTrue.Define.PostMixerAnalogPlaybackSpeakerIirBlob "${ConfTopDir}/p916f-iir.bin"
}

''' + marker)


def equalizer():
    return build((BLOBS / "eq_iir/highpass_100hz_0db_48khz.bin").read_bytes())


def manual_profile(text):
    jack = 'JackControl "${var:hpjack}"'
    require(text.count(jack) == 1 and 'SectionDevice."Headphones"' in text.split(jack)[0],
            "未知耳机检测配置，停止安装")
    return text.replace(jack, MARKER)


def enable_manual(root):
    hda = root / "HDA"
    target = root / MANUAL
    target.parent.mkdir()
    for src in hda.iterdir():
        if src.name == target.name:
            target.write_text(manual_profile(src.read_text()))
        else:
            (target.parent / src.name).symlink_to(src.resolve())
    require(target.is_file(), "缺少 HDA 模拟输出配置")
    hda.rename(root / "HDA-original")
    hda.symlink_to(MANUAL.parent)


def prepare(root, manual=False):
    # Keep system definitions live, including new DSP defaults on package updates.
    dirs = [Path(d) for d in (".", "Intel", "Intel/sof-hda-dsp", "conf.d",
                              "conf.d/sof-hda-dsp")]
    for folder in dirs:
        (root / folder).mkdir(exist_ok=True)
        for src in (SYSTEM / folder).iterdir():
            rel = src.relative_to(SYSTEM)
            if rel in dirs or rel == PROFILE:
                continue
            dest = root / rel
            if folder == dirs[-1] and src.is_symlink():
                dest.symlink_to(os.readlink(src))
            else:
                dest.symlink_to(src)
    (root / PROFILE).write_text(profile((SYSTEM / PROFILE).read_text()))
    (root / "p916f-iir.bin").write_bytes(equalizer())
    if manual:
        enable_manual(root)
    info = run("alsaucm", "-c", "hw:sofhdadsp", "dump", "text",
               env=dict(os.environ, ALSA_CONFIG_UCM2=str(root)))
    require("Speaker Playback Volume" in info and "Headphone Playback Volume" in info,
            "UCM 播放路由验证失败")


def controls(values=None):
    """Read ALSA TLVs; writing is reserved for rollback and removal."""
    lib = c.CDLL("libasound.so.2")
    ctl = c.c_void_p()
    result = {}

    def checked(code):
        if code < 0:
            raise OSError(-code, os.strerror(-code))

    checked(lib.snd_ctl_open(c.byref(ctl), b"hw:sofhdadsp", 0))
    try:
        for name in ("IIR Eq", "FIR Eq", "DRC"):
            elem = c.c_void_p()
            checked(lib.snd_ctl_elem_id_malloc(c.byref(elem)))
            try:
                lib.snd_ctl_elem_id_set_interface(elem, 2)
                lib.snd_ctl_elem_id_set_name(elem, f"Post Mixer Analog Playback {name} bytes".encode())
                if values is not None:
                    checked(lib.snd_ctl_elem_tlv_write(ctl, elem, values[name]))
                buf = c.create_string_buffer(8192)
                checked(lib.snd_ctl_elem_tlv_read(ctl, elem, buf, len(buf)))
                size = int.from_bytes(buf.raw[4:8], "little") + 8
                require(40 <= size <= len(buf), f"{name} 长度异常")
                result[name] = buf.raw[:size]
            finally:
                lib.snd_ctl_elem_id_free(elem)
    finally:
        lib.snd_ctl_close(ctl)
    return result


def drc_on():
    return "[on]" in run("amixer", "-c", "sofhdadsp", "sget", DRC)


def restore(values, enabled):
    run("amixer", "-q", "-c", "sofhdadsp", "sset", DRC, "off")
    require(controls(values) == values, "SOF 参数还原失败")
    if enabled:
        run("amixer", "-q", "-c", "sofhdadsp", "sset", DRC, "on")


def verify():
    expected = {"IIR Eq": equalizer(), "FIR Eq": (BLOBS / "eq_fir/pass.bin").read_bytes(),
                "DRC": (BLOBS / "drc/speaker_default.bin").read_bytes()}
    actual = controls()
    for name, value in expected.items():
        require(actual[name] == value, f"{name} 与星耀配置不匹配")
    require(drc_on(), "扬声器 DRC 未开启")
    require("easyeffects_sink" not in run("pactl", "list", "short", "sinks"),
            "EasyEffects 仍在运行，请退出后重试")
    print("P916F-PTL：原生 SOF 八段 IIR、直通 FIR 和扬声器 DRC 回读通过")


def restart():
    run("systemctl", "--user", "daemon-reload")
    run("systemctl", "--user", "restart", "wireplumber")
    for _ in range(60):
        if SINK in run("pactl", "list", "short", "sinks") and run("pactl", "get-default-sink") == SINK:
            return
        time.sleep(.1)
    raise RuntimeError("WirePlumber 未恢复内置扬声器")


def change(install, manual=None):
    existing = DROP.exists()
    require(not DROP.is_symlink() and not ROOT.is_symlink(), "配置路径为符号链接，停止操作")
    require(existing == ROOT.exists() and (not existing or
            (DROP.read_text() == ENV and (ROOT / "p916f-iir.bin").is_file()
             and "If.p916f" in (ROOT / PROFILE).read_text())), "已有其他配置，停止操作")
    if not install and not existing:
        print("未安装")
        return
    has_manual = (ROOT / MANUAL).is_file()
    if has_manual:
        require((ROOT / "HDA").is_symlink() and (ROOT / "HDA").readlink() == MANUAL.parent
                and MARKER in (ROOT / MANUAL).read_text(), "未知手动耳机配置，停止操作")
    if existing:
        # Only replace a generated overlay. Never discard extra local files.
        for entry in ROOT.rglob("*"):
            if not entry.is_symlink() and not entry.is_dir():
                require(entry.relative_to(ROOT) in (PROFILE, Path("p916f-iir.bin"), MANUAL),
                        f"发现额外文件，停止操作：{entry}")
    old = controls()
    enabled = drc_on()
    DATA.mkdir(parents=True, exist_ok=True)
    DROP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        stage, backup = Path(tmp) / "new", Path(tmp) / "previous"
        if install:
            prepare(stage, has_manual if manual is None else manual)
        legacy = install and (CONF / "systemd/user" / LEGACY).is_file()
        active = legacy and run("systemctl", "--user", "show", LEGACY,
                                "-p", "ActiveState", "--value") == "active"
        if active:
            run("systemctl", "--user", "stop", LEGACY)
        try:
            require("easyeffects_sink" not in run("pactl", "list", "short", "sinks"),
                    "请退出 EasyEffects 并关闭其独立自启")
            if existing:
                ROOT.rename(backup)
            if install:
                stage.rename(ROOT)
                DROP.write_text(ENV)
            else:
                DROP.unlink()
                # Older UCM never programs the DSP; clear the cached speaker response.
                restore({key: (BLOBS / path).read_bytes() for key, path in
                         (("IIR Eq", "eq_iir/pass.bin"), ("FIR Eq", "eq_fir/pass.bin"),
                          ("DRC", "drc/passthrough.bin"))}, False)
            restart()
            if install:
                verify()
                if legacy:
                    run("systemctl", "--user", "disable", LEGACY)
            else:
                print("已恢复系统 UCM")
        except BaseException:
            if backup.exists() or (not existing and ROOT.exists()):
                if ROOT.exists():
                    ROOT.rename(stage)
                if existing:
                    backup.rename(ROOT)
                    DROP.write_text(ENV)
                else:
                    DROP.unlink(missing_ok=True)
                restore(old, enabled)
                restart()
            if active:
                run("systemctl", "--user", "start", LEGACY)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "check", "remove"))
    parser.add_argument("--manual-headphones", action=argparse.BooleanOptionalAction,
                        help="安装时允许手动选择未检测到的耳机，省略则沿用已有设置")
    args = parser.parse_args()
    action = args.action
    if action != "install" and args.manual_headphones is not None:
        parser.error("耳机检测选项仅适用于 install")
    require(os.geteuid() != 0, "请用普通桌面用户运行")
    pci = Path("/sys/bus/pci/devices/0000:00:1f.3")
    require(CARD in Path("/proc/asound/cards").read_text() and
            (pci / "subsystem_vendor").read_text().strip() == "0x1d05" and
            (pci / "subsystem_device").read_text().strip() == "0xc008",
            "仅支持星耀 P916F-PTL / 1D05C008")
    if action == "check":
        require(SINK in run("pactl", "list", "short", "sinks"), "请先拔下耳机")
        verify()
        return
    require(run("pactl", "get-default-sink") == SINK, "请先拔下耳机并选择内置扬声器")
    require(not run("pactl", "list", "short", "sink-inputs") and
            not run("pactl", "list", "short", "source-outputs"), "请先停止播放和录音")
    change(action == "install", args.manual_headphones)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
