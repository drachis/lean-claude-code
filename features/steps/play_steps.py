import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from behave import given, then, when

import play
from parts_steps import talk
from steps import ROOT, git, sh


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*")
            if p.is_file() and ".godot" not in p.relative_to(folder).parts}


def played(c, steps, *more):
    c.before = files(c.root)
    c.done = sh(c, sys.executable, ROOT / "play.py", c.root, steps.replace("; ", "\n"), "--out", c.tmp / "pictures", *more,
                cwd=c.tmp)
    c.report = c.done.stdout + c.done.stderr


def calls(c):
    return [json.loads(x) for x in (c.tmp / "godot.json.log").read_text("utf-8").splitlines()]


def plan(c, **more):
    c.godot = {**getattr(c, "godot", {}), **more}
    (c.tmp / "godot.json").write_text(json.dumps(c.godot), "utf-8")


@given("a Godot project folder with a stand-in for Godot")
def _(c):
    c.root = c.tmp / "game"
    (c.root / ".godot").mkdir(parents=True)
    (c.root / ".godot/uid_cache.bin").touch()
    (c.root / "project.godot").write_text("config_version=5\n", "utf-8")
    plan(c)
    exe = c.tmp / ("stand-in.cmd" if os.name == "nt" else "stand-in")
    code = ROOT / "features/fake_godot.py"
    exe.write_text(f'@"{sys.executable}" "{code}" %*\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{code}" "$@"\n', "utf-8")
    exe.chmod(0o755)
    c.env.pop("GODOT_PATH", None)
    c.env.update(GODOT=str(exe), FAKE_GODOT=str(c.tmp / "godot.json"), LEAN_PLAY_HOME=str(c.tmp / "users"))


@given("the game has its own override.cfg")
def _(c): (c.root / "override.cfg").write_text("[display]\n", "utf-8")


@given("the game has not been imported")
def _(c): shutil.rmtree(c.root / ".godot")


@given("the game's import was cut off")
def _(c): (c.root / ".godot/uid_cache.bin").unlink()


@given("the game prints the same engine error twice")
def _(c): plan(c, output=["SCRIPT ERROR: Invalid call.", "   at: _ready (res://main.gd:3)"] * 2)


@given("the game never ends")
def _(c): plan(c, hang=True)


@given("the folder has no project.godot")
def _(c): (c.root / "project.godot").unlink()


@given("GODOT names something that is not there")
def _(c): c.env["GODOT"] = str(c.tmp / "nowhere")


@given("GODOT names a folder with the program and a console twin")
def _(c):
    folder = c.tmp / "Godot_v4.exe"
    folder.mkdir()
    for name in ("Godot_v4.exe", "Godot_v4_console.exe"):
        (folder / name).write_bytes(b"")
    c.folder = folder


@given('a copy of the demo "{name}" that was never imported')
def _(c, name):
    c.root = c.tmp / "demo"
    shutil.copytree(c.demos / name, c.root, ignore=shutil.ignore_patterns(".godot"))
    c.env["GODOT"] = c.real_godot


@when('the game is played with "{steps}"')
def _(c, steps): played(c, steps)


@when('the game is played afresh with "{steps}"')
def _(c, steps): played(c, steps, "--fresh")


@when('the game is played for at most {seconds:d} seconds with "{steps}"')
def _(c, seconds, steps): played(c, steps, "--seconds", seconds)


@then('the play report mentions "{text}"')
def _(c, text): assert text.replace('\\"', '"') in c.report, c.report


@then('the play report does not mention "{text}"')
def _(c, text): assert text not in c.report, c.report


@then('playing is refused, mentioning "{text}"')
def _(c, text):
    assert c.done.returncode != 0 and "cannot play:" in c.done.stderr and text in c.done.stderr, c.report


@then("{n:d} picture comes back")
def _(c, n): assert len(list((c.tmp / "pictures").glob("*.jpg"))) == n, c.report


@then("{n:d} pictures come back, each a different JPEG under 150 KB")
def _(c, n):
    data = [f.read_bytes() for f in sorted((c.tmp / "pictures").glob("*.jpg"))]
    assert len(data) == n and len(set(data)) == n, c.report
    assert all(d.startswith(b"\xff\xd8") and len(d) < 150_000 for d in data), [len(d) for d in data]


