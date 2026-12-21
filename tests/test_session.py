import json
import shutil
import tempfile
import unittest
from pathlib import Path

from gear_advisor.character import Character
from gear_advisor.config import Config
from gear_advisor.session import Session, base_class
from tests.helpers import BUILD, FIX, GD, item
from tests.test_cli import URL, fake_fetch

LVL = "2026/12/20 04:00:46 1 ab [INFO Client 324] : {} ({}) is now level {}\n"
JOIN = "2026/12/20 04:05:00 1 ab [INFO Client 324] : {} has joined the area.\n"
SYNTH = FIX / "clip-synth"


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.builds, self.data, self.log = root / "builds", root / "data", root / "Client.txt"
        self.builds.mkdir()
        (self.builds / "5b9x6007.build.json").write_text(BUILD.to_json())
        shutil.copy(Path(__file__).parent.parent / "builds" / "5b9x6007.rules.toml", self.builds)
        self.log.write_text(LVL.format("mcrphase", "Shadow", 12))

    def tearDown(self):
        self.tmp.cleanup()

    def make(self):
        return Session(Config(), GD, self.builds, self.data, self.log)

    def second_build(self, build_id="monk0001", cls="Monk", name="Some Monk Build"):
        raw = json.loads(BUILD.to_json())
        raw.update(id=build_id, name=name, cls=cls)
        (self.builds / f"{build_id}.build.json").write_text(json.dumps(raw))

    def actions(self, s, heading):
        section = next(sec for sec in s.menu().sections if sec.heading.startswith(heading))
        return section.rows

    def test_base_class(self):
        self.assertEqual(base_class("Shadow"), "Shadow")
        self.assertEqual(base_class("Witchhunter"), "Mercenary")
        self.assertEqual(base_class("Stormweaver"), "Sorceress")
        self.assertEqual(base_class("Something New"), "Something New")

    def test_imported_guide_knows_its_class(self):
        self.assertEqual(BUILD.cls, "Shadow")

    def test_follows_my_most_recent_character_and_matches_the_guide_by_class(self):
        s = self.make()
        self.assertEqual(s.character, Character("mcrphase", "Shadow", 12))
        self.assertEqual(s.build.id, "5b9x6007")
        m = s.evaluate((SYNTH / "dagger_rare_plain.txt").read_text(), 0)
        self.assertEqual(m.state, "no_equipped")

    def test_other_players_are_not_followed(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 12) + JOIN.format("friend") + LVL.format("friend", "Monk", 40))
        self.assertEqual(self.make().character.name, "mcrphase")

    def test_a_character_of_another_class_has_no_guide_until_one_is_chosen(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 12) + LVL.format("noodle", "Monk", 14))
        s = self.make()
        self.assertEqual(s.character.name, "noodle")
        self.assertIsNone(s.build)
        m = s.evaluate((SYNTH / "dagger_rare_plain.txt").read_text(), 0)
        self.assertEqual((m.state, m.headline), ("no_build", "No guide set for noodle (Monk)"))
        self.assertIn("menu", " ".join(m.extra))

    def test_guide_choice_is_remembered_per_character(self):
        self.second_build()
        self.log.write_text(LVL.format("mcrphase", "Shadow", 12) + LVL.format("noodle", "Monk", 14))
        s = self.make()
        self.assertEqual(s.build.id, "monk0001")          # matched by class
        s.act(("build", "5b9x6007"))                       # chosen by hand for the monk
        self.assertEqual(s.build.id, "5b9x6007")
        again = self.make()
        self.assertEqual(again.build.id, "5b9x6007")
        again.act(("character", "mcrphase"))
        self.assertEqual((again.character.name, again.build.id), ("mcrphase", "5b9x6007"))
        again.act(("character", None))
        self.assertEqual(again.character.name, "noodle")

    def test_two_guides_for_one_class_need_a_choice(self):
        self.second_build("shadow02", "Shadow", "Other Shadow Build")
        s = self.make()
        self.assertIsNone(s.build)
        s.act(("build", "shadow02"))
        self.assertEqual(self.make().build.id, "shadow02")

    def test_level_up_updates_level_and_switches_character(self):
        s = self.make()
        s.levelled(Character("mcrphase", "Shadow", 13))
        self.assertEqual(s.character.level, 13)
        note = s.levelled(Character("noodle", "Monk", 2))
        self.assertEqual(s.character.name, "noodle")
        self.assertIn("noodle", note)
        s.act(("character", "mcrphase"))
        s.levelled(Character("noodle", "Monk", 3))
        self.assertEqual(s.character.name, "mcrphase")     # pinned by hand stays

    def test_bracket_pin_is_per_character(self):
        s = self.make()
        self.assertEqual(s.advisor.bracket().name, "Level 10+")
        s.act(("bracket", "Set 1"))
        self.assertEqual(self.make().advisor.bracket().name, "Set 1")
        s.act(("bracket", None))
        self.assertEqual(self.make().advisor.bracket().name, "Level 10+")

    def test_menu_shows_characters_guides_and_brackets(self):
        self.second_build()
        self.log.write_text(LVL.format("mcrphase", "Shadow", 12) + LVL.format("noodle", "Monk", 14))
        s = self.make()
        chars = self.actions(s, "Character")
        self.assertEqual([(r.text, r.selected, r.action) for r in chars],
                         [("Automatic - whoever levelled last", True, ("character", None)),
                          ("noodle - Monk 14", False, ("character", "noodle")),
                          ("mcrphase - Shadow 12", False, ("character", "mcrphase"))])
        guides = self.actions(s, "Guide")
        self.assertEqual([(r.text, r.selected) for r in guides[:2]],
                         [(BUILD.name, False), ("Some Monk Build", True)])
        self.assertEqual(guides[-1].action, ("import",))
        brackets = self.actions(s, "Level bracket")
        self.assertEqual(brackets[0].text, "Automatic - by level (now Level 10+)")
        self.assertTrue(brackets[0].selected)
        self.assertIn(("bracket", "Set 1"), [r.action for r in brackets])

    def test_add_guide_from_a_link_assigns_it_to_the_current_character(self):
        shutil.rmtree(self.builds)
        self.log.write_text(LVL.format("noodle", "Monk", 14))
        s = self.make()
        self.assertIsNone(s.build)
        message = s.add_guide(URL, fake_fetch)
        self.assertIn("Dagger", message)
        self.assertEqual(s.build.id, "5b9x6007")
        self.assertTrue((self.builds / "5b9x6007.rules.toml").is_file())
        self.assertEqual(s.add_guide("not a link", fake_fetch), "That is not a Maxroll guide link")

    def test_gamble_tips_come_from_worn_gear_and_level(self):
        s = self.make()
        self.assertEqual(s.gamble_tips(), [])
        s.advisor.store.put(item("Crone Knife"), "Weapon", 0)
        self.assertEqual([(t.kind, t.base) for t in s.gamble_tips()], [("Dagger", "Simple Dagger")])
        self.assertEqual(s.gamble_tips(since=11), [])      # unlocked before this level-up
        self.assertEqual(len(s.gamble_tips(since=9)), 1)
        rows = self.actions(s, "Worth gambling")
        self.assertEqual([r.text for r in rows], ["Dagger: Simple Dagger, from level 10 (you wear Crone Knife)"])

    def test_gamble_tips_follow_the_guides_armour_type(self):
        s = self.make()
        slot, spec = next((k, v) for k, v in s.advisor.bracket().slots.items()
                          if v.example and GD.base_power(GD.base_by_id(v.example.base_id)) > 0
                          and GD.base_by_id(v.example.base_id).item_class == "Body Armour")
        guide = GD.base_by_id(spec.example.base_id)
        other = next(GD.base_by_name(n) for n in GD.base_names()
                     if GD.base_by_name(n).item_class == "Body Armour" and GD.base_power(GD.base_by_name(n)) > 0
                     and GD.base_by_name(n).drop_level <= 12 and GD.base_by_name(n) not in GD.family(guide))
        s.advisor.store.put(item(other.name), slot, 0)
        tip = s.gamble_tips()[0]
        self.assertTrue(tip.guide)
        self.assertIn(GD.base_by_name(tip.base), GD.family(guide))
        self.assertIn("the guide's armour type", self.actions(s, "Worth gambling")[0].text)

    def test_no_gamble_section_when_there_is_nothing_to_gamble_for(self):
        self.assertFalse([sec for sec in self.make().menu().sections if sec.heading.startswith("Worth gambling")])

    def test_no_character_in_the_log(self):
        self.log.write_text("")
        s = self.make()
        m = s.evaluate((SYNTH / "dagger_rare_plain.txt").read_text(), 0)
        self.assertEqual(m.state, "no_level")


if __name__ == "__main__":
    unittest.main()
