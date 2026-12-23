"""A playtester that costs no tokens: routines in Python play the game, OpenCV sees what looks different, and a model is only needed
for what neither can do. What it then finds out is written down as a routine, so it is paid for once.

    uv run --no-project --python 3.12 --with opencv-python-headless bot.py PROJECT [NAME...]     plays the routines, or those named
        --accept        keeps the pictures of this run as what the game should look like
        --roam SCENE    no routine: plays a scene as a curious player would, and tells what happened; with --write it writes each
                        find as a routine, for no tokens
        --everything    with --roam: tries every control on everything instead, as a tester would. Odd to watch, finds odd things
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

    def __init__(self, link: socket.socket, folder: Path, name: str, seen: Path, watched: bool = False):
        self.link, self.folder, self.name, self.seen, self.watched = link, folder, name, seen, watched
        self.rows = link.makefile("r", encoding="utf-8")
        self.frames, self.held, self.log, self.changes, self.now = 0, set(), [], [], {}
        self.found: list[dict] = []         # what roaming found, for a routine
        self.gaps_picture: Path | None = None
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
        return json.loads(row)

    def on(self, frames: int) -> dict:
        """Lets the game go on, and returns what there is then."""
        self.frames += max(1, frames)
        *_, self.now = self.ask(["frames", max(1, frames)], ["state"])
        return self.now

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
        """What the game knows of a thing right now, by the name of its property, such as velocity or state."""
        return self.ask(["value", self.thing(name)["path"], what])[0]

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

    def walk_to(self, target: str | tuple[float, float], near: float = 80, seconds: float = 30, unless=None) -> dict:
        """Walks to a thing, or a place in the world, around what is in the way. unless: a test of the bot; while it is true,
        the player stands still, such as while a guard looks this way. In it, use value(), as the rest is read only now and then."""
        end, stuck, last, route, at_step = self.seconds + seconds, 0, None, [], 0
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
                if not route or at_step % 20 == 0:
                    route = self.route(here, goal, near)
                at_step += 1
                while len(route) > 1 and math.dist(here, route[0]) < CELL * 0.6:
                    route.pop(0)
                dx, dy = (route[0][0] - here[0], route[0][1] - here[1]) if route else (goal[0] - here[0], goal[1] - here[1])
                self.hold({ways[n] for n, go in (("left", dx < -5), ("right", dx > 5), ("up", dy < -5), ("down", dy > 5)) if go})
                self.frames += 3            # only where the two are, as asking for all there is takes far longer than playing
                _, where = self.ask(["frames", 3], ["at", *paths])
                if where[0] is None or where[-1] is None:
                    self.on(2)
                    raise Gap(f"walking to {target}: {'the player' if where[0] is None else 'it'} is gone, the scene is {self.scene}")
                here, goal = where[0], where[1] if len(where) > 1 else goal
                stuck = stuck + 1 if last and math.dist(last, here) < 0.5 else 0
                last = here
                if stuck > 40:
                    raise Gap(f"walking to {target}: stuck at {place(last)}, {round(math.dist(last, goal))} away from it")
        finally:
            if self.held:
                try:
                    self.hold(set())
                    self.on(1)
                except Gap:
                    pass
        raise Gap(f"walking to {target}: not there after {seconds:g} s, at {place(self.me['at'])}, {round(math.dist(self.me['at'], goal))} away from it")

    def route(self, here: list[float], goal: list[float], near: float) -> list[tuple[float, float]]:
        """A way through the cells the player's body fits in; to the nearest one that can be reached if the goal cannot."""
        reach = min(60, max(12, round(math.dist(here, goal) / CELL) + 10))
        rows = self.ask(["grid", self.me["path"], *here, reach, CELL])[0]
        if not rows:
            return []
        aim = ((goal[0] - here[0]) / CELL + reach, (goal[1] - here[1]) / CELL + reach)
        start, best = (reach, reach), (math.dist((reach, reach), aim), (reach, reach))
        came, cost, todo = {start: None}, {start: 0.0}, [(best[0], start)]
        while todo:
            _, at = heapq.heappop(todo)
            if (d := math.dist(at, aim)) < best[0]:
                best = (d, at)
            if d * CELL <= near * 0.7:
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
            out.append((here[0] + (at[0] - reach) * CELL, here[1] + (at[1] - reach) * CELL))
            at = came[at]
        return out[::-1]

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

    def shot(self, name: str, calm: bool = False) -> Path:
        """The screen in a file. calm: without light, weather and particles, which are there or not for no fault of anyone's."""
        self.ask(["calm" if calm else "shot", name])
        return self.folder / name

    def see(self, name: str) -> list[dict]:
        """Compares the screen with how it looked when it was accepted. What moves by itself is left out. A change does not end
        the routine; it is told, with the files that draw what changed."""
        import look_cv
        shots = []
        for n in range(SHOTS):
            shots.append(self.shot(f"{name}.{n}.png", calm=True))
            self.on(13 + 4 * n)                 # not in step with an animation
        kept = sorted((self.seen / self.name).glob(f"*/{name}.[0-9].png"))
        if not kept:
            self.changes.append({"picture": name, "new": True, "shots": shots})
            return []
        changes = look_cv.changed([str(f) for f in kept], [str(f) for f in shots])
        boxes = [b for b, _ in changes]
        drawn = self.ask(["drawn"])[0]
        found = [{"box": b, "kind": kind, "by": None if kind == "light" else owner(b, drawn)} for b, kind in changes]
        if found:
            both = self.folder / f"{name}.changed.jpg"
            look_cv.show(str(kept[0]), str(shots[0]), boxes, str(both))
            self.changes.append({"picture": name, "new": False, "shots": shots, "found": found, "both": both})
        return found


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

