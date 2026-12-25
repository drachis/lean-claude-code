import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
import bench  # noqa: E402
import lean  # noqa: E402
import trails  # noqa: E402
import view  # noqa: E402


# ---- helpers

def sh(c, *args, cwd=None, **kw):
    return subprocess.run([str(a) for a in args], cwd=cwd or c.root, capture_output=True, text=True, encoding="utf-8",
                          env=c.env, **kw)


def git(c, *args):
    done = sh(c, "git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *args)
    assert done.returncode == 0, done.stderr
    return done.stdout


def put(c, path, text):
    f = c.root / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, "utf-8", newline="\n")


def commit(c, message):
    git(c, "add", "-A")
    git(c, "commit", "-qm", message)


def snapshot(c):
    return {p.relative_to(c.root).as_posix(): p.read_bytes() for p in c.root.rglob("*")
            if p.is_file() and ".git" not in p.relative_to(c.root).parts}


def rules(c, name="settings.json"):
    return json.loads((c.root / ".claude" / name).read_text("utf-8"))


def setup(c, more=""):
    c.before = snapshot(c)
    c.done = sh(c, sys.executable, ROOT / "lean.py", "setup", c.root, "--test-command", "pytest {tests}", *more.split())


def hook(c, mode, session="s", **event):
    """Runs the installed hook from the command in the settings, through a shell, as Claude Code does."""
    name = {"prompt": "UserPromptSubmit", "tool": "PostToolUse", "stop": "Stop"}[mode]
    command = rules(c, "settings.local.json")["hooks"][name][-1]["hooks"][0]["command"]
    c.hook = subprocess.run(command, shell=True, cwd=c.root, capture_output=True, text=True, encoding="utf-8", env=c.env,
                            input=json.dumps({"cwd": str(c.root), "session_id": session, **event}))
    return c.hook.stdout


def the_map(c):
    f = c.root / ".claude/trails/MAP.md"
    return trails.read_map(f.read_text("utf-8")) if f.exists() else {}


def fake(c, **plan):
    c.plan = {**getattr(c, "plan", {}), **plan}
    f = c.tmp / "plan.json"
    f.write_text(json.dumps(c.plan), "utf-8")
    exe = c.tmp / ("claude.cmd" if os.name == "nt" else "claude")
    code = ROOT / "features/fake_claude.py"
    exe.write_text(f'@"{sys.executable}" "{code}" %*\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{code}" "$@"\n', "utf-8")
    exe.chmod(0o755)
    c.env.update(FAKE=str(f), CLAUDE_CLI=str(exe))


def started(c):
    f = c.tmp / "plan.json.log"
    return [json.loads(x) for x in f.read_text("utf-8").splitlines()] if f.exists() else []


# ---- the project

@given("a project with a source file, a test for it and its own notes")
def _(c):
    c.root = c.tmp / "project"
    c.root.mkdir()
    git(c, "init", "-q", "-b", "main")
    put(c, "src/upload.py", "import os\n\n\ndef send(f):\n    retries = 3\n")
    put(c, "src/lonely.py", "X = 1\n")
    put(c, "tests/test_upload.py", "from src import upload\n")
    put(c, "CLAUDE.md", "# Mine\nkeep this\n")
    commit(c, "Start")
    c.git_was = git_folder(c)


@given("I have run setup")
@when("I run setup")
def _(c): setup(c)


@when('I run setup with "{more}"')
def _(c, more): setup(c, more)


@given("the project's settings have a model, a deny rule and a hook of its own")
def _(c):
    own = {"hooks": [{"type": "command", "command": "echo mine"}]}
    put(c, ".claude/settings.json", json.dumps({"model": "opus", "permissions": {"deny": ["Task", "Bash(rm:*)"]}}))
    put(c, ".claude/settings.local.json", json.dumps({"hooks": {"Stop": [own]}}))


@given('"{file}" is not valid JSON')
def _(c, file): put(c, file, "{oops")


@given("the project is not under git")
def _(c): (c.root / ".git").rename(c.tmp / "gone")


@given("the project has no commits")
def _(c):
    (c.root / ".git").rename(c.tmp / "gone")
    git(c, "init", "-q")
    git(c, "add", "-A")


