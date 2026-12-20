import unittest

from gear_advisor.placement import place

SCREEN = (0, 0, 5120, 2160)


class PlaceTest(unittest.TestCase):
    def test_right_of_cursor(self):
        self.assertEqual(place((100, 100), (400, 300), SCREEN, (24, 0)), (124, 100))

    def test_flips_at_right_edge(self):
        self.assertEqual(place((5000, 100), (400, 300), SCREEN, (24, 0)), (4576, 100))

    def test_clamps_bottom(self):
        self.assertEqual(place((100, 2100), (400, 300), SCREEN, (24, 0))[1], 1860)

    def test_clamps_top(self):
        self.assertEqual(place((100, 10), (400, 300), SCREEN, (24, -50))[1], 0)

    def test_screen_with_origin(self):
        self.assertEqual(place((2000, 100), (400, 300), (1920, 0, 1920, 1080), (24, 0)), (2024, 100))
        self.assertEqual(place((3800, 100), (400, 300), (1920, 0, 1920, 1080), (24, 0)), (3376, 100))

    def test_never_left_of_screen(self):
        self.assertEqual(place((300, 100), (400, 300), (0, 0, 600, 1080), (24, 0))[0], 0)


if __name__ == "__main__":
    unittest.main()
