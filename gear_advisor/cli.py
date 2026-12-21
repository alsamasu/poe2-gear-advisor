"""Command line: import a guide, refresh game data, inspect state, replay a copied item."""
import json
import shutil
import sys
import time
from pathlib import Path

from . import character, config, gamedata, guide_maxroll, rules
from .advisor import Advisor, PanelModel, label
from .build import Build
from .character import latest

USAGE = """usage: gear-advisor <command>
  import <maxroll-url>   import a build guide's stat priorities
  update-data            download the current game data snapshot
  status                 show character, bracket and recorded gear
  use <character>        follow only this character in the game log
  eval <file|->          judge an item from its copied text
  mark <file|->          record an item's copied text as equipped
  run [--with-game]      start the in-game panel; with the flag, leave when the game closes"""

PROJECT_BUILDS = Path(__file__).resolve().parent.parent / "builds"


def program_dir() -> Path | None:
    """The packaged program's own folder; None when run from source."""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else None


def engine_selftest() -> tuple[bool, str]:
    """Start the calculation engine where one is installed and load a bare character."""
    from . import engine
    where = engine.locate(config.data_dir(), program_dir())
    if not engine.installed(where):
        return True, "engine: not installed"
    running = engine.open_engine(where)
    try:
        if not running.start():
            return False, f"engine: did not start ({running.error})"
        bare = {"class": "Monk", "level": 1, "nodes": [], "attributes": {}, "items": {}, "skills": []}
        if not running.load(bare):
            return False, f"engine: could not load a character ({running.error})"
        return True, f"engine: ready ({where})"
    finally:
        running.close()


class Setup(Exception):
    """Something the player has to do first."""


def builds_dir() -> Path:
    return config.config_dir() / "builds"


def gamedata_dir() -> Path:
    return config.data_dir() / "gamedata"


def log_path(cfg: config.Config) -> Path:
    return cfg.game_dir / "logs" / "Client.txt"


def load_advisor(cfg: config.Config) -> Advisor:
    build_file = builds_dir() / f"{cfg.build}.build.json" if cfg.build else None
    if build_file is None or not build_file.is_file():
        raise Setup("No build guide imported. Run: gear-advisor import <url>")
    if not all((gamedata_dir() / name).is_file() for name in gamedata.FILES[:2]):
        raise Setup("No game data. Run: gear-advisor update-data")
    build = Build.from_json(build_file.read_text())
    ruleset = rules.load(builds_dir() / f"{cfg.build}.rules.toml")
    return Advisor(cfg, gamedata.GameData.load(gamedata_dir()), build, ruleset,
                   config.data_dir(), latest(log_path(cfg), cfg.character))


def render(model: PanelModel) -> str:
    lines = [model.headline + (f"   [{model.bracket}]" if model.bracket else "")]
    for row in model.rows:
        place = f"{row.position:>2}" if row.position else "  "
        versus = f"  vs {row.old:>8} {row.arrow}" if row.old or row.arrow else ""
        lines.append(f"{place}  {row.label:<44} {row.new:>8}{versus}")
    if model.alt:
        lines.append(model.alt)
    lines += model.extra
    lines += [f"Base   {text}" for text in model.base]
    lines += [f"Craft  {text}" for text in model.craft]
    if model.note:
        lines += [f"Note   {text}" for text in model.note.splitlines()]
    return "\n".join(lines)


def _set_build(build_id: str) -> None:
    path = config.config_dir() / "config.toml"
    cfg = config.load(path)
    if cfg.build:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text() if path.is_file() else ""
    if existing and not existing.endswith("\n"):
        existing += "\n"
    path.write_text(existing + f'build = "{build_id}"\n')


def _set_config(key: str, value: str) -> None:
    """Set one string setting in the config file, keeping every other line."""
    path = config.config_dir() / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text().splitlines() if path.is_file() else []
    lines = [line for line in lines if line.split("=")[0].strip() != key]
    lines.append(f"{key} = {json.dumps(value)}")
    path.write_text("\n".join(lines) + "\n")
    config.load(path)


def cmd_use(cfg: config.Config, name: str) -> int:
    seen = character.names(log_path(cfg))
    if name not in seen:
        print(f"No level-up for {name!r} in the game log. Seen: {', '.join(seen) or 'nobody'}", file=sys.stderr)
        return 2
    _set_config("character", name)
    print(f"Following {name}. Other characters in the log are ignored.")
    return 0


