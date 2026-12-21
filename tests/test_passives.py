import json
import tempfile
import unittest
from pathlib import Path

from gear_advisor import passives
from gear_advisor.character import LogTail, parse_passive, passives_by_character
from gear_advisor.passives import Step, Tree
from tests.helpers import FIX, GD

TREE = Tree.load(FIX / "gamedata" / "passive_tree.min.json")
RAW = json.loads((FIX / "profile_5b9x6007.json").read_text())
LVL = "2026/12/20 04:00:46 1 ab [INFO Client 324] : {} ({}) is now level {}\n"
JOIN = "2026/12/20 04:05:00 1 ab [INFO Client 324] : {} has joined the area.\n"
GOT = "2026/12/20 06:21:32 1 f4ab5b1d [INFO Client 324] Successfully allocated passive skill id: {}, name: X\n"
GONE = "2026/12/20 06:21:32 1 f4ab5976 [INFO Client 324] Successfully unallocated passive skill id: {}, name: X\n"


def have(*ids):
    return {TREE.by_id(i).hash for i in ids}


class TreeTest(unittest.TestCase):
    def test_nodes_are_found_by_log_id_and_by_guide_number(self):
        node = TREE.by_id("attack_speed25")
        self.assertEqual((node.hash, node.name, node.big), (10364, "Attack Damage", False))
        self.assertTrue(TREE.by_hash(49220).big)
        self.assertIsNone(TREE.by_id("no_such_node"))
        self.assertEqual(TREE.by_hash(1).name, "node 1")

    def test_game_data_carries_the_tree(self):
        self.assertEqual(GD.passives.by_hash(10364).id, "attack_speed25")

    def test_missing_file_means_no_tree(self):
        self.assertIsNone(Tree.load(FIX / "gamedata" / "nothing.json"))


class GeometryTest(unittest.TestCase):
    def test_nodes_have_a_place_and_neighbours(self):
        x, y = TREE.pos(10364)
        self.assertIsInstance(x, float)
        self.assertNotEqual(TREE.pos(10364), TREE.pos(42857))
        self.assertIn(42857, TREE.links(10364))
        self.assertIn(10364, TREE.links(42857))      # a link works both ways
        self.assertIsNone(TREE.pos(1))

    def test_links_along_one_ring_are_arcs(self):
        import math
        arcs = [(a, b, TREE.arc(a, b)) for a in TREE.numbers() for b in TREE.links(a) if TREE.arc(a, b)]
        self.assertGreater(len(arcs), 10)
        a, b, (cx, cy, radius) = arcs[0]
        for number in (a, b):
            x, y = TREE.pos(number)
            self.assertAlmostEqual(math.hypot(x - cx, y - cy), radius, delta=1)
        self.assertIsNone(TREE.arc(7576, 33866))       # different rings of one group: a straight line

    def test_links_the_game_bends_are_arcs_of_the_radius_it_names(self):
        import json, math
        raw = json.loads((FIX / "gamedata" / "passive_tree.min.json").read_text())
        bent = [(p["hash"], c, s) for g in raw["groups"] for p in g["passives"]
                for c, s in zip(p["connections"], p["splines"]) if s not in (0, 2147483647)]
        self.assertGreater(len(bent), 5)
        for a, b, spline in bent:
            cx, cy, radius = TREE.arc(a, b)
            self.assertEqual(radius, raw["orbit_radii"][abs(spline)])
            for number in (a, b):
                x, y = TREE.pos(number)
                self.assertAlmostEqual(math.hypot(x - cx, y - cy), radius, delta=1)
            self.assertEqual(TREE.arc(a, b), TREE.arc(b, a))
        # Seen in the guide's picture: a positive bend from left to right dips below the
        # straight line, so its centre lies above.
        a, b, spline = next(x for x in bent if x[2] > 0)
        (ax, ay), (bx, by) = TREE.pos(a), TREE.pos(b)
        cx, cy, _ = TREE.arc(a, b)
        side = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        self.assertLess(side, 0)
        straight = [(p["hash"], c) for g in raw["groups"] for p in g["passives"]
                    for c, s in zip(p["connections"], p["splines"]) if s == 2147483647]
        for a, b in straight:
            self.assertIsNone(TREE.arc(a, b))

    def test_map_frames_the_held_segment_and_the_whole_way_to_the_notable(self):
        from gear_advisor import passive_map
        mine = have("attack_speed25")
        p = passives.progress(passives.plan(RAW, "Leveling"), mine, TREE)
        x, y, half = passive_map.window(TREE, mine, p.path)
        self.assertGreaterEqual(half, passive_map.VIEW)
        for number in [n.hash for n in p.path] + sorted(mine):
            px, py = TREE.pos(number)
            self.assertLess(abs(px - x), half)
            self.assertLess(abs(py - y), half)
        # Held nodes far from the way ahead do not stretch the picture.
        far = max(TREE.numbers(), key=lambda n: abs(TREE.pos(n)[0] - x))
        self.assertEqual(passive_map.window(TREE, mine | {far}, p.path), (x, y, half))
        self.assertIsNone(passive_map.window(TREE, mine, []))

    def test_map_draws_the_path(self):
        import cairo
        from gear_advisor import passive_map
        p = passives.progress(passives.plan(RAW, "Leveling"), have("attack_speed25"), TREE)
        size = passive_map.measure(1.0)
        self.assertEqual(size[0], size[1])
        self.assertLess(size[0], 320)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *size)
        passive_map.render(cairo.Context(surface), TREE, have("attack_speed25"), p.path, 1.0)
        self.assertGreater(sum(1 for b in bytes(surface.get_data())[3::4] if b), 2000)
        empty = cairo.ImageSurface(cairo.FORMAT_ARGB32, *size)
        passive_map.render(cairo.Context(empty), TREE, set(), [], 1.0)     # nothing to show: no crash


