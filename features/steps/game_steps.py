import json
import subprocess
import sys

from behave import given, then, when
from parts_steps import talk, use
from steps import ROOT, commit, hook, put, sh, snapshot, the_map

TOML = """[moments.door_opens]
says = "The door slides open and the way on lights up"
also = ["exit", "way out"]
where = ["core/door.gd:open_door", "core/room.tscn"]
values = ["timing:fade.*"]

[things.level]
says = "A level of the game"
files = "levels/*.json"

[things.enemy]
says = "Something that chases the player"
files = "data/enemies.json"
each = "entry"

[things.timing]
says = "How long something takes, in seconds"
files = "data/timing.cfg"
each = "value"

[actions.play_level]
says = "Start the game at a level"
run = ["$PLAYER", "tests/play.py", "{level}"]
args = { level = "level" }
next = "look at it with the engine's run_project"
"""


@given('its game.toml declares levels, enemies, timings and the action "play_level"')
def _(c):
    put(c, "data/enemies.json", '{\n  "goblin": {"health": 3, "speed": 1.5},\n  "ogre": {"health": 9, "speed": 0.5}\n}\n')
    put(c, "data/timing.cfg", "[fade]\nlength=0.25\nhold=1.0\n")
    put(c, "core/spawner.gd", 'extends Node\n\nfunc spawn_all():\n\treturn load("res://data/enemies.json")\n')
    put(c, "tests/test_spawner.gd", 'var spawner = load("res://core/spawner.gd")\nvar data = "data/enemies.json"\n')
    put(c, "tests/play.py", "import sys\nprint('playing', *sys.argv[1:])\n")
    put(c, "game.toml", TOML)
    commit(c, "The game as software")
    c.env["PLAYER"] = sys.executable
    c.before = snapshot(c)


@given("game.toml has a mistake in it")
def _(c): put(c, "game.toml", TOML.replace('each = "entry"', 'each = "monster"'))


@given("the game has no game.toml")
def _(c): (c.root / "game.toml").unlink()


@when("the session asks for things")
def _(c): use(c, "things")


@when('the session asks for things of kind "{kind}"')
def _(c, kind): use(c, "things", kind=kind)


@when('the session asks for the "{kind}" called "{name}"')
def _(c, kind, name): use(c, "things", kind=kind, name=name)


@when('the session sets "{key}" of the "{kind}" called "{name}" to {value}')
def _(c, key, kind, name, value): use(c, "set", kind=kind, name=name, values={key: json.loads(value)})


@then('"{path}" differs only by "{old}" becoming "{new}"')
def _(c, path, old, new):
    now = snapshot(c)
    now.pop("ran.txt", None)
    assert [p for p in now if now[p] != c.before.get(p)] == [path], c.told
    assert now[path] == c.before[path].replace(old.encode(), new.encode(), 1)


@when('the session calls "{action}" with level "{level}"')
def _(c, action, level): use(c, action, level=level)


@when('a level "{name}" is added to the game')
def _(c, name): put(c, f"levels/{name}.json", '{"name": "%s"}\n' % name)


@then('the session can still ask about "{ask}"')
def _(c, ask):
    use(c, "about", ask=ask)
    assert not c.refused and ask in c.told


@then('the tools are "{names}"')
def _(c, names):
    talk(c, {"method": "ping"})
    assert [t["name"] for t in talk(c, {"method": "tools/list"})["result"]["tools"]] == names.split(", ")


@when("I ask for a draft")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root)


@then('the draft has the kinds "{kinds}" and is valid')
def _(c, kinds):
    put(c, "game.toml", c.done.stdout)
    use(c, "things")
    assert not c.refused and all(f"{k} (" in c.told for k in kinds.split(", ")), (c.told, c.done)


@given('a session with trails asked "{ask}"')
def _(c, ask):
    c.done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "x {tests}")
    assert c.done.returncode == 0, c.done
    hook(c, "prompt", prompt=ask)


