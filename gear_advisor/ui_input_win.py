"""Keys, pointer, clipboard and the game window on Windows. The system calls sit behind
one small object so the logic can be run anywhere."""
import ctypes
import sys
import time
from pathlib import PureWindowsPath

from .inputcore import CopyPlan, HoldWatch, is_modifier

GAME_TITLE = "Path of Exile 2"
_COPY_WAIT = 0.4
_TICK_MS = 25
_MODIFIERS = {"control": (0xA2, 0xA3), "shift": (0xA0, 0xA1), "alt": (0xA4, 0xA5), "super": (0x5B, 0x5C)}
_NAMED = {"grave": 0xC0, "space": 0x20, "tab": 0x09, "minus": 0xBD, "equal": 0xBB, "backslash": 0xDC,
          "bracketleft": 0xDB, "bracketright": 0xDD, "semicolon": 0xBA, "apostrophe": 0xDE,
          "comma": 0xBC, "period": 0xBE, "slash": 0xBF, "insert": 0x2D, "delete": 0x2E,
          "home": 0x24, "end": 0x23, "prior": 0x21, "next": 0x22, "pause": 0x13, "scroll_lock": 0x91}
_MOUSE = (0x01, 0x02, 0x04)


def key_codes(spec: str) -> tuple[int, list[tuple[int, int]]]:
    """'Control+c' -> (key code, [(left, right) codes of each modifier])."""
    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError("empty key setting")
    mods = []
    for name in parts[:-1]:
        if name.lower() not in _MODIFIERS:
            raise ValueError(f"unknown modifier {name!r} in {spec!r}")
        mods.append(_MODIFIERS[name.lower()])
    key = parts[-1].lower()
    if len(key) == 1 and (key.isalpha() or key.isdigit()):
        code = ord(key.upper())
    elif key in _NAMED:
        code = _NAMED[key]
    elif key[0] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        code = 0x6F + int(key[1:])
    else:
        raise ValueError(f"unknown key {parts[-1]!r} in {spec!r}")
    return code, mods


def game_dir_from_exe(exe: str) -> PureWindowsPath:
    return PureWindowsPath(exe).parent


