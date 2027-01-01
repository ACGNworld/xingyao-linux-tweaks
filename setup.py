"""星耀 14 CachyOS 桌面组件管理。"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HOME = Path.home()
USER = Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config")) / "systemd/user"
SYSTEM = Path("/etc/systemd/system")
LIB = Path("/usr/local/libexec")
CTL = Path("/usr/local/bin/xingyao-ptl-ctl")
AUTO = HOME / ".local/libexec/xingyao-auto-output.py"
EQ = HOME / ".local/share/xingyao-audio/sof-ucm2"
DROP = USER / "wireplumber.service.d/xingyao-curve.conf"
PREVIOUS = HOME / ".local/state/xingyao-audio/previous-sink"
LOCK = ["/usr/bin/python", "-I", "fingerprint/lockscreen.py"]
# Keep the script directory on sys.path for the sibling sof_eq module.
SPEAKERS = ["/usr/bin/python", "-Es", "audio/speakers.py"]
SPEAKER = "alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__Speaker__sink"
NAMES = {
    "core": "托盘、Fn 提示、电源与性能联动、限充",
    "headphones": "有线耳机检测与自动切换",
    "speakers": "内置扬声器 SOF 校正",
    "fingerprint": "KDE 锁屏指纹监听（影响所有用户）",
}
RECOMMENDED = ("core", "headphones", "speakers")
DEPS = {
    "core": "libkscreen qt6-tools polkit util-linux libnotify wireplumber plasma-workspace powerdevil",
    "headphones": "alsa-utils libpulse pipewire-pulse wireplumber sof-firmware alsa-ucm-conf",
    "speakers": "alsa-utils libpulse pipewire-pulse wireplumber sof-firmware alsa-ucm-conf",
    "fingerprint": "fprintd libfprint plasma-desktop",
}


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def query(*args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=10)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def run(*args):
    subprocess.run(args, check=True)


def machine():
    dmi = Path("/sys/class/dmi/id")
    usb = Path("/sys/bus/usb/devices")
    return dict(
        vendor=read(dmi / "board_vendor"), board=read(dmi / "board_name"),
        bios=read(dmi / "bios_version"),
        os=next((line[12:].strip('"') for line in read("/etc/os-release").splitlines()
                 if line.startswith("PRETTY_NAME=")), "未知"),
        desktop=os.getenv("XDG_CURRENT_DESKTOP", ""),
        session=os.getenv("XDG_SESSION_TYPE", ""),
        codec=any(read(p / "vendor_id") == "0x10ec0256" and read(p / "subsystem_id") == "0x1d05c008"
                  for p in Path("/sys/class/sound").glob("hwC*D0")),
        sof="sofhdadsp" in read("/proc/asound/cards"),
        finger=any(read(p / "idVendor") == "2808" and read(p / "idProduct") == "1579"
                   for p in usb.iterdir()) if usb.exists() else False,
        lock=query(*LOCK, "check"),
    )


def packaged_core():
    return any(query("pacman", "-Q", pkg) for pkg in ("xingyao-ptl-ctl", "xingyao-ctl"))


def incompatible(name, hw):
    if hw["board"] != "XINGYAO Series-P916F-PTL" or hw["vendor"] != "MECHREVO":
        return "仅支持 MECHREVO P916F-PTL"
    if "KDE" not in hw["desktop"].split(":") or hw["session"] != "wayland":
        return "请在 KDE Wayland 桌面终端中运行"
    if not shutil.which("pacman"):
        return "仅支持使用 pacman 的 CachyOS / Arch 系统"
    if name == "core":
        if hw["bios"] != "1.00":
            return "性能助手仅验证了 BIOS 1.00"
        if packaged_core():
            return "已使用 Arch 包安装，不能与脚本版混用"
    if name in ("headphones", "speakers"):
        if not hw["codec"] or not hw["sof"]:
            return "未检测到 ALC256 1d05:c008 / sofhdadsp，请安装 sof-firmware 并重启后重试"
        if (EQ / "HDA-manual").exists():
            return "请先按 README 从旧版手动耳机模式迁移"
    if name == "fingerprint":
        if not hw["finger"]:
            return "未找到 FocalTech 2808:1579"
        if not hw["lock"]:
            return "锁屏文件与已验证版本不符"
    return ""


def files(name):
    # Single inventory for detection, installation and removal, including older script installs.
    if name == "core":
        return [
            ("target/release/xingyao-ptl-ctl", CTL),
            ("target/release/xingyao-charge", LIB / "xingyao-charge"),
            ("target/release/xingyao-mode", LIB / "xingyao-mode"),
            ("systemd/xingyao-mode@.service", SYSTEM / "xingyao-mode@.service"),
            ("systemd/xingyao-mode.socket", SYSTEM / "xingyao-mode.socket"),
            ("systemd/xingyao-charge.service", SYSTEM / "xingyao-charge.service"),
            ("systemd/xingyao.service", USER / "xingyao.service"),
        ]
    if name == "headphones":
        return [
            ("audio/jack_detect.py", LIB / "xingyao-jack-detect.py"),
            ("systemd/xingyao-jack-detect.service", SYSTEM / "xingyao-jack-detect.service"),
            ("audio/auto_output.py", AUTO),
            ("systemd/xingyao-auto-output.service", USER / "xingyao-auto-output.service"),
        ]
    return []


def installed(name, hw):
    if name == "core" and CTL.with_name("xingyao-ctl").is_file():
        return True
    if name == "fingerprint":
        return hw["lock"] in ("已启用", "旧版")
    if name == "speakers":
        return DROP.exists() or EQ.exists()
    return any(dst.exists() for _, dst in files(name))


def health(name, hw):
    if not installed(name, hw):
        return "未安装"
    if name == "fingerprint":
        return hw["lock"]
    if name == "speakers":
        if not (DROP.is_file() and (EQ / "p916f-iir.bin").is_file()):
            return "配置不完整"
        if query("pactl", "get-default-sink") != SPEAKER:
            return "已配置（切到内置扬声器后可回读）"
        return "已启用" if query(*SPEAKERS, "check") else "SOF 回读失败"
    missing = [dst.name for _, dst in files(name) if not dst.is_file()]
    if missing:
        return "缺少 " + ", ".join(missing)
    for _, dst in files(name):
        if dst.parent not in (SYSTEM, USER) or "@" in dst.name:
            continue
        ctl = ["systemctl", "--user"] if dst.parent == USER else ["systemctl"]
        if query(*ctl, "is-enabled", dst.name) != "enabled":
            return f"{dst.name} 未启用"
        if dst.parent == USER or dst.suffix == ".socket":
            if query(*ctl, "is-active", dst.name) != "active":
                return f"{dst.name} 未运行"
        elif query(*ctl, "show", "-p", "Result", "--value", dst.name) != "success":
            return f"{dst.name} 执行失败"
    return "已启用"


def report(hw):
    print(f"\n星耀 14 · {hw['board']}  BIOS {hw['bios']}")
    print(f"{hw['os']} · {hw['desktop']} {hw['session']} · {query('pacman', '-Q', 'plasma-desktop')}")
    print("声卡：", "ALC256 1d05:c008" if hw["codec"] else "未匹配",
          " / SOF" if hw["sof"] else "", "  指纹：", "FocalTech 2808:1579" if hw["finger"] else "未匹配")
    for i, (key, title) in enumerate(NAMES.items(), 1):
        reason = incompatible(key, hw)
        print(f"  {i}. {title}：{health(key, hw)}" + (f" · {reason}" if reason else ""))
    if installed("headphones", hw):
        sink = query("pactl", "get-default-sink")
        endpoint = sink.split("__")[-2] if "__" in sink else sink
        print("当前默认输出：", {"Headphones": "有线耳机", "Speaker": "内置扬声器"}.get(
            endpoint, endpoint or "未知"))


def dependencies(names):
    packages = set()
    for name in names:
        packages.update(DEPS[name].split())
    if "core" in names:
        for cmd, package in (("powerprofilesctl", "power-profiles-daemon"), ("cc", "gcc"),
                             ("cargo", "rust"), ("rustc", "rust")):
            if not shutil.which(cmd):
                packages.add(package)
    if not packages:
        return []
    p = subprocess.run(["pacman", "-T", *sorted(packages)], text=True, stdout=subprocess.PIPE)
    if p.returncode not in (0, 127):
        raise RuntimeError("pacman 依赖检查失败")
    return p.stdout.split()


def deploy(name, remove):
    system = ["sudo", "systemctl"]
    user = ["systemctl", "--user"]
    entries = files(name)
    for _, dst in entries:
        if dst.is_symlink():
            raise RuntimeError(f"目标为符号链接，停止操作：{dst}")
    if name == "core" and not remove:
        run("cargo", "build", "--locked", "--release")
    if remove:
        for _, dst in reversed(entries):
            if dst.exists() and dst.parent in (USER, SYSTEM) and "@" not in dst.name:
                run(*(user if dst.parent == USER else system), "disable", "--now", dst.name)
        if name == "headphones":
            PREVIOUS.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for src, dst in entries:
            prefix = [] if dst.parent == USER or dst == AUTO else ["sudo"]
            if remove:
                run(*prefix, "rm", "-f", dst)
                continue
            if dst.suffix == ".socket":
                output = Path(tmp) / dst.name
                output.write_text(Path(src).read_text().replace("@UID@", str(os.getuid())))
                src = output
            mode = "755" if str(src).startswith("target/") else "644"
            run(*prefix, "install", "-Dm" + mode, src, dst)
    run(*system, "daemon-reload")
    run(*user, "daemon-reload")
    legacy = CTL.with_name("xingyao-ctl")
    if name == "core" and legacy.is_file() and not legacy.is_symlink():
        run("sudo", "rm", "-f", legacy)
    if remove:
        return
    if name == "headphones":
        run(*system, "start", "xingyao-jack-detect.service")
        run(*system, "enable", "xingyao-jack-detect.service")
        unit = "xingyao-auto-output.service"
    else:
        run(*system, "enable", "xingyao-mode.socket", "xingyao-charge.service")
        run(*system, "restart", "xingyao-mode.socket")
        unit = "xingyao.service"
    run(*user, "enable", unit)
    run(*user, "restart", unit)


def speakers(remove):
    for stream in ("sink-inputs", "source-outputs"):
        if query("pactl", "list", "short", stream):
            raise RuntimeError("请先停止播放和录音，再单独处理 speakers")
    if "values=off" not in query("amixer", "-c", "sofhdadsp", "cget", "iface=CARD,name='Headphone Jack'"):
        raise RuntimeError("请先拔下耳机并确认插孔状态")
    before = query("pactl", "get-default-sink")
    if not before or SPEAKER not in query("pactl", "list", "short", "sinks"):
        raise RuntimeError("请在 KDE 音频设置选择内置扬声器后重试")
    try:
        if before != SPEAKER:
            run("pactl", "set-default-sink", SPEAKER)
        run(*SPEAKERS, "remove" if remove else "install")
    finally:
        if before != SPEAKER and before in query("pactl", "list", "short", "sinks"):
            run("pactl", "set-default-sink", before)


def apply(name, remove):
    if name == "speakers":
        speakers(remove)
    elif name == "fingerprint":
        if not remove:
            enrolled = query("fprintd-list", query("id", "-un"))
            if not re.search(r"(?m)^\s*-\s*#\d+:\s*\S+", enrolled):
                raise RuntimeError("请先在 KDE 录入并验证指纹，再安装 fingerprint")
        run("sudo", *LOCK, "remove" if remove else "install")
    else:
        deploy(name, remove)


def menu():
    print("\n1 推荐安装（主程序、耳机、扬声器）    2 自定义安装")
    print("3 更新已安装组件    4 检查状态    5 卸载    0 退出")
    choice = input("请选择 [0]：").strip()
    if choice in ("", "0"):
        return "status", []
    if choice not in ("1", "2", "3", "4", "5"):
        raise ValueError("未知选项")
    action = {"1": "install", "2": "install", "3": "update", "4": "status", "5": "remove"}[choice]
    names = []
    if choice in ("2", "5"):
        ids = input("输入上方组件编号，用空格分隔（如 1 2），或 all：").split()
        if ids == ["all"]:
            names = list(NAMES)
        elif ids and all(i in ("1", "2", "3", "4") for i in ids):
            names = [list(NAMES)[int(i)-1] for i in ids]
        else:
            raise ValueError("未选择有效组件")
    return action, names


def main():
    parser = argparse.ArgumentParser(prog="./install.sh", description=__doc__)
    parser.add_argument("action", nargs="?", choices=["install", "update", "status", "remove"])
    parser.add_argument("components", nargs="*", help="core headphones speakers fingerprint 或 all")
    parser.add_argument("--dry-run", action="store_true", help="仅检查并列出计划")
    parser.add_argument("-y", "--yes", action="store_true", help="跳过本程序的确认，不跳过 sudo 和 pacman")
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error("请用普通桌面用户运行")
    os.chdir(Path(__file__).resolve().parent)
    hw = machine()
    report(hw)
    action, names = args.action, args.components
    if not action:
        action, names = ("install", []) if args.dry_run else menu()
    if action == "status":
        if names:
            parser.error("status 显示所有组件，不接受组件参数")
        return 0
    if names == ["all"]:
        names = list(NAMES)
    if set(names) - NAMES.keys():
        parser.error("未知组件：" + " ".join(sorted(set(names) - NAMES.keys())))
    remove = action == "remove"
    requested = names or (RECOMMENDED if action == "install" else list(NAMES))
    plan, skipped = [], []
    for name in reversed(NAMES) if remove else NAMES:
        if name not in requested or (action != "install" and not installed(name, hw)):
            continue
        reason = "" if remove else incompatible(name, hw)
        if remove and name == "core" and packaged_core():
            reason = "检测到 Arch 包版主程序，请先检查安装来源，避免停用包管理的服务"
        if reason:
            print(f"跳过 {name}：{reason}")
            skipped.append(name)
        else:
            plan.append(name)
    missing = [] if remove else dependencies(plan)
    needs_firmware = (not hw["sof"] and hw["board"] == "XINGYAO Series-P916F-PTL"
                      and hw["vendor"] == "MECHREVO" and shutil.which("pacman")
                      and set(skipped) & {"headphones", "speakers"}
                      and not query("pacman", "-Q", "sof-firmware"))
    if needs_firmware:
        missing.append("sof-firmware")
        print("可先安装 SOF 固件，重启后重新安装音频组件。")
    if not plan and not missing:
        print("没有可执行的操作。")
        return int(bool(skipped))
    print("\n计划", {"remove": "卸载", "install": "安装或更新", "update": "更新"}[action],
          "、".join(plan) or "仅安装依赖")
    if not remove:
        print("缺少依赖：" + (" ".join(missing) if missing else "无"))
    if "speakers" in plan or "headphones" in plan:
        print("请先拔下耳机，停止播放、录音并退出 EasyEffects。音频服务可能重启。")
    if "fingerprint" in plan and not remove:
        print("锁屏修改影响所有用户。请事先在 KDE 录入并验证指纹。")
    if remove:
        print("保留个人设置、限充记录、当前硬件状态及系统依赖。")
    if args.dry_run:
        return int(bool(skipped))
    if not args.yes and input("继续？[y/N] ").strip().lower() not in ("y", "yes"):
        return 0
    if missing:
        run("sudo", "pacman", "-S", "--needed", *missing)
    failed = []
    for name in plan:
        print(f"\n→ {NAMES[name]}", flush=True)
        try:
            apply(name, remove)
            state = health(name, machine())
            if state != ("未安装" if remove else "已启用") and not (
                    not remove and name == "speakers" and state.startswith("已配置")):
                raise RuntimeError(state)
            print(f"✓ {name}：{state}")
        except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
            print(f"✗ {name}：{error}", file=sys.stderr)
            failed.append(name)
    print("\n完成：", "、".join(n for n in plan if n not in failed) or "无",
          "  跳过：", "、".join(skipped) or "无", "  失败：", "、".join(failed) or "无")
    if failed:
        print("修复后重试：./install.sh", "remove" if remove else "install", *failed)
    return int(bool(failed or skipped))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
    except (EOFError, KeyboardInterrupt):
        sys.exit("操作已取消")
