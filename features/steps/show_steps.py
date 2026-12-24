import json
import sys

from behave import given, then, when

from steps import ROOT, sh


@given("a recording in which the player waits at a door, pulls a lever and the door opens")
def _(c):
    c.execute_steps("Given a Godot project folder with a stand-in for Godot")
    rows = [{"t": 0.1, "scene": "field.tscn"}, {"t": 0.1, "me": [100, 0], "keys": []}, {"t": 3.1, "me": [150, 0], "keys": ["move_right"]},
            {"t": 3.6, "me": [200, 0], "keys": ["move_right"]}, {"t": 3.8, "me": [200, 0], "keys": ["interact"]},
            {"t": 4.0, "of": "Door", "script": "door.gd", "what": "open", "was": False, "now": True, "at": [300, 0]}]
    rows += [{"t": 4 + i / 10, "of": "Clock", "script": "clock.gd", "what": "seconds", "was": i, "now": i + 1, "at": None} for i in range(26)]
    c.recording = c.tmp / "field.jsonl"
    c.recording.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")


@given("its last row is cut off")
def _(c): c.recording.write_text(c.recording.read_text("utf-8") + '{"t": 9.0, "of": "Do', "utf-8")


@when("the recording is read")
def _(c):
    c.done = sh(c, sys.executable, ROOT / "show.py", c.root, "--read", c.recording)
    assert c.done.returncode == 0, c.done.stderr


@then('the list says "{text}"')
def _(c, text): assert text in c.done.stdout, c.done.stdout


@then('the list does not say "{text}"')
def _(c, text): assert text not in c.done.stdout, c.done.stdout


@then('"{file}" has the change of "{what}"')
def _(c, file, what): assert [x["what"] for x in json.loads((c.root / file).read_text("utf-8"))["changes"]] == [what]