class AttributeTest(unittest.TestCase):
    WEIGHTS = {"dexterity": 2000, "intelligence": 1100, "strength": 600}

    def test_gem_requirements_of_the_guides_gems(self):
        self.assertEqual(passives.gem_weights(RAW, "Leveling", GD.gems), self.WEIGHTS)
        self.assertEqual(passives.gem_weights(RAW, "Nope", GD.gems), {})

    def test_the_guides_gem_groups_for_a_level(self):
        early = passives.skill_groups(RAW, "Leveling", 12)
        self.assertEqual(early[0][0], {"id": "Metadata/Items/Gems/SkillGemViperStrike", "level": early[0][0]["level"]})
        self.assertEqual(len(early), 8)
        later = passives.skill_groups(RAW, "Leveling", 20)
        self.assertEqual(later[0][0]["id"], "Metadata/Items/Gems/SkillGemShadowExtraction")
        self.assertTrue(passives.skill_groups(RAW, "Leveling", 99)[3][0]["id"].endswith("SkillGemShadowAssault"))
        self.assertEqual(passives.skill_groups(RAW, "Nope", 12), [])

    def test_attribute_points_are_shared_out_in_proportion(self):
        got = passives.attribute_schedule(self.WEIGHTS, 8)
        self.assertEqual([a[0] for a in got], list("DIDSDIDI"))
        self.assertEqual(passives.attribute_schedule({}, 3), [])
        self.assertEqual(passives.attribute_schedule({"dexterity": 100, "strength": 0}, 2), ["Dexterity", "Dexterity"])

    def test_the_guides_own_choice_per_node_comes_first(self):
        chosen = passives.choices(RAW, "Leveling")
        steps = passives.plan(RAW, "Leveling")
        nodes = [s.add for s in steps if s.add is not None and TREE.by_hash(s.add).name == "Attribute"]
        self.assertEqual(set(chosen.values()) <= {"Strength", "Dexterity", "Intelligence"}, True)
        first = nodes[0]
        p = passives.progress(steps, set(), TREE, ["Intelligence"] * 40, chosen)
        named = {n.hash: n.name for n in p.pending}
        self.assertEqual(named[first], "Attribute: " + chosen[first])
        # A node the guide stored no choice for falls back to the share-out from its gems.
        partial = {k: v for k, v in chosen.items() if k != first}
        p = passives.progress(steps, set(), TREE, ["Intelligence"] * 40, partial)
        self.assertEqual({n.hash: n.name for n in p.pending}[first], "Attribute: Intelligence")

    def test_choice_numbers(self):
        raw = {"data": {"profiles": [{"name": "P", "passives": {"variants": [
            {"history": [1, 2, 3], "attributes": {"1": 0, "2": 1, "3": 2, "9": 7}}]}}]}}
        self.assertEqual(passives.choices(raw, "P"), {1: "Strength", 2: "Dexterity", 3: "Intelligence"})

    def test_pending_attribute_nodes_are_named(self):
        steps = passives.plan(RAW, "Leveling")
        schedule = passives.attribute_schedule(self.WEIGHTS, 40)
        nodes = [TREE.by_hash(s.add) for s in steps if s.add is not None and TREE.by_hash(s.add).name == "Attribute"]
        self.assertGreater(len(nodes), 3)
        fresh = passives.progress(steps, set(), TREE, schedule)
        named = [n.name for n in fresh.pending if n.name.startswith("Attribute")]
        self.assertEqual(named[:3], ["Attribute: Dexterity", "Attribute: Intelligence", "Attribute: Dexterity"])
        # With two attribute nodes already taken, the next one is the third in the share-out.
        later = passives.progress(steps, {nodes[0].hash, nodes[1].hash}, TREE, schedule)
        self.assertEqual([n.name for n in later.pending if n.name.startswith("Attribute")][0], "Attribute: Dexterity")
        self.assertEqual([n.name for n in later.pending if n.name.startswith("Attribute")][1], "Attribute: Strength")


