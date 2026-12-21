import unittest

from gear_advisor import layout
from gear_advisor.layout import panel_spot, zone

GAME = (0, 0, 5120, 2160)      # the player's ultrawide
SIDE = 2160 * 370 // 600       # the inventory panel is 370 px wide at 600 px of height


class ZoneTest(unittest.TestCase):
    def test_worn_slots_are_the_upper_part_of_the_right_panel(self):
        self.assertEqual(zone(5120 - SIDE + 100, 600, GAME), "worn-left")
        self.assertEqual(zone(5120 - 100, 600, GAME), "worn-right")

    def test_backpack_is_the_lower_part(self):
        self.assertEqual(zone(5120 - SIDE // 2, int(2160 * 0.65), GAME), "bag")

    def test_stash_or_vendor_on_the_left_counts_as_not_worn(self):
        self.assertEqual(zone(300, 1000, GAME), "bag")

    def test_the_world_and_the_seam_between_areas_are_unknown(self):
        self.assertIsNone(zone(2560, 1000, GAME))
        self.assertIsNone(zone(5120 - SIDE // 2, int(2160 * 0.52), GAME))
        self.assertIsNone(zone(9000, 100, GAME))

    def test_window_offset_and_size_are_respected(self):
        game = (1920, 100, 1920, 1080)
        side = 1080 * 370 // 600
        self.assertEqual(zone(1920 + 1920 - side + 20, 100 + 300, game), "worn-left")
        self.assertEqual(zone(1920 + 1920 - 20, 100 + 300, game), "worn-right")
        self.assertIsNone(zone(100, 300, game))

    def test_no_window_known(self):
        self.assertIsNone(zone(10, 10, None))


class PanelSpotTest(unittest.TestCase):
    def test_right_panel_items_put_the_panel_left_of_the_games_tooltips(self):
        x, y = panel_spot(5000, 900, GAME, (880, 600), (24, 0))
        self.assertLess(x + 880, 5120 - SIDE - 2160 * 0.8)
        self.assertGreaterEqual(x, 0)
        self.assertTrue(0 <= y <= 2160 - 600)

    def test_left_panel_items_put_it_right_of_them(self):
        x, _ = panel_spot(300, 900, GAME, (880, 600), (24, 0))
        self.assertGreater(x, SIDE + 2160 * 0.8)
        self.assertLessEqual(x + 880, 5120)

    def test_narrow_screen_keeps_it_on_screen(self):
        x, y = panel_spot(1900, 500, (0, 0, 1920, 1080), (440, 300), (24, 0))
        self.assertTrue(0 <= x <= 1920 - 440 and 0 <= y <= 1080 - 300)

    def test_elsewhere_it_sits_beside_the_cursor(self):
        self.assertEqual(panel_spot(2560, 1000, GAME, (880, 600), (24, 0)), (2584, 1000))


if __name__ == "__main__":
    unittest.main()


class MenuSpotTest(unittest.TestCase):
    def test_menu_opens_at_the_left_edge_of_the_screen_half_way_down(self):
        self.assertEqual(layout.menu_spot((0, 0, 5120, 2160), (600, 800), 2.0), (40, 680))
        # A second monitor: still that monitor's left edge.
        self.assertEqual(layout.menu_spot((1920, 100, 1920, 1080), (400, 300), 1.0), (1940, 490))

    def test_a_menu_taller_than_the_screen_starts_at_the_top(self):
        self.assertEqual(layout.menu_spot((0, 0, 1920, 1080), (400, 1400), 1.0), (20, 0))
