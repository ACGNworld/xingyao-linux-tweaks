"""Release the ALC256 headphone detector reset on the P916F-PTL."""
import fcntl
from pathlib import Path
import struct
import time


def fix(verb):
    if verb(0, 0xf00) != 0x10ec0256 or verb(1, 0xf20) != 0x1d05c008:
        raise RuntimeError("unexpected codec or subsystem")
    # Linux alc_combo_jack_hp_jd_restart(): ALC256 HP JD reset is coef 0x1b bit 15.
    old = verb(0x20, 0xd00)
    if not 0 <= old <= 0xffff:
        raise RuntimeError("invalid coefficient index")
    try:
        verb(0x20, 0x500, 0x1b)
        value = verb(0x20, 0xc00)
        if value == 0x8a4b:
            verb(0x20, 0x500, 0x1b)
            verb(0x20, 0x400, value & ~0x8000)
            time.sleep(.1)
            verb(0x20, 0x500, 0x1b)
            value = verb(0x20, 0xc00)
        if value & 0x8000 or value > 0xffff:
            raise RuntimeError(f"unexpected HP JD coefficient {value:#x}")
        print(f"HP JD coef={value:#x}, pin sense={verb(0x21, 0xf09):#x}")
    finally:
        verb(0x20, 0x500, old)


def main():
    if Path("/sys/class/dmi/id/board_name").read_text().strip() != "XINGYAO Series-P916F-PTL":
        raise SystemExit("unsupported board")
    for _ in range(60):
        for hw in Path("/sys/class/sound").glob("hwC*D0"):
            if (hw / "subsystem_id").read_text().strip() != "0x1d05c008":
                continue
            with (Path("/dev/snd") / hw.name).open("rb", buffering=0) as device:
                def verb(node, command, param=0):
                    packet = struct.pack("II", node << 24 | command << 8 | param, 0)
                    result = fcntl.ioctl(device, 0xc0084811, packet)  # HDA_IOCTL_VERB_WRITE
                    return struct.unpack("II", result)[1]
                fix(verb)
                return
        time.sleep(.25)
    raise SystemExit("codec not found")


if __name__ == "__main__":
    main()
