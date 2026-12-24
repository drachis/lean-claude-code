"""The project's own parts, over MCP: what is where, how it connects, and edits that run the tests that cover them.

    uv run lean.py run --parts                   start Claude Code with it
    uv run parts.py PROJECT "what to ask"        ask from the command line

Three tools:
    about   a part of the project by name, or a task in plain words: where it is, what it uses, what uses it, its tests
    look    many places of the source in one call, or a search
    change  many edits in one call, all or none, and then the tests that cover the files changed

It works beside an engine's own MCP server, not in place of it. That one runs and inspects the editor; this one says how the
project fits together. Scenes are described by the names engine tools take: the scene's path, node paths, types and scripts.

If the project has a .game/ folder, the game's own things and actions are tools too: see game.py.

Everything is read from the files as they are now, so there is no map to keep up to date. It knows functions, classes and
constants in common languages, the values in JSON, INI, TOML and Godot files, and Godot's signals and scenes. The links are
found by matching names in the text, not by running or compiling the code, so they are a good guide and not a proof.
"""

from __future__ import annotations

import base64
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import game
import lean
import play
import trails

CONTENT = {".json", ".ruleset", ".tscn", ".tres", ".cfg", ".ini", ".toml", ".godot", ".dialogue"}
READ = lean.CODE | CONTENT
VERSION = 2             # of the kept index: raise it when what is kept changes
BIG = 1_000_000         # characters; larger files are left out
SHOWN = 6               # files in the answer to a task
WORD = re.compile(r"[A-Za-z_]\w{2,}")
REACHED = re.compile(r"(?<=[.\"'>:])[A-Za-z_]\w{2,}|\b[A-Za-z_]\w{2,}(?=\s*[(.])")     # x.name, "name", name( and name.
KIN = {s: k for k, group in enumerate(((".js", ".jsx", ".ts", ".tsx"), (".c", ".cc", ".cpp", ".h", ".hpp"),
                                       (".java", ".kt"), (".gd", ".tscn", ".tres", ".godot", ".dialogue"))) for s in group}
SCENES = (".tscn", ".godot")
CONSTANT = re.compile(r"^(?:@export\S*\s+|export\s+|static\s+|pub\s+)*(?:(?:const|var|let)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*(?::[^=]*)?=(?!=))")
NAMED = re.compile(r"^\s*(?:#define|signal|class_name|type|typedef)\s+([A-Za-z_]\w*)")
NOT_NAMES = {"if", "for", "while", "switch", "return", "else", "do", "case", "sizeof", "defined"}


class Refused(Exception):
    """Told to the session as an error it can act on."""


class File:
    def __init__(self, path: str, text: str):
        self.path, self.lines = path, text.splitlines()
        self.code = Path(path).suffix in lean.CODE
        self.words, self.reached = Counter(WORD.findall(text)), set(REACHED.findall(text))
        self.kin = KIN.get(Path(path).suffix, Path(path).suffix)
        self.names: list[tuple[str, int]] = []              # what it defines, and on which line
        self.values: list[tuple[str, str, int]] = []        # in content: name, value, line
        if self.code:
            for n, row in enumerate(self.lines, 1):
                m = trails.DEFINES.match(row) or NAMED.match(row) or trails.C_LIKE.match(row) or CONSTANT.match(row)
                name = m and next(filter(None, m.groups()), "")
                if not m and n < len(self.lines) and self.lines[n].startswith("(") and re.fullmatch(r"[A-Za-z_]\w*\s*", row):
                    name = row.strip()                      # older C: the name on a line of its own, then ( and what it takes
                if name and name not in NOT_NAMES:
                    self.names.append((name, n))
        elif path.endswith(".dialogue"):                    # what is said in a game made with Godot: ~ begins a part others can go to
            self.names = [(m[1], n) for n, row in enumerate(self.lines, 1) if (m := re.match(r"~\s*(\w+)", row))]
        elif path.endswith(".json"):
            self.values = json_values(text)
        else:
            self.values = section_values(self.lines)

    def end(self, i: int) -> int:
        """The last line of the i-th thing it defines: up to the next one that is not further in."""
        def indent(n: int) -> int:
            return len(self.lines[n - 1]) - len(self.lines[n - 1].lstrip())
        start = self.names[i][1]
        return next((n - 1 for _, n in self.names[i + 1:] if indent(n) <= indent(start)), len(self.lines))

    def inside(self, line: int) -> str:
        return next((name for name, n in reversed(self.names) if n <= line), "")


