"""The game as software with an MCP of its own, in the words of the people who play it: what they go through, what the game
is made of and what it can do. The code is where a thing lives, not what it is.

This belongs to the game, so it lives in the game's repo, in .game/, one small file for each thing so that people adding things
on different branches do not meet in one file. This program does not: it is installed beside the game.

    .game/moments/door_opens.toml               something the player goes through
        says = "The door slides open and the way on lights up"
        also = ["exit", "way out"]              optional: other words people use for it
        reach = "hold right for 3 seconds from the start"        optional: how a player, or the engine's tools, gets there
        where = ["core/door.gd:open_door", "core/room.tscn"]     what makes it happen: files, or functions in them
        values = ["timing:fade.*"]              optional: the things that tune it, as kind:name, * for any

    .game/things/enemy.toml                     a kind of thing
        says = "Something that chases the player"
        files = "data/enemies.json"             where they are, a pattern such as levels/*.json, or code with its constants
        each = "entry"                          what is one of them: a "file", an "entry" of the file, or a single "value"
        under = "enemies"                       optional: only what is inside this part of the file; * steps into a list, as in
                                                galaxies.*.levels

    .game/actions/play_level.toml               something the game or its tools can do; it becomes a tool of that name
        says = "Start the game at a level"
        run = ["$GODOT", "--path", ".", "--", "--level", "{level}"]      a program and its arguments; no shell. $NAME: a setting
        args = { level = "level" }              what each is: a kind of thing, "number" or "text"
        seconds = 60                            optional: how long it may take
        next = "look at it with the engine's run_project"        optional: said after it, such as an engine tool to use

    .game/words.txt                             more words people use for a moment, one on a line, as "door_opens: gate".
                                                The retro writes here. Git keeps both sides when two branches add words

    game.py PROJECT                 writes a first draft of the kinds of thing, guessed from the content files
    game.py PROJECT --check         says what is wrong in .game/, such as a moment whose code has moved; fails if anything is
    game.py PROJECT --retro         compares what finished tasks were asked with where they ended up, and shows the corrections
                                    that follow as a diff; with --apply it makes them
    game.py PROJECT --remember      has the plugin remember what tasks were asked and where they ended up, for the retro
    game.py PROJECT --merge FOLDER...  takes in what others found: the .game/ of other copies or worktrees of the project. It shows
                                    what would change and what a person has to settle; with --apply it makes the changes
The explore skill has a session play the game and write the moments from what it saw.
"""

from __future__ import annotations

import difflib
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from fnmatch import fnmatchcase
from pathlib import Path

import lean
import trails

NAME = ".game"
WORDS = f"{NAME}/words.txt"
WORDS_HEAD = "# Words people use for a moment, one on a line. Kept in order, so that branches merge."
PARTS = {"moments": "moment", "things": "kind of thing", "actions": "action"}
EACH = ("file", "entry", "value")
MOST = 60
TOOLS = ("about", "look", "change", "things", "set", "play")       # what the server offers already
CONSTANT = re.compile(r"""(?:(?:export|const|static|local|var|let|@export)\s+)*([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*(?::\s*\w*\s*)?=\s*"""
                      r"""((?:"[^"]*"|[^"\#;])+?)\s*(?:;|\#|--|//|$)""", re.X)


TABLE = re.compile(r"\s*(?:local\s+)?([A-Za-z_]\w*)\s*=\s*[\w.]*\s*\(?\s*\[\[\s*$")


class Mistake(Exception):
    """Told to the session as an error it can act on."""


def meant(text: str) -> set[str]:
    """The words of a request or a description, one ghost and many ghosts alike."""
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in trails.path_words(text)}


def exists(root: Path) -> bool:
    return any((root / NAME).glob("*/*.toml"))


