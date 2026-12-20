import tempfile
import unittest
from pathlib import Path

from gear_advisor.character import Character, LogTail, latest, names, parse_line

LVL = "2026/12/20 04:00:46 123456 abcd1234 [INFO Client 324] : {} ({}) is now level {}\n"
NOISE = '2026/12/20 04:10:27 1 a [DEBUG Client 324] Generating level 15 area "G1_town" with seed 1\n'


class CharacterTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = Path(self.dir.name) / "Client.txt"

    def tearDown(self):
        self.dir.cleanup()

    def test_parse_line(self):
        self.assertEqual(parse_line(LVL.format("mcrphase", "Shadow", 10)), Character("mcrphase", "Shadow", 10))
        self.assertIsNone(parse_line(NOISE))

    def test_parse_line_ignores_chat_imitations(self):
        self.assertIsNone(parse_line("2026/12/20 04:00:46 1 a [INFO Client 324] #someone: x (Shadow) is now level 99 lol\n"))

    def test_parse_line_ignores_chat_that_embeds_the_system_marker(self):
        spoof = ("2026/12/20 04:00:46 1 a [INFO Client 324] #someone: lol [INFO Client 324] : "
                 "mcrphase (Shadow) is now level 99\n")
        self.assertIsNone(parse_line(spoof))
        self.assertIsNone(parse_line("[INFO Client 324] : mcrphase (Shadow) is now level 99\n"))

    def test_latest_picks_last(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 10) + NOISE * 5000 + LVL.format("other", "Monk", 3) + NOISE * 5000)
        self.assertEqual(latest(self.log), Character("other", "Monk", 3))

    def test_latest_for_a_named_character_skips_others(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 10) + LVL.format("friend", "Monk", 30))
        self.assertEqual(latest(self.log, "mcrphase"), Character("mcrphase", "Shadow", 10))
        self.assertIsNone(latest(self.log, "nobody"))

    def test_tail_for_a_named_character_skips_others(self):
        self.log.write_text("")
        tail = LogTail(self.log, "mcrphase")
        with self.log.open("a") as f:
            f.write(LVL.format("friend", "Monk", 31))
        self.assertIsNone(tail.poll())
        with self.log.open("a") as f:
            f.write(LVL.format("mcrphase", "Shadow", 11) + LVL.format("friend", "Monk", 32))
        self.assertEqual(tail.poll(), Character("mcrphase", "Shadow", 11))

    def test_names_lists_everyone_seen_most_recent_first(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 10) + LVL.format("friend", "Monk", 30)
                            + LVL.format("mcrphase", "Shadow", 11))
        self.assertEqual(names(self.log), ["mcrphase", "friend"])

    def test_latest_none(self):
        self.log.write_text(NOISE)
        self.assertIsNone(latest(self.log))
        self.assertIsNone(latest(Path(self.dir.name) / "missing.txt"))

    def test_tail_reports_only_new_lines(self):
        self.log.write_text(LVL.format("mcrphase", "Shadow", 10))
        tail = LogTail(self.log)
        self.assertIsNone(tail.poll())
        with self.log.open("a") as f:
            f.write(NOISE + LVL.format("mcrphase", "Shadow", 11))
        self.assertEqual(tail.poll(), Character("mcrphase", "Shadow", 11))
        self.assertIsNone(tail.poll())

    def test_tail_waits_for_a_complete_line(self):
        self.log.write_text("")
        tail = LogTail(self.log)
        line = LVL.format("mcrphase", "Shadow", 12)
        with self.log.open("a") as f:
            f.write(line[:40])
        self.assertIsNone(tail.poll())
        with self.log.open("a") as f:
            f.write(line[40:])
        self.assertEqual(tail.poll().level, 12)

    def test_tail_survives_truncate(self):
        self.log.write_text(NOISE * 50)
        tail = LogTail(self.log)
        self.log.write_text(LVL.format("mcrphase", "Shadow", 11))
        self.assertEqual(tail.poll().level, 11)

    def test_tail_survives_missing_file(self):
        tail = LogTail(self.log)
        self.assertIsNone(tail.poll())
        self.log.write_text(LVL.format("mcrphase", "Shadow", 2))
        self.assertEqual(tail.poll().level, 2)


if __name__ == "__main__":
    unittest.main()
