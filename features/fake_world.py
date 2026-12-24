"""Stands in for Godot with bot.gd in it: a field with a player, a farmer to talk to, a guard, and a wall if $FAKE_GODOT, a JSON file, says so.
Answers what bot.py asks, a line for a line."""
import json
import math
import os
import socket
import struct
import sys
import zlib
from pathlib import Path

plan = json.loads(Path(os.environ["FAKE_GODOT"]).read_text("utf-8"))
port, out, *scene = sys.argv[sys.argv.index("--") + 1:]
PLAYER, FARMER, GUARD = "/root/Field/Player", "/root/Field/Farmer", "/root/Field/Guard1"
at = {PLAYER: [0.0, 0.0], FARMER: [400.0, 0.0], GUARD: [0.0, 400.0]}
if plan.get("farmer") == "gone":
    del at[FARMER]
KEYS = {"Left": (-4, 0), "Right": (4, 0), "Up": (0, -4), "Down": (0, 4)}
LINES = ["Hello there", plan.get("says", "My carrots are ready")]
f = Path(out) / "hold.json"
hold = json.loads(f.read_text("utf-8")) if f.exists() else {}
if "coat" in hold.get("Guard1", {}):
    plan["guard_blue"] = hold["Guard1"]["coat"]
hour = hold.get("Sky", {}).get("hour", plan.get("hour", 10))
night, clouds = not 6 <= hour < 20, plan.get("clouds", True)
held, talk, frame, pressed, hits, ending = set(), 0, 0, [], 0, None       # ending: the frame a cinematic without the player began


def blocked(x, y):
    ends = {"closed": (-math.inf, math.inf), "long": (-1700, 1700)}.get(plan.get("wall"), (-150, 400))
    return bool(plan.get("wall")) and 150 < x < 200 and ends[0] < y < ends[1]


def thing(path):
    name = path.rpartition("/")[2]
    return {"name": name, "path": path, "class": "CharacterBody2D", "groups": {"Player": ["player"], "Guard1": ["guard_enemy"]}.get(name, []),
            "at": at[path], "screen": [at[path][0] + 100, at[path][1] + 100], "made_by": [f"people/{name.lower()}.gd"]}


def state():
    here = "res://next.tscn" if plan.get("exit") and PLAYER in at and at[PLAYER][1] < -300 or ending is not None and frame > ending + 20 * 60 else scene[0] if scene else "res://field.tscn"
    return {"scene": here, "things": [thing(p) for p in at], "size": [640, 640], "paused": False,
            "texts": [{"text": LINES[talk - 1], "screen": [300, 600], "button": False, "path": "/root/Field/Talk"}] * bool(talk)
                     + [{"text": plan.get("sign"), "screen": [20, 20], "button": False, "path": "/root/Field/Sign"}] * ("sign" in plan),
            "controls": {"move_left": ["key Left"], "move_right": ["key Right"], "interact": ["key E"], "attack": ["key X"]}}


def boxes():
    """What is drawn: (box, colour, whose)."""
    wave = (frame // 9) % 4 * 6
    return [([460, 60, 40, 60], (200, 60, 60), FARMER), ([80, 460, 40, 60], (60, 60, plan.get("guard_blue", 200)), GUARD),
            ([300, 300 + wave, 30, 30], (240, 240, 60), "/root/Field/Flag")]


def picture(to, calm):
    rows = bytearray()
    for y in range(640):
        row = bytearray((90, 140, 90) * 640)
        for (x, top, w, h), colour, _ in boxes():
            if top <= y < top + h:
                row[x * 3:(x + w) * 3] = bytes(colour) * w
        if clouds and not calm and 500 <= y < 560:
            row[900:1200] = bytes(v * 6 // 10 for v in row[900:1200])
        if night and not calm:
            row = bytes(v * 4 // 10 for v in row)
        rows += b"\0" + row
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    to.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 640, 640, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(bytes(rows), 1)) + part(b"IEND", b""))


stick = [0, 0]
seized = None       # the frame the game itself took hold of the player


def obey(o):
    global talk, frame, hits, ending, seized
    if o[0] == "frames":
        for _ in range(o[1]):
            frame += 1
            if plan.get("cinematic") and PLAYER in at and at[PLAYER][1] < -300:
                del at[PLAYER]
                ending = frame
            for k in held & set(KEYS) if PLAYER in at else ():
                x, y = at[PLAYER][0] + KEYS[k][0], at[PLAYER][1] + KEYS[k][1]
                if plan.get("holds") and x > 100 and seized is None:
                    seized = frame
                if not talk and not blocked(x, y) and (seized is None or frame > seized + 8 * 60):
                    at[PLAYER] = [x, y]
            if plan.get("farmer") == "shy" and FARMER in at and math.dist(at[PLAYER], at[FARMER]) < 100:
                del at[FARMER]
    elif o[0] == "down":
        held.add(o[1])
        pressed.append(o[1])
        Path(os.environ["FAKE_GODOT"] + ".pressed").write_text(json.dumps(pressed), "utf-8")
        if o[1] == "E" and (talk or FARMER in at and math.dist(at[PLAYER], at[FARMER]) < 120):
            talk = (talk + 1) % (len(LINES) + 1)
        hits += o[1] == "X" and math.dist(at[PLAYER], at[GUARD]) < 120
        return o[1] in (*KEYS, "E", "X")
    elif o[0] == "up":
        held.discard(o[1])
    elif o[0] == "state":
        return state()
    elif o[0] == "go":
        scene[:] = [o[1]]
        at[PLAYER] = [0.0, 0.0]
    elif o[0] == "at":
        return [at.get(p) for p in o[1:]]
    elif o[0] == "value":
        return hits if o[2] == "hits" else stick if o[2] == "stick" else at.get(o[1])
    elif o[0] == "stick":
        if plan.get("no_stick"):
            return False
        stick[:] = [o[1]["aim_right"] - o[1]["aim_left"], o[1]["aim_down"] - o[1]["aim_up"]]
        return True
    elif o[0] == "around":
        return [{"path": "/root/Field/Wall", "class": "StaticBody2D", "made_by": ["field.tscn"]}] if plan.get("wall") else []
    elif o[0] == "nodes":
        return [GUARD] if o[1] == "guard.gd" else []
    elif o[0] == "held":
        return [f"{n}.{p}" for n, v in hold.items() for p in v if (n, p) in (("Guard1", "coat"), ("Sky", "hour"))]
    elif o[0] == "axis":
        return hour if o[1:] == ["Sky", "hour"] else None
    elif o[0] == "grid":
        _, _, x, y, reach, cell = o
        return ["".join("1" if blocked(x + i * cell, y + j * cell) else "0" for i in range(-reach, reach + 1)) for j in range(-reach, reach + 1)]
    elif o[0] == "drawn":
        return [{"path": w, "class": "Sprite2D", "box": b, "made_by": [f"people/{w.rpartition('/')[2].lower()}.gd"]} for b, _, w in boxes()]
    elif o[0] in ("shot", "calm"):
        picture(Path(out) / o[1], o[0] == "calm")
        return ["Clouds"] * clouds + ["Night"] * night if o[0] == "calm" else []


with socket.create_connection(("127.0.0.1", int(port))) as link:
    if plan.get("dies"):
        sys.exit("the field is broken")
    for line in link.makefile("r", encoding="utf-8"):
        link.sendall((json.dumps([obey(o) for o in json.loads(line)]) + "\n").encode())
