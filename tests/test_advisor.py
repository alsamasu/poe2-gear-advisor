import tempfile
import unittest
from pathlib import Path

from gear_advisor import rules
from gear_advisor.advisor import Advisor
from gear_advisor.character import Character
from gear_advisor.config import Config
from tests.helpers import BUILD, GD, item, mod

RULES = rules.load(Path(__file__).parent.parent / "builds" / "5b9x6007.rules.toml")
SYNTH = Path(__file__).parent / "fixtures" / "clip-synth"
ME = Character("mcrphase", "Shadow", 12)
LEECH = "base_mana_leech_from_physical_attack_damage_permyriad"
DAY = 86400.0


def ring(n, name):
    return item("Iron Ring", [mod({"additional_all_attributes": n})], name=name)


def belt(life, extra=(), name="Belt"):
    return item("Linen Belt", [mod({"base_maximum_life": life}), *extra], name=name)


def jacket(life, extra=(), name="Jacket", **kw):
    return item("Waxed Jacket", [mod({"base_maximum_life": life}), *extra], name=name, **kw)


class AdvisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.adv = self.make(ME)

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, character, **cfg):
        return Advisor(Config(**cfg), GD, BUILD, RULES, Path(self.tmp.name), character)

    def wear(self, it, slot, when=1000.0):
        self.adv.store.mark(it, [slot], when)

    def see(self, it, now=1000.0):
        return self.adv.evaluate_item(it, now)

    # --- states that are not a verdict -------------------------------------------------
    def test_no_item(self):
        for raw in (None, "", "https://example.com"):
            m = self.adv.evaluate(raw)
            self.assertEqual((m.state, m.headline), ("no_item", "No item under the cursor"))

    def test_no_level(self):
        m = self.make(None).evaluate_item(jacket(10), 0)
        self.assertEqual((m.state, m.headline), ("no_level", "Level unknown - set level in config"))

    def test_level_from_config_when_log_has_none(self):
        self.assertEqual(self.make(None, level=12).evaluate_item(jacket(10), 0).bracket,
                         "Level 10+ - from level 10 | level 12")

    def test_no_bracket_for_level(self):
        m = self.make(Character("mcrphase", "Shadow", 3)).evaluate_item(jacket(10), 0)
        self.assertEqual((m.state, m.headline), ("no_level", "No guide bracket for level 3"))

    def test_pinned_bracket(self):
        m = self.make(ME, bracket="Set 1").evaluate_item(jacket(10), 0)
        self.assertEqual(m.bracket, "Set 1 | mcrphase 12")

    def test_no_slot(self):
        m = self.see(item("Crude Bow"))
        self.assertEqual((m.state, m.headline), ("no_slot", "Not a slot this build uses"))

    def test_no_equipped(self):
        m = self.see(jacket(20))
        self.assertEqual((m.state, m.headline), ("no_equipped", "No equipped Body armour recorded"))
        self.assertEqual((m.rows[0].label, m.rows[0].new, m.rows[0].old, m.rows[0].arrow),
                         ("# to maximum Life", "20", "", ""))

    def test_slot_the_guide_does_not_rank(self):
        self.wear(item("Clamping Trap"), "Weapon2")
        m = self.see(item("Clamping Trap"))
        self.assertEqual((m.state, m.headline), ("verdict", "The guide ranks no stats for Weapon set 2"))
        self.assertIn("Trap", m.note)

    # --- verdicts ---------------------------------------------------------------------
    def test_upgrade(self):
        self.wear(belt(10), "Belt")
        m = self.see(belt(20))
        self.assertEqual((m.state, m.headline, m.bracket),
                         ("verdict", "UPGRADE +100% vs equipped", "Level 10+ - from level 10 | mcrphase 12"))
        self.assertEqual((m.rows[0].position, m.rows[0].new, m.rows[0].old, m.rows[0].arrow), (1, "20", "10", "^"))
        self.assertIsNone(m.alt)

    def test_worse_and_sidegrade(self):
        self.wear(belt(20), "Belt")
        self.assertEqual(self.see(belt(10)).headline, "WORSE -50% vs equipped")
        self.assertEqual(self.see(belt(20)).headline, "SIDEGRADE +0% vs equipped")
        self.assertEqual(self.see(belt(10)).rows[0].arrow, "v")
        self.assertEqual(self.see(belt(20)).rows[0].arrow, "=")

    def test_base_defences_count_toward_the_verdict(self):
        # Same life on both; the worn jacket's evasion and energy shield still score.
        self.wear(jacket(10), "BodyArmour")
        # Defences are measured against the best any body armour type reaches at this level.
        self.assertEqual(self.see(jacket(20)).headline, "UPGRADE +59% vs equipped")

    def test_equipped_scores_zero(self):
        self.wear(item("Iron Ring"), "Ring")
        self.wear(item("Iron Ring"), "Ring2")
        self.assertEqual(self.see(ring(2, "New")).headline, "Replace Ring: better (yours scores 0)")
        self.wear(item("Linen Belt"), "Belt")
        belt = item("Linen Belt", [mod({"base_maximum_life": 10})])
        self.assertEqual(self.see(belt).headline, "UPGRADE vs equipped (yours scores 0)")

    def test_paired_slots_headline_best_swap(self):
        self.wear(ring(2, "Weak"), "Ring")
        self.wear(ring(6, "Strong"), "Ring2")
        m = self.see(ring(4, "Mid"))
        self.assertEqual((m.headline, m.alt), ("Replace Ring: +100%", "Ring 2: WORSE -33%"))
        self.assertEqual(m.rows[2].old, "2")

    def test_paired_slots_not_an_upgrade_anywhere(self):
        self.wear(ring(6, "A"), "Ring")
        self.wear(ring(7, "B"), "Ring2")
        m = self.see(ring(4, "Mid"))
        self.assertEqual((m.headline, m.alt), ("WORSE -33% vs Ring", "Ring 2: WORSE -43%"))

    def test_paired_slot_with_one_side_unrecorded(self):
        self.wear(ring(2, "Weak"), "Ring")
        m = self.see(ring(4, "Mid"))
        self.assertEqual((m.headline, m.alt), ("Replace Ring: +100%", "Ring 2: nothing recorded"))

    def test_second_ring_slot_missing_from_bracket_borrows_the_first(self):
        adv = self.make(Character("mcrphase", "Shadow", 7))
        adv.store.mark(ring(2, "Weak"), ["Ring"], 1.0)
        adv.store.mark(ring(6, "Strong"), ["Ring2"], 1.0)
        m = adv.evaluate_item(ring(4, "Mid"), 2.0)
        self.assertEqual(m.alt.split(":")[0], "Ring 2")
        self.assertIn("Priorities borrowed from Level 10+", m.extra)
        self.assertEqual(m.bracket, "Level 5+ - from level 5 | mcrphase 7")

    def test_partial(self):
        self.wear(belt(10), "Belt")
        m = self.see(belt(20, [mod({}, kind="unrecognised", text="Grants a pony")]))
        self.assertEqual(m.headline, "UPGRADE +100% vs equipped (partial)")
        self.assertIn("(not understood) Grants a pony", m.extra)

    def test_unranked_listed(self):
        self.wear(jacket(10), "BodyArmour")
        m = self.see(jacket(20, [mod({"base_maximum_mana": 9}, text="+9 to maximum Mana")]))
        self.assertIn("(unranked) +9 to maximum Mana", m.extra)

    def test_display_units(self):
        self.adv.set_character(Character("mcrphase", "Shadow", 55))
        self.wear(item("Iron Ring", [mod({LEECH: 500})]), "Ring")
        m = self.see(item("Iron Ring", [mod({LEECH: 650})]))
        leech = next(r for r in m.rows if "Mana" in r.label)
        self.assertEqual((leech.new, leech.old), ("6.5", "5"))

    # --- supporting lines -------------------------------------------------------------
    def test_base_craft_and_note_lines(self):
        self.wear(item("Crone Knife", name="Old"), "Weapon")
        hovered = item("Simple Dagger", [mod({"local_physical_damage_+%": 40}, affix="prefix")], rarity="magic")
        m = self.see(hovered)
        self.assertEqual(m.base[0], "Simple Dagger (10) beats your Crone Knife (5)")
        self.assertEqual(len(m.craft), 1)
        self.assertIn("Regal", m.craft[0])
        self.assertIn("physical is best", m.note)

    def test_no_regal_advice_for_a_magic_dagger_with_only_a_suffix(self):
        self.adv.mark_equipped((SYNTH / "dagger_clean_magic.txt").read_text(), 5.0)
        raw = (SYNTH / "dagger_clean_magic.txt").read_text().replace("45% increased Physical Damage\n", "")
        m = self.adv.evaluate(raw, 10.0)
        self.assertFalse(any("Regal" in c for c in m.craft))

    def test_as_worn_line_when_quality_or_runes_differ(self):
        worn = item("Simple Dagger", [mod({"local_physical_damage_+%": 40}), mod({"local_physical_damage_+%": 16}, kind="rune")],
                    {"physical_damage_min": 12, "physical_damage_max": 28, "attacks_per_second": 1.9,
                     "critical_strike_chance": 15}, quality=20, sockets=1)
        new = item("Simple Dagger", [mod({"local_physical_damage_+%": 40})],
                   {"physical_damage_min": 8, "physical_damage_max": 20, "attacks_per_second": 1.9,
                    "critical_strike_chance": 15}, sockets=2)
        self.wear(worn, "Weapon")
        m = self.see(new)
        self.assertEqual(m.headline.split(":")[0], "SIDEGRADE +0% vs Main hand")
        line = next(e for e in m.extra if e.startswith("as worn today"))
        self.assertRegex(line, r"^as worn today: -\d+%, sockets 2 vs 1$")

    def test_no_as_worn_line_when_nothing_differs(self):
        self.wear(jacket(10), "BodyArmour")
        self.assertFalse(any(e.startswith("as worn") for e in self.see(jacket(20)).extra))

    def test_resistance_loss_warning(self):
        self.wear(jacket(10, [mod({"base_fire_damage_resistance_%": 18})]), "BodyArmour")
        m = self.see(jacket(40))
        self.assertIn("Loses 18% to Fire Resistance", m.extra)

    def test_no_loss_warning_when_kept(self):
        self.wear(jacket(10, [mod({"base_fire_damage_resistance_%": 18})]), "BodyArmour")
        m = self.see(jacket(40, [mod({"base_fire_damage_resistance_%": 20})]))
        self.assertFalse(any(e.startswith("Loses") for e in m.extra))

    def test_guide_target_loss_warning(self):
        self.adv.set_character(Character("mcrphase", "Shadow", 30))
        self.wear(item("Iron Ring", [mod({LEECH: 500})]), "Ring")
        m = self.see(ring(4, "Mid"))
        self.assertIn("Loses Mana Leech (a guide target)", m.extra)

    def test_stale_equipped_record(self):
        self.wear(jacket(10), "BodyArmour", when=1000.0)
        self.assertIn("Equipped Body armour recorded 3 days ago", self.see(jacket(20), now=1000.0 + 3 * DAY + 5).extra)
        self.assertFalse(any("recorded" in e for e in self.see(jacket(20), now=1000.0 + 3600).extra))

    # --- marking ----------------------------------------------------------------------
    def test_mark_equipped(self):
        raw = (SYNTH / "jacket_rare_plain.txt").read_text()
        m = self.adv.mark_equipped(raw, 5.0)
        self.assertEqual((m.state, m.headline), ("saved", "Saved as Body armour"))
        self.assertEqual(self.adv.store.get("BodyArmour")[0].name, "Gale Shroud")

    def test_mark_paired_then_again(self):
        raw = (SYNTH / "ring_normal.txt").read_text()
        first = self.adv.mark_equipped(raw, 5.0)
        self.assertEqual((first.headline, first.extra), ("Saved as Ring", ["Press again within 2 seconds for Ring 2"]))
        self.assertEqual(self.adv.mark_equipped(raw, 6.0).headline, "Saved as Ring 2")

    def test_mark_not_an_item_or_no_slot(self):
        self.assertEqual(self.adv.mark_equipped("hello", 5.0).state, "no_item")
        bow = (SYNTH / "ring_normal.txt").read_text().replace("Iron Ring", "Crude Bow")
        self.assertEqual(self.adv.mark_equipped(bow, 5.0).state, "no_slot")

    def test_mark_works_without_a_known_level(self):
        adv = self.make(None)
        self.assertEqual(adv.mark_equipped((SYNTH / "jacket_rare_plain.txt").read_text(), 5.0).state, "saved")

    def test_equipped_gear_is_per_character(self):
        self.wear(jacket(10), "BodyArmour")
        self.adv.set_character(Character("other", "Monk", 12))
        self.assertEqual(self.see(jacket(20)).state, "no_equipped")
        self.adv.set_character(ME)
        self.assertEqual(self.see(jacket(20)).state, "verdict")

    # --- end to end from copy text ----------------------------------------------------
    def test_evaluate_from_text(self):
        self.adv.mark_equipped((SYNTH / "dagger_clean_magic.txt").read_text(), 5.0)
        m = self.adv.evaluate((SYNTH / "dagger_rare_plain.txt").read_text(), 10.0)
        self.assertEqual(m.state, "verdict")
        self.assertTrue(m.headline.startswith("Replace Main hand: +"))
        self.assertEqual(m.rows[0].label, "Physical DPS")
        self.assertEqual(m.base[0], "Simple Dagger (10) beats your Crone Knife (5)")
        self.assertEqual(m.alt, "Off hand: nothing recorded")

    def test_base_missing_from_data_asks_for_an_update(self):
        self.adv.mark_equipped((SYNTH / "dagger_clean_magic.txt").read_text(), 5.0)
        raw = (SYNTH / "dagger_rare_plain.txt").read_text().replace("Simple Dagger", "Zzz Dagger")
        m = self.adv.evaluate(raw, 10.0)
        self.assertEqual((m.state, m.headline), ("no_base", "Base not in data - run update-data"))
        self.assertEqual(m.base, ["Base not in data - run update-data"])
        self.assertFalse(any(w in m.headline for w in ("UPGRADE", "WORSE", "SIDEGRADE", "Replace")))

    def test_pinned_bracket_without_a_level_gives_no_verdict(self):
        m = self.make(None, bracket="Set 1").evaluate_item(belt(20), 0)
        self.assertEqual((m.state, m.headline), ("no_level", "Level unknown - set level in config"))

    def test_rows_pair_by_stat_not_by_position_in_the_list(self):
        from gear_advisor.scoring import Row, SlotScore
        new = SlotScore([Row("Physical DPS", 1, 1.0, 63.4, 0.9, True, "pdps"),
                         Row("Crit chance", 5, 0.3, 15.0, 0.5, True, "crit")], 1.0, False, [], [])
        old = SlotScore([Row("# increased Physical Damage", 1, 1.0, 45.0, None, False, "local_physical_damage_+%"),
                         Row("Crit chance", 5, 0.3, 17.0, 0.6, True, "crit")], 1.0, True, [], [])
        rows = self.adv._rows(new, old)
        self.assertEqual((rows[0].label, rows[0].new, rows[0].old, rows[0].arrow), ("Physical DPS", "63.4", "?", "?"))
        self.assertEqual((rows[1].old, rows[1].arrow), ("17.0%", "v"))

    def test_item_in_a_worn_slot_is_recorded_without_any_other_key(self):
        m = self.adv.evaluate_item(ring(5, "ring5"), 10.0, zone="worn-right")
        self.assertEqual((m.state, m.headline), ("worn", "Wearing: Ring 2"))
        self.assertTrue(m.rows)
        self.assertEqual(self.adv.store.get("Ring2")[0].name, "ring5")
        self.assertIsNone(self.adv.store.get("Ring"))
        m = self.adv.evaluate_item(ring(7, "ring7"), 11.0, zone="worn-left")
        self.assertEqual(m.headline, "Wearing: Ring")
        self.assertEqual(self.adv.store.get("Ring2")[0].name, "ring5")

    def test_single_slot_items_ignore_the_side(self):
        self.assertEqual(self.adv.evaluate_item(belt(10), 0, zone="worn-right").headline, "Wearing: Belt")

    def test_the_same_item_cannot_be_worn_twice(self):
        self.adv.evaluate_item(ring(5, "ring5"), 10.0, zone="worn-left")
        self.adv.evaluate_item(ring(5, "ring5"), 11.0, zone="worn-right")
        self.assertIsNone(self.adv.store.get("Ring"))
        self.assertEqual(self.adv.store.get("Ring2")[0].name, "ring5")

    def test_worn_item_seen_in_the_backpack_is_forgotten(self):
        self.adv.evaluate_item(belt(10), 10.0, zone="worn-left")
        m = self.adv.evaluate_item(belt(10), 20.0, zone="bag")
        self.assertEqual((m.state, m.headline), ("unworn", "This was your Belt - no longer worn"))
        self.assertIsNone(self.adv.store.get("Belt"))
        self.assertIn("Hold", " ".join(m.extra))

    def test_without_a_known_area_nothing_is_recorded_or_forgotten(self):
        self.adv.evaluate_item(belt(10), 10.0, zone="worn-left")
        m = self.adv.evaluate_item(belt(10), 20.0)
        self.assertEqual(m.state, "verdict")
        self.assertIsNotNone(self.adv.store.get("Belt"))

    def test_unidentified_item_gets_no_verdict(self):
        self.wear(jacket(10), "Chest")
        unknown = jacket(0)
        unknown.mods, unknown.identified = [], False
        m = self.see(unknown)
        self.assertEqual((m.state, m.headline), ("unidentified", "Unidentified - identify it to compare"))

    def test_panel_names_the_character_and_level(self):
        self.wear(belt(10), "Belt")
        self.assertEqual(self.see(belt(20)).bracket, "Level 10+ - from level 10 | mcrphase 12")

    def test_unique_with_unknown_mod_is_scored_and_partial(self):
        self.wear(item("Iron Ring"), "Ring")
        m = self.adv.evaluate((SYNTH / "ring_unique.txt").read_text(), 10.0)
        self.assertEqual(m.state, "verdict")
        self.assertTrue(m.headline.endswith("(partial)"))