def json_values(text: str) -> list[tuple[str, str, int]]:
    """(dotted name, value, line) of the plain values. Things in a list are numbered from 0."""
    out, stack, key, line, prev = [], [], "", 1, ""
    for m in re.finditer(r'"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s{}\[\],:"]+|\n', text):
        t = m[0]
        if t == "\n":
            line += 1
            continue
        if t in "{[":
            stack.append([key, 0 if t == "[" else None])
            key = ""
        elif t in "}]":
            key = stack.pop()[0] if stack else ""
        elif t == ",":
            if stack and stack[-1][1] is not None:
                stack[-1][1] += 1
        elif t != ":":
            if stack and stack[-1][1] is None and prev != ":":
                key = t.strip('"')
            else:
                at = [str(p) for k, i in stack for p in (k, i) if p not in ("", None)]
                out.append((".".join(at + ([key] if stack and stack[-1][1] is None else [])), t, line))
        prev = t
    return out


def section_values(lines: list[str]) -> list[tuple[str, str, int]]:
    out, section = [], ""
    for n, row in enumerate(lines, 1):
        if m := re.match(r"\[+([^\]]*)", row):
            named = re.search(r'\bname="([^"]*)"', m[1])
            section = named[1] if named else m[1].split(" ")[0]
        elif m := re.match(r"\s*([\w./-]+)\s*=\s*(.+)", row):
            out.append((f"{section}.{m[1]}".lstrip("."), m[2], n))
    return out


def stamps(root: Path) -> dict[str, tuple[int, int]]:
    """Every file to read -> when it changed and its size. Only files git knows or would add, so nothing it ignores is shown."""
    listed = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-co", "--exclude-standard"], cwd=root,
                            capture_output=True, text=True, encoding="utf-8")
    if listed.returncode:
        raise OSError(f"git cannot list the files of {root.name}, and only files that git knows or would add are read: is it a git project? ({listed.stderr.strip()[:200]})")
    now = {}
    for path in listed.stdout.splitlines():
        if os.path.splitext(path)[1] in READ and not trails.own(path):
            try:
                s = os.stat(root / path)
            except OSError:
                continue
            if s.st_size < BIG:
                now[path] = (s.st_mtime_ns, s.st_size)
    return now


def parts_of(at: tuple[Path, str]) -> tuple[str, list[tuple[str, float, list[tuple[str, int, bool]]]]]:
    """What the index keeps of one file: for each function, constant and value its label, length and words."""
    root, path = at
    if lean.is_test(path):
        return path, []
    f = File(path, (root / path).read_text("utf-8", "replace"))
    things = [(f"{name}:{line}", name, "\n".join(f.lines[max(0, line - 4):min(f.end(i), line + 150)]))
              for i, (name, line) in enumerate(f.names)]
    things += [(f"{name} = {value[:60]} (line {line})", name.replace("_", " "), value) for name, value, line in f.values]
    out = []
    for label, name, text in things:
        body, named = Counter(filter(None, map(stem, split(text)))), trails.path_words(name)
        out.append((label, 1 + sum(body.values()) / 120, [(w, body[w], w in named) for w in body.keys() | named]))
    return path, out


@lru_cache(None)
def stem(word: str) -> str:
    return next(iter(trails.words(word)), "")


