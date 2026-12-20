"""Where to put the panel relative to the cursor."""


def place(cursor: tuple[int, int], size: tuple[int, int], screen: tuple[int, int, int, int],
          offset: tuple[int, int]) -> tuple[int, int]:
    """Beside the cursor, flipped to its left when the panel would cross the right edge,
    and kept inside the screen (x, y, width, height)."""
    left, top, width, height = screen
    x = cursor[0] + offset[0]
    if x + size[0] > left + width:
        x = cursor[0] - offset[0] - size[0]
    x = max(left, x)
    y = min(max(top, cursor[1] + offset[1]), top + height - size[1])
    return x, max(top, y)