@given("the project's notes have Windows line endings")
def _(c): (c.root / "CLAUDE.md").write_bytes(b"# Mine\r\nkeep this\r\n")


@given('a source file "{path}"')
def _(c, path):
    put(c, path, "")
    git(c, "add", "-A")


@given('a test file "{path}" that says "{text}"')
def _(c, path, text):
    put(c, path, text + "\n")
    git(c, "add", "-A")


@given("{n:d} source files, each with a test")
def _(c, n):
    for i in range(n):
        put(c, f"src/part_{i:03}.py", "")
        put(c, f"tests/test_part_{i:03}.py", f"import part_{i:03}\n")
    git(c, "add", "-A")


@given("the project's folder has a space in its name")
def _(c):
    c.root = c.root.rename(c.tmp / "my project")


@then("the tools a small change does not need are denied")
def _(c):
    assert set(lean.DENY) <= set(rules(c)["permissions"]["deny"]), c.done.stdout + c.done.stderr


@then("the tools a small change does not need are denied for me")
def _(c): assert set(lean.DENY) <= set(rules(c, "settings.local.json")["permissions"]["deny"])


@then('CLAUDE.md says "{test}" covers "{source}"')
def _(c, test, source): assert f"- {source}: {test}" in (c.root / "CLAUDE.md").read_text("utf-8")


@then("CLAUDE.md still has the project's own notes")
def _(c): assert (c.root / "CLAUDE.md").read_text("utf-8").startswith("# Mine\nkeep this\n")


@then("the trail hooks are installed")
def _(c):
    found = rules(c, "settings.local.json")["hooks"]
    for event in ("UserPromptSubmit", "PostToolUse", "Stop"):
        assert json.dumps(found[event]).count("trails.py") == 1, found


@then("no trail hook is installed")
def _(c): assert "trails.py" not in json.dumps(rules(c, "settings.local.json"))


@then("no file it writes has changed")
@then("nothing in the project has changed")
def _(c):
    now = snapshot(c)
    changed = [p for p in {*now, *c.before} if now.get(p) != c.before.get(p)]
    assert not changed, changed


@then("the model, the deny rule and the hook are still there")
def _(c):
    r = rules(c)
    assert r["model"] == "opus" and "Bash(rm:*)" in r["permissions"]["deny"] and r["permissions"]["deny"].count("Task") == 1
    assert "echo mine" in json.dumps(rules(c, "settings.local.json"))


@then('"{a}" and "{b}" are not denied')
def _(c, a, b): assert not {a, b} & set(rules(c)["permissions"]["deny"])


@then("the project's shared settings do not exist")
def _(c): assert not (c.root / ".claude/settings.json").exists()


@then("it shows the test list")
def _(c): assert "- src/upload.py: tests/test_upload.py" in c.done.stdout, c.done.stderr


@then('it stops and names "{file}"')
def _(c, file): assert c.done.returncode and Path(file).name in c.done.stderr.replace("\\", "/"), c.done


@then('it stops and says "{text}"')
def _(c, text): assert c.done.returncode and text in c.done.stderr + c.done.stdout, c.done


@then("every line of CLAUDE.md has a Windows line ending")
def _(c):
    raw = (c.root / "CLAUDE.md").read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n") > 5 and b"\r\r" not in raw


@then('"{test}" {listed} for "{source}"')
def _(c, test, listed, source):
    rows = [x for x in (c.root / "CLAUDE.md").read_text("utf-8").splitlines() if x.startswith(f"- {source}:")]
    assert any(test in r for r in rows) == (listed == "is listed"), rows


@then("CLAUDE.md lists {n:d} files and says how many it left out")
def _(c, n):
    text = (c.root / "CLAUDE.md").read_text("utf-8")
    assert len(re.findall(r"^- src/", text, re.M)) == n and "(21 more files" in text


# ---- trails

def begin(c, request, session="s"): return hook(c, "prompt", session, prompt=request)


def edit(c, path, new, session="s"):
    hook(c, "tool", session, tool_name="Edit", tool_input={"file_path": str(c.root / path), "new_string": new})