def cmd_import(url: str, fetch) -> int:
    kwargs = {"fetch": fetch} if fetch else {}
    try:
        build, changed = guide_maxroll.import_url(url, builds_dir(), **kwargs)
    except ValueError as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 2
    shipped = PROJECT_BUILDS / f"{build.id}.rules.toml"
    mine = builds_dir() / f"{build.id}.rules.toml"
    if shipped.is_file() and not mine.exists():
        shutil.copyfile(shipped, mine)
    _set_build(build.id)
    print(f"Imported {build.name} ({build.id}), guide dated {build.date}")
    if changed:
        print("The guide has changed since the last import.")
    for b in build.brackets:
        when = f"from level {b.min_level}" if b.min_level is not None else "manual only"
        print(f"  {b.profile}: {b.name}  {when}")
    print(f"Crafting rules: {mine}" if mine.exists() else "No crafting rules file for this guide.")
    return 0


def cmd_status(cfg: config.Config) -> int:
    adv = load_advisor(cfg)
    who = adv.character
    print(f"Character: {who.name} ({who.cls}) level {who.level}" if who
          else f"Character: unknown (config level: {cfg.level})")
    if not cfg.character:
        seen = character.names(log_path(cfg))
        if len(seen) > 1:
            # The log also records other players levelling up nearby.
            print(f"  The log names several characters ({', '.join(seen[:6])}).")
            print("  Pin yours with: gear-advisor use <name>")
    print(f"Build: {adv.build.name}, guide dated {adv.build.date}")
    bracket = adv.bracket()
    print(f"Bracket: {bracket.name if bracket else 'none for this level'}")
    stamp = (gamedata_dir() / gamedata.FILES[0]).stat().st_mtime
    print(f"Game data: downloaded {time.strftime('%Y-%m-%d', time.localtime(stamp))}")
    if bracket:
        worn = adv.store.all()
        now = time.time()
        for slot in bracket.slots:
            if slot in worn:
                item, when = worn[slot]
                print(f"  {label(slot)}: {item.name} ({item.base_name}), recorded {int((now - when) // 3600)}h ago")
            else:
                print(f"  {label(slot)}: nothing recorded")
    return 0


def cmd_selftest() -> int:
    """Check that the packaged program has what it needs to draw and to open windows."""
    import tempfile

    from . import notice_draw, passive_map, passives, ui_panel
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory) / "notice.png"
        notice_draw.render_png("Passives 1/2 - next: Attribute: Dexterity", str(out))
        size = out.stat().st_size
        tree = passives.Tree.load(gamedata_dir() / passives.FILE)
        if tree is not None:
            passive_map.render_png(tree, set(), [tree.by_hash(n) for n in tree.numbers()[:3]],
                                   str(Path(directory) / "map.png"))
    ui_panel.Panel().destroy()
    good, engine_line = engine_selftest()
    print(f"selftest {'ok' if good else 'FAILED'}: text drawn ({size} bytes), window made, "
          f"passive tree {'read' if tree else 'absent'}; {engine_line}")
    return 0 if good else 1


def _read(source: str) -> str:
    return sys.stdin.read() if source == "-" else Path(source).read_text()


def main(argv: list[str] | None = None, fetch=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE, file=sys.stderr)
        return 2
    command, args = argv[0], argv[1:]
    try:
        cfg = config.load()
        if command == "import" and len(args) == 1:
            return cmd_import(args[0], fetch)
        if command == "update-data" and not args:
            kwargs = {"fetch": fetch} if fetch else {}
            gamedata.update_data(gamedata_dir(), **kwargs)
            print(f"Game data saved to {gamedata_dir()}")
            return 0
        if command == "status" and not args:
            return cmd_status(cfg)
        if command == "use" and len(args) == 1:
            return cmd_use(cfg, args[0])
        if command in ("eval", "mark") and len(args) == 1:
            adv = load_advisor(cfg)
            text = _read(args[0])
            model = adv.evaluate(text) if command == "eval" else adv.mark_equipped(text)
            print(render(model))
            return 0
        if command == "fetch-engine" and len(args) == 1:
            # Used when packaging: builds the engine folder that ships with the program.
            from . import engine
            engine.install(Path(args[0]).resolve())
            print(f"Engine saved to {args[0]}")
            return 0
        if command == "selftest" and not args:
            return cmd_selftest()
        if command == "wait" and not args:
            from . import winmain
            return winmain.main()
        if command == "run" and args in ([], ["--with-game"]):
            if sys.platform == "win32" and getattr(sys, "frozen", False):
                from . import winmain
                winmain.log_to_file()
            from . import app
            return app.main(cfg, with_game=bool(args))
    except Setup as exc:
        print(exc, file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(USAGE, file=sys.stderr)
    return 2
