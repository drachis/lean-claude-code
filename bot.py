"""A playtester that costs no tokens: routines in Python play the game, OpenCV sees what looks different, and a model is only needed
for what neither can do. What it then finds out is written down as a routine, so it is paid for once.

    uv run --no-project --python 3.12 --with opencv-python-headless bot.py PROJECT [NAME...]     plays the routines, or those named
        --accept        keeps the pictures of this run as what the game should look like
        --roam SCENE    no routine: plays a scene as a curious player would, and tells what happened; with --write it writes each
                        find as a routine, for no tokens
        --everything    with --roam: tries every control on everything instead, as a tester would. Odd to watch, finds odd things
        --finish SCENE  no routine: plays a scene with the moves in .game/moves/ until the game goes on to the next one
        --when-changes player.gd:health     says what the bot was doing each time this value changed
        --watch         at the speed of the game, to see what it does

A routine is a file of the game's repo, .game/routines/talk_to_farmer.py:

    '''The farmer says hello'''                     what a player would call it
    scene = "world/village.tscn"                    optional: where it starts
    moment = "meet_villagers"                       optional: the moment of .game/ it plays through

    def play(bot):
        bot.walk_to("Farmer")
        bot.press("interact")
        bot.expect_text("carrots")                  what has to be so: a routine that gets here without it has found something
        bot.see("farmer_talks")                     compares the picture with the one kept

When a routine cannot go on, that is a gap: it says what it was trying, what was there and shows a picture. Either the way has changed
and the routine needs a new one, or the game is broken. The bot cannot know which, so it never changes a routine by itself.
Routines are programs: read those of a stranger's project before you run them, as you would its tests.
"""

from __future__ import annotations

import argparse
import ast
import heapq
import json
import math
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import play

SCRIPT = Path(__file__).resolve().with_name("bot.gd")
FPS = 60
SHOTS = 6               # pictures taken for one comparison, so that what moves by itself is not taken for a change
CELL = 24               # pixels: how finely the bot looks for a way


class Gap(Exception):
    """The routine cannot go on. Its text says what was tried and what was there instead."""