@given('a session asked "{request}" edited the function "send" in "{path}"')
def _(c, request, path):
    begin(c, request)
    put(c, path, "import os\n\n\ndef send(f):\n    retries = 5\n")
    edit(c, path, "retries = 5")
    hook(c, "stop", last_assistant_message="Done.")


@given('a session asked "{request}" searched "{path}" and answered "{answer}"')
def _(c, request, path, answer):
    begin(c, request)
    hook(c, "tool", tool_name="Grep", tool_input={"pattern": "send"}, tool_response={"content": f"{c.root / path}:4:def send(f):\n"})
    hook(c, "stop", last_assistant_message=answer)


@when('a new session asks "{request}"')
@given('a new session has asked "{request}"')
def _(c, request): c.told = begin(c, request, "new")


@then('it is told of "{place}"')
def _(c, place): assert place in c.told, (c.told, c.hook.stderr)


@then('it is not told of "{place}"')
def _(c, place): assert place not in c.told, c.told


@then("it is told nothing")
def _(c): assert c.told == "" and c.hook.returncode == 0, (c.told, c.hook.stderr)


@then('the map does not have "{place}"')
def _(c, place): assert the_map(c) and not any(place in p for p in the_map(c))


@given('a commit "{message}" that changed "{path}"')
def _(c, message, path):
    put(c, path, "\n".join(f"line {i}" for i in range(30)))
    commit(c, message)


@given('a commit "{message}" that renamed "{old}" to "{new}"')
def _(c, message, old, new):
    git(c, "mv", old, new)
    commit(c, message)


@given('a commit "{message}" that deleted "{path}"')
def _(c, message, path):
    git(c, "rm", "-q", path)
    commit(c, message)


@given('that commit was replaced by "{message}" that changed "{path}"')
def _(c, message, path):
    git(c, "reset", "-q", "--hard", "HEAD~1")
    put(c, path, "keys\n")
    commit(c, message)


@then('the commits searched do not include "{word}"')
def _(c, word):
    said = json.loads((c.root / ".claude/trails/git.json").read_text("utf-8"))["search"]["said"]
    assert said and word[:6] not in said


@given('session "a" asked "{one}" and session "b" asked "{two}"')
def _(c, one, two):
    begin(c, one, "a")
    begin(c, two, "b")


@when('session "a" edits "{one}" and session "b" edits "{two}", and both end')
def _(c, one, two):
    edit(c, one, "import os", "a")
    edit(c, two, "X = 1", "b")
    hook(c, "stop", "a", last_assistant_message="")
    hook(c, "stop", "b", last_assistant_message="")


@then('the map has "{path}" for "{yes}" but not for "{no}"')
def _(c, path, yes, no):
    asked = {w for p, r in the_map(c).items() if p.startswith(path) for w in r["asked"]}
    assert yes in asked and no not in asked, the_map(c)


@when("{n:d} sessions that each edited a file of their own end at the same moment")
def _(c, n):
    for i in range(n):
        put(c, f"src/own{i}.py", f"V = {i}\n")
        begin(c, f"Adjust gadget number{'abcdefgh'[i]} colour", f"p{i}")
        edit(c, f"src/own{i}.py", f"V = {i}", f"p{i}")
    with ThreadPoolExecutor(n) as pool:
        list(pool.map(lambda i: hook(c, "stop", f"p{i}", last_assistant_message=""), range(n)))


@then("the map has all {n:d} files")
def _(c, n): assert {f"src/own{i}.py" for i in range(n)} <= set(the_map(c)), the_map(c)


@given("the map holds 3 places, all used often half a year ago")
def _(c):
    c.cfg, c.rows = {**trails.DEFAULTS, "cap_lines": 3}, {}
    for _ in range(4):
        c.rows = trails.fold(c.rows, "old busy work", ["a.py", "b.py", "c.py"], (date.today() - timedelta(180)).isoformat(), c.cfg)


@when("a place is used for the first time today")
def _(c): c.rows = trails.fold(c.rows, "brand new feature", ["d.py"], date.today().isoformat(), c.cfg)


@then("the map has it, and still holds 3 places")
def _(c): assert "d.py" in c.rows and len(c.rows) == 3 and trails.read_map(trails.write_map(c.rows)) == c.rows


@when("I add everything to git")
def _(c): git(c, "add", "-A")


