"""Runs the real engine when one is installed; set GEAR_ADVISOR_ENGINE to its folder."""
import os
import unittest
from pathlib import Path

from gear_advisor import engine

WHERE = os.environ.get("GEAR_ADVISOR_ENGINE")
SYNTH = Path(__file__).parent / "fixtures" / "clip-synth"


@unittest.skipUnless(WHERE and engine.installed(Path(WHERE)), "no engine installed")
class RealEngineTest(unittest.TestCase):
    def test_a_jacket_changes_the_characters_defences(self):
        e = engine.open_engine(Path(WHERE))
        self.addCleanup(e.close)
        self.assertTrue(e.start(), e.error)
        who = {"class": "Monk", "level": 12, "nodes": [], "attributes": {}, "items": {},
               "skills": [[{"id": "Metadata/Items/Gem/SkillGemPoisonBurstArrow", "level": 20}]]}
        self.assertTrue(e.load(who), e.error)
        self.assertEqual(e.skipped, [])
        base, new = e.compare("Body Armour", (SYNTH / "jacket_rare_plain.txt").read_text())
        self.assertGreater(base["Life"], 0)
        self.assertGreater(new["Evasion"] + new["EnergyShield"], base["Evasion"] + base["EnergyShield"])
        self.assertIsNone(e.compare("Body Armour", "not an item"))
        self.assertIsNone(e.compare("No Such Slot", (SYNTH / "jacket_rare_plain.txt").read_text()))
        self.assertTrue(e.ready)


if __name__ == "__main__":
    unittest.main()
