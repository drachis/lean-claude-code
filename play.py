"""Plays a Godot 4 game from a list of steps, so that a session can press things and see pictures.

    python play.py PROJECT "1 look\\n2 click 640 380\\n3 shot" --out FOLDER [--fresh] [--seconds 60] [--save NAME]

A step on each line: seconds since the main scene was up, what to do, and with what.
    1.5 click 300 200      the left button, at a place in the window
    1.8 rightclick 300 200 the right button
    2 move 300 200         the mouse goes there
    2.5 key Escape         a key is pressed and let go
    3 key Right 1.5        a key is held for that many seconds
    4 look                 the texts and buttons that can be seen, and where they are
    4 shot                 a picture, at most 6 in a run

Nothing is put in the game: play.gd is run from here. The game gets a user folder of its own for each project, so the
player's saves are never touched; it is kept between runs, and --fresh empties it. LEAN_PLAY_HOME says where those are.
Several runs of one game may go at once, each with a --save of its own; --start-from branches off from another.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("play.gd")
MARK = "; written by play.py for one run, safe to delete"
# no_focus: the window does not take the keyboard. Warnings off: a project that makes them errors would refuse play.gd.
OVERRIDE = f"{MARK}\n[display]\n\nwindow/size/no_focus=true\n\n[debug]\n\ngdscript/warnings/enable=false\n"
ARGS = {"click": 2, "rightclick": 2, "move": 2, "key": 1, "look": 0, "shot": 0, "quit": 0}
TROUBLE = ("ERROR:", "WARNING:", "SCRIPT ERROR:", "USER ERROR:", "USER WARNING:", "USER SCRIPT ERROR:", "SHADER ERROR:")
MOST = 20               # different errors and warnings told


class CannotPlay(Exception):
    """Told to the session as an error it can act on."""


def parse(steps: str) -> list[list]:
    """The steps as [seconds, verb, ...], in order of time, ending with a quit."""
    out = []
    for n, row in enumerate(steps.splitlines(), 1):
        w = row.split()
        if not w or w[0].startswith("#"):
            continue
        try:
            when, verb, args = float(w[0]), w[1], w[2:]
            hold = verb == "key" and len(args) == 2
            if len(args) != ARGS[verb] + hold or not 0 <= when < math.inf:
                raise ValueError
            if verb in ("click", "rightclick", "move"):
                args = [float(a) for a in args]
            elif verb == "key":
                args = [args[0], float(args[1]) if hold else 0.0]
            if not all(math.isfinite(a) for a in args if isinstance(a, float)):
                raise ValueError
        except (ValueError, IndexError, KeyError):
            raise CannotPlay(f"cannot read step line {n}: {row.strip()!r}. A line is: seconds, then click X Y, rightclick X Y, move X Y, "
                             "key NAME [seconds held], look, shot or quit") from None
        out.append([when, verb, *args])
    if not out:
        raise CannotPlay('there are no steps. For a first look: "1 look" and "1 shot" on two lines')
    out.sort(key=lambda s: s[0])
    if not any(s[1] == "quit" for s in out):
        last = max(s[0] + (s[3] if s[1] == "key" else 0) for s in out)
        out.append([last + 0.5, "quit"])
    return out


def godot() -> str:
    """The program named by GODOT or GODOT_PATH, a folder that holds it included, or godot on the PATH."""
    for name in ("GODOT", "GODOT_PATH"):
        if not (value := os.environ.get(name)):
            continue
        at = Path(value)
        if at.is_file():
            return str(at.resolve())
        if at.suffix == ".app":
            at = at / "Contents" / "MacOS"
        found = sorted((f for f in at.glob("*") if f.is_file() and f.name.lower().startswith("godot")
                        and not f.stem.endswith("_console") and (os.name != "nt" or f.suffix.lower() == ".exe")),
                       key=lambda f: (f.name != at.name, f.name))
        if found:
            return str(found[0].resolve())
        if found_on_path := shutil.which(value):
            return found_on_path
        raise CannotPlay(f"Godot not found: {name} is {value!r}, which is not the Godot program or a folder holding it")
    if found_on_path := shutil.which("godot") or shutil.which("godot4"):
        return found_on_path
    raise CannotPlay("Godot not found: set the environment variable GODOT to the Godot 4 program, or put godot on the PATH")


def home(root: Path) -> Path:
    """Where this project's user folder is kept."""
    plugin = os.environ.get("CLAUDE_PLUGIN_DATA")
    base = os.environ.get("LEAN_PLAY_HOME") or (Path(plugin) / "play" if plugin else
        Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "lean-play" if os.name == "nt" else
        Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "lean-play")
    key = os.path.normcase(root)
    return Path(base).resolve() / f"{root.name}-{hashlib.sha1(key.encode()).hexdigest()[:10]}"


