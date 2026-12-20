#!/usr/bin/env python3
"""Save every Path of Exile 2 item copied to the clipboard as a numbered file.

Sends no input anywhere; it only watches the clipboard.
Usage: capture_clip.py <output-dir>
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("GDK_BACKEND", "x11")
import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    count = len(list(out.glob("[0-9][0-9][0-9].txt")))
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    state = {"last": clipboard.wait_for_text(), "count": count}
    print(f"Watching the clipboard. Saving items to {out}. Ctrl+C here to stop.", flush=True)

    def poll() -> bool:
        text = clipboard.wait_for_text()
        if text and text != state["last"]:
            state["last"] = text
            if text.lstrip().startswith("Item Class:"):
                state["count"] += 1
                path = out / f"{state['count']:03d}.txt"
                path.write_text(text)
                head = " | ".join(text.strip().splitlines()[:3])
                print(f"{path.name}: {head}", flush=True)
        return True

    GLib.timeout_add(100, poll)
    try:
        Gtk.main()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
