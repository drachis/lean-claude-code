"""A smaller, cheaper Claude Code session for small, well-defined code tasks.

    uv run lean.py setup PROJECT --test-command "pytest {tests}"   write the on-disk part into a project
    uv run lean.py run [--three-tools] [--parts] [claude arguments ...]   start Claude Code the cheap way

`setup` changes two files, and running it again only refreshes its own parts:
    .claude/settings.json   denies the built-in tools a small change does not need (added to any rules already there)
    CLAUDE.md               a marked block saying which test files mention which source file
It also installs hooks that remember where work went (trails.py), for you only; --no-trails leaves them out.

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
START, END = "<!-- lean:tests start (made by lean.py, edits here are lost) -->", "<!-- lean:tests end -->"
CODE = {".py", ".js", ".jsx", ".ts", ".tsx", ".gd", ".cs", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".lua", ".c",
        ".cc", ".cpp", ".h", ".hpp", ".swift"}
MAX_LINES = 80      # the block is in the context of every request, so it has to stay small
MANY = 8            # a file named by more tests than this is better served by the whole suite


def is_test(path: str) -> bool:
    *folders, name = path.lower().split("/")
    return (bool({"test", "tests", "__tests__", "spec", "specs"} & set(folders))
            or re.search(r"^test_|_test\.|\.test\.|\.spec\.|_spec\.(?!c$|cc$|cpp$|h$|hpp$)", name) is not None)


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


def without_trails(rules: dict) -> dict:
    """The settings without the trail hooks, and without what that leaves empty."""
    hooks = {event: [g for g in groups if "trails.py" not in json.dumps(g)] for event, groups in rules.get("hooks", {}).items()}
    rest = {k: v for k, v in rules.items() if k != "hooks"}
    return {**rest, **({"hooks": kept} if (kept := {e: g for e, g in hooks.items() if g}) else {})}


def install_trails(root: Path) -> None:
    """The trail hooks (trails.py), for you only: they go in settings.local.json, because they run with this repo's own
    Python by its full path, whatever a shell would find. Run setup again after moving this repo."""
    import trails
    folder = root / ".claude" / "trails"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trails.py").unlink(missing_ok=True)      # earlier versions put a copy of the program there
    (folder / ".gitignore").write_text("# The map holds words from your requests, so only the settings go in git.\n*\n"
                                       "!.gitignore\n!config.json\n", "utf-8", newline="\n")
    if not (folder / "config.json").exists():
        commits = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=root, capture_output=True, text=True).stdout
        write_rules(folder / "config.json", {**trails.DEFAULTS, "cap_lines": 200 if int(commits or 0) > 1000 else 40})
    python, code = Path(sys.executable).as_posix(), Path(trails.__file__).as_posix()   # not resolved: a venv's is a link
    tried = subprocess.run([python, "-I", code, "check"], input=json.dumps({"cwd": str(root)}), capture_output=True, text=True,
                           env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})
    if not tried.stdout.startswith("trails: ok"):       # in a session a failing hook would go unseen
        sys.exit(f"The trail hooks do not run, so they were not installed:\n{(tried.stderr or tried.stdout)[-600:]}")
    print(tried.stdout.strip())

    local = root / ".claude" / "settings.local.json"
    rules = without_trails(read_rules(local))
    if has_plugin(root):
        if local.exists():
            write_rules(local, rules)
        print("Trails: the lean plugin runs the hooks")
        return
    for event, mode, tools in (("UserPromptSubmit", "prompt", None), ("Stop", "stop", None),
                               ("PostToolUse", "tool", "Read|Edit|MultiEdit|Write|Grep|Glob|Bash|mcp__.*")):
        groups = rules.setdefault("hooks", {}).setdefault(event, [])
        hook = {"type": "command", "command": f'"{python}" -I "{code}" {mode}', "timeout": 30}
        groups.append({**({"matcher": tools} if tools else {}), "hooks": [hook]})
    write_rules(local, rules)
    print("Trails: three hooks in .claude/settings.local.json")
    if subprocess.run(["git", "check-ignore", "-q", str(local)], cwd=root).returncode:    # it holds this machine's paths
        exclude = root / subprocess.run(["git", "rev-parse", "--git-path", "info/exclude"], cwd=root, capture_output=True,
                                        text=True, check=True).stdout.strip()
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a", encoding="utf-8") as f:
            f.write("\n.claude/settings.local.json\n")


def has_plugin(root: Path) -> bool:
    """Whether the lean plugin is on here: for the person, the project, or the person in this project. The last word counts."""
    on = False
    for f in (Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json",
              root / ".claude/settings.json", root / ".claude/settings.local.json"):
        on = next((v for k, v in read_rules(f).get("enabledPlugins", {}).items() if k.startswith("lean@")), on)
    return bool(on)


def has_mcp(root: Path) -> bool:
    """Whether Claude Code has MCP servers here, such as a game engine's. Only looks for them, in the places it keeps them."""
    def servers(f: Path) -> dict:
        try:
            return json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            return {}
    mine = servers(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()) / ".claude.json")
    here = mine.get("projects", {}).get(root.as_posix()) or mine.get("projects", {}).get(str(root)) or {}
    return any(x.get("mcpServers") for x in (servers(root / ".mcp.json"), mine, here))