class Bot:
    """Plays one run of a game. The game stands still between two calls."""

    def __init__(self, link: socket.socket, folder: Path, name: str, seen: Path, watched: bool = False, axes: dict | None = None):
        self.link, self.folder, self.name, self.seen, self.watched, self.axes = link, folder, name, seen, watched, axes or {}
        self.rows = link.makefile("r", encoding="utf-8")
        self.frames, self.held, self.log, self.changes, self.now = 0, set(), [], [], {}
        self.was, self.taken = None, []     # where the player last was, and the places it was suddenly taken from
        self.visited: set[str] = set()      # the scenes it has finished
        self.signs: set[tuple] = set()      # (place in the scene, text) of texts that were there while the player walked: they stay, nothing is to be pressed for them
        self.root = folder                  # the game's folder, set by run()
        self.moves: dict[str, dict] = {}    # what it knows of this game, from .game/moves/
        self.found: list[dict] = []         # what roaming found, for a routine
        self.gaps_picture: Path | None = None
        self.trap: dict | None = None       # a value to watch, for caught()
        self.wait(0.1)

    # ---- the link to the game

    def ask(self, *orders: list) -> list:
        begun = time.time()
        try:
            self.link.sendall((json.dumps(orders) + "\n").encode())
            row = self.rows.readline()
        except OSError as e:
            row = ""
            self.log.append(str(e))
        if not row:
            raise Gap("the game stopped, or did not answer")
        if self.watched and (rest := sum(o[1] for o in orders if o[0] == "frames") / FPS - (time.time() - begun)) > 0:
            time.sleep(rest)
        answer = json.loads(row)
        if self.trap and any(o[0] == "frames" for o in orders):
            trap, self.trap = self.trap, None           # or its own questions would be caught too
            try:
                self.caught(trap)
            finally:
                self.trap = trap
        return answer

    def caught(self, trap: dict) -> None:
        """Whenever a value of the game changes, notes what the bot was doing right then: the lines of the move that were at work, and what moved near."""
        me = next((t["path"] for t in self.now.get("things", ()) if "player" in t["groups"] or t["name"].lower() == "player"), None)
        if not trap["of"] and self.frames >= trap["look"]:
            trap["of"], trap["look"] = self.nodes(trap["script"]), self.frames + FPS
        if not trap["of"]:
            return
        at, *now = self.ask(["at", me or ""], *(["value", p, trap["what"]] for p in trap["of"]))
        by = " < ".join(f"{f.name} line {f.lineno}" for f in reversed(traceback.extract_stack()) if ".game" in f.filename) or "the bot itself"
        doing = f"at {place(at[0]) if at[0] else 'nowhere'}, holding {', '.join(sorted(self.held)) or 'nothing'}, in {by}"
        if not trap["way"] or not trap["way"][-1].endswith(" s " + doing):         # only when it does something else
            trap["way"] = [*trap["way"][-5:], f"from {self.seconds:.1f} s {doing}"]
        for p, new in zip(trap["of"], now):
            old = trap["were"].get(p, new)
            trap["were"][p] = new
            if old is not None and new != old:
                near = f"; there is {self.around(at[0], 120)}" if at[0] else ""
                self.log.append(f"  {p.rpartition('/')[2]}.{trap['what']} {old} -> {new}{near}" + "".join(f"\n      {w}" for w in trap["way"]))
        if None in now:                                 # gone, or another scene
            trap["of"], trap["were"] = [], {}

    def shown(self, what: str = "") -> list[dict]:
        """What a person did in this scene (show.py), or only the changes of one thing or value: [{"of", "what", "was", "now", "at", "stood",
        "pressed": [[control, seconds before, where]]}]. Nothing if nobody has shown it."""
        f = self.root / ".game/shown" / f"{Path(self.scene).stem}.json"
        changes = json.loads(f.read_text("utf-8")).get("changes", []) if f.is_file() else []
        return [c for c in changes if not what or what in (c["what"], c.get("script", "").rpartition("/")[2]) or what in c["of"]]

    def on(self, frames: int) -> dict:
        """Lets the game go on, and returns what there is then."""
        self.frames += max(1, frames)
        *_, self.now = self.ask(["frames", max(1, frames)], ["state"])
        self.moved_to(next((t["at"] for t in self.now["things"] if "player" in t["groups"]), None), frames)
        return self.now

    def moved_to(self, here: list[float] | None, frames: int) -> None:
        """Notes a place the player was suddenly taken from: a death, a fall, or a door. What is there is worth a look."""
        was, self.was = self.was, here
        if was and here and math.dist(was, here) > 80 + frames * 12 and self.taken.count(was) == 0:
            self.taken.append(was)
            self.log.append(f"  taken from {place(was)} to {place(here)}; there was {self.around(was)}")

    def around(self, at: list[float], reach: float = 48) -> str:
        """What the game has at a place, as the engine knows it: also what cannot be seen."""
        found = self.ask(["around", *at, reach])[0] or []
        return ", ".join(dict.fromkeys(f"{'/'.join(x['path'].split('/')[-2:])} ({x['class']}{', ' + x['made_by'][0] if x['made_by'] else ''})" for x in found[:10])) or "nothing"

    def blocked_at(self, at: list[float], reach: float = 48) -> bool:
        """Whether something other than the player itself is here that could stop it."""
        me = self.me["path"]
        return any(not t["path"].startswith(me) for t in self.ask(["around", *at, reach])[0] or ())

    def tick(self, frames: int = 1, *what: tuple[str, str]) -> list:
        """Lets the game go on for a few frames (of 60 in a second) and gives values of it: ("path", "property"), ... Far quicker than wait(),
        for what has to be timed; but me, things and texts stay as they were."""
        self.frames += frames
        self.was = None         # where the player is now is not known here, so a later look is no sudden move
        return self.ask(["frames", frames], *(["value", *w] for w in what))[1:]

    def wait(self, seconds: float) -> dict: return self.on(round(seconds * FPS))

    @property
    def seconds(self) -> float: return self.frames / FPS

    # ---- what there is

    @property
    def texts(self) -> list[str]: return [t["text"] for t in self.now["texts"]]

    @property
    def scene(self) -> str: return self.now["scene"].removeprefix("res://")

    def things(self, name: str = "") -> list[dict]:
        """Things by name, group or part of a path, the nearest to the player first."""
        want = name.lower()
        exact = [t for t in self.now["things"] if want in (t["name"].lower(), *(g.lower() for g in t["groups"]))]
        some = exact or [t for t in self.now["things"] if want in t["path"].lower().rpartition("/")[2] or ("/" in want and want in t["path"].lower())]
        me = next((t for t in self.now["things"] if "player" in t["groups"]), None)
        return sorted(some, key=lambda t: apart(t, me)) if me else some

    def thing(self, name: str) -> dict:
        if found := self.things(name):
            return found[0]
        there = sorted({t["name"] for t in self.now["things"] if self.on_screen(t)})
        raise Gap(f"there is no {name!r} in {self.scene}. On the screen: {', '.join(there[:40])}")

    @property
    def me(self) -> dict:
        found = [t for t in self.now["things"] if "player" in t["groups"]] or [t for t in self.now["things"] if t["name"].lower() == "player"]
        if not found:
            raise Gap("no thing of the game is in the group 'player' or called Player")
        return found[0]

    def on_screen(self, t: dict) -> bool:
        return 0 <= t["screen"][0] <= self.now["size"][0] and 0 <= t["screen"][1] <= self.now["size"][1]

    def value(self, name: str, what: str):
        """A property of a thing as it is this moment, given by name or by its path. A node comes as its path, a position as [x, y]."""
        return self.ask(["value", name if name.startswith("/") else self.thing(name)["path"], what])[0]

    def nodes(self, what: str) -> list[str]:
        """The paths of all nodes of a class, or with a script of this file name, also those that cannot be seen."""
        return self.ask(["nodes", what])[0]

    def do(self, move: str, *how):
        """Uses a move from .game/moves/: how one kind of thing in this game is done, such as winning a fight or solving a kind of puzzle."""
        if move not in self.moves:
            raise Gap(f"there is no move {move!r} in .game/moves/; there is {', '.join(self.moves) or 'none'}")
        return self.moves[move]["do"](self, *how)

    # ---- pressing things

    def keys_of(self, action: str) -> str:
        """A control of the game by its name, such as interact, or a key by its own name."""
        by = self.now["controls"].get(action)
        return next((x[4:] for x in by if x.startswith("key ")), by[0]) if by else action

    def press(self, action: str, seconds: float = 0.05) -> dict:
        key = self.keys_of(action)
        if key in ("click", "rightclick"):
            at = self.thing("player")["screen"] if self.things("player") else [x / 2 for x in self.now["size"]]
            return self.click(*at, right=key == "rightclick")
        if self.ask(["down", key])[0] is False:
            raise Gap(f"no control or key is called {action!r}; the game has {', '.join(self.now['controls'])}")
        self.on(max(2, round(seconds * FPS)))
        self.ask(["up", key])
        return self.on(2)

    def click(self, x: float, y: float, right: bool = False) -> dict:
        self.ask(["mouse", x, y], ["button", x, y, True, right])
        self.on(2)
        self.ask(["button", x, y, False, right])
        return self.on(2)

    def point(self, x: float, y: float) -> dict:
        """Moves the mouse there on the screen, without pressing: to aim, in games that aim with it."""
        self.ask(["mouse", x, y])
        return self.on(2)

    def aim(self, x: float, y: float, named: str = "aim_") -> dict:
        """Aims that way (x to the right, y down) with a stick of a game controller, at any angle, and holds it there: press what throws or
        shoots, then aim(0, 0) lets go. named: how the four aim actions begin.
        For games that aim with the mouse too: many look where the real cursor is, and that one is the user's."""
        far, keys = math.hypot(x, y) or 1, self.held
        tilt = {f"{named}{n}": max(0.0, v / far) for n, v in (("left", -x), ("right", x), ("up", -y), ("down", y))}
        self.hold(set())
        for _ in range(2):                  # twice, as a game may take the first only as a sign that a controller is used now
            if not self.ask(["stick", tilt])[0]:
                raise Gap(f"aiming: no stick of a controller does {named}left, {named}right, {named}up and {named}down in this game")
            self.on(1)
        self.hold(keys)
        return self.now

    def click_text(self, text: str) -> dict:
        for t in self.now["texts"]:
            if text.lower() in t["text"].lower():
                return self.click(*t["screen"])
        raise Gap(f"nothing on the screen says {text!r}. It says: {self.reads()}")

    def hold(self, keys: set[str]) -> None:
        orders = [["up", k] for k in self.held - keys] + [["down", k] for k in keys - self.held]
        if orders:
            self.ask(*orders)
        self.held = set(keys)

    # ---- going places

    def way(self, name: str) -> str:
        for action in self.now["controls"]:
            if action.lower() in (name, f"move_{name}", f"walk_{name}", f"player_{name}", f"{name}_move"):
                return self.keys_of(action)
        return name.capitalize()

    def walk_to(self, target: str | tuple[float, float], near: float = 80, seconds: float = 30, unless=None, held: tuple = ()) -> dict:
        """Walks to a thing, or a place in the world, around what is in the way. unless: a test of the bot; while it is true,
        the player stands still, such as while a guard looks this way. In it, use value(), as the rest is read only now and then.
        held: controls held on the way, such as the one that makes the player run."""
        extra, there, read = {self.way(n) for n in held}, None, self.seconds + 0.5
        end, stuck, last, route, at_step, wide, talks, waits, before = self.seconds + seconds, 0, None, [], 0, False, 0, 0, self.texts
        ways = {n: self.way(n) for n in ("left", "right", "up", "down")}
        goal, here, me = self.thing(target)["at"] if isinstance(target, str) else target, self.me["at"], self.me["path"]
        paths = [me, self.thing(target)["path"]] if isinstance(target, str) else [me]
        try:
            while self.seconds < end:
                if math.dist(here, goal) <= near:
                    self.hold(set())
                    return self.on(2)
                if unless and unless(self):
                    self.hold(set())
                    self.on(4)
                    continue
                if not route or at_step % 20 == 0 and not wide:
                    route = self.route(here, goal, near)
                    wide = self.detour
                at_step += 1
                while len(route) > 1 and math.dist(here, route[0]) < CELL * 0.6:
                    route.pop(0)
                dx, dy = (route[0][0] - here[0], route[0][1] - here[1]) if route else (goal[0] - here[0], goal[1] - here[1])
                self.hold({ways[n] for n, go in (("left", dx < -5), ("right", dx > 5), ("up", dy < -5), ("down", dy > 5)) if go} | extra)
                self.frames += 3            # only where the two are, as asking for all there is takes far longer than playing
                _, where = self.ask(["frames", 3], ["at", *paths])
                if where[0] is None or where[-1] is None:
                    self.on(2)
                    raise Gap(f"walking to {target}: {'the player' if where[0] is None else 'it'} is gone, the scene is {self.scene}")
                here, goal = where[0], where[1] if len(where) > 1 else goal
                self.moved_to(here, 3)
                stuck = stuck + 1 if last and math.dist(last, here) < 0.5 else 0
                if last and math.dist(last, here) > 3:              # it walks, so what stands on the screen does not stop it
                    self.signs.update(there or ())
                    there = None
                    if self.seconds > read:
                        read = self.seconds + 4
                        self.on(1)
                        there = [(t.get("path"), t["text"]) for t in self.now["texts"]]
                last = here
                if stuck == 15 and talks < 4:
                    self.on(1)
                    if any(t not in before for t in self.texts) and self.dismiss():     # not a wall: someone began to talk
                        stuck, talks = 0, talks + 1
                        continue
                if stuck > 20 and not wide and math.dist(here, goal) > 60 * CELL:       # a dead end: look for a way around it, far and wide
                    route, wide, stuck = self.route(here, goal, near, 340), True, 0
                if stuck > 40 and waits < 8 and not self.blocked_at(last):       # nothing is in the way: the game itself holds the player, for a scene of its own
                    self.hold(set())
                    stuck, waits, end = 0, waits + 1, end + 3
                    if not self.dismiss():
                        self.on(3 * FPS)
                    continue
                if stuck > 40:
                    raise Gap(f"walking to {target}: stuck at {place(last)}, {round(math.dist(last, goal))} away from it; there is {self.around(last)}")
        finally:
            if self.held:
                try:
                    self.hold(set())
                    self.on(1)
                except Gap:
                    pass
        raise Gap(f"walking to {target}: not there after {seconds:g} s, at {place(self.me['at'])}, {round(math.dist(self.me['at'], goal))} away from it")

    def route(self, here: list[float], goal: list[float], near: float, most: int = 60) -> list[tuple[float, float]]:
        """A way through the cells the player's body fits in; to the nearest one that can be reached if the goal cannot."""
        out, left = self._route(here, goal, near, most, CELL)
        self.detour = False
        if left > near + 2 * CELL and self.seconds > self.__dict__.get("no_way", {}).get((round(goal[0] / 50), round(goal[1] / 50)), -9):
            # the way may lead far around, or through a gap too narrow for these cells, though not for the player
            for wide, cell in ((max(120, 2 * most), CELL), (170, CELL / 2)):
                other, now = self._route(here, goal, near, wide, cell, True)
                if now < left - 2 * CELL:
                    self.detour = True
                    return other
            self.__dict__.setdefault("no_way", {})[round(goal[0] / 50), round(goal[1] / 50)] = self.seconds + 15       # looking takes a while
        return out

    def _route(self, here, goal, near, most, cell, all_of_it=False) -> tuple[list[tuple[float, float]], float]:
        """The way, and how far from the goal it ends."""
        reach = most if all_of_it else min(most, max(12, round(math.dist(here, goal) / cell) + round(10 * CELL / cell)))
        rows = self.ask(["grid", self.me["path"], *here, reach, cell])[0]
        if not rows:
            return [], 0
        aim = ((goal[0] - here[0]) / cell + reach, (goal[1] - here[1]) / cell + reach)
        start, best = (reach, reach), (math.dist((reach, reach), aim), (reach, reach))
        came, cost, todo = {start: None}, {start: 0.0}, [(best[0], start)]
        while todo:
            _, at = heapq.heappop(todo)
            if (d := math.dist(at, aim)) < best[0]:
                best = (d, at)
            if d * cell <= near * 0.7:
                break
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                x, y = at[0] + dx, at[1] + dy
                if not (0 <= x < len(rows) and 0 <= y < len(rows)) or rows[y][x] == "1" or (dx and dy and "1" in (rows[at[1]][x], rows[y][at[0]])):
                    continue
                new = cost[at] + math.hypot(dx, dy)
                if new < cost.get((x, y), math.inf):
                    cost[x, y], came[x, y] = new, at
                    heapq.heappush(todo, (new + math.dist((x, y), aim), (x, y)))
        out, at = [], best[1]
        while at and at != start:
            out.append((here[0] + (at[0] - reach) * cell, here[1] + (at[1] - reach) * cell))
            at = came[at]
        return out[::-1], best[0] * cell

    def finish(self, seconds: float = 1200, patience: float = 60) -> str:
        """Plays the scene to its end: goes through what is said and uses whichever move fits, until the game itself goes on to another
        scene. Returns that scene. It is a gap if the game does not go on, or if no move fits and nothing happens for a while."""
        start, end, quiet, failed, last = self.scene, self.seconds + seconds, 0.0, {}, "no move fits"
        gone = lambda: self.scene not in ("", start)
        while not gone():
            if self.seconds > end:
                raise Gap(f"{start} is not finished: out of time after {seconds:g} s. The last trouble: {last}")
            said = self.dismiss()
            if gone():
                break
            fits = [n for n, m in self.moves.items() if failed.get(n, 0) < 3 and self.on_the_scene() and m.get("when", lambda b: False)(self)]
            if not fits:
                if quiet > patience or failed and quiet > 5 and self.on_the_scene():        # no player there: a cinematic, which has its pauses
                    raise Gap(f"{start} is not finished: nothing left to try after {self.seconds:.0f} s. The last trouble: {last}. The screen says: {self.reads()}")
                quiet = 0.0 if said else quiet + 1
                self.wait(1)
                continue
            move = min(fits, key=lambda n: (int(self.moves[n].get("last", 0)), failed.get(n, 0)))
            quiet = 0.0
            try:
                self.do(move)
                self.log.append(f"  move {move}: done")
                if not self.moves[move].get("many"):            # done, and yet it still fits: not for ever, unless it knows its own end
                    failed[move] = failed.get(move, 0) + 0.5
            except Gap as e:
                if not gone():
                    failed[move], last = failed.get(move, 0) + 1, f"move {move}: {str(e)[:300]}"
                    self.log.append("  " + last)
            self.wait(0.5)
        self.visited.add(start)
        self.log.append(f"  finished: the game went on to {self.scene}")
        return self.scene

    def on_the_scene(self) -> bool:
        return any("player" in t["groups"] or t["name"].lower() == "player" for t in self.now["things"])

    def said(self) -> list[tuple]:
        """What is on the screen but for the signs that stay there: (place in the scene, text)."""
        return [x for t in self.now["texts"] if (x := (t.get("path"), t["text"])) not in self.signs]

    def dismiss(self, seconds: float = 40) -> list[str]:
        """Goes through what a scene opens with, until pressing on brings nothing new. Returns what was said."""
        go_on = next((a for w in ("dialogue_next", "next", "advance", "accept", "interact") for a in self.now["controls"] if w in a.lower()), None)
        said, still, end = [], 0, self.seconds + seconds
        # a sentence on the screen may take a while before it can be passed; a few words are more likely signs that stay
        while go_on and (new := self.said()) and still < (5 if any(len(t) > 24 and " " in t.strip() for _, t in new) else 2) and self.seconds < end:
            before, boxes = self.texts, {box for box, _ in new}
            self.press(go_on)
            self.wait(0.6)
            said += [t for t in before if t not in self.texts and t not in said]
            still = still + 1 if self.texts == before else 0
            closed = lambda: set(self.said()) < set(new) or not self.said() or not boxes & {t.get("path") for t in self.now["texts"]}
            if closed():                            # pressing on would begin the same talk again
                self.wait(0.6)
                if closed():
                    self.signs.update((box, t) for box, t in self.said() if len(t) <= 24)       # what is back on the screen now, such as which key does what
                    break
        return said

    def face(self, target: str) -> None:
        """Turns the player to a thing with a short step towards it."""
        (x, y), (a, b) = self.me["at"], self.value(target, "global_position")
        way = ("right" if a > x else "left") if abs(a - x) >= abs(b - y) else ("down" if b > y else "up")
        self.hold({self.way(way)})
        self.wait(0.12)
        self.hold(set())
        self.wait(0.1)

    def use(self, target: str, action: str = "interact", until=None) -> list[str]:
        """Goes up to a thing, faces it and uses it, from another side if it does not answer. Returns what was said.
        until: a test of the bot; an answer after which it is not true came from something else close by, so it tries the next side."""
        at = self.value(target, "global_position")
        if at is None:
            if until and until(self):
                return []
            raise Gap(f"{target.rpartition('/')[2]} is not there")
        (x, y), trouble = at, None
        for dx, dy in ((-60, 0), (60, 0), (0, 60), (0, -60)):
            start, before = self.scene, self.texts
            try:
                self.walk_to((x + dx, y + dy), near=14, seconds=40)
            except Gap as e:
                trouble = e
                if self.scene != start:
                    return []
                if apart(self.me, {"at": [x, y]}) > 110:
                    continue
            if self.value(target, "global_position") is None:       # to come close was enough
                return self.dismiss()
            self.face(target)
            self.press(action)
            self.wait(0.8)
            if self.scene != start or not self.on_the_scene() or any(t not in before for t in self.texts):
                said = self.dismiss()
                if until and self.scene == start and self.on_the_scene():
                    self.wait(2)
                    if self.scene == start and self.on_the_scene() and not until(self):
                        trouble = Gap(f"{target.rpartition('/')[2]}: something else answered: {'; '.join(said)[:120]}")
                        continue
                return said
            at = self.me["at"]                  # held fast: it answers without words
            self.hold({self.way("left" if dx < 0 else "right")})
            self.wait(0.2)
            self.hold(set())
            if self.me["at"] == at:
                self.wait(2)
                return self.dismiss()
        raise trouble or Gap(f"{target.rpartition('/')[2]} does not answer to {action}")

    def talk(self, action: str = "interact", seconds: float = 30) -> list[str]:
        """Starts a talk and goes through it to its end. Returns what was said."""
        end, before = self.seconds + seconds, None
        while before != (before := set(self.texts)) and self.seconds < end:      # what comes up by itself was not said
            self.wait(0.7)
        said: list[str] = []
        self.press(action)
        self.wait(0.5)
        while new := [t for t in self.texts if t not in before]:
            said += [t for t in new if t not in said]
            if self.seconds > end:
                raise Gap(f"the talk did not end in {seconds:g} s. The screen says: {self.reads()}")
            self.press("dialogue_next" if "dialogue_next" in self.now["controls"] else action)
            self.wait(0.4)
        return said

    # ---- what has to be so

    def until(self, test, what: str, seconds: float = 5) -> dict:
        """Lets the game go on until test(bot) is true."""
        end = self.seconds + seconds
        while not test(self):
            if self.seconds >= end:
                raise Gap(f"{what}: not so after {seconds:g} s. The screen says: {self.reads()}")
            self.on(4)
        return self.now

    def expect_text(self, text: str, seconds: float = 5) -> dict:
        return self.until(lambda b: any(text.lower() in t.lower() for t in b.texts), f"expected to read {text!r}", seconds)

    def expect_scene(self, scene: str, seconds: float = 10) -> dict:
        return self.until(lambda b: scene in b.scene, f"expected to get to {scene}", seconds)

    def expect(self, ok: bool, what: str) -> None:
        if not ok:
            raise Gap(f"expected: {what}. The screen says: {self.reads()}")

    def reads(self) -> str: return "; ".join(repr(t[:80]) for t in self.texts[:15]) or "nothing"

    # ---- seeing

    def shot(self, name: str) -> Path:
        self.ask(["shot", name])
        return self.folder / name

    def spot(self) -> dict:
        """Where on the game's axes of change it is now: the time of day, the season, how far the story is."""
        return dict(zip(self.axes, self.ask(*(["axis", a["of"], a["value"]] for a in self.axes.values())))) if self.axes else {}

    def see(self, name: str) -> list[dict]:
        """Compares the screen, as the player sees it, with how it looked when it was accepted at the same spot on the game's axes. What
        moves by itself is left out. A second picture without light and weather tells whether a thing or an effect changed; and at a spot not
        seen before only that one is compared. A change does not end the routine; it is told, with the files that draw what changed."""
        import look_cv
        now: dict = {"picture": name, "shots": [], "calm": [], "moods": [], "spot": self.spot(), "found": []}
        for n in range(SHOTS):
            now["shots"].append(self.shot(f"{name}.{n}.png"))
            now["moods"] = sorted({*now["moods"], *self.ask(["calm", f"{name}.calm.{n}.png"])[0]})
            now["calm"].append(self.folder / f"{name}.calm.{n}.png")
            self.on(13 + 4 * n)                 # not in step with an animation
        self.changes.append(now)
        kept = [{**json.loads(f.read_text("utf-8")), "folder": f.parent} for f in (self.seen / self.name / name).glob("*/spot.json")]
        if not kept:
            now["state"] = "new"
            return []
        best = min(kept, key=lambda k: away(k["spot"], now["spot"], self.axes))
        same = away(best["spot"], now["spot"], self.axes) <= 1
        pictures = lambda kind: [str(f) for f in sorted(best["folder"].glob(f"{kind}.*.png"))]
        drawn = self.ask(["drawn"])[0]
        things = [{"box": b, "kind": kind, "by": owner(b, drawn)} for b, kind in look_cv.changed(pictures("calm"), list(map(str, now["calm"]))) if kind != "light"]
        if same:
            for b, kind in look_cv.changed(pictures("shot"), list(map(str, now["shots"]))):
                thing = kind != "light" and any(over(b, t["box"]) for t in things)
                now["found"].append({"box": b, "kind": kind if thing or kind == "light" else "effect", "by": owner(b, drawn) if thing else None})
            now["gone"], now["came"] = (sorted({*x} - {*y}) for x, y in ((best["moods"], now["moods"]), (now["moods"], best["moods"])))
        else:
            now["found"] = things
        now["state"], now["was"] = "same" if same else "elsewhere", best["spot"]
        if now["found"]:
            now["both"] = self.folder / f"{name}.changed.jpg"
            kind = "shot" if same else "calm"
            look_cv.show(pictures(kind)[0], str(now[kind + "s" if same else kind][0]), [x["box"] for x in now["found"]], str(now["both"]))
        return now["found"]


