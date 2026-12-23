"""A smaller, cheaper Claude Code session for small, well-defined code tasks.

    uv run lean.py setup PROJECT --test-command "pytest {tests}"   write the on-disk part into a project
    uv run lean.py run [--short-prompt] [--three-tools] [claude arguments ...]   start Claude Code the cheap way

`setup` changes two files, and running it again only refreshes its own parts:
    .claude/settings.json   denies the built-in tools a small change does not need (added to any rules already there)
    CLAUDE.md               a marked block saying which test files mention which source file
With --trails it also installs hooks that remember where work went (trails.py).

uv gets the Python it needs; there are no packages. Commit the project before `setup`, so git can show and undo what it did.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Each tool's description is in the context of every request. A small edit needs none of these.
DENY = ["Task", "Artifact", "ArtifactComments", "ArtifactData", "CronCreate", "CronDelete", "CronList", "EnterWorktree",
        "ExitWorktree", "ListAgents", "McpTaskCheck", "Monitor", "NotebookEdit", "PushNotification", "RemoteTrigger",
        "ReportFindings", "SavePlugin", "ScheduleWakeup", "SendMessage", "Skill", "TaskStop", "ToolSearch", "WebSearch",
        "WebFetch", "PowerShell"]
SHORT_PROMPT = ("You are a coding agent working on the project in the current folder. Find the code with searches and "
                "short reads, make the smallest change that does the task, run the tests that cover it, and report "
                "truthfully what you changed and checked. Make independent tool calls together in one message.")
START, END = "<!-- lean:tests start (made by lean.py, edits here are lost) -->", "<!-- lean:tests end -->"
CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".gd", ".cs", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".lua", ".c",
        ".cc", ".cpp", ".h", ".hpp", ".swift"}
MAX_LINES = 80      # the block is in the context of every request, so it has to stay small
MANY = 8            # a file named by more tests than this is better served by the whole suite


def is_test(path: str) -> bool:
    *folders, name = path.lower().split("/")
    return (bool({"test", "tests", "__tests__", "spec", "specs"} & set(folders))
            or re.search(r"^test_|_test\.|\.test\.|\.spec\.|_spec\.", name) is not None)


def plain(word: str) -> str:
    return re.sub(r"[_-]", "", word).lower()


def tests_by_source(root: Path) -> dict[str, list[str]]:
    """source file -> the test files that name it: its path, its file name without the ending, or that as a class."""
    listed = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files"], cwd=root, capture_output=True, text=True,
                            encoding="utf-8", check=True).stdout.splitlines()
    code = [p for p in listed if Path(p).suffix in CODE and (root / p).is_file()]
    named: dict[str, set[str]] = {}         # a word -> the tests with it; each test is read once, however many sources
    texts = {p: (root / p).read_text("utf-8", "replace") for p in code if is_test(p)}
    for test, body in texts.items():
        words = set(re.findall(r"\w+", body))
        for w in words | {"~" + plain(w) for w in words | set(re.findall(r"[\w-]+", body))}:
            named.setdefault(w, set()).add(test)
    found = {}
    for src in (p for p in code if not is_test(p)):
        stem = Path(src).stem
        if re.search(r"[_-]", stem):        # board_ui is also BoardUI, board-ui and boardUi
            hits = named.get("~" + plain(stem), set())
        elif len(stem) > 3:
            hits = named.get(stem, set())
        else:                               # too short to mean this file: only its whole path counts
            hits = {t for t, body in texts.items() if src in body}
        if hits:
            found[src] = sorted(hits)
    return found


def tests_block(root: Path, command: str) -> str:
    found = tests_by_source(root)
    rows = [f"- {src}: " + (", ".join(ts) if len(ts) <= MANY else f"{len(ts)} test files, run them all")
            for src, ts in sorted(found.items())]
    left = len(rows) - MAX_LINES
    if left > 0:
        rows = rows[:MAX_LINES] + [f"- ({left} more files not listed: search the tests for the file's name)"]
    return "\n".join([START, "## Tests", f"Run only the test files that cover what you changed: `{command}`"
                      + (", with those files in place of {tests}." if "{tests}" in command else "."),
                      "If a file is not listed, search the tests for what it does, and say so if nothing covers it.",
                      "Test files that mention each source file:", *rows, END])


def read_rules(path: Path) -> dict:
    try:
        return json.loads(path.read_text("utf-8")) if path.exists() else {}
    except ValueError as e:
        sys.exit(f"{path} is not valid JSON, nothing was changed: {e}")


def write_rules(path: Path, rules: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(rules, indent=2) + "\n", "utf-8", newline="\n")


def install_trails(root: Path) -> None:
    """The trail hooks (trails.py), for you only: they go in settings.local.json, because they run with this repo's own
    Python by its full path, whatever a shell would find. Run setup again after moving this repo."""
    import trails
    folder = root / ".claude" / "trails"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trails.py").write_text(Path(trails.__file__).read_text("utf-8"), "utf-8", newline="\n")
    (folder / ".gitignore").write_text("# The map holds words from your requests, so only the settings go in git.\n*\n"
                                       "!.gitignore\n!config.json\n", "utf-8", newline="\n")
    if not (folder / "config.json").exists():
        commits = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=root, capture_output=True, text=True).stdout
        write_rules(folder / "config.json", {**trails.DEFAULTS, "cap_lines": 200 if int(commits or 0) > 1000 else 40})
    python, code = Path(sys.executable).as_posix(), (folder / "trails.py").as_posix()   # not resolved: a venv's is a link
    tried = subprocess.run([python, "-I", code, "check"], input="{}", capture_output=True, text=True)
    if not tried.stdout.startswith("trails: ok"):       # in a session a failing hook would go unseen
        sys.exit(f"The trail hooks do not run, so they were not installed:\n{(tried.stderr or tried.stdout)[-600:]}")
    print(tried.stdout.strip())

    local = root / ".claude" / "settings.local.json"
    rules = read_rules(local)
    for event, mode, tools in (("UserPromptSubmit", "prompt", None), ("Stop", "stop", None),
                               ("PostToolUse", "tool", "Read|Edit|MultiEdit|Write|Grep|Glob|Bash")):
        groups = rules.setdefault("hooks", {}).setdefault(event, [])
        groups[:] = [g for g in groups if "trails/trails.py" not in json.dumps(g)]
        hook = {"type": "command", "command": f'"{python}" -I "{code}" {mode}', "timeout": 30}
        groups.append({**({"matcher": tools} if tools else {}), "hooks": [hook]})
    write_rules(local, rules)
    print("Trails: three hooks in .claude/settings.local.json")
    if subprocess.run(["git", "check-ignore", "-q", str(local)], cwd=root).returncode:
        print("Do not commit .claude/settings.local.json: it holds paths on this machine. Add it to .gitignore.")


def setup(root: Path, command: str, keep: list[str], local: bool, dry: bool, trails: bool = False) -> None:
    settings = root / ".claude" / ("settings.local.json" if local else "settings.json")
    rules = read_rules(settings)
    denied = rules.setdefault("permissions", {}).setdefault("deny", [])
    added = [t for t in DENY if t not in denied and t not in keep]
    denied += added

    notes = root / "CLAUDE.md"
    old = notes.read_text("utf-8") if notes.exists() else f"# {root.name}\n"
    block = tests_block(root, command)
    if START in old and END in old:
        new = old[:old.index(START)] + block + old[old.index(END) + len(END):]
    else:
        new = old.rstrip() + "\n\n" + block + "\n"

    print(f"{settings.relative_to(root).as_posix()}: {len(added)} tools added to the deny list")
    print(f"CLAUDE.md: {len(new):,} characters, {len(new) - len(old):+,}")
    if dry:
        print("\n" + block + "\n\n(dry run: nothing was written)")
        return
    write_rules(settings, rules)
    notes.write_text(new, "utf-8", newline="\n")
    if trails:
        install_trails(root)
    if "## Words" not in new:
        print("Next: add a short '## Words' list to CLAUDE.md (see the README).")


def claude() -> str:
    found = os.environ.get("CLAUDE_CLI") or shutil.which("claude")
    return found or sys.exit("The claude command was not found: install Claude Code, or set CLAUDE_CLI to its path.")


def cheap(short_prompt: bool = False, three_tools: bool = False) -> tuple[list[str], dict[str, str]]:
    """The extra arguments and environment of a cheap session. --tools takes a list, so a flag must follow it."""
    args = (["--tools", "Bash,Read,Edit"] if three_tools else []) + (["--system-prompt", SHORT_PROMPT] if short_prompt else [])
    return args + ["--effort", "low"], {"FORCE_PROMPT_CACHING_5M": "1"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    sub = p.add_subparsers(dest="what", required=True)
    s = sub.add_parser("setup", help="write the on-disk part into a project")
    s.add_argument("project", type=Path)
    s.add_argument("--test-command", required=True, help='how to run some of the tests, such as "pytest {tests}"')
    s.add_argument("--keep", default="", help="tools to leave on, with commas, such as Skill,WebFetch")
    s.add_argument("--trails", action="store_true", help="remember where work went, and offer it to later requests")
    s.add_argument("--local", action="store_true", help="use settings.local.json: only you, not the team")
    s.add_argument("--dry-run", action="store_true", help="show what would be written")
    r = sub.add_parser("run", help="start Claude Code the cheap way", allow_abbrev=False)
    r.add_argument("--short-prompt", action="store_true", help="replace Claude Code's own system prompt (see the README)")
    r.add_argument("--three-tools", action="store_true", help="only Bash, Read and Edit")
    a, rest = p.parse_known_args()
    if a.what == "setup":
        if rest:
            p.error("unknown arguments: " + " ".join(rest))
        root = a.project.resolve()
        if not (root / ".git").exists():
            sys.exit(f"{root} is not the top folder of a git project.")
        setup(root, a.test_command, [t.strip() for t in a.keep.split(",")], a.local, a.dry_run, a.trails)
        return 0
    args, env = cheap(a.short_prompt, a.three_tools)
    return subprocess.run([claude(), *args, *rest], env={**os.environ, **env}).returncode


if __name__ == "__main__":
    sys.exit(main())
