import json
import re
import shutil
import subprocess
import sys
import tomllib

from behave import given, then, when
from parts_steps import talk, use
from steps import ROOT, commit, git, hook, put, rules, sh, snapshot, the_map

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


def lay(c, text):
    """Writes a description as .game/ has it: each [part.name] is a file."""
    for part, name, body in re.findall(r"^\[(\w+)\.(\w+)\]\n(.*?)(?=^\[|\Z)", text, re.S | re.M):
        put(c, f".game/{part}/{name}.toml", body.strip() + "\n")


def folder(c):
    return {p: b for p, b in snapshot(c).items() if p.startswith(".game/")}


@given('its .game folder declares levels, enemies, timings and the action "play_level"')
def _(c):
    put(c, "data/enemies.json", '{\n  "goblin": {"health": 3, "speed": 1.5},\n  "ogre": {"health": 9, "speed": 0.5}\n}\n')
    put(c, "data/timing.cfg", "[fade]\nlength=0.25\nhold=1.0\n")
    put(c, "core/spawner.gd", 'extends Node\n\nfunc spawn_all():\n\treturn load("res://data/enemies.json")\n')
    put(c, "tests/test_spawner.gd", 'var spawner = load("res://core/spawner.gd")\nvar data = "data/enemies.json"\n')
    put(c, "tests/play.py", "import sys\nprint('playing', *sys.argv[1:])\n")
    lay(c, TOML)
    commit(c, "The game as software")
    c.env["PLAYER"] = sys.executable
    c.before = snapshot(c)


@given('".game/things/enemy.toml" has a mistake in it')
def _(c): lay(c, TOML.replace('each = "entry"', 'each = "monster"'))


@given("the game has no .game folder")
def _(c): shutil.rmtree(c.root / ".game")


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
    lay(c, TOML + f'\n[things.{kind}]\nsays = "A stage"\nfiles = "data/worlds.json"\neach = "entry"\nunder = "{under}"\n')


@given('the game has "{path}" with the numbers of its "{kind}" things')
def _(c, path, kind):
    put(c, path, "-- title: a cart\nlocal LIVES = 3   -- boats you can lose\nNIGHT = 60 * 75\nBOATS = (180, 80)  -- frames between boats\nfunction TIC()\n  local x = 3\nend\n")
    lay(c, TOML + f'\n[things.{kind}]\nsays = "A rule"\nfiles = "{path}"\neach = "value"\n')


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
    c.described = folder(c)


@when("I run the retro")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--retro")


@when("I run the retro and apply it")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--retro", "--apply")


@then('it proposes "{text}"')
def _(c, text): assert text in c.done.stdout, c.done


@then('it does not propose "{text}"')
def _(c, text): assert text not in c.done.stdout, c.done


@then("the .game folder has not changed")
def _(c): assert folder(c) == c.described


@then('only "{path}" in the .game folder has changed')
def _(c, path):
    now = folder(c)
    assert {p for p in now if now[p] != c.described.get(p)} - {".game/.gitattributes"} == {path}, now.keys()
    assert c.described.keys() <= now.keys()


@then('asking about "{ask}" now leads to "{moment}"')
def _(c, ask, moment):
    use(c, "about", ask=ask)
    assert c.told.startswith(moment), c.told


@given('door_opens is said to be tuned by "{value}"')
def _(c, value): lay(c, TOML.replace("timing:fade.*", value))


@when("I set the project up with trails and the retro has been applied")
def _(c):
    assert sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "x {tests}").returncode == 0
    hook(c, "prompt", prompt="the gate is slow")
    hook(c, "stop", last_assistant_message="Done.")
    assert sh(c, sys.executable, ROOT / "game.py", c.root, "--retro", "--apply").returncode == 0


@then("no program was added to the game's repo")
def _(c):
    new = snapshot(c).keys() - c.before.keys()
    assert new and not [p for p in new if p.endswith((".py", ".js", ".sh", ".exe"))], new


