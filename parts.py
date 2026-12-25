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

Everything is read from the files as they are now, so there is no map to keep up to date. What a file defines and names is kept
in SQLite, and only files that changed are read again: in memory for a small project, in .claude/lean/ for a large one, a
folder that tells git to ignore it, or in .claude/trails/ if that is there. It knows functions, classes and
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
from collections.abc import Iterator, Mapping
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import game
import lean
import play
import trails

CONTENT = {".json", ".ruleset", ".tscn", ".tres", ".cfg", ".ini", ".toml", ".godot", ".dialogue"}
READ = lean.CODE | CONTENT
VERSION = 7             # of the kept index: raise it when what is kept changes
LONG = 1000             # characters of a line that are read for the index; a longer one is data, such as a map's tiles
LARGE = 300             # files; the index of a project with more is kept on disk
BIG = 1_000_000         # characters; larger files are left out
MANY = 6                # names in one question
AHEAD = re.compile(r"\s*(class|struct|enum|union)\b[^{(]*;\s*$")     # class Node; only says that there is one
CALLERS = re.compile(r"\b(callers?|call sites?|usages?|signature|rename[sd]?|(who|what|which|where|everything|everywhere|all|every)\b.{0,40}\b(calls?|called|uses?|used)"
                     r"|(argument|parameter)s? (of|to|for)|(extra|more|new|another|add\w*) (\w+ )?(argument|parameter)s?)\b", re.I)
QUOTED = 4              # of which this many with lines of theirs
SHOWN = 8               # files in the answer to a task
WORD = re.compile(r"[A-Za-z_]\w{2,}")
REACHED = re.compile(r"(?<=[.\"'>:])[A-Za-z_]\w{2,}|\b[A-Za-z_]\w{2,}(?=\s*[(.])")     # x.name, "name", name( and name.
KIN = {s: k for k, group in enumerate(((".js", ".jsx", ".ts", ".tsx"), (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".inc", ".inl", ".m", ".mm"),
                                       (".java", ".kt"), (".gd", ".tscn", ".tres", ".godot", ".dialogue"))) for s in group}
HEADERS = (".h", ".hh", ".hpp")
SCENES = (".tscn", ".godot")
CONSTANT = re.compile(r"^(?:@export\S*\s+|export\s+|static\s+|pub\s+)*(?:(?:const|var|let)\s+([A-Za-z_]\w*)|([A-Za-z_]\w*)\s*(?::[^=]*)?=(?!=))")
NAMED = re.compile(r"^\s*(?:#define|signal|class_name|type|typedef)\s+([A-Za-z_]\w*)")
MENTIONED = re.compile(r"[\w./-]+\.\w{1,8}\b")                         # a file named by its path or its name
OTHERS = re.compile(r"(?:^|/)(?:third[-_]?party|vendor|node_modules)/", re.I)     # code of others, kept in the project: seldom what a task is about
TELLING = re.compile(r"[a-z\d]_?[A-Z]|[A-Za-z]_[A-Za-z]")             # no ordinary word: camelCase or snake_case
NOT_NAMES = {"if", "for", "while", "switch", "return", "else", "do", "case", "sizeof", "defined"}


class Refused(Exception):
    """Told to the session as an error it can act on."""


def kin(path: str) -> int | str:
    """Files of one kin can call into each other."""
    suffix = os.path.splitext(path)[1]
    return KIN.get(suffix, suffix)


class File:
    def __init__(self, path: str, text: str):
        self.path, self.lines = path, text.splitlines()
        self.code = Path(path).suffix in lean.CODE
        self.names: list[tuple[str, int]] = []              # what it defines, and on which line
        self.values: list[tuple[str, str, int]] = []        # in content: name, value, line
        if self.code:
            for n, row in enumerate(self.lines, 1):
                m = not AHEAD.match(row) and trails.DEFINES.match(row) or NAMED.match(row) or trails.C_LIKE.match(row) or CONSTANT.match(row)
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


