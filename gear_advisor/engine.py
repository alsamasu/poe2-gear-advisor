"""Path of Building's calculation engine, run as a worker process: it is sent the
character once and then one item per hover, and answers with the character's numbers
with and without that item. No GUI imports here."""
import json
import os
import queue
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

# The engine (release v0.27.0) and the LuaJIT commit that release is built against, both
# by commit so that what is downloaded and run cannot change under the same name. The
# engine is written in that LuaJIT's dialect, so the system's own LuaJIT cannot run it.
POB_COMMIT = "fe64d19f40608af7595d4a737441c7651aa33e2f"
LUAJIT_COMMIT = "2460b3ff93a1c955de3d62cfc825de7d68dc272e"
POB_URL = f"https://codeload.github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tar.gz/{POB_COMMIT}"
LUAJIT_URL = f"https://codeload.github.com/LuaJIT/LuaJIT/tar.gz/{LUAJIT_COMMIT}"
WORKER = Path(__file__).with_name("pob_worker.lua")
_MARK = "engine.json"

# The tool's slot names against the engine's. Flasks and charms are not modelled.
SLOTS = {"Weapon": "Weapon 1", "Offhand": "Weapon 2", "Weapon2": "Weapon 1 Swap",
         "Offhand2": "Weapon 2 Swap", "Helm": "Helmet", "BodyArmour": "Body Armour",
         "Gloves": "Gloves", "Boots": "Boots", "Amulet": "Amulet", "Ring": "Ring 1",
         "Ring2": "Ring 2", "Belt": "Belt"}
DAMAGE, TOUGHNESS = "CombinedDPS", "TotalEHP"
_ORDER = {"UPGRADE": 3, "MIXED": 2, "SIDEGRADE": 1, "WORSE": 0}


@dataclass
class Outcome:
    kind: str                 # UPGRADE | MIXED | SIDEGRADE | WORSE
    damage: float | None      # percent change; None when there was none to compare with
    toughness: float | None


def _change(old: float, new: float) -> float | None:
    return (new - old) / old * 100 if old > 0 else None


def judge(base: dict, new: dict, margin: float) -> Outcome:
    """Damage and toughness are judged side by side: no exchange rate between them."""
    damage = _change(base.get(DAMAGE, 0), new.get(DAMAGE, 0))
    toughness = _change(base.get(TOUGHNESS, 0), new.get(TOUGHNESS, 0))
    changes = [c for c in (damage, toughness) if c is not None]
    if damage is None and new.get(DAMAGE, 0) > 0:
        changes.append(float("inf"))
    up = any(c > margin for c in changes)
    down = any(c < -margin for c in changes)
    kind = "MIXED" if up and down else "UPGRADE" if up else "WORSE" if down else "SIDEGRADE"
    return Outcome(kind, damage, toughness)


def rank(outcome: Outcome) -> tuple:
    return _ORDER[outcome.kind], (outcome.damage or 0) + (outcome.toughness or 0)


def numbers(outcome: Outcome) -> str:
    parts = [f"{name} {value:+.0f}%" for name, value in
             (("damage", outcome.damage), ("toughness", outcome.toughness)) if value is not None]
    return ", ".join(parts)


def headline(outcome: Outcome) -> str:
    return f"{outcome.kind}: {numbers(outcome)}" if numbers(outcome) else outcome.kind