class Index:
    """Every function, constant and value with the words in it, in SQLite, so a question reads only what it needs and a
    changed file is the only one read again. Kept in the project's .claude/trails/ if that is there, else in memory."""

    def __init__(self, root: Path, keep: bool = True):
        self.root, folder = root, root / ".claude" / "trails"
        self.db = sqlite3.connect(folder / "parts.db" if keep and folder.is_dir() else ":memory:", timeout=20)
        self.db.execute("pragma cache_size = -200000")
        if self.db.execute("pragma user_version").fetchone()[0] != VERSION:
            self.db.executescript(f"""drop table if exists files; drop table if exists parts; drop table if exists has;
                create table files (path text primary key, changed int, size int);
                create table parts (id integer primary key, path text, label text, length real);
                create table has (word text, part int, times int, named int);
                create index by_word on has (word); create index by_part on has (part); create index by_path on parts (path);
                pragma user_version = {VERSION};""")

    def update(self, now: dict[str, tuple[int, int]]) -> None:
        had = {path: (changed, size) for path, changed, size in self.db.execute("select * from files")}
        stale = [path for path in had if had[path] != now.get(path)]
        fresh = [path for path in now if had.get(path) != now[path]]
        if not stale and not fresh:
            return
        with self.db:
            for path in stale:
                self.db.execute("delete from has where part in (select id from parts where path = ?)", (path,))
                self.db.execute("delete from parts where path = ?", (path,))
                self.db.execute("delete from files where path = ?", (path,))
            work = [(self.root, path) for path in fresh]
            if len(fresh) > 200:            # much to read, such as the first time: on several cores
                with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
                    self.add(pool.map(parts_of, work, chunksize=16), now)
            else:
                self.add(map(parts_of, work), now)

    def add(self, read, now: dict[str, tuple[int, int]]) -> None:
        part = self.db.execute("select coalesce(max(id), 0) from parts").fetchone()[0]
        for path, things in read:
            self.db.execute("insert or replace into files values (?, ?, ?)", (path, *now[path]))
            for label, length, found in things:
                part += 1
                self.db.execute("insert into parts values (?, ?, ?, ?)", (part, path, label, length))
                self.db.executemany("insert into has values (?, ?, ?, ?)", [(w, part, times, named) for w, times, named in found])

    def matches(self, ask: str) -> list[tuple[str, list[tuple[float, str]], set[str]]]:
        """The files whose parts share the rarest words with the task, best first: (path, parts by score, words shared)."""
        total = self.db.execute("select count(*) from parts").fetchone()[0]
        score, where, shared = defaultdict(float), {}, defaultdict(set)
        for w in sorted(trails.path_words(ask)):
            rows = self.db.execute("select part, times, named, path, label, length from has join parts on id = part where word = ?", (w,)).fetchall()
            value = math.log(1 + total / (1 + len(rows)))
            for part, times, named, path, label, length in rows:
                score[part] += value * (times / (times + length) + named + 0.5 * (w in trails.path_words(path)))
                where[part] = (path, label)
                shared[path].add(w)
        parts = defaultdict(list)
        for part, s in score.items():
            parts[where[part][0]].append((s, where[part][1]))
        found = [(path, sorted(ps, reverse=True), shared[path]) for path, ps in parts.items()]
        return sorted(found, key=lambda r: (-sum(s / 2 ** i for i, (s, _) in enumerate(r[1][:4])), r[0]))

    def brief(self, ask: str) -> str:
        """A few lines to go with a request, for a hook: nothing unless at least two of its words lead somewhere."""
        best = [r for r in self.matches(ask) if len(r[2]) >= 2][:4]
        return "\n".join(["Parts of the project whose words match this request (check them against the code):"]
                         + [f"- {path}: " + ", ".join(label for _, label in parts[:4]) for path, parts, _ in best]) if best else ""