def away(a: dict, b: dict, axes: dict) -> float:
    """How far apart two spots are on the axis they differ in most; up to 1 counts as the same."""
    far = 0.0
    for name, axis in axes.items():
        x, y = a.get(name), b.get(name)
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and not isinstance(x, bool):
            d = abs(x - y)
            if around := axis.get("around"):
                d = min(d % around, -d % around)
            far = max(far, d / axis["near"] if axis.get("near") else d and 2 + d)
        elif x != y:
            far = max(far, 1000.0)
    return far


def at_spot(spot: dict) -> str:
    return ", ".join(f"{k} {round(v, 1) if isinstance(v, float) else v}" for k, v in spot.items())


def over(a: list, b: list) -> bool: return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def apart(a: dict, b: dict) -> float: return math.dist(a["at"], b["at"])


def place(at: list[float]) -> str: return f"({at[0]:.0f}, {at[1]:.0f})"


def owner(box: list[int], drawn: list[dict]) -> dict | None:
    """What a changed place in the picture belongs to: the drawn thing that fits it best, the uppermost if two do."""
    x, y, w, h = box
    best, score = None, 0.0
    for d in drawn:
        a, b, c, e = d["box"]
        both = max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + e) - max(y, b))
        if both and (s := both / (w * h + c * e - both)) >= score:
            best, score = d, s
    return best


