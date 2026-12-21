import tempfile
import unittest
from pathlib import Path

from gear_advisor import gamble, notice_draw
from gear_advisor.gamble import Reminder, Tip
from gear_advisor.layout import notice_spot
from tests.helpers import GD, item

KNIFE = {"Weapon": item("Crone Knife")}
SIMPLE = Tip("Weapon", "Dagger", "Simple Dagger", 10, "Crone Knife")


class TipsTest(unittest.TestCase):
    def test_a_better_base_within_reach_is_a_tip(self):
        self.assertEqual(gamble.tips(KNIFE, 12, GD), [SIMPLE])

    def test_nothing_when_already_on_the_best_base_for_the_level(self):
        self.assertEqual(gamble.tips({"Weapon": item("Simple Dagger")}, 12, GD), [])
        self.assertEqual(gamble.tips(KNIFE, 9, GD), [])

    def test_kinds_without_base_stats_are_never_tips(self):
        self.assertEqual(gamble.tips({"Ring": item("Iron Ring")}, 60, GD), [])

    def test_an_item_whose_base_is_unknown_is_skipped(self):
        self.assertEqual(gamble.tips({"Weapon": item("No Such Base")}, 60, GD), [])

    def test_two_slots_wanting_the_same_base_make_one_tip(self):
        both = {"Weapon": item("Crone Knife"), "Offhand": item("Crone Knife")}
        self.assertEqual(len(gamble.tips(both, 12, GD)), 1)

    def test_the_guides_armour_type_wins_over_the_one_worn(self):
        worn = {"BodyArmour": item("Pathfinder Coat")}                 # dexterity armour
        wanted = {"BodyArmour": GD.base_by_name("Marabout Garb")}      # the guide: dexterity/intelligence
        self.assertEqual(gamble.tips(worn, 16, GD, wanted),
                         [Tip("BodyArmour", "Body Armour", "Marabout Garb", 16, "Pathfinder Coat", True)])
        # At 12 the guide's type has nothing that beats the coat worn.
        self.assertEqual(gamble.tips(worn, 12, GD, wanted), [])

    def test_guide_type_not_yet_within_reach_falls_back_to_the_worn_type(self):
        worn = {"Boots": item("Rawhide Boots")}
        wanted = {"Boots": GD.base_by_name("Threaded Shoes")}          # that type starts at level 5
        self.assertEqual(gamble.tips(worn, 3, GD, wanted), [])

    def test_guide_base_of_the_worn_type_changes_nothing(self):
        wanted = {"Weapon": GD.base_by_name("Moon Dagger")}
        self.assertEqual(gamble.tips(KNIFE, 12, GD, wanted), [SIMPLE])

    def test_the_worn_pieces_own_numbers_count_not_its_bare_base(self):
        # A Pathfinder Coat is 96 evasion bare; this one has 119 with its modifiers.
        worn = {"BodyArmour": item("Pathfinder Coat", properties={"evasion": 119})}
        wanted = {"BodyArmour": GD.base_by_name("Marabout Garb")}
        # Marabout Garb, the guide's type, is 101 bare: not enough. A bare Shrouded Vest of
        # the type worn is 128, so that is the tip.
        self.assertEqual([(t.base, t.guide) for t in gamble.tips(worn, 16, GD, wanted)], [("Shrouded Vest", False)])
        self.assertEqual(gamble.tips(worn, 15, GD, wanted), [])
        self.assertEqual([t.base for t in gamble.tips(worn, 28, GD, wanted)], ["Wayfarer Jacket"])   # 155 bare
        # A bare Shrouded Vest, the same type at level 16, does beat it.
        self.assertEqual([t.base for t in gamble.tips(worn, 16, GD)], ["Shrouded Vest"])
        self.assertEqual(gamble.tips(worn, 15, GD), [])

    def test_a_weapons_own_damage_counts_including_added_elements(self):
        strong = {"physical_damage_min": 10, "physical_damage_max": 20, "attacks_per_second": 1.8}   # 27 a second
        self.assertEqual(gamble.tips({"Weapon": item("Crone Knife", properties=strong)}, 20, GD), [])
        cold = {"physical_damage_min": 6, "physical_damage_max": 13, "cold_damage_min": 5, "cold_damage_max": 10,
                "attacks_per_second": 1.8}                                                          # 30.6 a second
        self.assertEqual(gamble.tips({"Weapon": item("Crone Knife", properties=cold)}, 20, GD), [])
        weak = {"physical_damage_min": 6, "physical_damage_max": 13, "attacks_per_second": 1.8}     # 17.1 a second
        self.assertEqual([t.base for t in gamble.tips({"Weapon": item("Crone Knife", properties=weak)}, 20, GD)],
                         ["Moon Dagger"])

    def test_fresh_is_only_what_this_level_up_unlocked(self):
        self.assertEqual(gamble.fresh(KNIFE, 9, 10, GD), [SIMPLE])
        self.assertEqual(gamble.fresh(KNIFE, 10, 12, GD), [])
        self.assertEqual([t.base for t in gamble.fresh(KNIFE, 19, 20, GD)], ["Moon Dagger"])

    def test_line(self):
        self.assertEqual(gamble.line([SIMPLE]), "Gamble: Dagger - Simple Dagger (10)")
        four = [Tip(s, k, k + " Two", 16, k + " One") for s, k in
                (("Weapon", "Bow"), ("Helm", "Helmet"), ("Gloves", "Gloves"), ("Boots", "Boots"))]
        self.assertEqual(gamble.line(four),
                         "Gamble: Bow - Bow Two (16) | Helmet - Helmet Two (16) | Gloves - Gloves Two (16) | +1 more")

    def test_towns_and_hideouts_are_where_the_gambler_is(self):
        self.assertTrue(gamble.is_town("G1_town"))
        self.assertTrue(gamble.is_town("C_G2_town"))
        self.assertTrue(gamble.is_town("HideoutDreadnought"))
        self.assertFalse(gamble.is_town("G1_12"))


