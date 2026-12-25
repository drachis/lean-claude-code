"""Trails: where earlier work on a project went, offered to later requests that sound like it.

Claude Code runs it from hooks, those of the plugin or those `lean.py setup` writes. It does nothing in a project that has no
.claude/trails/ folder, which setup makes. The model is asked for nothing.

    prompt  a request comes in: prints places that similar requests, and similar commits, went to
    tool    a file is read, searched or edited: notes it
    stop    the turn ends: folds what was edited, and what the answer named and had opened, into the map

There are two memories, both in .claude/trails/:
    MAP.md    where sessions went: one line per place, edited in place and capped. Places used often and lately stay;
              the rest fade out
    git.json  an index of what past commits said and changed, read from git once, then kept up to date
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

HERE = Path()       # the project's .claude/trails, which holds the data; this program stays where it was installed
DEFAULTS = {"cap_lines": 40, "half_life_days": 60, "offer_trails": 5, "offer_files": 5}
STOP = set("the a an and or of to in on at for with when what which where how does do is it its this that be make made "
           "change changes changed add added adds fix fixed fixes update updated remove removed answer file files function "
           "not anything into from as by are was were will would should their them they then than also same use uses used "
           "now still too more less want like could please can you new all but has have only about thanks thank good great nice "
           "look looks commit push yes okay sure write tell show explain let lets here there some any just".split())
ENDINGS = ("py|js|jsx|ts|tsx|vue|svelte|gd|tscn|tres|cs|go|rs|java|kt|rb|php|lua|c|cc|cpp|h|hpp|swift|json|toml|yaml|yml|"
           "cfg|ini|html|css|scss|sql|sh|md|txt")
PLACE = re.compile(rf"(?<![/\w])(\w[\w./-]*\.(?:{ENDINGS}))\b(?::((?:[A-Za-z_]\w*(?:::|\.))*[A-Za-z_]\w*))?")
LINE = re.compile(r"^- (\S+) \| (.*?) \| asked as: (.*?) \| (\d+)x, last (\d{4}-\d\d-\d\d)$")
DEFINES = re.compile(r"^\s*(?:(?:export|default|async|static|public|private|protected|internal|override|final|abstract|"
                     r"inline|local|pub(?:\([^)]*\))?)\s+)*(?:def|func|function|fn|fun|class|interface|struct|impl|enum|"
                     r"trait|module)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\b(?!\s*[*&]|\s+\w+\s*(?:[(;=,)\[]|$))")      # not C's struct tile *here; or enum kind of(int a)
C_LIKE = re.compile(r"^[A-Za-z_][\w\s*&:<>,~]*?\b(\w+)\s*\([^;]*$")      # int main(int argc, ...  with no indent
TIMES = "\u00d7"
RARE = 0.02      # a word that at most this share of commits use says enough on its own
CHANGES = re.compile(r"(?:^|_)(?:add|change|create|delete|edit|modify|remove|rename|save|set|update|write)(?:_|$)")    # an MCP tool's name
WAIT = 20               # seconds for others to finish writing; the hook itself may take 30
TASKS = 100             # finished tasks kept for the retro
SWEEP = 12       # a commit that touches more files than this says little about any of them


def words(text: str) -> set[str]:
    """The words that carry meaning, cut to six letters so that upload, uploads and uploading are one word."""
    return {w[:6] for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP}


def path_words(path: str) -> set[str]:
    return words(re.sub(r"([a-z])([A-Z])", r"\1 \2", path))


def own(path: str) -> bool:
    """Files of this setup, not of the project's work."""
    return path.startswith((".claude/", ".game/")) or path in ("CLAUDE.md", ".gitignore")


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