# ---- a run

def run(root: Path, name: str, do, scene: str = "", seconds: int = 120, save: str = "", watched: bool = False, hold: dict | None = None, blind: bool = False, trap: str = "") -> dict:
    """Starts the game, gives do(bot) the controls and tells how it went. hold: {node: {property: value}}, set before the node is ready.
    blind: without a window or pictures, which spares the graphics card when many run at once."""
    folder = Path(tempfile.mkdtemp(prefix="playtest-"))
    if hold:
        (folder / "hold.json").write_text(json.dumps(hold), "utf-8")
    out = {"name": name, "gap": "", "changes": [], "folder": folder, "played": 0.0, "log": [], "engine": []}
    begun = time.time()
    first = before(root, scene) if scene else []
    with play.ready(root, not save, seconds, save or f"bot-{name}"[:40], "", scene) as (exe, user, _, _, scene), socket.create_server(("127.0.0.1", 0)) as wait:
        wait.settimeout(40)
        with (folder / "game.log").open("wb") as log:
            p = subprocess.Popen([exe, "--path", str(root), *(["--headless"] if blind and not watched else ["--windowed", "--position", "80,80" if watched else "-20000,-20000"]), "--audio-driver", "Dummy", "--fixed-fps", str(FPS),
                                  "--disable-vsync", "--script", str(SCRIPT), "--", str(wait.getsockname()[1]), str(folder), *(["res://" + (first or [scene])[0]] if scene else [])],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=play.apart(user), start_new_session=play.os.name != "nt")
            bot = None
            try:
                link, _ = wait.accept()
                link.settimeout(seconds)
                with link:
                    bot = Bot(link, folder, name, seen(root), watched, game_axes(root))
                    try:
                        bot.root = root
                        if trap:
                            script, _, what = trap.rpartition(":")
                            bot.trap = {"script": script, "what": what, "of": [], "look": 0, "were": {}, "way": []}
                        bot.moves = {f.stem: routine(f, "do") for f in sorted((root / ".game/moves").glob("*.py"))}
                        learn_first(bot, root, first, scene)
                        do(bot)
                        held = bot.ask(["held"])[0] if hold else []
                        if lost := [x for n, v in (hold or {}).items() for w in v if (x := f"{n}.{w}") not in held]:
                            raise Gap(f"nothing in the game to hold: {', '.join(lost)}")
                    except TimeoutError:
                        raise
                    except Exception as e:                          # also a mistake in a routine or move: a gap to repair, not the end of the run
                        if not isinstance(e, Gap):
                            e = Gap(f"an error in the routine or move: {type(e).__name__}: {e}").with_traceback(e.__traceback__)
                        at = next((f"{Path(f.filename).name} line {f.lineno}: {f.line}" for f in reversed(traceback.extract_tb(e.__traceback__)) if ".game" in f.filename), "")
                        out["gap"], out["at"] = str(e), at
                        try:
                            me = bot.me
                            by = [t for t in bot.things("") if t["groups"] and not t["path"].startswith(me["path"])][:5]
                            out["gap"] += f"\n  the player is at {place(me['at'])}; near: " + ", ".join(f"{t['name']} {round(apart(t, me))} away" for t in by)
                        except Gap:
                            pass
                        try:
                            if not blind or watched:
                                out["shot"] = bot.shot("gap.png")
                        except Gap:
                            pass
            except TimeoutError:
                out["gap"] = f"the game did not start, or did not answer for {seconds} s"
            except Gap as e:                    # before there was anything to play
                out["gap"] = str(e)
            finally:
                if bot:
                    out.update(changes=bot.changes, played=bot.seconds, log=bot.log, found=bot.found)
                if p.poll() is None:
                    try:
                        p.wait(3)
                    except subprocess.TimeoutExpired:
                        play.stop(p)
        out["engine"] = [x for x in play.troubles((folder / "game.log").read_text("utf-8", "replace")) if "leaked at exit" not in x and "still in use at exit" not in x]
    return {**out, "took": time.time() - begun}


