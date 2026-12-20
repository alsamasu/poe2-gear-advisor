"""Stand-in for the game: a focused window that copies an item's text on the copy chord."""
import os
import sys
from pathlib import Path

os.environ["GDK_BACKEND"] = "x11"
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk

item_file, log_file = Path(sys.argv[1]), Path(sys.argv[2])
window = Gtk.Window(title="fake game")
window.set_default_size(800, 600)
window.set_wmclass("steam_app_2694490", "steam_app_2694490")
clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)


def on_key(_w, event):
    name = Gdk.keyval_name(event.keyval)
    ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
    alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
    shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
    with log_file.open("a") as f:
        f.write(f"key {name} ctrl={int(ctrl)} alt={int(alt)} shift={int(shift)}\n")
    # FAKE_GAME_COPY picks which keystroke this stand-in answers to.
    wanted = (ctrl and not shift) if os.environ.get("FAKE_GAME_COPY") == "ctrl_noshift" else (ctrl and alt)
    # The item file can be emptied to imitate "nothing under the cursor".
    if name in ("c", "C") and wanted and item_file.read_text().strip():
        clipboard.set_text(item_file.read_text(), -1)
        clipboard.store()
    return True


window.connect("key-press-event", on_key)
window.connect("destroy", Gtk.main_quit)
window.show_all()
Gtk.main()