def history(root: Path, *more: str) -> list[tuple[str, list[list[str]]]]:
    """(subject, changes) of commits, oldest first. A change is [A, M or D, file], or [R, old name, new name]."""
    out = subprocess.run(["git", "-c", "core.quotepath=off", "log", "--no-merges", "--name-status", "-M", "--format=%x1e%s%x1f", *more],
                         cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    commits = (c.split("\x1f", 1) for c in out.split("\x1e")[1:])
    return [(s, [[ln[0], *ln.split("\t")[1:]] for ln in rest.split("\n") if "\t" in ln]) for s, rest in commits][::-1]


class Search:
    """Finds files for a request: those that similar commits changed, and those whose path has its words. An inverted
    index, so a request only looks at the commits and files that share a word with it. Plain data, kept as JSON."""

    def __init__(self, kept: dict | None = None):
        kept = kept or {"names": [], "commits": [], "said": {}, "paths": {}}
        self.names: list[str] = kept["names"]               # file number -> its name now, "" once deleted
        self.commits: list[list] = kept["commits"]          # commit number -> [how many words, file numbers]
        self.said: dict[str, list[int]] = kept["said"]      # word -> commits
        self.paths: dict[str, list[int]] = kept["paths"]    # word -> files
        self.number = {name: n for n, name in enumerate(self.names) if name}

    def kept(self) -> dict:
        return {"names": self.names, "commits": self.commits, "said": self.said, "paths": self.paths}

    def _name(self, number: int, name: str) -> None:
        old = self.names[number]
        for w in path_words(old) - path_words(name):
            self.paths[w].remove(number)
        for w in path_words(name) - path_words(old):
            self.paths.setdefault(w, []).append(number)
        self.number.pop(old, None)
        self.names[number] = name
        if name:
            self.number[name] = number

    def learn(self, subject: str, changes: list[list[str]]) -> None:
        touched = []
        for kind, name, *new in changes:
            if name not in self.number and kind != "D":
                self.names.append("")
                self._name(len(self.names) - 1, name)
            number = self.number.get(name)
            if number is not None:
                if kind != "D":
                    touched.append(number)
                if kind in "RD":
                    self._name(number, new[0] if new else "")
        ws = words(subject)
        if ws and 0 < len(changes) <= SWEEP:
            for w in ws:
                self.said.setdefault(w, []).append(len(self.commits))
            self.commits.append([len(ws), touched])

    def ask(self, mine: set[str], limit: int) -> list[str]:
        like, shared, from_commits, from_paths = defaultdict(float), Counter(), defaultdict(float), defaultdict(float)
        rare = {w for w in mine if len(self.said.get(w, ())) <= max(3, RARE * len(self.commits))}
        backing = defaultdict(set)             # file -> the request's words that lead to it
        for w in mine & self.said.keys():
            for c in self.said[w]:
                like[c] += math.log((2 + len(self.commits)) / len(self.said[w]))
                shared[c] += 1 + (w in rare)
                for f in self.commits[c][1]:
                    backing[f].add(w)
        for c, value in like.items():
            size, files = self.commits[c]
            if shared[c] >= 2:                 # one word is enough only if few commits use it
                for f in files:
                    from_commits[f] += (value / math.sqrt(size)) ** 3 / math.sqrt(len(files))
        for w in mine & self.paths.keys():
            for f in self.paths[w]:
                backing[f].add(w)
                from_paths[f] += math.log((2 + len(self.number)) / (1 + len(self.paths[w])))
        for f in from_paths:
            from_paths[f] /= math.sqrt(1 + len(path_words(self.names[f])))
        score = defaultdict(float)
        for scores, weight in ((from_commits, 1.0), (from_paths, 0.5)):
            top = max(scores.values(), default=0) or 1
            for f, v in scores.items():
                score[f] += weight * v / top
        best = sorted((f for f in score if self.names[f] and not own(self.names[f]) and len(backing[f]) >= 2), key=lambda f: -score[f])
        return [self.names[f] for f in best[:limit]]


def search(root: Path) -> Search:
    """The search over the whole history. The first reading of a long one takes a minute or so (setup does it); after
    that only new commits are read."""
    f = HERE / "git.json"
    head = subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip()
    try:
        kept = json.loads(f.read_text("utf-8"))
    except (OSError, ValueError):
        kept = {}
    if not head or kept.get("head") == head:
        return Search(kept.get("search"))
    since = kept.get("head")
    if since and subprocess.run(["git", "merge-base", "--is-ancestor", since, head], cwd=root, capture_output=True).returncode:
        since = None                           # another branch, or history was rewritten: read it afresh
    found = Search(kept["search"] if since else None)
    for subject, changes in history(root, f"{since}..{head}" if since else head):
        found.learn(subject, changes)
    half = HERE / f"git-{os.getpid()}.new"
    half.write_text(json.dumps({"head": head, "search": found.kept()}, separators=(",", ":")), "utf-8")
    half.replace(f)
    return found


def rarity(texts: list[set[str]]) -> dict[str, float]:
    """How much a shared word says: a word in every commit says nothing."""
    seen = Counter(w for t in texts for w in t)
    return {w: math.log((1 + len(texts)) / n) for w, n in seen.items()}


def from_map(mine: set[str], rows: dict[str, dict], limit: int) -> list[str]:
    known = {p: set(r["asked"]) | words(r["what"]) for p, r in rows.items()}
    worth = rarity(list(known.values()))
    scored = [(sum(worth[w] for w in mine & ws), rows[p]["uses"], p) for p, ws in known.items() if len(mine & ws) >= 2]
    return [p for _, _, p in sorted(scored, reverse=True)[:limit]]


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
    files = [f for f in search(root).ask(mine, 3 * cfg["offer_files"]) if (root / f).is_file()
             and not any(p.split(":")[0] == f for p in trails)][:cfg["offer_files"]]
    if files:      # paths only: a commit's own words are not put in front of the model
        out.append("Similar past commits and file names point to: " + ", ".join(files))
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


def begin(root: Path) -> None:
    """Makes the folder that turns trails on, with its settings. What it remembers is kept out of git from the start."""
    folder = root / ".claude" / "trails"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ".gitignore").write_text("# The map holds words from your requests, so only the settings go in git.\n*\n"
                                       "!.gitignore\n!config.json\n", "utf-8", newline="\n")
    if not (folder / "config.json").exists():
        commits = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=root, capture_output=True, text=True).stdout
        (folder / "config.json").write_text(json.dumps({**DEFAULTS, "cap_lines": 200 if int(commits or 0) > 1000 else 40}, indent=2) + "\n",
                                            "utf-8", newline="\n")