def order(root: Path) -> dict:
    """What the game tells of the order of its scenes, in .game/order.py; before(scene), and GO, the autoload and method that change the scene."""
    f = root / ".game/order.py"
    space: dict = {"__file__": str(f), "__name__": "order"}
    if f.is_file():
        exec(compile(f.read_text("utf-8"), str(f), "exec"), space)
    return space


def before(root: Path, scene: str) -> list[str]:
    """The earlier scenes where a player learns something that this one needs, and that a start right at it would not give."""
    find = order(root).get("before")
    return list(find(scene.removeprefix("res://"))) if find else []


def learn_first(bot: Bot, root: Path, scenes: list[str], then: str) -> None:
    """Plays the scenes that teach what is needed, and goes on to the one that is asked for."""
    for i, scene in enumerate(scenes):
        own = root / ".game/routines" / f"finish_{Path(scene).stem}.py"
        for again in (True, True, False):       # it is not what is being tested: bad luck there gets another try
            try:
                r = routine(own) if own.is_file() else {}
                (r.get("learn") or r.get("play") or Bot.finish)(bot)        # learn(bot), if it has one: only what teaches, not the whole level
                break
            except Gap as e:
                if not again:
                    raise Gap(f"in {scene}, played first for what a player learns there: {e}") from e
                bot.log.append(f"  once more from the start of {Path(scene).stem}: {str(e)[:150]}")
                bot.hold(set())
                bot.ask(["go", "res://" + scene, []])
                bot.on(2)
                bot.until(lambda b: b.scene == scene, f"the game to be in {scene}", 10)
        bot.hold(set())
        bot.log.append(f"  played {Path(scene).stem} first, for what a player learns there ({bot.seconds:.0f} s)")
        go = [*scenes, then.removeprefix("res://")][i + 1]
        bot.until(lambda b: b.scene, "a scene to be there", 10)
        bot.ask(["go", "res://" + go, list(order(root).get("GO", ()))])
        bot.on(2)
        bot.until(lambda b: b.scene == go, f"the game to be in {go}", 10)


