"""Draw a small map of the passive tree the way the guide shows a step: the part just
taken in gold and the whole way to the next notable in blue, laid out as in the game."""
import math

import cairo

from .panel_draw import BACKGROUND, GOLD, GREEN
from .passives import ATTRIBUTE, Node, Tree

SIZE = 300       # square side at a 1080-pixel-high screen; scaled with the screen
VIEW = 1150.0    # least tree units from the centre to the edge
_NEAR = 2600.0   # held nodes this close to the next pick are framed with the way ahead
_MARGIN = 350.0
_WAY = (0.25, 0.62, 0.95)
_FAINT = (0.30, 0.29, 0.27)
_ATTRIBUTE = {"Strength": (0.90, 0.25, 0.22), "Dexterity": (0.30, 0.85, 0.35), "Intelligence": (0.35, 0.50, 1.0)}
_HELD = (0.95, 0.78, 0.40)


def measure(scale: float) -> tuple[int, int]:
    return int(SIZE * scale), int(SIZE * scale)


def window(tree: Tree, mine: set[int], path: list[Node]) -> tuple[float, float, float] | None:
    """(centre x, centre y, half size) in tree units: holds the way to the notable and
    the held nodes that lead up to it."""
    way = [tree.pos(n.hash) for n in path if tree.pos(n.hash)]
    if not way:
        return None
    start = way[0]
    held = [s for s in (tree.pos(h) for h in mine) if s and math.hypot(s[0] - start[0], s[1] - start[1]) <= _NEAR]
    spots = way + held
    left, right = min(x for x, _ in spots), max(x for x, _ in spots)
    top, bottom = min(y for _, y in spots), max(y for _, y in spots)
    half = max(VIEW, max(right - left, bottom - top) / 2 + _MARGIN)
    return (left + right) / 2, (top + bottom) / 2, half


def _pick_colour(node: Node) -> tuple[float, float, float]:
    if node.name.startswith(ATTRIBUTE + ": "):
        return _ATTRIBUTE.get(node.name.split(": ", 1)[1], GREEN)
    return GREEN


def render(cr: cairo.Context, tree: Tree, mine: set[int], path: list[Node], scale: float) -> None:
    """mine: nodes held, drawn gold with their links lit. path: nodes to take, joined in
    blue; the first, the next pick, is the large ring, and an attribute node carries the
    colour of the attribute to choose there. The notable aimed for is the large blue dot."""
    side = SIZE * scale
    cr.set_source_rgba(*BACKGROUND)
    cr.rectangle(0, 0, side, side)
    cr.fill()
    view = window(tree, mine, path)
    if view:
        cr.save()
        cr.rectangle(1, 1, side - 2, side - 2)
        cr.clip()
        _draw(cr, tree, mine, path, scale, view, side)
        cr.restore()
    cr.set_source_rgb(*GOLD)
    cr.set_line_width(max(1.0, scale))
    cr.rectangle(0.5, 0.5, side - 1, side - 1)
    cr.stroke()


def _draw(cr, tree: Tree, mine: set[int], path: list[Node], scale: float, view, side: float) -> None:
    centre_x, centre_y, half = view
    zoom = side / (2 * half)
    reach = half * 1.6      # links are drawn a little past the edge so they run off it
    small = min(1.0, max(0.45, VIEW / half))   # other nodes shrink as the view widens

    def place(spot: tuple[float, float]) -> tuple[float, float]:
        return side / 2 + (spot[0] - centre_x) * zoom, side / 2 + (spot[1] - centre_y) * zoom

    near = {h: tree.pos(h) for h in tree.numbers()}
    near = {h: s for h, s in near.items() if abs(s[0] - centre_x) <= reach and abs(s[1] - centre_y) <= reach}
    order = {n.hash: i for i, n in enumerate(path)}

    def link(a: int, b: int) -> None:
        ring = tree.arc(a, b)
        if ring is None:
            cr.move_to(*place(near[a]))
            cr.line_to(*place(near[b]))
        else:
            x, y = place(ring[:2])
            start = math.atan2(near[a][1] - ring[1], near[a][0] - ring[0])
            end = math.atan2(near[b][1] - ring[1], near[b][0] - ring[0])
            # The short way round.
            if (end - start) % (2 * math.pi) > math.pi:
                start, end = end, start
            cr.new_sub_path()
            cr.arc(x, y, ring[2] * zoom, start, end)
        cr.stroke()

    def kind(a: int, b: int) -> int:
        if a in mine and b in mine:
            return 1
        if (a in order or a in mine) and (b in order or b in mine):
            return 2
        return 0

    pairs = [(a, b) for a in near for b in tree.links(a) if b in near and a < b]
    for wanted, colour, width in ((0, _FAINT, 1.0), (1, _HELD, 2.2), (2, _WAY, 2.2)):
        cr.set_source_rgb(*colour)
        cr.set_line_width(width * scale)
        for a, b in pairs:
            if kind(a, b) == wanted:
                link(a, b)
    for number, spot in near.items():
        if number in order:
            continue
        x, y = place(spot)
        radius = (6 if tree.by_hash(number).big else 3.4) * scale * small
        cr.set_source_rgba(*BACKGROUND)
        cr.arc(x, y, radius, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(*(_HELD if number in mine else _FAINT))
        cr.arc(x, y, radius, 0, 2 * math.pi)
        if number in mine:
            cr.fill()
        else:
            cr.set_line_width(1.0 * scale)
            cr.stroke()
    for node in reversed(path):
        if node.hash not in near:
            continue
        x, y = place(near[node.hash])
        first, last = order[node.hash] == 0, order[node.hash] == len(path) - 1
        colour = _pick_colour(node)
        tint = _WAY if colour == GREEN else colour
        if last:
            # The notable: a hollow ring, so the link running into it stays in view.
            cr.set_source_rgba(*BACKGROUND)
            cr.arc(x, y, 6.5 * scale, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(*tint)
            cr.set_line_width(2.2 * scale)
            cr.arc(x, y, 6.5 * scale, 0, 2 * math.pi)
            cr.stroke()
            cr.arc(x, y, 2.2 * scale, 0, 2 * math.pi)
            cr.fill()
        else:
            cr.set_source_rgb(*tint)
            cr.arc(x, y, 3.6 * scale, 0, 2 * math.pi)
            cr.fill()
        if first:
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2 * scale)
            cr.arc(x, y, 8 * scale, 0, 2 * math.pi)
            cr.stroke()


def render_png(tree: Tree, mine: set[int], path: list[Node], out: str, scale: float = 1.0) -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *measure(scale))
    render(cairo.Context(surface), tree, mine, path, scale)
    surface.write_to_png(out)
