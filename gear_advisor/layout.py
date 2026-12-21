"""Where things are in the game window, worked out from proportions alone.

The game's side panels keep a fixed width relative to the window height, so the area the
cursor is in can be told from its position without looking at the screen."""

SIDEBAR = 370 / 600        # side panel width over window height
# Vertical bands of the inventory panel, as fractions of window height. The gap between
# them is left unclassified so an item near the seam is never put in the wrong one.
WORN_TOP, WORN_BOTTOM = 0.09, 0.50
BAG_TOP, BAG_BOTTOM = 0.54, 0.82
# The game draws its own tooltip, and the worn item's beside it, next to the side panel.
TOOLTIPS = 0.85            # room left for those two tooltips, over window height

Rect = tuple[int, int, int, int]


def zone(px: int, py: int, game: Rect | None) -> str | None:
    """'worn-left' / 'worn-right' for the equipment slots, 'bag' for the backpack or the
    stash/vendor panel, None anywhere else or when unsure."""
    if game is None:
        return None
    gx, gy, width, height = game
    x, fy = px - gx, (py - gy) / height
    if not (0 <= x < width and 0 <= fy < 1):
        return None
    side = SIDEBAR * height
    if x >= width - side:
        if WORN_TOP <= fy < WORN_BOTTOM:
            return "worn-left" if x < width - side / 2 else "worn-right"
        if BAG_TOP <= fy < BAG_BOTTOM:
            return "bag"
        return None
    if x < side:
        return "bag"
    return None


def notice_spot(game: tuple[int, int, int, int] | None, size: tuple[int, int],
                scale: float) -> tuple[int, int] | None:
    """Top centre of the game window, a small margin down from its edge."""
    if game is None:
        return None
    gx, gy, gw, _gh = game
    return gx + (gw - size[0]) // 2, gy + round(10 * scale)


def menu_spot(screen: tuple[int, int, int, int], size: tuple[int, int], scale: float) -> tuple[int, int]:
    """Left edge of the screen, half way down: away from the middle, where the player clicks."""
    sx, sy, _sw, sh = screen
    return sx + round(20 * scale), sy + max(0, (sh - size[1]) // 2)


def panel_spot(px: int, py: int, game: Rect | None, size: tuple[int, int],
               offset: tuple[int, int]) -> tuple[int, int]:
    """Top-left corner for the panel: clear of the game's own tooltips when the cursor is
    over a side panel, otherwise beside the cursor."""
    width, height = size
    if game is None:
        return px + offset[0], py + offset[1]
    gx, gy, gw, gh = game
    x_in = px - gx
    side = SIDEBAR * gh
    if x_in >= gw - side:
        x = gx + gw - side - TOOLTIPS * gh - width
    elif x_in < side:
        x = gx + side + TOOLTIPS * gh
    else:
        return px + offset[0], py + offset[1]
    x = max(gx, min(int(x), gx + gw - width))
    y = max(gy, min(py - height // 3, gy + gh - height))
    return x, y
