"""Turn a copied item into what the panel shows. No GUI imports here."""
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import basecheck, derive, engine, rules as rules_mod
from .build import Bracket, Build, SlotSpec
from .character import Character
from .config import Config
from .equipped import EquippedStore, slots_for
from .gamedata import GameData
from .itemtext import parse_item
from .model import Item
from .scoring import PSEUDO, Row, SlotScore, Verdict, score, verdict

SLOT_LABELS = {"Weapon": "Main hand", "Offhand": "Off hand", "Weapon2": "Weapon set 2",
               "Offhand2": "Off hand set 2", "BodyArmour": "Body armour", "Helm": "Helm",
               "Ring2": "Ring 2", "Flask1": "Life flask", "Flask2": "Mana flask"}
_RESISTS = ("base_fire_damage_resistance_%", "base_cold_damage_resistance_%",
            "base_lightning_damage_resistance_%", "base_chaos_damage_resistance_%",
            "base_resist_all_elements_%")
_STALE = 86400.0


@dataclass
class PanelRow:
    position: int | None
    label: str
    new: str
    old: str
    arrow: str   # ^ better, v worse, = same, ? could not be judged, "" nothing to compare


@dataclass
class PanelModel:
    state: str   # verdict | no_item | no_slot | no_base | no_equipped | no_level | saved
    headline: str
    bracket: str = ""
    rows: list[PanelRow] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    base: list[str] = field(default_factory=list)
    craft: list[str] = field(default_factory=list)
    note: str = ""
    alt: str | None = None


def label(slot: str) -> str:
    return SLOT_LABELS.get(slot, slot)


def _pct(value: float) -> str:
    return f"{value:+.0f}%"