class Project:
    def __init__(self, root: Path):
        self.root, self.files, self.seen = root.resolve(), {}, {}
        self.index = Index(self.root)

    def refresh(self) -> Project:
        """Read what changed since last time."""
        now, changed = stamps(self.root), False
        for path in self.seen.keys() - now.keys():
            del self.files[path]
            changed = True
        for path, stamp in now.items():
            if self.seen.get(path) != stamp:
                self.files[path] = File(path, (self.root / path).read_text("utf-8", "replace"))
                changed = True
        self.seen = now
        if changed:
            self.index.update(now)
            self.link()
        return self

    def link(self) -> None:
        self.where, self.having = defaultdict(list), defaultdict(set)       # name -> places; word -> files with it
        for f in self.files.values():
            for name, line in f.names:
                self.where[name].append((f.path, line))
            for w in f.words:
                self.having[w].add(f.path)
        for names in (Counter(Path(p).name for p in self.files),):
            self.by_name = {Path(p).name: p for p in self.files if names[Path(p).name] == 1}

    # ---- how things connect

    def means(self, name: str, there: File, here: File) -> bool:
        """Whether this name in `here` can be taken for the one defined in `there`. An ordinary word has to be used as a
        name (called, or reached with a dot), and code in one language does not call into another."""
        return (len(name) > 3 and there.kin == here.kin and len({p for p, _ in self.where[name]}) <= 2
                and here.path not in {p for p, _ in self.where[name]}
                and (name in here.reached or re.search(r"[a-z\d]_?[A-Z]|[A-Za-z]_[A-Za-z]", name) is not None))

    def uses(self, f: File) -> dict[str, set[str]]:
        """Other files this one uses -> by which names."""
        out = defaultdict(set)
        for w in f.words:
            for p, _ in self.where.get(w, ()):
                if self.means(w, self.files[p], f):
                    out[p].add(w)
        for m in re.findall(r"[\w./-]+\.\w{1,6}\b", "\n".join(f.lines)):
            p = m.removeprefix("//") if m.removeprefix("//") in self.files else self.by_name.get(m.rsplit("/", 1)[-1])
            if p and p != f.path:
                out[p]                          # named by its path
        return out

    def used_by(self, f: File) -> dict[str, set[str]]:
        out = defaultdict(set)
        for name, _ in f.names:
            if len(name) > 3:
                for p in self.having[name]:
                    if self.means(name, f, self.files[p]):
                        out[p].add(name)
        base = Path(f.path).name
        for p in self.having.get(Path(f.path).stem, set()) - {f.path}:
            if any(base in row for row in self.files[p].lines) and self.by_name.get(base) == f.path:
                out[p]
        return out

    def tests(self, path: str) -> list[str]:
        """The tests that name this file, or something only it defines."""
        f, stem = self.files[path], Path(path).stem
        found = {p for p in self.used_by(f) if lean.is_test(p)} if f.code else set()
        for p, g in self.files.items():
            if lean.is_test(p) and p != path and (len(stem) > 3 and stem in g.words or path in "\n".join(g.lines)):
                found.add(p)
        return sorted(found, key=lambda p: (stem not in p, p))

    # ---- the answers

    def about(self, ask: str) -> str:
        ask = ask.strip()
        at = ask.strip("/")
        if not at or at == ".":
            return self.overview("")
        if at in self.files:
            return self.file_page(self.files[at])
        if any(p.startswith(at + "/") for p in self.files):
            return self.overview(at + "/")
        if at in self.by_name:
            return self.file_page(self.files[self.by_name[at]])
        if at in self.where:
            return self.name_page(at)
        return self.task_page(ask)

    def overview(self, folder: str) -> str:
        inside = [f for p, f in self.files.items() if p.startswith(folder)]
        groups, single = defaultdict(list), []
        for f in inside:
            first, _, more = f.path[len(folder):].partition("/")
            (groups[first].append(f) if more else single.append(f))
        out = [f"{len(inside)} code and content files in {folder or 'the project'}. Ask about a folder, a file, a name, or your task."]
        for g, fs in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:25]:
            top = sorted(fs, key=lambda f: -len(f.names))[:4]
            out.append(f"- {folder}{g}/ ({len(fs)}): " + ", ".join(Path(f.path).name for f in top))
        for f in sorted(single, key=lambda f: -len(f.names))[:25]:
            out.append(f"- {f.path} ({len(f.lines)} lines): " + ", ".join([n for n, _ in f.names][:6] or [n for n, _, _ in f.values][:4]))
        return "\n".join(out)

    @staticmethod
    def linked(label: str, links: dict[str, set[str]], most: int = 8) -> list[str]:
        rows = sorted(((p, n) for p, n in links.items() if not lean.is_test(p)), key=lambda x: -len(x[1]))
        out = [f"{label} {p}" + (f" ({', '.join(sorted(n)[:4])})" if n else "") for p, n in rows[:most]]
        return out + ([f"{label} {len(rows) - most} more files"] if len(rows) > most else [])

    def file_page(self, f: File) -> str:
        out = [f"{f.path}, {len(f.lines)} lines"]
        if f.names:
            out.append("defines " + ", ".join(f"{n}:{line}" for n, line in f.names[:80])
                       + (f" and {len(f.names) - 80} more" if len(f.names) > 80 else ""))
        if f.path.endswith(SCENES[0]):
            out += self.scene(f)
        elif f.values:
            out += [f"{n} = {v[:80]}  (line {line})" for n, v, line in f.values[:40]]
            if len(f.values) > 40:
                out.append(f"and {len(f.values) - 40} more values: look with find= to search them")
        out += self.linked("uses", self.uses(f))
        out += self.linked("used by" if f.code else "read by", self.used_by(f))
        tests = self.tests(f.path)
        if tests:
            out.append("tests: " + ", ".join(tests[:lean.MANY]))
        return "\n".join(out)

    @staticmethod
    def scene(f: File) -> list[str]:
        """A Godot scene as an engine tool would name it: node paths with their type, script or scene, and its signals."""
        text = "\n".join(f.lines)
        made = {m[2]: m[1] for m in re.finditer(r'\[ext_resource[^\]]*?path="(?:res://)?([^"]+)"[^\]]*? id="([^"]+)"', text)}
        nodes, signals = [], []
        for block in re.split(r"\n(?=\[)", text):
            head = block.split("\n", 1)[0]
            got = dict(re.findall(r'(\w+)=(?:ExtResource\()?"([^"]*)"', head))
            if head.startswith("[node "):
                up = got.get("parent")
                path = got["name"] if up in (None, ".") else f"{up}/{got['name']}"
                script = re.search(r'^script = ExtResource\("([^"]+)"\)', block, re.M)
                extra = [got.get("type", ""), made.get(got.get("instance", ""), ""), made.get(script[1], "") if script else ""]
                nodes.append(("root " if up is None else "node ") + path + ": " + ", ".join(filter(None, extra)))
            elif head.startswith("[connection "):
                signals.append(f"signal {got['signal']} from {got['from']} to {got['to']}, method {got['method']}")
        return [f"res://{f.path}", *nodes[:60], *([f"and {len(nodes) - 60} more nodes"] if len(nodes) > 60 else []), *signals]

    def name_page(self, name: str) -> str:
        out = []
        for path, line in self.where[name][:5]:
            f = self.files[path]
            i = next(i for i, x in enumerate(f.names) if x == (name, line))
            out.append(self.show(path, line, min(f.end(i), line + 40)))
        defined = {(p, n) for p, n in self.where[name]}
        seen = [(p, n, row.strip()[:110]) for p in sorted(self.having[name]) for n, row in enumerate(self.files[p].lines, 1)
                if (p, n) not in defined and re.search(rf"\b{name}\b", row)]
        for p, n, row in seen[:25]:
            inside = self.files[p].inside(n)
            out.append(f"{p}:{n}" + (f" in {inside}" if inside else "") + f": {row}")
        if len(seen) > 25:
            out.append(f"and {len(seen) - 25} more places")
        return "\n".join(out)

    def task_page(self, ask: str) -> str:
        best = self.index.matches(ask)
        if not best:
            return f"Nothing in the project matches {ask!r}. Try the code's own word for it, or about(\"\") for the folders."
        out = []
        for path, parts, _ in best[:SHOWN]:
            out.append(f"{path}: " + ", ".join(label for _, label in parts[:5]))
            tests = self.tests(path)
            if tests:
                out.append("  tests: " + ", ".join(tests[:3]) + (f" and {len(tests) - 3} more" if len(tests) > 3 else ""))
        for path, _, _ in best[:2]:
            f = self.files[path]
            out += ["  " + row for row in ([path] + self.linked("uses", self.uses(f), 3) + self.linked("used by", self.used_by(f), 3)) if row != path]
        return "\n".join(out)

    # ---- reading and changing

    def file(self, path: str) -> File:
        path = path.strip().replace("\\", "/").removeprefix("./")
        if path not in self.files:
            raise Refused(f"{path!r} is not a file of this project that this tool reads (code and content that git does not ignore)")
        return self.files[path]

    def show(self, path: str, first: int, last: int) -> str:
        rows = self.files[path].lines
        return f"{path}:{first}\n" + "\n".join(f"{n}\t{rows[n - 1]}" for n in range(first, min(last, len(rows)) + 1))

    def look(self, places: list[str], find: str) -> str:
        out = []
        for place in places:
            m = re.fullmatch(r"(.+?)(?::(\d+)(?:-(\d+))?)?", place.strip())
            f = self.file(m[1])
            first = max(1, int(m[2] or 1))
            out.append(self.show(f.path, first, min(int(m[3] or (first + 40 if m[2] else 200)), first + 299)))
            if not m[2] and len(f.lines) > 200:
                out.append(f"({len(f.lines) - 200} more lines)")
        if find:
            try:
                rx = re.compile(find, re.I)
            except re.error as e:
                raise Refused(f"find is not a regular expression: {e}") from e
            hits = [(f, n, row) for f in self.files.values() for n, row in enumerate(f.lines, 1) if rx.search(row)]
            out += [f"{f.path}:{n}" + (f" in {f.inside(n)}" if f.inside(n) else "") + f": {row.strip()[:140]}" for f, n, row in hits[:50]]
            out.append(f"{len(hits)} lines match" + (", the first 50 are shown" if len(hits) > 50 else ""))
        return "\n".join(out) or "Give places to read, or find to search."

    def change(self, edits: list[dict]) -> str:
        texts: dict[str, str] = {}
        ends: dict[str, str] = {}
        done = []
        if not edits:
            raise Refused("edits is a list of {file, old, new}")
        for i, e in enumerate(edits, 1):
            if not isinstance(e, dict) or not all(isinstance(e.get(k), str) for k in ("file", "old", "new")):
                raise Refused(f"edit {i} needs file, old and new; nothing was changed")
            path = e["file"].replace("\\", "/").removeprefix("./")
            if path not in texts:
                raw = (self.root / self.file(path).path).read_bytes().decode("utf-8")
                ends[path] = "\r\n" if "\r\n" in raw else "\n"
                texts[path] = raw.replace("\r\n", "\n")
            old, new = e["old"].replace("\r\n", "\n"), e["new"].replace("\r\n", "\n")
            count = texts[path].count(old) if old else 0
            if count != 1:
                raise Refused(f"edit {i}: old is in {path} {count} times, not once; nothing was changed")
            done.append(f"{path}:{texts[path][:texts[path].index(old)].count(chr(10)) + 1}")
            texts[path] = texts[path].replace(old, new)
        tests = sorted({t for p in texts for t in self.tests(p)} | {p for p in texts if lean.is_test(p)})
        for path, text in texts.items():
            (self.root / path).write_bytes(text.replace("\n", ends[path]).encode("utf-8"))
        return "changed " + ", ".join(done) + "\n" + self.run_tests(tests)

    def run_tests(self, tests: list[str]) -> str:
        notes = self.root / "CLAUDE.md"
        m = re.search(r"^Run only the test files that cover what you changed: `(.+?)`", notes.read_text("utf-8"), re.M) if notes.exists() else None
        if not m:
            return "No test command is set (lean.py setup writes it), so no tests were run."
        if not tests:
            return "No test names these files, so none were run."
        if len(tests) > lean.MANY:
            return f"{len(tests)} test files cover this, too many to run here."
        command = m[1].replace("{tests}", " ".join(f'"{t}"' if " " in t else t for t in tests))
        try:
            r = subprocess.run(command, shell=True, cwd=self.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=600, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return f"The tests did not finish in 10 minutes: {command}"
        said = [row[:300] for row in (r.stdout + r.stderr).splitlines() if row.strip()]
        return f"{command}\n{'tests passed' if r.returncode == 0 else 'tests FAILED'}\n" + "\n".join(said[-(5 if r.returncode == 0 else 40):])


def split(text: str) -> list[str]:
    return re.findall(r"[A-Za-z]{3,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", text))


