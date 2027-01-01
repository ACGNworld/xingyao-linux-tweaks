"""Exercise the detector and routing logic without opening sound devices."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import auto_output as output
import jack_detect


class Headphones(unittest.TestCase):
    def test_reset(self):
        for value in (0x8a4b, 0xa4b, 0x8001):
            verb = Mock(side_effect=[0x10ec0256, 0x1d05c008, 7, 0, value] +
                        ([0, 0, 0, 0xa4b] if value == 0x8a4b else []) + [0, 0])
            if value == 0x8001:
                with self.assertRaises(RuntimeError):
                    jack_detect.fix(verb)
            else:
                jack_detect.fix(verb)
            writes = [c.args[2] for c in verb.call_args_list if c.args[1] == 0x400]
            self.assertEqual(writes, [0xa4b] if value == 0x8a4b else [])
            verb.assert_called_with(0x20, 0x500, 7)

    def test_other_subsystem(self):
        verb = Mock(side_effect=[0x10ec0256, 0x12345678])
        with self.assertRaises(RuntimeError):
            jack_detect.fix(verb)
        self.assertEqual(verb.call_count, 2)

    def test_restore(self):
        for sink in (output.SPK, output.PREFIX + "HDMI1__sink"):
            with tempfile.TemporaryDirectory() as tmp, \
                    patch.object(output, "STATE", Path(tmp) / "previous"), \
                    patch.object(output, "plugged", side_effect=[False, True, True, False]), \
                    patch.object(output, "sinks", return_value={sink, output.SPK}), \
                    patch.object(output, "run", return_value=sink), \
                    patch.object(output, "select") as select:
                with self.assertRaisesRegex(RuntimeError, "connection closed"):
                    output.monitor(iter(["Event 'change' on card #1"] * 3))
                self.assertEqual([c.args for c in select.call_args_list],
                                 [(True, sink), (False, sink)])


if __name__ == "__main__":
    unittest.main()
