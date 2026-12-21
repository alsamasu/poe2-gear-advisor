"""Whole-program test on a private X server: hotkey -> copy keystroke -> panel."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
NEEDED = ("xvfb-run", "xdotool", "xprop")


@unittest.skipUnless(all(shutil.which(t) for t in NEEDED), "needs xvfb-run, xdotool and xprop")
class EndToEndTest(unittest.TestCase):
    """The older setup: a dedicated key that is taken from the game."""
    DRIVER = "e2e_driver.sh"
    SETTINGS = 'evaluate_key = "grave"\ncopy_key = "Control+Alt+c"\n'

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        work = Path(cls.tmp.name)
        cfg = work / "cfg" / "poe2-gear-advisor"
        (cfg / "builds").mkdir(parents=True)
        (work / "logs").mkdir()
        (work / "logs" / "Client.txt").write_text(
            "2026/12/20 04:00:46 1 ab [INFO Client 324] : mcrphase (Shadow) is now level 12\n")
        (cfg / "config.toml").write_text(f'game_dir = "{work}"\nbuild = "5b9x6007"\nengine = false\n' + cls.SETTINGS)
        env = dict(os.environ, XDG_CONFIG_HOME=str(work / "cfg"), XDG_DATA_HOME=str(work / "data"),
                   PYTHONPATH=str(ROOT))
        setup = ("import json,sys;from pathlib import Path;"
                 "from gear_advisor.guide_maxroll import normalize;"
                 f"b=normalize(json.loads(Path(r'{FIX}/profile_5b9x6007.json').read_text()),'u');"
                 f"Path(r'{cfg}/builds/5b9x6007.build.json').write_text(b.to_json())")
        subprocess.run(["python3", "-c", setup], check=True, env=env, cwd=ROOT)
        shutil.copy(ROOT / "builds" / "5b9x6007.rules.toml", cfg / "builds")
        shutil.copytree(FIX / "gamedata", work / "data" / "poe2-gear-advisor" / "gamedata")
        shutil.copy(FIX / "clip-synth" / "dagger_rare_plain.txt", work / "item.txt")
        shutil.copy(FIX / "clip-synth" / "dagger_rare_plain.txt", work / "item.orig")
        env.pop("WAYLAND_DISPLAY", None)
        result = subprocess.run(
            ["xvfb-run", "-a", "-s", "-screen 0 1920x1080x24", str(ROOT / "tests" / cls.DRIVER),
             str(ROOT), str(work)], env=env, capture_output=True, text=True, timeout=120)
        cls.state = json.loads((work / "data" / "poe2-gear-advisor" / "state.json").read_text()) \
            if (work / "data" / "poe2-gear-advisor" / "state.json").exists() else {}
        cls.out = dict(line.split(" ", 1) for line in result.stdout.splitlines() if " " in line)
        cls.app_log = (work / "app.log").read_text() if (work / "app.log").exists() else ""
        cls.detail = f"\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}\napp log:\n{cls.app_log}"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, name, expected):
        self.assertEqual(self.out.get(name), expected, name + self.detail)

    def test_hotkey_is_an_ordinary_key_until_the_game_has_focus(self):
        self.check("unfocused_panel", "no")
        self.check("unfocused_grave_typed", "1")

    def test_hotkey_is_released_when_the_game_loses_focus(self):
        self.check("after_focus_loss_panel", "no")
        self.check("after_focus_loss_grave_typed", "1")

    def test_panel_shows_while_key_held(self):
        self.check("held_panel", "yes")

    def test_panel_hides_on_release(self):
        self.check("released_panel", "no")

    def test_one_copy_keystroke_per_press(self):
        self.check("copy_chords", "1")
        self.check("chords_after_two_presses", "2")

    def test_hotkey_does_not_reach_the_game(self):
        self.check("grave_leaked", "0")

    @unittest.skipUnless(shutil.which("xclip"), "needs xclip")
    def test_previous_clipboard_text_is_put_back(self):
        self.check("clipboard_after", "previous clipboard")

    def test_capture_logged(self):
        self.check("captures", "1")

    def test_nothing_hovered_still_shows_a_message(self):
        self.check("empty_panel", "yes")

    def test_mark_saves_and_panel_times_out(self):
        self.check("mark_panel", "yes")
        self.check("equipped_files", "1")
        self.check("mark_panel_after_timeout", "no")

    def test_second_slot_with_the_modifier_held_throughout(self):
        self.check("double_mark_chords", "2")
        # The dagger recorded earlier stays in the main hand; this one moves to the off hand.
        self.check("double_mark_slots", "Offhand,Weapon")

    def test_a_long_press_of_the_mark_key_copies_once(self):
        self.check("long_mark_chords", "1")

    def test_menu_opens_acts_on_a_click_and_closes(self):
        self.check("menu_open", "yes")
        self.check("menu_click_pinned", "mcrphase")
        self.check("game_kept_focus", "fake game")
        self.check("menu_closed", "no")
        self.check("stayed_on_pinned", "0")

    def test_announces_the_character_it_follows(self):
        self.assertIn("mcrphase - Shadow 12 - ZIGGYD", self.app_log, self.detail)

    def test_clean_exit_and_no_tracebacks(self):
        self.check("app_exit", "clean")
        self.check("tracebacks", "0")


@unittest.skipUnless(all(shutil.which(t) for t in NEEDED), "needs xvfb-run, xdotool and xprop")
class ShiftTriggerTest(unittest.TestCase):
    """The default setup: holding Shift (the game's compare key) shows the panel."""
    DRIVER = "e2e_shift_driver.sh"
    SETTINGS = ""
    setUpClass = EndToEndTest.__dict__["setUpClass"]
    tearDownClass = EndToEndTest.__dict__["tearDownClass"]
    check = EndToEndTest.check

    def test_a_tap_or_typing_with_shift_sends_nothing(self):
        self.check("tap_chords", "0")
        self.check("typing_chords", "0")

    def test_shift_still_reaches_the_game(self):
        self.check("game_saw_shift", "yes")

    def test_learns_which_copy_keystroke_the_game_answers(self):
        # The stand-in only answers the detailed copy, which is the second way tried.
        self.check("press1_panel", "no")
        self.check("press1_chords", "1")
        self.check("press2_panel", "yes")
        self.check("press2_chords", "1")
        self.check("press3_panel", "yes")      # and is kept
        self.check("press3_chords", "1")
        self.assertEqual(self.state.get("copy_choice"), {"Shift": "Control+Alt+c"}, self.detail)

    def test_shift_is_still_down_for_the_game_after_the_copy(self):
        self.check("shift_after_copy", "1")

    def test_the_tool_never_presses_or_releases_shift_itself(self):
        self.check("shift_events_match_the_players", "yes")

    def test_release_hides_the_panel(self):
        self.check("released_panel", "no")

    def test_nothing_hovered_shows_nothing(self):
        self.check("empty_panel", "no")

    def test_worn_slot_is_recorded_by_cursor_position(self):
        self.check("worn_slots", "Offhand")
        self.check("worn_then_left", "Offhand,Weapon")

    def test_level_up_that_unlocks_a_better_base_shows_the_small_notice(self):
        self.check("notice_before", "no")
        self.check("notice_after_level", "yes")
        self.check("notice_small_and_at_top", "yes")
        self.check("notice_line", "1")

    def test_runs_while_the_game_runs_and_leaves_with_it(self):
        self.check("alive_with_game", "yes")
        self.check("app_exit", "clean")

    def test_not_focused_means_no_keystroke(self):
        self.check("unfocused_chords", "0")

    def test_clean_exit_and_no_tracebacks(self):
        self.check("app_exit", "clean")
        self.check("tracebacks", "0")


if __name__ == "__main__":
    unittest.main()
