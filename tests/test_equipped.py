import tempfile
import unittest
from pathlib import Path

from gear_advisor.equipped import EquippedStore, slots_for
from tests.helpers import GD, bracket, item, mod

L5, L10 = bracket("Level 5+"), bracket("Level 10+")


class SlotsForTest(unittest.TestCase):
    def test_dagger(self):
        self.assertEqual(slots_for(item("Simple Dagger"), L10, GD), ["Weapon", "Offhand"])

    def test_ring(self):
        self.assertEqual(slots_for(item("Iron Ring"), L10, GD), ["Ring", "Ring2"])

    def test_ring_when_bracket_lists_only_one(self):
        self.assertEqual(slots_for(item("Iron Ring"), L5, GD), ["Ring", "Ring2"])

    def test_single_slots(self):
        self.assertEqual(slots_for(item("Waxed Jacket"), L10, GD), ["BodyArmour"])
        self.assertEqual(slots_for(item("Leatherplate Boots"), L10, GD), ["Boots"])
        self.assertEqual(slots_for(item("Linen Belt"), L10, GD), ["Belt"])

    def test_trap_goes_to_second_weapon_set(self):
        self.assertEqual(slots_for(item("Clamping Trap"), L10, GD), ["Weapon2"])

    def test_class_the_build_does_not_use(self):
        self.assertEqual(slots_for(item("Crude Bow"), L10, GD), [])

    def test_unknown_base_falls_back_to_the_copied_class_name(self):
        unknown = item("Zzz Dagger")
        unknown.item_class = "Daggers"
        self.assertEqual(slots_for(unknown, L10, GD), ["Weapon", "Offhand"])
        unknown.item_class = "Thingies"
        self.assertEqual(slots_for(unknown, L10, GD), [])


class EquippedStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.store = EquippedStore(self.dir, "mcrphase", GD)
        self.old = item("Iron Ring", [mod({"base_maximum_life": 10})], name="Old Loop")
        self.new = item("Lazuli Ring", [mod({"base_maximum_life": 30})], name="New Loop")
        self.helm = item("Face Mask", name="Hat")

    def tearDown(self):
        self.tmp.cleanup()

    def test_mark_single(self):
        self.assertEqual(self.store.mark(self.helm, ["Helm"], 100.0), "Helm")
        got, when = self.store.get("Helm")
        self.assertEqual((got.name, when), ("Hat", 100.0))

    def test_mark_no_slot(self):
        self.assertIsNone(self.store.mark(self.helm, [], 100.0))

    def test_get_empty(self):
        self.assertIsNone(self.store.get("Helm"))

    def test_mark_twice_moves_to_second(self):
        self.store.mark(self.old, ["Ring", "Ring2"], 50.0)
        self.assertEqual(self.store.mark(self.new, ["Ring", "Ring2"], 100.0), "Ring")
        self.assertEqual(self.store.mark(self.new, ["Ring", "Ring2"], 101.0), "Ring2")
        self.assertEqual(self.store.get("Ring")[0].name, "Old Loop")
        self.assertEqual(self.store.get("Ring2")[0].name, "New Loop")

    def test_third_press_wraps_back_to_first(self):
        self.store.mark(self.old, ["Ring", "Ring2"], 50.0)
        self.store.mark(self.new, ["Ring", "Ring2"], 100.0)
        self.store.mark(self.new, ["Ring", "Ring2"], 101.0)
        self.assertEqual(self.store.mark(self.new, ["Ring", "Ring2"], 102.0), "Ring")
        self.assertEqual(self.store.get("Ring")[0].name, "New Loop")
        self.assertIsNone(self.store.get("Ring2"))

    def test_mark_after_window_stays_first(self):
        self.store.mark(self.new, ["Ring", "Ring2"], 100.0)
        self.assertEqual(self.store.mark(self.new, ["Ring", "Ring2"], 103.5), "Ring")

    def test_different_item_within_window_is_a_fresh_mark(self):
        self.store.mark(self.old, ["Ring", "Ring2"], 100.0)
        self.assertEqual(self.store.mark(self.new, ["Ring", "Ring2"], 100.5), "Ring")

    def test_per_character(self):
        self.store.mark(self.helm, ["Helm"], 100.0)
        self.assertIsNone(EquippedStore(self.dir, "other", GD).get("Helm"))

    def test_persist(self):
        self.store.mark(self.helm, ["Helm"], 100.0)
        again = EquippedStore(self.dir, "mcrphase", GD)
        self.assertEqual(again.get("Helm")[0], self.helm)
        self.assertEqual(list(again.all()), ["Helm"])

    def test_character_name_cannot_escape_the_directory(self):
        EquippedStore(self.dir, "../evil", GD).mark(self.helm, ["Helm"], 1.0)
        self.assertEqual([p.parent.name for p in self.dir.rglob("*.json")], ["equipped"])


if __name__ == "__main__":
    unittest.main()
