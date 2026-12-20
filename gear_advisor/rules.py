"""Crafting advice and gear targets written down from a guide's prose, as data."""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import derive
from .build import SlotSpec
from .model import Item

_RARITIES = ("normal", "magic", "rare")
_SIMPLE = _RARITIES + ("open_prefix", "open_suffix", "base_better")
_AFFIX_LIMIT = {"magic": 1, "rare": 3}
_RULE_KEYS = {"min_level", "max_level", "slots", "when", "advice"}
_TARGET_KEYS = {"text", "min_level", "slots", "stats"}


@dataclass
class Rule:
    when: list[str]
    advice: str
    min_level: int = 1
    max_level: int = 100
    slots: list[str] | None = None


@dataclass
class Target:
    text: str
    stats: list[str]
    slots: list[str] | None = None
    min_level: int = 1


@dataclass
class RuleSet:
    rules: list[Rule] = field(default_factory=list)
    targets: list[Target] = field(default_factory=list)


def _check_condition(cond: str, where: str) -> None:
    if cond in _SIMPLE:
        return
    name, _, arg = cond.partition(":")
    if name == "ranked_prefix" and arg.isdigit() and int(arg) > 0:
        return
    raise ValueError(f"{where}: unknown condition {cond!r}")


def load(path: Path) -> RuleSet:
    if not path.is_file():
        return RuleSet()
    raw = tomllib.loads(path.read_text())
    out = RuleSet()
    for n, r in enumerate(raw.get("rule", []), 1):
        where = f"{path.name} rule {n}"
        extra = sorted(set(r) - _RULE_KEYS)
        if extra or "when" not in r or "advice" not in r:
            raise ValueError(f"{where}: needs 'when' and 'advice'; unknown keys: {', '.join(extra) or 'none'}")
        for cond in r["when"]:
            _check_condition(cond, where)
        out.rules.append(Rule(list(r["when"]), r["advice"], r.get("min_level", 1),
                              r.get("max_level", 100), r.get("slots")))
    for n, t in enumerate(raw.get("target", []), 1):
        extra = sorted(set(t) - _TARGET_KEYS)
        if extra or "text" not in t or "stats" not in t:
            raise ValueError(f"{path.name} target {n}: needs 'text' and 'stats'; unknown keys: "
                             f"{', '.join(extra) or 'none'}")
        out.targets.append(Target(t["text"], list(t["stats"]), t.get("slots"), t.get("min_level", 1)))
    return out


def _ranked_ids(spec: SlotSpec, n: int) -> set[str]:
    """The top n guide entries, widened to every stat that feeds the same computed number."""
    ids: set[str] = set()
    for guide_id in spec.priorities[:n]:
        ids.add(guide_id)
        group = derive.group_of(guide_id)
        if group:
            ids.update(derive.COMPUTED[group])
    return ids


def _affixes(item: Item) -> list:
    return [m for m in item.mods if m.kind == "explicit"]


def _open(item: Item, affix: str) -> bool:
    limit = _AFFIX_LIMIT.get(item.rarity)
    mods = _affixes(item)
    if limit is None or any(m.affix is None for m in mods):
        return False
    return sum(1 for m in mods if m.affix == affix) < limit


def _holds(cond: str, item: Item, spec: SlotSpec, base_better: bool) -> bool:
    if cond in _RARITIES:
        return item.rarity == cond
    if cond == "open_prefix":
        return _open(item, "prefix")
    if cond == "open_suffix":
        return _open(item, "suffix")
    if cond == "base_better":
        return base_better
    ranked = _ranked_ids(spec, int(cond.partition(":")[2]))
    # Without the detailed copy the affix side is unknown; such a mod may be a prefix.
    return any(m.affix in ("prefix", None) and any(s in ranked for s, _ in m.stats)
               for m in _affixes(item))


def advice(ruleset: RuleSet, item: Item, slot: str, spec: SlotSpec, level: int,
           base_better: bool) -> list[str]:
    return [r.advice for r in ruleset.rules
            if r.min_level <= level <= r.max_level and (r.slots is None or slot in r.slots)
            and all(_holds(c, item, spec, base_better) for c in r.when)]
