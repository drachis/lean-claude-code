import json
import os
import subprocess
import sys

from behave import given, step, then, when

from play_steps import plan, tracked
from steps import ROOT, sh

GREET = '''"""The farmer tells of the carrots"""


def play(bot):
    bot.walk_to("Farmer", near=90)
    bot.press("interact")
    bot.press("interact")
    bot.expect_text("carrots", 1)
'''


def bot(c, *how):
    c.done = sh(c, sys.executable, ROOT / "bot.py", c.root, *how)
    assert "Traceback" not in c.done.stderr, c.done.stderr


def write(c, name, text):
    f = c.root / f".game/routines/{name}.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, "utf-8", newline="\n")
    c.routine, c.wrote = f, text


def pressed(c): return json.loads((c.tmp / "godot.json.pressed").read_text("utf-8"))


@given("a field with a farmer, a guard and a flag that waves")
def _(c):
    c.execute_steps("Given a Godot project folder with a stand-in for Godot")
    (c.root / "field.tscn").write_text("[gd_scene format=3]\n", "utf-8")
    exe = c.tmp / ("stand-in.cmd" if os.name == "nt" else "stand-in")
    exe.write_text(exe.read_text("utf-8").replace("fake_godot.py", "fake_world.py"), "utf-8")


@given("a wall between the player and the farmer")
def _(c): plan(c, wall=True)


@given("the farmer has left")
def _(c): plan(c, farmer="gone")


@given('the farmer now says "{text}"')
def _(c, text): plan(c, says=text)


@given("the guard is drawn in another colour")
def _(c): plan(c, guard_blue=20)


@given('the routine "{name}" that walks to the farmer, talks and expects "carrots"')
def _(c, name): write(c, name, GREET)


@given('the committed routine "{name}" that walks to the farmer, talks and expects "carrots"')
def _(c, name):
    write(c, name, GREET)
    tracked(c)


@given('someone took what it expects out of "{name}"')
def _(c, name): write(c, name, GREET.replace('    bot.expect_text("carrots", 1)\n', ""))


@given('the routine "{name}" that looks at the field, accepted')
def _(c, name):
    write(c, name, 'def play(bot):\n    bot.see("field")\n')
    bot(c, "--accept")


@when("the bot plays")
def _(c): bot(c)


@when("the bot roams")
def _(c): bot(c, "--roam", "")


@when("the bot roams and tries everything")
def _(c): bot(c, "--roam", "", "--everything")


@when("the bot roams and writes")
def _(c): bot(c, "--roam", "", "--write")


@then('it says "{text}"')
def _(c, text): assert text in c.done.stdout, c.done.stdout


@then('it does not say "{text}"')
def _(c, text): assert text not in c.done.stdout, c.done.stdout


@then("the bot ends well")
def _(c): assert c.done.returncode == 0, c.done


@then("the bot ends badly")
def _(c): assert c.done.returncode == 1, c.done


@then("the routine is as it was")
def _(c): assert c.routine.read_text("utf-8") == c.wrote


@then("it talked once")
def _(c): assert pressed(c).count("E") == 3, pressed(c)       # to begin, to go on, to end


@then("it attacked only at the guard")
def _(c): assert pressed(c).count("X") == 1, pressed(c)


@then("it attacked at the farmer too")
def _(c): assert pressed(c).count("X") >= 2, pressed(c)


@given('"{name}" holds the guard\'s {what} to {n:d}')
def _(c, name, what, n): write(c, name, f'hold = {{"Guard1": {{"{what}": {n}}}}}\n\n\ndef play(bot):\n    bot.see("field")\n')


@given("the clouds are lost")
def _(c): plan(c, clouds=False)


@given("a game whose hour changes how it looks")
def _(c):
    f = c.root / ".game/axes.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"hour": {"of": "Sky", "value": "hour", "near": 0.4, "around": 24, "set": {"Sky": {"hour": "{}"}}}}), "utf-8")


@step("it is now {hour:g} o'clock in the game")
def _(c, hour): plan(c, hour=hour)


@when("the bot plays at hour {hour:g} and accepts")
def _(c, hour): bot(c, "--at", f"hour={hour}", "--accept")


@given('the move "{name}" that hits a guard three times{far}')
def _(c, name, far): beat(c, name, walk=False)


@given('the move "{name}" that hits a guard three times')
def _(c, name): beat(c, name, walk=True)


def beat(c, name, walk):
    f = c.root / f".game/moves/{name}.py"
    f.parent.mkdir(parents=True)
    f.write_text("def when(bot):\n    return bot.nodes('guard.gd') != []\n\n\ndef do(bot):\n" + "    bot.walk_to('Guard1', near=90)\n" * walk
                 + "    for _ in range(3):\n        bot.press('attack')\n    bot.expect(bot.value('Guard1', 'hits') == 3, 'the guard is beaten')\n", "utf-8")


@given('the routine "{name}" that uses the move "{move}"')
def _(c, name, move): write(c, name, f'def play(bot):\n    bot.do("{move}")\n')


@given("the field leads on in the north")
def _(c): plan(c, exit=True)


@given('the move "{name}" that walks out')
def _(c, name):
    f = c.root / f".game/moves/{name}.py"
    f.parent.mkdir(parents=True)
    f.write_text("def when(bot):\n    return True\n\n\ndef do(bot):\n    bot.walk_to((0, -350), near=20)\n", "utf-8")


@when("the bot plays the field to its end")
def _(c): bot(c, "--finish", "field.tscn")


@given("a wall with no way around it")
def _(c): plan(c, wall="closed")


@given('the routine "{name}" that aims to 3 right and 4 down and notes the stick')
def _(c, name): write(c, name, 'def play(bot):\n    bot.aim(3, 4)\n    bot.log.append(f"stick {bot.value(\'/root/Field/Farmer\', \'stick\')}")\n')


@given("a game without a stick to aim")
def _(c): plan(c, no_stick=True)
