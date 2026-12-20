import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from gear_advisor import cli

FIX = Path(__file__).parent / "fixtures"
URL = "https://maxroll.gg/poe2/build-guides/the-dagger-shadow-leveling-guide"


def fake_fetch(url):
    if "planners.maxroll.gg" in url:
        return (FIX / "profile_5b9x6007.json").read_bytes()
    if "maxroll.gg" in url:
        return (FIX / "guide_page.html").read_bytes()
    return (FIX / "gamedata" / url.rsplit("/", 1)[1]).read_bytes() if (FIX / "gamedata" / url.rsplit("/", 1)[1]).exists() else b"{}"


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root / "cfg"), "XDG_DATA_HOME": str(root / "data")})
        self.env.start()
        self.cfg_dir = root / "cfg" / "poe2-gear-advisor"
        self.data_dir = root / "data" / "poe2-gear-advisor"
        self.log = root / "logs" / "Client.txt"
        self.log.parent.mkdir()
        self.cfg_dir.mkdir(parents=True)
        (self.cfg_dir / "config.toml").write_text(f'game_dir = "{root}"\n')

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_cli(self, *argv, stdin=""):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin)):
            code = cli.main(list(argv), fetch=fake_fetch)
        return code, out.getvalue(), err.getvalue()

    def ready(self, level=12):
        self.assertEqual(self.run_cli("import", URL)[0], 0)
        self.assertEqual(self.run_cli("update-data")[0], 0)
        self.log.write_text(f"2026/12/20 04:00:46 1 ab [INFO Client 324] : mcrphase (Shadow) is now level {level}\n")

    def test_status_without_build(self):
        code, out, err = self.run_cli("status")
        self.assertEqual(code, 2)
        self.assertIn("Run: gear-advisor import <url>", err)

    def test_status_without_data(self):
        self.run_cli("import", URL)
        code, out, err = self.run_cli("status")
        self.assertEqual(code, 2)
        self.assertIn("Run: gear-advisor update-data", err)

    def test_import_lists_brackets_and_sets_build(self):
        code, out, _ = self.run_cli("import", URL)
        self.assertEqual(code, 0)
        self.assertIn("Level 55+  from level 50", out)
        self.assertIn("Set 1  manual only", out)
        self.assertIn('build = "5b9x6007"', (self.cfg_dir / "config.toml").read_text())
        self.assertTrue((self.cfg_dir / "builds" / "5b9x6007.rules.toml").is_file())

    def test_import_keeps_edited_rules_and_reports_change(self):
        self.run_cli("import", URL)
        rules = self.cfg_dir / "builds" / "5b9x6007.rules.toml"
        rules.write_text("# mine\n")
        code, out, _ = self.run_cli("import", URL)
        self.assertEqual(rules.read_text(), "# mine\n")
        self.assertNotIn("guide has changed", out)

    def test_import_bad_page(self):
        code, out, err = cli.main(["import", "https://example.com/x"], fetch=lambda u: b"<html></html>"), "", ""
        self.assertEqual(code, 2)

    def test_status(self):
        self.ready()
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 0)
        self.assertIn("mcrphase (Shadow) level 12", out)
        self.assertIn("Level 10+", out)
        self.assertIn("Main hand: nothing recorded", out)

    def test_eval_file(self):
        self.ready()
        code, out, _ = self.run_cli("eval", str(FIX / "clip-synth" / "dagger_rare_plain.txt"))
        self.assertEqual(code, 0)
        self.assertIn("No equipped Main hand recorded", out)
        self.assertIn("Physical DPS", out)

    def test_eval_stdin_not_an_item(self):
        self.ready()
        code, out, _ = self.run_cli("eval", "-", stdin="hello there")
        self.assertEqual((code, out.strip()), (0, "No item under the cursor"))

    def test_mark_then_eval_gives_a_verdict(self):
        self.ready()
        self.assertIn("Saved as Main hand", self.run_cli("mark", str(FIX / "clip-synth" / "dagger_clean_magic.txt"))[1])
        out = self.run_cli("eval", str(FIX / "clip-synth" / "dagger_rare_plain.txt"))[1]
        self.assertIn("Replace Main hand: +", out)
        self.assertIn("Simple Dagger (10) beats your Crone Knife (5)", out)

    def test_use_pins_the_character(self):
        self.ready()
        with self.log.open("a") as f:
            f.write("2026/12/20 05:00:00 1 ab [INFO Client 324] : friend (Monk) is now level 40\n")
        out = self.run_cli("status")[1]
        self.assertIn("friend (Monk) level 40", out)
        self.assertIn("gear-advisor use <name>", out)
        self.assertEqual(self.run_cli("use", "mcrphase")[0], 0)
        out = self.run_cli("status")[1]
        self.assertIn("mcrphase (Shadow) level 12", out)
        self.assertNotIn("gear-advisor use <name>", out)
        self.assertEqual(self.run_cli("use", "friend")[0], 0)
        self.assertEqual((self.cfg_dir / "config.toml").read_text().count("character ="), 1)

    def test_no_command_shows_usage(self):
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("import", err)


if __name__ == "__main__":
    unittest.main()
