"""Who is being played, which guide applies, and the menu that changes either.

Everything here is decided from the game log and remembered choices, so nothing has to be
typed to switch character or guide."""
import dataclasses
import json
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import engine, gamble, guide_maxroll, passives, rules
from .advisor import Advisor, PanelModel, label
from .build import Build
from .character import Character, passive_history, roster
from .config import Config
from .gamedata import GameData

PROJECT_BUILDS = Path(__file__).resolve().parent.parent / "builds"

# The log names an ascended character by its ascendancy.
_ASCENDANCIES = {
    "Titan": "Warrior", "Warbringer": "Warrior", "Smith of Kitava": "Warrior",
    "Stormweaver": "Sorceress", "Chronomancer": "Sorceress", "Disciple of Varashta": "Sorceress",
    "Deadeye": "Ranger", "Pathfinder": "Ranger",
    "Witchhunter": "Mercenary", "Gemling Legionnaire": "Mercenary", "Tactician": "Mercenary",
    "Invoker": "Monk", "Acolyte of Chayula": "Monk",
    "Infernalist": "Witch", "Blood Mage": "Witch", "Lich": "Witch",
    "Amazon": "Huntress", "Ritualist": "Huntress",
    "Shaman": "Druid", "Oracle": "Druid",
}


def base_class(cls: str) -> str:
    return _ASCENDANCIES.get(cls, cls)


@dataclass
class MenuRow:
    text: str
    action: tuple | None = None   # None: information only
    selected: bool = False


@dataclass
class MenuSection:
    heading: str
    rows: list[MenuRow] = field(default_factory=list)


@dataclass
class MenuModel:
    title: str
    sections: list[MenuSection] = field(default_factory=list)


