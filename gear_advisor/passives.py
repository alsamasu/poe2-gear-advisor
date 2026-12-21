"""Follow the player's passive tree against the guide's: the guide gives its tree as an
ordered list of node numbers, the game log names each node the player takes or refunds."""
import dataclasses
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

FILE = "passive_tree.min.json"
_SHOWN = 3
_PATH = 12              # most nodes drawn on the way to the next notable
_STRAIGHT = 2147483647    # the tree data's mark for a link drawn straight even along a ring
ATTRIBUTE = "Attribute"   # the name of every node that gives a choice of attribute


@dataclass(frozen=True)
class Node:
    hash: int     # the number the guide uses
    id: str       # the id the game log uses
    name: str
    big: bool     # a notable or a keystone


class Tree:
    def __init__(self, nodes: list[Node], places: dict[int, tuple[float, float]] | None = None,
                 links: dict[int, set[int]] | None = None,
                 rings: dict[int, tuple[int, int, float, float, float]] | None = None,
                 bends: dict[tuple[int, int], float] | None = None):
        self._by_hash = {n.hash: n for n in nodes}
        self._by_id = {n.id: n for n in nodes}
        self._places = places or {}
        self._links = links or {}
        self._rings = rings or {}     # node -> (group, ring, centre x, centre y, radius)
        # (from, to) -> radius of the bend the game draws that link with: positive bends
        # one way, negative the other, 0 straight. Absent: along the ring if they share one.
        self._bends = bends or {}

    @classmethod
    def load(cls, path: Path) -> "Tree | None":
        try:
            data = json.loads(path.read_text())
            raw = data["passives"]
        except (OSError, ValueError, KeyError):
            return None
        radii, per_orbit = data.get("orbit_radii") or [], data.get("skills_per_orbit") or []
        places: dict[int, tuple[float, float]] = {}
        links: dict[int, set[int]] = {}
        rings: dict[int, tuple[int, int, float, float, float]] = {}
        bends: dict[tuple[int, int], float] = {}
        for index, group in enumerate(data.get("groups") or []):
            for p in group.get("passives") or []:
                orbit = p.get("radius", 0)
                if orbit < len(radii) and orbit < len(per_orbit) and per_orbit[orbit]:
                    # Nodes sit on rings around their group, counted clockwise from the top.
                    angle = 2 * math.pi * p.get("position_clockwise", 0) / per_orbit[orbit]
                    places[p["hash"]] = (float(group["x"] + radii[orbit] * math.sin(angle)),
                                         float(group["y"] - radii[orbit] * math.cos(angle)))
                    rings[p["hash"]] = (index, orbit, float(group["x"]), float(group["y"]), float(radii[orbit]))
                splines = p.get("splines") or []
                for at, other in enumerate(p.get("connections") or []):
                    links.setdefault(p["hash"], set()).add(other)
                    links.setdefault(other, set()).add(p["hash"])
                    spline = splines[at] if at < len(splines) else 0
                    if spline == _STRAIGHT:
                        bends[(p["hash"], other)] = 0.0
                    elif spline and abs(spline) < len(radii):
                        bends[(p["hash"], other)] = math.copysign(radii[abs(spline)], spline)
        return cls([Node(int(v["hash"]), v["id"], v.get("name") or v["id"],
                         bool(v.get("is_notable") or v.get("is_keystone"))) for v in raw.values()],
                   places, links, rings, bends)

    def arc(self, a: int, b: int) -> tuple[float, float, float] | None:
        """(centre x, centre y, radius) of the arc the game draws a link along: the bend the
        tree data names for it, else the ring the two nodes share. None for a straight link."""
        bend = self._bends.get((a, b))
        if bend is None and (b, a) in self._bends:
            a, b, bend = b, a, self._bends[(b, a)]
        if bend is not None:
            start, end = self._places.get(a), self._places.get(b)
            if not bend or not start or not end:
                return None
            dx, dy = end[0] - start[0], end[1] - start[1]
            span = math.hypot(dx, dy)
            if span == 0 or span > 2 * abs(bend):
                return None
            # The centre sits off the middle of the straight line, on the side the sign names.
            off = math.copysign(math.sqrt(bend * bend - span * span / 4), bend)
            return ((start[0] + end[0]) / 2 + off * dy / span,
                    (start[1] + end[1]) / 2 - off * dx / span, abs(bend))
        first, second = self._rings.get(a), self._rings.get(b)
        if first and second and first[:2] == second[:2] and first[4] > 0:
            return first[2:]
        return None

    def pos(self, number: int) -> tuple[float, float] | None:
        return self._places.get(number)

    def links(self, number: int) -> set[int]:
        return self._links.get(number, set())

    def numbers(self) -> list[int]:
        return list(self._places)

    def by_id(self, node_id: str) -> Node | None:
        return self._by_id.get(node_id)

    def by_hash(self, number: int) -> Node:
        """A node the data does not know still gets a name, so a newer guide stays readable."""
        return self._by_hash.get(number) or Node(number, "", f"node {number}", False)


