"""The running program: hotkeys in, panel and menu out."""
import signal
import sys
import threading
import time
import traceback

from . import cli, config, engine, gamble, gamedata, layout
from .advisor import PanelModel
from .character import LogTail
from .session import MenuRow, Session
from .ui_panel import GLib, Gtk, Menu, Notice, Panel
from .winmain import QUIT

if sys.platform == "win32":
    from .ui_input_win import Input
else:
    from .ui_input import Input

_MARK_SHOWN_MS = 2000
_NOTICE_SHOWN_MS = 5000
_CLIPBOARD_SHOWN_MS = 6000
_GAMBLE_SHOWN_MS = 10000
_LOG_POLL_S = 2
_GAME_POLL_S = 3
_GONE_CHECKS = 2      # the game window missing this many checks in a row: it has closed
_NEVER_CHECKS = 60    # no game window at all for three minutes after being started


class App:
    def __init__(self, cfg: config.Config, with_game: bool = False):
        self.cfg = cfg
        # Windows has no service manager stopping the tool, so its menu offers to.
        self.quit_row = sys.platform == "win32"
        self.exit_code = 0
        self._with_game = with_game
        self._game_seen = False
        self._game_missing = 0
        if not all((cli.gamedata_dir() / name).is_file() for name in gamedata.FILES):
            print("poe2-gear-advisor: downloading game data", file=sys.stderr, flush=True)
            gamedata.update_data(cli.gamedata_dir())
        log = cli.log_path(cfg)
        self.session = Session(cfg, gamedata.GameData.load(cli.gamedata_dir()), cli.builds_dir(),
                               config.data_dir(), log, menu_key=cfg.menu_key)
        self.panel = Panel(cfg.panel_offset)
        self.menu = Menu(self.menu_action)
        self.notice = Notice()
        self.reminder = gamble.Reminder()
        self._notice_timer = 0
        self.tail = LogTail(log, None, self.session.others)
        self.input = Input(cfg, self.evaluate_down, self.evaluate_up, self.mark,
                           self.clipboard_item, self.toggle_menu,
                           copy_choice=self.session.copy_choice(cfg.evaluate_key),
                           on_copy_choice=self._copy_settled)
        self._hide_timer = 0
        self._last_item: str | None = None
        self._busy = False
        self._engine: engine.Engine | None = None
        if cfg.engine and sys.platform != "win32":
            # Fetching and starting the engine takes from seconds to minutes; verdicts
            # come from the guide rows until it is attached.
            threading.Thread(target=self._bring_up_engine, daemon=True).start()

    def _bring_up_engine(self) -> None:
        def say(line: str) -> None:
            print(f"poe2-gear-advisor: {line}", file=sys.stderr, flush=True)
        running = engine.bring_up(config.data_dir() / "engine", say)
        if running is not None:
            self._engine = running
            GLib.idle_add(self._attach_engine, running)

    def _attach_engine(self, running: engine.Engine) -> bool:
        self.session.attach_engine(running)
        return False

    def _copy_settled(self, name: str) -> None:
        print(f"poe2-gear-advisor: copy keystroke settled: {name}", file=sys.stderr, flush=True)
        self.session.set_copy_choice(self.cfg.evaluate_key, name)

    # ---------------------------------------------------------------- helpers
    def _capture(self, text: str | None) -> None:
        if not text:
            return
        directory = config.data_dir()
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "captures.log").open("a") as f:
            f.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n{text.rstrip()}\n")

    def _show(self, model: PanelModel, hide_after_ms: int = 0) -> None:
        if self._hide_timer:
            GLib.source_remove(self._hide_timer)
            self._hide_timer = 0
        x, y = self.input.pointer()
        game = self.input.game_rect()
        self.panel.show(model, x, y,
                        lambda size: layout.panel_spot(x, y, game, size, self.cfg.panel_offset))
        if hide_after_ms:
            self._hide_timer = GLib.timeout_add(hide_after_ms, self._timed_hide)

    def _timed_hide(self) -> bool:
        self._hide_timer = 0
        self.panel.hide_panel()
        return False

    def _guarded(self, work) -> PanelModel:
        """A failure while judging an item becomes a message in the panel, with the
        traceback on stderr for the journal."""
        try:
            return work()
        except Exception:
            traceback.print_exc()
            return PanelModel("no_item", "Internal error - see the log")

    def _announce(self, line: str) -> None:
        print(f"poe2-gear-advisor: {line}", file=sys.stderr, flush=True)
        if self.input.game_focused() and not self.menu.is_open:
            self._show(PanelModel("saved", "Gear Advisor", extra=[line, f"Menu: {self.cfg.menu_key}"]),
                       _NOTICE_SHOWN_MS)

    def _notify(self, line: str, chart: tuple | None = None) -> None:
        """A short line in the small box at the top of the game window; chart adds the
        small passive map under it."""
        print(f"poe2-gear-advisor: {line}", file=sys.stderr, flush=True)
        if not self.input.game_focused():
            return
        if self._notice_timer:
            GLib.source_remove(self._notice_timer)
        self.notice.show_text(line, self.input.game_rect(), chart)
        self._notice_timer = GLib.timeout_add(_GAMBLE_SHOWN_MS, self._notice_done)

    def _notice_done(self) -> bool:
        self._notice_timer = 0
        self.notice.hide_panel()
        return False

    # ----------------------------------------------------------------- events
    def evaluate_down(self) -> None:
        text = None

        def work():
            nonlocal text
            text = self.input.copy_item()
            self._capture(text)
            self._last_item = text or self._last_item
            where = layout.zone(*self.input.pointer(), self.input.game_rect())
            return self.session.evaluate(text, zone=where)
        model = self._guarded(work)
        # A watched key such as Shift is pressed all the time; stay out of the way unless
        # the game actually handed over an item.
        if self.input.passive and model.state == "no_item":
            return
        self._show(model)

    def evaluate_up(self) -> None:
        self.panel.hide_panel()

    def mark(self) -> None:
        def work():
            # With the clipboard trigger nothing is sent to the game: mark the item last copied.
            text = self._last_item if self.cfg.trigger == "clipboard" else self.input.copy_item()
            self._capture(text if self.cfg.trigger != "clipboard" else None)
            return self.session.mark(text)
        self._show(self._guarded(work), _MARK_SHOWN_MS)

    def clipboard_item(self, text: str) -> None:
        self._capture(text)
        self._last_item = text
        self._show(self._guarded(lambda: self.session.evaluate(text)), _CLIPBOARD_SHOWN_MS)

    # ------------------------------------------------------------------- menu
    def _open_menu(self, status: str = "") -> None:
        self.panel.hide_panel()
        model = self.session.menu()
        if self.quit_row:
            model.sections[-1].rows.append(MenuRow("Quit Gear Advisor", ("quit",)))
        self.menu.open(model, *self.input.pointer(), status=status)

    def toggle_menu(self) -> None:
        if self.menu.is_open:
            self._close_menu()
        else:
            print("poe2-gear-advisor: menu opened", file=sys.stderr, flush=True)
            self._open_menu(self.session.describe())
            self._show_passives()

    def menu_action(self, action: tuple) -> None:
        if action == ("close",):
            self._close_menu()
        elif action == ("quit",):
            self.exit_code = QUIT
            self._stop()
        elif action == ("import",):
            if not self._busy:
                self._busy = True
                link = self.input.clipboard_text()
                self._open_menu("Reading the guide...")
                threading.Thread(target=self._import, args=(link,), daemon=True).start()
        else:
            status = self._guarded_text(lambda: self.session.act(action))
            self._open_menu(status or "")

    def _guarded_text(self, work) -> str:
        try:
            return work() or ""
        except Exception:
            traceback.print_exc()
            return "Internal error - see the log"

    def _import(self, link: str | None) -> None:
        message = self._guarded_text(lambda: self.session.add_guide(link))
        GLib.idle_add(self._import_done, message)

    def _import_done(self, message: str) -> bool:
        self._busy = False
        if self.menu.is_open:
            self._open_menu(message)
        return False

    # -------------------------------------------------------------------- log
    def poll_log(self) -> bool:
        try:
            who = self.tail.poll()
        except OSError:
            who = None
        if who:
            before = self.session.character
            note = self.session.levelled(who)
            if note:
                self._announce(note)
            elif before is not None and who.name == before.name and who.level > before.level:
                line = self._guarded_text(lambda: self.reminder.levelled(
                    who.level, self.session.gamble_tips(since=before.level)))
                if line:
                    self._notify(line)
        for taken, node in self.tail.passives:
            # Recorded only: the passive box is shown with the menu, never on its own.
            self._guarded_text(lambda: self.session.passive_event(taken, node))
        line = self._guarded_text(lambda: self.reminder.entered(self.tail.areas, self.session.gamble_tips))
        if line:
            self._notify(line)
        return True

    def _chart(self) -> tuple | None:
        try:
            return self.session.passive_chart()
        except Exception:
            traceback.print_exc()
            return None

    def _show_passives(self) -> None:
        """The passive line and map, at the top of the game window while the menu is open."""
        line = self._guarded_text(self.session.passive_line)
        if not line or line.startswith("Internal error"):
            return
        if self._notice_timer:
            GLib.source_remove(self._notice_timer)
            self._notice_timer = 0
        self.notice.show_text(line, self.input.game_rect(), self._chart())

    def _close_menu(self) -> None:
        self.menu.close_menu()
        if not self._notice_timer:
            self.notice.hide_panel()

    def watch_game(self) -> bool:
        """Leave once the game has gone, or if it never appears."""
        if self.input.game_running():
            self._game_seen, self._game_missing = True, 0
            return True
        self._game_missing += 1
        if self._game_missing >= (_GONE_CHECKS if self._game_seen else _NEVER_CHECKS):
            print("poe2-gear-advisor: the game is not running, leaving", file=sys.stderr, flush=True)
            Gtk.main_quit()
            return False
        return True

    def run(self) -> int:
        self.input.start()
        GLib.timeout_add_seconds(_LOG_POLL_S, self.poll_log)
        if self._with_game:
            GLib.timeout_add_seconds(_GAME_POLL_S, self.watch_game)
        if sys.platform != "win32":
            for sig in (signal.SIGINT, signal.SIGTERM):
                GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._quit)
        print(f"poe2-gear-advisor running: {self.session.describe()}", file=sys.stderr, flush=True)
        Gtk.main()
        if self._engine is not None:
            self._engine.close()
        return self.exit_code

    @staticmethod
    def _stop() -> None:
        Gtk.main_quit()

    @staticmethod
    def _quit() -> bool:
        Gtk.main_quit()
        return False


def main(cfg: config.Config, with_game: bool = False) -> int:
    return App(cfg, with_game).run()
