import tempfile
import unittest
from pathlib import Path

from gear_advisor import rules
from tests.helpers import bracket, item, mod

WSPEC = bracket("Level 10+").slots["Weapon"]
PHYS = {"local_physical_damage_+%": 40}
REAL = Path(__file__).parent.parent / "builds" / "5b9x6007.rules.toml"


def load(text):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "r.toml"
        p.write_text(text)
        return rules.load(p)


def one(when, **extra):
    head = "".join(f"{k} = {v!r}\n" for k, v in extra.items()).replace("'", '"')
    return load(f"[[rule]]\n{head}when = {when!r}\nadvice = \"do it\"\n".replace("'", '"'))


def advice(rs, it, slot="Weapon", level=12, base_better=False):
    return rules.advice(rs, it, slot, WSPEC, level, base_better)


class RulesTest(unittest.TestCase):
    def test_rarity(self):
        self.assertEqual(advice(one(["magic"]), item("Simple Dagger", rarity="magic")), ["do it"])
        self.assertEqual(advice(one(["magic"]), item("Simple Dagger", rarity="rare")), [])

    def test_level_range(self):
        rs = one(["normal"], min_level=10, max_level=20)
        it = item("Simple Dagger", rarity="normal")
        self.assertEqual([advice(rs, it, level=l) for l in (9, 10, 20, 21)], [[], ["do it"], ["do it"], []])

    def test_slots(self):
        rs = one(["normal"], slots=["Ring"])
        self.assertEqual(advice(rs, item("Iron Ring", rarity="normal"), slot="Ring"), ["do it"])
        self.assertEqual(advice(rs, item("Iron Ring", rarity="normal"), slot="Weapon"), [])

    def test_ranked_prefix_via_computed_group(self):
        rs = one(["ranked_prefix:3"])
        self.assertEqual(advice(rs, item("Simple Dagger", [mod(PHYS, affix="prefix")])), ["do it"])

    def test_ranked_prefix_needs_a_prefix(self):
        rs = one(["ranked_prefix:3"])
        self.assertEqual(advice(rs, item("Simple Dagger", [mod({"local_attack_speed_+%": 8}, affix="suffix")])), [])

    def test_ranked_prefix_respects_n(self):
        melee = item("Simple Dagger", [mod({"melee_skill_gem_level_+": 1}, affix="prefix")])
        self.assertEqual(advice(one(["ranked_prefix:3"]), melee), [])
        self.assertEqual(advice(one(["ranked_prefix:4"]), melee), ["do it"])

    def test_ranked_prefix_when_affix_unknown_counts_as_possible(self):
        self.assertEqual(advice(one(["ranked_prefix:3"]), item("Simple Dagger", [mod(PHYS)])), ["do it"])

    def test_ranked_prefix_ignores_runes_and_implicits(self):
        it = item("Simple Dagger", [mod(PHYS, kind="rune"), mod(PHYS, kind="implicit")])
        self.assertEqual(advice(one(["ranked_prefix:3"]), it), [])

    def test_open_prefix(self):
        rs = one(["open_prefix"])
        two = [mod(PHYS, affix="prefix"), mod({"local_minimum_added_physical_damage": 3}, affix="prefix")]
        three = two + [mod({"local_accuracy_rating": 20}, affix="prefix")]
        self.assertEqual(advice(rs, item("Simple Dagger", two, rarity="rare")), ["do it"])
        self.assertEqual(advice(rs, item("Simple Dagger", three, rarity="rare")), [])
        self.assertEqual(advice(rs, item("Simple Dagger", two[:1], rarity="magic")), [])

    def test_open_suffix(self):
        rs = one(["open_suffix"])
        self.assertEqual(advice(rs, item("Simple Dagger", [mod(PHYS, affix="prefix")], rarity="magic")), ["do it"])

    def test_open_affix_false_when_affix_unknown(self):
        self.assertEqual(advice(one(["open_prefix"]), item("Simple Dagger", [mod(PHYS)], rarity="rare")), [])

    def test_base_better(self):
        rs = one(["base_better"])
        it = item("Simple Dagger")
        self.assertEqual((advice(rs, it, base_better=True), advice(rs, it, base_better=False)), (["do it"], []))

    def test_all_conditions_must_hold(self):
        rs = one(["magic", "ranked_prefix:3"])
        self.assertEqual(advice(rs, item("Simple Dagger", [mod(PHYS, affix="prefix")], rarity="rare")), [])

    def test_unknown_condition_is_a_load_error(self):
        with self.assertRaisesRegex(ValueError, r"rule 1.*shiny"):
            one(["shiny"])

    def test_unknown_key_is_a_load_error(self):
        with self.assertRaisesRegex(ValueError, "advise"):
            load('[[rule]]\nwhen = ["normal"]\nadvise = "x"\n')

    def test_missing_file_is_empty(self):
        rs = rules.load(Path("/nonexistent/rules.toml"))
        self.assertEqual((rs.rules, rs.targets), ([], []))

    def test_shipped_rules_load_and_follow_the_guide(self):
        rs = rules.load(REAL)
        magic = item("Simple Dagger", [mod(PHYS, affix="prefix")], rarity="magic")
        self.assertEqual(len(advice(rs, magic, level=12)), 1)
        self.assertIn("Regal", advice(rs, magic, level=12)[0])
        self.assertEqual(advice(rs, magic, level=9), [])
        rare = item("Simple Dagger", [mod(PHYS, affix="prefix")], rarity="rare")
        self.assertTrue(any("until level 30" in a for a in advice(rs, rare, level=12)))
        self.assertTrue(any("Exalted Orb is reasonable" in a for a in advice(rs, rare, level=30)))
        self.assertFalse(any("Chaos" in a for a in advice(rs, rare, level=65)))
        self.assertEqual(rs.targets[0].text, "Mana Leech")

    def test_no_rule_no_advice(self):
        self.assertEqual(advice(rules.load(REAL), item("Waxed Jacket", rarity="magic"), slot="BodyArmour"), [])


if __name__ == "__main__":
    unittest.main()
