"""Who is being played and at what level, read from the game's own log file."""
import re
from dataclasses import dataclass
from pathlib import Path

# A system line: timestamp, two counters, the log tag, then " : ". Matching the whole header
# from the start of the line keeps a chat message from imitating a level-up.
_LEVEL = re.compile(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] : "
                    r"(?P<name>\S+) \((?P<cls>[^)]+)\) is now level (?P<level>\d+)\s*$")
_AREA = re.compile(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] : "
                   r"(?P<name>\S+) has (?:joined|left) the area\.?\s*$")
_ENTER = re.compile(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] "
                    r'Generating level \d+ area "(?P<id>[^"]+)"')
_PASSIVE = re.compile(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] "
                      r"Successfully (?P<un>un)?allocated passive skill id: (?P<id>[^,\s]+),")


@dataclass(frozen=True)
class Character:
    name: str
    cls: str
    level: int


def parse_line(line: str) -> Character | None:
    m = _LEVEL.match(line)
    return Character(m["name"], m["cls"], int(m["level"])) if m else None


def parse_other(line: str) -> str | None:
    """The name in a "has joined/left the area" line. The game writes these for other
    players, never for the character being played."""
    m = _AREA.match(line)
    return m["name"] if m else None


def parse_area(line: str) -> str | None:
    """The id of the area in an "area being generated" line, written as the player enters one."""
    m = _ENTER.match(line)
    return m["id"] if m else None


def parse_passive(line: str) -> tuple[bool, str] | None:
    """(taken, node id) from a line the game writes when a passive is allocated or refunded."""
    m = _PASSIVE.match(line)
    return (not m["un"], m["id"]) if m else None


def passives_by_character(log: Path) -> dict[str, set[str]]:
    """The passive nodes each of the player's characters holds, replayed from the whole log."""
    held: dict[str, set[str]] = {}
    for name, changes in passive_history(log).items():
        nodes: set[str] = set()
        for taken, node in changes:
            if taken is not None:
                (nodes.add if taken else nodes.discard)(node)
        if nodes:
            held[name] = nodes
    return held


def passive_history(log: Path) -> dict[str, list[tuple[bool | None, str]]]:
    """Every passive taken (True) or refunded (False), in order, for each of the player's
    characters, with a (None, "") entry at each of the character's level-ups. The log does
    not say whose a passive is; it goes to the own character that levelled last."""
    others = roster(log).others
    history: dict[str, list[tuple[bool | None, str]]] = {}
    current = None
    try:
        with log.open("rb") as f:
            for raw in f:
                if b"is now level" in raw:
                    found = parse_line(raw.decode("utf-8", "replace"))
                    if found and found.name not in others:
                        current = found.name
                        history.setdefault(current, []).append((None, ""))
                elif b"passive skill id" in raw and current is not None:
                    change = parse_passive(raw.decode("utf-8", "replace"))
                    if change:
                        history.setdefault(current, []).append(change)
    except OSError:
        return {}
    return history


@dataclass
class Roster:
    own: list[Character]    # the player's characters, most recently levelled first
    others: set[str]        # names seen joining or leaving an area


def roster(log: Path) -> Roster:
    """Sort every name in the log into the player's own characters and other players.
    Level-ups are logged for everyone nearby, so a level-up alone does not say whose it is."""
    last: dict[str, tuple[int, Character]] = {}
    others: set[str] = set()
    try:
        with log.open("rb") as f:
            for number, raw in enumerate(f):
                if b"is now level" in raw:
                    found = parse_line(raw.decode("utf-8", "replace"))
                    if found:
                        last[found.name] = (number, found)
                elif b"the area" in raw:
                    name = parse_other(raw.decode("utf-8", "replace"))
                    if name:
                        others.add(name)
    except OSError:
        return Roster([], set())
    own = [c for _, c in sorted(last.values(), key=lambda pair: pair[0], reverse=True)
           if c.name not in others]
    return Roster(own, others)


def names(log: Path) -> list[str]:
    """The player's own characters, most recently levelled first."""
    return [c.name for c in roster(log).own]


def latest(log: Path, name: str | None = None) -> Character | None:
    """The named character at its latest level, or the player's most recently levelled one."""
    found = roster(log)
    if name is not None:
        everyone = found.own + _all_named(log, name)
        return next((c for c in everyone if c.name == name), None)
    return found.own[0] if found.own else None


def _all_named(log: Path, name: str) -> list[Character]:
    """Latest level-up of one name, even if it was sorted among the other players."""
    hit = None
    try:
        with log.open("rb") as f:
            for raw in f:
                if b"is now level" in raw:
                    found = parse_line(raw.decode("utf-8", "replace"))
                    if found and found.name == name:
                        hit = found
    except OSError:
        return []
    return [hit] if hit else []


class LogTail:
    """Follows the log from its current end and reports new level-ups, and in areas the
    ids of the areas entered since the last poll."""

    def __init__(self, log: Path, name: str | None = None, others: set[str] | None = None):
        self.log = log
        self.name = name   # when set, only this character's level-ups count
        self.others = set(others or ())
        self._inode, self._offset = self._stat()
        self._pending = b""
        self.areas: list[str] = []
        self.passives: list[tuple[bool, str]] = []   # (taken, node id) since the last poll

    def _stat(self) -> tuple[int | None, int]:
        try:
            st = self.log.stat()
        except OSError:
            return None, 0
        return st.st_ino, st.st_size

    def poll(self) -> Character | None:
        self.areas, self.passives = [], []
        inode, size = self._stat()
        if inode is None:
            self._inode, self._offset, self._pending = None, 0, b""
            return None
        if inode != self._inode or size < self._offset:
            self._inode, self._offset, self._pending = inode, 0, b""
        if size == self._offset:
            return None
        with self.log.open("rb") as f:
            f.seek(self._offset)
            data = self._pending + f.read(size - self._offset)
        self._offset = size
        *lines, self._pending = data.split(b"\n")
        found = None
        for raw in lines:
            line = raw.decode("utf-8", "replace")
            if b"Generating level" in raw:
                area = parse_area(line)
                if area:
                    self.areas.append(area)
                continue
            if b"passive skill id" in raw:
                change = parse_passive(line)
                if change:
                    self.passives.append(change)
                continue
            other = parse_other(line)
            if other:
                self.others.add(other)
                if found and found.name == other:
                    found = None
                continue
            seen = parse_line(line)
            if not seen:
                continue
            if seen.name == self.name or (self.name is None and seen.name not in self.others):
                found = seen
        return found
