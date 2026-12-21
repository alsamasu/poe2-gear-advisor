"""Draw the small one-line notice shown at the top of the game window."""
import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, Pango, PangoCairo  # noqa: E402

from .panel_draw import BACKGROUND, GOLD, SANS, TEXT  # noqa: E402

SIZE = 12      # text height at a 1080-pixel-high screen; scaled with the screen
PAD_X, PAD_Y = 9, 5


def _layout(cr: cairo.Context, text: str, scale: float) -> Pango.Layout:
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription(SANS)
    desc.set_absolute_size(SIZE * scale * Pango.SCALE)
    layout.set_font_description(desc)
    layout.set_markup(GLib.markup_escape_text(text), -1)
    return layout


def measure(text: str, scale: float) -> tuple[int, int]:
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    width, height = _layout(cr, text, scale).get_pixel_size()
    return int(width + 2 * PAD_X * scale), int(height + 2 * PAD_Y * scale)


def render(cr: cairo.Context, text: str, scale: float) -> None:
    width, height = measure(text, scale)
    cr.set_source_rgba(*BACKGROUND)
    cr.rectangle(0, 0, width, height)
    cr.fill()
    cr.set_source_rgb(*GOLD)
    cr.set_line_width(max(1.0, scale))
    cr.rectangle(0.5, 0.5, width - 1, height - 1)
    cr.stroke()
    cr.set_source_rgb(*TEXT)
    cr.move_to(PAD_X * scale, PAD_Y * scale)
    PangoCairo.show_layout(cr, _layout(cr, text, scale))


def render_png(text: str, path: str, scale: float = 1.0) -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, *measure(text, scale))
    render(cairo.Context(surface), text, scale)
    surface.write_to_png(path)
