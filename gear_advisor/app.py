"""The running program: hotkeys in, panel out."""
import signal
import sys
import time
import traceback

from . import cli, config
from .advisor import PanelModel
from .character import LogTail
from .ui_input import Input
from .ui_panel import GLib, Gtk, Panel

_MARK_SHOWN_MS = 2000
_CLIPBOARD_SHOWN_MS = 6000
_LOG_POLL_S = 2


class App:
    def __init__(self, cfg: config.Config):
        self.cfg = cfg
        self.advisor = cli.load_advisor(cfg)
        self.panel = Panel(cfg.panel_offset)
        self.tail = LogTail(cli.log_path(cfg), cfg.character)
        self.input = Input(cfg, self.evaluate_down, self.evaluate_up, self.mark, self.clipboard_item)
        self._hide_timer = 0
        self._last_item: str | None = None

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
        self.panel.show(model, *self.input.pointer())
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

    # ----------------------------------------------------------------- events
    def evaluate_down(self) -> None:
        def work():
            text = self.input.copy_item()
            self._capture(text)
            self._last_item = text or self._last_item
            return self.advisor.evaluate(text)
        self._show(self._guarded(work))

    def evaluate_up(self) -> None:
        self.panel.hide_panel()

    def mark(self) -> None:
        def work():
            # With the clipboard trigger nothing is sent to the game: mark the item last copied.
            text = self._last_item if self.cfg.trigger == "clipboard" else self.input.copy_item()
            self._capture(text if self.cfg.trigger != "clipboard" else None)
            return self.advisor.mark_equipped(text)
        self._show(self._guarded(work), _MARK_SHOWN_MS)

    def clipboard_item(self, text: str) -> None:
        self._capture(text)
        self._last_item = text
        self._show(self._guarded(lambda: self.advisor.evaluate(text)), _CLIPBOARD_SHOWN_MS)

    def poll_log(self) -> bool:
        try:
            character = self.tail.poll()
        except OSError:
            character = None
        if character and character != self.advisor.character:
            self.advisor.set_character(character)
        return True

    def run(self) -> int:
        self.input.start()
        GLib.timeout_add_seconds(_LOG_POLL_S, self.poll_log)
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._quit)
        who = self.advisor.character
        print(f"poe2-gear-advisor running: {who.name} level {who.level}" if who
              else "poe2-gear-advisor running: character unknown", file=sys.stderr, flush=True)
        Gtk.main()
        return 0

    @staticmethod
    def _quit() -> bool:
        Gtk.main_quit()
        return False


def main(cfg: config.Config) -> int:
    return App(cfg).run()
