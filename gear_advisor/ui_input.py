"""Global hotkeys, the copy keystroke, and the clipboard, on the X server the game runs on."""
import os
import time

os.environ.setdefault("GDK_BACKEND", "x11")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from Xlib import X, XK, display as xdisplay  # noqa: E402
from Xlib.ext import xtest  # noqa: E402

GAME_CLASS = "steam_app_2694490"
_MODIFIERS = {"control": ("Control", X.ControlMask, "Control_L", "Control_R"),
              "shift": ("Shift", X.ShiftMask, "Shift_L", "Shift_R"),
              "alt": ("Alt", X.Mod1Mask, "Alt_L", "Alt_R"),
              "super": ("Super", X.Mod4Mask, "Super_L", "Super_R")}
_LOCKS = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)   # CapsLock, NumLock
_COPY_WAIT = 0.25
_RELEASE_POLL_MS = 30


def parse_key(spec: str) -> tuple[list[str], str]:
    """'Control+grave' -> (['Control'], 'grave'). Raises ValueError for names X does not know."""
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty key setting")
    mods = []
    for name in parts[:-1]:
        if name.lower() not in _MODIFIERS:
            raise ValueError(f"unknown modifier {name!r} in {spec!r}")
        mods.append(_MODIFIERS[name.lower()][0])
    key = parts[-1]
    if XK.string_to_keysym(key) == 0:
        raise ValueError(f"unknown key {key!r} in {spec!r}")
    return mods, key