@then("git has no map, no index and no settings with paths of this machine")
def _(c):
    kept = git(c, "ls-files", ".claude").split()
    assert ".claude/settings.json" in kept and not [f for f in kept if re.search(r"MAP|git\.json|local|session|trails\.py", f)], kept


@given("the {what} damaged")
def _(c, what):
    name = {"commit index is": "git.json", "trail settings are": "config.json", "map is": "MAP.md"}[what]
    (c.root / ".claude/trails" / name).write_bytes(b"{\xff\xfe oops | | |")


@then("the hook ends without an error for the session")
def _(c): assert c.hook.returncode == 0 and "Traceback" not in c.hook.stderr, c.hook


# ---- starting sessions

@given("Claude Code will end with code {code:d}")
def _(c, code): fake(c, code=code)


@given("Claude Code is not installed")
def _(c):
    c.missing = True
    c.env.update(CLAUDE_CLI="", PATH=os.path.dirname(sys.executable))


@when('I run a session with "{args}"')
def _(c, args):
    if not getattr(c, "missing", False):
        fake(c)
    c.done = sh(c, sys.executable, ROOT / "lean.py", "run", *args.split(), stdin=subprocess.DEVNULL)


@then('Claude Code gets "{args}"')
def _(c, args): assert started(c)[-1]["args"] == args.split(), (started(c), c.done)


@then('Claude Code does not get "{arg}"')
def _(c, arg): assert arg not in " ".join(started(c)[-1]["args"])


@then("the prompt cache is set to 5 minutes")
def _(c): assert started(c)[-1]["cache"] == "1"


@then("it ends with code {code:d}")
def _(c, code): assert c.done.returncode == code, c.done


# ---- the bench

@given('a "lean" branch with the setup, without trails')
def _(c):
    git(c, "checkout", "-qb", "lean")
    setup(c, "--no-trails")
    commit(c, "lean")
    git(c, "checkout", "-q", "main")
    c.before = snapshot(c)
    fake(c, stdin=True, answer="src/upload.py:send")


def run_bench(c, setups, reps=1):
    (c.tmp / "tasks.json").write_text(json.dumps({"find": {"prompt": "Which code sends uploads abroad?", "reply_has": ["upload.py"],
                                                           "unchanged": True}}), "utf-8")
    c.had = len(started(c))
    c.done = sh(c, sys.executable, ROOT / "bench/bench.py", c.tmp / "tasks.json", "--project", c.root, "--setups", setups, "--reps", reps,
                "--jobs", 1, "--out", c.tmp / "runs/r1")


@given('I have run the bench on one task with the setups "{setups}"')
@when('I run the bench on one task with the setups "{setups}"')
def _(c, setups):
    run_bench(c, setups)
    c.by = {Path(r["cwd"]).name.rsplit("-", 2)[0]: r for r in started(c)}


@when('I run the bench on one task with the setups "{setups}", twice')
def _(c, setups): run_bench(c, setups, 2)


@then('"{name}" ran {a} the deny list and {b} trails')
def _(c, name, a, b):
    assert name in c.by, c.done
    assert bool(c.by[name]["deny"]) == (a == "with") and c.by[name]["trails"] == (b == "with"), c.by[name]


@then('"{name}" also ran with {what}')
def _(c, name, what):
    args = " ".join(c.by[name]["args"])
    assert c.by[name]["trails"] and "--effort low" in args and ("Bash,Read,Edit" in args) == ("three" in what), args


@then("no run was told where another went")
def _(c):
    runs = started(c)
    assert len(runs) == 2 and all(r["trails"] for r in runs), c.done
    assert not any("Earlier requests" in r["told"] for r in runs), runs


@then("no copies are left behind")
def _(c): assert not list((c.tmp / "runs/r1/copies").iterdir())


@then("no new session is started")
def _(c): assert c.had == 2 == len(started(c)), (c.had, c.done)


@given("Claude Code has reached its limit")
def _(c): fake(c, limit=True)


@given("Claude Code will not run the hooks")
def _(c): fake(c, no_hooks=True)


@then("no run counts as done")
def _(c): assert not list((c.tmp / "runs/r1").glob("*.check"))


