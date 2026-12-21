"""Score an item against a slot's ranked guide entries and compare two scores."""
from dataclasses import dataclass, field

from . import derive
from .build import SlotSpec
from .config import Config
from .gamedata import GameData
from .model import Item

# Guide "pseudo" entries: label, the stats they add up (with multipliers), and the stat
# whose top roll stands for "a full roll" of the total.
PSEUDO: dict[str, tuple[str, tuple[tuple[str, float], ...], str, float]] = {
    "pseudo.pseudo_total_strength": ("Total Strength", (("additional_strength", 1), ("additional_all_attributes", 1),
                                                         ("base_all_attributes", 1)), "additional_strength", 1),
    "pseudo.pseudo_total_attributes": ("Total Attributes", (("additional_strength", 1), ("additional_dexterity", 1),
                                                             ("additional_intelligence", 1), ("additional_all_attributes", 3),
                                                             ("base_all_attributes", 3)), "additional_strength", 1),
    "pseudo.pseudo_total_life": ("Total Life", (("base_maximum_life", 1),), "base_maximum_life", 1),
    "pseudo.pseudo_total_resistance": ("Total Resistance", (("base_fire_damage_resistance_%", 1),
                                                             ("base_cold_damage_resistance_%", 1),
                                                             ("base_lightning_damage_resistance_%", 1),
                                                             ("base_chaos_damage_resistance_%", 1),
                                                             ("base_resist_all_elements_%", 3)),
                                       "base_fire_damage_resistance_%", 2),
    "pseudo.pseudo_total_chaos_resistance": ("Chaos Resistance", (("base_chaos_damage_resistance_%", 1),),
                                             "base_chaos_damage_resistance_%", 1),
}

# Local stats each computed number is built from, so their mods are not shown as unranked.
_FEEDS = {
    "pdps": derive.COMPUTED["pdps"],
    "edps": tuple(f"local_{m}_added_{e}_damage" for e in derive.ELEMENTS for m in ("minimum", "maximum")),
    "crit": ("local_critical_strike_chance", "local_critical_strike_chance_+%"),
    "ar": ("local_base_physical_damage_reduction_rating", "local_physical_damage_reduction_rating_+%",
           "local_armour_and_evasion_+%", "local_armour_and_energy_shield_+%",
           "local_armour_and_evasion_and_energy_shield_+%"),
    "ev": ("local_base_evasion_rating", "local_evasion_rating_+%", "local_armour_and_evasion_+%",
           "local_evasion_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%"),
    "es": ("local_energy_shield", "local_energy_shield_+%", "local_armour_and_energy_shield_+%",
           "local_evasion_and_energy_shield_+%", "local_armour_and_evasion_and_energy_shield_+%"),
}
_WEAPON_KEYS = ("pdps", "edps", "crit")
_DEFENCE_PROP = {"ar": "armour", "ev": "evasion", "es": "energy_shield"}


@dataclass
class Row:
    label: str
    position: int            # 1-based place in the guide's list
    weight: float
    value: float | None
    norm: float | None
    evaluated: bool
    key: str = ""            # guide id, or computed key


@dataclass
class SlotScore:
    rows: list[Row]
    total: float
    partial: bool
    unranked: list[str] = field(default_factory=list)
    unrecognised: list[str] = field(default_factory=list)


@dataclass
class Verdict:
    kind: str                # UPGRADE | SIDEGRADE | WORSE
    pct: float | None


def _collapses(item: Item, key: str) -> bool:
    if item.base is None:
        return False
    if key in _WEAPON_KEYS:
        return bool(item.base.properties.get("attack_time"))
    return key in _DEFENCE_PROP


def _computed_row(item: Item, key: str, position: int, weight: float, level: int,
                  gd: GameData, bare: bool) -> Row:
    label = derive.LABELS[key]
    ref = derive.reference(item.base, key, level, gd)
    if key in _DEFENCE_PROP and not item.base.properties.get(_DEFENCE_PROP[key]):
        return Row(label, position, weight, 0, 0, True, key)
    val = derive.value(item, key, bare)
    if val is None or not ref:
        return Row(label, position, weight, val, None, False, key)
    return Row(label, position, weight, val, min(1.0, val / ref), True, key)


def _partner(stat_id: str, gd: GameData) -> str | None:
    """The maximum half of an added-damage pair, given its minimum."""
    if "minimum_added" not in stat_id:
        return None
    other = stat_id.replace("minimum_added", "maximum_added")
    return other if gd.knows_stat(other) else None


