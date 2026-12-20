"""Draw the verdict panel with cairo and Pango. No window code here, so it also renders to a file."""
import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, Pango, PangoCairo  # noqa: E402

from .advisor import PanelModel  # noqa: E402

WIDTH = 440          # at a 1080-pixel-high screen; scaled with the screen
PAD = 14
GOLD = (0.541, 0.435, 0.235)
TEXT = (0.84, 0.82, 0.76)
DIM = (0.55, 0.53, 0.49)
GREEN = (0.373, 0.827, 0.373)
RED = (0.878, 0.353, 0.310)
GREY = (0.784, 0.784, 0.784)
BACKGROUND = (0.035, 0.030, 0.026, 0.93)
SERIF = "Noto Serif, DejaVu Serif, serif"
SANS = "Noto Sans, DejaVu Sans, sans-serif"
ARROWS = {"^": ("\u25b2", GREEN), "v": ("\u25bc", RED), "=": ("=", DIM), "?": ("?", DIM), "": ("", DIM)}


def headline_colour(model: PanelModel) -> tuple[float, float, float]:
    head = model.headline
    if model.state == "saved" or head.startswith(("UPGRADE", "Replace")):
        return GREEN
    if head.startswith("WORSE"):
        return RED
    return GREY


class _Pen:
    def __init__(self, cr: cairo.Context, scale: float, draw: bool):
        self.cr, self.scale, self.draw = cr, scale, draw
        self.y = PAD * scale
        self.inner = (WIDTH - 2 * PAD) * scale

    def layout(self, text: str, size: float, font: str = SANS, bold: bool = False,
               width: float | None = None, smallcaps: bool = False) -> Pango.Layout:
        layout = PangoCairo.create_layout(self.cr)
        desc = Pango.FontDescription(font)
        desc.set_absolute_size(size * self.scale * Pango.SCALE)
        if bold:
            desc.set_weight(Pango.Weight.BOLD)
        layout.set_font_description(desc)
        if width is not None:
            layout.set_width(int(width * Pango.SCALE))
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        escaped = GLib.markup_escape_text(text)
        layout.set_markup(f'<span variant="smallcaps">{escaped}</span>' if smallcaps else escaped, -1)
        return layout

    def put(self, layout: Pango.Layout, x: float, colour, y: float | None = None) -> float:
        """Draw at x (panel units) and return the layout's height in pixels."""
        height = layout.get_pixel_size()[1]
        if self.draw:
            self.cr.set_source_rgb(*colour)
            self.cr.move_to(PAD * self.scale + x, self.y if y is None else y)
            PangoCairo.show_layout(self.cr, layout)
        return height

    def line(self, text: str, size: float, colour, **kw) -> None:
        self.y += self.put(self.layout(text, size, width=self.inner, **kw), 0, colour) + 2 * self.scale

    def rule(self) -> None:
        self.y += 5 * self.scale
        if self.draw:
            self.cr.set_source_rgba(*GOLD, 0.7)
            self.cr.set_line_width(max(1.0, self.scale))
            self.cr.move_to(PAD * self.scale, self.y)
            self.cr.line_to(PAD * self.scale + self.inner, self.y)
            self.cr.stroke()
        self.y += 6 * self.scale

    def section(self, tag: str, texts: list[str], colour=TEXT) -> None:
        indent = 46 * self.scale
        for index, text in enumerate(texts):
            if index == 0:
                self.put(self.layout(tag, 11, SERIF, smallcaps=True), 0, GOLD)
            body = self.layout(text, 12, width=self.inner - indent)
            self.y += self.put(body, indent, colour) + 3 * self.scale


def _paint(cr: cairo.Context, model: PanelModel, scale: float, draw: bool, height: float = 0) -> int:
    pen = _Pen(cr, scale, draw)
    s = scale
    if draw:
        cr.set_source_rgba(*BACKGROUND)
        cr.rectangle(0, 0, WIDTH * s, height)
        cr.fill()
        cr.set_source_rgb(*GOLD)
        cr.set_line_width(max(1.0, s))
        cr.rectangle(0.5 * s, 0.5 * s, WIDTH * s - s, height - s)
        cr.stroke()
        cr.set_source_rgba(*GOLD, 0.35)
        cr.rectangle(3.5 * s, 3.5 * s, WIDTH * s - 7 * s, height - 7 * s)
        cr.stroke()

    pen.line(model.headline, 17, headline_colour(model), font=SERIF, bold=True, smallcaps=True)
    if model.bracket:
        pen.line(model.bracket, 10.5, DIM)
    if model.alt:
        pen.line(model.alt, 12, TEXT)

    if model.rows:
        pen.rule()
        new_x, old_x, arrow_x = pen.inner - 138 * s, pen.inner - 66 * s, pen.inner - 14 * s
        label_width = new_x - 30 * s
        if any(row.old for row in model.rows):
            this, worn = pen.layout("this", 10), pen.layout("worn", 10)
            pen.put(this, new_x + 60 * s - this.get_pixel_size()[0], DIM)
            pen.y += pen.put(worn, old_x + 46 * s - worn.get_pixel_size()[0], DIM) + 2 * s
        for row in model.rows:
            label = pen.layout(row.label, 12.5, width=label_width)
            if row.position is not None:
                pen.put(pen.layout(str(row.position), 11), 0, DIM)
            height_px = pen.put(label, 22 * s, TEXT)
            glyph, colour = ARROWS.get(row.arrow, ("", DIM))
            new = pen.layout(row.new, 12.5, bold=True)
            pen.put(new, new_x + 60 * s - new.get_pixel_size()[0], colour if row.arrow in "^v" and row.arrow else TEXT)
            if row.old:
                old = pen.layout(row.old, 12.5)
                pen.put(old, old_x + 46 * s - old.get_pixel_size()[0], DIM)
            if glyph:
                pen.put(pen.layout(glyph, 11), arrow_x, colour)
            pen.y += height_px + 3 * s

    if model.extra:
        pen.rule()
        for text in model.extra:
            pen.line(text, 11.5, DIM)

    if model.base or model.craft or model.note:
        pen.rule()
        pen.section("Base", model.base)
        pen.section("Craft", model.craft)
        pen.section("Note", model.note.splitlines() if model.note else [], DIM)

    return int(pen.y + PAD * s)


def measure(model: PanelModel, scale: float) -> tuple[int, int]:
    scratch = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 8, 8))
    return int(WIDTH * scale), _paint(scratch, model, scale, draw=False)


def render(cr: cairo.Context, model: PanelModel, scale: float) -> int:
    """Draw the panel at the context's origin and return its height in pixels."""
    height = measure(model, scale)[1]
    return _paint(cr, model, scale, draw=True, height=height)


def render_png(model: PanelModel, path: str, scale: float = 1.0) -> None:
    width, height = measure(model, scale)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    render(cairo.Context(surface), model, scale)
    surface.write_to_png(path)
