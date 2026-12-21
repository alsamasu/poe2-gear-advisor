"""When levelling has put a better base within reach of a worn slot, say it is worth a
gamble. The gambler sells by kind of item, so a tip names the kind and the base hoped for."""
from dataclasses import dataclass

from .gamedata import Base, GameData
from .model import Item

_SHOWN = 3


@dataclass(frozen=True)
class Tip:
    slot: str
    kind: str     # the kind of item to gamble on, e.g. "Bow"
    base: str     # the best base of that kind now within reach
    level: int    # the level it becomes available at
    worn: str     # the base worn today
    guide: bool = False   # the base is of the guide's armour type, not the type worn


def worn_power(item: Item, gd: GameData) -> float:
    """What the worn piece actually gives, modifiers and quality included: its displayed
    defences, or for a weapon its damage a second of every type. Never less than its bare base."""
    p = item.properties
    bare = gd.base_power(item.base)
    if item.base.properties.get("attack_time"):
        hit = sum(v for k, v in p.items() if k.endswith(("_damage_min", "_damage_max"))) / 2
        return max(bare, hit * p.get("attacks_per_second", 0))
    return max(bare, sum(p.get(k, 0) for k in ("armour", "evasion", "energy_shield")))


def tips(worn: dict[str, Item], level: int, gd: GameData,
         wanted: dict[str, Base] | None = None) -> list[Tip]:
    """One tip per kind of item where a base exists at this level that, with nothing on it,
    already beats the worn piece as it is. wanted: the guide's base per slot. Where the guide
    wears a different armour type than the player does, the tip is for the guide's type."""
    out, seen = [], set()
    for slot, item in worn.items():
        if item.base is None:
            continue
        have = worn_power(item, gd)
        best, switch = None, False
        want = (wanted or {}).get(slot)
        if want is not None and want.item_class == item.base.item_class and want not in gd.family(item.base):
            other = gd.best_base(want, level)
            if other.drop_level <= level and gd.base_power(other) > have:
                best, switch = other, True
        if best is None:
            best = gd.best_base(item.base, level)
            if gd.base_power(best) <= have:
                continue
        if best.id in seen:
            continue
        seen.add(best.id)
        out.append(Tip(slot, best.item_class, best.name, best.drop_level, item.base.name, switch))
    return out


def fresh(worn: dict[str, Item], before: int, after: int, gd: GameData,
          wanted: dict[str, Base] | None = None) -> list[Tip]:
    """Tips that going from one level to another unlocked."""
    return [t for t in tips(worn, after, gd, wanted) if before < t.level <= after]


def line(found: list[Tip]) -> str:
    parts = [f"{t.kind} - {t.base} ({t.level})" for t in found[:_SHOWN]]
    if len(found) > _SHOWN:
        parts.append(f"+{len(found) - _SHOWN} more")
    return "Gamble: " + " | ".join(parts)


def is_town(area_id: str) -> bool:
    """Towns and hideouts, the places a gambler stands, by the game's own area ids."""
    lowered = area_id.lower()
    return lowered.endswith("_town") or lowered.startswith("hideout")


class Reminder:
    """Decides when to speak: at the level-up that unlocked something, and once more at
    the next town, where it can be acted on. A new session starts with one town reminder."""

    def __init__(self):
        self._due = True

    def levelled(self, level: int, unlocked: list[Tip]) -> str | None:
        if not unlocked:
            return None
        self._due = True
        return f"Level {level} - {line(unlocked)}"

    def entered(self, areas: list[str], outstanding) -> str | None:
        """areas: ids entered since the last look. outstanding: callable giving current tips."""
        if not self._due or not any(is_town(a) for a in areas):
            return None
        self._due = False
        found = outstanding()
        return line(found) if found else None
