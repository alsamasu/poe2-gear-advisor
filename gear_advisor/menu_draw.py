"""Draw the menu and say which row a point falls on."""
import cairo

from .panel_draw import BACKGROUND, DIM, GOLD, GREEN, PAD, SERIF, TEXT, WIDTH, _Pen
from .session import MenuModel

Hit = tuple[int, int, int, int, tuple]


def _paint(cr: cairo.Context, model: MenuModel, scale: float, draw: bool, height: float = 0,
           hover: tuple | None = None, status: str = "") -> tuple[int, list[Hit]]:
    pen = _Pen(cr, scale, draw)
    s = scale
    hits: list[Hit] = []
    if draw:
        cr.set_source_rgba(*BACKGROUND)
        cr.rectangle(0, 0, WIDTH * s, height)
        cr.fill()
        cr.set_source_rgb(*GOLD)
        cr.set_line_width(max(1.0, s))
        cr.rectangle(0.5 * s, 0.5 * s, WIDTH * s - s, height - s)
        cr.stroke()
    pen.line(model.title, 17, GOLD, font=SERIF, bold=True, smallcaps=True)
    if status:
        pen.line(status, 11.5, GREEN)
    for section in model.sections:
        pen.rule()
        if section.heading:
            pen.line(section.heading, 11, GOLD, font=SERIF, smallcaps=True)
        for row in section.rows:
            layout = pen.layout(row.text, 12.5, width=pen.inner - 22 * s)
            row_height = layout.get_pixel_size()[1] + 6 * s
            top = pen.y
            if row.action is not None:
                hits.append((int(PAD * s), int(top), int(pen.inner), int(row_height), row.action))
                if draw and hover == row.action:
                    cr.set_source_rgba(*GOLD, 0.22)
                    cr.rectangle(PAD * s, top, pen.inner, row_height)
                    cr.fill()
            if row.selected:
                pen.put(pen.layout("\u25c6", 10), 4 * s, GREEN, top + 4 * s)
            colour = DIM if row.action is None else (GREEN if row.selected else TEXT)
            pen.put(layout, 22 * s, colour, top + 3 * s)
            pen.y += row_height
    return int(pen.y + PAD * s), hits


def measure(model: MenuModel, scale: float, status: str = "") -> tuple[int, int]:
    scratch = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 8, 8))
    return int(WIDTH * scale), _paint(scratch, model, scale, False, status=status)[0]


def hits(model: MenuModel, scale: float, status: str = "") -> list[Hit]:
    scratch = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 8, 8))
    return _paint(scratch, model, scale, False, status=status)[1]


def action_at(model: MenuModel, scale: float, x: float, y: float, status: str = "") -> tuple | None:
    for hx, hy, hw, hh, action in hits(model, scale, status):
        if hx <= x < hx + hw and hy <= y < hy + hh:
            return action
    return None


def render(cr: cairo.Context, model: MenuModel, scale: float, hover: tuple | None = None,
           status: str = "") -> None:
    height = measure(model, scale, status)[1]
    _paint(cr, model, scale, True, height, hover, status)


def render_png(model: MenuModel, path: str, scale: float = 1.0, status: str = "") -> None:
    width, height = measure(model, scale, status)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    render(cairo.Context(surface), model, scale, status=status)
    surface.write_to_png(path)