# ---- MCP: one JSON message a line, on stdin and stdout ---------------------------------------------------------------

def tool(name: str, says: str, needs: list[str], /, **args: dict) -> dict:
    return {"name": name, "description": says, "inputSchema": {"type": "object", "properties": args, "required": needs},
            "annotations": {"readOnlyHint": name not in ("change", "play"), "openWorldHint": False}}


TOOLS = [
    tool("about", "Start here. A folder, file or name of this project, or your task in a sentence: where it is, what it uses, "
         "what uses it, its tests.", ["ask"], ask={"type": "string"}),
    tool("look", "Read many places in one call, such as [\"src/a.py:40-90\", \"src/b.py\"], or search all files with find, a "
         "regular expression.", [], places={"type": "array", "items": {"type": "string"}}, find={"type": "string"}),
    tool("change", "Make every edit of a change in one call, all or none, then run the tests that cover those files and report. "
         "Each old must be in its file exactly once.", ["edits"],
         edits={"type": "array", "items": {"type": "object", "properties": {k: {"type": "string"} for k in ("file", "old", "new")},
                                           "required": ["file", "old", "new"]}}),
]


def tools(project: Project) -> list[dict]:
    """The project tools, and the game's own if it declares any."""
    if not game.exists(project.root):
        return TOOLS + [tool("things", f"What this game is made of, as its players know it. {game.NAME}/ says nothing yet: call this once you have "
                             "written something there.", [], kind={"type": "string"}, name={"type": "string"})]
    return TOOLS + game.Game(project).tools()