class ReminderTest(unittest.TestCase):
    def test_level_up_with_something_new_is_announced(self):
        r = Reminder()
        self.assertEqual(r.levelled(10, [SIMPLE]), "Level 10 - Gamble: Dagger - Simple Dagger (10)")
        self.assertIsNone(r.levelled(11, []))

    def test_first_town_of_the_session_shows_what_is_outstanding_once(self):
        r = Reminder()
        self.assertIsNone(r.entered(["G1_12"], lambda: [SIMPLE]))
        self.assertEqual(r.entered(["G1_town"], lambda: [SIMPLE]), "Gamble: Dagger - Simple Dagger (10)")
        self.assertIsNone(r.entered(["G1_town"], lambda: [SIMPLE]))

    def test_town_after_a_level_up_reminds_again(self):
        r = Reminder()
        r.entered(["G1_town"], lambda: [])
        self.assertIsNone(r.entered(["G1_town"], lambda: [SIMPLE]))
        r.levelled(10, [SIMPLE])
        self.assertEqual(r.entered(["G1_town"], lambda: [SIMPLE]), "Gamble: Dagger - Simple Dagger (10)")

    def test_nothing_outstanding_says_nothing(self):
        self.assertIsNone(Reminder().entered(["G1_town"], lambda: []))


class NoticeTest(unittest.TestCase):
    def test_box_is_one_small_line(self):
        width, height = notice_draw.measure("Gamble: Dagger - Simple Dagger (10)", 1.0)
        self.assertLess(height, 34)
        self.assertLess(width, 400)
        self.assertGreater(notice_draw.measure("Gamble: Dagger - Simple Dagger (10) | Bow - Warden Bow (16)", 1.0)[0], width)

    def test_scales_with_the_screen(self):
        self.assertGreater(notice_draw.measure("Gamble: Bow", 2.0)[1], notice_draw.measure("Gamble: Bow", 1.0)[1])

    def test_renders(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "n.png"
            notice_draw.render_png("Gamble: Dagger - Simple Dagger (10)", str(path))
            self.assertGreater(path.stat().st_size, 200)

    def test_sits_at_the_top_centre_of_the_game(self):
        self.assertEqual(notice_spot((0, 0, 1920, 1080), (300, 30), 1.0), (810, 10))
        self.assertEqual(notice_spot((2560, 0, 5120, 2160), (600, 60), 2.0), (2560 + 2260, 20))
        self.assertIsNone(notice_spot(None, (300, 30), 1.0))
