"""Shared fixtures: the trimmed game data, the saved guide, and hand-built items."""
import json
from pathlib import Path

from gear_advisor.config import Config
from gear_advisor.gamedata import GameData
from gear_advisor.guide_maxroll import normalize
from gear_advisor.model import Item, Mod

FIX = Path(__file__).parent / "fixtures"
GD = GameData.load(FIX / "gamedata")
BUILD = normalize(json.loads((FIX / "profile_5b9x6007.json").read_text()),
                  "https://maxroll.gg/poe2/build-guides/the-dagger-shadow-leveling-guide")
CFG = Config()


def bracket(name):
    return next(b for b in BUILD.brackets if b.name == name)


def mod(stats, kind="explicit", affix=None, text=None):
    """stats: dict of stat id -> value."""
    return Mod(text or ", ".join(f"{k}={v}" for k, v in stats.items()), list(stats.items()), kind, affix)


def item(base_name, mods=(), properties=None, rarity="rare", quality=0, sockets=0, name=None):
    base = GD.base_by_name(base_name)
    return Item(item_class=base.item_class if base else "Dagger", rarity=rarity, name=name or base_name,
                base_name=base_name, base=base, ilvl=12, quality=quality, sockets=sockets,
                properties=dict(properties or {}), mods=list(mods), raw="")
