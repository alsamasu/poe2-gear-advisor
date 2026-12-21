import sys
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gear_advisor import config


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        c = config.load(Path("/nonexistent.toml"))
        self.assertEqual((c.decay, c.sidegrade_pct, c.evaluate_key, c.mark_key),
                         (0.75, 5, "Shift", "Control+grave"))
        self.assertEqual(c.trigger, "hold")
        self.assertIsNone(c.level)
        self.assertEqual(c.panel_offset, (24, 0))
        self.assertTrue(c.engine)

    def test_override(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text("decay = 0.6\nlevel = 12\npanel_offset = [10, 4]\n")
            c = config.load(p)
        self.assertEqual((c.decay, c.level, c.sidegrade_pct), (0.6, 12, 5))
        self.assertEqual(c.panel_offset, (10, 4))

    def test_unknown_key_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text("decya = 0.6\n")
            with self.assertRaisesRegex(ValueError, "decya"):
                config.load(p)

    @unittest.skipIf(sys.platform == "win32", "these folders are used on Linux only")
    def test_xdg(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/tmp/x", "XDG_DATA_HOME": "/tmp/y"}):
            self.assertEqual(config.config_dir(), Path("/tmp/x/poe2-gear-advisor"))
            self.assertEqual(config.data_dir(), Path("/tmp/y/poe2-gear-advisor"))


if __name__ == "__main__":
    unittest.main()
