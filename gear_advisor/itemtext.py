"""The game's item copy text -> Item."""
import re

from .gamedata import GameData
from .model import Item, Mod

_SEPARATOR = re.compile(r"^-{4,}\s*$")
_NUM = r"\d+(?:\.\d+)?"
_RANGE_NOTE = re.compile(rf"(?<=\d)\({_NUM}-{_NUM}\)")          # 64(50-64) in the detailed copy
_TAG = re.compile(r"\s*\((implicit|rune|enchant|crafted|fractured|desecrated|augmented)\)\s*$")
_HEADER = re.compile(r'^\{\s*(?P<what>[A-Za-z ]*?)Modifier(?:\s+"(?P<name>[^"]*)")?'
                     r"(?:\s+\(Tier:\s*(?P<tier>\d+)\))?.*\}\s*$")
_PROPERTY = re.compile(r"^(?P<key>[A-Za-z ]+):\s*(?P<value>.*)$")
_TAGGED_PAIR = re.compile(rf"({_NUM})-({_NUM})(?:\s*\(([a-z]+)\))?")
_ELEMENTS = ("fire", "cold", "lightning", "chaos")
_DAMAGE = {"Physical Damage": "physical", "Fire Damage": "fire", "Cold Damage": "cold",
           "Lightning Damage": "lightning", "Chaos Damage": "chaos", "Elemental Damage": "fire"}
_SCALAR = {"Critical Hit Chance": "critical_strike_chance", "Attacks per Second": "attacks_per_second",
           "Armour": "armour", "Evasion Rating": "evasion", "Energy Shield": "energy_shield"}
_KIND = {"implicit": "implicit", "rune": "rune", "enchant": "enchant"}
_STATUS = {"Corrupted", "Unidentified", "Mirrored", "Split", "Sanctified"}


def _sections(text: str) -> list[list[str]]:
    sections, current = [], []
    for line in text.replace("\r\n", "\n").split("\n"):
        if _SEPARATOR.match(line):
            sections.append(current)
            current = []
        elif line.strip():
            current.append(line.strip())
    sections.append(current)
    return [s for s in sections if s]


def _base_name(names: list[str], rarity: str, gd: GameData) -> str:
    if rarity in ("rare", "unique") and len(names) >= 2:
        return names[-1]
    # Magic names wrap the base in a prefix and suffix; pick the longest base name inside.
    name = names[-1] if names else ""
    found = [b for b in gd.base_names() if b and b in name]
    return max(found, key=len) if found else name


def _read_properties(section: list[str], props: dict[str, float]) -> dict[str, str]:
    """Fill numeric properties; return the remaining key: value lines."""
    other = {}
    for line in section:
        m = _PROPERTY.match(line)
        if not m:
            continue
        key, value = m["key"].strip(), m["value"]
        if key in _DAMAGE:
            # "Elemental Damage: 27-36 (fire), 9-13 (cold)" names the element after each range.
            for low, high, tag in _TAGGED_PAIR.findall(value):
                element = tag if tag in _ELEMENTS else _DAMAGE[key]
                props[f"{element}_damage_min"] = props.get(f"{element}_damage_min", 0) + float(low)
                props[f"{element}_damage_max"] = props.get(f"{element}_damage_max", 0) + float(high)
        elif key in _SCALAR:
            number = re.search(_NUM, value)
            if number:
                props[_SCALAR[key]] = float(number.group())
        else:
            other[key] = value
    return other


def _mods(section: list[str], default_kind: str, base, gd: GameData) -> list[Mod]:
    mods = []
    affix, tier, header_kind = None, None, None
    for line in section:
        header = _HEADER.match(line)
        if header:
            what = header["what"].strip().lower()
            # "Fractured Suffix" and "Desecrated Prefix" are still a suffix and a prefix.
            affix = next((side for side in ("prefix", "suffix") if side in what.split()), None)
            tier = int(header["tier"]) if header["tier"] else None
            header_kind = "implicit" if "implicit" in what else None
            continue
        kind = header_kind or default_kind
        tag = _TAG.search(line)
        if tag:
            kind = _KIND.get(tag.group(1), kind)
            line = line[:tag.start()]
        line = _RANGE_NOTE.sub("", line).strip()
        if not line or line in _STATUS:
            continue
        found = gd.match(line, base)
        if found is None:
            mods.append(Mod(line, [], "unrecognised", affix, tier))
        elif kind == "explicit":
            # The plain copy does not say prefix or suffix; the mod data does.
            mods.append(Mod(line, found.stats, kind, affix or found.affix, tier))
        else:
            mods.append(Mod(line, found.stats, kind))
    return mods


def _is_tagged(section: list[str]) -> bool:
    return any(_TAG.search(line) and _TAG.search(line).group(1) in _KIND for line in section) or \
        any("implicit" in (_HEADER.match(line)["what"].lower()) for line in section if _HEADER.match(line))


def parse_item(text: str | None, gd: GameData) -> Item | None:
    if not text:
        return None
    sections = _sections(text)
    if not sections or not sections[0][0].startswith("Item Class:"):
        return None
    head = sections[0]
    class_text = head[0].split(":", 1)[1].strip()
    rarity = "normal"
    names = []
    for line in head[1:]:
        if line.startswith("Rarity:"):
            rarity = line.split(":", 1)[1].strip().lower()
        elif not line.startswith("You cannot use this item"):
            names.append(line)
    base_name = _base_name(names, rarity, gd)
    base = gd.base_by_name(base_name)

    props: dict[str, float] = {}
    quality, sockets, ilvl = 0, 0, None
    mods: list[Mod] = []
    after_level = False
    explicit_done = False
    for section in sections[1:]:
        if not after_level:
            other = _read_properties(section, props)
            if "Quality" in other:
                number = re.search(r"\d+", other["Quality"])
                quality = int(number.group()) if number else 0
            if "Sockets" in other:
                sockets = len(other["Sockets"].split())
            if "Item Level" in other:
                number = re.search(r"\d+", other["Item Level"])
                ilvl = int(number.group()) if number else None
                after_level = True
            continue
        if all(line in _STATUS for line in section):
            continue
        if _is_tagged(section):
            mods += _mods(section, "implicit", base, gd)
        elif not explicit_done and rarity != "normal":
            # The first untagged section after the item level holds the explicit mods;
            # later ones are flavour or help text.
            mods += _mods(section, "explicit", base, gd)
            explicit_done = True
    return Item(item_class=base.item_class if base else class_text, rarity=rarity,
                name=names[0] if names else base_name, base_name=base_name, base=base, ilvl=ilvl,
                quality=quality, sockets=sockets, properties=props, mods=mods, raw=text,
                identified=not any(section == ["Unidentified"] for section in sections))