class Game:
    """What .game/ says. A file that is wrong is left out and told of, so that one bad merge does not take the rest away."""

    def __init__(self, project):
        self.project, self.wrong = project, []          # parts.Project, refreshed
        self.said = {"things": {}, "moments": {}, "actions": {}}
        for part, check in (("things", self.kind_ok), ("moments", self.moment_ok), ("actions", self.action_ok)):
            for f in sorted((project.root / NAME / part).glob("*.toml")):
                try:
                    if not re.fullmatch(r"[a-z][a-z0-9_]{0,59}", f.stem):
                        raise ValueError("the file's name is the name of the thing, in a-z, 0-9 and _, at most 60 of them")
                    text = f.read_text("utf-8")
                    if re.search(r"^(<{7}|>{7}) ", text, re.M):
                        raise ValueError("a merge was not finished here")
                    check(f.stem, d := tomllib.loads(text))
                    self.said[part][f.stem] = d
                except ValueError as e:
                    self.wrong.append(f"{NAME}/{part}/{f.name}: {e}")
        self.kinds, self.moments, self.actions = (self.said[p] for p in ("things", "moments", "actions"))
        for row in words_in(project.root):
            moment, _, word = row.partition(":")
            if moment in self.moments:
                m = self.moments[moment]
                m["also"] = [*m.get("also", []), word.strip()]
            else:
                self.wrong.append(f"{WORDS}: {row!r} is for a moment that is not there")

    @staticmethod
    def kind_ok(name: str, k: dict) -> None:
        if name in ("moment", "number", "text"):
            raise ValueError(f"a kind of thing cannot be called {name}")
        if not isinstance(k.get("files"), str) or k.get("each", "file") not in EACH:
            raise ValueError(f"it needs files, and each as one of {', '.join(EACH)}")

    @staticmethod
    def moment_ok(_: str, m: dict) -> None:
        if not all(isinstance(m.get(k, []), list) and all(isinstance(x, str) for x in m.get(k, [])) for k in ("also", "where", "values")):
            raise ValueError("also, where and values are lists of texts")

    def action_ok(self, name: str, a: dict) -> None:
        if name in TOOLS:
            raise ValueError(f"an action cannot be called {name}, as there is a tool of that name: call it, say, {name}_game")
        run = a.get("run")
        if not isinstance(run, list) or not run or not all(isinstance(x, str) for x in run):
            raise ValueError("it needs run as a list of texts")
        for arg, what in a.get("args", {}).items():
            if what not in self.said["things"] and what not in ("number", "text"):
                raise ValueError(f'it takes {arg} as {what!r}, which is not a kind of thing, "number" or "text"')

    def problems(self) -> list[str]:
        """All that is wrong, for a person, a session or a build server."""
        return self.wrong + [f"{NAME}/moments/{n}.toml: {row}" for n in self.moments for row in self.moment(n).splitlines()
                             if any(x in row for x in ("NOT THERE ANY MORE", "NO KIND OF THING", "NOT FOUND as"))]

    # ---- things

    def all(self, kind: str) -> dict[str, list[tuple[str, str, int, str]]]:
        """name -> its values as (key, value, line, file)."""
        if kind not in self.kinds:
            raise Mistake(f"no kind {kind!r}; this game has {', '.join(self.kinds)}")
        k, out = self.kinds[kind], {}
        under = re.compile("".join(re.escape(x) if x != "*" else r"[^.]+" for x in re.split(r"(\*)", k["under"])) + r"\." if k.get("under") else "")
        for path in sorted(p for p in self.project.files if fnmatchcase(p, k["files"])):
            f = self.project.files[path]
            inside = [(under.match(name), name, v, line) for name, v, line in f.values or constants(f) + tables(f)]
            rows = [(name[m.end():], v, line) for m, name, v, line in inside if m]
            if k.get("each", "file") == "file":
                name = Path(path).stem
                out[name if name not in out else path] = [(*r, path) for r in rows]
            elif k["each"] == "value":
                for name, v, line in rows:
                    out[name] = [("value", v, line, path)]
            else:
                entries: dict[str, list] = {}
                for m, name, v, line in inside:         # two lists may both have an entry 0, so the whole place tells them apart
                    if not m:
                        continue
                    entry, _, key = name[m.end():].partition(".") if path.endswith(".json") else name[m.end():].rpartition(".")
                    if entry and key:
                        entries.setdefault(m[0] + entry, []).append((key, v, line, path))
                for place, values in entries.items():
                    entry = place.rpartition(".")[2] if path.endswith(".json") or f.code else place       # in a list, a thing goes by its own name
                    own = next((v.strip('"') for key, v, _, _ in values if key in ("name", "id")), entry) if entry.isdigit() else entry
                    out[own if own not in out else f"{own} ({path}, {place})"] = values
        return out

    def one(self, kind: str, name: str) -> list[tuple[str, str, int, str]]:
        have = self.all(kind)
        if name not in have:
            raise Mistake(f"no {kind} {name!r}; there is {', '.join(list(have)[:MOST])}")
        return have[name]

    def things(self, kind: str, name: str) -> str:
        if not kind:
            out = [f"moment {row}" for row in self.some("*")]
            out += [f"{k} ({len(self.all(k))}): {d.get('says', '')}" for k, d in self.kinds.items()]
            out += [f"action {n}({', '.join(a.get('args', {}))}): {a.get('says', '')}" for n, a in self.actions.items()]
            wrong = self.problems()
            wrong = wrong[:20] + ([f"and {len(wrong) - 20} more, which game.py --check lists"] if len(wrong) > 20 else [])
            return "\n".join(out + (["", "To correct:"] + wrong if wrong else [])) or f"{NAME}/ declares nothing yet"
        if kind == "moment":
            if name and "*" not in name:
                if name not in self.moments:
                    raise Mistake(f"no moment {name!r}; there is {', '.join(list(self.moments)[:MOST])}")
                return self.moment(name)
            return "\n".join(self.some(name or "*")) or f"no moment fits {name}"
        if not name:
            have = self.all(kind)
            rows = [f"{n}: " + ", ".join(f"{k} = {v[:30]}" if k != "value" else v[:60] for k, v, _, _ in values[:6])
                    for n, values in list(have.items())[:MOST]]
            return "\n".join(rows + ([f"and {len(have) - MOST} more"] if len(have) > MOST else [])) or f"no {kind} yet"
        values = self.one(kind, name)
        out = [f"{kind} {name}"] + [f"{k} = {v[:200]}  ({path}:{line})" for k, v, line, path in values[:MOST]]
        for path in dict.fromkeys(path for *_, path in values):
            f = self.project.files[path]
            out += self.project.linked(f"{path} is read by", self.project.used_by(f), 5)
            tests = self.project.tests(path)
            out += ["tests: " + ", ".join(tests[:5])] if tests else []
        return "\n".join(out)

    def some(self, pattern: str) -> list[str]:
        """The moments whose names fit, a line each. A large world has more than a session should read."""
        fits = [n for n in self.moments if fnmatchcase(n, pattern)]
        return [f"{n}: {self.moments[n].get('says', '')}" for n in fits[:MOST]] + (
            [f"and {len(fits) - MOST} more: about(ask=...) finds the ones a task is about, and name=\"tower*\" lists those that begin so"]
            if len(fits) > MOST else [])

    def moment(self, name: str) -> str:
        """What the player goes through, then what tunes it, then where it lives."""
        m, files = self.moments[name], self.project.files
        out = [f"{name}: {m.get('says', '')}"] + ([f"to get there: {m['reach']}"] if m.get("reach") else [])
        for v in m.get("values", []):
            kind, _, which = v.partition(":")
            if kind not in self.kinds:
                out.append(f"tuned by {v}: NO KIND OF THING {kind!r}; there is {', '.join(self.kinds) or 'none'}")
                continue
            fits = {thing: values for thing, values in self.all(kind).items() if fnmatchcase(thing, which or "*")}
            if not fits:
                out.append(f"tuned by {v}: NOT FOUND as a single value; name where it lives instead")
            for thing, values in fits.items():
                own = [(key, val[:60]) for key, val, _, _ in values[:12] if not (key in ("name", "id") and val.strip('"') == thing)]
                out.append(f"tuned by {kind} {thing}" + (f" = {own[0][1]}" if [k for k, _ in own] == ["value"] else " " + ", ".join(f"{k} = {v}" for k, v in own)))
        tests: dict[str, int] = {}              # test -> how many of its places it covers
        for place in m.get("where", []):
            path, _, part = place.partition(":")
            f = files.get(path)
            line = next((line for n, line in f.names if n == part), 0) if f and part else 0
            if not f and not part and (self.project.root / path).is_file():        # such as design notes: there, but not kept in the index
                out.append(f"see also {path}")
                continue
            if not f or (part and not line):
                out.append(f"lives in {place}: NOT THERE ANY MORE")
                continue
            out.append(f"lives in {path}" + (f":{line} ({part})" if part else ""))
            if path.endswith(".tscn"):
                out.append(f"  for the engine's tools: scene res://{path}, " + "; ".join(self.project.scene(f)[1:6]))
            for t in self.project.tests(path):
                tests[t] = tests.get(t, 0) + 1
        best = sorted(tests, key=lambda t: -tests[t])[:5]
        return "\n".join(out + (["tests: " + ", ".join(best)] if best else []))

    @staticmethod
    def shared(mine: set[str], name: str, d: dict) -> int:
        return len(mine & meant(" ".join([name.replace("_", " "), d.get("says", ""), *d.get("also", [])])))

    def hears(self, mine: set[str], name: str, d: dict) -> bool:
        """Whether a request's words are about this: they hold one of its names whole, or two words of what is said of it."""
        names = [meant(x.replace("_", " ")) for x in (name, *d.get("also", []))]
        return any(n and n <= mine for n in names) or self.shared(mine, name, d) >= 2

    def heard(self, ask: str) -> str:
        """The moments and kinds of thing that a request, in a player's words, is about."""
        mine = meant(ask)
        moments = sorted((n for n, m in self.moments.items() if self.hears(mine, n, m)), key=lambda n: -self.shared(mine, n, self.moments[n]))
        out = [self.moment(n) for n in moments[:2]]
        told = {v.partition(":")[0] for n in moments[:2] for v in self.moments[n].get("values", [])}
        for kind, d in self.kinds.items():
            if kind not in told and self.hears(mine, kind, d):
                out.append(f"{kind}: {d.get('says', '')} ({', '.join(list(self.all(kind))[:12])}): see things(kind=\"{kind}\")")
        return "\n".join(out)

    def solved(self, ask: str) -> str:
        """What the playtester already knows how to do (.game/moves/) that a request is about, and where a person has shown it, so that nobody works it out again."""
        mine, out = meant(ask), []
        for f in sorted((self.project.root / NAME / "moves").glob("*.py")):
            try:
                doc = ast.get_docstring(ast.parse(f.read_text("utf-8"))) or ""
            except (SyntaxError, UnicodeDecodeError):
                continue
            first = doc.partition("\n")[0]
            if len(mine & meant(f"{f.stem} {first}")) >= min(2, len(mine)):
                out.append(f"Solved already, in {NAME}/moves/{f.name}: {first[:200]}. Its first lines say how it works; bot.do(\"{f.stem}\") plays it.")
        for f in sorted((self.project.root / NAME / "shown").glob("*.json")):
            if len(mine & meant(f.stem)) >= min(2, len(mine)):
                out.append(f"A person has shown how {f.stem} is played: {NAME}/shown/{f.name}")
        return "\n".join(out[:4])

    def set(self, kind: str, name: str, values: dict) -> tuple[str, list[str]]:
        """Changes values where they stand, leaving the rest of the file as it is. All of them or none."""
        have = {k: (v, line, path) for k, v, line, path in self.one(kind, name)}
        if not values:
            raise Mistake("values is what to change, such as {\"health\": 5}")
        texts, done = {}, []
        for key, new in values.items():
            if key not in have:
                raise Mistake(f"{kind} {name} has no {key!r}; it has {', '.join(have)}; nothing was changed")
            old, line, path = have[key]
            rows = texts.setdefault(path, (self.project.root / path).read_bytes().decode("utf-8").split("\n"))
            if cell := grid(rows).get(line) if self.project.files[path].code else None:
                rows[line - 1], written = in_table(rows[line - 1], cell[1], key, new, f"{key} of {name}")
                done.append(f"{key}: {old} -> {written}  ({path}:{line})")
                continue
            written = literal(old, new, f"{key} of {name}")
            row, last = rows[line - 1], key.rpartition(".")[2]
            at = row.find(old, row.find(last) + len(last) if last in row and not last.isdigit() else 0)
            if at < 0 or (path.endswith(".json") and row.count(old) > 1 and last not in row):
                raise Mistake(f"{key} cannot be told apart at {path}:{line}: use change() for it; nothing was changed")
            rows[line - 1] = row[:at] + written + row[at + len(old):]
            done.append(f"{key}: {old} -> {written}  ({path}:{line})")
        for path, rows in texts.items():
            if path.endswith(".json"):
                try:
                    json.loads("\n".join(rows))
                except ValueError as e:
                    raise Mistake(f"{path} would not be valid any more: {e}; nothing was changed") from e
        for path, rows in texts.items():
            (self.project.root / path).write_bytes("\n".join(rows).encode("utf-8"))
        return "\n".join(done), list(texts)

    # ---- actions

    def tools(self) -> list[dict]:
        says = "; ".join(f"{k}: {d.get('says', '')}" for k, d in self.kinds.items())[:600]
        text, out = {"type": "string"}, []
        if self.kinds or self.moments:
            out = [("things", "This game as its players know it. No kind: the moments, the kinds of thing and the actions. A kind: its "
                    "things. Kind and name: one, with its values and where it lives; kind=\"moment\" for what the player goes through. "
                    f"Moments: {', '.join(self.moments)[:400]}. Kinds: {says}", [], {"kind": text, "name": text}, True),
                   ("set", "Change values of one thing, such as kind=\"enemy\", name=\"goblin\", values={\"health\": 5}, then run the tests "
                    "that cover it.", ["kind", "name", "values"], {"kind": text, "name": text, "values": {"type": "object"}}, False)][:2 if self.kinds else 1]
        for name, a in self.actions.items():
            args = {arg: {"type": "number"} if what == "number" else {**text, "description": f"a {what}" if what != "text" else "text"}
                    for arg, what in a.get("args", {}).items()}
            out.append((name, a.get("says", name), list(args), args, False))
        return [{"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r},
                 "annotations": {"readOnlyHint": look, "openWorldHint": False}} for n, d, r, p, look in out]

    def act(self, name: str, given: dict) -> str:
        a = self.actions[name]
        args = {}
        for arg, what in a.get("args", {}).items():
            v = given.get(arg)
            if what == "number":
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise Mistake(f"{arg} is a number")
            elif not isinstance(v, str) or not v:
                raise Mistake(f"{arg} is missing")
            elif what == "text":
                if v.startswith("-"):
                    raise Mistake(f"{arg} may not start with -, as it could be taken for an option")
            else:
                self.one(what, v)
            args[arg] = str(v)
        command = []
        for x in a["run"]:
            if x.startswith("$"):
                if not os.environ.get(x[1:]):
                    raise Mistake(f"{name} needs {x[1:]} to be set in the environment, such as the path of the engine")
                command.append(os.environ[x[1:]])
            else:
                command.append(re.sub(r"\{(\w+)\}", lambda m: args.get(m[1], m[0]), x))
        command[0] = shutil.which(command[0]) or command[0]
        try:
            r = subprocess.run(command, cwd=self.project.root, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=a.get("seconds", 60), stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            raise Mistake(f"{name} was stopped after {a.get('seconds', 60)} seconds") from None
        except OSError as e:
            raise Mistake(f"{name} did not start: {e}") from e
        said = [row[:300] for row in (r.stdout + r.stderr).splitlines() if row.strip()][-MOST:]
        return "\n".join([*said, "" if r.returncode == 0 else f"{name} FAILED, code {r.returncode}",
                          f"Next: {a['next']}" if a.get("next") else ""]).strip() or f"{name}: done"


def constants(f) -> list[tuple[str, str, int]]:
    """What a code file sets at its top level, for games that keep their numbers in the code. In Lua also what one table holds, a value on
    a line, as p={ and then grid=32, does: p.grid."""
    if not f.code:
        return []
    found, inside, table = ((CONSTANT.match(row), n) for n, row in enumerate(f.lines, 1)), [], ""
    for n, row in enumerate(f.lines, 1) if f.path.endswith(".lua") else ():
        if m := re.match(r"(?:local\s+)?([A-Za-z_]\w*)\s*=\s*\{\s*(?:--.*)?$", row):
            table = m[1]
        elif row.startswith("}"):
            table = ""
        elif table and (m := re.match(r"""\s+([A-Za-z_]\w*)\s*=\s*("[^"]*"|-?[\w.]+)\s*,?\s*(?:--.*)?$""", row)):
            inside.append((f"{table}.{m[1]}", m[2], n))
    return inside + [(name.strip(), m[2], n) for m, n in found if m and m[2] not in ("[]", "{}", '""', "{") and not re.search(r"[^=!<>]=[^=]|\w\(", m[2]) for name in m[1].split(",")]


def grid(rows: list[str]) -> dict[int, tuple[str, list[str], str]]:
    """Tables written as text in the code, as PICO-8 games do to save space: guns=parse_table[[, then the names of the columns, then a
    row for each thing. line -> the table, its columns, the name of the thing in that row."""
    out, table, columns, seen = {}, "", [], {}
    for n, row in enumerate(rows, 1):
        if not table:
            m = TABLE.match(row)
            table, columns, seen = (m[1], [], {}) if m else ("", [], {})
        elif "]]" in row:
            table = ""
        elif not columns:
            columns = row.strip().split(",")
            if len(columns) < 2 or not all(re.fullmatch(r"[A-Za-z_]\w*", c) for c in columns):
                table = ""
        elif row.strip():
            name = row.strip().split(",")[0].replace(".", "_")
            seen[name] = seen.get(name, 0) + 1          # two stages may both be called climb
            out[n] = (table, columns, name if seen[name] == 1 else f"{name} {seen[name]}")
    return out


def tables(f) -> list[tuple[str, str, int]]:
    return [(f"{table}.{name}.{column}", cell, n) for n, (table, columns, name) in (grid(f.lines) if f.code else {}).items()
            for column, cell in zip(columns, f.lines[n - 1].strip().split(",")) if cell]


def in_table(row: str, columns: list[str], key: str, new, what: str) -> tuple[str, str]:
    """The row with one cell changed, found by its column, as another column may hold the same value. Also how the new value is written."""
    cells, at = row.split(","), columns.index(key)
    old = cells[at].strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", old):
        written = literal(old, new, what)
    elif not isinstance(new, str) or re.search(r"[,\n\r]|\]\]", new):
        raise Mistake(f"{what} is a text in a table, now {old}: it cannot hold a comma or a new line; nothing was changed")
    else:
        written = new
    cells[at] = cells[at].replace(old, written)
    return ",".join(cells), written


def literal(old: str, new, what: str) -> str:
    """The new value as the file writes it, if it is of the same sort as the old one."""
    if old in ("true", "false"):
        if not isinstance(new, bool):
            raise Mistake(f"{what} is true or false; nothing was changed")
        return json.dumps(new)
    if re.fullmatch(r"-?\d+(\.\d+)?([eE][+-]?\d+)?", old):
        if isinstance(new, bool) or not isinstance(new, (int, float)):
            raise Mistake(f"{what} is a number, now {old}; nothing was changed")
        return json.dumps(new)
    if len(old) > 1 and old[0] == old[-1] == '"':
        if not isinstance(new, str):
            raise Mistake(f"{what} is a text, now {old}; nothing was changed")
        return json.dumps(new, ensure_ascii=False)
    raise Mistake(f"{what} is {old[:60]}, which is not a single value: use change() for it; nothing was changed")


def explore() -> str:
    """What the explore skill tells a session, for those who use the MCP server without the plugin."""
    return (Path(__file__).resolve().parent / "skills/explore/SKILL.md").read_text("utf-8").split("---\n", 2)[2].replace("$ARGUMENTS", "").strip()


def words_in(root: Path, text: str | None = None) -> list[str]:
    f = root / WORDS
    text = text if text is not None else f.read_text("utf-8") if f.exists() else ""
    return [r.strip() for r in text.splitlines() if r.strip() and not r.startswith("#")]


def retro(project, tasks: list[dict]) -> tuple[dict[str, str], list[str]]:
    """The files of .game/ that change, as they would be, and why. A task that ended in a moment's code without its words leading
    there teaches the moment those words; one whose words led to a moment but that ended in other files adds the place. Only what
    two tasks agree on."""
    g, texts = Game(project), {}
    words_for, places_for = {}, {}
    for t in tasks:
        mine, places = meant(t["request"]), [p for p in t["places"] if p.partition(":")[0] in project.files]
        heard = [n for n in g.moments if g.hears(mine, n, g.moments[n])]
        there = [n for n, m in g.moments.items() if any(same_place(w, p) for w in m.get("where", []) for p in places)]
        for n in there:
            if n not in heard and len(there) == 1:
                for w in mine:
                    words_for.setdefault((n, w), set()).add(t["request"])
        if len(heard) == 1 and not there:
            for p in places:
                places_for.setdefault((heard[0], p), set()).add(t["request"])
    # a word that leads to several moments tells them apart no better than none
    spread = {w: {n for n, x in words_for if x == w} for _, w in words_for}
    known = set().union(*(meant(" ".join([n, m.get("says", ""), *m.get("also", [])])) for n, m in g.moments.items()))
    whole = lambda w, said: next((x.lower() for s in said for x in re.findall(r"[A-Za-z]+", s) if meant(x) == {w}), w)
    why, words = [], set(words_in(project.root))
    for (n, w), said in sorted(words_for.items()):
        if len(said) >= 2 and len(spread[w]) == 1 and w not in known:
            words.add(f"{n}: {whole(w, said)}")
            why.append(f"{n}: also {whole(w, said)!r}, from {len(said)} tasks")
    if why:
        texts[WORDS] = "\n".join([WORDS_HEAD, *sorted(words)]) + "\n"
    for (n, p), said in sorted(places_for.items()):
        if len(said) >= 2:
            f = f"{NAME}/moments/{n}.toml"
            texts[f] = add_place(texts.get(f) or (project.root / f).read_text("utf-8"), p)
            why.append(f"{n}: where + {p!r}, from {len(said)} tasks")
    return texts, why + g.problems()


def same_place(a: str, b: str) -> bool:
    """A file and a function in it are one place; two functions of one file are two."""
    (file_a, _, part_a), (file_b, _, part_b) = a.partition(":"), b.partition(":")
    return file_a == file_b and (not part_a or not part_b or part_a == part_b)


def add_place(text: str, place: str) -> str:
    return put(text, "where", [*tomllib.loads(text).get("where", []), place])


def put(text: str, key: str, value: str | list[str]) -> str:
    """Sets a text or a list, one item on a line, leaving every other line and comment as it is."""
    rows = text.rstrip("\n").split("\n")
    at = next((i for i, r in enumerate(rows) if re.match(rf"\s*{key}\s*=", r)), len(rows))
    end = at
    while end < len(rows):                      # a list may go on over several lines
        end += 1
        try:
            tomllib.loads("\n".join(rows[at:end]))
            break
        except ValueError:
            continue
    said = lambda x: json.dumps(x, ensure_ascii=False)
    rows[at:end] = [f"{key} = {said(value)}"] if isinstance(value, str) else [f"{key} = [", *(f"    {said(x)}," for x in value), "]"]
    return "\n".join(rows) + "\n"


def merge(root: Path, others: list[Path]) -> tuple[dict[str, str], list[str], list[str]]:
    """What others found, taken into this .game/: the files that change, what was taken, and what a person has to settle. Nothing
    of either side is lost: lists are joined, and where two texts differ this side's stays and the other is told."""
    texts, took, settle, by = {}, [], [], {}
    for other in others:
        if not (other / NAME).is_dir():
            raise Mistake(f"no {NAME}/ in {other}")
        for f in sorted((other / NAME).glob("*/*.toml")):
            path = f.relative_to(other).as_posix()
            theirs = f.read_text("utf-8")
            try:
                d = tomllib.loads(theirs)
                if path.startswith(f"{NAME}/moments/"):
                    Game.moment_ok(f.stem, d)
                ours = here(root, texts, path)
                if ours == theirs:
                    continue
                if ours is None:
                    texts[path] = theirs
                    by[f.stem] = other
                    took.append(f"{path}: new, from {other.name}")
                    continue
                mine = tomllib.loads(ours)
            except ValueError as e:
                settle.append(f"{path} of {other.name} was not taken: {e}")
                continue
            if mine == d:
                continue
            if not path.startswith(f"{NAME}/moments/"):
                settle.append(f"{path} is not the same in {other.name}: this one was kept. {differ(mine, d)}")
                continue
            a, b = mine.get("where", []), d.get("where", [])
            if a and b and not any(same_place(x, y) for x in a for y in b):     # one name, two parts of the world
                at = next(p for n in range(2, 1000) if here(root, texts, p := path[:-5] + f"_{n}.toml") in (None, theirs))
                if here(root, texts, at) is None:
                    texts[at] = theirs
                    by[Path(at).stem] = other
                    settle.append(f"{path} is another moment in {other.name}, which is now {at}: give both names that tell them apart")
                continue
            new = ours
            for key in ("also", "where", "values"):
                if more := [x for x in d.get(key, []) if x not in mine.get(key, [])]:
                    new = put(new, key, [*mine.get(key, []), *more])
                    took.append(f"{path}: {key} + {', '.join(more)}, from {other.name}")
            reached = lambda m: m.get("reach") and not m["reach"].lower().startswith("not reached")
            if reached(d) and not reached(mine):
                new = put(new, "reach", d["reach"])
                took.append(f"{path}: how to get there, from {other.name}")
            for key in ("says", "reach"):
                if d.get(key) and mine.get(key) and d[key] != mine[key] and (key == "says" or reached(d) and reached(mine)):
                    settle.append(f"{path}: {key} was kept as {mine[key]!r}; {other.name} has {d[key]!r}")
            if new != ours:
                texts[path] = new
        words = sorted({*words_in(root, texts.get(WORDS)), *words_in(other)})
        if words != sorted(words_in(root, texts.get(WORDS))):
            texts[WORDS] = "\n".join([WORDS_HEAD, *words]) + "\n"
            took.append(f"{WORDS}: words from {other.name}")
    return texts, took, settle + twins(root, texts, by)


def here(root: Path, texts: dict[str, str], path: str) -> str | None:
    """A file as it is, or as it will be."""
    return texts.get(path) or ((root / path).read_text("utf-8") if (root / path).exists() else None)


def differ(a: dict, b: dict) -> str:
    return "; ".join(f"{k}: {a.get(k)!r} here, {b.get(k)!r} there" for k in dict.fromkeys([*a, *b]) if a.get(k) != b.get(k))


def twins(root: Path, texts: dict[str, str], by: dict[str, Path]) -> list[str]:
    """Moments with two names that may be one: a function in common, or much the same words. Not two from one explorer, who told
    them apart on purpose. by: who found the new ones."""
    said = {}
    for path in {*texts, *(f.relative_to(root).as_posix() for f in (root / NAME / "moments").glob("*.toml"))}:
        if path.startswith(f"{NAME}/moments/"):
            try:
                said[Path(path).stem] = tomllib.loads(here(root, texts, path))
            except ValueError:
                continue
    out = []
    exact = {n: {w for w in m.get("where", []) if ":" in w} for n, m in said.items()}
    words = {n: meant(f"{n.replace('_', ' ')} {m.get('says', '')}") for n, m in said.items()}
    for a in sorted(said):
        for b in sorted(said):
            if a < b and by.get(a) != by.get(b) and re.sub(r"_\d+$", "", a) != re.sub(r"_\d+$", "", b):
                if both := exact[a] & exact[b]:
                    out.append(f"{a} and {b} may be one moment: both live in {', '.join(sorted(both))}")
                elif len(words[a] & words[b]) * 2 > len(words[a] | words[b]):
                    out.append(f"{a} and {b} may be one moment: they say much the same")
    return out


def write(root: Path, texts: dict[str, str]) -> None:
    for path, text in texts.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, "utf-8", newline="\n")
    rules = root / NAME / ".gitattributes"
    if not rules.exists():
        rules.write_text("* text eol=lf\n# two branches that both add words: keep both\nwords.txt merge=union\n", "utf-8", newline="\n")


