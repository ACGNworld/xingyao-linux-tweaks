"""Regenerate the embedded StatusNotifierItem pixmaps after editing the SVG."""
from pathlib import Path
from subprocess import check_output

base = Path(__file__).parent
for size in (16, 22, 24, 32, 48, 64):
    png = check_output(["rsvg-convert", "-w", str(size), base / "xingyao.svg"])
    rgba = check_output(["magick", "png:-", "-depth", "8", "rgba:-"], input=png)
    assert len(rgba) == size * size * 4
    argb = bytearray(len(rgba))
    for i in range(4):
        argb[i::4] = rgba[(i + 3) % 4::4]
    (base / f"{size}.argb").write_bytes(argb)
