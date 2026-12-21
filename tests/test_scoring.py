import unittest

from gear_advisor.build import SlotSpec
from gear_advisor.scoring import SlotScore, Verdict, score, verdict
from tests.helpers import CFG, GD, bracket, item, mod

L10 = bracket("Level 10+")
WSPEC, BSPEC, RSPEC = L10.slots["Weapon"], L10.slots["BodyArmour"], L10.slots["Ring"]
DMODS = [mod({"local_minimum_added_physical_damage": 4, "local_maximum_added_physical_damage": 8}),
         mod({"local_physical_damage_+%": 40})]
SIMPLE, CRONE = item("Simple Dagger", DMODS), item("Crone Knife", DMODS)


def S(total):
    return SlotScore([], total, False, [], [])


class ScoringTest(unittest.TestCase):
    def test_weights_decay(self):
        s = score(item("Waxed Jacket", [mod({"base_maximum_life": 20})]), BSPEC, 12, GD, CFG)
        self.assertEqual([r.weight for r in s.rows[:3]], [1, 0.75, 0.5625])
        self.assertEqual([r.position for r in s.rows[:3]], [1, 2, 3])
        self.assertEqual(s.rows[0].label, "# to maximum Life")

    def test_weapon_rows_collapse(self):
        s = score(SIMPLE, WSPEC, 12, GD, CFG)
        self.assertEqual(s.rows[0].label, "Physical DPS")
        self.assertAlmostEqual(s.rows[0].weight, 1 + 0.75 + 0.5625)
        self.assertEqual((s.rows[0].position, s.rows[1].position), (1, 4))
        self.assertEqual([r.label for r in s.rows[2:]], ["Crit chance", "Elemental DPS"])

    def test_local_weapon_ids_do_not_collapse_off_weapons(self):
        s = score(item("Waxed Jacket"), SlotSpec(["local_physical_damage_+%", "base_maximum_life"]), 12, GD, CFG)
        self.assertEqual(len(s.rows), 2)

    def test_total_is_weighted_norms(self):
        s = score(item("Waxed Jacket", [mod({"base_maximum_life": 20})]), SlotSpec(["base_maximum_life"]), 12, GD, CFG)
        top = GD.top_roll("base_maximum_life", GD.base_by_name("Waxed Jacket"), 12)
        self.assertAlmostEqual(s.total, 20 / top)
        self.assertEqual((s.rows[0].value, s.rows[0].evaluated, s.partial), (20, True, False))

    def test_norm_capped(self):
        s = score(item("Waxed Jacket", [mod({"base_maximum_life": 500})]), BSPEC, 1, GD, CFG)
        self.assertEqual(s.rows[0].norm, 1)

    def test_better_base_same_mods_scores_higher(self):
        self.assertGreater(score(SIMPLE, WSPEC, 12, GD, CFG).total, score(CRONE, WSPEC, 12, GD, CFG).total)

    def test_runes_ignored_when_bare_counted_as_worn(self):
        rune = mod({"local_physical_damage_+%": 16}, kind="rune")
        plain = item("Simple Dagger", DMODS, {"physical_damage_min": 14, "physical_damage_max": 31,
                                              "attacks_per_second": 1.9, "critical_strike_chance": 15})
        runed = item("Simple Dagger", DMODS + [rune], {"physical_damage_min": 16, "physical_damage_max": 34,
                                                       "attacks_per_second": 1.9, "critical_strike_chance": 15})
        self.assertEqual(score(runed, WSPEC, 12, GD, CFG).total, score(plain, WSPEC, 12, GD, CFG).total)
        self.assertGreater(score(runed, WSPEC, 12, GD, CFG, bare=False).total,
                           score(plain, WSPEC, 12, GD, CFG, bare=False).total)

    def test_defence_filter_rows_use_resulting_numbers(self):
        it = item("Waxed Jacket", [mod({"local_evasion_and_energy_shield_+%": 40})])
        rows = {r.label: r for r in score(it, BSPEC, 12, GD, CFG).rows}
        self.assertAlmostEqual(rows["Evasion"].value, 53 * 1.4)
        self.assertAlmostEqual(rows["Energy Shield"].value, 25 * 1.4)

    def test_local_defence_mods_are_judged_by_the_resulting_number(self):
        # +23 to Evasion Rating on a 96-evasion coat is 119 evasion, not "23".
        spec = SlotSpec(["local_base_evasion_rating", "local_energy_shield", "local_evasion_and_energy_shield_+%"])
        s = score(item("Pathfinder Coat", [mod({"local_base_evasion_rating": 23})]), spec, 15, GD, CFG)
        self.assertEqual([(r.label, r.value) for r in s.rows], [("Evasion", 119), ("Energy Shield", 0)])
        self.assertAlmostEqual(s.rows[0].weight, 1 + 0.5625)
        self.assertEqual(s.unranked, [])

    def test_two_armour_types_are_measured_against_the_same_ceiling(self):
        spec = SlotSpec(["local_base_evasion_rating"])
        coat = score(item("Pathfinder Coat", [mod({"local_base_evasion_rating": 23})]), spec, 15, GD, CFG)   # 119
        jacket = score(item("Waxed Jacket", [mod({"local_base_evasion_rating": 30})]), spec, 15, GD, CFG)    # 83
        self.assertAlmostEqual(coat.total / jacket.total, 119 / 83, places=3)
        self.assertEqual(verdict(jacket, coat, CFG).kind, "WORSE")

    def test_defence_the_base_lacks_scores_zero_without_partial(self):
        s = score(item("Leatherplate Boots"), SlotSpec(["filters.armour_filters.es"]), 60, GD, CFG)
        self.assertEqual((s.rows[0].norm, s.rows[0].evaluated, s.partial), (0, True, False))

    def test_stat_not_yet_rollable_is_judged_against_its_first_tier(self):
        leech = "base_mana_leech_from_physical_attack_damage_permyriad"
        s = score(item("Iron Ring", [mod({leech: 295})]), SlotSpec([leech]), 12, GD, CFG)
        self.assertEqual((s.rows[0].evaluated, s.partial), (True, False))
        self.assertAlmostEqual(s.rows[0].norm, 295 / 590)

    def test_missing_stat_that_cannot_roll_here_is_zero_not_partial(self):
        s = score(item("Simple Dagger"), SlotSpec(["base_movement_velocity_+%"]), 12, GD, CFG)
        self.assertEqual((s.rows[0].norm, s.rows[0].evaluated, s.partial), (0, True, False))

    def test_value_with_no_reference_is_partial(self):
        s = score(item("Simple Dagger", [mod({"base_movement_velocity_+%": 10})]),
                  SlotSpec(["base_movement_velocity_+%"]), 12, GD, CFG)
        self.assertEqual((s.rows[0].evaluated, s.partial, s.total), (False, True, 0))

    def test_unknown_guide_id_is_partial(self):
        s = score(SIMPLE, SlotSpec(["base_maximum_life", "filters.misc.mystery"]), 12, GD, CFG)
        self.assertTrue(s.partial)
        self.assertFalse(s.rows[-1].evaluated)
        self.assertEqual(s.rows[-1].label, "filters.misc.mystery (no rule)")

    def test_unknown_base_is_partial(self):
        s = score(item("Zzz Dagger", DMODS), WSPEC, 12, GD, CFG)
        self.assertTrue(s.partial)
        self.assertEqual(s.total, 0)

    def test_unrecognised_mod_is_partial(self):
        s = score(item("Simple Dagger", DMODS + [mod({}, kind="unrecognised", text="Grants a pony")]),
                  WSPEC, 12, GD, CFG)
        self.assertTrue(s.partial)
        self.assertEqual(s.unrecognised, ["Grants a pony"])

    def test_unranked_listed(self):
        s = score(item("Simple Dagger", DMODS + [mod({"base_mana_gained_on_enemy_death": 4}, text="Gain 4 Mana per Enemy Killed")]),
                  WSPEC, 12, GD, CFG)
        self.assertEqual(s.unranked, ["Gain 4 Mana per Enemy Killed"])

    def test_rune_and_ranked_mods_not_listed_as_unranked(self):
        s = score(item("Simple Dagger", DMODS + [mod({"local_physical_damage_+%": 16}, kind="rune")]), WSPEC, 12, GD, CFG)
        self.assertEqual(s.unranked, [])

    def test_pseudo_total_strength(self):
        it = item("Linen Belt", [mod({"additional_strength": 6}), mod({"additional_all_attributes": 2})])
        s = score(it, SlotSpec(["pseudo.pseudo_total_strength"]), 12, GD, CFG)
        self.assertEqual((s.rows[0].value, s.rows[0].evaluated, s.rows[0].label), (8, True, "Total Strength"))

    def test_added_damage_pair_is_judged_on_its_average(self):
        spec = SlotSpec(["attack_minimum_added_lightning_damage"])
        low = item("Iron Ring", [mod({"attack_minimum_added_lightning_damage": 1, "attack_maximum_added_lightning_damage": 4})])
        high = item("Iron Ring", [mod({"attack_minimum_added_lightning_damage": 1, "attack_maximum_added_lightning_damage": 15})])
        a, b = score(low, spec, 12, GD, CFG), score(high, spec, 12, GD, CFG)
        self.assertEqual((a.rows[0].value, b.rows[0].value), (2.5, 8.0))
        self.assertGreater(b.total, a.total)
        ring = GD.base_by_name("Iron Ring")
        ref = (GD.top_roll("attack_minimum_added_lightning_damage", ring, 12)
               + GD.top_roll("attack_maximum_added_lightning_damage", ring, 12)) / 2
        self.assertAlmostEqual(a.rows[0].norm, 2.5 / ref)
        self.assertEqual(a.unranked, [])

    def test_empty_priority_list(self):
        s = score(SIMPLE, SlotSpec([]), 12, GD, CFG)
        self.assertEqual((s.rows, s.total, s.partial), ([], 0, False))

    def test_verdicts(self):
        v = verdict(S(1.18), S(1.0), CFG)
        self.assertEqual(v.kind, "UPGRADE")
        self.assertAlmostEqual(v.pct, 18.0)
        self.assertEqual(verdict(S(1.04), S(1.0), CFG).kind, "SIDEGRADE")
        self.assertEqual(verdict(S(0.96), S(1.0), CFG).kind, "SIDEGRADE")
        self.assertEqual(verdict(S(0.5), S(1.0), CFG).kind, "WORSE")

    def test_verdict_against_zero(self):
        self.assertEqual(verdict(S(0.3), S(0.0), CFG), Verdict("UPGRADE", None))
        self.assertEqual(verdict(S(0.0), S(0.0), CFG), Verdict("SIDEGRADE", 0))


