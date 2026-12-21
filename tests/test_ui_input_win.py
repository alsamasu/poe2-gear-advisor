"""The Windows input layer, driven through a stand-in for the system calls."""
import unittest

from gear_advisor.config import Config
from gear_advisor.ui_input_win import Input, key_codes, game_dir_from_exe

SHIFT_L, CTRL_L, ALT_L, C, GRAVE = 0xA0, 0xA2, 0xA4, 0x43, 0xC0
ITEM = "Item Class: Daggers\nRarity: Normal\nGlass Shank\n"


class FakeApi:
    def __init__(self):
        self.down: set[int] = set()
        self.title = "Path of Exile 2"
        self.sent: list[list[tuple[int, bool]]] = []
        self.serial = 1
        self.clip: "FakeClipboard | None" = None
        self.answer: dict[tuple[int, ...], str] = {}

    def key_down(self, vk): return vk in self.down
    def other_down(self, ignore): return bool(self.down - set(ignore))
    def foreground_title(self): return self.title
    def foreground_rect(self): return (0, 0, 1920, 1080)
    def cursor(self): return (700, 400)
    def game_exists(self): return True
    def clipboard_serial(self): return self.serial

    def send_keys(self, keys):
        self.sent.append(list(keys))
        chord = tuple(sorted({vk for vk, down in keys if down} | (self.down & {CTRL_L, ALT_L})))
        if chord in self.answer:
            self.clip.text = self.answer[chord]
            self.serial += 1


class FakeClipboard:
    def __init__(self, api, text=None):
        self.api, self.text = api, text
        api.clip = self

    def wait_for_text(self): return self.text

    def set_text(self, text, _length):
        self.text = text
        self.api.serial += 1


def make(api=None, **cfg):
    api = api or FakeApi()
    events = []
    clip = FakeClipboard(api, "old text")
    inp = Input(Config(**cfg), lambda: events.append("down"), lambda: events.append("up"),
                lambda: events.append("mark"), lambda text: events.append(("item", text)),
                on_menu=lambda: events.append("menu"), on_copy_choice=lambda name: events.append(("learned", name)),
                api=api, clipboard=clip, scale=lambda: 1.0)
    return inp, api, clip, events


class KeyNamesTest(unittest.TestCase):
    def test_key_settings_become_windows_key_codes(self):
        self.assertEqual(key_codes("Control+c"), (C, [(CTRL_L, 0xA3)]))
        self.assertEqual(key_codes("Shift+grave"), (GRAVE, [(SHIFT_L, 0xA1)]))
        self.assertEqual(key_codes("Control+Alt+c")[1], [(CTRL_L, 0xA3), (ALT_L, 0xA5)])
        self.assertEqual(key_codes("F5")[0], 0x74)
        with self.assertRaises(ValueError):
            key_codes("Control+nosuchkey")

    def test_game_folder_is_where_the_running_game_is(self):
        from pathlib import PureWindowsPath
        self.assertEqual(game_dir_from_exe(r"D:\Games\Path of Exile 2\PathOfExileSteam.exe"),
                         PureWindowsPath(r"D:\Games\Path of Exile 2"))


class HoldTest(unittest.TestCase):
    def test_holding_shift_alone_in_the_game_fires_down_then_up(self):
        inp, api, _clip, events = make()
        api.down = {SHIFT_L}
        inp.tick(now=0.0)
        inp.tick(now=0.2)
        self.assertEqual(events, ["down"])
        api.down = set()
        inp.tick(now=0.3)
        self.assertEqual(events, ["down", "up"])

    def test_shift_with_another_key_or_outside_the_game_does_nothing(self):
        inp, api, _clip, events = make()
        api.down = {SHIFT_L, 0x41}
        inp.tick(now=0.0)
        inp.tick(now=0.5)
        api.down, api.title = {SHIFT_L}, "Notepad"
        inp.tick(now=1.0)
        inp.tick(now=1.5)
        self.assertEqual(events, [])

    def test_menu_and_mark_keys_fire_once_per_press(self):
        inp, api, _clip, events = make()
        api.down = {SHIFT_L, GRAVE}
        inp.tick(now=0.0)
        inp.tick(now=0.1)
        api.down = set()
        inp.tick(now=0.2)
        api.down = {CTRL_L, GRAVE}
        inp.tick(now=0.3)
        self.assertEqual(events, ["menu", "mark"])


class CopyTest(unittest.TestCase):
    def test_copy_sends_one_chord_leaves_shift_alone_and_restores_the_clipboard(self):
        inp, api, clip, events = make()
        api.down = {SHIFT_L}
        api.answer[(C, CTRL_L)] = ITEM
        self.assertEqual(inp.copy_item(), ITEM)
        self.assertEqual(api.sent, [[(CTRL_L, True), (C, True), (C, False), (CTRL_L, False)]])
        self.assertEqual(clip.text, "old text")
        self.assertIn(("learned", "Control+c"), events)
        self.assertNotIn(SHIFT_L, [vk for keys in api.sent for vk, _ in keys])

    def test_a_control_key_the_player_holds_is_not_pressed_again(self):
        inp, api, _clip, _events = make()
        api.down = {CTRL_L}
        api.answer[(C, CTRL_L)] = ITEM
        inp.copy_item()
        self.assertEqual(api.sent, [[(C, True), (C, False)]])

    def test_nothing_copied_returns_none_and_tries_the_other_chord_next(self):
        inp, api, _clip, _events = make()
        api.down = {SHIFT_L}
        self.assertIsNone(inp.copy_item())
        inp.copy_item()
        self.assertEqual([vk for vk, down in api.sent[1] if down], [CTRL_L, ALT_L, C])

    def test_an_item_the_player_copies_by_hand_is_handed_over(self):
        inp, api, clip, events = make()
        inp.tick(now=0.0)
        clip.text = ITEM
        api.serial += 1
        inp.tick(now=0.1)
        self.assertEqual(events, [("item", ITEM)])


class PlaceTest(unittest.TestCase):
    def test_positions_are_in_the_toolkit_units_on_a_scaled_screen(self):
        api = FakeApi()
        inp = Input(Config(), lambda: None, lambda: None, lambda: None, lambda t: None,
                    api=api, clipboard=FakeClipboard(api), scale=lambda: 2.0)
        self.assertEqual(inp.pointer(), (350, 200))
        self.assertEqual(inp.game_rect(), (0, 0, 960, 540))
        api.title = "Notepad"
        self.assertIsNone(inp.game_rect())


if __name__ == "__main__":
    unittest.main()
