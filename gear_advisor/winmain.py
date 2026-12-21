"""Windows: stay in the background, start the tool when the game starts, and wait again
when the game closes."""
import ctypes
import subprocess
import sys
import time
from pathlib import Path

from . import config

QUIT = 3          # the tool's exit code when the player chose Quit in its menu
POLL_S = 5
RETRY_S = 15      # pause after the tool ends with an error, so a broken start cannot spin


def wait_and_run(api, data: Path, launch, sleep=time.sleep, rounds: int | None = None,
                 command: list[str] | None = None) -> None:
    """rounds: how many looks at the game to take before returning; None runs for good."""
    command = command or self_command()
    while rounds is None or rounds > 0:
        if rounds is not None:
            rounds -= 1
        if not api.game_exists():
            sleep(POLL_S)
            continue
        exe = api.game_exe()
        if exe:
            from .ui_input_win import game_dir_from_exe
            data.mkdir(parents=True, exist_ok=True)
            (data / "game_dir.txt").write_text(str(game_dir_from_exe(exe)), encoding="utf-8")
        code = launch(command + ["run", "--with-game"])
        if code == QUIT:
            return
        sleep(RETRY_S if code else POLL_S)


def self_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "gear_advisor"]


def log_to_file() -> None:
    """A program without a console has nowhere to print; keep its messages in a file."""
    directory = config.data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "log.txt"
    if path.is_file() and path.stat().st_size > 1_000_000:
        path.replace(directory / "log.old.txt")
    stream = path.open("a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = stream


def main() -> int:
    log_to_file()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "poe2-gear-advisor-waiter")
    if ctypes.get_last_error() == 183:     # already exists: another copy is waiting
        return 0
    from .ui_input_win import WinApi
    print("poe2-gear-advisor: waiting for the game", flush=True)
    wait_and_run(WinApi(), config.data_dir(),
                 lambda command: subprocess.call(command, creationflags=0x08000000))   # no console window
    return 0
