"""Global hotkeys, the copy keystroke, and the clipboard, on the X server the game runs on."""
import os
import sys
import time

os.environ.setdefault("GDK_BACKEND", "x11")

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402
from Xlib import X, XK, display as xdisplay  # noqa: E402
from Xlib.protocol import event as xevent  # noqa: E402

GAME_CLASS = "steam_app_2694490"
_MODIFIERS = {"control": ("Control", X.ControlMask, "Control_L", "Control_R"),
              "shift": ("Shift", X.ShiftMask, "Shift_L", "Shift_R"),
              "alt": ("Alt", X.Mod1Mask, "Alt_L", "Alt_R"),
              "super": ("Super", X.Mod4Mask, "Super_L", "Super_R")}
_LOCKS = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)   # CapsLock, NumLock
_COPY_WAIT = 0.4
_RELEASE_POLL_MS = 30
_WATCH_MS = 25
_HOLD_S = 0.15
_BUTTONS = X.Button1Mask | X.Button2Mask | X.Button3Mask


def is_modifier(spec: str) -> bool:
    """True for a setting that names a modifier alone, e.g. 'Shift'."""
    return spec.strip().lower() in _MODIFIERS


_MOD_BITS = X.ShiftMask | X.ControlMask | X.Mod1Mask | X.Mod4Mask


class HoldWatch:
    """Turns samples of "is the modifier held / is anything else pressed" into 'down' and
    'up'. The modifier has to be held alone for a moment first, so typing a capital
    letter or shift-clicking never counts."""

    def __init__(self, hold: float = _HOLD_S):
        self.hold = hold
        self._state = "idle"     # idle | pending | fired | blocked
        self._since = 0.0

    def sample(self, now: float, held: bool, busy: bool) -> str | None:
        if not held:
            fired, self._state = self._state == "fired", "idle"
            return "up" if fired else None
        if self._state == "idle":
            self._state, self._since = ("blocked" if busy else "pending"), now
        elif self._state == "pending":
            if busy:
                self._state = "blocked"
            elif now - self._since >= self.hold:
                self._state = "fired"
                return "down"
        return None


