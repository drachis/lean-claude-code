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


@given("the game holds the player still for 8 seconds on the way")
def _(c): plan(c, holds=True)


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


@given("the way north ends in a cinematic of 20 seconds without the player")
def _(c): plan(c, cinematic=True)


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


@given('a sign on the screen that always says "{text}"')
def _(c, text): plan(c, sign=text)


@given('the routine "{name}" that walks about and then goes through what is said')
def _(c, name): write(c, name, 'def play(bot):\n    bot.walk_to((0, 390), near=10)\n    bot.log.append(f"said {bot.dismiss()}")\n')


@then("it pressed nothing to go on")
def _(c): assert "E" not in pressed(c), pressed(c)


@given("the farmer is gone as soon as the player comes close")
def _(c): plan(c, farmer="shy")


@given('the routine "{name}" that uses the farmer until there is none')
def _(c, name): write(c, name, 'def play(bot):\n    bot.use("/root/Field/Farmer", until=lambda b: b.value("/root/Field/Farmer", "global_position") is None)\n    bot.log.append("got it")\n')


@given("a wall so long that the way around it leads far away")
def _(c): plan(c, wall="long")


@given('the routine "{name}" with a mistake in it')
def _(c, name): write(c, name, "def play(bot):\n    bot.wait(1 / 0)\n")


@given("the field needs what a player learns in the school")
def _(c):
    write(c, "of_the_field", 'scene = "field.tscn"\n\n\ndef play(bot):\n    bot.log.append(f"now in {bot.scene}")\n')
    (c.root / ".game/order.py").write_text('def before(scene):\n    return ["school.tscn"] if scene == "field.tscn" else []\n', "utf-8")


@given("the lesson goes wrong the first {n:d} times")
def _(c, n):
    write(c, "finish_school", f'scene = "school.tscn"\n\n\ndef learn(bot):\n    bot.tries = getattr(bot, "tries", 0) + 1\n    bot.expect(bot.tries > {n}, "the lesson to be learned")\n\n\ndef play(bot):\n    pass\n')


@when('the bot plays "{name}"')
def _(c, name): bot(c, name)


@given("a game that stops right at the start")
def _(c): plan(c, dies=True)


@when('the bot plays, watching "{what}"')
def _(c, what): bot(c, "--when-changes", what)


@given("a person has shown the field")
def _(c):
    f = c.root / ".game/shown/field.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"changes": [{"of": "Guard1", "script": "people/guard.gd", "what": "hits", "was": 0, "now": 1, "at": [0, 400],
                                          "stood": [0, 320], "pressed": [["attack", 0.1, [0, 320]]]}], "waits": []}), "utf-8")


@given('the move "{name}" that goes where they stood for "{what}"')
def _(c, name, what):
    f = c.root / f".game/moves/{name}.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"""def when(bot): return True


def do(bot):
    seen = bot.shown("{what}")[0]
    bot.walk_to(tuple(seen["stood"]), near=20)
    bot.press(seen["pressed"][0][0])
    bot.expect(bot.value("/root/Field/Guard1", "hits") == 1, "the guard to be hit")
""", "utf-8")
