import json
import shutil
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from behave import given, then, when
from steps import ROOT, commit, fake, git, put, snapshot, started, sh, setup

DOOR = """extends Node2D
signal opened

const SPEED = 2


func open_door(count):
\t# slides open; a bigger speed is slower
\tvar level = load("res://levels/one.json")
\topened.emit()
"""
KEY = """extends Node
var keys = 1

func use_key(door):
\tdoor.open_door(keys)
"""
HUD = """extends Node

func speed_of(count):
\tpass

func watch(door):
\tdoor.opened.connect(speed_of)
"""
SCENE = """[gd_scene format=3]

[ext_resource type="Script" path="res://core/door.gd" id="1"]

[node name="Room" type="Node2D"]

[node name="Walls" type="Node2D" parent="."]

[node name="Door" type="Node2D" parent="Walls"]
script = ExtResource("1")

[connection signal="opened" from="Walls/Door" to="." method="_on_opened"]
"""


def talk(c, *messages):
    """One MCP server for the whole scenario, over its real stdin and stdout."""
    if not getattr(c, "server", None):
        c.server = subprocess.Popen([sys.executable, str(ROOT / "parts.py")], cwd=c.root, env=c.env, text=True, encoding="utf-8",
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        hello = talk(c, {"method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        assert hello["result"]["capabilities"] == {"tools": {}, "prompts": {}}
        assert {t["name"] for t in talk(c, {"method": "tools/list"})["result"]["tools"]} >= {"about", "look", "change"}
    for m in messages:
        c.server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, **m}) + "\n")
        c.server.stdin.flush()
        answer = json.loads(c.server.stdout.readline())
    return answer


def use(c, tool, **args):
    r = talk(c, {"method": "tools/call", "params": {"name": tool, "arguments": args}})["result"]
    c.told, c.refused = r["content"][0]["text"], r.get("isError", False)


@given("a small game with two systems, a level file and a scene")
def _(c):
    c.root = c.tmp / "game"
    c.root.mkdir()
    git(c, "init", "-q", "-b", "main")
    put(c, "core/door.gd", DOOR)
    put(c, "core/key.gd", KEY)
    put(c, "core/hud.gd", HUD)
    put(c, "core/room.tscn", SCENE)
    put(c, "levels/one.json", '{\n  "name": "one",\n  "goblins": {\n    "speed": 3,\n    "at": [[1, 2], [4, 5]]\n  }\n}\n')
    put(c, "tests/test_door.gd", 'var door = load("res://core/door.gd")\n')
    put(c, "tests/run.py", "import sys, pathlib\npathlib.Path('ran.txt').open('a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                           "sys.exit(pathlib.Path('fail').exists())\n")
    put(c, ".gitignore", ".env\nran.txt\nfail\n")
    put(c, ".env", "SECRET=1\n")
    commit(c, "Start")
    c.done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--no-trails", "--test-command",
                f'"{sys.executable}" tests/run.py {{tests}}')
    assert c.done.returncode == 0, c.done
    c.before = snapshot(c)


@given('the session has asked about "{ask}"')
@when('the session asks about "{ask}"')
def _(c, ask): use(c, "about", ask=ask)


@when('the session asks about ""')
def _(c): use(c, "about", ask="")


@when('the session looks at "{places}"')
def _(c, places): use(c, "look", places=places.split(", "))


@when('the session searches for "{find}"')
def _(c, find): use(c, "look", find=find)


@when('"{path}" also calls "{name}"')
def _(c, path, name): put(c, path, HUD + f"\nfunc more(door):\n\tdoor.{name}(2)\n")


@when('the engine adds a node "{name}" to "{path}"')
def _(c, name, path): put(c, path, SCENE + f'\n[node name="{name}" type="Sprite2D" parent="."]\n')


@when('the session changes "{a}" to "{b}" in "{f}" and "{x}" to "{y}" in "{g}"')
def _(c, a, b, f, x, y, g):
    c.edits = [(f, b), (g, y)]
    use(c, "change", edits=[{"file": f, "old": a, "new": b}, {"file": g, "old": x, "new": y}])


@then('it is told "{text}"')
def _(c, text): assert text in c.told, c.told


@then('it is not told "{text}"')
def _(c, text): assert text not in c.told, c.told


@then('the first file it is told is "{path}"')
def _(c, path): assert c.told.startswith(path), c.told


@then("the answer is under {n:d} characters")
def _(c, n): assert len(c.told) < n, len(c.told)


@then("both files have the new text")
def _(c):
    for f, new in c.edits:
        assert new in (c.root / f).read_text("utf-8")


@then('the tests ran once, with "{tests}"')
def _(c, tests): assert (c.root / "ran.txt").read_text("utf-8") == tests + "\n", c.told


@then('it is refused with "{text}"')
def _(c, text): assert c.refused and text in c.told, c.told


@then("no file has changed")
def _(c): assert snapshot(c) == c.before


@given("the tests will fail")
def _(c): put(c, "fail", "")