@then("a quit was added after the last step")
def _(c): assert play.parse("1 look\n4 shot")[-1] == [4.5, "quit"] and "ended before" not in c.report, c.report


@then("the window was told not to take the keyboard")
def _(c): assert "no_focus=true" in calls(c)[-1]["override"], calls(c)


@then("the game folder holds only what it did before")
def _(c): assert files(c.root) == c.before, set(files(c.root)) ^ set(c.before)


@then("nothing but what Godot writes was added to the game folder")
def _(c):
    now = files(c.root)
    assert not [p for p in set(now) - set(c.before) if not p.endswith((".import", ".uid"))], set(now) - set(c.before)


@then("Godot was asked to import it before playing")
def _(c):
    assert ["--import" in call["args"] for call in calls(c)] == [True, False], calls(c)


@then("Godot's user folder was inside the tool's own folder")
def _(c): assert Path(calls(c)[-1]["user"]).is_relative_to((c.tmp / "users").resolve()), calls(c)


@then("nothing Godot started is still running")
def _(c):
    time.sleep(5)       # the child would have written its file by now
    assert not list((c.tmp / "users").rglob("survived"))


@then("the program is picked, not the twin")
def _(c):
    had = {name: os.environ.get(name) for name in ("GODOT",)}
    os.environ["GODOT"] = str(c.folder)
    try:
        assert Path(play.godot()).name == "Godot_v4.exe", play.godot()
    finally:
        os.environ.pop("GODOT") if had["GODOT"] is None else os.environ.update(GODOT=had["GODOT"])


def saves(c):
    """Where the tool keeps the saves of this game."""
    old = os.environ.get("LEAN_PLAY_HOME")
    os.environ["LEAN_PLAY_HOME"] = c.env["LEAN_PLAY_HOME"]
    try:
        return play.home(c.root.resolve())
    finally:
        os.environ.pop("LEAN_PLAY_HOME") if old is None else os.environ.update(LEAN_PLAY_HOME=old)


def runs_seen(c, save): return int((saves(c) / save / "runs").read_text())


def in_use(c, save, seconds):
    f = saves(c) / f"{save}.busy"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(str(time.time() + seconds), "utf-8")


@given('the save "{save}" is in use for 40 more seconds')
def _(c, save): in_use(c, save, 40)


@given('the save "{save}" was in use until 1 second ago')
def _(c, save): in_use(c, save, -1)


@given('the save "{save}" has been played {n:d} times')
def _(c, save, n):
    for _ in range(n):
        played(c, "1 look", "--save", save)
    assert runs_seen(c, save) == n


@when('the game is played with the save "{save}", starting from "{other}"')
def _(c, save, other): played(c, "1 look", "--save", save, "--start-from", other)


@then('the save "{save}" has still seen {n:d} runs')
def _(c, save, n): assert runs_seen(c, save) == n


@when('runs with the saves "{names}" play at the same time')
def _(c, names):
    plan(c, wait=2)
    c.before, c.saves = files(c.root), names.split(", ")
    with ThreadPoolExecutor(len(c.saves)) as pool:
        c.runs = list(pool.map(lambda n: sh(c, sys.executable, ROOT / "play.py", c.root, "1 look", "--save", n, "--out", c.tmp / n, cwd=c.tmp), c.saves))
    assert all(r.returncode == 0 for r in c.runs), c.runs


@then("all of them were running at one time")
def _(c):
    times = [json.loads(x) for x in (c.tmp / "godot.json.times").read_text("utf-8").splitlines()]
    assert len(times) == len(c.saves) and max(a for a, _ in times) < min(b for _, b in times), times


@then("each save has seen 1 run")
def _(c): assert [runs_seen(c, n) for n in c.saves] == [1] * len(c.saves)


@then("the window was told not to take the keyboard in every run")
def _(c): assert all("no_focus=true" in x["override"] for x in calls(c) if "--import" not in x["args"]), calls(c)


@then("Godot was asked to import it one time")
def _(c): assert sum("--import" in x["args"] for x in calls(c)) == 1, calls(c)


@when('two agents of a session play at once, with the saves "{a}" and "{b}"')
def _(c, a, b):
    git(c, "init", "-q")
    plan(c, wait=2)
    c.saves = [a, b]
    talk(c, {"method": "ping"})
    for n, save in enumerate(c.saves, 7):
        c.server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call",
                                         "params": {"name": "play", "arguments": {"steps": "1 look", "save": save}}}) + "\n")
    c.server.stdin.flush()
    answers = [json.loads(c.server.stdout.readline()) for _ in c.saves]
    assert {x["id"] for x in answers} == {7, 8} and not any(x["result"].get("isError") for x in answers), answers