PLAY = tool("play", "Play this Godot game for a moment and see it: press things, take pictures, get the game's controls and the engine's errors. The window stays out "
            "of the person's way, and their saves are not touched; progress is kept from one run to the next. steps has one on each line, "
            "each after its time in seconds: 1 look (the texts and buttons on the screen, and where), 1.5 click 300 200, 1.8 rightclick 300 200, 2 move 300 200, "
            "2.5 key Escape, 3 key Right 1.5 (held that long), 5 shot (a picture, at most 6). Several runs may go at once, each with a "
            "save of its own; start_from makes that save a copy of another, to branch off from where it got to.", ["steps"], steps={"type": "string"},
            fresh={"type": "boolean", "description": "start without saved progress"}, seconds={"type": "number", "description": "stop it after this long, 60 if not given, 300 at most"},
            save={"type": "string", "description": "a name, main if not given"}, start_from={"type": "string"},
            scene={"type": "string", "description": "start in this .tscn instead of at the title screen, such as the level a task is about"})


def played(project: Project, args: dict) -> list[dict]:
    report, pictures = play.play(project.root, str(args.get("steps", "")), bool(args.get("fresh")), int(min(300, args.get("seconds") or 60)),
                                  str(args.get("save") or "main"), str(args.get("start_from") or ""),
                                  str(args.get("scene") or ""))
    return [{"type": "text", "text": report}] + [{"type": "image", "data": base64.b64encode(p).decode(), "mimeType": "image/jpeg"} for p in pictures]


