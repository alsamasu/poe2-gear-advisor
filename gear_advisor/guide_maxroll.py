"""Maxroll build guide -> Build. The guide page embeds a planner profile served as public JSON."""
import json
import re
import urllib.request
from pathlib import Path
from typing import Callable

from .build import Bracket, Build, ExampleItem, SlotSpec

PROFILE_URL = "https://planners.maxroll.gg/profiles/poe2/{id}"
_PROFILE_ATTR = re.compile(r'data-poe2-profile="([A-Za-z0-9]+)"')


def _http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def profile_id_from_html(html: str) -> str:
    m = _PROFILE_ATTR.search(html)
    if not m:
        raise ValueError("no Maxroll planner found on that page")
    return m.group(1)


def _notes_text(slot_meta: dict) -> str:
    root = (slot_meta.get("notes") or {}).get("root") or {}

    def text_of(node: dict) -> str:
        return node.get("text", "") + "".join(text_of(c) for c in node.get("children", []))

    paragraphs = (text_of(p).strip() for p in root.get("children", []))
    return "\n".join(p for p in paragraphs if p)


def _example(item: dict | None) -> ExampleItem | None:
    if not item:
        return None
    stats: dict[str, float] = {}
    for group in (item.get("stats") or {}).values():
        for stat_id, value in group.items():
            stats[stat_id] = stats.get(stat_id, 0) + value
    return ExampleItem(item["base"], item.get("ilvl", 0), item.get("rarity", ""),
                       stats, dict(item.get("properties") or {}))


def _min_level(variant: dict) -> int | None:
    meta = variant.get("buildMetadata") or {}
    if meta.get("minLevel") is not None:
        return int(meta["minLevel"])
    # Only a "Level N" label counts; "Set 1" is a name, not a level.
    m = re.search(r"\blevel\s*(\d+)", variant.get("name", ""), re.IGNORECASE)
    return int(m.group(1)) if m else None


def _inherit(brackets: list[Bracket]) -> None:
    """Give a slot with no ranked list the list of the nearest bracket that has one."""
    own = {(b.name, slot) for b in brackets for slot, s in b.slots.items() if s.priorities}
    for b in brackets:
        if b.min_level is None:
            continue
        for slot, spec in b.slots.items():
            if spec.priorities:
                continue
            donors = [d for d in brackets
                      if d.min_level is not None and (d.name, slot) in own]
            if not donors:
                continue
            donor = min(donors, key=lambda d: (abs(d.min_level - b.min_level), d.min_level))
            spec.priorities = list(donor.slots[slot].priorities)
            spec.inherited_from = donor.name


def normalize(profile: dict, source_url: str) -> Build:
    data = profile["data"]
    if isinstance(data, str):
        data = json.loads(data)
    items = data.get("items", {})
    brackets: list[Bracket] = []
    for prof in data.get("profiles", []):
        group: list[Bracket] = []
        for variant in prof["equipment"]["variants"]:
            item_ids = variant.get("items") or {}
            meta = variant.get("slotMetadata") or {}
            prio = variant.get("priority") or {}
            slots: dict[str, SlotSpec] = {}
            for slot in list(item_ids) + [s for s in list(meta) + list(prio) if s not in item_ids]:
                if slot in slots:
                    continue
                ranked = prio.get(slot) or {}
                entries = (ranked.get("required") or []) + (ranked.get("optional") or [])
                slots[slot] = SlotSpec(
                    priorities=[e["id"] for e in entries],
                    example=_example(items.get(str(item_ids[slot]))) if slot in item_ids else None,
                    notes=_notes_text(meta.get(slot) or {}),
                )
            group.append(Bracket(prof["name"], variant["name"], _min_level(variant), slots))
        _inherit(group)
        brackets.extend(group)
    # Maxroll names the class with an ascendancy number ("Shadow1").
    cls = re.sub(r"\d+$", "", str(profile.get("class") or ""))
    return Build(profile["id"], profile.get("name", ""), source_url, profile.get("date", ""), brackets, cls)


def import_url(url: str, dest_dir: Path,
               fetch: Callable[[str], bytes] = _http_get) -> tuple[Build, bool]:
    """Fetch a guide and write <id>.build.json and <id>.raw.json. The bool says the guide's
    date differs from the previously imported copy."""
    profile_id = profile_id_from_html(fetch(url).decode("utf-8", "replace"))
    raw = fetch(PROFILE_URL.format(id=profile_id))
    build = normalize(json.loads(raw), url)
    dest_dir.mkdir(parents=True, exist_ok=True)
    raw_path = dest_dir / f"{profile_id}.raw.json"
    changed = False
    if raw_path.is_file():
        changed = json.loads(raw_path.read_text()).get("date") != build.date
    raw_path.write_bytes(raw)
    (dest_dir / f"{profile_id}.build.json").write_text(build.to_json())
    return build, changed