@when('the session plays "{steps}"')
def _(c, steps):
    git(c, "init", "-q")
    answer = talk(c, {"method": "tools/call", "params": {"name": "play", "arguments": {"steps": steps.replace("; ", "\n")}}})["result"]
    c.told, c.refused = answer["content"][0]["text"], answer.get("isError", False)
    c.shown = [x for x in answer["content"] if x["type"] == "image"]


@then("it is shown {n:d} picture")
def _(c, n): assert len(c.shown) == n and c.shown[0]["mimeType"] == "image/jpeg" and c.shown[0]["data"]


def tracked(c):
    (c.root / ".gitignore").write_text(".godot\n", "utf-8")
    git(c, "init", "-q")
    git(c, "add", "-A")
    git(c, "-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "The game")


@given('git tracks its "{name}"')
def _(c, name):
    (c.root / name).write_text("[remap]\n", "utf-8")
    tracked(c)


@given("an explorer's worktree of the game")
def _(c):
    tracked(c)
    git(c, "worktree", "add", "-q", str(c.tmp / "game-desert"))
    c.root = c.tmp / "game-desert"


@then("Godot was not asked to import it")
def _(c): assert not any("--import" in x["args"] for x in calls(c)), calls(c)


@given('the game has a scene "{path}"')
def _(c, path):
    (c.root / path).parent.mkdir(parents=True)
    (c.root / path).write_text("[gd_scene format=3]\n", "utf-8")


@when('the game is played from the scene "{path}"')
def _(c, path): played(c, "1 look", "--scene", path)


@given("a project whose autoload says what it finds when it is ready")
def _(c):
    shutil.rmtree(c.root)
    c.root.mkdir()
    for name, text in {
        "project.godot": 'config_version=5\n[application]\nconfig/name="order"\nrun/main_scene="res://main.tscn"\n[autoload]\nWatch="*res://watch.gd"\n',
        "main.tscn": '[gd_scene format=3]\n[node name="Main" type="Node2D"]\n',
        "watch.gd": "extends Node\nfunc _ready():\n\tvar s = get_tree().current_scene\n\t"
                    "printerr('ERROR: found ', s.name if s else 'nothing', ' among ', get_tree().root.get_child_count())\n"}.items():
        (c.root / name).write_text(text, "utf-8")
    c.env["GODOT"] = c.real_godot


@when("Godot starts it as a player would, and the tool plays it")
def _(c):
    played(c, "0.5 look")
    normal = sh(c, c.real_godot, "--headless", "--path", c.root, "--quit-after", "3")
    c.found = [next((r.strip().split(" at:")[0] for r in said.splitlines() if "found" in r), said) for said in (normal.stdout + normal.stderr, c.report)]


@then("the autoload found the same both times")
def _(c): assert c.found[0] == c.found[1] and "found Main" in c.found[0], c.found


@given('a project where "{a}" is the key "{key}" and "{b}" is the right mouse button')
def _(c, a, key, b):
    shutil.rmtree(c.root)
    c.root.mkdir()
    events = {a: f'Object(InputEventKey,"physical_keycode":{ord(key)})', b: 'Object(InputEventMouseButton,"button_index":2)'}
    rows = "\n".join(f'{n}={{"deadzone": 0.2, "events": [{e}]}}' for n, e in events.items())
    for name, text in {
        "project.godot": f'config_version=5\n[application]\nconfig/name="keys"\nrun/main_scene="res://main.tscn"\n[input]\n{rows}\n',
        "main.tscn": '[gd_scene format=3]\n[ext_resource type="Script" path="res://main.gd" id="1"]\n'
                     '[node name="Main" type="Node2D"]\nscript = ExtResource("1")\n',
        "main.gd": f"extends Node2D\nfunc _process(_d):\n\tfor a in ['{a}', '{b}']:\n\t\tif Input.is_action_just_pressed(a): printerr('ERROR: heard ', a)\n",
    }.items():
        (c.root / name).write_text(text, "utf-8")
    c.env["GODOT"] = c.real_godot