@then("git shows only settings, notes and the .game folder")
def _(c):
    seen = [row[3:] for row in git(c, "status", "--porcelain", "-uall").splitlines()]
    assert all(p.startswith((".game/", ".claude/")) or p in ("CLAUDE.md", ".gitignore") for p in seen), seen
    assert {p for p in seen if p.startswith(".claude/")} <= {".claude/settings.json", ".claude/trails/.gitignore", ".claude/trails/config.json"}, seen


def two_people(c, one, other):
    """Each on a branch of their own from the same commit; then the second merges the first's work."""
    import game
    game.write(c.root, {})
    commit(c, "Both start here")
    for name, work in (("one", one), ("other", other)):
        git(c, "checkout", "-q", "-b", name, "main")
        work()
        commit(c, name)
    c.done = sh(c, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "merge", "one", "-m", "Together")


def moment(says): return f'says = "{says}"\nwhere = ["core/door.gd:open_door"]\n'


def retro_with(c, *tasks):
    import game
    import parts
    texts, why = game.retro(parts.Project(c.root).refresh(), [{"request": r, "places": [p]} for r, p in tasks])
    assert texts, why
    game.write(c.root, texts)


@when('one person adds the moment "{a}" and another adds the moment "{b}"')
def _(c, a, b): two_people(c, lambda: put(c, f".game/moments/{a}.toml", moment(a)), lambda: put(c, f".game/moments/{b}.toml", moment(b)))


@when('one person teaches "{name}" the word "{a}" and another the word "{b}"')
def _(c, name, a, b):
    teach = lambda w: lambda: retro_with(c, (f"the {w} is slow", "core/door.gd:open_door"), (f"players miss that {w}", "core/door.gd:open_door"))
    two_people(c, teach(a), teach(b))


@given('the moment "{name}" is there for both')
def _(c, name): put(c, f".game/moments/{name}.toml", 'says = "A wall gives way to treasure"\nwhere = ["core/hud.gd"]\n')


@when('one person adds a place to "{a}" and another adds a place to "{b}"')
def _(c, a, b):
    two_people(c, lambda: retro_with(c, ("the exit is dark", "core/key.gd"), ("a brighter exit", "core/key.gd")),
               lambda: retro_with(c, ("treasure behind the wall", "core/key.gd"), ("the wall hides treasure badly", "core/key.gd")))


@when('one person says of "{name}" "{a}" and another says "{b}"')
def _(c, name, a, b): two_people(c, lambda: put(c, f".game/moments/{name}.toml", moment(a)), lambda: put(c, f".game/moments/{name}.toml", moment(b)))


@then("the branches merge without a conflict")
def _(c): assert c.done.returncode == 0, c.done


@then("git asks a person to choose")
def _(c): assert c.done.returncode == 1 and "CONFLICT" in c.done.stdout, c.done


@then('the session is told of the moments "{names}"')
def _(c, names):
    use(c, "things")
    assert all(f"moment {n}:" in c.told for n in names.split(", ")), c.told


@then('until then the session is told "{text}"')
def _(c, text):
    use(c, "things")
    assert text in c.told and not c.refused, c.told


@when("the check runs")
def _(c): c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--check")


@then("the description is right")
def _(c): assert c.done.returncode == 0, c.done


@then('the check fails with "{text}"')
def _(c, text): assert c.done.returncode == 1 and text in c.done.stdout, c.done


def plugin_hook(c, mode):
    """Runs the plugin's own hook as its plugin.json has it, with this Python in place of the one uv would fetch."""
    event = {"prompt": "UserPromptSubmit", "tool": "PostToolUse", "stop": "Stop"}[mode]
    h = json.loads((ROOT / ".claude-plugin/plugin.json").read_text("utf-8"))["hooks"][event][0]["hooks"][0]
    args = [a.replace("${CLAUDE_PLUGIN_ROOT}", ROOT.as_posix()) for a in h["args"]]
    assert h["command"] == "uv" and args[:4] == ["run", "--no-project", "--python", "3.12"]
    return subprocess.run([sys.executable, *args[4:]], cwd=c.root, capture_output=True, text=True, encoding="utf-8",
                          env={**c.env, "CLAUDE_PROJECT_DIR": str(c.root)}, input=json.dumps({"cwd": str(c.root), "session_id": "p", "prompt": "Open the door faster"}))


