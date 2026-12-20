import tempfile
import unittest
from pathlib import Path

import re

from gear_advisor.gamedata import FILES, GameData, plain, update_data

FIX = Path(__file__).parent / "fixtures" / "gamedata"
GD = GameData.load(FIX)
DAGGER = GD.base_by_name("Simple Dagger")


class GameDataTest(unittest.TestCase):
    def test_base_lookup(self):
        self.assertEqual((DAGGER.id.rsplit("/", 1)[1], DAGGER.drop_level, DAGGER.item_class),
                         ("FourDagger3", 10, "Dagger"))
        self.assertIs(GD.base_by_id(DAGGER.id), DAGGER)
        self.assertIsNone(GD.base_by_name("Zzz Dagger"))

    def test_weapon_properties_flattened(self):
        self.assertEqual((DAGGER.properties["physical_damage_min"], DAGGER.properties["physical_damage_max"],
                          DAGGER.properties["attack_time"]), (6, 14, 526))

    def test_armour_properties_flattened(self):
        jacket = GD.base_by_name("Waxed Jacket")
        self.assertEqual((jacket.properties["evasion"], jacket.properties["energy_shield"]), (53, 25))

    def test_family_is_same_class_real_bases_only(self):
        names = [b.name for b in GD.family(DAGGER)]
        self.assertIn("Crone Knife", names)
        self.assertNotIn("Winged Dagger", names)   # unique-only base
        self.assertNotIn("Ethereal Blade", names)  # not a drop
        self.assertTrue(all(b.item_class == "Dagger" for b in GD.family(DAGGER)))

    def test_family_keeps_attribute_type_for_armour(self):
        fam = GD.family(GD.base_by_name("Waxed Jacket"))
        self.assertTrue(all("dex_int_armour" in b.tags for b in fam))
        self.assertFalse(any("Runeforged" in b.name for b in fam))

    def test_best_base_by_level(self):
        crone = GD.base_by_name("Crone Knife")
        self.assertEqual(GD.best_base(crone, 9).name, "Crone Knife")
        self.assertEqual(GD.best_base(crone, 10).name, "Simple Dagger")
        self.assertEqual(GD.best_base(crone, 16).name, "Skinning Knife")

    def test_best_base_below_every_drop_level_returns_input(self):
        self.assertIs(GD.best_base(DAGGER, 0), DAGGER)

    def test_best_base_without_base_stats_returns_input(self):
        ring = GD.base_by_name("Iron Ring")
        self.assertIs(GD.best_base(ring, 50), ring)

    def test_top_roll_respects_level(self):
        self.assertEqual(GD.top_roll("local_physical_damage_+%", DAGGER, 8), 64)
        self.assertEqual(GD.top_roll("local_physical_damage_+%", DAGGER, 80), 169)

    def test_top_roll_none_when_stat_cannot_roll_on_base(self):
        self.assertIsNone(GD.top_roll("base_movement_velocity_+%", DAGGER, 80))

    def test_top_roll_ignores_zero_weight_tier(self):
        # ManaLeech1 (level 1) has weight 0 on rings; ManaLeech2 needs level 21.
        ring = GD.base_by_name("Iron Ring")
        stat = "base_mana_leech_from_physical_attack_damage_permyriad"
        self.assertIsNone(GD.top_roll(stat, ring, 20))
        self.assertEqual(GD.top_roll(stat, ring, 21), 590)

    def test_first_roll_is_lowest_tier_that_can_spawn(self):
        ring = GD.base_by_name("Iron Ring")
        self.assertEqual(GD.first_roll("base_mana_leech_from_physical_attack_damage_permyriad", ring), 590)
        self.assertIsNone(GD.first_roll("base_movement_velocity_+%", DAGGER))

    def test_match_line_local_vs_global(self):
        self.assertEqual(GD.match_line("64% increased Physical Damage", DAGGER),
                         [("local_physical_damage_+%", 64.0)])
        ring = GD.base_by_name("Iron Ring")
        self.assertEqual(GD.match_line("7% increased Attack Speed", GD.base_by_name("Gauze Wraps")),
                         [("attack_speed_+%", 7.0)])
        self.assertEqual(GD.match_line("7% increased Attack Speed", DAGGER),
                         [("local_attack_speed_+%", 7.0)])
        self.assertIsNotNone(ring)

    def test_match_line_two_values(self):
        self.assertEqual(GD.match_line("Adds 6 to 11 Physical Damage", DAGGER),
                         [("local_minimum_added_physical_damage", 6.0),
                          ("local_maximum_added_physical_damage", 11.0)])

    def test_match_line_converts_display_units(self):
        ring = GD.base_by_name("Iron Ring")
        self.assertEqual(GD.match_line("Leech 5.5% of Physical Attack Damage as Mana", ring),
                         [("base_mana_leech_from_physical_attack_damage_permyriad", 550.0)])

    def test_match_line_fixed_value_tiers(self):
        self.assertEqual(GD.match_line("+2 to Level of all Melee Skills", GD.base_by_name("Gauze Wraps")),
                         [("melee_skill_gem_level_+", 2.0)])

    def test_match_line_implicit(self):
        self.assertEqual(GD.match_line("Adds 1 to 4 Physical Damage to Attacks", GD.base_by_name("Iron Ring")),
                         [("attack_minimum_added_physical_damage", 1.0),
                          ("attack_maximum_added_physical_damage", 4.0)])

    def test_match_line_only_seen_inside_a_two_line_mod(self):
        self.assertEqual(GD.match_line("5% increased Light Radius", None), [("light_radius_+%", 5.0)])

    def test_literal_minimum_with_ranged_maximum(self):
        # Tier text is "Adds 1 to (4-6) Lightning Damage": the 1 is a value too.
        self.assertEqual(GD.match_line("Adds 1 to 19 Lightning Damage", DAGGER),
                         [("local_minimum_added_lightning_damage", 1.0),
                          ("local_maximum_added_lightning_damage", 19.0)])
        self.assertEqual(GD.match_line("Adds 1 to 15 Lightning damage to Attacks", GD.base_by_name("Iron Ring")),
                         [("attack_minimum_added_lightning_damage", 1.0),
                          ("attack_maximum_added_lightning_damage", 15.0)])

    def test_every_single_line_affix_reads_back_its_own_rolls(self):
        import json
        mods = json.loads((FIX / "mods.min.json").read_text())
        rng = re.compile(r"\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")
        affixes = {k: m for k, m in mods.items() if m.get("generation_type") in ("prefix", "suffix")
                   and m.get("domain") == "item" and m.get("text") and "\n" not in m["text"] and m["stats"]}
        wrong = []
        for key, m in affixes.items():
            text = m["text"]
            # A name with no number in it ("Totemic Wood Lure") cannot carry a roll.
            if not re.search(r"\d", text) and any(s["min"] != s["max"] for s in m["stats"]):
                continue
            for pick in (1, 2):
                line = rng.sub(lambda g: g.group(pick), plain(text))
                got = GD.match_line(line, None)
                want = sorted(s["min"] if pick == 1 else s["max"] for s in m["stats"])
                # The same words can belong to another stat (local and global attack
                # speed); without a base the line alone cannot say which.
                if got is not None and {i for i, _ in got} != {s["id"] for s in m["stats"]}:
                    continue
                if got is None or len(got) != len(want) or any(
                        abs(a - b) > 0.011 * max(1, abs(b)) for a, b in zip(sorted(v for _, v in got), want)):
                    wrong.append((key, line, got, want))
        self.assertEqual(wrong[:5], [])

    def test_match_reports_prefix_or_suffix(self):
        self.assertEqual(GD.match("64% increased Physical Damage", DAGGER).affix, "prefix")
        self.assertEqual(GD.match("7% increased Attack Speed", DAGGER).affix, "suffix")
        self.assertIsNone(GD.match("Grants a pony", DAGGER))

    def test_class_id_from_display_name(self):
        self.assertEqual(GD.class_id("Daggers"), "Dagger")
        self.assertEqual(GD.class_id("Body Armours"), "Body Armour")
        self.assertIsNone(GD.class_id("Zzz"))

    def test_match_line_without_base(self):
        self.assertEqual(GD.match_line("+35 to maximum Life", None), [("base_maximum_life", 35.0)])

    def test_match_line_unknown(self):
        self.assertIsNone(GD.match_line("Grants a pony", DAGGER))

    def test_stat_text(self):
        self.assertEqual(GD.stat_text("base_maximum_life"), "# to maximum Life")
        self.assertEqual(GD.stat_text("no_such_stat"), "no_such_stat")

    def test_shown_converts_raw_units_back_to_display(self):
        self.assertEqual(GD.shown("base_mana_leech_from_physical_attack_damage_permyriad", 550), 5.5)
        self.assertEqual(GD.shown("base_maximum_life", 35), 35)
        self.assertEqual(GD.shown("no_such_stat", 7), 7)

    def test_knows_stat(self):
        self.assertTrue(GD.knows_stat("base_maximum_life"))
        self.assertFalse(GD.knows_stat("filters.misc.mystery"))

    def test_load_ignores_non_numeric_properties(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "mods.min.json").write_text("{}")
            Path(d, "base_items.min.json").write_text(
                '{"Metadata/Items/Currency/X": {"name": "Whetstone", "item_class": "StackableCurrency",'
                ' "drop_level": 1, "tags": ["currency"], "domain": "item", "release_state": "released",'
                ' "properties": {"description": "Improves quality", "stack_size": 20,'
                ' "evasion": {"min": 1, "max": 2}}}}')
            base = GameData.load(Path(d)).base_by_name("Whetstone")
        self.assertEqual(base.properties, {"stack_size": 20.0, "evasion": 2.0})

    def test_update_is_atomic(self):
        calls = []

        def fetch(url):
            calls.append(url)
            if len(calls) == 2:
                raise OSError("network down")
            return b"{}"

        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "data"
            with self.assertRaises(OSError):
                update_data(dest, fetch)
            self.assertEqual(list(dest.iterdir()) if dest.exists() else [], [])

    def test_update_writes_all_files(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "data"
            update_data(dest, lambda url: b"{}")
            self.assertEqual(sorted(p.name for p in dest.iterdir()), sorted(FILES))


if __name__ == "__main__":
    unittest.main()
