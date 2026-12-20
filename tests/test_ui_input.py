import unittest

from types import SimpleNamespace

from gear_advisor.ui_input import Input, parse_key


class StaleGrabTest(unittest.TestCase):
    def test_a_keypress_that_arrives_after_focus_left_the_game_does_nothing(self):
        calls = []
        inp = Input.__new__(Input)
        inp._d = SimpleNamespace(ungrab_keyboard=lambda *_: None, flush=lambda: None)
        inp._mark, inp._evaluate, inp._menu = (49, 4, []), (49, 0, []), (49, 1, [])
        inp._copying = inp._held = inp._mark_held = False
        inp._on_mark = lambda: calls.append("mark")
        inp._on_down = lambda: calls.append("down")
        inp.game_focused = lambda: False
        inp._sync_grabs = lambda: calls.append("sync")
        inp._key_pressed(SimpleNamespace(detail=49, state=0))
        inp._key_pressed(SimpleNamespace(detail=49, state=4))
        self.assertEqual(calls, ["sync", "sync"])


class ParseKeyTest(unittest.TestCase):
    def test_plain_key(self):
        self.assertEqual(parse_key("grave"), ([], "grave"))

    def test_modifiers(self):
        self.assertEqual(parse_key("Control+grave"), (["Control"], "grave"))
        self.assertEqual(parse_key("Control+Alt+c"), (["Control", "Alt"], "c"))
        self.assertEqual(parse_key(" control + SHIFT + F4 "), (["Control", "Shift"], "F4"))

    def test_unknown_modifier(self):
        with self.assertRaisesRegex(ValueError, "Hyper"):
            parse_key("Hyper+grave")

    def test_unknown_key(self):
        with self.assertRaisesRegex(ValueError, "notakey"):
            parse_key("Control+notakey")

    def test_empty(self):
        with self.assertRaises(ValueError):
            parse_key("")


if __name__ == "__main__":
    unittest.main()
