"""Offline SOF regression tests. Never touch the desktop sound server."""
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import speakers as audio


class SpeakerTests(unittest.TestCase):
    def test_measured_profile(self):
        stock = bytearray(128)
        struct.pack_into("<6I", stock, 0, 3, 120, 0x34464F53, 0, 88, 0x0301A000)
        struct.pack_into("<3I", stock, 40, 88, 2, 1)
        blob = audio.build(stock)
        self.assertEqual(len(blob), 324)
        self.assertEqual(hashlib.sha256(blob).hexdigest(),
                         "1f3e23b0ba7405444e7f2590cfef67d9659e3be3c292ffb464effbcf797459fe")
        with self.assertRaises(ValueError):
            audio.build(stock[:100])

    def test_ucm_versions(self):
        text = '''Empty "${var:hpvol}"
True.SectionDevice."Headphones" { endpoint=Headphone drcswitch=off }
# Merge this to Speaker subtree in HDA/HiFi-analog.conf
Empty "${var:spkvol}"
True.SectionDevice."Speaker" { endpoint=Speaker drcswitch=on }'''
        fixed = text.replace("True.SectionDevice", "False.SectionDevice")
        result = audio.profile(text)
        self.assertEqual(result, audio.profile(fixed))
        self.assertEqual(result.count("False.SectionDevice"), 2)
        self.assertEqual(result.count("p916f-iir.bin"), 1)
        self.assertIn(audio.CARD, result)
        with self.assertRaises(RuntimeError):
            audio.profile("unknown UCM")

    def test_install_update_rollback_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "sof-ucm2"
            drop = base / "user/override.conf"
            for name in ("eq_iir/pass.bin", "eq_fir/pass.bin", "drc/passthrough.bin"):
                (base / name).parent.mkdir()
                (base / name).write_bytes(b"pass")

            def prepare(stage, manual):
                (stage / audio.PROFILE).parent.mkdir(parents=True)
                (stage / audio.PROFILE).write_text("If.p916f")
                (stage / "p916f-iir.bin").write_bytes(b"new")
                if manual:
                    (stage / "HDA").symlink_to(base / "stock")
                    audio.enable_manual(stage)

            with patch.multiple(audio, ROOT=root, DROP=drop, DATA=base, CONF=base,
                                BLOBS=base, prepare=prepare, run=lambda *args: "",
                                drc_on=lambda: True, controls=lambda: {}, restart=lambda: None), \
                    patch.object(audio, "restore") as restore, patch.object(audio, "verify") as verify:
                audio.change(True)
                self.assertEqual(drop.read_text(), audio.ENV)
                blob = root / "p916f-iir.bin"
                blob.write_bytes(b"before")
                verify.side_effect = RuntimeError("bad readback")
                with self.assertRaisesRegex(RuntimeError, "bad readback"):
                    audio.change(True)
                self.assertEqual(blob.read_bytes(), b"before")
                restore.assert_called_once_with({}, True)
                verify.side_effect = None
                audio.change(True)
                self.assertEqual(blob.read_bytes(), b"new")
                stock = base / "stock"
                stock.mkdir()
                analog = stock / audio.MANUAL.name
                text = 'SectionDevice."Headphones" { JackControl "${var:hpjack}" }\nJackControl "Mic Jack"'
                analog.write_text(text)
                with self.assertRaises(RuntimeError):
                    audio.manual_profile(text + text)
                audio.change(True, True)
                audio.change(True)
                self.assertEqual(analog.read_text(), text)
                result = (root / "HDA" / analog.name).read_text()
                self.assertIn('JackControl "Mic Jack"', result)
                self.assertNotIn("hpjack", result)
                audio.change(True, False)
                self.assertFalse((root / audio.MANUAL).exists())
                audio.change(True, True)
                audio.change(False)
                self.assertFalse(drop.exists())
                self.assertFalse(root.exists())


if __name__ == "__main__":
    unittest.main()
