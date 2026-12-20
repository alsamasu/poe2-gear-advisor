"""What the character is wearing, as recorded by the player, kept per character."""
import json
import re
from pathlib import Path

from .build import Bracket
from .gamedata import GameData
from .model import Item

# Slots by item class, for classes a bracket may list only once or not at all.
_STATIC = {
    "Ring": ["Ring", "Ring2"], "Amulet": ["Amulet"], "Belt": ["Belt"], "Helmet": ["Helm"],
    "Body Armour": ["BodyArmour"], "Gloves": ["Gloves"], "Boots": ["Boots"],
}
_REMARK_WINDOW = 2.0


def slots_for(item: Item, bracket: Bracket, gd: GameData) -> list[str]:
    """Slots of this build the item could go in; empty when the build has no use for it."""
    # An item whose base is newer than the data still names its class in the copied text.
    cls = item.base.item_class if item.base is not None else gd.class_id(item.item_class)
    if cls is None:
        return []
    slots = []
    for slot, spec in bracket.slots.items():
        example = gd.base_by_id(spec.example.base_id) if spec.example else None
        if example is not None and example.item_class == cls:
            slots.append(slot)
    if slots or cls in _STATIC:
        slots += [s for s in _STATIC.get(cls, []) if s not in slots]
    return slots


class EquippedStore:
    def __init__(self, directory: Path, character: str, gd: GameData):
        safe = re.sub(r"[^\w.-]", "_", character).strip(".") or "unknown"
        self._path = directory / "equipped" / f"{safe}.json"
        self._gd = gd
        self._slots: dict[str, dict] = {}
        if self._path.is_file():
            self._slots = json.loads(self._path.read_text())
        self._last: dict | None = None   # the previous mark, for the press-again-to-move gesture

    def get(self, slot: str) -> tuple[Item, float] | None:
        entry = self._slots.get(slot)
        if entry is None:
            return None
        return Item.from_json(entry["item"], self._gd), entry["time"]

    def all(self) -> dict[str, tuple[Item, float]]:
        return {slot: self.get(slot) for slot in self._slots}

    def mark(self, item: Item, slots: list[str], now: float) -> str | None:
        """Record the item as worn. Pressing again within two seconds moves it to the next
        slot it fits, putting back whatever the first press displaced."""
        if not slots:
            return None
        index = 0
        last = self._last
        again = (last is not None and last["raw"] == item.to_json() and last["slots"] == slots
                 and now - last["time"] < _REMARK_WINDOW)
        if again:
            if last["displaced"] is None:
                self._slots.pop(slots[last["index"]], None)
            else:
                self._slots[slots[last["index"]]] = last["displaced"]
            index = (last["index"] + 1) % len(slots)
        slot = slots[index]
        self._last = {"raw": item.to_json(), "slots": slots, "time": now, "index": index,
                      "displaced": self._slots.get(slot)}
        self._slots[slot] = {"item": item.to_json(), "time": now}
        self._save()
        return slot

    def put(self, item: Item, slot: str, now: float) -> None:
        """Record the item as worn in exactly this slot. An item sits in one slot only,
        so a copy of it recorded elsewhere is dropped."""
        text = item.to_json()
        for other in [s for s, v in self._slots.items() if v["item"] == text and s != slot]:
            del self._slots[other]
        self._slots[slot] = {"item": text, "time": now}
        self._last = None
        self._save()

    def find(self, item: Item) -> str | None:
        """The slot this exact item is recorded in, if any."""
        text = item.to_json()
        return next((s for s, v in self._slots.items() if v["item"] == text), None)

    def remove(self, slot: str) -> None:
        if self._slots.pop(slot, None) is not None:
            self._save()

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".part")
        tmp.write_text(json.dumps(self._slots))
        tmp.replace(self._path)
