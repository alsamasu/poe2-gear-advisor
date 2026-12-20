"""A guide reduced to what the advisor needs: level brackets of ranked stats per slot."""
import json
from dataclasses import asdict, dataclass, field


@dataclass
class ExampleItem:
    base_id: str
    ilvl: int
    rarity: str
    stats: dict[str, float] = field(default_factory=dict)
    properties: dict[str, float] = field(default_factory=dict)


@dataclass
class SlotSpec:
    priorities: list[str] = field(default_factory=list)
    example: ExampleItem | None = None
    notes: str = ""
    inherited_from: str | None = None


@dataclass
class Bracket:
    profile: str
    name: str
    min_level: int | None
    slots: dict[str, SlotSpec] = field(default_factory=dict)


@dataclass
class Build:
    id: str
    name: str
    source_url: str
    date: str
    brackets: list[Bracket] = field(default_factory=list)
    cls: str = ""   # the class the guide is written for, e.g. "Shadow"

    def bracket_for(self, level: int | None, pinned: str | None = None) -> Bracket | None:
        if pinned:
            for b in self.brackets:
                if b.name == pinned:
                    return b
            names = ", ".join(b.name for b in self.brackets)
            raise ValueError(f"no bracket named {pinned!r} in this build (have: {names})")
        if level is None:
            return None
        usable = [b for b in self.brackets if b.min_level is not None and b.min_level <= level]
        return max(usable, key=lambda b: b.min_level) if usable else None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=1)

    @classmethod
    def from_json(cls, text: str) -> "Build":
        raw = json.loads(text)
        brackets = []
        for b in raw["brackets"]:
            slots = {}
            for slot, s in b["slots"].items():
                example = ExampleItem(**s["example"]) if s["example"] else None
                slots[slot] = SlotSpec(s["priorities"], example, s["notes"], s["inherited_from"])
            brackets.append(Bracket(b["profile"], b["name"], b["min_level"], slots))
        return cls(raw["id"], raw["name"], raw["source_url"], raw["date"], brackets, raw.get("cls", ""))
