import unittest

from types import SimpleNamespace

from gear_advisor.ui_input import CopyPlan, HoldWatch, Input, is_modifier, parse_key


class ModifierTriggerTest(unittest.TestCase):
    def test_bare_modifier_names(self):
        self.assertTrue(is_modifier("Shift") and is_modifier(" alt ") and is_modifier("Control"))
        self.assertFalse(is_modifier("grave") or is_modifier("Shift+grave"))


class HoldWatchTest(unittest.TestCase):
    """Decides when a held modifier means "show me", from a stream of keyboard samples."""

    def run_samples(self, samples):
        watch, events = HoldWatch(0.15), []
        for t, held, busy in samples:
            got = watch.sample(t, held, busy)
            if got:
                events.append((got, t))
        return events

    def test_a_steady_hold_fires_once_then_releases(self):
        events = self.run_samples([(0.00, True, False), (0.05, True, False), (0.16, True, False),
                                   (0.50, True, False), (0.60, False, False)])
        self.assertEqual(events, [("down", 0.16), ("up", 0.60)])

    def test_a_quick_tap_does_nothing(self):
        self.assertEqual(self.run_samples([(0.00, True, False), (0.08, False, False)]), [])

    def test_typing_a_capital_or_shift_clicking_does_nothing(self):
        events = self.run_samples([(0.00, True, False), (0.05, True, True), (0.30, True, False),
                                   (0.60, True, False), (0.70, False, False)])
        self.assertEqual(events, [])

    def test_already_busy_when_the_modifier_goes_down(self):
        self.assertEqual(self.run_samples([(0.0, True, True), (0.3, True, False), (0.5, False, False)]), [])

    def test_other_keys_after_it_fired_do_not_end_it(self):
        events = self.run_samples([(0.0, True, False), (0.2, True, False), (0.3, True, True), (0.4, False, False)])
        self.assertEqual(events, [("down", 0.2), ("up", 0.4)])


class CopyPlanTest(unittest.TestCase):
    """Finds out which copy keystroke the game answers to, one try per press."""

    def test_rotates_until_one_works_then_keeps_it(self):
        plan = CopyPlan(4)
        self.assertEqual(plan.pick(), 0)
        self.assertFalse(plan.result(0, got_item=False, learning=True))
        self.assertEqual(plan.pick(), 1)
        self.assertTrue(plan.result(1, got_item=True, learning=True))
        self.assertEqual((plan.pick(), plan.locked), (1, 1))
        self.assertFalse(plan.result(1, got_item=False, learning=True))
        self.assertEqual(plan.pick(), 1)

    def test_wraps_around(self):
        plan = CopyPlan(2)
        for _ in range(3):
            plan.result(plan.pick(), False, True)
        self.assertEqual(plan.pick(), 1)

    def test_presses_made_without_the_trigger_held_teach_nothing(self):
        plan = CopyPlan(4)
        self.assertFalse(plan.result(0, got_item=True, learning=False))
        self.assertIsNone(plan.locked)
        plan.result(0, got_item=False, learning=False)
        self.assertEqual(plan.pick(), 0)

    def test_starts_from_a_remembered_choice(self):
        self.assertEqual(CopyPlan(4, locked=2).pick(), 2)
        self.assertEqual(CopyPlan(2, locked=7).pick(), 0)   # remembered from another setup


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