def parts_of(at: tuple[Path, str]) -> tuple:
    """What the index keeps of one file: its path and length; for each function, constant and value of what is no test its
    label, length and words; the names it defines; the words in it, and whether each is used as a name; the files it mentions."""
    root, path = at
    text = "\n".join(row[:LONG] for row in (root / path).read_text("utf-8", "replace").splitlines())
    f, out = File(path, text), []
    if not lean.is_test(path):
        things = [(f"{name}:{line}", name, "\n".join(f.lines[max(0, line - 4):min(f.end(i), line + 150)]))
                  for i, (name, line) in enumerate(f.names)]
        things += [(f"{name} = {value[:60]} (line {line})", name.replace("_", " "), value) for name, value, line in f.values]
        for label, name, body_text in things:
            body, named = Counter(filter(None, map(stem, split(body_text)))), trails.path_words(name)
            out.append((label, 1 + sum(body.values()) / 120, [(w, body[w], w in named) for w in body.keys() | named]))
    reached = set(REACHED.findall(text))
    return path, len(f.lines), out, f.names, [(w, w in reached) for w in set(WORD.findall(text)) if len(w) > 3], set(MENTIONED.findall(text))


@lru_cache(None)
def stem(word: str) -> str:
    return next(iter(trails.words(word)), "")