def config() -> dict:
    f = HERE / "config.json"
    return {**DEFAULTS, **(json.loads(f.read_text("utf-8")) if f.exists() else {})}


def places_in(text: str, root: Path, cwd: str) -> list[tuple[str, str]]:
    """(path, name) of the files a text names, however it writes them: full or relative, / or \\, Class::name or name."""
    text = re.sub(r"\\+", "/", text).replace("res://", "")
    # one folder can have two names (/var and /private/var on a Mac), so the session's own name for it counts too
    for full in {root.as_posix(), root.resolve().as_posix()} | ({Path(cwd).as_posix()} if cwd and Path(cwd).resolve() == root.resolve() else set()):
        text = re.sub(re.escape(full) + "/", "", text, flags=re.I)
    return [(path, re.split(r"::|\.", name)[-1]) for path, name in PLACE.findall(text.replace("./", ""))]


def note_tool(s: dict, event: dict, root: Path) -> None:
    inp = event.get("tool_input") or {}
    if (tool := event.get("tool_name", "")).startswith("mcp__") and CHANGES.search(tool.rsplit("__", 1)[-1]):
        s["edited"] += [p for p, _ in places_in(json.dumps(inp, ensure_ascii=False), root, event.get("cwd", "")) if not own(p)][:20]
    if not inp.get("file_path"):       # a search or a command: the files it named count as looked at
        said = json.dumps([inp, event.get("tool_response", "")], ensure_ascii=False)[:20000]
        s["seen"] += list(dict.fromkeys(p for p, _ in places_in(said.replace("\\n", " "), root, event.get("cwd", ""))))[:20]
        return
    p = Path(inp["file_path"])
    try:
        rel = p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return
    if own(rel):
        return
    s["seen"].append(rel)
    if event.get("tool_name") in ("Edit", "MultiEdit", "Write"):
        text, new = p.read_text("utf-8", "replace") if p.exists() else "", inp.get("new_string")
        at = text.find(new) if new else -1
        name = name_at(text, at) if at >= 0 else ""
        s["edited"].append(f"{rel}:{name}" if name else rel)


def finish(s: dict, answer: str, root: Path, cwd: str, cfg: dict) -> None:
    seen = set(s["seen"])       # a place the answer names counts only if the session looked there
    named = [p + (f":{n}" if n else "") for p, n in places_in(answer, root, cwd) if p in seen and not own(p)]
    places = [p for p in dict.fromkeys(s["edited"] + named) if exists(root, p)]
    if not places or len(words(s["request"])) < 2:
        return
    lock = HERE / "lock"
    end = time.time() + WAIT
    while True:                 # sessions may end at the same moment, on a busy machine
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
            break
        except OSError:
            try:                # left behind by one that was cut off
                if time.time() - lock.stat().st_mtime > WAIT / 2:
                    lock.unlink(missing_ok=True)
            except OSError:
                pass
            if time.time() > end:
                return
            time.sleep(0.05)
    try:
        m = HERE / "MAP.md"
        rows = {p: r for p, r in read_map(m.read_text("utf-8") if m.exists() else "").items() if exists(root, p)}
        new = HERE / "MAP.new"
        new.write_text(write_map(fold(rows, s["request"], places, date.today().isoformat(), cfg)), "utf-8", newline="\n")
        new.replace(m)
        if (root / ".game").is_dir():           # for game.py --retro: the last tasks, what was asked and where it ended up
            t = HERE / "tasks.json"
            kept = json.loads(t.read_text("utf-8")) if t.exists() else []
            t.write_text(json.dumps((kept + [{"request": s["request"], "places": places}])[-TASKS:], ensure_ascii=False, indent=1), "utf-8")
    finally:
        for _ in range(100):    # Windows refuses while another is looking at it, which is over in a moment
            try:
                lock.unlink(missing_ok=True)
                break
            except PermissionError:
                time.sleep(0.02)


def main() -> None:
    global HERE
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    mode, event = sys.argv[1], json.loads(sys.stdin.read() or "{}")
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"])
    if not (root / ".claude/trails").is_dir():     # the folder and not a file in it: a branch without the settings keeps the memory
        return
    HERE = root / ".claude" / "trails"
    if not (HERE / ".gitignore").exists():
        begin(root)
    cfg = config()
    session = HERE / f"session-{re.sub(r'[^A-Za-z0-9-]', '', str(event.get('session_id', '')))}.json"
    if mode == "check":
        print(f"trails: ok, {len(search(root).commits)} commits to search")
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
        if HERE != Path():
            (HERE / "error.txt").write_text(repr(e), "utf-8")
