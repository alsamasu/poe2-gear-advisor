"""Local snapshot of the game's item data: bases, mod tiers, and mod display text."""
import json
import re
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import passives

SOURCE = "https://repoe-fork.github.io/poe2/"
FILES = ("base_items.min.json", "mods.min.json", "item_classes.min.json", "passive_tree.min.json",
         "skill_gems.min.json")
# Files kept under another name than the source publishes them under.
_REMOTE = {"passive_tree.min.json": "passive_skill_trees/Default.min.json"}

_NUM = r"\d+(?:\.\d+)?"
_RANGE = re.compile(rf"\((-?{_NUM})-(-?{_NUM})\)")
_NUMBER = re.compile(_NUM)
_TOKEN = re.compile(rf"\((-?{_NUM})-(-?{_NUM})\)|{_NUM}")
_MARKUP = re.compile(r"\[(?:[^\]|]*\|)?([^\]]*)\]")
_ATTR_TAG = re.compile(r"^(?:str|dex|int)(?:_(?:str|dex|int))*_(?:armour|shield)$")
_ARMOUR_KEYS = ("armour", "evasion", "energy_shield")


@dataclass(frozen=True)
class Base:
    id: str
    name: str
    item_class: str
    drop_level: int
    tags: tuple[str, ...]
    properties: dict[str, float] = field(compare=False, default_factory=dict)
    domain: str = "item"
    implicits: tuple[str, ...] = ()
    release_state: str = "released"


@dataclass(frozen=True)
class _Tier:
    required_level: int
    max: float
    domain: str
    spawn_weights: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class _Template:
    pattern: re.Pattern
    ids: tuple[str, ...]
    scales: tuple[float, ...]
    fixed: tuple[float, ...]   # values for stats the text carries no number for
    mod: str
    affix: str | None = None


def plain(text: str) -> str:
    """Drop the game's [Tag|Shown] markup, keeping the shown word."""
    return _MARKUP.sub(r"\1", text)


def skeleton(text: str) -> str:
    return _NUMBER.sub("#", _RANGE.sub("#", text))


def _spawnable(weights: tuple[tuple[str, int], ...], tags: tuple[str, ...]) -> bool:
    for tag, weight in weights:
        if tag in tags:
            return weight > 0
    return False


def _line_template(line: str, stats: list[dict], mod: str, affix: str | None) -> _Template | None:
    """Regex for one display line plus the stats its numbers stand for.

    Every number on the line is a value when there are no more numbers than stats, so a
    fixed "1" beside a rolled range ("Adds 1 to (4-6)") is read too. With more numbers than
    stats, only the rolled ranges are values and the rest is wording ("per 10 Spirit")."""
    # A stat fixed at zero has no number on the line.
    valued = [s for s in stats if s["min"] or s["max"]] or list(stats)
    stats = valued + [s for s in stats if s not in valued]
    tokens = list(_TOKEN.finditer(line))
    if len(tokens) > len(valued):
        tokens = [t for t in tokens if t.group(2) is not None]
        if len(tokens) > len(valued):
            return None
    parts, shown_max, pos = [], [], 0
    for m in tokens:
        parts.append(re.escape(line[pos:m.start()]))
        parts.append(rf"(-?{_NUM})")
        shown_max.append(float(m.group(2)) if m.group(2) is not None else float(m.group()))
        pos = m.end()
    parts.append(re.escape(line[pos:]))
    scales = []
    for shown, stat in zip(shown_max, stats):
        scales.append(stat["max"] / shown if shown and stat["max"] else 1.0)
    ids = tuple(s["id"] for s in stats)
    fixed = tuple(float(s["min"]) for s in stats[len(shown_max):])
    return _Template(re.compile("".join(parts)), ids, tuple(scales), fixed, mod, affix)


@dataclass(frozen=True)
class Match:
    stats: list[tuple[str, float]]
    affix: str | None   # prefix | suffix, for mods that are rolled affixes