@when('the plugin\'s "{mode}" hook runs')
def _(c, mode): c.before, c.done = snapshot(c), plugin_hook(c, mode)


@then("it says nothing and leaves nothing in the project")
def _(c): assert (c.done.returncode, c.done.stdout, c.done.stderr) == (0, "", "") and snapshot(c) == c.before, c.done


@given("the project turns the lean plugin on")
def _(c): put(c, ".claude/settings.json", json.dumps({"enabledPlugins": {"lean@lean-claude-code": True}}))


@when("I set the project up with trails")
def _(c): c.done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "x {tests}")


@then("there are no hooks in the project's settings")
def _(c):
    assert c.done.returncode == 0, c.done
    assert "hooks" not in rules(c) and not (c.root / ".claude/settings.local.json").exists()


@then('the plugin\'s "{mode}" hook makes the project\'s trails')
def _(c, mode):
    done = plugin_hook(c, mode)
    assert done.returncode == 0 and list((c.root / ".claude/trails").glob("session-*.json")), done


@then("ToolSearch stays on, as the plugin's tools may load through it")
def _(c): assert "WebFetch" in rules(c)["permissions"]["deny"] and "ToolSearch" not in rules(c)["permissions"]["deny"]


@when("I turn remembering on")
def _(c):
    c.before = snapshot(c)
    c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--remember")
    assert c.done.returncode == 0, c.done


@given("an empty trails folder made by hand")
def _(c): (c.root / ".claude/trails").mkdir(parents=True)


@then("git shows only the settings of the trails")
def _(c):
    seen = {row[3:] for row in git(c, "status", "--porcelain", "-uall").splitlines() if "trails" in row}
    assert seen <= {".claude/trails/.gitignore", ".claude/trails/config.json"} and ".claude/trails/.gitignore" in seen, seen


@then("no other setting of the project has changed")
def _(c):
    now = {p: b for p, b in snapshot(c).items() if not p.startswith(".claude/trails/")}
    assert now == {p: b for p, b in c.before.items() if not p.startswith(".claude/trails/")}


@given('the game\'s action is called "{name}"')
def _(c, name): (c.root / ".game/actions/play_level.toml").rename(c.root / f".game/actions/{name}.toml")


def copy(c, name="second"):
    """Another copy of the project, as an explorer in a worktree of its own has it."""
    c.others = [*getattr(c, "others", []), c.tmp / name]
    shutil.copytree(c.root, c.others[-1], ignore=shutil.ignore_patterns(".git"))
    return c.others[-1] / ".game/moments"


def told(says, *where): return f"says = {json.dumps(says)}\nwhere = {json.dumps(where)}\n"


def moment_of(c, name): return tomllib.loads((c.root / f".game/moments/{name}.toml").read_text("utf-8"))


@given('another copy where "{name}" says "{says}" and lives in "{place}"')
def _(c, name, says, place): (copy(c) / f"{name}.toml").write_text(told(says, place), "utf-8")


@given('a third copy where "{name}" says "{says}" and lives in "{place}"')
def _(c, name, says, place): (copy(c, "third") / f"{name}.toml").write_text(told(says, place), "utf-8")


@given('another copy where "{name}" also is called "{word}" and lives in "{place}" too')
def _(c, name, word, place):
    f = copy(c) / f"{name}.toml"
    f.write_text(f.read_text("utf-8").replace('["exit"', f'["{word}", "exit"').replace('where = [', f'where = ["{place}", '), "utf-8")
    mine = c.root / f".game/moments/{name}.toml"
    c.comment = "# the first thing a new player sees"
    mine.write_text(c.comment + "\n" + mine.read_text("utf-8"), "utf-8", newline="\n")


@given('another copy where "{name}" says "{says}" instead')
def _(c, name, says):
    f, c.said = copy(c) / f"{name}.toml", moment_of(c, name)["says"]
    f.write_text(f.read_text("utf-8").replace(c.said, says), "utf-8")


