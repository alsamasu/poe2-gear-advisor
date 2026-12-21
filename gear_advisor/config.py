"""Settings: built-in defaults overlaid by an optional TOML file."""
import os
import sys
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

APP = "poe2-gear-advisor"
GAME_DIR = Path("/mnt/SolidBank/Games/Steam/steamapps/common/Path of Exile 2")
_WINDOWS_GAME_DIRS = (r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2",
                      r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2")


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
    engine: bool = True               # let Path of Building's engine decide verdicts


def config_dir(platform: str = sys.platform, env=os.environ, kind=Path) -> Path:
    if platform == "win32":
        return kind(env.get("APPDATA") or str(Path.home())) / APP
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return kind(base) / APP


def data_dir(platform: str = sys.platform, env=os.environ, kind=Path) -> Path:
    if platform == "win32":
        return kind(env.get("LOCALAPPDATA") or str(Path.home())) / APP
    base = env.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return kind(base) / APP


def windows_game_dir(data: Path, candidates=None) -> Path:
    """The game's folder on Windows: where the running game was last seen, else the first
    usual install folder that exists."""
    noted = data / "game_dir.txt"
    if noted.is_file():
        return Path(noted.read_text(encoding="utf-8").strip())
    candidates = [Path(c) for c in (candidates or _WINDOWS_GAME_DIRS)]
    return next((c for c in candidates if c.is_dir()), candidates[0])


def load(path: Path | None = None) -> Config:
    path = path or config_dir() / "config.toml"
    cfg = Config()
    if sys.platform == "win32":
        cfg.game_dir = windows_game_dir(data_dir())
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