class Advisor:
    def __init__(self, cfg: Config, gd: GameData, build: Build, ruleset: rules_mod.RuleSet,
                 store_dir: Path, character: Character | None):
        self.cfg, self.gd, self.build, self.rules = cfg, gd, build, ruleset
        self._store_dir = store_dir
        self.character: Character | None = None
        self.store: EquippedStore
        # Set when the calculation engine is available: (engine slot, copied text) ->
        # (numbers as worn, numbers with the item, main skill name), or None.
        self.compare = None
        self.set_character(character)

    def set_character(self, character: Character | None) -> None:
        self.character = character
        self.store = EquippedStore(self._store_dir, character.name if character else "unknown", self.gd)

    @property
    def level(self) -> int | None:
        return self.character.level if self.character else self.cfg.level

    def bracket(self) -> Bracket | None:
        return self.build.bracket_for(self.level, self.cfg.bracket)

    # ------------------------------------------------------------------ marking
    def mark_equipped(self, raw: str | None, now: float | None = None) -> PanelModel:
        now = time.time() if now is None else now
        item = parse_item(raw, self.gd)
        if item is None:
            return PanelModel("no_item", "No item under the cursor")
        bracket = self.bracket() or next((b for b in self.build.brackets if b.slots), None)
        slots = slots_for(item, bracket, self.gd) if bracket else []
        slot = self.store.mark(item, slots, now)
        if slot is None:
            return PanelModel("no_slot", "Not a slot this build uses")
        model = PanelModel("saved", f"Saved as {label(slot)}", note=item.name)
        following = slots[slots.index(slot) + 1:]
        if following:
            model.extra.append(f"Press again within 2 seconds for {label(following[0])}")
        return model

    # --------------------------------------------------------------- evaluating
    def evaluate(self, raw: str | None, now: float | None = None, zone: str | None = None) -> PanelModel:
        item = parse_item(raw, self.gd)
        if item is None:
            return PanelModel("no_item", "No item under the cursor")
        return self.evaluate_item(item, now, zone)

    def evaluate_item(self, item: Item, now: float | None = None, zone: str | None = None) -> PanelModel:
        """zone says where on screen the item sits (see layout.zone): an item in a worn
        slot is recorded as worn; a recorded item found in the backpack is forgotten."""
        now = time.time() if now is None else now
        level = self.level
        if level is None:
            # A pinned bracket still needs a level: rolls are judged against what can
            # roll at that level.
            return PanelModel("no_level", "Level unknown - set level in config")
        bracket = self.bracket()
        if bracket is None:
            return PanelModel("no_level", f"No guide bracket for level {level}")
        slots = slots_for(item, bracket, self.gd)
        if not slots:
            return PanelModel("no_slot", "Not a slot this build uses")
        tag = bracket.name if bracket.min_level is None else f"{bracket.name} - from level {bracket.min_level}"
        tag += f" | {self.character.name} {level}" if self.character else f" | level {level}"
        if item.base is None:
            # Newer than the data: say so instead of judging it on numbers we do not have.
            message = "Base not in data - run update-data"
            return PanelModel("no_base", message, tag, base=[message])

        if not item.identified:
            # Its mods are hidden, so any comparison would be against an empty item.
            return PanelModel("unidentified", "Unidentified - identify it to compare", tag)

        # A paired slot the bracket lists only once is judged by its sibling's list.
        specs = {s: bracket.slots.get(s) or bracket.slots[slots[0]] for s in slots}
        if zone in ("worn-left", "worn-right"):
            # Paired slots sit left and right of the character: main hand and first ring left.
            slot = slots[min(len(slots) - 1, 1 if zone == "worn-right" else 0)]
            self.store.put(item, slot, now)
            own = score(item, specs[slot], level, self.gd, self.cfg)
            return PanelModel("worn", f"Wearing: {label(slot)}", tag, rows=self._rows(own, None),
                              extra=["Noted as what you wear - other items are compared against it"])
        if zone == "bag":
            was = self.store.find(item)
            if was is not None:
                self.store.remove(was)
                return PanelModel("unworn", f"This was your {label(was)} - no longer worn", tag,
                                  extra=[f"Hold the key over what you wear as {label(was)} now"])
        compared = []
        for slot in slots:
            worn = self.store.get(slot)
            if worn is None:
                continue
            new_score = score(item, specs[slot], level, self.gd, self.cfg)
            old_score = score(worn[0], specs[slot], level, self.gd, self.cfg)
            compared.append((slot, worn, new_score, old_score, verdict(new_score, old_score, self.cfg)))

        if not compared:
            slot = slots[0]
            own = score(item, specs[slot], level, self.gd, self.cfg)
            model = PanelModel("no_equipped", f"No equipped {label(slot)} recorded", tag,
                               rows=self._rows(own, None), note=specs[slot].notes)
            self._common_lines(model, item, None, slot, specs[slot], level, own)
            return model

        def rank(entry):
            v: Verdict = entry[4]
            return float("inf") if v.kind == "UPGRADE" and v.pct is None else v.pct

        slot, (worn_item, worn_time), new_score, old_score, verdict_ = max(compared, key=rank)
        paired = len(slots) > 1
        judged = self._engine_outcomes(item, [c[0] for c in compared])
        if judged:
            slot = max(judged, key=lambda s: engine.rank(judged[s][0]))
            _, (worn_item, worn_time), new_score, old_score, verdict_ = next(c for c in compared if c[0] == slot)
        spec = specs[slot]
        if judged:
            headline = self._engine_headline(judged[slot][0], slot, paired)
        elif not spec.priorities:
            headline = f"The guide ranks no stats for {label(slot)}"
        else:
            headline = self._headline(verdict_, slot, paired)
            if new_score.partial or old_score.partial:
                headline += " (partial)"
        model = PanelModel("verdict", headline, tag, rows=self._rows(new_score, old_score), note=spec.notes)
        if paired:
            others = []
            for other in slots:
                if other == slot:
                    continue
                entry = next((c for c in compared if c[0] == other), None)
                if entry is None:
                    others.append(f"{label(other)}: nothing recorded")
                elif judged:
                    outcome = judged[other][0]
                    others.append(f"{label(other)}: {outcome.kind} ({engine.numbers(outcome)})")
                elif entry[4].pct is None:
                    others.append(f"{label(other)}: UPGRADE (yours scores 0)")
                else:
                    others.append(f"{label(other)}: {entry[4].kind} {_pct(entry[4].pct)}")
            model.alt = "; ".join(others)

        if item.quality or worn_item.quality or self._has_runes(item) or self._has_runes(worn_item) \
                or item.sockets != worn_item.sockets:
            worn_new = score(item, spec, level, self.gd, self.cfg, bare=False)
            worn_old = score(worn_item, spec, level, self.gd, self.cfg, bare=False)
            as_worn = verdict(worn_new, worn_old, self.cfg)
            if as_worn.pct is not None:
                model.extra.append(f"as worn today: {_pct(as_worn.pct)}, "
                                   f"sockets {item.sockets} vs {worn_item.sockets}")
        if judged:
            _, base, new, skill = judged[slot]
            model.extra.append(f"Damage ({skill or 'main skill'}): "
                               f"{base.get(engine.DAMAGE, 0):,.0f} to {new.get(engine.DAMAGE, 0):,.0f}")
            model.extra.append(f"Effective health: {base.get(engine.TOUGHNESS, 0):,.0f} "
                               f"to {new.get(engine.TOUGHNESS, 0):,.0f}")
            model.extra.append("Judged by Path of Building with the guide's gems")
        self._loss_lines(model, item, worn_item, slot, level)
        self._common_lines(model, item, worn_item, slot, spec, level, new_score)
        age = now - worn_time
        if age > _STALE:
            days = int(age // _STALE)
            model.extra.append(f"Equipped {label(slot)} recorded {days} day{'s' if days != 1 else ''} ago")
        return model

    # ------------------------------------------------------------------ helpers
    def _engine_outcomes(self, item: Item, slots: list[str]) -> dict[str, tuple]:
        """The engine's judgement of the item in each of these slots; empty unless it
        could judge every one, so that paired slots are never ranked on mixed evidence."""
        if self.compare is None or not item.raw:
            return {}
        judged = {}
        for slot in slots:
            answer = self.compare(engine.SLOTS[slot], item.raw) if slot in engine.SLOTS else None
            if answer is None:
                return {}
            base, new, skill = answer
            judged[slot] = (engine.judge(base, new, self.cfg.sidegrade_pct), base, new, skill)
        return judged

    @staticmethod
    def _engine_headline(outcome: engine.Outcome, slot: str, paired: bool) -> str:
        if not paired:
            return engine.headline(outcome)
        if outcome.kind == "UPGRADE":
            return f"Replace {label(slot)}: {engine.numbers(outcome)}"
        return f"{outcome.kind} vs {label(slot)}: {engine.numbers(outcome)}"

    @staticmethod
    def _has_runes(item: Item) -> bool:
        return any(m.kind == "rune" for m in item.mods)

    @staticmethod
    def _headline(v: Verdict, slot: str, paired: bool) -> str:
        if not paired:
            if v.pct is None:
                return "UPGRADE vs equipped (yours scores 0)"
            return f"{v.kind} {_pct(v.pct)} vs equipped"
        if v.kind == "UPGRADE":
            return f"Replace {label(slot)}: " + ("better (yours scores 0)" if v.pct is None else _pct(v.pct))
        return f"{v.kind} {_pct(v.pct)} vs {label(slot)}"

    def _show(self, row: Row) -> str:
        if row.value is None:
            return "?"
        if row.key in derive.LABELS:
            return f"{row.value:.1f}" + ("%" if row.key == "crit" else "")
        value = row.value if row.key in PSEUDO else self.gd.shown(row.key, row.value)
        return f"{value:g}"

    def _rows(self, new: SlotScore, old: SlotScore | None) -> list[PanelRow]:
        rows = []
        # The two items can group the guide's list differently, so pair rows by stat.
        worn = {r.key: r for r in old.rows} if old is not None else {}
        for row in new.rows:
            if old is None:
                rows.append(PanelRow(row.position, row.label, self._show(row), "", ""))
                continue
            other = worn.get(row.key)
            if other is None:
                rows.append(PanelRow(row.position, row.label, self._show(row), "?", "?"))
                continue
            if not (row.evaluated and other.evaluated):
                arrow = "?"
            elif row.norm > other.norm:
                arrow = "^"
            elif row.norm < other.norm:
                arrow = "v"
            else:
                arrow = "="
            rows.append(PanelRow(row.position, row.label, self._show(row), self._show(other), arrow))
        return rows

    def _loss_lines(self, model: PanelModel, item: Item, worn: Item, slot: str, level: int) -> None:
        for stat in _RESISTS:
            lost = worn.stat(stat, bare=False) - item.stat(stat, bare=False)
            if lost > 0:
                text = self.gd.stat_text(stat).replace("#", f"{self.gd.shown(stat, lost):g}", 1)
                model.extra.append(f"Loses {text}")
        for target in self.rules.targets:
            if level < target.min_level or (target.slots is not None and slot not in target.slots):
                continue
            had = sum(worn.stat(s, bare=False) for s in target.stats)
            has = sum(item.stat(s, bare=False) for s in target.stats)
            if had > 0 and has == 0:
                model.extra.append(f"Loses {target.text} (a guide target)")

    def _common_lines(self, model: PanelModel, item: Item, worn: Item | None, slot: str,
                      spec: SlotSpec, level: int, own: SlotScore) -> None:
        if spec.inherited_from:
            model.extra.append(f"Priorities borrowed from {spec.inherited_from}")
        model.extra += [f"(unranked) {text}" for text in own.unranked]
        model.extra += [f"(not understood) {text}" for text in own.unrecognised]
        model.base = basecheck.lines(item, worn, spec, level, self.gd)
        model.craft = rules_mod.advice(self.rules, item, slot, spec, level,
                                       basecheck.is_better(item, worn, self.gd))
