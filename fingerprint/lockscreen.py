#!/usr/bin/python -I
"""Opt-in direct fingerprint listening for the reviewed Plasma 6.8.4 lock screen."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

QML = Path("/usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/LockScreenUi.qml")
SHA = "fa777ee2b5a581cab864e73855cf5bc0f08f0e02c58ec712b5eca70294ca5b50"
BACKUP = Path("/var/lib/xingyao") / f"LockScreenUi.{SHA}.qml"


def patch(original, legacy=False):
    if hashlib.sha256(original).hexdigest() != SHA:
        raise SystemExit("锁屏文件与已验证的 Plasma 6.8.4 不同，未修改。")
    text = original.decode()
    start = "Component.onCompleted: launchAnimation.start();"
    timer = "running: !authenticator.unlocked && parent.uiVisible"
    if text.count(start) != 1 or text.count(timer) != 1:
        raise SystemExit("锁屏 QML 结构不匹配")
    if legacy:
        return text.replace(start, """Component.onCompleted: {
            launchAnimation.start();
            lockScreenRoot.uiVisible = true;
        }""").replace(timer, "running: !authenticator.unlocked").encode()
    # Let the existing heartbeat make the first request after the window is attached.
    # Forcing uiVisible in onCompleted races Window.window and the PAM workers.
    return text.replace(timer, "running: !authenticator.unlocked && lockScreenRoot.Window.window !== null").encode()


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        out.write(data)
        os.fchmod(out.fileno(), 0o644)
    os.replace(out.name, path)


def main(action):
    current = QML.read_bytes()
    original = BACKUP.read_bytes() if BACKUP.exists() else current
    modified = patch(original)
    if current not in (original, modified, patch(original, legacy=True)):
        raise SystemExit("检测到新版或其他改动，拒绝覆盖。")
    if action == "check":
        print("已启用" if current == modified else ("原版" if current == original else "旧版"))
        return
    if action == "preview":
        sys.stdout.buffer.write(modified)
        return
    if os.geteuid() != 0:
        raise SystemExit("需要管理员权限")
    target = modified if action == "install" else original
    if current == target:
        return
    if action == "install":
        BACKUP.parent.mkdir(exist_ok=True)
        if not BACKUP.exists():
            write(BACKUP, original)
    write(QML, target)
    print("锁屏文件已更新，下次锁屏生效。")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("check", "preview", "install", "remove"):
        raise SystemExit("lockscreen.py check|preview|install|remove")
    main(sys.argv[1])
