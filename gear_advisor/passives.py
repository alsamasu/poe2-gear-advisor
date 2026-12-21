"""Follow the player's passive tree against the guide's: the guide gives its tree as an
ordered list of node numbers, the game log names each node the player takes or refunds."""
import json
from dataclasses import dataclass, field
from pathlib import Path

FILE = "passive_tree.min.json"
_SHOWN = 3


@dataclass(frozen=True)
class Node:
    hash: int     # the number the guide uses
    id: str       # the id the game log uses
    name: str
    big: bool     # a notable or a keystone


class Tree:
    def __init__(self, nodes: list[Node]):
        self._by_hash = {n.hash: n for n in nodes}
        self._by_id = {n.id: n for n in nodes}

    @classmethod
    def load(cls, path: Path) -> "Tree | None":
        try:
            raw = json.loads(path.read_text())["passives"]
        except (OSError, ValueError, KeyError):
            return None
        return cls([Node(int(v["hash"]), v["id"], v.get("name") or v["id"],
                         bool(v.get("is_notable") or v.get("is_keystone"))) for v in raw.values()])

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


def progress(steps: list[Step], mine: set[int], tree: Tree) -> Progress:
    """mine: the node numbers the player has."""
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
        pending=main)


def names(nodes: list[Node]) -> list[str]:
    """Node names in order, a run of the same name written once with its count."""
    out: list[list] = []
    for node in nodes:
        if out and out[-1][0] == node.name:
            out[-1][1] += 1
        else:
            out.append([node.name, 1])
    return [name if count == 1 else f"{name} x{count}" for name, count in out]


def line(p: Progress, strayed: Node | None = None) -> str:
    """One line for the notice box. strayed: a node just taken that the guide never takes."""
    if p.next:
        tail = f"next: {p.next[0].name}" + (f" (toward {p.toward.name})" if p.toward else "")
    else:
        tail = "the guide's tree is complete"
    if strayed is not None:
        return f"Not in the guide's tree: {strayed.name} - {tail}"
    return f"Passives {p.done}/{p.total} - {tail}"