def apart(user: Path) -> dict[str, str]:
    """The environment in which Godot keeps user:// inside that folder."""
    name = "APPDATA" if os.name == "nt" else "HOME" if sys.platform == "darwin" else "XDG_DATA_HOME"
    return {**os.environ, name: str(user)}


def stop(p: subprocess.Popen) -> None:
    """Ends it and what it started: the _console.exe on Windows runs the real Godot as a child."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, stdin=subprocess.DEVNULL)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.kill()
    p.wait(10)


def run(command: list[str], env: dict, seconds: float, log: Path) -> tuple[int | None, str]:
    """(exit code, output). The code is None when it was stopped for taking too long."""
    with log.open("wb") as out:
        p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                             start_new_session=os.name != "nt")
        try:
            code = p.wait(seconds)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if p.poll() is None:
                stop(p)
    return code, log.read_text("utf-8", "replace")


def troubles(output: str) -> list[str]:
    """The engine's errors and warnings, each with where it was, the same ones counted once."""
    rows, found = output.splitlines(), Counter()
    for i, row in enumerate(rows):
        if row.startswith(TROUBLE):
            at = rows[i + 1].strip() if i + 1 < len(rows) and rows[i + 1].lstrip().startswith("at:") else ""
            found[f"{row.strip()[:300]} {at[:200]}".strip()] += 1
    out = [f"  {f'{n} times: ' if n > 1 else ''}{what}" for what, n in list(found.items())[:MOST]]
    return out + ([f"  and {len(found) - MOST} others"] if len(found) > MOST else [])


def until(f: Path) -> float:
    """For how many seconds more a mark made by mark() holds."""
    try:
        return float(f.read_text("utf-8")) - time.time()
    except (OSError, ValueError):
        return 0


def remove(f: Path) -> None:
    """Windows refuses while another run is reading it, which is over in a moment."""
    for _ in range(100):
        try:
            return f.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(0.02)
    f.unlink(missing_ok=True)


def empty(folder: Path) -> None:
    """Windows holds on to the files of a game for a moment after it has ended."""
    for _ in range(50):
        try:
            return shutil.rmtree(folder)
        except PermissionError:
            time.sleep(0.1)
    raise CannotPlay(f"{folder} is still in use by a game: is one still running?")


@contextmanager
def alone(f: Path, most: float):
    """One at a time, among processes too. A mark left by one that was cut off runs out by itself."""
    end = time.time() + most
    while True:
        try:
            with os.fdopen(os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY), "w") as mark:
                mark.write(str(time.time() + most))
            break
        except (FileExistsError, PermissionError):      # Windows says the second while a file is being removed
            try:
                over = f.stat().st_size and until(f) <= 0 and time.time() - f.stat().st_mtime > 1
            except OSError:
                over = False
            if over:
                remove(f)
            elif time.time() > end + 5:
                raise CannotPlay(f"another run does not let go of {f}: delete it if none is going") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        remove(f)


