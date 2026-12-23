"""A smaller, cheaper Claude Code session for small, well-defined code tasks.

    python lean.py setup PROJECT --test-command "pytest {tests}"   write the on-disk part into a project
    python lean.py run [--short-prompt] [--three-tools] [claude arguments ...]   start Claude Code the cheap way

`setup` changes two files, and running it again only refreshes its own parts:
    .claude/settings.json   denies the built-in tools a small change does not need (added to any rules already there)
    CLAUDE.md               a marked block saying which test files mention which source file

Python 3.10+, no packages. Commit the project before `setup`, so git can show and undo what it did.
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


def tests_by_source(root: Path) -> dict[str, list[str]]:
    """source file -> the test files that name it: its path, its file name without the ending, or that as a class."""
    listed = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files"], cwd=root, capture_output=True, text=True,
                            encoding="utf-8", check=True).stdout.splitlines()
    code = [p for p in listed if Path(p).suffix in CODE and (root / p).is_file()]
    texts = {p: (root / p).read_text("utf-8", "replace") for p in code if is_test(p)}
    found = {}
    for src in (p for p in code if not is_test(p)):
        stem = Path(src).stem
        parts = re.split(r"[_-]", stem)   # board_ui is also BoardUI, board-ui and boardUi
        if len(parts) > 1:
            named = re.compile(r"(?<!\w)" + "[_-]?".join(map(re.escape, parts)) + r"(?!\w)", re.I)
        else:
            named = re.compile(rf"(?<!\w){re.escape(stem)}(?!\w)" if len(stem) > 3 else re.escape(src))
        hits = [t for t, body in texts.items() if src in body or named.search(body)]
        if hits:
            found[src] = hits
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


def setup(root: Path, command: str, keep: list[str], local: bool, dry: bool) -> None:
    settings = root / ".claude" / ("settings.local.json" if local else "settings.json")
    try:
        rules = json.loads(settings.read_text("utf-8")) if settings.exists() else {}
    except ValueError as e:
        sys.exit(f"{settings} is not valid JSON, nothing was changed: {e}")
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

    print(f"{settings.relative_to(root)}: {len(added)} tools added to the deny list")
    print(f"CLAUDE.md: {len(new):,} characters, {len(new) - len(old):+,}")
    if dry:
        print("\n" + block + "\n\n(dry run: nothing was written)")
        return
    settings.parent.mkdir(exist_ok=True)
    settings.write_text(json.dumps(rules, indent=2) + "\n", "utf-8", newline="\n")
    notes.write_text(new, "utf-8", newline="\n")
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
        setup(root, a.test_command, [t.strip() for t in a.keep.split(",")], a.local, a.dry_run)
        return 0
    args, env = cheap(a.short_prompt, a.three_tools)
    return subprocess.run([claude(), *args, *rest], env={**os.environ, **env}).returncode


if __name__ == "__main__":
    sys.exit(main())
