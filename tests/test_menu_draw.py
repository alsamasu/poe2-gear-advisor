import tempfile
import unittest
from pathlib import Path

from gear_advisor import menu_draw
from gear_advisor.session import MenuModel, MenuRow, MenuSection

MODEL = MenuModel("Gear Advisor", [
    MenuSection("Character", [MenuRow("Automatic - whoever levelled last", ("character", None), True),
                              MenuRow("noodle - Monk 14", ("character", "noodle"))]),
    MenuSection("Worn gear on record", [MenuRow("Belt: not seen yet")]),
    MenuSection("", [MenuRow("Close", ("close",))]),
])


class MenuDrawTest(unittest.TestCase):
    def test_hits_cover_only_the_rows_that_do_something(self):
        width, height = menu_draw.measure(MODEL, 1.0)
        hits = menu_draw.hits(MODEL, 1.0)
        self.assertEqual([h[4] for h in hits], [("character", None), ("character", "noodle"), ("close",)])
        for x, y, w, h, _ in hits:
            self.assertTrue(0 <= x and x + w <= width and 0 <= y and y + h <= height)
        self.assertTrue(all(a[1] + a[3] <= b[1] for a, b in zip(hits, hits[1:])))

    def test_action_at_a_point(self):
        x, y, w, h, action = menu_draw.hits(MODEL, 2.0)[1]
        self.assertEqual(menu_draw.action_at(MODEL, 2.0, x + w / 2, y + h / 2), ("character", "noodle"))
        self.assertIsNone(menu_draw.action_at(MODEL, 2.0, x + w / 2, 2))

    def test_scales_and_renders(self):
        small, big = menu_draw.measure(MODEL, 1.0), menu_draw.measure(MODEL, 2.0)
        self.assertEqual(big[0], small[0] * 2)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "menu.png"
            menu_draw.render_png(MODEL, str(path), 2.0)
            self.assertGreater(path.stat().st_size, 2000)


if __name__ == "__main__":
    unittest.main()
