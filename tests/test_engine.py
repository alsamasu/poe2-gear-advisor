import sys
import unittest
from pathlib import Path

from gear_advisor import engine

FAKE = Path(__file__).parent / "fixtures" / "engine" / "fake_worker.py"


def fake(mode="ok", timeout=5.0):
    return engine.Engine([sys.executable, str(FAKE), mode], timeout=timeout)


class JudgeTest(unittest.TestCase):
    def judge(self, dps, ehp, base_dps=100.0):
        return engine.judge({"CombinedDPS": base_dps, "TotalEHP": 1000.0},
                            {"CombinedDPS": dps, "TotalEHP": ehp}, 5)

    def test_more_damage_and_no_less_toughness_is_an_upgrade(self):
        o = self.judge(120, 990)
        self.assertEqual((o.kind, round(o.damage), round(o.toughness)), ("UPGRADE", 20, -1))

    def test_more_toughness_alone_is_an_upgrade(self):
        self.assertEqual(self.judge(100, 1200).kind, "UPGRADE")

    def test_less_of_one_and_no_more_of_the_other_is_worse(self):
        self.assertEqual(self.judge(80, 1010).kind, "WORSE")
        self.assertEqual(self.judge(100, 800).kind, "WORSE")

    def test_small_changes_both_ways_are_a_sidegrade(self):
        self.assertEqual(self.judge(103, 960).kind, "SIDEGRADE")

    def test_opposite_large_changes_are_mixed(self):
        self.assertEqual(self.judge(120, 800).kind, "MIXED")

    def test_damage_is_left_out_when_the_character_deals_none(self):
        o = self.judge(0, 1200, base_dps=0)
        self.assertEqual((o.kind, o.damage), ("UPGRADE", None))

    def test_damage_from_nothing_is_an_upgrade(self):
        o = self.judge(50, 1000, base_dps=0)
        self.assertEqual((o.kind, o.damage), ("UPGRADE", None))

    def test_headline_names_both_numbers(self):
        self.assertEqual(engine.headline(self.judge(120, 990)), "UPGRADE: damage +20%, toughness -1%")
        self.assertEqual(engine.headline(self.judge(0, 1200, base_dps=0)), "UPGRADE: toughness +20%")

    def test_ranking_prefers_upgrades_then_mixed(self):
        best = max([self.judge(80, 1000), self.judge(120, 800), self.judge(110, 1000)], key=engine.rank)
        self.assertEqual(best.kind, "UPGRADE")


class WorkerTest(unittest.TestCase):
    PAYLOAD = {"class": "Monk", "level": 18, "nodes": [1, 2], "attributes": {}, "items": {},
               "skills": [], "main": None}

    def started(self, mode="ok", **kw):
        e = fake(mode, **kw)
        self.addCleanup(e.close)
        e.start()
        return e

    def test_compares_an_item_against_the_loaded_character(self):
        e = self.started()
        self.assertTrue(e.ready)
        self.assertFalse(e.holds(self.PAYLOAD))
        self.assertTrue(e.load(self.PAYLOAD))
        self.assertTrue(e.holds(dict(self.PAYLOAD)))
        self.assertFalse(e.holds(dict(self.PAYLOAD, level=19)))
        self.assertEqual(e.compare("Body Armour", "dps=120 ehp=900"),
                         ({"CombinedDPS": 100.0, "TotalEHP": 1000.0}, {"CombinedDPS": 120.0, "TotalEHP": 900.0}))
        self.assertEqual((e.skill, e.loads), ("Fake Skill", 1))

    def test_no_comparison_before_a_character_is_loaded(self):
        self.assertIsNone(self.started().compare("Body Armour", "dps=1"))

    def test_an_item_the_engine_cannot_read_gives_nothing(self):
        e = self.started()
        e.load(self.PAYLOAD)
        self.assertIsNone(e.compare("Body Armour", "Broken"))
        self.assertTrue(e.ready)

    def test_an_engine_that_fails_to_start_is_not_ready(self):
        e = self.started("dead")
        self.assertFalse(e.ready)
        self.assertFalse(e.load(self.PAYLOAD))
        self.assertIsNone(e.compare("Body Armour", "dps=1"))

    def test_an_engine_that_stops_answering_is_given_up_on(self):
        e = self.started("hang", timeout=0.3)
        e.load(self.PAYLOAD)
        self.assertIsNone(e.compare("Body Armour", "dps=1"))
        self.assertFalse(e.ready)

    def test_nothing_before_start(self):
        e = fake()
        self.assertFalse(e.load(self.PAYLOAD))
        self.assertIsNone(e.compare("Body Armour", "dps=1"))