class Index:
    """What every file defines, uses and mentions, and the words of its functions, constants and values, in SQLite, so that a
    question reads only what it needs and a changed file is the only one read again."""
    TABLES = """
        create table files (id integer primary key, path text unique, changed int, size int, lines int);
        create table parts (id integer primary key, path text, label text, length real);
        create table has (word text, part int, times int, named int);
        create table defs (name text, file int, line int);
        create table uses (word text, file int, reached int);
        create table says (base text, said text, file int);
        create table commits (id integer primary key, words int);
        create table told (word text, commit_id int);
        create table touched (commit_id int, path text);
        create table head (sha text);"""
    BY = {"by_word": "has (word)", "by_part": "has (part)", "by_path": "parts (path)", "def_name": "defs (name)", "def_file": "defs (file)",
          "use_word": "uses (word)", "use_file": "uses (file)", "say_base": "says (base)", "say_file": "says (file)",
          "tell_word": "told (word)", "touch_commit": "touched (commit_id)", "touch_path": "touched (path)"}

    def __init__(self, root: Path, keep: bool = True, large: bool = False):
        self.root, self.lengths = root, {}
        at = self.place(root, large) if keep else None
        self.db = sqlite3.connect(at or ":memory:", timeout=60)
        if at and self.db.execute("pragma user_version").fetchone()[0] not in (0, VERSION):       # of an older version: a new file is much
            self.db.close()                                                                       # quicker than clearing a large one
            try:
                at.unlink()
            except OSError:                                 # another session has it open
                pass
            self.db = sqlite3.connect(at, timeout=60)
        self.db.execute("pragma cache_size = -200000")
        self.db.execute("pragma synchronous = off")         # it can always be made again
        if self.db.execute("pragma user_version").fetchone()[0] != VERSION:
            old = [name for name, in self.db.execute("select name from sqlite_master where type = 'table' and name not like 'sqlite%'")]
            self.db.executescript("begin immediate;" + "".join(f"drop table {name};" for name in old) + self.TABLES + self.made()
                                  + f"pragma user_version = {VERSION}; commit;")

    @classmethod
    def made(cls) -> str:
        return "".join(f"create index {name} on {what};" for name, what in cls.BY.items())

    @staticmethod
    def place(root: Path, large: bool) -> Path | None:
        """The file it is kept in, if it is kept."""
        folder = root / ".claude" / "trails"
        if folder.is_dir():
            return folder / "parts.db"
        if large:
            folder = root / ".claude" / "lean"
            try:
                folder.mkdir(parents=True, exist_ok=True)
                if not (folder / ".gitignore").exists():
                    (folder / ".gitignore").write_text("# made again when it is needed: safe to delete\n*\n", "utf-8")
                return folder / "parts.db"
            except OSError:
                pass
        return None

    @classmethod
    def open(cls, root: Path, now: dict[str, tuple[int, int]]) -> Index:
        """The index, up to date. One that is damaged is made anew, and one that stays locked is done without this once."""
        large = len(now) > LARGE
        for keep in (True, True, False):
            try:
                index = cls(root, keep, large)
                index.update(now)
                index.learn()
                return index
            except sqlite3.OperationalError:            # in use by another session
                continue
            except sqlite3.DatabaseError:               # not a database any more
                index = None
                try:
                    cls.place(root, large).unlink(missing_ok=True)
                except OSError:
                    pass
        raise Refused("the index of the project's parts cannot be made")

    def update(self, now: dict[str, tuple[int, int]]) -> None:
        had = {path: (changed, size) for path, changed, size in self.db.execute("select path, changed, size from files")}
        if had == now:
            return
        self.lengths = {}
        with self.db:
            self.db.execute("begin immediate")          # another session may be at the same: then this one finds it done
            had = {path: (n, (changed, size)) for n, path, changed, size in self.db.execute("select id, path, changed, size from files")}
            stale = [(path, n) for path, (n, stamp) in had.items() if stamp != now.get(path)]
            fresh = [path for path in now if path not in had or had[path][1] != now[path]]
            for path, n in stale:
                self.db.execute("delete from has where part in (select id from parts where path = ?)", (path,))
                self.db.execute("delete from parts where path = ?", (path,))
                for table in ("defs", "uses", "says"):
                    self.db.execute(f"delete from {table} where file = ?", (n,))
                self.db.execute("delete from files where id = ?", (n,))
            work = [(self.root, path) for path in fresh]
            if len(fresh) > 200:            # much to read, such as the first time: on several cores, and sorted at the end
                for name in self.BY if not had else ():
                    self.db.execute(f"drop index {name}")
                with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
                    self.add(pool.map(parts_of, work, chunksize=16), now)
                for name, what in self.BY.items() if not had else ():
                    self.db.execute(f"create index {name} on {what}")
            else:
                self.add(map(parts_of, work), now)

    def add(self, read, now: dict[str, tuple[int, int]]) -> None:
        part = self.db.execute("select coalesce(max(id), 0) from parts").fetchone()[0]
        many = self.db.executemany
        for path, lines, things, names, words, said in read:
            n = self.db.execute("insert into files (path, changed, size, lines) values (?, ?, ?, ?)", (path, *now[path], lines)).lastrowid
            for label, length, found in things:
                part += 1
                self.db.execute("insert into parts values (?, ?, ?, ?)", (part, path, label, length))
                many("insert into has values (?, ?, ?, ?)", [(w, part, times, named) for w, times, named in found])
            many("insert into defs values (?, ?, ?)", [(name, n, line) for name, line in names])
            many("insert into uses values (?, ?, ?)", [(w, n, reached) for w, reached in words])
            many("insert into says values (?, ?, ?)", [(x.rsplit("/", 1)[-1], x.removeprefix("//"), n) for x in said])

    def learn(self) -> None:
        """Which files the commits changed since last time, and the words of what they say. A file goes by its name now."""
        head = subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=self.root, capture_output=True, text=True).stdout.strip()
        since = (self.db.execute("select sha from head").fetchone() or ("",))[0]
        if not head or head == since:
            return
        if since and subprocess.run(["git", "merge-base", "--is-ancestor", since, head], cwd=self.root, capture_output=True).returncode:
            since = ""                                  # another branch, or history was rewritten: read it afresh
        here = subprocess.run(["git", "rev-parse", "--show-prefix"], cwd=self.root, capture_output=True, text=True, encoding="utf-8").stdout.strip()
        commits = trails.history(self.root, f"{since}..{head}" if since else head)
        with self.db:
            if not since:
                for table in ("commits", "told", "touched"):
                    self.db.execute(f"delete from {table}")
            first = self.db.execute("select coalesce(max(id), 0) from commits").fetchone()[0] + 1
            now, at, rows = {}, defaultdict(set), []    # name -> the number of a file; its number -> commits; (number of words, words)
            for n, (subject, changes) in enumerate(commits, first):
                said = trails.words(subject)
                for kind, name, *new in changes:
                    if kind == "R":
                        self.db.execute("update touched set path = ? where path = ?", (new[0].removeprefix(here), name.removeprefix(here))) if since else None
                        now[new[0]] = now.pop(name, len(now) + n * 10000)
                    if kind == "D":
                        now.pop(name, None)
                    elif said and len(changes) <= trails.SWEEP:
                        last = new[0] if new else name
                        at[now.setdefault(last, len(now) + n * 10000)].add(n)
                rows.append((n, said))
            self.db.executemany("insert into commits values (?, ?)", [(n, len(said)) for n, said in rows])
            self.db.executemany("insert into told values (?, ?)", [(w, n) for n, said in rows for w in said])
            self.db.executemany("insert into touched values (?, ?)", [(n, name.removeprefix(here)) for name, number in now.items() for n in at.get(number, ())])
            self.db.execute("delete from head")
            self.db.execute("insert into head values (?)", (head,))

    # what is asked of it

    def defined(self, name: str) -> list[tuple[str, int]]:
        return self.db.execute("select path, line from defs join files on id = file where name = ? order by 1, 2", (name,)).fetchall()

    def using(self, word: str) -> list[tuple[str, int]]:
        """The files with this word, and whether each uses it as a name."""
        return self.db.execute("select path, reached from uses join files on id = file where word = ? order by 1", (word,)).fetchall()

    def used_in(self, path: str) -> list[tuple[str, int, str]]:
        """The names in this file that some file defines: name, whether it is used as one, the file that defines it."""
        return self.db.execute("select distinct word, reached, d.path from files f join uses u on u.file = f.id join defs on name = word "
                               "join files d on d.id = defs.file where f.path = ?", (path,)).fetchall()

    def mentions(self, base: str) -> list[tuple[str, str]]:
        """Where a file of this name is mentioned: in which file, and as what."""
        return self.db.execute("select path, said from says join files on id = file where base = ? order by 1", (base,)).fetchall()

    def mentioned_in(self, path: str) -> list[str]:
        return [said for said, in self.db.execute("select said from says join files on id = file where path = ?", (path,))]

    def sizes(self) -> dict[str, tuple[int, int]]:
        """Each file -> its lines and how many names it defines."""
        many = dict(self.db.execute("select file, count(*) from defs group by file"))
        return {path: (lines, many.get(n, 0)) for n, path, lines in self.db.execute("select id, path, lines from files")}

    def changed_by(self, words: set[str]) -> dict[str, float]:
        """The files that commits with these words changed: the more of the rarer words, and the fewer files, the more it counts."""
        total, like, shared = self.db.execute("select count(*) from commits").fetchone()[0], defaultdict(float), Counter()
        for w in sorted(words):
            told = self.db.execute("select commit_id, words from told join commits on id = commit_id where word = ?", (w,)).fetchall()
            for commit, size in told:
                like[commit] += math.log((2 + total) / len(told)) / math.sqrt(size)
                shared[commit] += 1
        out = defaultdict(float)
        for commit in sorted((c for c in like if shared[c] >= 2), key=lambda c: (-like[c], c))[:400]:
            files = [path for path, in self.db.execute("select path from touched where commit_id = ?", (commit,))]
            for path in files:
                out[path] += like[commit] ** 3 / math.sqrt(len(files))
        return out

    def matches(self, ask: str) -> list[tuple[str, list[tuple[float, str]], set[str]]]:
        """The files a task is about, best first: (path, its parts by score, the words shared with the task).

        Four things are weighed, as found by asking for the files that 1,000 later commits of Godot, Freeciv and Threadbare changed:
        the words of the file's best parts, those of the whole file (BM25), how much of the task one part covers, and past commits like it."""
        words = trails.path_words(ask)
        halves = self.halves(ask) - words
        if not self.lengths:
            self.lengths = dict(self.db.execute("select path, sum(length) from parts group by path"))
        total, usual = self.db.execute("select count(*) from parts").fetchone()[0], sum(self.lengths.values()) / (len(self.lengths) or 1)
        score, where, holds, times_in, worth = defaultdict(float), {}, defaultdict(set), defaultdict(Counter), {}
        for w in sorted(words | halves):
            rows = self.db.execute("select part, times, named, path, label, length from has join parts on id = part where word = ?", (w,)).fetchall()
            value, worth[w] = math.log(1 + total / (1 + len(rows))), math.log(1 + len(self.lengths) / (1 + len({r[3] for r in rows})))
            if w in halves:
                value, worth[w] = value / 2, worth[w] / 2
            for part, times, named, path, label, length in rows:
                score[part] += value * (times / (times + length) + named + 0.5 * (w in trails.path_words(path)))
                where[part] = (path, label)
                holds[part].add(w)
                times_in[path][w] += times + named
        parts, best, all_worth = defaultdict(list), defaultdict(float), sum(worth.values()) or 1
        for part, s in score.items():
            path, label = where[part]
            parts[path].append((s, label))
            best[path] = max(best[path], sum(worth[w] for w in holds[part]) / all_worth)
        for ps in parts.values():
            ps.sort(key=lambda x: (-x[0], x[1]))
        of_parts = {path: sum(s / 2 ** i for i, (s, _) in enumerate(ps[:4])) for path, ps in parts.items()}
        whole = {path: sum(worth[w] * t * 2.2 / (t + 1.2 * (0.25 + 0.75 * self.lengths[path] / usual)) for w, t in found.items())
                 for path, found in times_in.items()}
        past = {path: v for path, v in self.changed_by(trails.words(ask)).items() if path in parts or path in self.known()}
        ranks = defaultdict(float)
        for weight, by in ((1, of_parts), (1, whole), (0.5, past)):
            top = max(by.values(), default=0) or 1
            for path, v in by.items():
                ranks[path] += weight * v / top
        for path in ranks:
            ranks[path] += best[path] + sum(worth.get(w, 0) for w in trails.path_words(path) & (words | halves)) / all_worth
            ranks[path] *= (0.3 if OTHERS.search(path) else 1) * (0.5 if lean.is_test(path) else 1)
        return [(path, parts.get(path, []), set(times_in.get(path, ()))) for path in sorted(ranks, key=lambda path: (-ranks[path], path))]

    def halves(self, ask: str) -> set[str]:
        """The two words a longer one is made of, if the project has both: a signpost may be a sign there."""
        out = set()
        for w in {w for w in re.findall(r"[a-z]{7,}", ask.lower()) if w not in trails.STOP}:
            for at in range(4, len(w) - 2):
                pair = {w[:at][:6], w[at:][:6]}
                if len(pair) == 2 and all(self.db.execute("select 1 from has where word = ?", (x,)).fetchone() for x in pair):
                    out |= pair - set(trails.STOP)
                    break
        return out

    def worth(self, words: set[str]) -> dict[str, float]:
        """How much each word says: one that many functions hold says little."""
        total = self.db.execute("select count(*) from parts").fetchone()[0]
        return {w: math.log(1 + total / (1 + self.db.execute("select count(*) from has where word = ?", (w,)).fetchone()[0])) for w in words}

    def known(self) -> set[str]:
        if not getattr(self, "paths", None) or not self.lengths:
            self.paths = {path for path, in self.db.execute("select path from files")}
        return self.paths

    def brief(self, ask: str) -> str:
        """A few lines to go with a request, for a hook: nothing unless at least two of its words lead somewhere."""
        best = [r for r in self.matches(ask) if len(r[2]) >= 2][:4]
        return "\n".join(["Parts of the project whose words match this request (check them against the code):"]
                         + [f"- {path}: " + ", ".join(label for _, label in parts[:4]) for path, parts, _ in best]) if best else ""


