import unittest

from gear_advisor.ui_input import parse_key


class ParseKeyTest(unittest.TestCase):
    def test_plain_key(self):
        self.assertEqual(parse_key("grave"), ([], "grave"))

    def test_modifiers(self):
        self.assertEqual(parse_key("Control+grave"), (["Control"], "grave"))
        self.assertEqual(parse_key("Control+Alt+c"), (["Control", "Alt"], "c"))
        self.assertEqual(parse_key(" control + SHIFT + F4 "), (["Control", "Shift"], "F4"))

    def test_unknown_modifier(self):
        with self.assertRaisesRegex(ValueError, "Hyper"):
            parse_key("Hyper+grave")

    def test_unknown_key(self):
        with self.assertRaisesRegex(ValueError, "notakey"):
            parse_key("Control+notakey")

    def test_empty(self):
        with self.assertRaises(ValueError):
            parse_key("")


if __name__ == "__main__":
    unittest.main()