@given('Claude Code will answer "{answer}" and write "{text}" to "{path}"')
@given('Claude Code will answer "{answer}" and write "" to "{path}"')
def _(c, answer, path, text=""):
    c.answer = answer
    if text:
        put(c, path, text)


@when("a task that needs {rule} is checked")
def _(c, rule):
    task = {"file_has": {"src/upload.py": r"RETRIES = 5\b"}} if "in the file" in rule else {"reply_has": ["upload.py"], "unchanged": True}
    c.ok = bench.check(task, c.root, c.answer)


@then("it passes")
def _(c): assert c.ok[0], c.ok


@then("it fails")
def _(c): assert not c.ok[0], c.ok


@given('"raw" finished tasks "{a}" and "lean" finished task "{b}" for 60% less')
def _(c, a, b):
    def row(s, t, usd): return {"state": "done", "setup": s, "task": t, "usd": usd, "input": 1000, "output": 10, "passed": True}
    c.rows = [row("raw", t, 9 if t == "big" else .1) for t in a.split(", ")] + [row("lean", t, .04) for t in b.split(", ")]


@when("I ask for the report")
def _(c): c.report = bench.report(c.rows)


@then('it compares only "{task}" and says -60%')
def _(c, task): assert f"1 tasks that every setup finished: {task}\n" in c.report and "-60%" in c.report, c.report


@then("it says there is nothing fair to compare")
def _(c): assert "nothing fair" in c.report


@when("I open the page")
def _(c):
    view.BENCH = c.tmp / "runs"
    view.runs.__defaults__ = (view.BENCH,)
    server = ThreadingHTTPServer(("127.0.0.1", 0), view.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    at = f"http://127.0.0.1:{server.server_port}"
    c.listed = json.loads(urllib.request.urlopen(at + "/runs.json").read())
    (c.tmp / "secret.diff").write_text("secret", "utf-8")
    try:
        c.leak = urllib.request.urlopen(at + "/file?round=..&f=secret.diff").read()
    except urllib.error.HTTPError as e:
        c.leak = e.code
    server.shutdown()
    server.server_close()


@then("it lists {n:d} finished runs")
def _(c, n): assert [r["state"] for r in c.listed] == ["done"] * n, c.listed


@then("it does not hand out files from outside the runs")
def _(c): assert c.leak == 404, c.leak


@given("a history of {n:d} commits")
def _(c, n):
    for i in range(n):
        put(c, "src/upload.py", f"{i}\n")
        git(c, "commit", "-qam", f"Uploads retry number {'abcdef'[i % 6]} again")


@given("a history where words are only shared with later commits")
def _(c):
    for i, word in enumerate(("alpine", "bronze", "copper", "desert", "ember", "forest", "garnet", "harbor")):
        put(c, "src/lonely.py", f"{i}\n")
        git(c, "commit", "-qam", f"{word} {word[::-1]}")


@when("I replay the history")
def _(c):
    c.done = sh(c, sys.executable, ROOT / "bench/replay.py", c.root, "--last", 30)
    c.rows_tried = [r.split() for r in c.done.stdout.splitlines()[2:]]


@then("every row tried the same number of commits")
def _(c): assert len(c.rows_tried) >= 3 and len({r[1] for r in c.rows_tried}) == 1 and int(c.rows_tried[0][1]) == 30, c.done


@then("the search has no hits")
def _(c): assert c.rows_tried and all(int(r[1]) > 0 and r[2] == "0%" for r in c.rows_tried), c.done


@given("another session is writing the map for 4 more seconds")
def _(c):
    lock = c.root / ".claude/trails/lock"
    lock.touch()
    threading.Timer(4, lock.unlink).start()


@given("a session was cut off while writing the map")
def _(c):
    lock = c.root / ".claude/trails/lock"
    lock.touch()
    os.utime(lock, (time.time() - 60,) * 2)


def git_folder(c): return {p.relative_to(c.root).as_posix(): p.read_bytes() for p in (c.root / ".git").rglob("*") if p.is_file()}


@then("nothing in the .git folder has changed")
def _(c): assert git_folder(c) == c.git_was


@then('.gitignore leaves out "{path}"')
def _(c, path): assert path in (c.root / ".gitignore").read_text("utf-8").splitlines()