def seen(root: Path) -> Path:
    """Where the accepted pictures are: on this computer, as another one's graphics card draws a little differently."""
    return play.home(root) / "seen"


def game_axes(root: Path) -> dict:
    """What changes in this game by design, from .game/axes.json: {"time of day": {"of": node, "value": property, "near": 0.4, "around": 24,
    "set": {node: {property: "{}"}}}}. near: how far apart still looks the same; around: where it starts again; set: for --at."""
    f = root / ".game/axes.json"
    return json.loads(f.read_text("utf-8")) if f.exists() else {}


def put_at(axes: dict, wanted: list[str]) -> dict:
    """What to hold so that the game starts at a spot, given as ["time of day=22"]."""
    hold: dict = {}
    for name, _, value in (w.partition("=") for w in wanted):
        if not axes.get(name, {}).get("set"):
            sys.exit(f"no axis {name!r} with a set in .game/axes.json; there is {', '.join(axes) or 'none'}")
        try:
            value = json.loads(value)
        except ValueError:
            pass
        for node, props in axes[name]["set"].items():
            hold.setdefault(node, {}).update({k: value if v == "{}" else v for k, v in props.items()})
    return hold


def keep(root: Path, name: str, c: dict, axes: dict) -> None:
    """Accepts a picture for its spot; those of other spots stay."""
    if c["state"] == "same" and not c["found"]:
        return
    folder = seen(root) / name / c["picture"]
    for f in list(folder.glob("*/spot.json")):
        if away(json.loads(f.read_text("utf-8"))["spot"], c["spot"], axes) <= 1:
            shutil.rmtree(f.parent)
    to = folder / f"{time.time_ns():x}"
    to.mkdir(parents=True)
    for kind, files in (("shot", c["shots"]), ("calm", c["calm"])):
        for n, f in enumerate(files):
            shutil.copy2(f, to / f"{kind}.{n}.png")
    (to / "spot.json").write_text(json.dumps({"spot": c["spot"], "moods": c["moods"]}), "utf-8")


