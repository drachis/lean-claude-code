"""Measure setups against each other on your own project: same tasks, same round, fresh copies.

    uv run bench/bench.py TASKS.json --project PROJECT --raw main --lean lean --out runs/r1
    uv run bench/bench.py --report runs/r1

Setups (--setups):
    raw         Claude Code as it comes, on the --raw version of the project
    lean        the --lean version (after `lean.py setup`), started normally
    lean@fast   the same, started like `lean.py run`
    lean@max    the same, started like `lean.py run --three-tools`
    lean@parts  the same, started like `lean.py run --parts`
    lean@brief  the same, started like `lean.py run --brief`
    notrails    like lean, without the trail hooks
Every copy gets trails of its own, with no sessions in them, so no run is tipped off by another.

Every run is a real Claude Code session and uses your plan or API credit. Sessions work in copies of the project under
--out, never in the project itself, but they run commands without asking, so only use tasks and projects you trust.
A run that has a result is skipped, so the same command carries on where it stopped.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics as st
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import lean  # noqa: E402
import parts  # noqa: E402
import view  # noqa: E402

SETUPS = {"raw": None, "notrails": None, "lean": None, "lean@fast": {}, "lean@max": {"three_tools": True},
          "lean@parts": {"parts": True}, "lean@brief": {"brief": True}}
TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "PowerShell"]


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", "-c", "core.longpaths=true", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout.strip()


def check(task: dict, where: Path, answer: str) -> tuple[bool, str]:
    """Whether the task was done: every rule the task gives has to hold."""
    if task.get("unchanged") and git("status", "--porcelain", "--", ".", ":!.claude", cwd=where):
        return False, "files were changed"
    for words in task.get("reply_has", []):
        if words not in answer:
            return False, f"the answer lacks {words!r}"
    for path, pattern in task.get("file_has", {}).items():
        f = where / path
        if not f.is_file() or not re.search(pattern, f.read_text("utf-8", "replace")):
            return False, f"{path} does not match {pattern!r}"
    if task.get("command"):
        got = subprocess.run(task["command"], shell=True, cwd=where, capture_output=True, text=True, errors="replace")
        if got.returncode:
            return False, f"the check command failed ({got.returncode})"
    return True, "ok"


def run_one(out: Path, commit: str, setup: str, name: str, task: dict, rep: int, model: str) -> str:
    run = f"{setup}-{name}-r{rep}"
    log, where = out / f"{run}.jsonl", out / "copies" / run
    if log.with_suffix(".check").exists():
        return f"{run}: already done"
    if where.exists():
        git("worktree", "remove", "--force", str(where), cwd=out / "base")
    git("worktree", "add", "-q", "--detach", str(where), commit, cwd=out / "base")
    if setup.startswith("lean"):
        lean.install_trails(where)
    if (SETUPS[setup] or {}).get("brief"):
        parts.Index(where).update(parts.stamps(where))      # as setup does, so that no request has to wait for it
    args, env = ([], {}) if SETUPS[setup] is None else lean.cheap(**SETUPS[setup])
    cmd = [lean.claude(), "-p", "--output-format", "stream-json", "--verbose", "--include-hook-events", "--permission-mode", "acceptEdits",
           "--strict-mcp-config", "--no-session-persistence", "--model", model, *args, "--allowedTools", *TOOLS, "mcp__project"]
    with log.open("wb") as f:
        subprocess.run(cmd, input=task["prompt"].encode(), stdout=f, stderr=subprocess.STDOUT, cwd=where,
                       env={**os.environ, **env}, timeout=3600)
    end = view.result_of(log)
    if not end or end.get("is_error"):
        raise RuntimeError(f"{run} did not finish, stopping: {str((end or {}).get('result', 'no result'))[:200]}")
    if setup.startswith("lean") and (b'"hook_response"' not in log.read_bytes() or (where / ".claude/trails/error.txt").exists()):
        raise RuntimeError(f"{run}: the trail hooks failed, so this run would not measure trails. Stopping")
    git("add", "-A", "-N", cwd=where)
    log.with_suffix(".diff").write_text(git("diff", "--", ".", ":!.claude", cwd=where) + "\n", "utf-8")
    ok, note = check(task, where, end.get("result", ""))
    log.with_suffix(".check").write_text(json.dumps({"ok": ok, "note": note}), "utf-8")
    for wait in (0, 2, 5):          # Windows may still hold a file of the session that just ended
        time.sleep(wait)
        try:
            git("worktree", "remove", "--force", str(where), cwd=out / "base")
            break
        except subprocess.CalledProcessError:
            continue
    else:
        print(f"{run}: its copy could not be removed, you can delete {where}", flush=True)
    return f"{run}: {'PASS' if ok else 'FAIL'} {note}, ${end.get('total_cost_usd', 0):.4f}"


def report(rows: list[dict]) -> str:
    """Means per task, only over the tasks every setup finished, so each line stands for the same work."""
    rows = [r for r in rows if r["state"] == "done"]
    order = {s: i for i, s in enumerate(SETUPS)}
    setups = sorted({r["setup"] for r in rows}, key=lambda s: order.get(s, 99))
    if not setups:
        return "No finished runs."
    ran = {s: {r["task"] for r in rows if r["setup"] == s} for s in setups}
    shared = sorted(set.intersection(*ran.values()))
    if not shared:
        return "No task was finished by every setup, so there is nothing fair to compare."
    lines = [f"{len(shared)} tasks that every setup finished: {', '.join(shared)}",
             f"{'setup':12}{'passed':>9}{'$ est.':>10}{'input':>9}{'output':>9}   against {setups[0]}: $, input"]
    first: dict[str, float] = {}
    for s in setups:
        mine = [r for r in rows if r["setup"] == s and r["task"] in shared]
        m = {k: st.mean(st.mean(r[k] for r in mine if r["task"] == t) for t in shared) for k in ("usd", "input", "output")}
        first = first or m
        diff = "" if m is first else f"   {m['usd'] / first['usd'] - 1:+.0%}, {m['input'] / first['input'] - 1:+.0%}"
        lines.append(f"{s:12}{sum(bool(r['passed']) for r in mine):>5}/{len(mine):<3}{m['usd']:>10.4f}"
                     f"{m['input'] / 1000:>8.0f}k{m['output']:>9.0f}{diff}")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tasks", type=Path, nargs="?", help="see tasks.example.json")
    p.add_argument("--project", type=Path)
    p.add_argument("--raw", default="main", help="branch or commit without the lean files")
    p.add_argument("--lean", default="lean", help="branch or commit with them")
    p.add_argument("--setups", default="raw,lean,lean@fast,lean@max")
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--jobs", type=int, default=2, help="sessions at once")
    p.add_argument("--model", default="sonnet")
    p.add_argument("--out", type=Path, default=Path("runs/r1"))
    p.add_argument("--report", type=Path, metavar="ROUND", help="only print a round's table")
    a = p.parse_args()
    out = (a.report or a.out).resolve()
    if not a.report:
        setups = a.setups.split(",")
        if not a.tasks or not a.project or not set(setups) <= set(SETUPS):
            p.error("give a tasks file and --project, and setups from: " + ", ".join(SETUPS))
        tasks = json.loads(a.tasks.read_text("utf-8"))
        bad = [t for t in tasks if not re.fullmatch(r"[a-z][a-z0-9_]*", t)]
        if bad:
            p.error("task names may only hold a-z, 0-9 and _: " + ", ".join(bad))
        project = a.project.resolve()
        commits = {s: git("rev-parse", (a.raw if s == "raw" else a.lean) + "^{commit}", cwd=project) for s in setups}
        out.mkdir(parents=True, exist_ok=True)
        if not (out / "base").exists():
            git("clone", "-q", "--no-checkout", str(project), str(out / "base"), cwd=out)
            git("remote", "remove", "origin", cwd=out / "base")   # nothing a session does can reach the project
        todo = [(s, n, r) for r in range(1, a.reps + 1) for n in tasks for s in setups]   # setups side by side in time
        with ThreadPoolExecutor(a.jobs) as pool:
            jobs = [pool.submit(run_one, out, commits[s], s, n, tasks[n], r, a.model) for s, n, r in todo]
            for job in jobs:
                try:
                    print(job.result(), flush=True)
                except Exception as e:   # most often a usage limit: more runs would fail the same way
                    pool.shutdown(cancel_futures=True)
                    print(f"Stopped: {e}\nRun the same command again to carry on.")
                    return 1
    print("\n" + report([r for r in view.runs(out.parent) if r["round"] == out.name]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