@given('"{path}" has Windows line endings')
def _(c, path): (c.root / path).write_bytes((c.root / path).read_bytes().replace(b"\n", b"\r\n"))


@then('"{path}" still has only Windows line endings')
def _(c, path):
    raw = (c.root / path).read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n") > 3 and b"\r\r" not in raw and b"SPEED = 1" in raw


@when("I start a session with the parts")
def _(c):
    fake(c)
    c.done = sh(c, sys.executable, ROOT / "lean.py", "run", "--parts", "-p", "hello", stdin=subprocess.DEVNULL)
    c.args = started(c)[-1]["args"]


@then("Claude Code is given the project server and may read with it without asking")
def _(c):
    config = json.loads(open(c.args[c.args.index("--mcp-config") + 1], encoding="utf-8").read())
    assert config["mcpServers"]["project"]["args"][0].endswith("parts.py") and "--strict-mcp-config" not in c.args
    assert c.args[c.args.index("--allowedTools") + 1] == "mcp__project__about,mcp__project__look,mcp__project__things"


@then("changing files with it still has to be allowed")
def _(c): assert "mcp__project__change" not in " ".join(c.args) and "mcp__project__set" not in " ".join(c.args)


@given("the project has an MCP server of its own")
def _(c): put(c, ".mcp.json", '{"mcpServers": {"engine": {"command": "engine-mcp"}}}')


@then("the project's MCP server is still there")
def _(c): assert "engine-mcp" in (c.root / ".mcp.json").read_text("utf-8") and "ToolSearch stays on" in c.done.stdout


@given("the project has C code in the style of 1993")
def _(c):
    put(c, "p_inter.c", "void\nP_DamageMobj\n( mobj_t*\ttarget,\n  int\t\tdamage )\n{\n    target->health -= damage;\n}\n")
    put(c, "p_spec.c", "void P_Slime (player_t* player)\n{\n    P_DamageMobj (player->mo, 5);\n}\n")


def with_trails(c):
    """The folder setup makes, which is where the index is kept."""
    folder = c.root / ".claude/trails"
    if not folder.exists():
        c.done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "x {tests}")
        assert c.done.returncode == 0, c.done
    return folder / "parts.db"


@given('I have asked "{ask}" in a session with hints')
@when('I ask "{ask}" in a session with hints')
def _(c, ask):
    with_trails(c)
    c.hook = subprocess.run([sys.executable, str(ROOT / "parts.py"), "--brief"], cwd=c.root, env=c.env, capture_output=True, text=True,
                            encoding="utf-8", input=json.dumps({"cwd": str(c.root), "session_id": "s", "prompt": ask}))
    c.hint = c.hook.stdout


@then('the hint names "{text}"')
def _(c, text): assert text in c.hint, (c.hint, c.hook.stderr)


@then('the hint does not name "{text}"')
def _(c, text): assert text not in c.hint, c.hint


@then("there is no hint")
def _(c): assert not c.hint.strip() and c.hook.returncode == 0, (c.hint, c.hook.stderr)


@when('"{old}" is renamed to "{new}"')
def _(c, old, new): shutil.move(c.root / old, c.root / new)


@then("git sees no index file")
def _(c):
    assert with_trails(c).exists()
    assert "parts.db" not in git(c, "status", "--porcelain", "-uall")


@given("the index of parts holds rubbish")
def _(c): with_trails(c).write_bytes(b"not a database, " * 500)


@when("{n:d} sessions with the parts start at the same moment")
def _(c, n):
    fake(c)
    with ThreadPoolExecutor(n) as pool:
        c.all = list(pool.map(lambda _: sh(c, sys.executable, ROOT / "lean.py", "run", "--parts", "--brief", "-p", "hello",
                                           stdin=subprocess.DEVNULL), range(n)))


@then("all {n:d} have started")
def _(c, n): assert [r.returncode for r in c.all] == [0] * n, c.all


@given("{n:d} more source files")
def _(c, n):
    for i in range(n):
        put(c, f"extra/thing_{i}.py", f"LIMIT = {i}\n\n\ndef carry_thing(box):\n    # lifts the box number {i}\n    return box + LIMIT\n")


@when("the index is made in one go, and again file by file")
def _(c):
    code = """if __name__ == "__main__":
    import sys
    sys.path.insert(0, sys.argv[1])
    import parts
    from pathlib import Path
    root = Path.cwd()
    now, all_at_once, one_by_one = parts.stamps(root), parts.Index(root, False), parts.Index(root, False)
    all_at_once.update(now)
    for i in range(1, len(now) + 1):
        one_by_one.update(dict(list(now.items())[:i]))
    ask = "select path, label, length, word, times, named from has join parts on id = part order by 1, 2, 4"
    a, b = (x.db.execute(ask).fetchall() for x in (all_at_once, one_by_one))
    print(len(now) > 230 and len(a) > 1000 and a == b)
"""
    (c.tmp / "both.py").write_text(code, "utf-8")
    c.done = sh(c, sys.executable, c.tmp / "both.py", ROOT)