class WinApi:
    """The Windows calls the tool makes. Reads keys and windows; the one thing it sends is
    the copy keystroke."""

    def __init__(self):
        from ctypes import wintypes
        self._w = wintypes
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._user.GetForegroundWindow.restype = wintypes.HWND
        self._user.FindWindowW.restype = wintypes.HWND
        self._user.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
        self._user.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
        self._user.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        self._user.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
        self._user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self._kernel.OpenProcess.restype = wintypes.HANDLE
        self._kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self._kernel.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
        self._kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    def key_down(self, vk: int) -> bool:
        return bool(self._user.GetAsyncKeyState(vk) & 0x8000)

    def other_down(self, ignore) -> bool:
        skip = set(ignore) | {0x10, 0x11, 0x12}    # the side-less codes repeat the sided ones
        skip |= {code for pair in _MODIFIERS.values() for code in pair if code in ignore}
        return any(self.key_down(vk) for vk in range(1, 255)
                   if vk not in skip and vk not in (0x14, 0x90, 0x91))   # lock keys are states, not presses

    def _title(self, window) -> str:
        text = ctypes.create_unicode_buffer(256)
        self._user.GetWindowTextW(window, text, 256)
        return text.value

    def foreground_title(self) -> str:
        window = self._user.GetForegroundWindow()
        return self._title(window) if window else ""

    def foreground_rect(self) -> tuple[int, int, int, int] | None:
        window = self._user.GetForegroundWindow()
        rect, origin = self._w.RECT(), self._w.POINT(0, 0)
        if not window or not self._user.GetClientRect(window, ctypes.byref(rect)):
            return None
        self._user.ClientToScreen(window, ctypes.byref(origin))
        return origin.x, origin.y, rect.right - rect.left, rect.bottom - rect.top

    def cursor(self) -> tuple[int, int]:
        point = self._w.POINT()
        self._user.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def _game_window(self):
        return self._user.FindWindowW(None, GAME_TITLE)

    def game_exists(self) -> bool:
        return bool(self._game_window())

    def game_exe(self) -> str | None:
        """Full path of the running game's program file."""
        window = self._game_window()
        if not window:
            return None
        pid = self._w.DWORD()
        self._user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        handle = self._kernel.OpenProcess(0x1000, False, pid.value)   # query limited information
        if not handle:
            return None
        try:
            size = self._w.DWORD(1024)
            text = ctypes.create_unicode_buffer(size.value)
            ok = self._kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size))
            return text.value if ok else None
        finally:
            self._kernel.CloseHandle(handle)

    def clipboard_serial(self) -> int:
        return self._user.GetClipboardSequenceNumber()

    def send_keys(self, keys: list[tuple[int, bool]]) -> None:
        """Press and release keys through the system keyboard, in order."""
        w = self._w

        class KeyInput(ctypes.Structure):
            _fields_ = (("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                        ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t))

        class Either(ctypes.Union):
            # The mouse member is the largest; it sets the size Windows expects.
            _fields_ = (("ki", KeyInput), ("pad", ctypes.c_byte * (32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 24)))

        class Entry(ctypes.Structure):
            _fields_ = (("type", w.DWORD), ("u", Either))

        entries = (Entry * len(keys))()
        for entry, (vk, down) in zip(entries, keys):
            entry.type = 1
            entry.u.ki = KeyInput(vk, self._user.MapVirtualKeyW(vk, 0), 0 if down else 2, 0, 0)
        self._user.SendInput(len(keys), entries, ctypes.sizeof(Entry))


class Input:
    """Watches the keys while the game has the keyboard, sends the copy keystroke, and
    reads the clipboard."""

    def __init__(self, cfg, on_evaluate_down, on_evaluate_up, on_mark, on_clipboard_item,
                 on_menu=lambda: None, copy_choice: str | None = None,
                 on_copy_choice=lambda name: None, api=None, clipboard=None, scale=None):
        self.cfg = cfg
        self._on_down, self._on_up, self._on_mark = on_evaluate_down, on_evaluate_up, on_mark
        self._on_menu, self._on_clipboard_item = on_menu, on_clipboard_item
        self._api = api or WinApi()
        self._clipboard = clipboard or self._gtk_clipboard()
        self._scale = scale or self._gtk_scale
        self._passive = is_modifier(cfg.evaluate_key)
        self._trigger = _MODIFIERS[cfg.evaluate_key.strip().lower()] if self._passive else ()
        self._evaluate = None if self._passive else key_codes(cfg.evaluate_key)
        self._mark, self._menu = key_codes(cfg.mark_key), key_codes(cfg.menu_key)
        self._was = {"mark": False, "menu": False, "evaluate": False}
        self._watch = HoldWatch()
        self._held = False
        self._copying = False
        self._serial = self._api.clipboard_serial()
        self._method_names = ["Control+c", "Control+Alt+c"] if cfg.copy_key == "auto" else [cfg.copy_key]
        self._methods = [key_codes(name) for name in self._method_names]
        known = self._method_names.index(copy_choice) if copy_choice in self._method_names else None
        self._plan = CopyPlan(len(self._methods), known)
        self._on_copy_choice = on_copy_choice

    @staticmethod
    def _gtk_clipboard():
        from .ui_panel import Gdk, Gtk
        return Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)

    @staticmethod
    def _gtk_scale() -> float:
        from .ui_panel import Gdk
        monitor = Gdk.Display.get_default().get_primary_monitor() or Gdk.Display.get_default().get_monitor(0)
        return float(monitor.get_scale_factor()) if monitor else 1.0

    def start(self) -> None:
        from .ui_panel import GLib
        GLib.timeout_add(_TICK_MS, self._timer)

    def _timer(self) -> bool:
        self.tick(time.monotonic())
        return True

    # ------------------------------------------------------------------ state
    @property
    def passive(self) -> bool:
        return self._passive

    def game_focused(self) -> bool:
        return self._api.foreground_title() == GAME_TITLE

    def game_running(self) -> bool:
        return self._api.game_exists()

    def game_rect(self) -> tuple[int, int, int, int] | None:
        """The focused game window as (x, y, width, height), in the toolkit's units."""
        rect = self._api.foreground_rect() if self.game_focused() else None
        if rect is None:
            return None
        scale = self._scale()
        return tuple(int(value / scale) for value in rect)

    def pointer(self) -> tuple[int, int]:
        x, y = self._api.cursor()
        scale = self._scale()
        return int(x / scale), int(y / scale)

    def clipboard_text(self) -> str | None:
        return self._clipboard.wait_for_text()

    def _combo(self, combo) -> bool:
        code, mods = combo
        return self._api.key_down(code) and all(
            self._api.key_down(left) or self._api.key_down(right) for left, right in mods)

    # ------------------------------------------------------------------- tick
    def tick(self, now: float) -> None:
        """One look at the keyboard and the clipboard."""
        serial = self._api.clipboard_serial()
        focused = self.game_focused()
        if serial != self._serial:
            self._serial = serial
            if not self._copying:
                text = self._clipboard.wait_for_text()
                if text and text.lstrip().startswith("Item Class:") and focused:
                    self._on_clipboard_item(text)
        if not focused:
            self._watch = HoldWatch()
            self._was = dict.fromkeys(self._was, False)
            if self._held:
                self._held = False
                self._on_up()
            return
        for name, combo, action in (("menu", self._menu, self._on_menu), ("mark", self._mark, self._on_mark)):
            down = self._combo(combo)
            if down and not self._was[name]:
                action()
            self._was[name] = down
        if self.cfg.trigger != "hold" or self._copying:
            return
        if self._passive:
            held = any(self._api.key_down(code) for code in self._trigger)
            event = self._watch.sample(now, held, self._api.other_down(self._trigger))
        else:
            down = self._combo(self._evaluate)
            event = "down" if down and not self._was["evaluate"] else "up" if self._was["evaluate"] and not down else None
            self._was["evaluate"] = down
        if event == "down":
            self._held = True
            self._on_down()
        elif event == "up":
            self._held = False
            self._on_up()

    # ------------------------------------------------------------------- copy
    def copy_item(self) -> str | None:
        """Have the game copy the hovered item and return its text; None if nothing was
        copied. Sends the copy keystroke exactly once and puts back the previous clipboard
        text. Keys the player is holding are neither pressed nor released."""
        previous = self._clipboard.wait_for_text()
        self._copying = True
        try:
            held = any(self._api.key_down(code) for code in self._trigger)
            index = self._plan.pick()
            code, mods = self._methods[index]
            ours = [left for left, right in mods if not self._api.key_down(left) and not self._api.key_down(right)]
            before = self._api.clipboard_serial()
            self._api.send_keys([(m, True) for m in ours] + [(code, True), (code, False)]
                                + [(m, False) for m in reversed(ours)])
            deadline = time.monotonic() + _COPY_WAIT
            while self._api.clipboard_serial() == before and time.monotonic() < deadline:
                time.sleep(0.005)
            changed = self._api.clipboard_serial() != before
            text = self._clipboard.wait_for_text() if changed else None
            got_item = bool(text and text.lstrip().startswith("Item Class:"))
            unsettled = self._plan.locked is None
            if self._plan.result(index, got_item, learning=held):
                self._on_copy_choice(self._method_names[index])
            elif unsettled and held:
                print(f"poe2-gear-advisor: copy try {self._method_names[index]}: no item came back",
                      file=sys.stderr, flush=True)
            if not changed:
                return None
            if previous is not None and previous != text:
                self._clipboard.set_text(previous, -1)
                store = getattr(self._clipboard, "store", None)
                if store:
                    store()
            return text
        finally:
            self._serial = self._api.clipboard_serial()
            self._copying = False
