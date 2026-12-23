"""Plays a Godot 4 game from a list of steps, so that a session can press things and see pictures.

    python play.py PROJECT "1 look\\n2 click 640 380\\n3 shot" --out FOLDER [--fresh] [--seconds 60]

A step on each line: seconds since the main scene was up, what to do, and with what.
    1.5 click 300 200      the left button, at a place in the window
    2 move 300 200         the mouse goes there
    2.5 key Escape         a key is pressed and let go
    3 key Right 1.5        a key is held for that many seconds
    4 look                 the texts and buttons that can be seen, and where they are
    4 shot                 a picture, at most 6 in a run

Nothing is put in the game: play.gd is run from here. The game gets a user folder of its own for each project, so the
player's saves are never touched; it is kept between runs, and --fresh empties it. LEAN_PLAY_HOME says where those are.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("play.gd")
MARK = "; written by play.py for one run, safe to delete"
# no_focus: the window does not take the keyboard. Warnings off: a project that makes them errors would refuse play.gd.
OVERRIDE = f"{MARK}\n[display]\n\nwindow/size/no_focus=true\n\n[debug]\n\ngdscript/warnings/enable=false\n"
ARGS = {"click": 2, "move": 2, "key": 1, "look": 0, "shot": 0, "quit": 0}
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
            if verb in ("click", "move"):
                args = [float(a) for a in args]
            elif verb == "key":
                args = [args[0], float(args[1]) if hold else 0.0]
            if not all(math.isfinite(a) for a in args if isinstance(a, float)):
                raise ValueError
        except (ValueError, IndexError, KeyError):
            raise CannotPlay(f"cannot read step line {n}: {row.strip()!r}. A line is: seconds, then click X Y, move X Y, "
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


def play(root: Path, steps: str, fresh: bool = False, seconds: int = 60) -> tuple[str, list[bytes]]:
    """Runs the project's main scene, does the steps and ends it. Returns a report and the pictures as JPEG."""
    root = Path(root).resolve()
    if not (root / "project.godot").is_file():
        raise CannotPlay(f"no project.godot in {root}: give the folder of a Godot project")
    todo, exe, user = parse(steps), godot(), home(root)
    busy = user.with_name(user.name + ".busy")      # two runs at once would share the saves and the override
    busy.parent.mkdir(parents=True, exist_ok=True)
    if busy.exists() and (left := float(busy.read_text("utf-8") or 0) - time.time()) > 0:
        raise CannotPlay(f"this game is being played by another session: try again when that is over, in {left:.0f} s at the latest")
    imported = (root / ".godot").is_dir()
    busy.write_text(str(time.time() + seconds + (15 if imported else max(seconds, 300) + 15)), "utf-8")
    try:
        return _play(root, todo, exe, user, fresh, seconds)
    finally:
        busy.unlink(missing_ok=True)


def _play(root: Path, todo: list[list], exe: str, user: Path, fresh: bool, seconds: int) -> tuple[str, list[bytes]]:
    if fresh and user.exists():
        shutil.rmtree(user)
    user.mkdir(parents=True, exist_ok=True)
    env = apart(user)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        temp = Path(temp)
        if not (root / ".godot").is_dir():          # a fresh clone: nothing is imported yet
            most = max(seconds, 300)
            if run([exe, "--headless", "--path", str(root), "--import"], env, most, temp / "import.log")[0] is None:
                shutil.rmtree(root / ".godot", ignore_errors=True)         # half made: do it again next time
                raise CannotPlay(f"importing the project took more than {most} s: open it once in the Godot editor, then play")
        (temp / "steps.json").write_text(json.dumps(todo), "utf-8")
        override = root / "override.cfg"
        ours = not override.exists() or override.read_text("utf-8", "replace").startswith(MARK)
        try:
            if ours:
                override.write_text(OVERRIDE, "utf-8", newline="\n")
            # off the screen, so the real mouse cannot reach into the run; no sound
            code, output = run([exe, "--path", str(root), "--windowed", "--position", "-20000,-20000", "--audio-driver", "Dummy",
                                "--script", str(SCRIPT), "--", str(temp / "steps.json"), str(temp)], env, seconds, temp / "play.log")
        finally:
            if ours:
                override.unlink(missing_ok=True)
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
    a = ap.parse_args()
    try:
        report, pictures = play(Path(a.project), a.steps.replace("\\n", "\n"), a.fresh, a.seconds)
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
