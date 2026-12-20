"""Who is being played and at what level, read from the game's own log file."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

# A system line: timestamp, two counters, the log tag, then " : ". Matching the whole header
# from the start of the line keeps a chat message from imitating a level-up.
_LEVEL = re.compile(r"\d{4}/\d\d/\d\d \d\d:\d\d:\d\d \d+ [0-9a-f]+ \[[A-Z]+ Client \d+\] : "
                    r"(?P<name>\S+) \((?P<cls>[^)]+)\) is now level (?P<level>\d+)\s*$")
_CHUNK = 1 << 16


@dataclass(frozen=True)
class Character:
    name: str
    cls: str
    level: int


def parse_line(line: str) -> Character | None:
    m = _LEVEL.match(line)
    return Character(m["name"], m["cls"], int(m["level"])) if m else None


def names(log: Path) -> list[str]:
    """Every character with a level-up in the log, most recently seen first. The log also
    records other players in the same area, so this is a list to choose from."""
    seen: dict[str, int] = {}
    try:
        with log.open("rb") as f:
            for number, raw in enumerate(f):
                if b"is now level" in raw:
                    found = parse_line(raw.decode("utf-8", "replace"))
                    if found:
                        seen[found.name] = number
    except OSError:
        return []
    return sorted(seen, key=seen.get, reverse=True)


def latest(log: Path, name: str | None = None) -> Character | None:
    """Most recent level-up in the log (of the named character, if given), reading from
    the end because the file is large."""
    try:
        f = log.open("rb")
    except OSError:
        return None
    with f:
        pos = f.seek(0, os.SEEK_END)
        tail = b""
        while pos > 0:
            step = min(_CHUNK, pos)
            pos -= step
            f.seek(pos)
            data = f.read(step) + tail
            lines = data.split(b"\n")
            # The first piece may be the end of a line that starts in the next chunk back.
            tail = lines[0] if pos > 0 else b""
            for raw in reversed(lines[1:] if pos > 0 else lines):
                found = parse_line(raw.decode("utf-8", "replace"))
                if found and (name is None or found.name == name):
                    return found
    return None


class LogTail:
    """Follows the log from its current end and reports new level-ups."""

    def __init__(self, log: Path, name: str | None = None):
        self.log = log
        self.name = name   # when set, other characters' level-ups are ignored
        self._inode, self._offset = self._stat()
        self._pending = b""

    def _stat(self) -> tuple[int | None, int]:
        try:
            st = self.log.stat()
        except OSError:
            return None, 0
        return st.st_ino, st.st_size

    def poll(self) -> Character | None:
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
            seen = parse_line(raw.decode("utf-8", "replace"))
            if seen and (self.name is None or seen.name == self.name):
                found = seen
        return found
