import unittest
from pathlib import Path

from gear_advisor import derive
from gear_advisor.itemtext import parse_item
from tests.helpers import GD

SYNTH = Path(__file__).parent / "fixtures" / "clip-synth"


def read(name):
    return (SYNTH / name).read_text()


def stats(item, kind=None):
    return sorted(s for m in item.mods if kind is None or m.kind == kind for s in m.stats)


class ItemTextTest(unittest.TestCase):
    def test_not_an_item(self):
        self.assertIsNone(parse_item("https://example.com", GD))
        self.assertIsNone(parse_item("", GD))
        self.assertIsNone(parse_item(None, GD))

    def test_header_rare(self):
        it = parse_item(read("dagger_rare_plain.txt"), GD)
        self.assertEqual((it.item_class, it.rarity, it.name, it.base_name), ("Dagger", "rare", "Doom Fang", "Simple Dagger"))
        self.assertEqual(it.base.id.rsplit("/", 1)[1], "FourDagger3")
        self.assertEqual((it.ilvl, it.quality, it.sockets), (12, 20, 1))

    def test_weapon_properties(self):
        p = parse_item(read("dagger_rare_plain.txt"), GD).properties
        self.assertEqual((p["physical_damage_min"], p["physical_damage_max"]), (26, 52))
        self.assertEqual((p["fire_damage_min"], p["fire_damage_max"]), (2, 5))
        self.assertEqual((p["critical_strike_chance"], p["attacks_per_second"]), (15.0, 2.09))

    def test_explicit_mods(self):
        it = parse_item(read("dagger_rare_plain.txt"), GD)
        self.assertEqual(stats(it, "explicit"), sorted([
            ("local_physical_damage_+%", 64.0), ("local_minimum_added_physical_damage", 6.0),
            ("local_maximum_added_physical_damage", 11.0), ("local_minimum_added_fire_damage", 2.0),
            ("local_maximum_added_fire_damage", 5.0), ("local_attack_speed_+%", 10.0),
            ("base_mana_gained_on_enemy_death", 3.0)]))
        # The plain copy does not say which side a mod is on; the mod data does.
        sides = {m.stats[0][0]: m.affix for m in it.mods if m.kind == "explicit"}
        self.assertEqual((sides["local_physical_damage_+%"], sides["local_attack_speed_+%"]), ("prefix", "suffix"))
        self.assertIsNone(next(m for m in it.mods if m.kind == "rune").affix)

    def test_rune_mod_kind(self):
        it = parse_item(read("dagger_rare_plain.txt"), GD)
        self.assertEqual(stats(it, "rune"), [("local_physical_damage_+%", 16.0)])
        self.assertEqual(it.stat("local_physical_damage_+%", bare=True), 64)

    def test_advanced_copy_gives_affix_and_tier(self):
        it = parse_item(read("dagger_rare_adv.txt"), GD)
        phys = next(m for m in it.mods if m.kind == "explicit" and m.stats[0][0] == "local_physical_damage_+%")
        speed = next(m for m in it.mods if m.stats and m.stats[0][0] == "local_attack_speed_+%")
        self.assertEqual((phys.affix, phys.tier, phys.text), ("prefix", 2, "64% increased Physical Damage"))
        self.assertEqual((speed.affix, speed.tier), ("suffix", 2))

    def test_plain_and_advanced_agree(self):
        plain = parse_item(read("dagger_rare_plain.txt"), GD)
        adv = parse_item(read("dagger_rare_adv.txt"), GD)
        self.assertEqual(stats(plain), stats(adv))
        self.assertEqual(plain.properties, adv.properties)

    def test_magic_base_found_inside_name(self):
        it = parse_item(read("dagger_clean_magic.txt"), GD)
        self.assertEqual((it.rarity, it.base_name, it.name), ("magic", "Crone Knife", "Serrated Crone Knife of Skill"))
        self.assertEqual(stats(it, "implicit"), [("local_maximum_added_cold_damage", 3.0), ("local_minimum_added_cold_damage", 1.0)])

    def test_normal_item_and_implicit(self):
        it = parse_item(read("ring_normal.txt"), GD)
        self.assertEqual((it.rarity, it.base_name, it.item_class), ("normal", "Iron Ring", "Ring"))
        self.assertEqual([m.kind for m in it.mods], ["implicit"])
        self.assertEqual(stats(it), [("attack_maximum_added_physical_damage", 4.0), ("attack_minimum_added_physical_damage", 1.0)])

    def test_armour_properties_and_mods(self):
        it = parse_item(read("jacket_rare_plain.txt"), GD)
        self.assertEqual((it.properties["evasion"], it.properties["energy_shield"]), (74, 35))
        self.assertIn(("local_evasion_and_energy_shield_+%", 40.0), stats(it))
        self.assertIn(("base_fire_damage_resistance_%", 18.0), stats(it))

    def test_unique_flavour_text_is_not_a_mod(self):
        it = parse_item(read("ring_unique.txt"), GD)
        self.assertEqual(it.rarity, "unique")
        self.assertNotIn("Fear is highly infectious.", [m.text for m in it.mods])

    def test_unrecognised_mod_kept(self):
        it = parse_item(read("ring_unique.txt"), GD)
        self.assertEqual([m.text for m in it.mods if m.kind == "unrecognised"], ["Grants a pony"])
        self.assertIn(("base_maximum_life", 25.0), stats(it))

    def test_unknown_base_keeps_parsing(self):
        it = parse_item(read("dagger_rare_plain.txt").replace("Simple Dagger", "Zzz Dagger"), GD)
        self.assertIsNone(it.base)
        self.assertEqual((it.base_name, it.item_class), ("Zzz Dagger", "Daggers"))
        self.assertTrue(it.mods)

    def test_windows_line_endings(self):
        it = parse_item(read("ring_normal.txt").replace("\n", "\r\n"), GD)
        self.assertEqual(it.base_name, "Iron Ring")

    def test_raw_kept(self):
        text = read("ring_normal.txt")
        self.assertEqual(parse_item(text, GD).raw, text)

    def test_bare_matches_displayed_when_clean(self):
        # No quality, no rune: recomputing from base + mods must give what the game shows.
        it = parse_item(read("dagger_clean_magic.txt"), GD)
        self.assertAlmostEqual(derive.value(it, "pdps", True), derive.value(it, "pdps", False), delta=0.6)
        self.assertAlmostEqual(derive.value(it, "crit", True), derive.value(it, "crit", False), delta=0.01)
        jacket = parse_item(read("jacket_rare_plain.txt"), GD)
        self.assertAlmostEqual(derive.value(jacket, "ev", True), derive.value(jacket, "ev", False), delta=1)
        self.assertAlmostEqual(derive.value(jacket, "es", True), derive.value(jacket, "es", False), delta=1)


