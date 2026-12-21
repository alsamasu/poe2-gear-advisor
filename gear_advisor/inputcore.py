"""Input logic that does not depend on the windowing system."""

_HOLD_S = 0.15
MODIFIER_NAMES = ("control", "shift", "alt", "super")


def is_modifier(spec: str) -> bool:
    """True for a setting that names a modifier alone, e.g. 'Shift'."""
    return spec.strip().lower() in MODIFIER_NAMES


class HoldWatch:
    """Turns samples of "is the modifier held / is anything else pressed" into 'down' and
    'up'. The modifier has to be held alone for a moment first, so typing a capital
    letter or shift-clicking never counts."""

    def __init__(self, hold: float = _HOLD_S):
        self.hold = hold
        self._state = "idle"     # idle | pending | fired | blocked
        self._since = 0.0

    def sample(self, now: float, held: bool, busy: bool) -> str | None:
        if not held:
            fired, self._state = self._state == "fired", "idle"
            return "up" if fired else None
        if self._state == "idle":
            self._state, self._since = ("blocked" if busy else "pending"), now
        elif self._state == "pending":
            if busy:
                self._state = "blocked"
            elif now - self._since >= self.hold:
                self._state = "fired"
                return "down"
        return None


class CopyPlan:
    """Which copy keystroke to send. Games differ in what they accept while a modifier
    is held, so untried ways are tried one per press until one returns an item; that
    one is then kept."""

    def __init__(self, count: int, locked: int | None = None):
        self.count = count
        self.locked = locked if locked is not None and 0 <= locked < count else None
        self._next = 0

    def pick(self) -> int:
        return self.locked if self.locked is not None else self._next % self.count

    def result(self, index: int, got_item: bool, learning: bool) -> bool:
        """Report how a try went. Returns True when this try settled the choice."""
        if not learning or self.locked is not None:
            return False
        if got_item:
            self.locked = index
            return True
        self._next += 1
        return False