if __name__ == "__main__":
    unittest.main()


class WeaponDamageDecidesTest(unittest.TestCase):
    """Seen in play: a bow with 18.4 physical damage per second against a worn 25.1 was
    called an upgrade because its accuracy roll was nearer that mod's ceiling."""

    def rows(self, dps, accuracy):
        from gear_advisor.scoring import Row, SlotScore
        rows = [Row("Physical DPS", 1, 1.0, dps, dps / 100, True, "pdps"),
                Row("# to Accuracy Rating", 2, 0.75, accuracy, accuracy / 40, True, "explicit.accuracy")]
        return SlotScore(rows, sum(r.weight * r.norm for r in rows), False)

    def test_less_damage_is_worse_whatever_the_lesser_rows_say(self):
        from gear_advisor.scoring import verdict
        from gear_advisor.config import Config
        got = verdict(self.rows(18.4, 36), self.rows(25.1, 19), Config())
        self.assertEqual(got.kind, "WORSE")
        self.assertAlmostEqual(got.pct, (18.4 - 25.1) / 25.1 * 100, places=1)
        self.assertEqual(verdict(self.rows(30, 0), self.rows(25.1, 19), Config()).kind, "UPGRADE")

    def test_equal_damage_is_settled_by_the_other_rows(self):
        from gear_advisor.scoring import verdict
        from gear_advisor.config import Config
        self.assertEqual(verdict(self.rows(25.5, 36), self.rows(25.1, 5), Config()).kind, "UPGRADE")

    def test_other_slots_are_judged_on_the_whole_list_as_before(self):
        from gear_advisor.scoring import Row, SlotScore, verdict
        from gear_advisor.config import Config

        def piece(life, resist):
            rows = [Row("Life", 1, 1.0, life, life / 100, True, "explicit.life"),
                    Row("Resist", 2, 0.75, resist, resist / 40, True, "explicit.res")]
            return SlotScore(rows, sum(r.weight * r.norm for r in rows), False)
        self.assertEqual(verdict(piece(18, 36), piece(25, 19), Config()).kind, "UPGRADE")
