import json
import os
import shutil
import sys
import time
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
def _(c): (c.root / ".godot").rmdir()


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


def busy(c, seconds):
    os.environ["LEAN_PLAY_HOME"], old = c.env["LEAN_PLAY_HOME"], os.environ.get("LEAN_PLAY_HOME")
    try:
        f = play.home(c.root.resolve())
    finally:
        os.environ.pop("LEAN_PLAY_HOME") if old is None else os.environ.update(LEAN_PLAY_HOME=old)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.with_name(f.name + ".busy").write_text(str(time.time() + seconds), "utf-8")


@given("another session is playing the game for 40 more seconds")
def _(c): busy(c, 40)


@given("another session was playing the game until 1 second ago")
def _(c): busy(c, -1)


@when('the session plays "{steps}"')
def _(c, steps):
    git(c, "init", "-q")
    answer = talk(c, {"method": "tools/call", "params": {"name": "play", "arguments": {"steps": steps.replace("; ", "\n")}}})["result"]
    c.told, c.refused = answer["content"][0]["text"], answer.get("isError", False)
    c.shown = [x for x in answer["content"] if x["type"] == "image"]


@then("it is shown {n:d} picture")
def _(c, n): assert len(c.shown) == n and c.shown[0]["mimeType"] == "image/jpeg" and c.shown[0]["data"]