def rewritten(root: Path) -> set[str]:
    r = subprocess.run(["git", "status", "--porcelain", "-uno"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return set(r.stdout.splitlines())


def borrow(root: Path) -> Path | None:
    """In a git worktree, takes what the main copy has imported, which can save minutes. Returns the main copy."""
    r = subprocess.run(["git", "rev-parse", "--show-toplevel", "--path-format=absolute", "--git-common-dir"], cwd=root,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or len(rows := r.stdout.splitlines()) != 2 or Path(rows[1]).name != ".git":
        return None
    main = Path(rows[1]).parent / root.relative_to(Path(rows[0]).resolve())
    if main.resolve() == root or not (main / ".godot/uid_cache.bin").is_file():
        return None
    mark = main / ".godot/uid_cache.bin"             # last, as it says that the rest is there
    shutil.copytree(main / ".godot", root / ".godot", dirs_exist_ok=True, ignore=lambda at, names: {"editor", mark.name} & set(names))
    shutil.copy2(mark, root / ".godot" / mark.name)
    return main


def play(root: Path, steps: str, fresh: bool = False, seconds: int = 60, save: str = "main", start_from: str = "",
         scene: str = "") -> tuple[str, list[bytes]]:
    """Runs the project's main scene, does the steps and ends it. Returns a report and the pictures as JPEG. Several runs may go
    at once, each with a save of its own; start_from makes that save a copy of another one. scene starts there instead."""
    root, todo = Path(root).resolve(), parse(steps)
    with ready(root, fresh, seconds, save, start_from, scene) as (exe, user, ours, notes, scene):
        report, pictures = _play(root, todo, exe, user, seconds, ours, scene)
    return "\n".join([*notes, report]), pictures


@contextmanager
def ready(root: Path, fresh: bool, seconds: int, save: str, start_from: str, scene: str):
    """All that has to be so before Godot starts, and is undone after: (program, user folder, whether override.cfg is ours, notes, scene)."""
    if not (root / "project.godot").is_file():
        raise CannotPlay(f"no project.godot in {root}: give the folder of a Godot project")
    for name in filter(None, (save, start_from)):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
            raise CannotPlay(f"{name!r} cannot be the name of a save: use letters, digits, - and _")
    scene = scene.removeprefix("res://")
    if scene and not (scene.endswith((".tscn", ".scn")) and (at := (root / scene).resolve()).is_file() and at.is_relative_to(root)):
        near = sorted(f.relative_to(root).as_posix() for f in root.rglob(Path(scene).stem + ".tscn"))[:5] if re.fullmatch(r"[\w./ -]+", scene) else []
        raise CannotPlay(f"no scene {scene} in the project" + (f"; there is {', '.join(near)}" if near else ""))
    exe, saves, notes = godot(), home(root), []
    saves.mkdir(parents=True, exist_ok=True)
    user, busy, override = saves / save, saves / f"{save}.busy", root / "override.cfg"
    if start_from and not (saves / start_from).is_dir():
        raise CannotPlay(f"there is no save {start_from!r}; there is {', '.join(sorted(f.name for f in saves.iterdir() if f.is_dir())) or 'none yet'}")
    # a fresh clone, or an import that was cut off: Godot would stop with a dialog on the person's screen
    ready = root / ".godot" / "uid_cache.bin"
    if not ready.is_file():
        most = max(seconds, 300)
        with alone(saves / "import.lock", most + 15):
            if not ready.is_file() and (main := borrow(root)):
                notes.append(f"what Godot imports was copied from {main.name}, the main copy of this worktree. If assets differ here, "
                             "delete .godot and it is imported anew")
            if not ready.is_file():
                (saves / "import").mkdir(exist_ok=True)
                before = rewritten(root)
                if run([exe, "--headless", "--path", str(root), "--import"], apart(saves / "import"), most, saves / "import.log")[0] is None:
                    raise CannotPlay(f"importing the project took more than {most} s: open it once in the Godot editor, then play")
                if more := len(rewritten(root) - before):
                    notes.append(f"the project was imported for the first time, and this Godot rewrote {more} files that git tracks, as opening "
                                 "it in the editor would: do not commit them by accident")
    with alone(saves / "start.lock", 10):
        if (left := until(busy)) > 0:
            raise CannotPlay(f"the save {save!r} is in use by another run, for {left:.0f} s at most: give this run a save of its own, "
                             f"and start_from={save!r} to go on from there")
        if start_from and until(saves / f"{start_from}.busy") > 0:
            raise CannotPlay(f"the save {start_from!r} is in use by another run, so it cannot be copied yet")
        if (fresh or start_from) and start_from != save and user.exists():
            empty(user)
        busy.write_text(str(time.time() + seconds + 15), "utf-8")
        if start_from and start_from != save:
            shutil.copytree(saves / start_from, user)
        user.mkdir(exist_ok=True)
        ours = not override.exists() or override.read_text("utf-8", "replace").startswith(MARK)
        if ours and not override.exists():
            override.write_text(OVERRIDE, "utf-8", newline="\n")
    try:
        yield exe, user, ours, notes, scene
    finally:
        with alone(saves / "start.lock", 10):
            remove(busy)
            if ours and not any(until(f) > 0 for f in saves.glob("*.busy")):       # the last one out
                remove(override)


def _play(root: Path, todo: list[list], exe: str, user: Path, seconds: int, ours: bool, scene: str) -> tuple[str, list[bytes]]:
    env = apart(user)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        temp = Path(temp)
        (temp / "steps.json").write_text(json.dumps(todo), "utf-8")
        # off the screen, so the real mouse cannot reach into the run; no sound
        code, output = run([exe, "--path", str(root), "--windowed", "--position", "-20000,-20000", "--audio-driver", "Dummy",
                            "--script", str(SCRIPT), "--", str(temp / "steps.json"), str(temp),
                            *(["res://" + scene] if scene else [])], env, seconds, temp / "play.log")
        pictures = [f.read_bytes() for f in sorted(temp.glob("*.jpg"))]

    said = [row[5:] for row in output.splitlines() if row.startswith("PLAY ")]
    report = [f"window {row[7:].replace(' ', 'x')}" if row.startswith("window ") else row for row in said if row != "done"]
    if not ours:
        report.append("the game has an override.cfg of its own, which was left alone: the window may take the keyboard")
    if code is None:
        report.append(f"timed out: stopped after {seconds} s, before the steps were done")
    elif "done" not in said:
        report.append(f"the game ended before the steps were done (exit code {code}). Its last lines:")
        report += [f"  {row}" for row in output.splitlines()[-10:]]
    if bad := troubles(output):
        report += ["engine errors and warnings:", *bad]
    return "\n".join(report), pictures


def main() -> None:
    ap = argparse.ArgumentParser(description="Play a Godot 4 game from a list of steps.")
    ap.add_argument("project")
    ap.add_argument("steps", help=r'a step on each line; "\n" between them also works')
    ap.add_argument("--out", default=".", help="the folder for the pictures")
    ap.add_argument("--fresh", action="store_true", help="start with no saved progress")
    ap.add_argument("--seconds", type=int, default=60, help="stop the run after this long")
    ap.add_argument("--save", default="main", help="which save to play on; runs at the same time need one each")
    ap.add_argument("--start-from", default="", metavar="SAVE", help="make that save a copy of this one first")
    ap.add_argument("--scene", default="", help="start in this scene of the project instead of its main one")
    a = ap.parse_args()
    try:
        report, pictures = play(Path(a.project), a.steps.replace("\\n", "\n"), a.fresh, a.seconds, a.save, a.start_from, a.scene)
    except CannotPlay as e:
        sys.exit(f"cannot play: {e}")
    sys.stdout.reconfigure(errors="replace")
    print(report)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for n, data in enumerate(pictures, 1):
        (out / f"{n}.jpg").write_bytes(data)
        print(out / f"{n}.jpg")


if __name__ == "__main__":
    main()