class InstallTest(unittest.TestCase):
    def test_only_engine_files_are_kept_from_the_download(self):
        keep = engine.wanted
        self.assertEqual(keep("PathOfBuilding-PoE2-0.27.0/src/Modules/Calcs.lua"), "src/Modules/Calcs.lua")
        self.assertEqual(keep("PathOfBuilding-PoE2-0.27.0/src/HeadlessWrapper.lua"), "src/HeadlessWrapper.lua")
        self.assertEqual(keep("PathOfBuilding-PoE2-0.27.0/src/TreeData/1_0/tree.lua"), "src/TreeData/1_0/tree.lua")
        self.assertEqual(keep("PathOfBuilding-PoE2-0.27.0/runtime/lua/dkjson.lua"), "lua/dkjson.lua")
        self.assertEqual(keep("PathOfBuilding-PoE2-0.27.0/runtime/lua/sha1/init.lua"), "lua/sha1/init.lua")
        for unwanted in ("src/TreeData/1_0/skills.png", "runtime/lua51.dll", "runtime-win32.zip",
                         "src/Export/Scripts/x.lua", "spec/System/a_spec.lua", "README.md",
                         "src/../../escape.lua", "/etc/passwd"):
            self.assertIsNone(keep("PathOfBuilding-PoE2-0.27.0/" + unwanted), unwanted)

    def test_bring_up_installs_only_when_needed_and_survives_failure(self):
        import tempfile
        calls, said = [], []
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "engine"

            def install(directory):
                calls.append("install")
                directory.mkdir()
                (directory / "engine.json").write_text(
                    '{"pob": "%s", "luajit": "%s"}' % (engine.POB_COMMIT, engine.LUAJIT_COMMIT))

            e = engine.bring_up(d, said.append, install=install, open_=lambda _: fake())
            self.addCleanup(e.close)
            self.assertTrue(e.ready)
            e2 = engine.bring_up(d, said.append, install=install, open_=lambda _: fake())
            self.addCleanup(e2.close)
            self.assertEqual(calls, ["install"])
            self.assertIsNone(engine.bring_up(d, said.append, install=install, open_=lambda _: fake("dead")))

            def broken(directory):
                raise OSError("no compiler")
            self.assertIsNone(engine.bring_up(Path(tmp) / "other", said.append, install=broken,
                                              open_=lambda _: fake()))
        self.assertTrue(any("no compiler" in line for line in said))

    def test_the_licence_travels_with_the_engine(self):
        self.assertEqual(engine.wanted("PathOfBuilding-PoE2-x/LICENSE.md"), "LICENSE-PathOfBuilding.md")

    def test_a_bundled_engine_is_used_before_a_downloaded_one(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data, program = Path(tmp) / "data", Path(tmp) / "program"
            self.assertEqual(engine.locate(data, program), data / "engine")
            (program / "engine").mkdir(parents=True)
            self.assertEqual(engine.locate(data, program), data / "engine")     # not complete
            (program / "engine" / "engine.json").write_text(
                '{"pob": "%s", "luajit": "%s"}' % (engine.POB_COMMIT, engine.LUAJIT_COMMIT))
            self.assertEqual(engine.locate(data, program), program / "engine")
            self.assertEqual(engine.locate(data, None), data / "engine")

    def test_the_interpreter_is_named_for_the_platform(self):
        self.assertEqual(engine.binaries("linux"), ["luajit"])
        self.assertEqual(engine.binaries("win32"), ["luajit.exe", "lua51.dll"])

    def test_downloads_are_pinned_to_exact_commits(self):
        import re
        for url in (engine.POB_URL, engine.LUAJIT_URL):
            self.assertRegex(url, r"^https://codeload\.github\.com/[\w./-]+/tar\.gz/[0-9a-f]{40}$")
        self.assertTrue(re.fullmatch(r"[0-9a-f]{40}", engine.POB_COMMIT))

    def test_slots_the_engine_models(self):
        self.assertEqual(engine.SLOTS["BodyArmour"], "Body Armour")
        self.assertEqual(engine.SLOTS["Ring2"], "Ring 2")
        self.assertNotIn("Flask1", engine.SLOTS)




class SelfTestTest(unittest.TestCase):
    def test_reports_a_missing_engine_without_failing(self):
        import tempfile
        from unittest import mock

        from gear_advisor import cli
        with tempfile.TemporaryDirectory() as tmp, mock.patch("gear_advisor.config.data_dir", lambda: Path(tmp)):
            self.assertEqual(cli.engine_selftest(), (True, "engine: not installed"))

    def test_fails_when_an_installed_engine_will_not_start(self):
        import tempfile
        from unittest import mock

        from gear_advisor import cli
        with tempfile.TemporaryDirectory() as tmp, mock.patch("gear_advisor.config.data_dir", lambda: Path(tmp)):
            (Path(tmp) / "engine").mkdir()
            (Path(tmp) / "engine" / "engine.json").write_text(
                '{"pob": "%s", "luajit": "%s"}' % (engine.POB_COMMIT, engine.LUAJIT_COMMIT))
            good, line = cli.engine_selftest()
        self.assertFalse(good)
        self.assertIn("did not start", line)


if __name__ == "__main__":
    unittest.main()
