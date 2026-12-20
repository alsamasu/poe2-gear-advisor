import json
import tempfile
import unittest
from pathlib import Path

from gear_advisor.build import Build
from gear_advisor.guide_maxroll import import_url, normalize, profile_id_from_html

FIX = Path(__file__).parent / "fixtures"
PAGE = (FIX / "guide_page.html").read_text()
RAW = (FIX / "profile_5b9x6007.json").read_bytes()
URL = "https://maxroll.gg/poe2/build-guides/the-dagger-shadow-leveling-guide"
BUILD = normalize(json.loads(RAW), URL)


def bracket(name):
    return next(b for b in BUILD.brackets if b.name == name)


L5, L10, L55 = bracket("Level 5+"), bracket("Level 10+"), bracket("Level 55+")


class MaxrollTest(unittest.TestCase):
    def test_profile_id(self):
        self.assertEqual(profile_id_from_html(PAGE), "5b9x6007")

    def test_no_planner(self):
        with self.assertRaisesRegex(ValueError, "no Maxroll planner"):
            profile_id_from_html("<html></html>")

    def test_identity(self):
        self.assertEqual((BUILD.id, BUILD.source_url, BUILD.date), ("5b9x6007", URL, "2026-12-20 01:32:09"))
        self.assertIn("Dagger", BUILD.name)

    def test_brackets(self):
        names = [(b.profile, b.name) for b in BUILD.brackets]
        self.assertIn(("Leveling", "Level 10+"), names)
        self.assertIn(("Endgame", "Set 1"), names)

    def test_min_level_prefers_metadata_over_name(self):
        self.assertEqual(L55.min_level, 50)
        self.assertEqual(bracket("Early Endgame").min_level, 65)

    def test_min_level_falls_back_to_name(self):
        self.assertEqual(L5.min_level, 5)

    def test_min_level_none_without_either(self):
        self.assertIsNone(bracket("Set 1").min_level)

    def test_weapon_priorities_level10(self):
        self.assertEqual(L10.slots["Weapon"].priorities[:4],
                         ["local_physical_damage_+%", "local_minimum_added_physical_damage",
                          "local_attack_speed_+%", "melee_skill_gem_level_+"])
        self.assertIsNone(L10.slots["Weapon"].inherited_from)

    def test_paired_slots_keep_their_own_lists(self):
        self.assertNotEqual(L55.slots["Ring"].priorities, L55.slots["Ring2"].priorities)

    def test_example_base(self):
        ex = L10.slots["Weapon"].example
        self.assertEqual(ex.base_id, "Metadata/Items/Weapons/OneHandWeapons/Daggers/FourDagger3")
        self.assertEqual((ex.ilvl, ex.rarity), (12, "rare"))
        self.assertEqual(ex.stats["local_attack_speed_+%"], 10)
        # rune and explicit physical % add up: 64 + 16
        self.assertEqual(ex.stats["local_physical_damage_+%"], 80)

    def test_example_properties(self):
        self.assertEqual(L55.slots["BodyArmour"].example.properties, {"evasion": 208, "energy_shield": 65})

    def test_notes_flattened(self):
        self.assertIn("physical is best", L10.slots["Weapon"].notes)
        self.assertEqual(L5.slots["Weapon"].notes.splitlines()[0],
                         "GET ONE CRONE DAGGER FROM WEAPON PILES IN RED VALE.")

    def test_inherits_when_no_priority(self):
        s = L5.slots["Weapon"]
        self.assertEqual(s.priorities, L10.slots["Weapon"].priorities)
        self.assertEqual(s.inherited_from, "Level 10+")

    def test_inherits_from_nearest(self):
        self.assertEqual(bracket("Early Endgame").slots["Ring"].inherited_from, "Level 55+")

    def test_slot_without_any_list_has_empty_priorities(self):
        s = L10.slots["Weapon2"]
        self.assertEqual((s.priorities, s.inherited_from), ([], None))
        self.assertIn("Trap", s.notes)

    def test_bracket_for(self):
        self.assertEqual(BUILD.bracket_for(12).name, "Level 10+")
        self.assertEqual(BUILD.bracket_for(9).name, "Level 5+")
        self.assertEqual(BUILD.bracket_for(50).name, "Level 55+")
        self.assertIsNone(BUILD.bracket_for(None))
        self.assertIsNone(BUILD.bracket_for(1))
        self.assertEqual(BUILD.bracket_for(12, pinned="Set 1").name, "Set 1")

    def test_no_level_bracket_never_auto(self):
        self.assertEqual(BUILD.bracket_for(100).name, "Early Endgame")

    def test_pinned_unknown_name_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "Nope"):
            BUILD.bracket_for(12, pinned="Nope")

    def test_roundtrip(self):
        self.assertEqual(Build.from_json(BUILD.to_json()), BUILD)

    def test_import_writes_files_and_reports_change(self):
        later = json.loads(RAW)
        later["date"] = "2026-12-25 00:00:00"
        responses = {"n": 0}

        def fetch(url):
            if "planners.maxroll.gg" in url:
                self.assertTrue(url.endswith("/profiles/poe2/5b9x6007"))
                responses["n"] += 1
                return RAW if responses["n"] == 1 else json.dumps(later).encode()
            return PAGE.encode()

        with tempfile.TemporaryDirectory() as d:
            dest = Path(d)
            build, first = import_url(URL, dest, fetch)
            _, second = import_url(URL, dest, fetch)
            self.assertEqual(build.id, "5b9x6007")
            self.assertEqual(sorted(p.name for p in dest.iterdir()),
                             ["5b9x6007.build.json", "5b9x6007.raw.json"])
            self.assertEqual(Build.from_json((dest / "5b9x6007.build.json").read_text()).date,
                             "2026-12-25 00:00:00")
        self.assertEqual((first, second), (False, True))


if __name__ == "__main__":
    unittest.main()
