"""Where things live on Windows, and the part that waits for the game."""
import tempfile
import unittest
from pathlib import Path, PureWindowsPath

from gear_advisor import config, winmain


class DirsTest(unittest.TestCase):
    ENV = {"APPDATA": r"C:\Users\me\AppData\Roaming", "LOCALAPPDATA": r"C:\Users\me\AppData\Local"}

    def test_settings_and_data_go_under_appdata(self):
        self.assertEqual(config.config_dir("win32", self.ENV, PureWindowsPath),
                         PureWindowsPath(r"C:\Users\me\AppData\Roaming\poe2-gear-advisor"))
        self.assertEqual(config.data_dir("win32", self.ENV, PureWindowsPath),
                         PureWindowsPath(r"C:\Users\me\AppData\Local\poe2-gear-advisor"))

    def test_game_folder_seen_at_the_last_start_is_used(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            self.assertEqual(config.windows_game_dir(data, [data / "nope"]), data / "nope")
            (data / "found").mkdir()
            self.assertEqual(config.windows_game_dir(data, [data / "nope", data / "found"]), data / "found")
            (data / "game_dir.txt").write_text(str(data / "seen"), encoding="utf-8")
            self.assertEqual(config.windows_game_dir(data, [data / "found"]), data / "seen")


class WaiterTest(unittest.TestCase):
    def run_waiter(self, codes, game=(True,) * 20):
        seen, runs, states = [], [], list(game)
        with tempfile.TemporaryDirectory() as d:
            api = type("Api", (), {"game_exists": lambda self: states.pop(0) if states else False,
                                   "game_exe": lambda self: r"D:\G\Path of Exile 2\PathOfExile.exe"})()
            left = list(codes)

            def launch(command):
                runs.append(command)
                return left.pop(0)
            winmain.wait_and_run(api, Path(d), launch, sleep=lambda s: seen.append(s),
                                 rounds=len(game), command=["tool.exe"])
            saved = (Path(d) / "game_dir.txt").read_text(encoding="utf-8") if runs else None
        return runs, saved, seen

    def test_starts_the_tool_when_the_game_appears_and_notes_where_the_game_is(self):
        runs, saved, _ = self.run_waiter([winmain.QUIT], game=(False, False, True, True))
        self.assertEqual(runs, [["tool.exe", "run", "--with-game"]])
        self.assertEqual(PureWindowsPath(saved), PureWindowsPath(r"D:\G\Path of Exile 2"))

    def test_waits_again_after_the_game_closes_and_stops_when_told_to_quit(self):
        runs, _, _ = self.run_waiter([0, 0, winmain.QUIT])
        self.assertEqual(len(runs), 3)

    def test_does_not_spin_when_the_tool_keeps_failing(self):
        runs, _, slept = self.run_waiter([1, 1, 1, 1], game=(True,) * 4)
        self.assertEqual(len(runs), 4)
        self.assertGreaterEqual(sum(slept), 4 * winmain.RETRY_S)


if __name__ == "__main__":
    unittest.main()