class PlanTest(unittest.TestCase):
    def test_plan_is_the_guides_order_for_one_profile(self):
        steps = passives.plan(RAW, "Leveling")
        self.assertEqual(len(steps), 110)
        self.assertEqual(steps[0], Step(10364))
        end = passives.plan(RAW, "Endgame")
        self.assertEqual(end[97], Step(12398, weapon_set=1))
        self.assertEqual(passives.plan(RAW, "No Such Profile"), [])

    def test_removals_are_steps_too(self):
        raw = {"data": {"profiles": [{"name": "P", "passives": {"variants": [
            {"history": [1, 2, {"remove": [1]}, 3]}]}}]}}
        self.assertEqual(passives.plan(raw, "P"), [Step(1), Step(2), Step(None, (1,)), Step(3)])


class ProgressTest(unittest.TestCase):
    STEPS = passives.plan(RAW, "Leveling")

    def test_nothing_taken(self):
        p = passives.progress(self.STEPS, set(), TREE)
        self.assertEqual((p.done, p.total), (0, 110 - p.ascendancy_total))
        self.assertEqual([n.id for n in p.next], ["attack_speed25", "attack_speed27", "attack_damage1"])
        self.assertEqual(p.toward.name, "Flow Like Water")

    def test_path_runs_to_the_next_notable(self):
        p = passives.progress(self.STEPS, have("attack_speed25"), TREE)
        self.assertEqual([n.id for n in p.path], ["attack_speed27", "attack_damage1", "attack_damage3", "shadow_monk_notable1"])

    def test_ascendancy_nodes_are_a_separate_track(self):
        mine = have("attack_speed25", "attack_speed27", "attack_damage1", "attack_damage3")
        p = passives.progress(self.STEPS, mine, TREE)
        # The guide lists ascendancy nodes next; they are not what a passive point buys.
        self.assertEqual(p.next[0].name, "Flow Like Water")
        self.assertIsNone(p.toward)
        self.assertEqual(p.ascendancy_next.name, "Reduced Enemy Detection Range")
        self.assertEqual(p.done, 4)

    def test_nodes_taken_out_of_order_are_skipped_over(self):
        mine = have("attack_speed27", "attack_damage1")
        self.assertEqual([n.id for n in passives.progress(self.STEPS, mine, TREE).next][:2],
                         ["attack_speed25", "attack_damage3"])

    def test_nodes_the_guide_never_takes_are_listed(self):
        p = passives.progress(self.STEPS, have("attack_speed25", "armour_and_evasion5"), TREE)
        self.assertEqual([n.id for n in p.off_guide], ["armour_and_evasion5"])
        self.assertEqual(p.done, 1)

    def test_a_node_the_guide_later_refunds(self):
        steps = [Step(10364), Step(42857), Step(None, (10364,)), Step(7576)]
        fresh = passives.progress(steps, set(), TREE)
        self.assertEqual([n.hash for n in fresh.next], [10364, 42857, 7576])
        self.assertEqual(fresh.total, 2)
        # Having gone past the refund without ever taking the node, it is no longer asked for.
        past = passives.progress(steps, {42857, 7576}, TREE)
        self.assertEqual((past.next, past.done, past.refund), ([], 2, []))
        # Still holding it once the guide has moved on: refund it.
        late = passives.progress(steps, {10364, 42857, 7576}, TREE)
        self.assertEqual([n.hash for n in late.refund], [10364])

    def test_repeated_names_are_counted_not_repeated(self):
        p = passives.progress(self.STEPS, set(), TREE)
        self.assertEqual(passives.names(p.next), ["Attack Damage x3"])
        mixed = [TREE.by_hash(10364), TREE.by_hash(49220), TREE.by_hash(42857)]
        self.assertEqual(passives.names(mixed), ["Attack Damage", "Flow Like Water", "Attack Damage"])

    def test_lines(self):
        p = passives.progress(self.STEPS, set(), TREE)
        self.assertEqual(passives.line(p), f"Passives 0/{p.total} - next: Attack Damage (toward Flow Like Water)")
        done = passives.progress([Step(10364)], {10364}, TREE)
        self.assertEqual(passives.line(done), "Passives 1/1 - the guide's tree is complete")
        off = passives.progress(self.STEPS, have("armour_and_evasion5"), TREE)
        self.assertEqual(passives.line(off, TREE.by_id("armour_and_evasion5")),
                         "Not in the guide's tree: Armour and Evasion - next: Attack Damage (toward Flow Like Water)")


class LogTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = Path(self.dir.name) / "Client.txt"

    def tearDown(self):
        self.dir.cleanup()

    def test_passive_lines(self):
        self.assertEqual(parse_passive(GOT.format("attack14")), (True, "attack14"))
        self.assertEqual(parse_passive(GONE.format("dexterity11")), (False, "dexterity11"))
        self.assertIsNone(parse_passive(LVL.format("a", "Monk", 2)))
        chat = "2026/12/20 06:21:32 1 ab [INFO Client 324] #someone: Successfully allocated passive skill id: x, name: X\n"
        self.assertIsNone(parse_passive(chat))

    def test_history_goes_to_whoever_levelled_last(self):
        self.log.write_text(
            GOT.format("early") + LVL.format("mine", "Monk", 2) + GOT.format("a") + GOT.format("b")
            + LVL.format("friend", "Witch", 9) + JOIN.format("friend") + GOT.format("c") + GONE.format("a")
            + LVL.format("alt", "Shadow", 2) + GOT.format("z"))
        self.assertEqual(passives_by_character(self.log), {"mine": {"b", "c"}, "alt": {"z"}})

    def test_tail_reports_new_passive_changes(self):
        self.log.write_text("")
        tail = LogTail(self.log)
        with self.log.open("a") as f:
            f.write(GOT.format("a") + GONE.format("b"))
        tail.poll()
        self.assertEqual(tail.passives, [(True, "a"), (False, "b")])
        tail.poll()
        self.assertEqual(tail.passives, [])