@when('it uses the engine tool "{tool}" on "{path}"')
def _(c, tool, path): hook(c, "tool", tool_name=tool, tool_input={"projectPath": str(c.root), "scenePath": path}, tool_response="ok")


@when("the session ends")
def _(c): hook(c, "stop", last_assistant_message="Done.")


@then('the map leads from "{word}" to "{place}"')
def _(c, word, place): assert word in the_map(c)[place]["asked"], the_map(c)


@then('the first line it is told is "{text}"')
def _(c, text): assert c.told.splitlines()[0] == text, c.told


@then("it is told these in order")
def _(c):
    at = [c.told.find(row["text"]) for row in c.table]
    assert -1 not in at and at == sorted(at), (at, c.told)


@given('the function "{old}" is renamed to "{new}"')
def _(c, old, new): put(c, "core/door.gd", (c.root / "core/door.gd").read_text("utf-8").replace(old, new))


@given('the game has worlds with stages inside, declared as "{kind}" under "{under}"')
def _(c, kind, under):
    put(c, "data/worlds.json", '{"worlds": [\n  {"stages": [{"name": "Meadow", "coins": 1}]},\n  {"stages": [{"name": "Cellar", "coins": 2}]}\n]}\n')
    put(c, "game.toml", TOML + f'\n[things.{kind}]\nsays = "A stage"\nfiles = "data/worlds.json"\neach = "entry"\nunder = "{under}"\n')


@given('the game has "{path}" with the numbers of its "{kind}" things')
def _(c, path, kind):
    put(c, path, "-- title: a cart\nlocal LIVES = 3   -- boats you can lose\nNIGHT = 60 * 75\nBOATS = (180, 80)  -- frames between boats\nfunction TIC()\n  local x = 3\nend\n")
    put(c, "game.toml", TOML + f'\n[things.{kind}]\nsays = "A rule"\nfiles = "{path}"\neach = "value"\n')


@then('"{path}" still says "{text}"')
def _(c, path, text): assert text in (c.root / path).read_text("utf-8")


@then('the server offers the prompt "{name}", which says "{text}"')
def _(c, name, text):
    talk(c, {"method": "ping"})
    assert [p["name"] for p in talk(c, {"method": "prompts/list"})["result"]["prompts"]] == [name]
    assert text in talk(c, {"method": "prompts/get", "params": {"name": name}})["result"]["messages"][0]["content"]["text"]


@given("these tasks were finished")
def _(c):
    done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "x {tests}")
    assert done.returncode == 0, done
    for row in c.table:
        hook(c, "prompt", prompt=row["request"])
        path, _, name = row["ended up in"].partition(":")
        hook(c, "tool", tool_name="Read", tool_input={"file_path": str(c.root / path)}, tool_response="")
        hook(c, "stop", last_assistant_message=f"Changed {name} in {path}:{name}." if name else f"Changed {path}.")
    c.toml = (c.root / "game.toml").read_text("utf-8")


@when("I run the retro")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--retro")


@when("I run the retro and apply it")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--retro", "--apply")


@then('it proposes "{text}"')
def _(c, text): assert text in c.done.stdout, (c.done, (c.root / ".claude/trails/tasks.json").read_text("utf-8"))


@then('it does not propose "{text}"')
def _(c, text): assert text not in c.done.stdout, c.done


@then("game.toml has not changed")
def _(c): assert (c.root / "game.toml").read_text("utf-8") == c.toml


@then('game.toml differs only in the line starting "{start}"')
def _(c, start):
    now = (c.root / "game.toml").read_text("utf-8").splitlines()
    changed = [b for a, b in zip(c.toml.splitlines(), now, strict=True) if a != b]
    assert len(changed) == 1 and changed[0].startswith(start), changed


@then('asking about "{ask}" now leads to "{moment}"')
def _(c, ask, moment):
    use(c, "about", ask=ask)
    assert c.told.startswith(moment), c.told


@given('door_opens is said to be tuned by "{value}"')
def _(c, value): put(c, "game.toml", TOML.replace("timing:fade.*", value))
