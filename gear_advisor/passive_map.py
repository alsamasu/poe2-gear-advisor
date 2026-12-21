"""Draw a small map of the passive tree around the way to the next notable."""
import math

import cairo

from .panel_draw import BACKGROUND, DIM, GOLD, GREEN
from .passives import Node, Tree

SIZE = 230       # square side at a 1080-pixel-high screen; scaled with the screen
_MARGIN = 26
_ROOM = 260      # tree units shown around the path, so nearby landmarks stay in view


def measure(scale: float) -> tuple[int, int]:
    return int(SIZE * scale), int(SIZE * scale)


def render(cr: cairo.Context, tree: Tree, mine: set[int], path: list[Node], scale: float) -> None:
    """mine: nodes held, drawn filled. path: nodes to take, ringed and numbered in order;
    the last one, the notable aimed for, is drawn larger."""
    side = SIZE * scale
    cr.set_source_rgba(*BACKGROUND)
    cr.rectangle(0, 0, side, side)
    cr.fill()
    cr.set_source_rgb(*GOLD)
    cr.set_line_width(max(1.0, scale))
    cr.rectangle(0.5, 0.5, side - 1, side - 1)
    cr.stroke()
    spots = [tree.pos(n.hash) for n in path if tree.pos(n.hash)]
    if not spots:
        return
    # The held node the path starts from belongs in the picture too.
    wanted = {n.hash for n in path}
    spots += [tree.pos(h) for h in mine if tree.pos(h) and tree.links(h) & wanted]
    left, right = min(x for x, _ in spots) - _ROOM, max(x for x, _ in spots) + _ROOM
    top, bottom = min(y for _, y in spots) - _ROOM, max(y for _, y in spots) + _ROOM
    span = max(right - left, bottom - top)
    zoom = (side - 2 * _MARGIN * scale) / span
    # Centre the shorter side.
    off_x = (side - (right - left) * zoom) / 2
    off_y = (side - (bottom - top) * zoom) / 2

    def place(number: int) -> tuple[float, float] | None:
        spot = tree.pos(number)
        if spot is None or not (left <= spot[0] <= right and top <= spot[1] <= bottom):
            return None
        return off_x + (spot[0] - left) * zoom, off_y + (spot[1] - top) * zoom

    shown = {h: place(h) for h in tree.numbers()}
    shown = {h: p for h, p in shown.items() if p}
    order = {n.hash: i for i, n in enumerate(path)}

    def segment(a: int, b: int) -> None:
        cr.move_to(*shown[a])
        cr.line_to(*shown[b])
        cr.stroke()

    for a, spot in shown.items():
        for b in tree.links(a):
            if b in shown and a < b:
                on_path = (a in order or a in mine) and (b in order or b in mine) and (a in order or b in order)
                both_held = a in mine and b in mine
                cr.set_source_rgb(*(GREEN if on_path else GOLD if both_held else DIM))
                cr.set_line_width((2.4 if on_path else 1.6 if both_held else 0.8) * scale)
                segment(a, b)
    for number, (x, y) in shown.items():
        node = tree.by_hash(number)
        radius = (5.5 if node.big else 3.2) * scale
        if number in order:
            last = order[number] == len(path) - 1
            radius = (8 if last else 4.6) * scale
            cr.set_source_rgba(*BACKGROUND)
            cr.arc(x, y, radius, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(*GREEN)
            cr.set_line_width((2.4 if last else 1.8) * scale)
            cr.arc(x, y, radius, 0, 2 * math.pi)
            cr.stroke()
            if order[number] == 0:
                # The next pick: a solid centre.
                cr.arc(x, y, radius * 0.5, 0, 2 * math.pi)
                cr.fill()
        else:
            cr.set_source_rgb(*(GOLD if number in mine else DIM))
            cr.arc(x, y, radius, 0, 2 * math.pi)
            if number in mine:
                cr.fill()
            else:
                cr.set_line_width(0.9 * scale)
                cr.stroke()


def render_png(tree: Tree, mine: set[int], path: list[Node], out: str, scale: float = 1.0) -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *measure(scale))
    render(cairo.Context(surface), tree, mine, path, scale)
    surface.write_to_png(out)
