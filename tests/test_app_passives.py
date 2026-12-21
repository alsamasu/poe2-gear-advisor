"""The passive tree box is shown with the menu and never on its own."""
import unittest
from types import SimpleNamespace

from gear_advisor.app import App


class FakeNotice:
    def __init__(self):
        self.shown, self.hidden = [], 0

    def show_text(self, text, game, chart=None):
        self.shown.append((text, chart))

    def hide_panel(self):
        self.hidden += 1


class FakeMenu:
    is_open = False

    def open(self, model, x, y, status=""):
        self.is_open = True

    def close_menu(self):
        self.is_open = False


def make(passives=(), level_up=None):
    app = object.__new__(App)
    app.notice, app.menu, app._notice_timer = FakeNotice(), FakeMenu(), 0
    app.quit_row, app.exit_code = False, 0
    app.panel = SimpleNamespace(hide_panel=lambda: None)
    app.input = SimpleNamespace(game_focused=lambda: True, game_rect=lambda: (0, 0, 1920, 1080), pointer=lambda: (5, 5))
    app.events = []
    before = SimpleNamespace(name="me", level=15)
    app.session = SimpleNamespace(
        character=before, menu=lambda: "model", describe=lambda: "me",
        levelled=lambda who: None, gamble_tips=lambda since=None: [],
        passive_event=lambda taken, node: app.events.append((taken, node)) or "Passives 2/9 - next: X",
        passive_progress=lambda: SimpleNamespace(next=[1]),
        passive_chart=lambda: ("tree", {1}, ["path"]), passive_line=lambda: "Passives 2/9 - next: X")
    app.reminder = SimpleNamespace(levelled=lambda level, tips: None, entered=lambda areas, tips: None)
    app.tail = SimpleNamespace(poll=lambda: level_up, passives=list(passives), areas=[])
    return app


class PassiveBoxTest(unittest.TestCase):
    def test_taking_a_passive_is_recorded_but_opens_nothing(self):
        app = make(passives=[(True, "attack14")])
        app.poll_log()
        self.assertEqual(app.events, [(True, "attack14")])
        self.assertEqual(app.notice.shown, [])

    def test_a_level_up_opens_nothing_for_passives(self):
        app = make(level_up=SimpleNamespace(name="me", level=16))
        app.poll_log()
        self.assertEqual(app.notice.shown, [])

    def test_the_menu_key_shows_the_passive_box_and_closing_hides_it(self):
        app = make()
        app.toggle_menu()
        self.assertEqual(app.notice.shown, [("Passives 2/9 - next: X", ("tree", {1}, ["path"]))])
        app.toggle_menu()
        self.assertEqual(app.notice.hidden, 1)

    def test_the_menu_close_row_hides_the_passive_box(self):
        app = make()
        app.toggle_menu()
        app.menu_action(("close",))
        self.assertEqual(app.notice.hidden, 1)


if __name__ == "__main__":
    unittest.main()


class QuitTest(unittest.TestCase):
    def test_where_nothing_else_can_stop_it_the_menu_has_a_quit_row(self):
        from gear_advisor.session import MenuModel, MenuRow, MenuSection
        app = make()
        opened = []
        app.session.menu = lambda: MenuModel("t", [MenuSection("", [MenuRow("Close", ("close",))])])
        app.menu.open = lambda model, x, y, status="": opened.append(model)
        app.quit_row = True
        app._open_menu()
        self.assertEqual(opened[0].sections[-1].rows[-1], MenuRow("Quit Gear Advisor", ("quit",)))
        app.quit_row = False
        app._open_menu()
        self.assertEqual(len(opened[1].sections[-1].rows), 1)

    def test_quit_ends_the_program_with_the_code_that_stops_the_waiter(self):
        from gear_advisor import winmain
        app = make()
        stopped = []
        app._stop = lambda: stopped.append(True)
        app.exit_code = 0
        app.menu_action(("quit",))
        self.assertEqual((app.exit_code, stopped), (winmain.QUIT, [True]))
