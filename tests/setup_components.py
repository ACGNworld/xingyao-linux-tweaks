"""Exercise the component manager with a temporary filesystem and simulated services."""
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import setup as app


class Dependencies(unittest.TestCase):
    def test_fresh_machine(self):
        result = subprocess.CompletedProcess([], 127, stdout="rust\nalsa-utils\n")
        with patch.object(shutil, "which", return_value=None), \
                patch.object(subprocess, "run", return_value=result) as check:
            self.assertEqual(app.dependencies(app.RECOMMENDED), ["rust", "alsa-utils"])
        cmd = check.call_args.args[0]
        self.assertEqual(cmd[:2], ["pacman", "-T"])
        self.assertEqual(cmd.count("rust"), 1)
        self.assertEqual(cmd.count("alsa-utils"), 1)
        self.assertIn("gcc", cmd)
        self.assertIn("power-profiles-daemon", cmd)
        self.assertNotIn("fprintd", cmd)

    def test_existing_toolchain(self):
        with patch.object(shutil, "which", return_value="/home/test/.cargo/bin/cargo"), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout="")) as check:
            self.assertEqual(app.dependencies(["core"]), [])
        self.assertNotIn("rust", check.call_args.args[0])


class Components(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.callback(os.chdir, Path.cwd())
        base = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.hw = dict(board="XINGYAO Series-P916F-PTL", vendor="MECHREVO",
                       bios="1.00", desktop="KDE", session="wayland", os="CachyOS",
                       codec=True, sof=True, finger=True, lock="原版")
        self.calls = []
        self.enabled = set()
        self.active = set()
        self.sink = "HDMI1"
        self.playback = ""
        self.enrolled = " - #0: right-index-finger"
        self.stack.enter_context(patch.multiple(
            app, SYSTEM=base / "system", USER=base / "user", LIB=base / "lib",
            CTL=base / "bin/ctl", AUTO=base / "auto.py", EQ=base / "eq",
            PREVIOUS=base / "previous", DROP=base / "drop", machine=lambda: self.hw,
            query=self.query, run=self.run_command, dependencies=lambda names: []))
        self.stack.enter_context(patch.object(app.os, "geteuid", return_value=1000))
        self.stack.enter_context(patch.object(app.shutil, "which", return_value="/usr/bin/pacman"))
        self.stack.enter_context(patch.object(app.subprocess, "run", side_effect=AssertionError))

    def query(self, *args):
        if args[0] == "systemctl":
            if "is-enabled" in args:
                return "enabled" if args[-1] in self.enabled else ""
            if "is-active" in args:
                return "active" if args[-1] in self.active else ""
            return "success"
        if args[0] == "amixer":
            return "values=off"
        if args[0] == "fprintd-list":
            return self.enrolled
        if args[0] == "pactl":
            return {"sinks": "HDMI1\n" + app.SPEAKER, "get-default-sink": self.sink,
                    "sink-inputs": self.playback}.get(args[-1], "")
        return ""

    def run_command(self, *args):
        self.calls.append(args)
        if args[0] == "sudo":
            args = args[1:]
        if args[0] == "install":
            dst = args[-1]
            dst.parent.mkdir(exist_ok=True, parents=True)
            if str(args[-2]).startswith("target/"):
                dst.touch()
            else:
                shutil.copyfile(args[-2], dst)
        elif args[0] == "rm":
            args[-1].unlink(missing_ok=True)
        elif args[0] == "systemctl":
            if "enable" in args:
                self.enabled.update(args[args.index("enable")+1:])
            if "restart" in args:
                self.active.add(args[-1])
            if "disable" in args:
                self.enabled.discard(args[-1])
                self.active.discard(args[-1])
        elif args[0] == "pactl":
            self.sink = args[-1]
        elif "audio/speakers.py" in args:
            self.assertEqual(self.sink, app.SPEAKER)
            if args[-1] == "install":
                app.DROP.touch()
                app.EQ.mkdir(exist_ok=True)
                (app.EQ / "p916f-iir.bin").touch()
            else:
                app.DROP.unlink()
                shutil.rmtree(app.EQ)
        elif "fingerprint/lockscreen.py" in args:
            self.hw["lock"] = "原版" if args[-1] == "remove" else "已启用"
        elif args[0] not in ("cargo", "pacman"):
            self.fail(args)

    def invoke(self, *args):
        with patch.object(sys, "argv", ["setup.py", *args]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return app.main()

    def test_recommended_update_remove(self):
        with patch("builtins.input", side_effect=["1", "y"]):
            self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.hw["lock"], "原版")
        self.assertEqual(self.sink, "HDMI1")
        self.assertIn(f"SocketUser={os.getuid()}", (app.SYSTEM / "xingyao-mode.socket").read_text())
        self.assertEqual(self.invoke("update", "-y"), 0)
        self.assertEqual(self.invoke("install", "fingerprint", "-y"), 0)
        self.assertEqual(self.hw["lock"], "已启用")
        self.assertEqual(self.invoke("remove", "-y"), 0)
        self.assertFalse(self.enabled or self.active)
        self.assertFalse(any(app.installed(name, self.hw) for name in app.NAMES))
        self.calls.clear()
        self.assertEqual(self.invoke("remove", "-y"), 0)
        self.assertFalse(self.calls)

    def test_rename_legacy_command(self):
        legacy = app.CTL.with_name("xingyao-ctl")
        legacy.parent.mkdir()
        legacy.touch()
        self.assertEqual(self.invoke("update", "-y"), 0)
        self.assertTrue(app.CTL.exists())
        self.assertFalse(legacy.exists())

    def test_read_only_and_cancel(self):
        for flags in (["status"], ["--dry-run"], ["update"], ["install", "all", "--dry-run"]):
            self.assertEqual(self.invoke(*flags), 0)
        with patch("builtins.input", return_value="n"):
            self.assertEqual(self.invoke("install"), 0)
        self.assertFalse(self.calls)

    def test_package_conflict(self):
        with patch.object(app, "query", return_value="xingyao-ptl-ctl 0.1"):
            self.assertEqual(self.invoke("install", "core", "-y"), 1)
        self.assertFalse(self.calls)

    def test_unsupported_board(self):
        self.hw.update(board="other", sof=False)
        self.assertEqual(self.invoke("install", "all", "-y"), 1)
        self.assertFalse(self.calls)

    def test_bios_and_fingerprint_guards(self):
        self.hw.update(bios="2.00")
        self.enrolled = "No fingerprints"
        self.assertEqual(self.invoke("install", "core", "fingerprint", "-y"), 1)
        self.assertFalse(self.calls)
        self.hw.update(lock="")
        self.assertEqual(self.invoke("install", "fingerprint", "-y"), 1)
        self.assertFalse(self.calls)

    def test_custom_partial_failure(self):
        self.playback = "active"
        with patch("builtins.input", side_effect=["2", "2 3", "y"]):
            self.assertEqual(self.invoke(), 1)
        self.assertTrue(app.AUTO.exists())
        self.assertFalse(app.DROP.exists() or app.CTL.exists())
        self.assertEqual(self.sink, "HDMI1")

    def test_missing_firmware(self):
        self.hw.update(sof=False, codec=False)
        self.assertEqual(self.invoke("install", "headphones", "-y"), 1)
        self.assertEqual(self.calls, [("sudo", "pacman", "-S", "--needed", "sof-firmware")])

    def test_restore_output_on_error(self):
        def fail_eq(*args):
            if "audio/speakers.py" in args:
                raise RuntimeError("bad UCM")
            self.run_command(*args)
        with patch.object(app, "run", fail_eq):
            self.assertEqual(self.invoke("install", "speakers", "-y"), 1)
        self.assertEqual(self.sink, "HDMI1")


if __name__ == "__main__":
    unittest.main()
