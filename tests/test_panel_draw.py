import unittest

import cairo

from gear_advisor.advisor import PanelModel, PanelRow
from gear_advisor.panel_draw import WIDTH, measure, render

FULL = PanelModel(
    "verdict", "UPGRADE +18% vs equipped (partial)", "Level 10+ - from level 10",
    rows=[PanelRow(1, "Physical DPS", "42.0", "31.5", "^"), PanelRow(4, "# to Level of all Melee Skills", "0", "0", "="),
          PanelRow(5, "Crit chance", "15.0%", "17.0%", "v"), PanelRow(6, "mystery (no rule)", "?", "?", "?")],
    extra=["as worn today: -6%, sockets 1 vs 2", "(unranked) +12 to maximum Mana"],
    base=["Simple Dagger (10) beats your Crone Knife (5)"],
    craft=["Good damage prefix: Regal Orb it (or an Essence such as Lesser Essence of Abrasion)."],
    note="Any added damage is good, but physical is best!", alt="Off hand: WORSE -12%")
BARE = PanelModel("no_item", "No item under the cursor")


def ink(surface):
    return sum(1 for b in bytes(surface.get_data())[3::4] if b)


class PanelDrawTest(unittest.TestCase):
    def test_measure_grows_with_content(self):
        self.assertGreater(measure(FULL, 1.0)[1], measure(BARE, 1.0)[1] * 3)
        self.assertEqual(measure(FULL, 1.0)[0], WIDTH)

    def test_scale(self):
        w1, h1 = measure(FULL, 1.0)
        w2, h2 = measure(FULL, 2.0)
        self.assertEqual(w2, 2 * w1)
        self.assertAlmostEqual(h2 / h1, 2.0, delta=0.15)

    def test_render_draws_within_measured_size(self):
        w, h = measure(FULL, 1.0)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        self.assertEqual(render(cairo.Context(surface), FULL, 1.0), h)
        self.assertGreater(ink(surface), w * h * 0.9)   # background fills the panel

    def test_text_with_markup_characters(self):
        model = PanelModel("verdict", "A & B <b>", note="5 < 6 & 7 > 2", extra=["<i>x</i>"],
                           rows=[PanelRow(1, "a<b", "1&2", "", "")])
        w, h = measure(model, 1.0)
        self.assertGreater(h, 0)

    def test_long_note_wraps_instead_of_widening(self):
        short = PanelModel("verdict", "X", note="short")
        long = PanelModel("verdict", "X", note="word " * 80)
        self.assertEqual(measure(long, 1.0)[0], WIDTH)
        self.assertGreater(measure(long, 1.0)[1], measure(short, 1.0)[1] * 2)

    def test_every_state_renders(self):
        for state, head in [("no_item", "No item under the cursor"), ("no_slot", "Not a slot this build uses"),
                            ("no_level", "Level unknown - set level in config"), ("saved", "Saved as Ring 2"),
                            ("no_equipped", "No equipped Main hand recorded")]:
            self.assertGreater(measure(PanelModel(state, head), 1.0)[1], 20)


if __name__ == "__main__":
    unittest.main()