class CopyPlan:
    """Which copy keystroke to send. Games differ in what they accept while a modifier
    is held, so untried ways are tried one per press until one returns an item; that
    one is then kept."""

    def __init__(self, count: int, locked: int | None = None):
        self.count = count
        self.locked = locked if locked is not None and 0 <= locked < count else None
        self._next = 0

    def pick(self) -> int:
        return self.locked if self.locked is not None else self._next % self.count

    def result(self, index: int, got_item: bool, learning: bool) -> bool:
        """Report how a try went. Returns True when this try settled the choice."""
        if not learning or self.locked is not None:
            return False
        if got_item:
            self.locked = index
            return True
        self._next += 1
        return False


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
                 on_menu=lambda: None, copy_choice: str | None = None,
                 on_copy_choice=lambda name: None):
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
        # A bare modifier as the trigger is watched, not grabbed: the game still gets it.
        self._passive = is_modifier(cfg.evaluate_key)
        if self._passive:
            _, _, left, right = _MODIFIERS[cfg.evaluate_key.strip().lower()]
            self._trigger = tuple(self._d.keysym_to_keycode(XK.string_to_keysym(k)) for k in (left, right))
            self._evaluate = (0, 0, [])
        else:
            self._trigger = ()
            self._evaluate = self._resolve(cfg.evaluate_key)
        self._watch = HoldWatch()
        self._watching = 0
        self._mark = self._resolve(cfg.mark_key)
        self._menu = self._resolve(cfg.menu_key)
        self._menu_held = False
        # The player's own keys are never pressed or released for them: the keystroke is
        # sent with whatever they are holding left as it is.
        self._method_names = ["Control+c", "Control+Alt+c"] if cfg.copy_key == "auto" else [cfg.copy_key]
        self._methods = [self._resolve(name) for name in self._method_names]
        known = self._method_names.index(copy_choice) if copy_choice in self._method_names else None
        self._plan = CopyPlan(len(self._methods), known)
        self._on_copy_choice = on_copy_choice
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
        if self.cfg.trigger == "hold" and not self._passive:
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
        if self._passive and self.cfg.trigger == "hold":
            if want and not self._watching:
                self._watch = HoldWatch()
                self._watching = GLib.timeout_add(_WATCH_MS, self._watch_trigger)
            elif not want and self._watching:
                GLib.source_remove(self._watching)
                self._watching = 0
                if self._held:
                    self._held = False
                    self._on_up()

    def _watch_trigger(self) -> bool:
        if self._copying:
            # The copy lets go of the key for an instant; that is not the player releasing it.
            return True
        keymap = list(self._d.query_keymap())
        held = any(self._down(code, keymap) for code in self._trigger)
        for code in self._trigger:
            if code:
                keymap[code // 8] &= ~(1 << (code % 8))
        busy = any(keymap) or bool(self._root.query_pointer().mask & _BUTTONS)
        event = self._watch.sample(time.monotonic(), held, busy)
        self._drain()
        if not self._watching:
            return False
        if event == "down":
            self._held = True
            self._on_down()
        elif event == "up":
            self._held = False
            self._on_up()
        return True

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
        if self._copying:
            return
        text = self._clipboard.wait_for_text()
        if text and text.lstrip().startswith("Item Class:") and self.game_focused():
            self._on_clipboard_item(text)

    def _tap(self, keycode: int, mask: int, mod_codes: list[tuple[int, int]]) -> None:
        """Send one keystroke to the window that has the keyboard, as events addressed to
        that window alone. Nothing is pressed on the desktop's keyboard, so no other
        program sees it and no key can be left held."""
        focus = self._d.get_input_focus().focus
        if not hasattr(focus, "send_event"):
            return
        # A modifier the player is already holding is left alone.
        keymap = self._d.query_keymap()
        ours = [left for left, right in mod_codes
                if not self._down(left, keymap) and not self._down(right, keymap)]
        held = self._root.query_pointer().mask & _MOD_BITS

        def send(kind, code, state):
            focus.send_event(kind(time=X.CurrentTime, root=self._root, window=focus, child=X.NONE,
                                  root_x=0, root_y=0, event_x=0, event_y=0, state=state,
                                  same_screen=1, detail=code),
                             event_mask=X.KeyPressMask | X.KeyReleaseMask, propagate=True)
        for code in ours:
            send(xevent.KeyPress, code, held)
        send(xevent.KeyPress, keycode, held | mask)
        send(xevent.KeyRelease, keycode, held | mask)
        for code in reversed(ours):
            send(xevent.KeyRelease, code, held | mask)
        self._d.flush()

    def copy_item(self) -> str | None:
        """Have the game copy the hovered item and return its text; None if nothing was
        copied. Sends the copy keystroke exactly once and puts back the previous clipboard text."""
        previous = self._clipboard.wait_for_text()
        self._copying, self._changed = True, False
        try:
            keymap = self._d.query_keymap()
            held = tuple(code for code in self._trigger if self._down(code, keymap))
            index = self._plan.pick()
            keycode, mask, mod_codes = self._methods[index]
            self._tap(keycode, mask, mod_codes)
            deadline = time.monotonic() + _COPY_WAIT
            context = GLib.MainContext.default()
            while not self._changed and time.monotonic() < deadline:
                context.iteration(False)
                time.sleep(0.005)
            text = self._clipboard.wait_for_text() if self._changed else None
            got_item = bool(text and text.lstrip().startswith("Item Class:"))
            unsettled = self._plan.locked is None
            if self._plan.result(index, got_item, learning=bool(held)):
                self._on_copy_choice(self._method_names[index])
            elif unsettled and held:
                # Until one way is known to work, each try is noted for later diagnosis.
                print(f"poe2-gear-advisor: copy try {self._method_names[index]}: no item came back",
                      file=sys.stderr, flush=True)
            if not self._changed:
                return None
            if previous is not None and previous != text:
                self._clipboard.set_text(previous, -1)
                # Let the ownership change we just caused pass before listening again.
                for _ in range(10):
                    context.iteration(False)
            return text
        finally:
            self._copying = False

    def game_running(self) -> bool:
        """True while any window of the game exists, focused or not."""
        try:
            listed = self._root.get_full_property(self._d.intern_atom("_NET_CLIENT_LIST"), X.AnyPropertyType)
            if listed and len(listed.value):
                windows = [self._d.create_resource_object("window", w) for w in listed.value]
            else:
                # No window manager list: look at the top-level windows directly.
                windows = self._root.query_tree().children
        except Exception:
            return True   # a failed lookup must not be read as "the game closed"
        for window in windows:
            try:
                cls = window.get_wm_class()
            except Exception:
                continue
            if cls and any(GAME_CLASS in part for part in cls):
                return True
        return False

    @property
    def passive(self) -> bool:
        return self._passive

    def game_rect(self) -> tuple[int, int, int, int] | None:
        """The focused game window as (x, y, width, height) on the screen."""
        try:
            prop = self._root.get_full_property(self._active_atom, X.AnyPropertyType)
            if not prop or not prop.value or not prop.value[0]:
                return None
            window = self._d.create_resource_object("window", prop.value[0])
            geo = window.get_geometry()
            origin = window.translate_coords(self._root, 0, 0)
        except Exception:
            # The window can vanish between requests.
            return None
        return -origin.x, -origin.y, geo.width, geo.height

    def pointer(self) -> tuple[int, int]:
        data = self._root.query_pointer()
        return data.root_x, data.root_y
