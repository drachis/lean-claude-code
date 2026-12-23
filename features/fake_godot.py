"""Stands in for Godot: writes down how it was started, keeps a count in its user folder, says what play.gd would say
and saves the pictures. Told what to do by $FAKE_GODOT, a JSON file."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

plan = json.loads(Path(os.environ["FAKE_GODOT"]).read_text("utf-8"))
args = sys.argv[1:]
root = Path(args[args.index("--path") + 1])
user = Path(os.environ["APPDATA" if os.name == "nt" else "HOME" if sys.platform == "darwin" else "XDG_DATA_HOME"])
override = root / "override.cfg"
with open(os.environ["FAKE_GODOT"] + ".log", "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": args, "user": str(user), "override": override.read_text("utf-8") if override.exists() else ""}) + "\n")
if "--import" in args:
    (root / ".godot").mkdir()
    sys.exit(0)

steps, out = args[args.index("--") + 1:]
count = user / "runs"
runs = int(count.read_text()) + 1 if count.exists() else 1
count.write_text(str(runs))
print("PLAY window 1280 720", flush=True)
print(f"PLAY   Label \"run {runs}\" at 10 10", flush=True)
for row in plan.get("output", []):
    print(row, flush=True)
if plan.get("hang"):        # a child that would outlive it, as the real Godot behind the _console.exe would
    later = f"import pathlib, time; time.sleep(4); pathlib.Path({str(user / 'survived')!r}).touch()"
    subprocess.Popen([sys.executable, "-c", later])
    time.sleep(60)
pictures = 0
for when, verb, *rest in json.loads(Path(steps).read_text("utf-8")):
    if verb == "shot":
        pictures += 1
        (Path(out) / f"{pictures}.jpg").write_bytes(b"\xff\xd8 a picture \xff\xd9")
    elif verb == "quit":
        print("PLAY done")
    else:
        print(f"PLAY {when:g} {verb} {' '.join(str(a) for a in rest)}".rstrip())
