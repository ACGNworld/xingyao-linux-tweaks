"""Switch SOF profiles on jack edges and remember the last non-headphone sink."""
import os
from pathlib import Path
import subprocess
import time

BASE = "pci-0000_00_1f.3-platform-skl_hda_dsp_generic"
PREFIX = f"alsa_output.{BASE}.HiFi__"
HP = PREFIX + "Headphones__sink"
SPK = PREFIX + "Speaker__sink"
STATE = Path.home() / ".local/state/xingyao-audio/previous-sink"


def run(*args):
    return subprocess.check_output(args, text=True, timeout=5).strip()


def plugged():
    result = run("amixer", "-c", "sofhdadsp", "cget", "iface=CARD,name='Headphone Jack'")
    value = result.split("values=")[-1]
    if value not in ("on", "off"):
        raise RuntimeError(result)
    return value == "on"


def sinks():
    return {line.split()[1] for line in run("pactl", "list", "short", "sinks").splitlines()}


def select(inserted, previous):
    profile = "HDMI1, HDMI2, HDMI3, "
    profile += "Headphones, Mic1, Mic2" if inserted else "Mic1, Mic2, Speaker"
    endpoint = HP if inserted else SPK
    if endpoint not in sinks():
        run("pactl", "set-card-profile", "alsa_card." + BASE, f"HiFi ({profile})")
    for _ in range(30):
        available = sinks()
        if endpoint in available:
            target = HP if inserted else previous if previous in available else SPK
            run("pactl", "set-default-sink", target)
            if run("pactl", "get-default-sink") == target:
                print("selected", target, flush=True)
                return
        time.sleep(.1)
    raise RuntimeError("SOF output unavailable")


def monitor(events):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    previous = STATE.read_text().strip() if STATE.exists() else SPK
    last = None
    while True:
        inserted = plugged()
        if inserted != last and (inserted or last is not None or HP in sinks()):
            select(inserted, previous)
        if not inserted:
            current = run("pactl", "get-default-sink")
            if current not in ("", HP, "auto_null") and (current != previous or not STATE.exists()):
                STATE.write_text(current + "\n")
                previous = current
        last = inserted
        for event in events:
            if " on card " in event or " on server " in event:
                break
        else:
            raise RuntimeError("PulseAudio connection closed")


if __name__ == "__main__":
    os.environ["LC_ALL"] = "C"
    with subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, text=True) as proc:
        try:
            monitor(proc.stdout)
        finally:
            proc.terminate()