def routine(f: Path, what: str = "play") -> dict:
    """The routine in a file: its doc, scene, moment, hold and play. Or a move: its doc, when and do."""
    space: dict = {"__file__": str(f), "Gap": Gap, "math": math}
    exec(compile(f.read_text("utf-8"), str(f), "exec"), space)
    if not callable(space.get(what)):
        raise ValueError(f"{f.name} has no {what}(bot)")
    return space


def expected(text: str) -> set[str]:
    """What a routine says has to be so. If this changes, it no longer checks the same thing."""
    return {ast.unparse(n) for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and (n.func.attr.startswith("expect") or n.func.attr in ("until", "see"))}


def loosened(root: Path, f: Path) -> set[str]:
    """What the routine expected in the last commit and does not any more: a repair may change the way, not what has to be so."""
    old = subprocess.run(["git", "show", f"HEAD:./{f.relative_to(root).as_posix()}"], cwd=root, capture_output=True, text=True, encoding="utf-8")
    return expected(old.stdout) - expected(f.read_text("utf-8")) if old.returncode == 0 else set()


def told(r: dict) -> str:
    """How a run went, short enough to give to a model."""
    out = [f"{'GAP' if r['gap'] else 'ok '} {r['name']}  (played {r['played']:.0f} s in {r['took']:.0f} s)"]
    if r["gap"]:
        out += [f"  {r['gap']}"] + ([f"  at {r['at']}"] if r.get("at") else []) + ([f"  picture: {r['shot']}"] if r.get("shot") else [])
    for c in r["changes"]:
        if c["state"] == "new":
            out.append(f"  picture {c['picture']} is new: --accept keeps it")
            continue
        if c["state"] == "elsewhere":
            out.append(f"  picture {c['picture']} was not seen before at {at_spot(c['spot'])}: --accept keeps it. Light and effects are not judged; the things in it "
                       + ("differ from" if c["found"] else "are as") + f" at {at_spot(c['was'])}")
        if not c["found"]:
            continue
        out.append(f"  LOOKS DIFFERENT at {c['picture']}: {c['both']}")
        for x in [x for x in c["found"] if x["kind"] in ("shape", "colour")][:6]:
            by = x["by"]
            out.append(("    colour only," if x["kind"] == "colour" else "   ") + f" at {x['box']}: " + (f"{by['path'].rpartition('/')[2]}, made by {', '.join(by['made_by'])}" if by else "nothing the bot knows"))
        if any(x["kind"] == "light" for x in c["found"]):
            out.append("    the light or colour of the whole picture")
        if some := [x["box"] for x in c["found"] if x["kind"] == "effect"]:
            out.append(f"    light, weather or another effect, not the things under it, at {', '.join(map(str, some[:4]))}")
        for what, names in (("no longer there", c.get("gone")), ("not there before", c.get("came"))):
            if names:
                out.append(f"    effects {what}: {', '.join(names[:6])}")
    return "\n".join(out + r["log"] + [f"  engine: {x.strip()[:300]}" for x in r["engine"][:4]])


PEOPLE = ("interact", "talk", "use", "action", "accept", "examine", "pick")       # controls and things a player goes to
THINGS = (*PEOPLE, "door", "chest", "sign", "lever", "portal", "teleport", "collect", "shop", "npc")
ATTACKS = ("attack", "throw", "shoot", "fire", "hit", "swing", "slash", "repel", "bomb")
ENEMIES = ("enemy", "enemies", "monster", "guard", "boss", "foe", "hostile")
WALKING = ("move", "aim", "left", "right", "up", "down", "pause", "skip", "tab", "run", "undo", "reset")


def like(t: dict, words: tuple) -> bool:
    return any(w in x.lower() for w in words for x in (t["name"], *t["groups"], *t["made_by"][:1]))


def roam(bot: Bot, everything: bool = False, most: int = 12) -> None:
    """As a curious player: goes to the nearest one, creature or thing to use, that it has not been to, uses the control for that once, hears
    a talk once and goes on; attacks only enemies. With everything: every control on every body in sight, as a tester."""
    controls = {bot.keys_of(a): a for a in reversed(bot.now["controls"]) if not any(w in a.lower() for w in WALKING)}      # one for a key
    use = next((a for w in PEOPLE for a in bot.now["controls"] if w in a.lower()), None)
    attack = next((a for a in bot.now["controls"] if any(w in a.lower() for w in ATTACKS)), None)
    met, heard = set(), set()

    def whose(t: dict) -> str:
        """A person and the area around them in which they can be talked to are one."""
        return t.get("of", t["path"])

    bot.wait(2)
    if opening := bot.dismiss():
        heard |= set(opening)
        bot.log.append("  it opens with: " + "; ".join(repr(x[:160]) for x in opening[:20]))
    bot.shot("opened.png")
    if not bot.on_the_scene():
        bot.log.append("  there is no player to walk with: " + bot.reads()[:300])
        return
    tried: set[str] = set()
    while move := next((n for n, m in bot.moves.items() if n not in tried and "when" in m and m["when"](bot)), None):
        tried.add(move)
        scene = bot.scene
        try:
            bot.do(move)
            bot.log.append(f"  move {move}: done" + (f", and on to {bot.scene}" if bot.scene != scene else ""))
            bot.found.append({"move": move, "thing": move, "action": "", "scene": scene, "to": bot.scene if bot.scene != scene else "", "said": []})
        except Gap as e:
            bot.log.append(f"  move {move}: {str(e)[:300]}")
        if bot.scene != scene:
            return
        heard |= set(bot.dismiss())
        if not bot.on_the_scene():
            return
    for _ in range(most):
        bodies = [t for t in bot.things("") if t["class"].endswith("Body2D") or t["class"] == "Area2D"]
        near = [t for t in bodies if not t["path"].startswith(bot.me["path"]) and whose(t) not in met
                and (bot.on_screen(t) if everything else t["class"] == "CharacterBody2D" or like(t, THINGS))]
        if not near:
            break
        t, scene = near[0], bot.scene
        met.add(whose(t))
        t = {**t, "name": whose(t).rpartition("/")[2]}
        try:
            bot.walk_to(t["path"], near=90, seconds=12)
        except Gap as e:
            bot.log.append(f"  {t['name']}: {str(e)[:120]}")
            if bot.scene != scene:
                bot.found.append({"thing": t["name"], "action": "", "scene": scene, "to": bot.scene, "said": []})
                return
            continue
        for a in controls.values() if everything else filter(None, [attack if like(t, ENEMIES) else use]):
            bot.wait(0.5)
            heard |= set(bot.texts)             # it was there without pressing anything
            try:
                said = bot.talk(a, 20)
            except Gap as e:
                bot.log.append(f"  {t['name']}: {a} -> {str(e)[:150]}")
                return
            if bot.scene != scene or set(said) - heard:
                heard |= set(said)
                bot.found.append({"thing": t["name"], "action": a, "scene": scene, "to": bot.scene if bot.scene != scene else "", "said": said})
                bot.log.append(f"  {t['name']} ({', '.join(t['made_by'][:1])}): {a} -> " + (f"scene {bot.scene}" if bot.scene != scene else "; ".join(repr(x[:160]) for x in said[:12])))
            if bot.scene != scene:
                return