class Session:
    def __init__(self, cfg: Config, gd: GameData, builds_dir: Path, data_dir: Path, log: Path,
                 menu_key: str = ""):
        self.cfg, self.gd = cfg, gd
        self.builds_dir, self.data_dir, self.log = builds_dir, data_dir, log
        self.menu_key = menu_key
        self._state_path = data_dir / "state.json"
        self._state = {"pinned": None, "builds": {}, "brackets": {}, "copy_choice": {}, "passive_undo": {}}
        if self._state_path.is_file():
            self._state.update(json.loads(self._state_path.read_text()))
        found = roster(log)
        self.own: list[Character] = found.own
        self.others: set[str] = found.others
        self._builds: dict[str, Build] | None = None
        self._advisor: tuple[tuple, Advisor] | None = None
        self._history: dict[str, list[tuple[bool | None, str]]] = passive_history(log)
        self._plan: tuple[tuple, list[passives.Step], list[str], dict[int, str]] | None = None
        self.engine: engine.Engine | None = None
        self._loading = False
        self._spawn = lambda fn, *a: threading.Thread(target=fn, args=a, daemon=True).start()

    # ------------------------------------------------------------------ state
    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._state_path.with_suffix(".part")
        tmp.write_text(json.dumps(self._state, indent=1))
        tmp.replace(self._state_path)

    def copy_choice(self, trigger: str) -> str | None:
        """The copy keystroke that was found to work with this trigger key."""
        choice = self._state["copy_choice"].get(trigger)
        return choice if isinstance(choice, str) else None

    def set_copy_choice(self, trigger: str, name: str) -> None:
        self._state["copy_choice"][trigger] = name
        self._save()

    @property
    def character(self) -> Character | None:
        pinned = self._state["pinned"]
        if pinned:
            chosen = next((c for c in self.own if c.name == pinned), None)
            if chosen:
                return chosen
        return self.own[0] if self.own else None

    def builds(self) -> dict[str, Build]:
        if self._builds is None:
            self._builds = {}
            for path in sorted(self.builds_dir.glob("*.build.json")):
                build = Build.from_json(path.read_text())
                self._builds[build.id] = build
        return self._builds

    @property
    def build(self) -> Build | None:
        """The guide chosen for this character, else the only imported one for its class."""
        who, builds = self.character, self.builds()
        if who is None:
            return builds.get(self.cfg.build) if self.cfg.build else None
        chosen = builds.get(self._state["builds"].get(who.name))
        if chosen:
            return chosen
        matching = [b for b in builds.values() if b.cls and b.cls == base_class(who.cls)]
        return matching[0] if len(matching) == 1 else None

    @property
    def advisor(self) -> Advisor | None:
        who, build = self.character, self.build
        if build is None:
            return None
        pin = self._state["brackets"].get(who.name) if who else self.cfg.bracket
        key = (who, build.id, pin)
        if self._advisor is None or self._advisor[0] != key:
            cfg = dataclasses.replace(self.cfg, bracket=pin)
            ruleset = rules.load(self.builds_dir / f"{build.id}.rules.toml")
            self._advisor = (key, Advisor(cfg, self.gd, build, ruleset, self.data_dir, who))
            self._advisor[1].compare = self.engine_compare
        return self._advisor[1]

    # ----------------------------------------------------------------- events
    def levelled(self, who: Character) -> str | None:
        """Record a level-up from the log. Returns a line to show when the character
        being followed changed."""
        before = self.character
        self._history.setdefault(who.name, []).append((None, ""))
        self.own = [who] + [c for c in self.own if c.name != who.name]
        after = self.character
        self.engine_warm()
        if before is None or after.name != before.name:
            return self.describe()
        return None

    def describe(self) -> str:
        who, build = self.character, self.build
        if who is None:
            return "No character seen in the game log yet"
        guide = build.name if build else "no guide set"
        return f"{who.name} - {who.cls} {who.level} - {guide}"

    def _missing(self) -> PanelModel:
        who = self.character
        hint = f"Open the menu ({self.menu_key}) to pick or add one" if self.menu_key else "Open the menu to pick or add one"
        if who is None:
            return PanelModel("no_level", "No character seen in the game log yet",
                              extra=["It appears at your first level-up, or pick one in the menu"])
        return PanelModel("no_build", f"No guide set for {who.name} ({who.cls})", extra=[hint])

    def evaluate(self, raw: str | None, now: float | None = None, zone: str | None = None) -> PanelModel:
        advisor = self.advisor
        if advisor is None:
            return self._missing()
        model = advisor.evaluate(raw, now, zone)
        self.engine_warm()      # a hover over worn gear changes what the engine compares against
        return model

    # ----------------------------------------------------------------- engine
    def attach_engine(self, running: engine.Engine) -> None:
        self.engine = running
        self.engine_warm()

    def engine_warm(self) -> None:
        """Have the engine load the character as it is now, in the background: loading
        takes seconds and a hover must not wait for it."""
        running = self.engine
        if running is None or not running.ready or self._loading:
            return
        who = self.engine_character()
        if who is None or running.holds(who):
            return

        def load():
            try:
                running.load(who)
            finally:
                self._loading = False
        self._loading = True
        self._spawn(load)

    def engine_compare(self, slot: str, raw: str) -> tuple[dict, dict, str | None] | None:
        """What the engine says of this item in this slot, or None when it has not got
        the character as it is now or cannot read what is worn there."""
        running = self.engine
        if running is None or not running.ready:
            return None
        who = self.engine_character()
        if who is None or not running.holds(who):
            self.engine_warm()
            return None
        if slot in running.skipped:
            return None
        answer = running.compare(slot, raw)
        return (*answer, running.skill) if answer else None

    def mark(self, raw: str | None, now: float | None = None) -> PanelModel:
        advisor = self.advisor
        return advisor.mark_equipped(raw, now) if advisor else self._missing()

    # ------------------------------------------------------------------- menu
    def _passive_plan(self) -> list[passives.Step]:
        build, advisor = self.build, self.advisor
        if build is None or advisor is None:
            return []
        bracket = advisor.bracket()
        profile = bracket.profile if bracket else (build.brackets[0].profile if build.brackets else "")
        key = (build.id, profile)
        if self._plan is None or self._plan[0] != key:
            # The passive tree is read from the guide's page as it was saved at import.
            page = self.builds_dir / f"{build.id}.raw.json"
            try:
                raw = json.loads(page.read_text())
                steps = passives.plan(raw, profile)
                # Attribute nodes are named with the guide's own choice; one it gives no
                # choice for is named from what the guide's gems require.
                share = passives.attribute_schedule(passives.gem_weights(raw, profile, self.gd.gems), len(steps))
                chosen = passives.choices(raw, profile)
            except (OSError, ValueError):
                steps, share, chosen = [], [], {}
            self._plan = (key, steps, share, chosen)
        return self._plan[1]

    def engine_character(self) -> dict | None:
        """The followed character as the calculation engine needs it: what the tool knows
        of it, with gems and attribute choices taken from the guide."""
        who, build, advisor = self.character, self.build, self.advisor
        if who is None or build is None or advisor is None:
            return None
        self._passive_plan()
        bracket = advisor.bracket()
        profile = bracket.profile if bracket else (build.brackets[0].profile if build.brackets else "")
        try:
            raw = json.loads((self.builds_dir / f"{build.id}.raw.json").read_text())
            skills = passives.skill_groups(raw, profile, who.level)
        except (OSError, ValueError):
            skills = []
        held = self._held()
        chosen = self._plan[3] if self._plan else {}
        items = {engine.SLOTS[slot]: worn[0].raw for slot, worn in advisor.store.all().items()
                 if slot in engine.SLOTS and worn[0].raw}
        return {"class": who.cls, "level": who.level, "nodes": sorted(held),
                "attributes": {str(n): a for n, a in chosen.items() if n in held},
                "items": items, "skills": skills}

    def _held(self) -> set[int]:
        """Node numbers the followed character has."""
        who, tree = self.character, self.gd.passives
        if who is None or tree is None:
            return set()
        nodes = (tree.by_id(i) for i in self._held_ids(who.name))
        return {n.hash for n in nodes if n is not None}

    def _held_ids(self, name: str) -> set[str]:
        """Node ids a character holds: the log replayed, less the newest pick while nothing
        has followed it, less the picks the player said were not kept. A pick removed that
        way counts again once the log shows it taken another time."""
        held: set[str] = set()
        times: dict[str, int] = {}
        for taken, node in self._history.get(name, ()):
            if taken:
                held.add(node)
                times[node] = times.get(node, 0) + 1
            elif taken is False:
                held.discard(node)
        held.discard(self._clicked(name))
        undone = self._state["passive_undo"].get(name, {})
        return {n for n in held if times[n] > undone.get(n, 0)}

    def _clicked(self, name: str) -> str | None:
        """The newest pick, while it is the last thing on record. The game logs a pick at
        the click, before it is applied, and logs nothing when it is dropped; a level-up
        or another change after it is taken as the sign that it was applied."""
        history = self._history.get(name)
        return history[-1][1] if history and history[-1][0] else None

    def _last_pick(self) -> str | None:
        """The id of the most recent pick on record that still counts as held."""
        who = self.character
        if who is None:
            return None
        held = self._held_ids(who.name)
        return next((n for taken, n in reversed(self._history.get(who.name, ())) if taken and n in held), None)

    def passive_progress(self) -> passives.Progress | None:
        """Where the followed character stands against the guide's passive tree."""
        who, tree = self.character, self.gd.passives
        steps = self._passive_plan()
        if who is None or tree is None or not steps:
            return None
        return passives.progress(steps, self._held(), tree, self._plan[2], self._plan[3])

    def passive_line(self) -> str | None:
        found = self.passive_progress()
        if not found:
            return None
        clicked = self.gd.passives.by_id(self._clicked(self.character.name) or "")
        return passives.line(found, clicked=bool(clicked and found.next and clicked.hash == found.next[0].hash))

    def passive_chart(self) -> tuple | None:
        """(tree, nodes held, path to the next notable) for the small map; None without a path."""
        found = self.passive_progress()
        if found is None or not found.path:
            return None
        return self.gd.passives, self._held(), found.path

    def passive_event(self, taken: bool, node_id: str) -> str | None:
        """Record a passive taken or refunded by the followed character; a line to show."""
        who = self.character
        if who is None:
            return None
        self._history.setdefault(who.name, []).append((taken, node_id))
        self.engine_warm()
        found = self.passive_progress()
        if found is None:
            return None
        node = self.gd.passives.by_id(node_id)
        strayed = node if taken and node is not None and node in found.off_guide else None
        return passives.line(found, strayed)

    def gamble_tips(self, since: int | None = None) -> list[gamble.Tip]:
        """Kinds of item worth gambling on for the followed character: all that are
        outstanding, or with since only those unlocked above that level."""
        who, advisor = self.character, self.advisor
        if who is None or advisor is None:
            return []
        worn = {slot: item for slot, (item, _when) in advisor.store.all().items()}
        bracket = advisor.bracket()
        wanted = {slot: self.gd.base_by_id(spec.example.base_id)
                  for slot, spec in (bracket.slots if bracket else {}).items() if spec.example}
        wanted = {slot: base for slot, base in wanted.items() if base is not None}
        if since is None:
            return gamble.tips(worn, who.level, self.gd, wanted)
        return gamble.fresh(worn, since, who.level, self.gd, wanted)

    def menu(self) -> MenuModel:
        who, build = self.character, self.build
        pinned = self._state["pinned"]
        model = MenuModel("Gear Advisor")
        chars = MenuSection("Character")
        chars.rows.append(MenuRow("Automatic - whoever levelled last", ("character", None), not pinned))
        for c in self.own:
            chars.rows.append(MenuRow(f"{c.name} - {c.cls} {c.level}", ("character", c.name), pinned == c.name))
        model.sections.append(chars)

        guides = MenuSection(f"Guide for {who.name}" if who else "Guide")
        for b in self.builds().values():
            guides.rows.append(MenuRow(b.name, ("build", b.id), build is not None and b.id == build.id))
        guides.rows.append(MenuRow("Add the guide whose link you copied", ("import",)))
        model.sections.append(guides)

        advisor = self.advisor
        if advisor and who:
            pin = self._state["brackets"].get(who.name)
            current = advisor.bracket()
            auto = "Automatic - by level" + (f" (now {current.name})" if current and not pin else "")
            section = MenuSection("Level bracket", [MenuRow(auto, ("bracket", None), not pin)])
            for b in build.brackets:
                section.rows.append(MenuRow(f"{b.profile}: {b.name}", ("bracket", b.name), pin == b.name))
            model.sections.append(section)
            worn = advisor.store.all()
            gear = MenuSection("Worn gear on record")
            now = time.time()
            for slot in (current.slots if current else {}):
                if slot in worn:
                    item, when = worn[slot]
                    hours = int((now - when) // 3600)
                    gear.rows.append(MenuRow(f"{label(slot)}: {item.name} ({item.base_name}), {hours}h ago"))
                else:
                    gear.rows.append(MenuRow(f"{label(slot)}: not seen yet"))
            model.sections.append(gear)
            tree = self.passive_progress()
            if tree:
                rows = [MenuRow(f"{tree.done} of {tree.total} guide nodes taken")]
                if tree.next:
                    rows.append(MenuRow("Next: " + ", then ".join(passives.names(tree.next))
                                        + (f" (toward {tree.toward.name})" if tree.toward else "")))
                if tree.ascendancy_next:
                    rows.append(MenuRow(f"Ascendancy next: {tree.ascendancy_next.name}"))
                for heading, nodes in (("Refund", tree.refund), ("Not in the guide", tree.off_guide)):
                    if nodes:
                        names = ", ".join(n.name for n in nodes[:6])
                        rows.append(MenuRow(f"{heading}: {names}" + (f" +{len(nodes) - 6} more" if len(nodes) > 6 else "")))
                last = self.gd.passives.by_id(self._last_pick() or "")
                if last:
                    # The game logs a pick when it is clicked; one cancelled before it is
                    # applied leaves no trace, so the player can take it off the record.
                    rows.append(MenuRow(f"Last pick recorded: {last.name} - click if you did not take it",
                                        ("passive_undo",)))
                model.sections.append(MenuSection("Passive tree", rows))
            found = self.gamble_tips()
            if found:
                model.sections.append(MenuSection("Worth gambling", [
                    MenuRow(f"{t.kind}: {t.base}, from level {t.level} (you wear {t.worn}"
                            + ("; the guide's armour type)" if t.guide else ")")) for t in found]))
        model.sections.append(MenuSection("", [MenuRow("Close", ("close",))]))
        return model

    def act(self, action: tuple) -> str | None:
        kind = action[0]
        who = self.character
        if kind == "character":
            self._state["pinned"] = action[1]
        elif kind == "passive_undo" and who:
            node = self._last_pick()
            if node is None:
                return None
            times = sum(1 for taken, n in self._history.get(who.name, ()) if taken and n == node)
            self._state["passive_undo"].setdefault(who.name, {})[node] = times
        elif kind == "build" and who:
            self._state["builds"][who.name] = action[1]
        elif kind == "bracket" and who:
            if action[1] is None:
                self._state["brackets"].pop(who.name, None)
            else:
                self._state["brackets"][who.name] = action[1]
        else:
            return None
        self._save()
        return self.describe()

    def add_guide(self, url: str | None, fetch=None) -> str:
        """Import the guide at a copied link and use it for the current character."""
        url = (url or "").strip()
        if not url.startswith("https://maxroll.gg/"):
            return "That is not a Maxroll guide link"
        kwargs = {"fetch": fetch} if fetch else {}
        try:
            build, _changed = guide_maxroll.import_url(url, self.builds_dir, **kwargs)
        except (OSError, ValueError, KeyError) as exc:
            return f"Could not import the guide: {exc}"
        shipped = PROJECT_BUILDS / f"{build.id}.rules.toml"
        mine = self.builds_dir / f"{build.id}.rules.toml"
        if shipped.is_file() and not mine.exists():
            shutil.copyfile(shipped, mine)
        self._builds = None
        who = self.character
        if who:
            self._state["builds"][who.name] = build.id
            self._save()
        return f"Added {build.name}"