def draft(project) -> dict[str, str]:
    """The kinds of thing, guessed from the content files, as files for .game/: for a person, or a session, to correct."""
    folders: dict[tuple[str, str], list[str]] = {}
    for path in project.files:
        if Path(path).suffix in (".json", ".cfg", ".ini", ".toml", ".ruleset", ".tres") and "/" in path and not lean.is_test(path) \
                and "test" not in path.lower().split("/")[0] and "export_presets" not in path and "theme" not in path.lower() \
                and project.files[path].values:
            folders.setdefault((path.rpartition("/")[0], Path(path).suffix), []).append(path)
    out: dict[str, str] = {}

    def kind(name: str, files: str, each: str, under: str = "") -> None:
        name = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_0123456789")[:36] or "thing"
        path = f"{NAME}/things/{name}.toml"
        path = path if path not in out else f"{NAME}/things/{name}_{len(out)}.toml"
        out[path] = "\n".join(['says = "TODO: what it is, in a player\'s words"', f"files = {json.dumps(files)}", f'each = "{each}"',
                               *([f"under = {json.dumps(under)}"] if under else [])]) + "\n"
    for (folder, suffix), paths in sorted(folders.items()):
        shapes = [{re.sub(r"\d+", "0", n) for n, _, _ in project.files[p].values} for p in paths]
        alike = len(paths) > 2 and len(set.intersection(*shapes)) * 3 >= min(map(len, shapes))
        if alike:                               # many files of one shape: each is a thing
            kind(folder.rpartition("/")[2], f"{folder}/*{suffix}", "file")
            continue
        for p in sorted(paths)[:8]:
            names = [n for n, _, _ in project.files[p].values]
            deep = [re.match(r"((?:[^.]+\.\d+\.)*[^.]+)\.\d+\.", n) for n in names]
            if names and p.endswith(".json") and sum(map(bool, deep)) * 2 > len(names):      # lists, maybe in lists: the inmost are the things
                under = re.sub(r"\.\d+(?=\.|$)", ".*", max((d[1] for d in deep if d), key=lambda x: x.count(".")))
                kind(re.sub(r"s$", "", re.sub(r"ies$", "y", under.rpartition(".")[2])), p, "entry", under)
                continue
            groups: dict[str, set[str]] = {}
            for n in names:
                a, _, b = n.partition(".") if p.endswith(".json") else n.rpartition(".")
                groups.setdefault(a, set()).add(b)
            entries = len(groups) > 1 and len(set.intersection(*groups.values()) - {""}) > 0
            kind(Path(p).stem, p, "entry" if entries else "value")
    return out