def setup(root: Path, command: str, keep: list[str], local: bool, dry: bool, trails: bool) -> None:
    settings = root / ".claude" / ("settings.local.json" if local else "settings.json")
    rules, mine = read_rules(settings), root / ".claude" / "settings.local.json"
    read_rules(mine)                    # read both before anything is written, so a broken one stops setup cleanly
    denied = rules.setdefault("permissions", {}).setdefault("deny", [])
    if has_mcp(root) and "ToolSearch" not in keep:
        keep = [*keep, "ToolSearch"]
        denied[:] = [t for t in denied if t != "ToolSearch"]
        print("ToolSearch stays on: this project has MCP servers, and their tools may load through it")
    added = [t for t in DENY if t not in denied and t not in keep]
    denied += added

    notes = root / "CLAUDE.md"
    old = notes.read_text("utf-8") if notes.exists() else f"# {root.name}\n"
    ends = "\r\n" if notes.exists() and b"\r\n" in notes.read_bytes() else "\n"
    block = tests_block(root, command)
    if START in old and END in old:
        new = old[:old.index(START)] + block + old[old.index(END) + len(END):]
    else:
        new = old.rstrip() + "\n\n" + block + "\n"

    print(f"{settings.relative_to(root).as_posix()}: {len(added)} tools added to the deny list")
    print(f"CLAUDE.md: {len(new):,} characters, {len(new) - len(old):+,}")
    if dry:
        print("\n" + block + "\n\n(dry run: nothing was written" + (", trails not installed)" if trails else ")"))
        return
    write_rules(settings, rules)
    notes.write_text(new, "utf-8", newline=ends)
    if trails:
        install_trails(root)
    elif mine.exists():
        write_rules(mine, without_trails(read_rules(mine)))
    if "## Words" not in new:
        print("Next: add a short '## Words' list to CLAUDE.md (see the README).")


def claude() -> str:
    found = os.environ.get("CLAUDE_CLI") or shutil.which("claude")
    return found or sys.exit("The claude command was not found: install Claude Code, or set CLAUDE_CLI to its path.")


def with_parts() -> list[str]:
    """Arguments that add the project's own MCP server (parts.py) to whatever servers the project already has. Reading with
    it needs no permission; changing files does, as always."""
    here = Path(__file__).resolve().parent
    config = here / ".parts.json"       # a file, as JSON in an argument does not survive every shell
    text = json.dumps({"mcpServers": {"project": {"command": sys.executable, "args": [str(here / "parts.py")]}}})
    if not config.exists() or config.read_text("utf-8") != text:    # else left alone: another session may be reading it
        config.write_text(text, "utf-8")
    return ["--mcp-config", str(config), "--allowedTools", "mcp__project__about,mcp__project__look,mcp__project__things"]


def with_brief() -> list[str]:
    """Arguments that add a hook: with each request go the parts of the project whose words match it (parts.py --brief)."""
    here = Path(__file__).resolve().parent
    config = here / ".parts-hook.json"
    command = f'"{Path(sys.executable).as_posix()}" "{(here / "parts.py").as_posix()}" --brief'
    text = json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": command, "timeout": 30}]}]}})
    if not config.exists() or config.read_text("utf-8") != text:
        config.write_text(text, "utf-8")
    return ["--settings", str(config)]


def cheap(three_tools: bool = False, parts: bool = False, brief: bool = False) -> tuple[list[str], dict[str, str]]:
    """The extra arguments and environment of a cheap session. --tools takes a list, so a flag must follow it."""
    return ((["--tools", "Bash,Read,Edit"] if three_tools else []) + (with_parts() if parts else []) + (with_brief() if brief else []) + ["--effort", "low"],
            {"FORCE_PROMPT_CACHING_5M": "1"})


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    sub = p.add_subparsers(dest="what", required=True)
    s = sub.add_parser("setup", help="write the on-disk part into a project")
    s.add_argument("project", type=Path)
    s.add_argument("--test-command", required=True, help='how to run some of the tests, such as "pytest {tests}"')
    s.add_argument("--keep", default="", help="tools to leave on, with commas, such as Skill,WebFetch")
    s.add_argument("--no-trails", action="store_true", help="do not remember where work went for later requests")
    s.add_argument("--local", action="store_true", help="use settings.local.json: only you, not the team")
    s.add_argument("--dry-run", action="store_true", help="show what would be written")
    r = sub.add_parser("run", help="start Claude Code the cheap way", allow_abbrev=False)
    r.add_argument("--three-tools", action="store_true", help="only Bash, Read and Edit")
    r.add_argument("--parts", action="store_true", help="add tools that know the project's own parts and how they connect")
    r.add_argument("--brief", action="store_true", help="send the parts of the project that match along with each request")
    a, rest = p.parse_known_args()
    if a.what == "setup":
        if rest:
            p.error("unknown arguments: " + " ".join(rest))
        root = a.project.resolve()
        if not (root / ".git").exists():
            sys.exit(f"{root} is not the top folder of a git project.")
        setup(root, a.test_command, [t.strip() for t in a.keep.split(",")], a.local, a.dry_run, not a.no_trails)
        return 0
    args, env = cheap(a.three_tools, a.parts, a.brief)
    return subprocess.run([claude(), *args, *rest], env={**os.environ, **env}).returncode


if __name__ == "__main__":
    sys.exit(main())
