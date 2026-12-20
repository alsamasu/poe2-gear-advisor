#!/usr/bin/env python3
"""Cut a full game-data snapshot down to a small test fixture with the same structure.

Usage: trim_gamedata.py <snapshot-dir> <fixture-dir>
"""
import json
import sys
from pathlib import Path

KEEP_CLASSES = {"Dagger", "Ring", "Amulet", "Belt", "Bow", "LifeFlask", "ManaFlask", "TrapTool",
                "One Hand Sword"}
KEEP_ARMOUR_TAGS = {"dex_int_armour", "dex_armour"}
ARMOUR_CLASSES = {"Body Armour", "Helmet", "Gloves", "Boots"}
BASE_KEYS = ("name", "item_class", "drop_level", "tags", "properties", "release_state", "domain",
             "implicits")
MOD_KEYS = ("domain", "generation_type", "required_level", "spawn_weights", "stats", "text", "name")


def main() -> int:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    bases = json.loads((src / "base_items.min.json").read_text())
    kept = {}
    for key, b in bases.items():
        cls = b.get("item_class")
        if cls in KEEP_CLASSES or (cls in ARMOUR_CLASSES and KEEP_ARMOUR_TAGS & set(b.get("tags", []))):
            kept[key] = {k: b[k] for k in BASE_KEYS if k in b}
    implicits = {i for b in kept.values() for i in b.get("implicits", [])}
    mods = json.loads((src / "mods.min.json").read_text())
    kept_mods = {}
    for key, m in mods.items():
        affix = m.get("domain") in ("item", "flask") and m.get("generation_type") in ("prefix", "suffix")
        if affix or key in implicits:
            kept_mods[key] = {k: m[k] for k in MOD_KEYS if k in m}
    (dst / "base_items.min.json").write_text(json.dumps(kept, separators=(",", ":")))
    (dst / "mods.min.json").write_text(json.dumps(kept_mods, separators=(",", ":")))
    print(f"{len(kept)} bases, {len(kept_mods)} mods")
    return 0


if __name__ == "__main__":
    sys.exit(main())