def written(x: dict) -> tuple[str, str]:
    """A routine for something roaming found: (name, text)."""
    say = lambda t: json.dumps(t, ensure_ascii=False)
    name = re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", f"{x['action'] or 'go_to'}_{x['thing']}").lower()).strip("_")[:40]
    line = max(x["said"], key=len, default="")
    rows = [f'"""{(x["action"] or "go to").capitalize()} with {x["thing"]}, as the bot found it"""', f'scene = {say(x["scene"].removeprefix("res://"))}', "", "", "def play(bot):",
            f'    bot.walk_to({say(x["thing"])}, near=90)']
    if x.get("move"):
        rows.insert(-1, "    bot.dismiss()")
    if x.get("move"):
        rows[-1] = f'    bot.do({say(x["move"])})'
        rows += [f'    bot.expect_scene({say(x["to"].removeprefix("res://"))})'] * bool(x["to"])
    elif x["to"]:
        rows += [f'    bot.press({say(x["action"])})'] * bool(x["action"]) + [f'    bot.expect_scene({say(x["to"].removeprefix("res://"))})']
    else:
        rows += [f'    said = bot.talk({say(x["action"])})', f'    bot.expect({say(line[:80])} in " ".join(said), {say("to hear: " + line[:80])})']
    return name, "\n".join(rows) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Plays the routines in .game/routines/ and tells what it could not do and what looks different.")
    ap.add_argument("project")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--accept", action="store_true", help="keep this run's pictures as what the game should look like")
    ap.add_argument("--roam", metavar="SCENE", help="play this scene as a curious player; \"\" for where the game starts")
    ap.add_argument("--finish", action="append", metavar="SCENE", help="play this scene until the game itself goes on to the next one")
    ap.add_argument("--write", action="store_true", help="with --roam: write what it finds as routines")
    ap.add_argument("--everything", action="store_true", help="with --roam: every control on everything, as a tester")
    ap.add_argument("--watch", action="store_true", help="play at the speed of the game, to watch it")
    ap.add_argument("--at", action="append", default=[], metavar="AXIS=VALUE", help="start at a spot on one of the game's axes, such as \"time of day=22\"")
    ap.add_argument("--when-changes", default="", metavar="SCRIPT.gd:VALUE", help="say what the bot was doing each time this value of the game changed, such as player.gd:health")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(a.project).resolve()
    if a.when_changes and not re.fullmatch(r"[\w./-]+\.gd:\w+", a.when_changes):
        ap.error("--when-changes needs a script and a value of it, such as player.gd:health")
    if a.roam is not None:
        print(told(r := run(root, "roam", lambda b: roam(b, a.everything), a.roam, watched=a.watch)))
        for name, text in map(written, r.get("found", []) if a.write else []):
            f = root / ".game/routines" / f"{name}.py"
            if f.exists():
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, "utf-8", newline="\n")
            again = run(root, name, (r := routine(f))["play"], r["scene"], hold=r.get("hold"))
            if again["gap"]:                    # it happened once, for a reason the bot did not see
                f.unlink()
            print(f"  not kept, as it did not happen again: {name}" if again["gap"] else f"  written, and played again: {f.relative_to(root).as_posix()}")
        return 0
    if a.finish:
        with ThreadPoolExecutor(max(1, a.jobs)) as pool:
            results = list(pool.map(lambda s: run(root, "finish-" + re.sub(r"\W+", "_", s.removesuffix(".tscn"))[-30:], Bot.finish, s, seconds=1500, watched=a.watch, trap=a.when_changes), a.finish))
        print("\n".join(map(told, results)))
        return any(r["gap"] for r in results)
    files = {f.stem: f for f in sorted((root / ".game/routines").glob("*.py"))}
    if wrong := [n for n in a.names if n not in files] or ([] if files else ["any"]):
        sys.exit(f"no routine {', '.join(wrong)} in .game/routines/; there is {', '.join(files) or 'none'}")

    axes = game_axes(root)
    put = put_at(axes, a.at)

    def one(name: str) -> dict:
        try:
            r = routine(files[name])
        except Exception as e:
            return {"name": name, "gap": f"the routine cannot be read: {type(e).__name__}: {e}", "changes": [], "played": 0, "took": 0, "log": [], "engine": []}
        try:
            return run(root, name, r["play"], r.get("scene", ""), watched=a.watch, hold={**r.get("hold", {}), **put}, trap=a.when_changes)
        except play.CannotPlay as e:
            return {"name": name, "gap": str(e), "changes": [], "played": 0, "took": 0, "log": [], "engine": []}
    with ThreadPoolExecutor(max(1, a.jobs)) as pool:
        results = list(pool.map(one, a.names or files))
    for r in results:
        print(told(r))
        if lost := loosened(root, files[r["name"]]):
            print(f"  NO LONGER EXPECTED, compared with the last commit: {'; '.join(sorted(lost))}")
        if a.accept and not r["gap"] and r["changes"]:
            for c in r["changes"]:
                keep(root, r["name"], c, axes)
    return any(r["gap"] for r in results)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except play.CannotPlay as e:
        sys.exit(f"cannot play: {e}")
