"""Run inside KDE after cargo build --release. Uses temporary read-only policies."""
import os
import pathlib
import subprocess as sp
import tempfile
import time

with tempfile.TemporaryDirectory() as tmp:
    cfg = pathlib.Path(tmp) / "xingyao"
    cfg.mkdir()
    (cfg / "config.toml").write_text("auto=false\nsync=false\nosd=false\n")
    tray = sp.Popen(["target/release/xingyao-ptl-ctl", "tray"],
                    env=dict(os.environ, XDG_CONFIG_HOME=tmp))
    try:
        time.sleep(1)
        services = sp.check_output(["busctl", "--user", "list"], text=True)
        name = next(line.split()[0] for line in services.splitlines()
                    if f"StatusNotifierItem-{tray.pid}-" in line)
        layout = sp.check_output([
            "busctl", "--user", "--json=short", "--", "call", name, "/MenuBar",
            "com.canonical.dbusmenu", "GetLayout", "iias", "0", "-1", "0"
        ], text=True)
        for label in ["性能模式", "内屏刷新率", "充电上限", "插拔电源自动切换",
                      "插电方案", "电池方案", "Fn+X", "快捷键屏幕提示", "退出星耀控制",
                      "切换延迟", "最近回读"]:
            assert label in layout, label
        print("KDE D-Bus menu OK:", name)
    finally:
        tray.terminate()
        tray.wait()