@dataclass(frozen=True)
class Step:
    add: int | None                  # node taken at this step
    remove: tuple[int, ...] = ()     # or nodes the guide refunds here
    weapon_set: int = 0


def plan(raw_profile: dict, profile_name: str) -> list[Step]:
    """The guide's passive steps, in its order, for one of its profiles."""
    data = raw_profile.get("data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    for prof in data.get("profiles", []):
        if prof.get("name") != profile_name:
            continue
        variants = (prof.get("passives") or {}).get("variants") or [{}]
        steps = []
        for entry in variants[0].get("history") or []:
            if isinstance(entry, int):
                steps.append(Step(entry))
            elif "remove" in entry:
                steps.append(Step(None, tuple(entry["remove"])))
            elif "id" in entry:
                steps.append(Step(entry["id"], weapon_set=entry.get("set", 0)))
        return steps
    return []


# The guide's page stores the attribute chosen on a node as a number. Confirmed against
# the guide's own display by the player: Flow State to Blinding Strike reads 1 1 0 2 2
# and shows Dexterity, Dexterity, Strength, Intelligence, Intelligence.
_CHOICE = {0: "Strength", 1: "Dexterity", 2: "Intelligence"}


def choices(raw_profile: dict, profile_name: str) -> dict[int, str]:
    """The attribute the guide picks on each attribute node, by node number."""
    data = raw_profile.get("data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    for prof in data.get("profiles", []):
        if prof.get("name") == profile_name:
            variants = (prof.get("passives") or {}).get("variants") or [{}]
            stored = variants[0].get("attributes") or {}
            return {int(k): _CHOICE[v] for k, v in stored.items() if v in _CHOICE}
    return {}


def gem_weights(raw_profile: dict, profile_name: str, gems: dict[str, dict]) -> dict[str, int]:
    """How much the guide's gems for one profile lean on each attribute: the game's own
    requirement weights, added up over every gem of the profile's last skill setup."""
    data = raw_profile.get("data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    total: dict[str, int] = {}
    for prof in data.get("profiles", []):
        if prof.get("name") != profile_name:
            continue
        steps = (prof.get("skills") or {}).get("steps") or []
        for skill in (steps[-1].get("skills") if steps else None) or []:
            for gem in skill.get("gems") or []:
                for attribute, weight in (gems.get(gem.get("id")) or {}).items():
                    total[attribute] = total.get(attribute, 0) + weight
    return total


def skill_groups(raw_profile: dict, profile_name: str, level: int) -> list[list[dict]]:
    """The guide's skill setup for a character of this level: one list per skill, the
    skill gem first and its supports after, each as {"id", "level"}."""
    data = raw_profile.get("data") or {}
    if isinstance(data, str):
        data = json.loads(data)
    for prof in data.get("profiles", []):
        if prof.get("name") != profile_name:
            continue
        steps = (prof.get("skills") or {}).get("steps") or []
        if not steps:
            return []
        reached = [s for s in steps if ((s.get("buildMetadata") or {}).get("minLevel") or 1) <= level]
        step = reached[-1] if reached else steps[0]
        groups = []
        for skill in step.get("skills") or []:
            gems = [{"id": g["id"], "level": int(g.get("level") or 1)}
                    for g in skill.get("gems") or [] if g.get("id")]
            if gems:
                groups.append(gems)
        return groups
    return []


def attribute_schedule(weights: dict[str, int], count: int) -> list[str]:
    """Which attribute each attribute node should give, first node first, so that the
    points are shared out in proportion to what the gems ask for at every stage."""
    whole = sum(weights.values())
    if whole <= 0:
        return []
    order = sorted(weights, key=lambda a: -weights[a])
    given = dict.fromkeys(order, 0)
    out = []
    for index in range(1, count + 1):
        pick = max(order, key=lambda a: weights[a] / whole * index - given[a])
        given[pick] += 1
        out.append(pick.capitalize())
    return out


@dataclass
class Progress:
    done: int                    # guide nodes taken, ascendancy aside
    total: int                   # nodes in the guide's finished tree, ascendancy aside
    next: list[Node]             # what the guide takes next, in its order
    toward: Node | None          # the notable those next nodes lead to
    off_guide: list[Node]        # taken, but never part of the guide's tree
    refund: list[Node]           # taken, and since refunded by the guide
    ascendancy_next: Node | None = None
    ascendancy_total: int = 0
    pending: list[Node] = field(default_factory=list)
    path: list[Node] = field(default_factory=list)   # from here to the next notable, inclusive


def progress(steps: list[Step], mine: set[int], tree: Tree,
             attributes: list[str] | None = None, chosen: dict[int, str] | None = None) -> Progress:
    """mine: the node numbers the player has. chosen: the guide's attribute per attribute
    node. attributes: for nodes the guide gives no choice for, which attribute each should
    give, counted from the player's first."""
    final: set[int] = set()
    removed_at: dict[int, int] = {}
    for index, step in enumerate(steps):
        if step.add is not None:
            final.add(step.add)
            removed_at.pop(step.add, None)
        for number in step.remove:
            final.discard(number)
            removed_at[number] = index
    reached = max((i for i, s in enumerate(steps) if s.add in mine), default=-1)

    def ascendancy(number: int) -> bool:
        return tree.by_hash(number).id.startswith("Ascendancy")

    pending, seen = [], set()
    for step in steps:
        number = step.add
        if number is None or number in mine or number in seen:
            continue
        # A node the guide takes and later refunds is not asked for once the player is past the refund.
        if number not in final and removed_at.get(number, -1) < reached:
            continue
        seen.add(number)
        pending.append(number)
    main = [tree.by_hash(n) for n in pending if not ascendancy(n)]
    taken = sum(1 for n in mine if tree.by_hash(n).name == ATTRIBUTE)
    for index, node in enumerate(main):
        if node.name != ATTRIBUTE:
            continue
        pick = (chosen or {}).get(node.hash) or (attributes[taken] if attributes and taken < len(attributes) else None)
        if pick:
            main[index] = dataclasses.replace(node, name=f"{ATTRIBUTE}: {pick}")
        taken += 1
    stop = next((i for i, n in enumerate(main) if n.big), len(main) - 1)
    climb = [tree.by_hash(n) for n in pending if ascendancy(n)]
    ever = {s.add for s in steps if s.add is not None}
    toward = None if not main or main[0].big else next((n for n in main if n.big), None)
    return Progress(
        done=len({n for n in mine & final if not ascendancy(n)}),
        total=len({n for n in final if not ascendancy(n)}),
        next=main[:_SHOWN], toward=toward,
        off_guide=[tree.by_hash(n) for n in sorted(mine - ever)],
        refund=[tree.by_hash(n) for n in sorted(mine) if n not in final and removed_at.get(n, reached + 1) <= reached],
        ascendancy_next=climb[0] if climb else None,
        ascendancy_total=len({n for n in final if ascendancy(n)}),
        pending=main, path=main[:min(stop + 1, _PATH)])


def names(nodes: list[Node]) -> list[str]:
    """Node names in order, a run of the same name written once with its count."""
    out: list[list] = []
    for node in nodes:
        if out and out[-1][0] == node.name:
            out[-1][1] += 1
        else:
            out.append([node.name, 1])
    return [name if count == 1 else f"{name} x{count}" for name, count in out]


def line(p: Progress, strayed: Node | None = None, clicked: bool = False) -> str:
    """One line for the notice box. strayed: a node just taken that the guide never takes.
    clicked: the next node has been clicked in the game and may not be applied yet."""
    if p.next:
        tail = (f"next: {p.next[0].name}" + (", clicked but not applied" if clicked else "")
                + (f" (toward {p.toward.name})" if p.toward else ""))
    else:
        tail = "the guide's tree is complete"
    if strayed is not None:
        return f"Not in the guide's tree: {strayed.name} - {tail}"
    return f"Passives {p.done}/{p.total} - {tail}"
