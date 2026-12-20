"""An item as read from the game's copy text."""
import json
from dataclasses import dataclass, field

from .gamedata import Base, GameData


@dataclass
class Mod:
    text: str
    stats: list[tuple[str, float]] = field(default_factory=list)
    kind: str = "explicit"   # explicit | implicit | rune | enchant | unrecognised
    affix: str | None = None  # prefix | suffix, when the detailed copy says
    tier: int | None = None


@dataclass
class Item:
    item_class: str
    rarity: str
    name: str
    base_name: str
    base: Base | None
    ilvl: int | None
    quality: int
    sockets: int
    properties: dict[str, float] = field(default_factory=dict)
    mods: list[Mod] = field(default_factory=list)
    raw: str = ""
    identified: bool = True

    def stat(self, stat_id: str, bare: bool) -> float:
        """Total of one stat over the item's mods; bare leaves out what runes add."""
        return sum(value for m in self.mods if not (bare and m.kind == "rune")
                   for sid, value in m.stats if sid == stat_id)

    def to_json(self) -> str:
        return json.dumps({
            "item_class": self.item_class, "rarity": self.rarity, "name": self.name,
            "base_name": self.base_name, "base_id": self.base.id if self.base else None,
            "ilvl": self.ilvl, "quality": self.quality, "sockets": self.sockets,
            "properties": self.properties, "raw": self.raw, "identified": self.identified,
            "mods": [{"text": m.text, "stats": m.stats, "kind": m.kind, "affix": m.affix,
                      "tier": m.tier} for m in self.mods],
        })

    @classmethod
    def from_json(cls, text: str, gd: GameData) -> "Item":
        d = json.loads(text)
        mods = [Mod(m["text"], [(s, v) for s, v in m["stats"]], m["kind"], m["affix"], m["tier"])
                for m in d["mods"]]
        base = gd.base_by_id(d["base_id"]) if d["base_id"] else None
        return cls(d["item_class"], d["rarity"], d["name"], d["base_name"], base, d["ilvl"],
                   d["quality"], d["sockets"], d["properties"], mods, d["raw"],
                   d.get("identified", True))