def of_the_game(project: Project, name: str, args: dict) -> str:
    g = game.Game(project)
    if name == "things":
        return g.things(str(args.get("kind") or ""), str(args.get("name") or ""))
    if name == "set":
        text, files = g.set(str(args.get("kind", "")), str(args.get("name", "")), args.get("values") or {})
        return text + "\n" + project.run_tests(sorted({t for f in files for t in project.tests(f)}))
    if name in g.actions:
        return g.act(name, args)
    raise Refused(f"no tool {name!r}")


def call(project: Project, name: str, args: dict) -> dict:
    try:
        project.refresh()
        if name == "about":
            ask = str(args.get("ask", ""))
            text = project.about(ask)
            if game.exists(project.root):
                g = game.Game(project)
                heard, solved = g.heard(ask), g.solved(ask)
                # a moment says where it lives, so the code that merely shares its words would only be noise
                text = f"{heard}\nFor other code, ask about a file, function or constant by name." if heard.partition(":")[0] in g.moments \
                    else "\n".join(filter(None, [heard, text]))
                text = "\n".join(filter(None, [text, solved]))
        elif name == "look":
            text = project.look(args.get("places") or [], args.get("find") or "")
        elif name == "change":
            text = project.change(args.get("edits") or [])
        elif name == "things" and not game.exists(project.root):
            raise Refused(f"{game.NAME}/ says nothing yet: the explore skill has a session play the game and write it")
        elif game.exists(project.root):
            text = of_the_game(project, name, args)
        else:
            raise Refused(f"no tool {name!r}")
        return {"content": [{"type": "text", "text": text}]}
    except Exception as e:      # the server has to outlive one bad call
        return refusal(e)


