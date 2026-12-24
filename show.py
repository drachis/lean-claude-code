"""Learns from a person: opens a level for them to play, writes down what they did, and makes a short list of what came of it.

    uv run --no-project --python 3.12 show.py PROJECT SCENE.tscn        a window opens; play, and close it when done
    uv run --no-project --python 3.12 show.py PROJECT --read FILE       the list again, from a recording

The list goes into the game's repo, .game/shown/SCENE.json: each change in the game with where the player stood and what they had pressed
just before, and where they waited. Moves read it with bot.shown(). The recording itself stays on this computer.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import play

SCRIPT = Path(__file__).resolve().with_name("show.gd")
NOISE = 25              # as in show.gd: what changes more often is a clock, not something that happened
WALKS = re.compile(r"left|right|up|down|aim|run|walk|move", re.I)      # controls that say where to, and not what was done
PLAYERS = re.compile(r"(^|/)Player(/|$)")


def digest(rows: list[dict]) -> dict:
    """{"scenes": [...], "changes": [{t, of, what, was, now, at, stood, pressed}], "waits": [[x, y, seconds]]} from the rows of a recording."""
    often: dict[tuple, int] = {}
    for r in rows:
        if "what" in r:
            often[r["script"], r["what"]] = often.get((r["script"], r["what"]), 0) + 1
    scenes, changes, waits, pressed, me, keys, since = [], [], [], [], None, set(), 0.0
    for r in rows:
        t = r["t"]
        if "scene" in r:
            scenes.append(r["scene"])
            if len(scenes) > 1:
                changes.append({"t": t, "of": "the game", "what": "scene", "was": scenes[-2], "now": r["scene"], "at": None, "stood": me, "pressed": last(pressed, t)})
        elif "keys" in r:
            if me and r["me"] != me and t - since >= 1:
                waits.append([*me, round(t - since, 1)])
            if r["me"] != me:
                since = t
            me = r["me"]
            pressed += [(k, t, me) for k in r["keys"] if k not in keys and not WALKS.search(k)]
            keys = set(r["keys"])
        elif "gone" in r:
            changes.append({"t": t, "of": r["gone"], "what": "there", "was": True, "now": False, "at": None, "stood": me, "pressed": last(pressed, t)})
        elif often[r["script"], r["what"]] <= NOISE and not PLAYERS.search(r["of"]):
            changes.append({"t": t, "of": r["of"], "script": r["script"], "what": r["what"], "was": r["was"], "now": r["now"], "at": r["at"],
                            "stood": me, "pressed": last(pressed, t)})
    return {"scenes": scenes, "changes": changes, "waits": waits}


def last(pressed: list[tuple], t: float) -> list[list]:
    """The last three things that were pressed within ten seconds: [control, how long before, where the player stood]."""
    return [[k, round(t - then, 1), at] for k, then, at in pressed[-3:] if t - then <= 10]


def told(d: dict, most: int = 40) -> str:
    out = [f"{len(d['changes'])} changes in {', '.join(d['scenes'])}"]
    for c in d["changes"][:most]:
        by = "; pressed " + ", ".join(f"{k} {s} s before at {at}" for k, s, at in c["pressed"]) if c["pressed"] else ""
        out.append(f"{c['t']:7.1f} s  {c['of']}{' at ' + str(c['at']) if c['at'] else ''}: {c['what']} {c['was']} -> {c['now']}; stood at {c['stood']}{by}")
    if len(d["changes"]) > most:
        out.append(f"... and {len(d['changes']) - most} more, in the file")
    if d["waits"]:
        long = sorted(d["waits"], key=lambda w: -w[2])[:12]
        out.append("waited longest at " + ", ".join(f"({x}, {y}) {s} s" for x, y, s in long))
    return "\n".join(out)


def read(f: Path) -> list[dict]:
    rows = []
    for line in f.read_text("utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:              # the window was closed in the middle of a row
            pass
    return rows


def record(root: Path, scene: str, seconds: float = 0) -> Path:
    """Opens the level with a save of its own, so that the person's own progress is not touched. seconds: a test, out of sight and without a person."""
    scene = scene.removeprefix("res://")
    name = f"shown-{re.sub(r'[^A-Za-z0-9_-]', '_', Path(scene).stem)[-24:]}"
    folder = play.home(root) / "shown"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{Path(scene).stem}-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    where = ["--position", "-20000,-20000", "--audio-driver", "Dummy"] if seconds else ["--position", "120,120"]
    with play.ready(root, True, 3 * 3600, name, "", scene) as (exe, user, *_):
        with f.with_suffix(".log").open("wb") as log:
            subprocess.call([exe, "--path", str(root), "--windowed", *where, "--script", str(SCRIPT), "--", f.as_posix(), "res://" + scene, *([str(seconds)] if seconds else [])],
                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=play.apart(user))
    return f


def main() -> int:
    ap = argparse.ArgumentParser(description="A person plays a level, and what they did becomes something the playtester can learn from.")
    ap.add_argument("project")
    ap.add_argument("scene", nargs="?")
    ap.add_argument("--read", metavar="FILE", help="no game: make the list from a recording")
    ap.add_argument("--seconds", type=float, default=0, help="a test: record this long, out of sight, with nobody playing")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(a.project).resolve()
    if not a.read and not a.scene:
        ap.error("give the scene to play, or --read a recording")
    f = Path(a.read) if a.read else record(root, a.scene, a.seconds)
    if not f.is_file() or not (rows := read(f)):
        sys.exit(f"nothing was recorded; what the engine said is in {f.with_suffix('.log')}")
    d = digest(rows)
    print(told(d))
    print(f"the recording: {f}")
    if d["scenes"] and not a.seconds:
        to = root / ".game/shown" / f"{Path(d['scenes'][0]).stem}.json"
        to.parent.mkdir(parents=True, exist_ok=True)
        row = lambda x: "  " + json.dumps(x, ensure_ascii=False)
        to.write_text("{\n \"scenes\": " + json.dumps(d["scenes"]) + ",\n \"changes\": [\n" + ",\n".join(map(row, d["changes"])) + "\n ],\n \"waits\": "
                      + json.dumps(d["waits"]) + "\n}\n", "utf-8", newline="\n")
        print(f"for the playtester: {to.relative_to(root).as_posix()}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except play.CannotPlay as e:
        sys.exit(f"cannot play: {e}")