@then("both have the same parts and words")
def _(c): assert c.done.stdout.strip() == "True", c.done


@given('the farmer\'s talk "{path}" with a part "{part}"')
def _(c, path, part): put(c, path, f"~ start\nFarmer: Good day!\n=> {part}\n~ {part}\nFarmer: The goblins steal my turnips at night.\n=> END\n")


@when("I list the tools of the parts server")
def _(c):
    ask = "\n".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": {}}) for i, m in enumerate(("initialize", "tools/list")))
    r = subprocess.run([sys.executable, str(ROOT / "parts.py")], cwd=c.root, input=ask, capture_output=True, text=True, encoding="utf-8")
    c.tools = {t["name"]: t for t in json.loads(r.stdout.splitlines()[-1])["result"]["tools"]}


@then('"{name}" is one that Claude Code always shows')
def _(c, name):
    assert [n for n, t in c.tools.items() if t.get("_meta", {}).get("anthropic/alwaysLoad")] == [name], c.tools


def kept(c):
    """file -> its number in the kept index, which it gets anew when it is read again."""
    db = sqlite3.connect(c.root / ".claude/lean/parts.db")
    try:
        return dict(db.execute("select path, id from files"))
    finally:
        db.close()


@when('a new session asks about "{ask}"')
def _(c, ask):
    c.before = kept(c)
    c.server.stdin.close()
    c.server.wait(10)
    c.server = None
    c.execute_steps(f'when the session asks about "{ask}"')


@then('only "{path}" was read again')
def _(c, path):
    after = kept(c)
    assert len(after) > 330 and {p for p in after if after[p] != c.before.get(p)} == {path}


def state(folder, but=()):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and not p.relative_to(folder).as_posix().startswith(but)}


@given("everything is committed")
def _(c):
    git(c, "add", "-A")
    git(c, "commit", "-qm", "all")
    git(c, "status")                # so that git's own notes on the files are up to date
    c.was = state(c.root)


@then('the index is in "{path}"')
def _(c, path): assert (c.root / path).stat().st_size > 10000


@then("git has nothing to commit, and its own folder and my files are as they were")
def _(c):
    assert state(c.root, (".claude/lean/",)) == c.was
    assert not git(c, "status", "--porcelain", "-uall").strip()


@then('there is no "{path}" folder')
def _(c, path): assert not (c.root / path).exists()


@given('two classes that both have a function "step"')
def _(c):
    put(c, "scene/tween.cpp", '#include "tween.h"\n\nbool Tween::step(double delta) {\n\tstart_tweeners(delta);\n\treturn true;\n}\n\nvoid start_tweeners(double d) {\n}\n')
    put(c, "scene/tree.cpp", '#include "tween.h"\n\nvoid SceneTree::process_tweens(double delta) {\n\tfor (Tween *tween : tweens) {\n\t\ttween->step(delta);\n}\n')
    put(c, "editor/progress.cpp", "void Progress::step(int at) {\n}\n\nvoid load_all() {\n\tprogress.step(1);\n}\n")


@then('"{first}" comes before "{second}"')
def _(c, first, second): assert -1 < c.told.find(first) < c.told.find(second), c.told


@given('a C file with "{a}" and "{b}"')
def _(c, a, b): put(c, "common/treaty.c", f"{a}\n{{\n  return 0;\n}}\n\n{b}\n{{\n  return 0;\n}}\n")


@given('the project holds a copy of its own "{path}" as "{other}"')
def _(c, path, other): put(c, other, (c.root / path).read_text("utf-8"))


@given('{n:d} files that each call "{name}" twice')
def _(c, n, name):
    for i in range(n):
        put(c, f"extra/caller_{i}.gd", f"func go():\n\tdoor.{name}()\n\tdoor.{name}()\n")


@given('a C function "{name}" that declares "{a}" and "{b}" and then calls "{other}"')
def _(c, name, a, b, other):
    put(c, "server/units.c", f"static void {name}(struct player *whose,\n                       struct city *where)\n{{\n  {a}\n  {b}\n\n  {other}(here);\n}}\n\n"
                             f"void {other}(struct tile *at)\n{{\n}}\n")


def version(c, new=None):
    db = sqlite3.connect(c.root / ".claude/lean/parts.db")
    try:
        if new:
            db.execute("create table of_old (x)")
            db.execute(f"pragma user_version = {new}")
            db.commit()
        return db.execute("pragma user_version").fetchone()[0], db.execute("select count(*) from sqlite_master where name = 'of_old'").fetchone()[0]
    finally:
        db.close()


@given("the index is marked as made by an older version")
def _(c):
    c.version = version(c)[0]
    version(c, 1)


@then("the index is of this version")
def _(c): assert version(c) == (c.version, 0), version(c)


@given('the source file "{path}" says "{text}"')
def _(c, path, text): put(c, path, text.replace("\\n", "\n").replace("\\t", "\t") + "\n")
