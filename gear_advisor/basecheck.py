"""Tell the player when a better base item of the same kind is within reach."""
from .build import SlotSpec
from .gamedata import GameData
from .model import Item


def is_better(hovered: Item, equipped: Item | None, gd: GameData) -> bool:
    """The hovered item's base outclasses the equipped one's, within the same family."""
    if equipped is None or hovered.base is None or equipped.base is None:
        return False
    if hovered.base not in gd.family(equipped.base) and hovered.base.id != equipped.base.id:
        return False
    return gd.base_power(hovered.base) > gd.base_power(equipped.base)


def lines(hovered: Item, equipped: Item | None, spec: SlotSpec, level: int, gd: GameData) -> list[str]:
    if hovered.base is None:
        return ["Base not in data - run update-data"]
    example = gd.base_by_id(spec.example.base_id) if spec.example else None
    if gd.base_power(hovered.base) == 0:
        return [f"Guide base: {example.name}"] if example else []
    out = []
    if is_better(hovered, equipped, gd):
        out.append(f"{hovered.base.name} ({hovered.base.drop_level}) beats your "
                   f"{equipped.base.name} ({equipped.base.drop_level})")
    if equipped is not None and equipped.base is not None:
        best = gd.best_base(equipped.base, level)
        if gd.base_power(best) > gd.base_power(equipped.base) and best.id != hovered.base.id:
            line = (f"You are on {equipped.base.name} ({equipped.base.drop_level}). "
                    f"{best.name} drops from level {best.drop_level}")
            line += f"; the guide uses {example.name}." if example else "."
            out.append(line)
    return out