class Engine:
    def __init__(self, command: list[str], cwd: Path | None = None, env: dict | None = None,
                 timeout: float = 2.0, load_timeout: float = 60.0):
        self._command, self._cwd, self._env = command, cwd, env
        self._timeout, self._load_timeout = timeout, load_timeout
        self._proc: subprocess.Popen | None = None
        self._replies: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._loaded: str | None = None
        self.ready = False
        self.loads = 0
        self.skill: str | None = None       # the main skill the damage number is for
        self.skipped: list[str] = []        # worn slots the engine could not read
        self.error: str | None = None

    def start(self) -> bool:
        """Blocks until the engine has loaded; a few seconds for the real one."""
        with self._lock:
            try:
                # No console window for the worker on Windows.
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                self._proc = subprocess.Popen(self._command, cwd=self._cwd, env=self._env, text=True,
                                              encoding="utf-8", stdin=subprocess.PIPE,
                                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                              creationflags=flags)
            except OSError as exc:
                self.error = str(exc)
                return False
            threading.Thread(target=self._read, args=(self._proc,), daemon=True).start()
            hello = self._wait(self._load_timeout)
            self.ready = bool(hello and hello.get("ready"))
            if not self.ready:
                self.error = (hello or {}).get("error", "engine did not answer")
                self._stop()
            return self.ready

    def _read(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            if line.startswith("@@"):
                try:
                    self._replies.put(json.loads(line[2:]))
                except ValueError:
                    pass
        self._replies.put(None)

    def _wait(self, timeout: float) -> dict | None:
        try:
            return self._replies.get(timeout=timeout)
        except queue.Empty:
            return None

    def _ask(self, request: dict, timeout: float) -> dict | None:
        try:
            self._proc.stdin.write(json.dumps(request) + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError):
            answer = None
        else:
            answer = self._wait(timeout)
        if answer is None:
            # Out of step with the worker from here on, so it is not used again.
            self.error = "engine stopped answering"
            self._stop()
        return answer

    def holds(self, character: dict) -> bool:
        return self.ready and self._loaded == json.dumps(character, sort_keys=True)

    def load(self, character: dict) -> bool:
        """Give the engine the character to compare against. Takes seconds: it also works
        out which of the guide's skills is the main one."""
        with self._lock:
            if not self.ready:
                return False
            self._loaded = None
            answer = self._ask(dict(character, cmd="load"), self._load_timeout)
            if not answer or not answer.get("ok"):
                self.error = (answer or {}).get("error", self.error)
                return False
            self._loaded = json.dumps(character, sort_keys=True)
            self.loads += 1
            self.skill = answer.get("skill")
            self.skipped = list(answer.get("skipped") or [])
            return True

    def compare(self, slot: str, raw: str) -> tuple[dict, dict] | None:
        """The loaded character's numbers as worn and with this item in the slot; None
        when the engine cannot say."""
        with self._lock:
            if not self.ready or self._loaded is None:
                return None
            answer = self._ask({"cmd": "compare", "slot": slot, "raw": raw}, self._timeout)
            if not answer or not answer.get("ok"):
                return None
            return answer["base"], answer["new"]

    def _stop(self) -> None:
        self.ready = False
        if self._proc is not None:
            self._proc.kill()
            for stream in (self._proc.stdin, self._proc.stdout):
                try:
                    stream.close()
                except OSError:
                    pass
            self._proc.wait()
            self._proc = None

    def close(self) -> None:
        with self._lock:
            self._stop()


# ---------------------------------------------------------------------- installing
def wanted(member: str) -> str | None:
    """Where a file of the engine's source archive is kept, or None when it is not needed.
    The archive is mostly images and Windows programs."""
    parts = PurePosixPath(member).parts[1:]
    if not parts or member.startswith("/") or ".." in parts:
        return None
    if parts == ("LICENSE.md",):
        return "LICENSE-PathOfBuilding.md"
    if parts[:2] == ("runtime", "lua") and len(parts) > 2:
        return "/".join(("lua",) + parts[2:])
    if parts[0] != "src" or len(parts) < 2 or parts[1] == "Export":
        return None
    if parts[1] == "TreeData" and not member.endswith(".lua"):
        return None
    return "/".join(parts)


def binaries(platform: str = sys.platform) -> list[str]:
    """The built LuaJIT's files, the program first."""
    return ["luajit.exe", "lua51.dll"] if platform == "win32" else ["luajit"]


def locate(data: Path, program: Path | None) -> Path:
    """Where the engine is: shipped next to the packaged program when it is complete
    there, else the folder it is downloaded into."""
    if program is not None and installed(program / "engine"):
        return program / "engine"
    return data / "engine"


def installed(directory: Path) -> bool:
    try:
        mark = json.loads((directory / _MARK).read_text())
    except (OSError, ValueError):
        return False
    return mark == {"pob": POB_COMMIT, "luajit": LUAJIT_COMMIT}


def _open(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=120)


def install(directory: Path, fetch=_open, run=subprocess.run) -> None:
    """Download the engine and build its LuaJIT. Nothing is put in place unless all of it
    worked. Needs make and a C compiler."""
    part = directory.with_name(directory.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    part.mkdir(parents=True)
    with fetch(POB_URL) as stream, tarfile.open(fileobj=stream, mode="r|gz") as archive:
        for member in archive:
            keep = wanted(member.name) if member.isfile() else None
            if keep is None:
                continue
            target = part / keep
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, open(target, "wb") as out:
                shutil.copyfileobj(source, out)
    build = part / "luajit-build"
    with fetch(LUAJIT_URL) as stream, tarfile.open(fileobj=stream, mode="r|gz") as archive:
        archive.extractall(build, filter="data")
    source = next(build.iterdir())
    run(["make", "-C", str(source), f"-j{os.cpu_count() or 2}"], check=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in binaries():
        shutil.copy2(source / "src" / name, part / name)
    shutil.copy2(source / "COPYRIGHT", part / "LICENSE-LuaJIT.txt")
    shutil.rmtree(build)
    (part / _MARK).write_text(json.dumps({"pob": POB_COMMIT, "luajit": LUAJIT_COMMIT}))
    shutil.rmtree(directory, ignore_errors=True)
    part.replace(directory)


def open_engine(directory: Path) -> Engine:
    lua = directory / "lua"
    env = dict(os.environ, LUA_PATH=f"{lua}/?.lua;{lua}/?/init.lua;./?.lua", LUA_CPATH="")
    return Engine([str(directory / binaries()[0]), str(WORKER)], cwd=directory / "src", env=env)


def bring_up(directory: Path, say=lambda line: None, install=install, open_=open_engine) -> Engine | None:
    """A started engine, downloading it first when it is not there; None when that is
    not possible, with the reason passed to say. Blocks for as long as that takes."""
    try:
        if not installed(directory):
            say("fetching the Path of Building engine (one time, about 500 MB)")
            install(directory)
        running = open_(directory)
        if running.start():
            say("Path of Building engine ready")
            return running
        say(f"Path of Building engine did not start: {running.error}")
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError, StopIteration) as exc:
        say(f"Path of Building engine unavailable: {exc}")
    return None