if __name__ == "__main__":
    unittest.main()


class EngineVerdictTest(unittest.TestCase):
    """With the calculation engine attached, its numbers decide; the guide rows stay."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.adv = Advisor(Config(), GD, BUILD, RULES, Path(self.tmp.name), ME)
        self.asked = []

    def tearDown(self):
        self.tmp.cleanup()

    def engine(self, answers):
        """answers: engine slot -> (damage, toughness) with the new item; base is 100/1000."""
        def compare(slot, raw):
            self.asked.append((slot, raw))
            if slot not in answers:
                return None
            dps, ehp = answers[slot]
            return ({"CombinedDPS": 100.0, "TotalEHP": 1000.0},
                    {"CombinedDPS": float(dps), "TotalEHP": float(ehp)}, "Ethereal Knives")
        self.adv.compare = compare

    def see(self, it):
        it.raw = it.raw or f"raw of {it.name}"
        return self.adv.evaluate_item(it, 1000.0)

    def test_the_engine_overrules_the_guide_rows(self):
        self.adv.store.mark(belt(10), ["Belt"], 1000.0)
        self.engine({"Belt": (100, 800)})
        m = self.see(belt(20, name="More Life"))
        self.assertEqual(m.headline, "WORSE: damage +0%, toughness -20%")
        self.assertEqual(self.asked, [("Belt", "raw of More Life")])
        self.assertEqual(m.rows[0].arrow, "^")
        self.assertIn("Damage (Ethereal Knives): 100 to 100", m.extra)
        self.assertIn("Effective health: 1,000 to 800", m.extra)
        self.assertIn("Judged by Path of Building with the guide's gems", m.extra)

    def test_mixed_when_they_pull_opposite_ways(self):
        self.adv.store.mark(belt(10), ["Belt"], 1000.0)
        self.engine({"Belt": (130, 800)})
        self.assertEqual(self.see(belt(20)).headline, "MIXED: damage +30%, toughness -20%")

    def test_falls_back_to_the_guide_rows_when_the_engine_cannot_say(self):
        self.adv.store.mark(belt(10), ["Belt"], 1000.0)
        self.engine({})
        m = self.see(belt(20))
        self.assertEqual(m.headline, "UPGRADE +100% vs equipped")
        self.assertNotIn("Judged by Path of Building with the guide's gems", m.extra)

    def test_paired_slots_take_the_engines_best_swap(self):
        self.adv.store.mark(ring(2, "Weak"), ["Ring"], 1000.0)
        self.adv.store.mark(ring(6, "Strong"), ["Ring2"], 1000.0)
        self.engine({"Ring 1": (90, 1000), "Ring 2": (120, 1000)})
        m = self.see(ring(4, "Mid"))
        self.assertEqual((m.headline, m.alt), ("Replace Ring 2: damage +20%, toughness +0%",
                                               "Ring: WORSE (damage -10%, toughness +0%)"))
        self.assertEqual(m.rows[2].old, "6")

    def test_paired_slots_with_no_upgrade(self):
        self.adv.store.mark(ring(2, "Weak"), ["Ring"], 1000.0)
        self.adv.store.mark(ring(6, "Strong"), ["Ring2"], 1000.0)
        self.engine({"Ring 1": (90, 1000), "Ring 2": (80, 1000)})
        m = self.see(ring(4, "Mid"))
        self.assertEqual(m.headline, "WORSE vs Ring: damage -10%, toughness +0%")

    def test_a_paired_slot_the_engine_cannot_judge_falls_back_entirely(self):
        self.adv.store.mark(ring(2, "Weak"), ["Ring"], 1000.0)
        self.adv.store.mark(ring(6, "Strong"), ["Ring2"], 1000.0)
        self.engine({"Ring 1": (90, 1000)})
        self.assertEqual(self.see(ring(4, "Mid")).headline, "Replace Ring: +100%")

    def test_the_engine_is_not_asked_about_an_item_with_no_copied_text(self):
        self.adv.store.mark(belt(10), ["Belt"], 1000.0)
        self.engine({"Belt": (100, 800)})
        self.assertEqual(self.adv.evaluate_item(belt(20), 1000.0).headline, "UPGRADE +100% vs equipped")
        self.assertEqual(self.asked, [])