class Files(Mapping):
    """The project's files by path, each read when it is first asked for."""

    def __init__(self, root: Path):
        self.root, self.now, self.read = root, {}, {}

    def update(self, now: dict[str, tuple[int, int]]) -> None:
        self.read = {path: f for path, f in self.read.items() if self.now.get(path) == now.get(path)}
        self.now = now

    def text(self, path: str) -> str:
        return (self.root / path).read_text("utf-8", "replace")

    def __getitem__(self, path: str) -> File:
        if path not in self.now:
            raise KeyError(path)
        if path not in self.read:
            self.read[path] = File(path, self.text(path))
        return self.read[path]

    def __contains__(self, path: object) -> bool:
        return path in self.now

    def __iter__(self) -> Iterator[str]:
        return iter(self.now)

    def __len__(self) -> int:
        return len(self.now)


class Project:
    def __init__(self, root: Path):
        self.root, self.index = root.resolve(), None
        self.files = Files(self.root)

    def refresh(self) -> Project:
        """Read what changed since last time."""
        now = stamps(self.root)
        if self.index is None:
            self.index = Index.open(self.root, now)
        elif now != self.files.now:
            self.index.update(now)
            self.index.learn()
        else:
            return self
        self.files.update(now)
        self.owned, self.users = {}, {}         # kept until a file changes: name -> what `owners` says; path -> what `used_by` says
        names = Counter(Path(p).name for p in now)
        self.by_name = {Path(p).name: p for p in now if names[Path(p).name] == 1}
        return self

    # ---- how things connect

    def owners(self, name: str) -> tuple[set[str], bool]:
        """The files that define a name, none if it is too short or defined in more than two, and whether it is no ordinary word."""
        if name not in self.owned:
            places = {p for p, _ in self.index.defined(name)} if len(name) > 3 else set()
            self.owned[name] = places if len(places) <= 2 else set(), TELLING.search(name) is not None
        return self.owned[name]

    def means(self, name: str, there: str, here: str, reached: int) -> bool:
        """Whether this name in `here` can be taken for the one defined in `there`. An ordinary word has to be used as a
        name (called, or reached with a dot), and code in one language does not call into another."""
        owners, telling = self.owners(name)
        return bool(owners) and here not in owners and kin(there) == kin(here) and bool(telling or reached)

    def uses(self, f: File) -> dict[str, set[str]]:
        """Other files this one uses -> by which names."""
        out = defaultdict(set)
        for name, reached, p in self.index.used_in(f.path):
            if self.means(name, p, f.path, reached):
                out[p].add(name)
        for said in self.index.mentioned_in(f.path):
            p = said if said in self.files else self.by_name.get(said.rsplit("/", 1)[-1])
            if p and p != f.path:
                out[p]                          # named by its path
        return out

    def used_by(self, f: File) -> dict[str, set[str]]:
        if f.path in self.users:
            return self.users[f.path]
        out = self.users[f.path] = defaultdict(set)
        for name in {name for name, _ in f.names}:
            if self.owners(name)[0]:
                for p, reached in self.index.using(name):
                    if self.means(name, f.path, p, reached):
                        out[p].add(name)
        base = Path(f.path).name
        for p, said in self.index.mentions(base):
            if p != f.path and (said == f.path or said not in self.files and self.by_name.get(base) == f.path):
                out[p]
        return out

    def tests(self, path: str) -> list[str]:
        """The tests that name this file, or something only it defines."""
        f, stem = self.files[path], Path(path).stem
        found = set(self.used_by(f)) if f.code else set()
        found |= {p for p, _ in self.index.using(stem)} | {p for p, said in self.index.mentions(Path(path).name) if said.endswith(path)}
        return sorted((p for p in found if lean.is_test(p) and p != path), key=lambda p: (stem not in p, p))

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
        names = [n for n in re.split(r"[\s,;]+", at.replace("()", "")) if n]
        if all(re.fullmatch(r"[A-Za-z_][\w.:]*", n) and self.places(n) for n in names[:MANY]):         # step, or Tween::step, or several
            return "\n".join(self.name_page(n, len(names) == 1) for n in names[:MANY])
        # a sentence that holds a name of the code is about that: Tween::step, tween.step, step() or set_step
        said = dict.fromkeys(m[1] for m in re.finditer(r"([A-Za-z_]\w*(?:(?:::|\.)[A-Za-z_]\w*)*)(\(\))?", ask)
                             if m[2] or "::" in m[1] or TELLING.search(re.split(r"::|\.", m[1])[-1]))
        names = [n for n in said if n not in self.files and n not in self.by_name and 0 < len(self.places(n)) <= MANY][:MANY]
        rest = trails.path_words(ask) - {w for n in names for w in trails.path_words(n)}
        if names and (len(rest) <= 1 or CALLERS.search(ask)):
            return "\n".join(self.name_page(n, len(names) == 1) for n in names)
        # a report or a wish that only mentions a name is about what it says; the name gets a line
        return "\n".join([self.task_page(ask)] + [self.name_line(n) for n in names])

    def name_line(self, name: str) -> str:
        at = [f"{p}:{n}" for p, n in self.places(name)[:3]]
        return f"{name} is defined at {', '.join(at)}; about(\"{name}\") gives everything that calls it."

    def places(self, name: str) -> list[tuple[str, int]]:
        """Where a name is defined. Of Tween::step or tween.step, the ones in a class or file called so, if there are any."""
        owner, _, last = name.replace("::", ".").rpartition(".")
        found = self.index.defined(last)
        if owner and found:
            whose, plain = owner.rpartition(".")[2], lean.plain(owner.rpartition(".")[2])
            found = ([(p, n) for p, n in found if re.search(rf"\b{whose}\s*(::|\.)\s*{last}\b", self.files[p].lines[n - 1])]
                     or [(p, n) for p, n in found if lean.plain(Path(p).stem) == plain] or found)
        return found

    def overview(self, folder: str) -> str:
        inside = {p: size for p, size in self.index.sizes().items() if p.startswith(folder)}       # (lines, names defined)
        groups, single = defaultdict(list), []
        for p in sorted(inside, key=lambda p: (-inside[p][1], p)):
            first, _, more = p[len(folder):].partition("/")
            (groups[first] if more else single).append(p)
        out = [f"{len(inside)} code and content files in {folder or 'the project'}. Ask about a folder, a file, a name, or your task."]
        for g, ps in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:25]:
            out.append(f"- {folder}{g}/ ({len(ps)}): " + ", ".join(Path(p).name for p in ps[:4]))
        for f in (self.files[p] for p in single[:25]):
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

    def name_page(self, name: str, whole: bool = True) -> str:
        """Where it is defined, with its text if that is one place, what it calls and what uses it, to follow a chain from one to the next."""
        places, last = self.places(name), re.split(r"::|\.", name)[-1]
        out = []
        for path, line in places[:5]:
            f = self.files[path]
            i = f.names.index((last, line))
            end = f.end(i)
            out.append(self.show(path, line, min(end, line + 40)) if whole and len(places) == 1 else f"{path}:{line}-{end}: {f.lines[line - 1].strip()[:140]}")
            calls = {}
            for m in re.finditer(r"([A-Za-z_]\w{3,})\s*\(", "\n".join(f.lines[line:end])):
                other = self.index.defined(m[1]) if m[1] not in calls and m[1] != last and not m[1].isupper() else ()
                if other and len({p for p, _ in other}) <= 2 and kin(other[0][0]) == kin(path):
                    code = [at for at in other if Path(at[0]).suffix not in HEADERS] or other       # not the header that names it too
                    calls[m[1]] = m[1] + (" {}:{}".format(*code[0]) if len(code) == 1 else f" ({len(code)} places)")
            if calls:
                out.append("  calls " + "; ".join(list(calls.values())[:12]) + (f"; and {len(calls) - 12} more" if len(calls) > 12 else ""))
        if len(places) > 5:
            out.append(f"and defined in {len(places) - 5} more places: " + ", ".join(sorted({p for p, _ in places[5:]})[:6]))
        defined, word = set(self.index.defined(last)), re.compile(rf"\b{last}\b")
        near, owner = {kin(p) for p, _ in places}, re.split(r"::|\.", name)[-2:-1]
        about = {p for p, _ in self.index.using(owner[0])} | {p for p, _ in places} if owner else set()        # for Tween::step, the files that speak of a Tween
        seen = [(p, n, row.strip()[:110]) for p in self.having(last) for n, row in enumerate(self.files.text(p).splitlines(), 1)
                if (p, n) not in defined and word.search(row)]
        seen.sort(key=lambda x: (kin(x[0]) not in near, bool(owner) and x[0] not in about, re.search(rf"\b{last}\s*\(", x[2]) is None, x[2].startswith(("//", "#", "--", "*")), lean.is_test(x[0])))
        rest = self.missed(last)
        if len(seen) <= 25:
            for p, n, row in seen:
                inside = self.files[p].inside(n)
                out.append(f"{p}:{n}" + (f" in {inside}" if inside else "") + f": {row}")
            return "\n".join(out + rest)
        files = defaultdict(list)               # many: a line for each file, with the function and line of each place
        for p, n, _ in seen:
            files[p].append(n)
        out.append(f"{len(seen)} places in {len(files)} files name it:")
        for p, lines in list(files.items())[:60]:
            within = defaultdict(list)
            for n in lines[:40]:
                within[self.files[p].inside(n)].append(str(n))
            out.append(f"{p}: " + "; ".join(f"{name} {','.join(ns)}".strip() for name, ns in within.items()) + (f"; and {len(lines) - 40} more" if len(lines) > 40 else ""))
        if len(files) > 60:
            out.append(f"and {len(files) - 60} more files")
        return "\n".join(out + rest)

    def missed(self, name: str) -> list[str]:
        """What a plain search finds and the index does not read, so that a list of callers is never less than a search would give."""
        try:
            found = subprocess.run(["git", "-c", "core.quotepath=off", "grep", "-IlwF", "--untracked", "-e", name], cwd=self.root, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=20)
        except subprocess.TimeoutExpired:
            found = None
        if not found or found.returncode > 1:
            return ["(not checked against a search of all files)"]
        more = sorted(p for p in found.stdout.splitlines() if p not in self.files)
        return [f"A search of all files in git finds no other file with {name} in it."] if not more else [
            f"{name} is also in files that are not read as code: " + ", ".join(more[:12]) + (f" and {len(more) - 12} more" if len(more) > 12 else "")]

    def having(self, name: str) -> list[str]:
        """The files with this name in them. A short one is not kept in the index."""
        return [p for p, _ in self.index.using(name)] if len(name) > 3 else sorted(self.files)

    def task_page(self, ask: str) -> str:
        """The files a task is about, and of the first few the lines that say so, so that the next step is to read the right place."""
        best = self.index.matches(ask)
        if not best:
            return f"Nothing in the project matches {ask!r}. Try the code's own word for it, or about(\"\") for the folders."
        out, words = [], trails.path_words(ask)
        worth = self.index.worth(words)
        rows, stems = [], {}
        for path, parts, _ in best:                     # a header and its source are one row, at the place of the better one
            stem, ending = path.rsplit(".", 1) if "." in path else (path, "")
            if ending in ("h", "hpp", "c", "cpp", "cc", "mm"):
                if stem in stems:
                    stems[stem].append((path, parts))
                    continue
                stems[stem] = []
            if len(rows) < SHOWN:
                rows.append((path, parts, stems.get(stem, []) if ending in ("h", "hpp", "c", "cpp", "cc", "mm") else []))
        for at, (path, parts, other) in enumerate(rows):
            if other and path.endswith((".h", ".hpp")):             # what it does is in the source
                (path, parts), other = other[0], [(path, parts), *other[1:]]
            labels = [label for _, label in parts[:5]]
            also = f" (and {', '.join(Path(p).name for p, _ in other[:2])})" if other else ""
            out.append(f"{path}{also}: " + (", ".join(labels) or "changed by commits that say the same"))
            if at < QUOTED:
                out += self.quotes(path, labels[:3], words, worth, 6 if at == 0 else 4)
                tests = self.tests(path)
                if tests:
                    out.append("  tests: " + ", ".join(tests[:3]) + (f" and {len(tests) - 3} more" if len(tests) > 3 else ""))
        return "\n".join(out)

    def quotes(self, path: str, labels: list[str], words: set[str], worth: dict[str, float], most: int) -> list[str]:
        """The lines of these functions that hold the most of a task, with the function each is in."""
        f, spans = self.files[path], []
        for label in labels:
            name, _, line = label.rpartition(":")
            if line.isdigit() and (name, int(line)) in f.names:
                spans.append((name, int(line), f.end(f.names.index((name, int(line))))))
        rows = []
        for name, first, last in spans:
            for n in range(first + 1, min(last, first + 400) + 1):
                found = trails.path_words(f.lines[n - 1][:LONG]) & words
                if found:
                    rows.append((sum(worth[w] for w in found), n, name))
        chosen, told, left = [], Counter(), {n: (name, trails.path_words(f.lines[n - 1][:LONG]) & words) for _, n, name in rows}
        while left and len(chosen) < most:              # each next line for what the ones before it have not said yet
            n = max(left, key=lambda n: (sum(worth[w] / 3 ** told[w] for w in left[n][1]), -n))
            name, found = left.pop(n)
            if chosen and sum(worth[w] / 3 ** told[w] for w in found) < 0.25 * sum(worth[w] for w in found):
                break
            chosen.append((n, name, f.lines[n - 1].strip()))
            told.update(found)
        return [f"  {n} in {name}: {text[:150]}" for n, name, text in sorted(chosen)]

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
            # most files have no hit, which one search of the whole text tells, but not if it looks around itself, past the line's end
            whole = None if re.search(r"\(\?|\\[AZ]", find) else re.compile(find, re.I | re.M)
            texts = ((p, self.files.text(p)) for p in self.files)
            hits = [(p, n, row) for p, text in texts if not whole or whole.search(text) for n, row in enumerate(text.splitlines(), 1) if rx.search(row)]
            for p, n, row in hits[:50]:
                inside = self.files[p].inside(n)
                out.append(f"{p}:{n}" + (f" in {inside}" if inside else "") + f": {row.strip()[:140]}")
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
            "annotations": {"readOnlyHint": name not in ("change", "play"), "openWorldHint": False},
            **({"_meta": {"anthropic/alwaysLoad": True}} if name == "about" else {})}       # else Claude Code hides it behind a search, and sessions start with grep


TOOLS = [
    tool("about", "Start here, before searching. Takes your task in a sentence, or a file, folder or name of this project: where it is, what "
         "it uses, what uses it, its tests. Of a function, such as wipe_unit or Tween::step (several at once if you like), it gives every "
         "place that calls it with the function that place is in, and what it calls itself, in one answer. A search does not tell you that, so "
         "ask this for who calls something, what a change would touch, or how one thing leads to another.", ["ask"], ask={"type": "string"}),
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
        print(Index.open(root, stamps(root)).brief(event["prompt"]))
    elif len(sys.argv) > 1:
        sys.stdout.reconfigure(encoding="utf-8")
        print(call(Project(Path(sys.argv[1])), "about", {"ask": " ".join(sys.argv[2:])})["content"][0]["text"])
    else:
        serve(Project(Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())))