def run(root: Path, name: str, do, scene: str = "", seconds: int = 120, save: str = "", watched: bool = False, hold: dict | None = None) -> dict:
    """Starts the game, gives do(bot) the controls and tells how it went. hold: {node: {property: value}}, set before the node is ready."""
    folder = Path(tempfile.mkdtemp(prefix="playtest-"))
    if hold:
        (folder / "hold.json").write_text(json.dumps(hold), "utf-8")
    out = {"name": name, "gap": "", "changes": [], "folder": folder, "played": 0.0, "log": [], "engine": []}
    begun = time.time()
    with play.ready(root, not save, seconds, save or f"bot-{name}"[:40], "", scene) as (exe, user, _, _, scene), socket.create_server(("127.0.0.1", 0)) as wait:
        wait.settimeout(40)
        with (folder / "game.log").open("wb") as log:
            p = subprocess.Popen([exe, "--path", str(root), "--windowed", "--position", "80,80" if watched else "-20000,-20000", "--audio-driver", "Dummy", "--fixed-fps", str(FPS),
                                  "--disable-vsync", "--script", str(SCRIPT), "--", str(wait.getsockname()[1]), str(folder), *(["res://" + scene] if scene else [])],
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=play.apart(user), start_new_session=play.os.name != "nt")
            bot = None
            try:
                link, _ = wait.accept()
                link.settimeout(seconds)
                with link:
                    bot = Bot(link, folder, name, seen(root), watched)
                    try:
                        do(bot)
                        held = bot.ask(["held"])[0] if hold else []
                        if lost := [x for n, v in (hold or {}).items() for w in v if (x := f"{n}.{w}") not in held]:
                            raise Gap(f"nothing in the game to hold: {', '.join(lost)}")
                    except Gap as e:
                        at = next((f"{Path(f.filename).name} line {f.lineno}: {f.line}" for f in reversed(traceback.extract_tb(e.__traceback__)) if ".game" in f.filename), "")
                        out["gap"], out["at"] = str(e), at
                        try:
                            me = bot.me
                            by = [t for t in bot.things("") if t["groups"] and not t["path"].startswith(me["path"])][:5]
                            out["gap"] += f"\n  the player is at {place(me['at'])}; near: " + ", ".join(f"{t['name']} {round(apart(t, me))} away" for t in by)
                        except Gap:
                            pass
                        try:
                            out["shot"] = bot.shot("gap.png")
                        except Gap:
                            pass
            except TimeoutError:
                out["gap"] = f"the game did not start, or did not answer for {seconds} s"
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


def seen(root: Path) -> Path:
    """Where the accepted pictures are: on this computer, as another one's graphics card draws a little differently."""
    return play.home(root) / "seen"


