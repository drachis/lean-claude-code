"""Trails: where earlier work on a project went, offered to later requests that sound like it.

`lean.py setup --trails` copies this file to .claude/trails/ and has Claude Code run it. The model is asked for nothing.

    prompt  a request comes in: prints places that similar requests, and similar commits, went to
    tool    a file is read, searched or edited: notes it
    stop    the turn ends: folds what was edited, and what the answer named and had opened, into the map

There are two memories, both in .claude/trails/:
    MAP.md    where sessions went: one line per place, edited in place and capped. Places used often and lately stay;
              the rest fade out
    git.json  words and files of past commits, read from git once and then kept up to date. Git is never written
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent      # .claude/trails, once installed
DEFAULTS = {"cap_lines": 40, "half_life_days": 60, "git_commits": 10000, "offer_trails": 5, "offer_files": 5}
STOP = set("the a an and or of to in on at for with when what which where how does do is it its this that be make made "
           "change changes changed add added adds fix fixed fixes update updated remove removed answer file files function "
           "not anything into from as by are was were will would should their them they then than also same use uses used "
           "now still too more less want like could please can you new all but has have only".split())
ENDINGS = ("py|js|jsx|ts|tsx|vue|svelte|gd|tscn|tres|cs|go|rs|java|kt|rb|php|lua|c|cc|cpp|h|hpp|swift|json|toml|yaml|yml|"
           "cfg|ini|html|css|scss|sql|sh|md|txt")
PLACE = re.compile(rf"(?<![/\w])(\w[\w./-]*\.(?:{ENDINGS}))\b(?::((?:[A-Za-z_]\w*(?:::|\.))*[A-Za-z_]\w*))?")
LINE = re.compile(r"^- (\S+) \| (.*?) \| asked as: (.*?) \| (\d+)x, last (\d{4}-\d\d-\d\d)$")
DEFINES = re.compile(r"^\s*(?:(?:export|default|async|static|public|private|protected|internal|override|final|abstract|"
                     r"inline|local|pub(?:\([^)]*\))?)\s+)*(?:def|func|function|fn|fun|class|interface|struct|impl|enum|"
                     r"trait|module)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)")
C_LIKE = re.compile(r"^[A-Za-z_][\w\s*&:<>,~]*?\b(\w+)\s*\([^;]*$")      # int main(int argc, ...  with no indent
TIMES = "\u00d7"
SWEEP = 12       # a commit that touches more files than this says little about any of them


def words(text: str) -> set[str]:
    """The words that carry meaning, cut to six letters so that upload, uploads and uploading are one word."""
    return {w[:6] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP}


# ---- the map -------------------------------------------------------------------------------------------------------

def read_map(text: str) -> dict[str, dict]:
    rows = {}
    for m in filter(None, map(LINE.match, text.splitlines())):
        asked = {w: int(n) for w, n in re.findall(r"(\w+)\u00d7(\d+)", m[3])}
        rows[m[1]] = {"what": m[2], "asked": asked, "uses": int(m[4]), "last": m[5]}
    return rows


def write_map(rows: dict[str, dict]) -> str:
    def line(place: str, r: dict) -> str:
        top = sorted(r["asked"].items(), key=lambda kv: -kv[1])[:8]
        asked = ", ".join(f"{w}{TIMES}{n}" for w, n in top)
        return f"- {place} | {r['what']} | asked as: {asked} | {r['uses']}x, last {r['last']}"
    return "".join(line(p, r) + "\n" for p, r in rows.items())


def fold(rows: dict[str, dict], request: str, places: list[str], day: str, cfg: dict) -> dict[str, dict]:
    """The map with one more piece of work in it. A place's weight halves every half_life_days without use, so new
    places can get in and old ones make room."""
    for p in places:
        r = rows.setdefault(p, {"what": "", "asked": {}, "uses": 0, "last": day})
        r["what"] = re.sub(r"[|\s]+", " ", request)[:70].strip()
        r["uses"] += 1
        r["last"] = day
        for w in words(request):
            r["asked"][w] = r["asked"].get(w, 0) + 1
    today = date.fromisoformat(day)

    def weight(r: dict) -> float:
        return r["uses"] * 0.5 ** ((today - date.fromisoformat(r["last"])).days / cfg["half_life_days"])
    return dict(sorted(rows.items(), key=lambda kv: -weight(kv[1]))[:cfg["cap_lines"]])


# ---- finding places for a request ----------------------------------------------------------------------------------

def history(root: Path, commits: int, *more: str) -> list[tuple[str, str, list[str]]]:
    """(day, subject, files) of the latest commits, newest first."""
    out = subprocess.run(["git", "-c", "core.quotepath=off", "log", f"-n{commits}", "--no-merges", "--name-only",
                          "--date=short", "--format=%x1e%ad%x1f%s%x1f", *more], cwd=root, capture_output=True, text=True,
                         encoding="utf-8", errors="replace").stdout
    found = []
    for c in out.split("\x1e")[1:]:
        day, subject, files = c.split("\x1f", 2)
        found.append((day, subject, [f for f in files.split("\n") if f]))
    return found


def index(root: Path, commits: int) -> list[tuple[set[str], list[str]]]:
    """(words, files) of past commits, newest first. Reading a long history takes seconds, so it is kept in git.json
    and only the commits since are read."""
    kept, f = {}, HERE / "git.json"
    head = subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    if not head:
        return []
    try:
        kept = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        pass
    if kept.get("head") != head or kept.get("limit") != commits:
        since = kept.get("head") if kept.get("limit") == commits else None
        if since and subprocess.run(["git", "merge-base", "--is-ancestor", since, head], cwd=root, capture_output=True).returncode:
            since = None                               # another branch, or history was rewritten: read it afresh
        new = [[sorted(words(subject)), files] for _, subject, files in history(root, commits, *([f"{since}..{head}"] if since else []))]
        new = [c for c in new if len(c[0]) >= 2 and 0 < len(c[1]) <= SWEEP]
        kept = {"head": head, "limit": commits, "commits": (new + (kept["commits"] if since else []))[:commits]}
        half = HERE / f"git-{os.getpid()}.new"
        half.write_text(json.dumps(kept), "utf-8")
        half.replace(f)
    return [(set(ws), files) for ws, files in kept["commits"]]


def rarity(texts: list[set[str]]) -> dict[str, float]:
    """How much a shared word says: a word in every commit says nothing."""
    seen = Counter(w for t in texts for w in t)
    return {w: math.log((1 + len(texts)) / n) for w, n in seen.items()}


def from_map(mine: set[str], rows: dict[str, dict], limit: int) -> list[str]:
    known = {p: set(r["asked"]) | words(r["what"]) for p, r in rows.items()}
    worth = rarity(list(known.values()))
    scored = [(sum(worth[w] for w in mine & ws), rows[p]["uses"], p) for p, ws in known.items() if len(mine & ws) >= 2]
    return [p for _, _, p in sorted(scored, reverse=True)[:limit]]


def from_git(mine: set[str], commits: list[tuple[set[str], list[str]]], limit: int) -> list[str]:
    """Files changed by commits whose subject shares at least two words with the request."""
    worth, score = rarity([ws for ws, _ in commits]), defaultdict(float)
    for ws, files in commits:
        shared = mine & ws
        if len(shared) >= 2 and len(files) <= SWEEP:
            for f in files:
                score[f] += sum(worth[w] for w in shared) ** 2 / math.sqrt(len(ws) * len(files))
    return sorted(score, key=lambda f: -score[f])[:limit]


def offer(request: str, root: Path, cfg: dict) -> str:
    mine = words(request)
    if len(mine) < 2:
        return ""
    m = HERE / "MAP.md"
    rows = {p: r for p, r in read_map(m.read_text("utf-8")).items() if exists(root, p)} if m.exists() else {}
    out = []
    trails = from_map(mine, rows, cfg["offer_trails"])
    if trails:
        out += ["Earlier requests like this one went to:"] + [f"- {p} ({rows[p]['uses']}x)" for p in trails]
    files = [f for f in from_git(mine, index(root, cfg["git_commits"]), 3 * cfg["offer_files"]) if (root / f).is_file()
             and not any(p.split(":")[0] == f for p in trails)][:cfg["offer_files"]]
    if files:      # paths only: a commit's own words are not put in front of the model
        out.append("Commits that sound like this one changed: " + ", ".join(files))
    return "\n".join(out + ["These are hints from the past, so check them against the code."]) if out else ""


# ---- the hooks -----------------------------------------------------------------------------------------------------

def exists(root: Path, place: str) -> bool:
    path, _, name = place.partition(":")
    p = root / path
    return p.is_file() and (not name or name in p.read_text("utf-8", "replace"))


def name_at(text: str, at: int) -> str:
    """The function or class that a position in a file belongs to."""
    for row in reversed(text[:text.find("\n", at) if "\n" in text[at:] else len(text)].splitlines()):
        m = DEFINES.match(row) or C_LIKE.match(row)
        if m and m[1] not in ("if", "for", "while", "switch", "return"):
            return m[1]
    return ""


def config() -> dict:
    f = HERE / "config.json"
    return {**DEFAULTS, **(json.loads(f.read_text("utf-8")) if f.exists() else {})}


def places_in(text: str, root: Path, cwd: str) -> list[tuple[str, str]]:
    """(path, name) of the files a text names, however it writes them: full or relative, / or \\, Class::name or name."""
    text = re.sub(r"\\+", "/", text)
    # one folder can have two names (/var and /private/var on a Mac), so the session's own name for it counts too
    for full in {root.as_posix(), root.resolve().as_posix()} | ({Path(cwd).as_posix()} if cwd and Path(cwd).resolve() == root.resolve() else set()):
        text = re.sub(re.escape(full) + "/", "", text, flags=re.I)
    return [(path, re.split(r"::|\.", name)[-1]) for path, name in PLACE.findall(text.replace("./", ""))]


def note_tool(s: dict, event: dict, root: Path) -> None:
    inp = event.get("tool_input") or {}
    if not inp.get("file_path"):       # a search or a command: the files it named count as looked at
        said = json.dumps([inp, event.get("tool_response", "")], ensure_ascii=False)[:20000]
        s["seen"] += list(dict.fromkeys(p for p, _ in places_in(said.replace("\\n", " "), root, event.get("cwd", ""))))[:20]
        return
    p = Path(inp["file_path"])
    try:
        rel = p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return
    if rel.startswith(".claude/") or rel == "CLAUDE.md":
        return
    s["seen"].append(rel)
    if event.get("tool_name") in ("Edit", "MultiEdit", "Write"):
        text, new = p.read_text("utf-8", "replace") if p.exists() else "", inp.get("new_string")
        at = text.find(new) if new else -1
        name = name_at(text, at) if at >= 0 else ""
        s["edited"].append(f"{rel}:{name}" if name else rel)


def finish(s: dict, answer: str, root: Path, cwd: str, cfg: dict) -> None:
    seen = set(s["seen"])       # a place the answer names counts only if the session looked there
    named = [p + (f":{n}" if n else "") for p, n in places_in(answer, root, cwd) if p in seen]
    places = [p for p in dict.fromkeys(s["edited"] + named) if exists(root, p)]
    if not places or len(words(s["request"])) < 2:
        return
    lock = HERE / "lock"
    for _ in range(20):         # sessions may end at the same moment
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except OSError:
            if lock.exists() and time.time() - lock.stat().st_mtime > 30:
                lock.unlink(missing_ok=True)
            time.sleep(0.1)
    else:
        return
    try:
        m = HERE / "MAP.md"
        rows = {p: r for p, r in read_map(m.read_text("utf-8") if m.exists() else "").items() if exists(root, p)}
        new = HERE / "MAP.new"
        new.write_text(write_map(fold(rows, s["request"], places, date.today().isoformat(), cfg)), "utf-8", newline="\n")
        new.replace(m)
    finally:
        lock.unlink(missing_ok=True)


def main() -> None:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    mode, event, root, cfg = sys.argv[1], json.loads(sys.stdin.read() or "{}"), HERE.parents[1], config()
    HERE.mkdir(parents=True, exist_ok=True)
    session = HERE / f"session-{re.sub(r'[^A-Za-z0-9-]', '', str(event.get('session_id', '')))}.json"
    if mode == "check":
        print(f"trails: ok, {len(index(root, cfg['git_commits']))} commits to search")
    elif mode == "prompt":
        for old in HERE.glob("session-*.json"):
            if time.time() - old.stat().st_mtime > 86400:
                old.unlink(missing_ok=True)
        request = event.get("prompt", "")[:2000]
        session.write_text(json.dumps({"request": request[:300], "seen": [], "edited": []}), "utf-8")
        print(offer(request, root, cfg), end="")
    elif session.exists():
        s = json.loads(session.read_text("utf-8"))
        if mode == "tool":
            note_tool(s, event, root)
            session.write_text(json.dumps(s), "utf-8")
        else:
            session.unlink(missing_ok=True)
            finish(s, event.get("last_assistant_message") or "", root, event.get("cwd", ""), cfg)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:      # a hook must never stop the session: leave a note instead
        HERE.mkdir(parents=True, exist_ok=True)
        (HERE / "error.txt").write_text(repr(e), "utf-8")