def refusal(e: Exception) -> dict:
    said = str(e) if isinstance(e, (Refused, game.Mistake, play.CannotPlay)) else f"{type(e).__name__}: {e}"
    return {"content": [{"type": "text", "text": said}], "isError": True}


def serve(project: Project) -> None:
    one = threading.Lock()

    def say(answer: dict) -> None:
        with one:
            print(json.dumps(answer), flush=True)

    def play_beside(id_, args: dict) -> None:
        try:
            result = {"content": played(project, args)}
        except Exception as e:
            result = refusal(e)
        say({"jsonrpc": "2.0", "id": id_, "result": result})

    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for row in sys.stdin:
        try:
            m = json.loads(row)
        except ValueError:
            continue
        if "id" not in m or "method" not in m:
            continue
        ask, params = m["method"], m.get("params") or {}
        answer = {"jsonrpc": "2.0", "id": m["id"]}
        if ask == "initialize":
            answer["result"] = {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}, "prompts": {}},
                                "serverInfo": {"name": "project", "version": "1"},
                                "instructions": "This project's own parts, and the game's own things and actions if it declares them "
                                "(things() lists them; use those before editing files by hand). Begin a task with about(ask=the task): it names the "
                                "functions and values to go to, how they connect and their tests. Then look() reads several places at "
                                "once, and change() makes all the edits and runs the right tests, which saves many single steps."}
        elif ask == "prompts/list":
            answer["result"] = {"prompts": [] if os.environ.get("CLAUDE_PLUGIN_ROOT") else [{      # the plugin has it as a skill
                "name": "explore", "description": "Play the game as a new player would, and write down what players go through in .game/"}]}
        elif ask == "prompts/get" and params.get("name") == "explore":
            answer["result"] = {"messages": [{"role": "user", "content": {"type": "text", "text": game.explore()}}]}
        elif ask == "tools/list":
            answer["result"] = {"tools": tools(project) + ([PLAY] if (project.root / "project.godot").exists() else [])}
        elif ask == "tools/call" and params.get("name") == "play" and (project.root / "project.godot").exists():
            # it takes as long as the playing does, and several agents of a session share this server
            threading.Thread(target=play_beside, args=(m["id"], params.get("arguments") or {})).start()
            continue
        elif ask == "tools/call":
            answer["result"] = call(project, params.get("name", ""), params.get("arguments") or {})
        elif ask == "ping":
            answer["result"] = {}
        else:
            answer["error"] = {"code": -32601, "message": f"no method {ask}"}
        say(answer)


if __name__ == "__main__":
    if sys.argv[1:] == ["--brief"]:                     # a UserPromptSubmit hook: what it prints goes with the request
        sys.stdin.reconfigure(encoding="utf-8")
        sys.stdout.reconfigure(encoding="utf-8")
        event = json.load(sys.stdin)
        root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"]).resolve()
        for keep in (True, False):                      # a damaged or locked index: do without it this once
            try:
                index = Index(root, keep)
                index.update(stamps(root))
                print(index.brief(event["prompt"]))
                break
            except sqlite3.OperationalError:            # in use by another session
                continue
            except sqlite3.DatabaseError:               # not a database any more: made anew by the next request
                index = None
                try:
                    (root / ".claude" / "trails" / "parts.db").unlink(missing_ok=True)
                except OSError:
                    pass
    elif len(sys.argv) > 1:
        sys.stdout.reconfigure(encoding="utf-8")
        print(call(Project(Path(sys.argv[1])), "about", {"ask": " ".join(sys.argv[2:])})["content"][0]["text"])
    else:
        serve(Project(Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