@given('another copy where "{name}" is about "{place}" and nothing else')
def _(c, name, place): (copy(c) / f"{name}.toml").write_text(told("The way to the cellar opens", place), "utf-8")


@given('a moment "{name}" nobody reached here, which another copy reached by "{how}"')
def _(c, name, how):
    (copy(c) / f"{name}.toml").write_text(told("The sea ends in fog", "core/hud.gd") + f'reach = "{how}"\n', "utf-8")
    put(c, f".game/moments/{name}.toml", told("The sea ends in fog", "core/hud.gd") + 'reach = "not reached: no boat"\n')


@given("{n:d} more moments")
def _(c, n):
    for i in range(n):
        put(c, f".game/moments/place_{i:03}.toml", told(f"Something happens at place {i}", "core/hud.gd"))


@when("their finds are merged")
def _(c):
    c.before = snapshot(c)
    c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--merge", *c.others)
    assert c.done.returncode == 0, c.done


@when("their finds are merged and applied")
def _(c):
    c.done = sh(c, sys.executable, ROOT / "game.py", c.root, "--merge", *c.others, "--apply")
    assert c.done.returncode == 0, c.done


@then("nothing is left to settle")
def _(c): assert "To settle" not in c.done.stdout, c.done


@then("the description is right after a check")
def _(c):
    done = sh(c, sys.executable, ROOT / "game.py", c.root, "--check")
    assert done.returncode == 0, done


@then('"{name}" knows "{a}" and "{b}"')
def _(c, name, a, b): assert {a, b} <= set(moment_of(c, name)["also"]), moment_of(c, name)


@then('"{name}" lives in "{a}" and "{b}"')
def _(c, name, a, b): assert {a, b} <= {w.partition(":")[0] for w in moment_of(c, name)["where"]}, moment_of(c, name)


@then("every comment in the moment's file is still there")
def _(c): assert c.comment in (c.root / ".game/moments/door_opens.toml").read_text("utf-8")


@then('the project\'s "{name}" says what it said before')
def _(c, name): assert moment_of(c, name)["says"] == c.said, moment_of(c, name)


@then('"{name}" is reached by "{how}"')
def _(c, name, how): assert moment_of(c, name)["reach"] == how, moment_of(c, name)


@then("no file of the project has changed")
def _(c): assert snapshot(c) == c.before


@then("the answer is shorter than {n:d} characters")
def _(c, n): assert len(c.told) < n, len(c.told)


@given("the file they all live in is gone")
def _(c): (c.root / "core/hud.gd").unlink()


@given('it also has "{name}", which says "{says}" and lives in "{place}"')
def _(c, name, says, place): (c.others[-1] / f".game/moments/{name}.toml").write_text(told(says, place), "utf-8")


@given('the playtester knows the move "{name}": "{says}"')
def _(c, name, says):
    f = c.root / f".game/moves/{name}.py"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'"""{says}"""\n\n\ndef when(bot): return False\n\n\ndef do(bot): pass\n', "utf-8")


@given('the game has "{path}" with a table of its "{kind}" things')
def _(c, path, kind):
    (c.root / path).write_text("lives=3\n\nguns=parse_table[[\nname,colour,pattern,damage\nminigun,10,xx.x,10\nrocket,9,x...,20\nrocket,8,..x.,30\n]]\n", "utf-8")
    f = c.root / f".game/things/{kind}.toml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'says = "A {kind}"\nfiles = "{path}"\neach = "entry"\nunder = "guns"\n', "utf-8")


@given('door_opens also lives in the notes "{path}"')
def _(c, path):
    put(c, path, "# The door\nKeep: it opens slowly.\n")
    lay(c, TOML.replace('where = [', f'where = ["{path}", ', 1))


@given('the game has "{path}" with the "{kind}" things in one table')
def _(c, path, kind):
    (c.root / path).write_text("p={\n -- money\n tax=2,   -- 2 points at the start\n slope={1,2},\n}\nfunction f()\n q=1\nend\n", "utf-8")
    f = c.root / f".game/things/{kind}.toml"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'says = "A {kind}"\nfiles = "{path}"\neach = "value"\n', "utf-8")