class GameData:
    passives: "passives.Tree | None" = None   # the passive tree, when its file is present
    gems: dict[str, dict] = {}                # gem id -> attribute requirement weights

    def __init__(self, bases: dict[str, Base], mods: dict[str, dict],
                 classes: dict[str, dict] | None = None):
        self._bases = bases
        self._class_ids = {c.get("name"): key for key, c in (classes or {}).items() if c.get("name")}
        self._by_name: dict[str, Base] = {}
        for base in bases.values():
            current = self._by_name.get(base.name)
            if current is None or (not self._droppable(current) and self._droppable(base)):
                self._by_name[base.name] = base
        self._tiers: dict[str, list[_Tier]] = {}
        self._templates: dict[str, list[_Template]] = {}
        self._texts: dict[str, str] = {}
        self._stats: set[str] = set()
        self._scales: dict[str, float] = {}
        self._index_mods(mods)

    @classmethod
    def load(cls, directory: Path) -> "GameData":
        raw_bases = json.loads((directory / "base_items.min.json").read_text())
        mods = json.loads((directory / "mods.min.json").read_text())
        bases = {}
        for key, b in raw_bases.items():
            props = {}
            for name, value in (b.get("properties") or {}).items():
                if isinstance(value, dict):
                    value = value.get("max")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    props[name] = float(value)
            bases[key] = Base(key, b.get("name", ""), b.get("item_class", ""), b.get("drop_level", 0),
                              tuple(b.get("tags", [])), props, b.get("domain", "item"),
                              tuple(b.get("implicits", [])), b.get("release_state", "released"))
        classes_file = directory / "item_classes.min.json"
        classes = json.loads(classes_file.read_text()) if classes_file.is_file() else None
        data = cls(bases, mods, classes)
        data.passives = passives.Tree.load(directory / passives.FILE)
        try:
            gems = json.loads((directory / "skill_gems.min.json").read_text())
        except (OSError, ValueError):
            gems = {}
        data.gems = {key: g.get("requirement_weights") or {} for key, g in gems.items()}
        return data

    def _index_mods(self, mods: dict[str, dict]) -> None:
        multi = []
        for key, m in mods.items():
            if m.get("domain") not in ("item", "flask"):
                continue
            stats = m.get("stats") or []
            self._stats.update(s["id"] for s in stats)
            if m.get("generation_type") in ("prefix", "suffix"):
                weights = tuple((w["tag"], w["weight"]) for w in m.get("spawn_weights", []))
                for s in stats:
                    self._tiers.setdefault(s["id"], []).append(
                        _Tier(m.get("required_level", 0), s["max"], m["domain"], weights))
            text = m.get("text")
            if not text or not stats:
                continue
            lines = plain(text).split("\n")
            affix = m["generation_type"] if m.get("generation_type") in ("prefix", "suffix") else None
            if len(lines) == 1:
                self._add_template(lines[0], stats, key, affix)
            else:
                multi.append((key, lines, stats, affix))
        # A line of a multi-line mod usually also exists as a mod of its own; whatever
        # one line is left over takes the stats the others did not explain.
        for key, lines, stats, affix in multi:
            remaining = list(stats)
            unknown = []
            for line in lines:
                left = {s["id"] for s in remaining}
                known = next((t for t in self._templates.get(skeleton(line), ())
                              if left.issuperset(t.ids)), None)
                if known:
                    remaining = [s for s in remaining if s["id"] not in known.ids]
                else:
                    unknown.append(line)
            if len(unknown) == 1 and remaining:
                self._add_template(unknown[0], remaining, key, affix)

    def _add_template(self, line: str, stats: list[dict], mod: str, affix: str | None) -> None:
        template = _line_template(line, stats, mod, affix)
        if template is None:
            return
        bucket = self._templates.setdefault(skeleton(line), [])
        if not any(t.pattern.pattern == template.pattern.pattern and t.ids == template.ids
                   for t in bucket):
            bucket.append(template)
        for stat, scale in zip(stats, template.scales):
            self._scales.setdefault(stat["id"], scale)
        for stat in stats:
            self._texts.setdefault(stat["id"], skeleton(line).lstrip("+"))

    @staticmethod
    def _droppable(base: Base) -> bool:
        return (base.release_state == "released" and "Unique" not in base.id
                and "not_for_sale" not in base.tags and "runeforged" not in base.tags)

    def base_by_id(self, base_id: str) -> Base | None:
        return self._bases.get(base_id)

    def base_by_name(self, name: str) -> Base | None:
        return self._by_name.get(name)

    def base_names(self) -> list[str]:
        return list(self._by_name)

    def family(self, base: Base) -> list[Base]:
        """Bases a player could swap this one for: same class and, for armour, same attribute type."""
        attrs = {t for t in base.tags if _ATTR_TAG.match(t)}
        return [b for b in self._bases.values()
                if b.item_class == base.item_class and self._droppable(b)
                and {t for t in b.tags if _ATTR_TAG.match(t)} == attrs]

    @staticmethod
    def base_power(base: Base) -> float:
        p = base.properties
        if p.get("attack_time"):
            return (p.get("physical_damage_min", 0) + p.get("physical_damage_max", 0)) / 2 * 1000 / p["attack_time"]
        return sum(p.get(k, 0) for k in _ARMOUR_KEYS)

    def best_base(self, base: Base, level: int) -> Base:
        options = [b for b in self.family(base) if b.drop_level <= level and self.base_power(b) > 0]
        if not options:
            return base
        return max(options, key=lambda b: (self.base_power(b), b.drop_level))

    def best_per_family(self, base: Base, level: int) -> list[Base]:
        """The strongest base at this level of each attribute type, for this kind of item."""
        groups: dict[frozenset, Base] = {}
        for b in self._bases.values():
            if b.item_class != base.item_class or not self._droppable(b) or b.drop_level > level \
                    or self.base_power(b) <= 0:
                continue
            attrs = frozenset(t for t in b.tags if _ATTR_TAG.match(t))
            held = groups.get(attrs)
            if held is None or (self.base_power(b), b.drop_level) > (self.base_power(held), held.drop_level):
                groups[attrs] = b
        return list(groups.values()) or [base]

    def top_roll(self, stat_id: str, base: Base, level: int) -> float | None:
        rolls = [t.max for t in self._tiers.get(stat_id, ())
                 if t.required_level <= level and t.domain == base.domain
                 and _spawnable(t.spawn_weights, base.tags)]
        return max(rolls) if rolls else None

    def first_roll(self, stat_id: str, base: Base) -> float | None:
        """Best roll of the earliest tier of a stat this base can ever get."""
        tiers = [t for t in self._tiers.get(stat_id, ())
                 if t.domain == base.domain and _spawnable(t.spawn_weights, base.tags)]
        if not tiers:
            return None
        lowest = min(t.required_level for t in tiers)
        return max(t.max for t in tiers if t.required_level == lowest)

    def knows_stat(self, stat_id: str) -> bool:
        return stat_id in self._stats

    def shown(self, stat_id: str, raw: float) -> float:
        """A raw stat value in the units the game displays (leech 550 -> 5.5)."""
        return round(raw / self._scales.get(stat_id, 1.0), 4)

    def stat_text(self, stat_id: str) -> str:
        return self._texts.get(stat_id, stat_id)

    def class_id(self, display_name: str) -> str | None:
        """The data's item class for the name the game shows ("Daggers" -> "Dagger")."""
        return self._class_ids.get(display_name)

    def match_line(self, text: str, base: Base | None) -> list[tuple[str, float]] | None:
        found = self.match(text, base)
        return found.stats if found else None

    def match(self, text: str, base: Base | None) -> Match | None:
        text = text.strip()
        hits = []
        for template in self._templates.get(skeleton(text), ()):
            m = template.pattern.fullmatch(text)
            if m:
                hits.append((template, m))
        if not hits:
            return None
        template, m = hits[0]
        if base is not None:
            for candidate in hits:
                on_base = candidate[0].mod in base.implicits or any(
                    self.top_roll(i, base, 100) is not None for i in candidate[0].ids)
                if on_base:
                    template, m = candidate
                    break
        # Stats are whole numbers; a line shown in other units (per second for per
        # minute, percent for hundredths) is rounded back onto them.
        values = [float(g) if scale == 1.0 else float(round(float(g) * scale))
                  for g, scale in zip(m.groups(), template.scales)]
        values += list(template.fixed)
        return Match([(i, round(v, 4)) for i, v in zip(template.ids, values)], template.affix)


def _http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def update_data(dest: Path, fetch: Callable[[str], bytes] = _http_get) -> None:
    """Download a fresh snapshot. Nothing is written unless every file arrives."""
    fetched = {name: fetch(SOURCE + _REMOTE.get(name, name)) for name in FILES}
    for content in fetched.values():
        json.loads(content)
    dest.mkdir(parents=True, exist_ok=True)
    for name, content in fetched.items():
        tmp = dest / (name + ".part")
        tmp.write_bytes(content)
    for name in fetched:
        (dest / (name + ".part")).replace(dest / name)