class Input:
    """Owns one X connection for grabs and synthetic keys, and the GTK clipboard."""

    def __init__(self, cfg, on_evaluate_down, on_evaluate_up, on_mark, on_clipboard_item,
                 on_menu=lambda: None):
        self.cfg = cfg
        self._on_down, self._on_up, self._on_mark = on_evaluate_down, on_evaluate_up, on_mark
        self._on_menu = on_menu
        self._on_clipboard_item = on_clipboard_item
        self._any_window = os.environ.get("GEAR_ADVISOR_ANY_WINDOW") == "1"
        self._d = xdisplay.Display()
        self._root = self._d.screen().root
        self._active_atom = self._d.intern_atom("_NET_ACTIVE_WINDOW")
        self._clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self._changed = False
        self._copying = False
        self._held = False
        self._mark_held = False
        self._grabbed = False
        self._evaluate = self._resolve(cfg.evaluate_key)
        self._mark = self._resolve(cfg.mark_key)
        self._menu = self._resolve(cfg.menu_key)
        self._menu_held = False
        self._copy = self._resolve(cfg.copy_key)
        self._clipboard.connect("owner-change", self._owner_changed)

    # ------------------------------------------------------------------ setup
    def _resolve(self, spec: str) -> tuple[int, int, list[tuple[int, int]]]:
        """(keycode, modifier mask, [(left, right) keycodes per modifier]) for a key setting."""
        mods, key = parse_key(spec)
        keycode = self._d.keysym_to_keycode(XK.string_to_keysym(key))
        if keycode == 0:
            raise ValueError(f"key {key!r} is not on this keyboard layout")
        mask, mod_codes = 0, []
        for name in mods:
            _, bit, left, right = _MODIFIERS[name.lower()]
            mask |= bit
            mod_codes.append((self._d.keysym_to_keycode(XK.string_to_keysym(left)),
                              self._d.keysym_to_keycode(XK.string_to_keysym(right))))
        return keycode, mask, mod_codes

    def start(self) -> None:
        self._root.change_attributes(event_mask=X.PropertyChangeMask)
        self._sync_grabs()
        GLib.io_add_watch(self._d.fileno(), GLib.IO_IN, self._on_x)
        self._drain()

    def _wanted_grabs(self) -> list[tuple[int, int]]:
        keys = [self._mark[:2], self._menu[:2]]
        if self.cfg.trigger == "hold":
            keys.append(self._evaluate[:2])
        return keys

    def _sync_grabs(self) -> None:
        """Hold the hotkeys only while the game has focus, so they type normally elsewhere."""
        want = self.game_focused()
        if want == self._grabbed:
            return
        for keycode, mask in self._wanted_grabs():
            for lock in _LOCKS:
                if want:
                    self._root.grab_key(keycode, mask | lock, False, X.GrabModeAsync, X.GrabModeAsync)
                else:
                    self._root.ungrab_key(keycode, mask | lock)
        self._grabbed = want
        self._d.flush()

    def game_focused(self) -> bool:
        if self._any_window:
            return True
        try:
            prop = self._root.get_full_property(self._active_atom, X.AnyPropertyType)
            if not prop or not prop.value or not prop.value[0]:
                return False
            window = self._d.create_resource_object("window", prop.value[0])
            cls = window.get_wm_class()
        except Exception:
            # The focused window can vanish between the two requests.
            return False
        return bool(cls) and any(GAME_CLASS in part for part in cls)

    # ----------------------------------------------------------------- events
    def _on_x(self, *_args) -> bool:
        self._drain()
        return True

    def _drain(self) -> None:
        while self._d.pending_events():
            event = self._d.next_event()
            if event.type == X.PropertyNotify and event.atom == self._active_atom:
                self._sync_grabs()
            elif event.type == X.KeyPress:
                self._key_pressed(event)

    def _key_pressed(self, event) -> None:
        # The passive grab has just become an active keyboard grab. Release it, or the
        # copy keystroke sent next would be delivered to this program instead of the game.
        self._d.ungrab_keyboard(X.CurrentTime)
        self._d.flush()
        if not self.game_focused():
            # Focus left the game and the notice has not been handled yet.
            self._sync_grabs()
            return
        mask = event.state & ~(X.LockMask | X.Mod2Mask) & 0xFF
        if (event.detail, mask) == self._mark[:2]:
            # Auto-repeat of a held key arrives as further presses; one press, one copy.
            if not self._copying and not self._mark_held:
                self._mark_held = True
                self._on_mark()
                GLib.timeout_add(_RELEASE_POLL_MS, self._watch_mark_release)
        elif (event.detail, mask) == self._menu[:2]:
            if not self._menu_held:
                self._menu_held = True
                self._on_menu()
                GLib.timeout_add(_RELEASE_POLL_MS, self._watch_menu_release)
        elif (event.detail, mask) == self._evaluate[:2] and not self._held:
            self._held = True
            self._on_down()
            GLib.timeout_add(_RELEASE_POLL_MS, self._watch_release)

    def _down(self, keycode: int, keymap=None) -> bool:
        keymap = keymap or self._d.query_keymap()
        return bool(keycode and keymap[keycode // 8] & (1 << (keycode % 8)))

    def _watch_release(self) -> bool:
        down = self._down(self._evaluate[0])
        # The query above can pull waiting events off the socket without waking the
        # event watch; handle them now.
        self._drain()
        if down:
            return True
        self._held = False
        self._on_up()
        return False

    def _watch_menu_release(self) -> bool:
        if self._down(self._menu[0]):
            return True
        self._menu_held = False
        return False

    def clipboard_text(self) -> str | None:
        return self._clipboard.wait_for_text()

    def _watch_mark_release(self) -> bool:
        if self._down(self._mark[0]):
            return True
        self._mark_held = False
        return False

    # -------------------------------------------------------------- clipboard
    def _owner_changed(self, *_args) -> None:
        self._changed = True
        if self._copying or self.cfg.trigger != "clipboard":
            return
        text = self._clipboard.wait_for_text()
        if text and text.lstrip().startswith("Item Class:") and self.game_focused():
            self._on_clipboard_item(text)

    def _tap(self, keycode: int, mod_codes: list[tuple[int, int]]) -> None:
        # A modifier the player is already holding is left alone: releasing it here
        # would let go of their key for them.
        keymap = self._d.query_keymap()
        ours = [left for left, right in mod_codes
                if not self._down(left, keymap) and not self._down(right, keymap)]
        for code in ours:
            xtest.fake_input(self._d, X.KeyPress, code)
        xtest.fake_input(self._d, X.KeyPress, keycode)
        xtest.fake_input(self._d, X.KeyRelease, keycode)
        for code in reversed(ours):
            xtest.fake_input(self._d, X.KeyRelease, code)
        self._d.flush()

    def copy_item(self) -> str | None:
        """Have the game copy the hovered item and return its text; None if nothing was
        copied. Sends the copy keystroke exactly once and puts back the previous clipboard text."""
        previous = self._clipboard.wait_for_text()
        self._copying, self._changed = True, False
        try:
            keycode, _mask, mod_codes = self._copy
            self._tap(keycode, mod_codes)
            deadline = time.monotonic() + _COPY_WAIT
            context = GLib.MainContext.default()
            while not self._changed and time.monotonic() < deadline:
                context.iteration(False)
                time.sleep(0.005)
            if not self._changed:
                return None
            text = self._clipboard.wait_for_text()
            if previous is not None and previous != text:
                self._clipboard.set_text(previous, -1)
                # Let the ownership change we just caused pass before listening again.
                for _ in range(10):
                    context.iteration(False)
            return text
        finally:
            self._copying = False

    def pointer(self) -> tuple[int, int]:
        data = self._root.query_pointer()
        return data.root_x, data.root_y