def routine(f: Path) -> dict:
    """The routine in a file: its doc, scene, moment, hold and play."""
    space: dict = {"__file__": str(f), "Gap": Gap, "math": math}
    exec(compile(f.read_text("utf-8"), str(f), "exec"), space)
    if not callable(space.get("play")):
        raise ValueError("it has no play(bot)")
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
        if c["new"]:
            out.append(f"  picture {c['picture']} is new: --accept keeps it")
            continue
        out.append(f"  LOOKS DIFFERENT at {c['picture']}: {c['both']}")
        for x in c["found"][:6]:
            by = x["by"]
            if x["kind"] == "light":
                out.append("    the light or colour of the whole picture, not the shapes in it")
                continue
            out.append(("    colour only," if x["kind"] == "colour" else "   ") + f" at {x['box']}: " + (f"{by['path'].rpartition('/')[2]}, made by {', '.join(by['made_by'])}" if by else "nothing the bot knows"))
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
    met, heard, me = set(), set(), bot.me["path"]

    def whose(t: dict) -> str:
        """A person and the area around them in which they can be talked to are one."""
        up = [x["path"] for x in bot.now["things"] if x["class"].endswith("Body2D") and t["path"].startswith(x["path"] + "/")]
        return min(up, key=len, default=t["path"])

    for _ in range(most):
        bodies = [t for t in bot.things("") if t["class"].endswith("Body2D") or t["class"] == "Area2D"]
        near = [t for t in bodies if not t["path"].startswith(me) and whose(t) not in met
                and (bot.on_screen(t) if everything else t["class"] == "CharacterBody2D" or like(t, THINGS))]
        if not near:
            break
        t, scene = near[0], bot.scene
        met.add(whose(t))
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
                bot.log.append(f"  {t['name']} ({', '.join(t['made_by'][:1])}): {a} -> " + (f"scene {bot.scene}" if bot.scene != scene else "; ".join(repr(x[:70]) for x in said[:4])))
            if bot.scene != scene:
                return


def written(x: dict) -> tuple[str, str]:
    """A routine for something roaming found: (name, text)."""
    say = lambda t: json.dumps(t, ensure_ascii=False)
    name = re.sub(r"[^a-z0-9]+", "_", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", f"{x['action'] or 'go_to'}_{x['thing']}").lower()).strip("_")[:40]
    line = max(x["said"], key=len, default="")
    rows = [f'"""{(x["action"] or "go to").capitalize()} with {x["thing"]}, as the bot found it"""', f'scene = {say(x["scene"].removeprefix("res://"))}', "", "", "def play(bot):",
            f'    bot.walk_to({say(x["thing"])}, near=90)']
    if x["to"]:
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
    ap.add_argument("--write", action="store_true", help="with --roam: write what it finds as routines")
    ap.add_argument("--everything", action="store_true", help="with --roam: every control on everything, as a tester")
    ap.add_argument("--watch", action="store_true", help="play at the speed of the game, to watch it")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(a.project).resolve()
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
    files = {f.stem: f for f in sorted((root / ".game/routines").glob("*.py"))}
    if wrong := [n for n in a.names if n not in files] or ([] if files else ["any"]):
        sys.exit(f"no routine {', '.join(wrong)} in .game/routines/; there is {', '.join(files) or 'none'}")

    def one(name: str) -> dict:
        try:
            r = routine(files[name])
        except Exception as e:
            return {"name": name, "gap": f"the routine cannot be read: {type(e).__name__}: {e}", "changes": [], "played": 0, "took": 0, "log": [], "engine": []}
        try:
            return run(root, name, r["play"], r.get("scene", ""), watched=a.watch, hold=r.get("hold"))
        except play.CannotPlay as e:
            return {"name": name, "gap": str(e), "changes": [], "played": 0, "took": 0, "log": [], "engine": []}
    with ThreadPoolExecutor(max(1, a.jobs)) as pool:
        results = list(pool.map(one, a.names or files))
    for r in results:
        print(told(r))
        if lost := loosened(root, files[r["name"]]):
            print(f"  NO LONGER EXPECTED, compared with the last commit: {'; '.join(sorted(lost))}")
        if a.accept and not r["gap"] and r["changes"]:
            shutil.rmtree(seen(root) / r["name"], ignore_errors=True)
            again = one(r["name"])              # twice, as what differs between two runs of the same game is no change
            for n, c in [(n, c) for n, x in enumerate((r, again)) for c in x["changes"]]:
                for f in c["shots"]:
                    to = seen(root) / r["name"] / str(n) / f.name
                    to.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, to)
    return any(r["gap"] for r in results)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except play.CannotPlay as e:
        sys.exit(f"cannot play: {e}")
