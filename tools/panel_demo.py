#!/usr/bin/env python3
"""Show a sample of each panel state at the cursor for three seconds each."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gear_advisor.ui_panel import Gdk, GLib, Gtk, Panel  # noqa: E402
from gear_advisor.advisor import PanelModel, PanelRow  # noqa: E402

SAMPLES = [
    PanelModel("verdict", "UPGRADE +18% vs equipped", "Level 10+ - from level 10",
               rows=[PanelRow(1, "Physical DPS", "42.0", "31.5", "^"), PanelRow(5, "Crit chance", "15.0%", "17.0%", "v")],
               extra=["as worn today: -6%, sockets 1 vs 2"], base=["Simple Dagger (10) beats your Crone Knife (5)"],
               craft=["Good damage prefix: Regal Orb it."], note="Any added damage is good, but physical is best!"),
    PanelModel("verdict", "WORSE -40% vs Ring", "Level 10+ - from level 10", alt="Ring 2: WORSE -55%"),
    PanelModel("no_equipped", "No equipped Main hand recorded", "Level 10+ - from level 10",
               rows=[PanelRow(1, "Physical DPS", "42.0", "", "")]),
    PanelModel("no_item", "No item under the cursor"),
    PanelModel("no_slot", "Not a slot this build uses"),
    PanelModel("saved", "Saved as Ring", extra=["Press again within 2 seconds for Ring 2"]),
]


def main() -> int:
    panel = Panel()
    pointer = Gdk.Display.get_default().get_default_seat().get_pointer()

    def step(index: int) -> bool:
        if index == len(SAMPLES):
            Gtk.main_quit()
            return False
        _screen, x, y = pointer.get_position()
        panel.show(SAMPLES[index], x, y)
        GLib.timeout_add(3000, step, index + 1)
        return False

    GLib.idle_add(step, 0)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
