"""Settings: built-in defaults overlaid by an optional TOML file."""
import os
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

APP = "poe2-gear-advisor"
GAME_DIR = Path("/mnt/SolidBank/Games/Steam/steamapps/common/Path of Exile 2")


@dataclass
class Config:
    decay: float = 0.75
    sidegrade_pct: float = 5
    evaluate_key: str = "Shift"       # the game's own compare key; watched, not taken
    mark_key: str = "Control+grave"
    menu_key: str = "Shift+grave"
    panel_offset: tuple[int, int] = (24, 0)
    level: int | None = None
    character: str | None = None      # follow only this character's level-ups in the log
    bracket: str | None = None
    build: str | None = None
    trigger: str = "hold"
    copy_key: str = "auto"            # "auto" finds the keystroke the game answers to
    game_dir: Path = GAME_DIR


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP


def data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(base) / APP


def load(path: Path | None = None) -> Config:
    path = path or config_dir() / "config.toml"
    cfg = Config()
    if not path.is_file():
        return cfg
    raw = tomllib.loads(path.read_text())
    known = {f.name for f in fields(Config)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ValueError(f"{path}: unknown setting(s): {', '.join(unknown)}")
    for key, value in raw.items():
        if key == "panel_offset":
            value = (int(value[0]), int(value[1]))
        elif key == "game_dir":
            value = Path(value)
        setattr(cfg, key, value)
    if cfg.trigger not in ("hold", "clipboard"):
        raise ValueError(f"{path}: trigger must be 'hold' or 'clipboard'")
    return cfg
