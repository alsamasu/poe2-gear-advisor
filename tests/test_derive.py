import unittest

from gear_advisor import derive
from gear_advisor.model import Item
from tests.helpers import GD, item, mod

DAGGER_MODS = [mod({"local_minimum_added_physical_damage": 6, "local_maximum_added_physical_damage": 11}),
               mod({"local_physical_damage_+%": 64}), mod({"local_attack_speed_+%": 10})]
PLAIN = item("Simple Dagger", DAGGER_MODS)
RUNED = item("Simple Dagger", DAGGER_MODS + [mod({"local_physical_damage_+%": 16}, kind="rune")])
EXPECTED = ((6 + 6) + (14 + 11)) / 2 * 1.64 * (1000 / 526) * 1.10


class DeriveTest(unittest.TestCase):
    def test_bare_pdps_simple_dagger(self):
        self.assertAlmostEqual(derive.value(PLAIN, "pdps", bare=True), EXPECTED, places=6)

    def test_bare_skips_rune_mod(self):
        self.assertAlmostEqual(derive.value(RUNED, "pdps", bare=True), EXPECTED, places=6)

    def test_as_worn_uses_displayed(self):
        shown = item("Simple Dagger", DAGGER_MODS, {"physical_damage_min": 20, "physical_damage_max": 41,
                                                    "attacks_per_second": 2.09})
        self.assertAlmostEqual(derive.value(shown, "pdps", bare=False), 30.5 * 2.09, places=6)

    def test_as_worn_missing_properties_is_none(self):
        self.assertIsNone(derive.value(PLAIN, "pdps", bare=False))

    def test_bare_edps(self):
        it = item("Simple Dagger", [mod({"local_minimum_added_fire_damage": 2, "local_maximum_added_fire_damage": 6}),
                                    mod({"local_minimum_added_cold_damage": 1, "local_maximum_added_cold_damage": 3})])
        self.assertAlmostEqual(derive.value(it, "edps", bare=True), (4 + 2) * (1000 / 526), places=6)

    def test_as_worn_edps(self):
        it = item("Simple Dagger", [], {"fire_damage_min": 2, "fire_damage_max": 6, "attacks_per_second": 2.0})
        self.assertAlmostEqual(derive.value(it, "edps", bare=False), 8.0)

    def test_bare_crit_is_percent(self):
        it = item("Simple Dagger", [mod({"local_critical_strike_chance_+%": 20})])
        self.assertAlmostEqual(derive.value(it, "crit", bare=True), 15.0 * 1.2)

    def test_bare_evasion_and_energy_shield(self):
        it = item("Waxed Jacket", [mod({"local_evasion_and_energy_shield_+%": 40}),
                                   mod({"local_base_evasion_rating": 7}), mod({"local_energy_shield": 5})])
        self.assertAlmostEqual(derive.value(it, "ev", bare=True), (53 + 7) * 1.4)
        self.assertAlmostEqual(derive.value(it, "es", bare=True), (25 + 5) * 1.4)

    def test_as_worn_defences(self):
        it = item("Waxed Jacket", [], {"evasion": 80, "energy_shield": 33})
        self.assertEqual((derive.value(it, "ev", False), derive.value(it, "es", False)), (80, 33))

    def test_bare_without_base_is_none(self):
        self.assertIsNone(derive.value(item("Zzz Dagger", DAGGER_MODS), "pdps", bare=True))

    def test_pdps_on_armour_is_none(self):
        self.assertIsNone(derive.value(item("Waxed Jacket"), "pdps", bare=True))

    def test_reference_is_best_base_with_top_rolls(self):
        dagger = GD.base_by_name("Simple Dagger")
        best = GD.best_base(dagger, 12)
        top = lambda s: GD.top_roll(s, best, 12) or 0
        p = best.properties
        want = ((p["physical_damage_min"] + top("local_minimum_added_physical_damage"))
                + (p["physical_damage_max"] + top("local_maximum_added_physical_damage"))) / 2 \
            * (1 + top("local_physical_damage_+%") / 100) * (1000 / p["attack_time"]) \
            * (1 + top("local_attack_speed_+%") / 100)
        self.assertAlmostEqual(derive.reference(dagger, "pdps", 12, GD), want, places=6)

    def test_reference_grows_with_level(self):
        dagger = GD.base_by_name("Simple Dagger")
        self.assertGreater(derive.reference(dagger, "pdps", 40, GD), derive.reference(dagger, "pdps", 10, GD))

    def test_reference_bounds_a_real_item(self):
        # The guide's level-12 example dagger is a perfect roll, so it meets the reference exactly.
        ref = derive.reference(PLAIN.base, "pdps", 12, GD)
        self.assertAlmostEqual(derive.value(PLAIN, "pdps", True), ref, places=6)
        self.assertLess(derive.value(item("Crone Knife", DAGGER_MODS[:1]), "pdps", True), ref)

    def test_reference_none_where_base_has_no_such_number(self):
        self.assertIsNone(derive.reference(GD.base_by_name("Iron Ring"), "pdps", 12, GD))
        self.assertIsNone(derive.reference(GD.base_by_name("Iron Ring"), "es", 60, GD))

    def test_defence_ceiling_is_shared_by_every_armour_type_of_the_kind(self):
        # Boots with no energy shield of their own are still measured on the boots' scale.
        plate = derive.reference(GD.base_by_name("Leatherplate Boots"), "es", 60, GD)
        shoes = derive.reference(GD.base_by_name("Threaded Shoes"), "es", 60, GD)
        self.assertGreater(plate, 0)
        self.assertEqual(plate, shoes)

    def test_computed_groups(self):
        self.assertIn("local_attack_speed_+%", derive.COMPUTED["pdps"])
        self.assertIn("filters.weapon_filters.pdps", derive.COMPUTED["pdps"])
        self.assertEqual(derive.group_of("filters.armour_filters.ev"), "ev")
        self.assertIsNone(derive.group_of("base_maximum_life"))

    def test_item_stat_sums_and_bare_skips_runes(self):
        self.assertEqual(RUNED.stat("local_physical_damage_+%", bare=False), 80)
        self.assertEqual(RUNED.stat("local_physical_damage_+%", bare=True), 64)

    def test_item_json_roundtrip(self):
        back = Item.from_json(RUNED.to_json(), GD)
        self.assertEqual(back, RUNED)
        self.assertIs(back.base, RUNED.base)


if __name__ == "__main__":
    unittest.main()
