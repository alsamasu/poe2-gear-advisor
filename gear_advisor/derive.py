"""Numbers that combine an item's base with its local mods: weapon DPS, crit, defences."""
from typing import Callable

from .gamedata import Base, GameData
from .model import Item

ELEMENTS = ("fire", "cold", "lightning")

# Guide entries that are judged through one computed number instead of mod by mod.
COMPUTED: dict[str, tuple[str, ...]] = {
    "pdps": ("filters.weapon_filters.pdps", "local_physical_damage_+%",
             "local_minimum_added_physical_damage", "local_maximum_added_physical_damage",
             "local_attack_speed_+%"),
    "edps": ("filters.weapon_filters.edps",),
    "crit": ("filters.weapon_filters.crit",),
    # A defence modifier matters through the number the piece ends up with, so the local
    # defence mods are judged as that number. A mixed percentage counts under its first defence.
    "ar": ("filters.armour_filters.ar", "local_base_physical_damage_reduction_rating",
           "local_physical_damage_reduction_rating_+%", "local_armour_and_evasion_+%",
           "local_armour_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%"),
    "ev": ("filters.armour_filters.ev", "local_base_evasion_rating", "local_evasion_rating_+%",
           "local_evasion_and_energy_shield_+%"),
    "es": ("filters.armour_filters.es", "local_energy_shield", "local_energy_shield_+%"),
}
LABELS = {"pdps": "Physical DPS", "edps": "Elemental DPS", "crit": "Crit chance",
          "ar": "Armour", "ev": "Evasion", "es": "Energy Shield"}

# key -> (base property, flat local stat, % local stats)
_DEFENCE = {
    "ar": ("armour", "local_base_physical_damage_reduction_rating",
           ("local_physical_damage_reduction_rating_+%", "local_armour_and_evasion_+%",
            "local_armour_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%")),
    "ev": ("evasion", "local_base_evasion_rating",
           ("local_evasion_rating_+%", "local_armour_and_evasion_+%",
            "local_evasion_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%")),
    "es": ("energy_shield", "local_energy_shield",
           ("local_energy_shield_+%", "local_armour_and_energy_shield_+%",
            "local_evasion_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%")),
}


def group_of(guide_id: str) -> str | None:
    for key, ids in COMPUTED.items():
        if guide_id in ids:
            return key
    return None


def _from_base(base: Base, key: str, stat: Callable[[str], float],
               pct: Callable[[tuple[str, ...]], float]) -> float | None:
    """The number for a base carrying the given local stats, with no quality and no runes."""
    p = base.properties
    if key in _DEFENCE:
        prop, flat, percents = _DEFENCE[key]
        if not p.get(prop):
            return None
        return (p[prop] + stat(flat)) * (1 + pct(percents) / 100)
    if not p.get("attack_time"):
        return None
    aps = 1000 / p["attack_time"] * (1 + stat("local_attack_speed_+%") / 100)
    if key == "pdps":
        low = p.get("physical_damage_min", 0) + stat("local_minimum_added_physical_damage")
        high = p.get("physical_damage_max", 0) + stat("local_maximum_added_physical_damage")
        return (low + high) / 2 * (1 + stat("local_physical_damage_+%") / 100) * aps
    if key == "edps":
        return sum((stat(f"local_minimum_added_{e}_damage") + stat(f"local_maximum_added_{e}_damage")) / 2
                   for e in ELEMENTS) * aps
    if key == "crit":
        chance = (p.get("critical_strike_chance", 0) + stat("local_critical_strike_chance")) / 100
        return chance * (1 + stat("local_critical_strike_chance_+%") / 100)
    raise KeyError(key)


def _as_worn(item: Item, key: str) -> float | None:
    p = item.properties
    if key in _DEFENCE:
        return p.get(_DEFENCE[key][0])
    if key == "crit":
        return p.get("critical_strike_chance")
    aps = p.get("attacks_per_second")
    if aps is None:
        return None
    if key == "pdps":
        if "physical_damage_min" not in p:
            return None
        return (p["physical_damage_min"] + p["physical_damage_max"]) / 2 * aps
    if key == "edps":
        return sum((p.get(f"{e}_damage_min", 0) + p.get(f"{e}_damage_max", 0)) / 2 for e in ELEMENTS) * aps
    raise KeyError(key)


def value(item: Item, key: str, bare: bool) -> float | None:
    """bare: recomputed from the base and non-rune mods. Otherwise: what the game displays."""
    if not bare:
        return _as_worn(item, key)
    if item.base is None:
        return None
    return _from_base(item.base, key, lambda s: item.stat(s, bare=True),
                      lambda ids: sum(item.stat(s, bare=True) for s in ids))


def reference(base: Base, key: str, level: int, gd: GameData) -> float | None:
    """The best this number can be at a level: best droppable base with top-tier local mods."""
    best = gd.best_base(base, level)

    def top(stat_id: str) -> float:
        return gd.top_roll(stat_id, best, level) or 0

    def stat(stat_id: str) -> float:
        return top(stat_id)

    if key == "edps":
        # An item realistically carries one strong elemental roll, not all three.
        if not best.properties.get("attack_time"):
            return None
        aps = 1000 / best.properties["attack_time"] * (1 + top("local_attack_speed_+%") / 100)
        flat = max((top(f"local_minimum_added_{e}_damage") + top(f"local_maximum_added_{e}_damage")) / 2
                   for e in ELEMENTS)
        return flat * aps or None
    if key in _DEFENCE:
        # One ceiling for every armour type of this kind of item, so that two pieces of
        # different types are measured on the same scale. Percentage defence mods of
        # different kinds do not stack on one base; take the largest.
        found = [_from_base(b, key, lambda s, b=b: gd.top_roll(s, b, level) or 0,
                            lambda ids, b=b: max(gd.top_roll(s, b, level) or 0 for s in ids))
                 for b in gd.best_per_family(base, level)]
        return max((f for f in found if f), default=None)
    result = _from_base(best, key, stat, lambda ids: max(top(s) for s in ids))
    return result or None