def _stat_row(item: Item, stat_id: str, position: int, weight: float, level: int,
              gd: GameData, bare: bool) -> Row:
    if stat_id in PSEUDO:
        label, parts, ref_stat, ref_mult = PSEUDO[stat_id]
        val = sum(item.stat(s, bare) * mult for s, mult in parts)
    elif gd.knows_stat(stat_id) and _partner(stat_id, gd):
        # "Adds X to Y": the guide names the minimum; judge the average of the pair.
        other = _partner(stat_id, gd)
        label = gd.stat_text(stat_id)
        val = (item.stat(stat_id, bare) + item.stat(other, bare)) / 2
        if item.base is None:
            return Row(label, position, weight, val, None, False, stat_id)
        tops = [gd.top_roll(s, item.base, level) or gd.first_roll(s, item.base) for s in (stat_id, other)]
        if not all(tops):
            return Row(label, position, weight, val, 0 if not val else None, not val, stat_id)
        return Row(label, position, weight, val, max(0.0, min(1.0, val / (sum(tops) / 2))), True, stat_id)
    elif gd.knows_stat(stat_id):
        label, ref_stat, ref_mult = gd.stat_text(stat_id), stat_id, 1
        val = item.stat(stat_id, bare)
    else:
        return Row(f"{stat_id} (no rule)", position, weight, None, None, False, stat_id)
    if item.base is None:
        return Row(label, position, weight, val, None, False, stat_id)
    ref = gd.top_roll(ref_stat, item.base, level) or gd.first_roll(ref_stat, item.base)
    if not ref:
        # Nothing to judge when the item lacks a stat it could never roll.
        return Row(label, position, weight, val, 0 if not val else None, not val, stat_id)
    return Row(label, position, weight, val, max(0.0, min(1.0, val / (ref * ref_mult))), True, stat_id)


def score(item: Item, spec: SlotSpec, level: int, gd: GameData, cfg: Config,
          bare: bool = True) -> SlotScore:
    rows: list[Row] = []
    groups: dict[str, Row] = {}
    used: set[str] = set()
    for index, guide_id in enumerate(spec.priorities):
        weight = cfg.decay ** index
        key = derive.group_of(guide_id)
        if key and _collapses(item, key):
            if key in groups:
                groups[key].weight += weight
                continue
            row = _computed_row(item, key, index + 1, weight, level, gd, bare)
            groups[key] = row
            used.update(_FEEDS[key])
        elif key and guide_id.startswith("filters."):
            # A weapon or defence number asked of an item that has none: nothing to score,
            # unless the base is unknown, in which case it cannot be judged at all.
            known = item.base is not None
            row = Row(derive.LABELS[key], index + 1, weight, 0 if known else None,
                      0 if known else None, known, key)
        else:
            row = _stat_row(item, guide_id, index + 1, weight, level, gd, bare)
            used.add(guide_id)
            used.add(guide_id.replace("minimum_added", "maximum_added"))
            used.update(s for s, _ in PSEUDO.get(guide_id, ("", ()))[1])
        rows.append(row)
    total = sum(r.weight * r.norm for r in rows if r.evaluated)
    unrecognised = [m.text for m in item.mods if m.kind == "unrecognised"]
    unranked = [m.text for m in item.mods
                if m.kind not in ("rune", "unrecognised") and m.stats
                and not any(s in used for s, _ in m.stats)]
    partial = bool(unrecognised) or any(not r.evaluated for r in rows)
    return SlotScore(rows, total, partial, unranked, unrecognised)


_DAMAGE_KEYS = ("pdps", "edps")


def _damage(score_: SlotScore) -> float | None:
    """The weapon damage number the guide ranks first, if that is what it ranks first."""
    first = score_.rows[0] if score_.rows else None
    return first.value if first and first.key in _DAMAGE_KEYS and first.evaluated else None


def verdict(new: SlotScore, old: SlotScore, cfg: Config) -> Verdict:
    # A weapon is its damage. The other rows are each measured against the best roll of
    # that one mod, which says how good the roll is, not how much it is worth beside
    # damage; so they only settle the verdict between weapons of about the same damage.
    ours, theirs = _damage(new), _damage(old)
    if ours is not None and theirs:
        pct = (ours - theirs) / theirs * 100
        if abs(pct) > cfg.sidegrade_pct:
            return Verdict("UPGRADE" if pct > 0 else "WORSE", pct)
    if old.total == 0:
        return Verdict("UPGRADE", None) if new.total > 0 else Verdict("SIDEGRADE", 0)
    pct = (new.total - old.total) / old.total * 100
    if abs(pct) <= cfg.sidegrade_pct:
        return Verdict("SIDEGRADE", pct)
    return Verdict("UPGRADE" if pct > 0 else "WORSE", pct)
