import unittest

from gear_advisor import basecheck
from gear_advisor.build import SlotSpec
from tests.helpers import GD, bracket, item

L10 = bracket("Level 10+")
WSPEC, RSPEC = L10.slots["Weapon"], L10.slots["Ring"]


class BaseCheckTest(unittest.TestCase):
    def test_hovered_base_beats_equipped(self):
        lines = basecheck.lines(item("Simple Dagger"), item("Crone Knife"), WSPEC, 12, GD)
        # The hovered item already is the best base for this level; no second line needed.
        self.assertEqual(lines, ["Simple Dagger (10) beats your Crone Knife (5)"])

    def test_equipped_behind_best_available(self):
        lines = basecheck.lines(item("Glass Shank"), item("Crone Knife"), WSPEC, 12, GD)
        self.assertEqual(lines, ["You are on Crone Knife (5). Simple Dagger drops from level 10; "
                                 "the guide uses Simple Dagger."])

    def test_both_lines_when_hovered_is_better_but_not_best(self):
        lines = basecheck.lines(item("Simple Dagger"), item("Crone Knife"), WSPEC, 20, GD)
        self.assertEqual(lines[0], "Simple Dagger (10) beats your Crone Knife (5)")
        self.assertIn("You are on Crone Knife (5). Moon Dagger drops from level 20", lines[1])

    def test_nothing_to_say_when_on_the_best_base(self):
        self.assertEqual(basecheck.lines(item("Crone Knife"), item("Simple Dagger"), WSPEC, 12, GD), [])

    def test_no_guide_clause_without_example(self):
        lines = basecheck.lines(item("Glass Shank"), item("Crone Knife"), SlotSpec(), 12, GD)
        self.assertEqual(lines, ["You are on Crone Knife (5). Simple Dagger drops from level 10."])

    def test_no_equipped_item(self):
        self.assertEqual(basecheck.lines(item("Simple Dagger"), None, WSPEC, 12, GD), [])

    def test_class_without_base_stats_shows_guide_base(self):
        self.assertEqual(basecheck.lines(item("Lazuli Ring"), item("Iron Ring"), RSPEC, 12, GD),
                         ["Guide base: " + GD.base_by_id(RSPEC.example.base_id).name])

    def test_missing_base(self):
        self.assertEqual(basecheck.lines(item("Zzz Dagger"), item("Crone Knife"), WSPEC, 12, GD),
                         ["Base not in data - run update-data"])

    def test_is_better(self):
        self.assertTrue(basecheck.is_better(item("Simple Dagger"), item("Crone Knife"), GD))
        self.assertFalse(basecheck.is_better(item("Crone Knife"), item("Simple Dagger"), GD))
        self.assertFalse(basecheck.is_better(item("Simple Dagger"), None, GD))
        self.assertFalse(basecheck.is_better(item("Simple Dagger"), item("Waxed Jacket"), GD))


if __name__ == "__main__":
    unittest.main()