if __name__ == "__main__":
    unittest.main()


REAL = Path(__file__).parent / "fixtures" / "clip"


def real(name):
    return parse_item((REAL / f"{name}.txt").read_text(), GD)


class RealSampleTest(unittest.TestCase):
    """Item text as the game copies it, from another tool's test data (see clip/SOURCE.md)."""

    def test_elemental_damage_line_is_split_by_element(self):
        p = real("rare_bow").properties
        self.assertEqual((p["fire_damage_min"], p["fire_damage_max"]), (27.0, 36.0))
        self.assertEqual((p["cold_damage_min"], p["cold_damage_max"]), (9.0, 13.0))
        self.assertEqual((p["lightning_damage_min"], p["lightning_damage_max"]), (5.0, 82.0))
        self.assertEqual((p["physical_damage_min"], p["attacks_per_second"]), (36.0, 1.2))

    def test_single_element_line(self):
        p = real("magic_mace").properties
        self.assertEqual((p["lightning_damage_min"], p["lightning_damage_max"]), (1.0, 50.0))

    def test_header_lines_give_side_and_tier_and_are_not_mods(self):
        mods = real("rare_ring").mods
        self.assertEqual([(m.kind, m.affix, m.tier, m.text) for m in mods], [
            ("implicit", None, None, "+8% to all Elemental Resistances"),
            ("explicit", "prefix", 3, "+143 to Evasion Rating"),
            ("explicit", "suffix", 7, "+12 to Strength"),
            ("explicit", "suffix", 3, "8% increased Mana Regeneration Rate"),
            ("explicit", "suffix", 3, "5% increased Light Radius"),
            ("explicit", "suffix", 7, "+15% to Cold Resistance")])

    def test_rune_quality_sockets_and_trailing_note(self):
        it = real("rare_body_runed")
        self.assertEqual((it.quality, it.sockets, it.ilvl, it.name, it.base_name),
                         (20, 3, 80, "Hate Pelt", "Soldier Cuirass"))
        self.assertEqual([m.text for m in it.mods if m.kind == "rune"],
                         ["54% increased Armour, Evasion and Energy Shield"])
        texts = [m.text for m in it.mods]
        self.assertIn("+256 to Armour", texts)                       # "(desecrated)" tag dropped
        self.assertIn("48% reduced Duration of Bleeding on You", texts)   # range written high-low
        self.assertFalse(any("b/o" in t or "Note" in t for t in texts))

    def test_fractured_desecrated_and_enchant(self):
        it = real("rare_amulet_fractured")
        by_text = {m.text: m for m in it.mods}
        self.assertEqual(by_text["+37% to Cold Resistance"].affix, "suffix")
        self.assertEqual(by_text["+17% to Fire and Chaos Resistances"].affix, "suffix")
        self.assertEqual(by_text["18% increased Rarity of Items found"].kind, "implicit")
        # Not a stat the data knows: kept and reported, never dropped.
        self.assertEqual(by_text["Allocates Cooked"].kind, "unrecognised")
        self.assertNotIn("Fractured Item", by_text)

    def test_normal_item_has_no_mods(self):
        it = real("normal_helmet")
        self.assertEqual((it.rarity, it.quality, it.mods), ("normal", 9, []))
        self.assertEqual((it.properties["armour"], it.properties["energy_shield"]), (174.0, 60.0))

    def test_unique_flavour_text_is_not_a_mod(self):
        it = real("unique_focus")
        self.assertEqual(len(it.mods), 5)
        self.assertEqual(it.name, "The Eternal Spark")

    def test_cannot_use_line_is_not_the_base_name(self):
        text = (REAL / "rare_ring.txt").read_text().replace(
            "Prismatic Ring\n", "Prismatic Ring\nYou cannot use this item. Its stats will be ignored\n")
        it = parse_item(text, GD)
        self.assertEqual((it.name, it.base_name), ("Rune Loop", "Prismatic Ring"))

    def test_unidentified_item(self):
        text = ("Item Class: Body Armours\nRarity: Rare\nWaxed Jacket\n--------\nEvasion Rating: 53\n"
                "Energy Shield: 25\n--------\nRequires: 13 Dexterity, 13 Int\n--------\nItem Level: 14\n"
                "--------\nUnidentified\n")
        it = parse_item(text, GD)
        self.assertEqual((it.base_name, it.mods, it.identified), ("Waxed Jacket", [], False))
        self.assertTrue(real("rare_ring").identified)
