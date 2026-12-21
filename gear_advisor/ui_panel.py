"""The on-screen panel: an input-transparent window in KWin's on-screen-display layer."""
import os
import sys

if sys.platform != "win32":
    os.environ.setdefault("GDK_BACKEND", "x11")   # Wayland forbids a client placing its own window

import cairo  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402,F401

if sys.platform != "win32":
    from gi.repository import GdkX11  # noqa: E402,F401
    from Xlib import Xatom, display as xdisplay  # noqa: E402

from . import layout, menu_draw, notice_draw, panel_draw, passive_map  # noqa: E402
from .advisor import PanelModel  # noqa: E402
from .placement import place  # noqa: E402

_LOCK_TICKS, _LOCK_MS = 10, 15


def _set_osd_type(gdk_window) -> None:
    """KWin stacks OnScreenDisplay windows above a fullscreen game; plain keep-above
    windows sit below it. GTK has no hint for this type, so set the atom directly,
    before the window is mapped. Windows needs none of this: keep-above is enough there."""
    if sys.platform == "win32":
        return
    xid = gdk_window.get_xid()
    d = xdisplay.Display()
    try:
        window = d.create_resource_object("window", xid)
        window.change_property(d.intern_atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32,
                               [d.intern_atom("_KDE_NET_WM_WINDOW_TYPE_ON_SCREEN_DISPLAY")])
        d.flush()
    finally:
        d.close()


class Panel(Gtk.Window):
    def __init__(self, offset: tuple[int, int] = (24, 0)):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._offset = offset
        self._model: PanelModel | None = None
        self._scale = 1.0
        self._target = (0, 0)
        self._typed = False
        self.set_title("poe2-gear-advisor")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        area = Gtk.DrawingArea()
        area.connect("draw", self._draw)
        self.add(area)
        self._area = area

    def _draw(self, _widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self._model is not None:
            panel_draw.render(cr, self._model, self._scale)
        return False

    def show(self, model: PanelModel, x: int, y: int, spot=None) -> None:
        """Show the model beside the cursor position (x, y), or where spot(size) says."""
        gdk_display = Gdk.Display.get_default()
        monitor = gdk_display.get_monitor_at_point(x, y)
        geo = monitor.get_geometry()
        self._model = model
        self._scale = max(1.0, geo.height / 1080)
        width, height = panel_draw.measure(model, self._scale)
        self._target = (spot((width, height)) if spot else
                        place((x, y), (width, height), (geo.x, geo.y, geo.width, geo.height), self._offset))
        if not self._typed:
            self.realize()
            _set_osd_type(self.get_window())
            # Clicks pass through to the game.
            self.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
            self._typed = True
        self.resize(width, height)
        self.show_all()
        self.get_window().move_resize(*self._target, width, height)
        self._area.queue_draw()
        self._lock(_LOCK_TICKS)

    def _lock(self, ticks: int) -> bool:
        # KWin re-centres an on-screen-display window shortly after it is mapped or
        # resized; moving it back repeatedly for ~150 ms outlasts that.
        window = self.get_window()
        if window is not None and self.get_visible():
            window.move(*self._target)
            if ticks > 0:
                GLib.timeout_add(_LOCK_MS, self._lock, ticks - 1)
        return False

    def hide_panel(self) -> None:
        self.hide()


class Notice(Panel):
    """A one-line box at the top centre of the game window. Clicks pass through it."""

    def __init__(self):
        super().__init__()
        self.set_title("poe2-gear-advisor-notice")
        self._text = ""
        self._chart: tuple | None = None   # (tree, nodes held, path) for the map under the line

    def _draw(self, _widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        notice_draw.render(cr, self._text, self._scale)
        if self._chart:
            line_width, line_height = notice_draw.measure(self._text, self._scale)
            map_width, _ = passive_map.measure(self._scale)
            cr.translate(max(0, (line_width - map_width) // 2), line_height + round(4 * self._scale))
            passive_map.render(cr, *self._chart, self._scale)
        return False

    def show_text(self, text: str, game: tuple[int, int, int, int] | None, chart: tuple | None = None) -> None:
        if game is None:
            return
        self._text, self._chart = text, chart
        self._scale = max(1.0, game[3] / 1080)
        width, height = notice_draw.measure(text, self._scale)
        if chart:
            map_width, map_height = passive_map.measure(self._scale)
            width, height = max(width, map_width), height + round(4 * self._scale) + map_height
        self._target = layout.notice_spot(game, (width, height), self._scale)
        if not self._typed:
            self.realize()
            _set_osd_type(self.get_window())
            self.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
            self._typed = True
        self.resize(width, height)
        self.show_all()
        self.get_window().move_resize(*self._target, width, height)
        self._area.queue_draw()
        self._lock(_LOCK_TICKS)


class Menu(Gtk.Window):
    """The settings menu: the same on-screen-display window, but one that takes clicks."""

    def __init__(self, on_action):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_action = on_action
        self._model = None
        self._status = ""
        self._hover = None
        self._scale = 1.0
        self._target = (0, 0)
        self._typed = False
        self.set_title("poe2-gear-advisor-menu")
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        # Clicks land here without taking keyboard focus away from the game.
        self.set_accept_focus(False)
        self.set_focus_on_map(False)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        area = Gtk.DrawingArea()
        area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        area.connect("draw", self._draw)
        area.connect("button-press-event", self._click)
        area.connect("motion-notify-event", self._motion)
        area.connect("leave-notify-event", self._leave)
        self.add(area)
        self._area = area

    def _draw(self, _widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        if self._model is not None:
            menu_draw.render(cr, self._model, self._scale, self._hover, self._status)
        return False

    def _click(self, _widget, event) -> bool:
        if event.button == 1 and self._model is not None:
            action = menu_draw.action_at(self._model, self._scale, event.x, event.y, self._status)
            if action is not None:
                self._on_action(action)
        return True

    def _motion(self, _widget, event) -> bool:
        hover = menu_draw.action_at(self._model, self._scale, event.x, event.y, self._status) if self._model else None
        if hover != self._hover:
            self._hover = hover
            self._area.queue_draw()
        return True

    def _leave(self, *_args) -> bool:
        if self._hover is not None:
            self._hover = None
            self._area.queue_draw()
        return True

    @property
    def is_open(self) -> bool:
        return self.get_visible()

    def open(self, model, x: int, y: int, status: str = "") -> None:
        """Show the menu at the left edge of the monitor that holds the point (x, y)."""
        geo = Gdk.Display.get_default().get_monitor_at_point(x, y).get_geometry()
        self._model, self._status = model, status
        self._scale = max(1.0, geo.height / 1080)
        width, height = menu_draw.measure(model, self._scale, status)
        self._target = layout.menu_spot((geo.x, geo.y, geo.width, geo.height), (width, height), self._scale)
        if not self._typed:
            self.realize()
            _set_osd_type(self.get_window())
            self._typed = True
        self.resize(width, height)
        self.show_all()
        self.get_window().move_resize(*self._target, width, height)
        self._area.queue_draw()
        self._lock(_LOCK_TICKS)

    def _lock(self, ticks: int) -> bool:
        window = self.get_window()
        if window is not None and self.get_visible():
            window.move(*self._target)
            if ticks > 0:
                GLib.timeout_add(_LOCK_MS, self._lock, ticks - 1)
        return False

    def close_menu(self) -> None:
        self.hide()