def show(root: Path, texts: dict[str, str]) -> None:
    for path, text in texts.items():
        before = (root / path).read_text("utf-8") if (root / path).exists() else ""
        print("\n".join(difflib.unified_diff(before.splitlines(), text.splitlines(), path, path, lineterm="", n=1)))


def main() -> int:
    import parts
    sys.stdout.reconfigure(encoding="utf-8")
    p, how = parts.Project(Path(sys.argv[1]).resolve()).refresh(), sys.argv[2:]
    if "--check" in how:
        wrong = Game(p).problems()
        print("\n".join(wrong) or f"{NAME}/ is right")
        return bool(wrong)
    if "--remember" in how:
        trails.begin(p.root)
        print("From now on .claude/trails/ remembers what you ask and where it ends up. Only you have it: git ignores it.")
        return 0
    if "--retro" in how:
        if not (p.root / ".claude/trails").is_dir():
            print("Nothing is remembered here yet, so there is nothing to learn from. To start, run this again with --remember.")
        done = p.root / ".claude" / "trails" / "tasks.json"
        texts, why = retro(p, json.loads(done.read_text("utf-8")) if done.exists() else [])
        print("\n".join(why) or "Nothing to correct.")
        show(p.root, texts)
        if "--apply" in how:
            write(p.root, texts)
        return 0
    if "--merge" in how:
        try:
            texts, took, settle = merge(p.root, [Path(x).resolve() for x in how if not x.startswith("--")])
        except Mistake as e:
            sys.exit(str(e))
        print("\n".join(took) or "Nothing new to take in.")
        show(p.root, {path: text for path, text in texts.items() if (p.root / path).exists()})
        if settle:
            print("\n".join(["", "To settle, by someone who knows the game:", *settle]))
        if "--apply" in how:
            write(p.root, texts)
        return 0
    new = {path: text for path, text in draft(p).items() if not (p.root / path).exists()}
    write(p.root, new)
    print("\n".join(new) or "Nothing new to draft.")
    print("Correct the names, say what each is in a player's words, and delete what is not a thing of the game.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
