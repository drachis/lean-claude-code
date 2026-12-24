# A playtester that costs no tokens

[Back to the README](../README.md)

Python plays the game, OpenCV watches it, and a model is only asked about what is left. What the model works out is saved as Python, so
it is paid for once. It plays 2D games made in Godot 4, and has been tried on Windows only.

A **routine** is a small Python file in the game's repo that plays one thing a player does, and says what has to come of it:

```python
# .game/routines/talk_to_gardener.py
"""The gardener tells who can help with the Void"""
scene = "scenes/world_map/frays_end.tscn"


def play(bot):
    bot.walk_to("GardenerB", near=90)
    bot.see("gardens")
    said = bot.talk("interact")
    bot.expect("Moss the Monk" in " ".join(said), "to hear about Moss the Monk")
```

- `/lean:playtest` runs them all, or those you name. If all is well, that is the end of it. If a routine cannot go on, the session
  decides which it is: the way there changed, and it repairs the routine; or the game is broken, and it tells you. A repair may change
  the way, never what has to be so. The script compares each routine with your last commit and says what it no longer expects.
- Without a session, in a clone of this repo:

```
uv run --no-project --with opencv-python-headless bot.py PROJECT
```

The bot asks the game itself where things are, and finds its way around what the game's own physics says is solid. The game stands
still while the bot thinks, so a run is the same on a slow computer, and faster than playing. A game that starts its own random number
generators from the clock can still differ from run to run.

**Moves: what winning means.** Walking and talking the bot can do in any game. How to win a fight or solve a puzzle it has to be taught,
once for each mechanic: `/lean:learn "the sequence puzzles"` has a session read that mechanic's code and write a move, a Python file in
`.game/moves/` that says when it applies and how it is done. From then on routines can use it, as `bot.do("solve_sequence")`, and roaming
uses it wherever it fits. A move plays with the controls, as a player does, but asks the game for the solution. So it shows that a
puzzle can be solved, not that a player will understand it.

**From one end of a level to the other.** `--finish SCENE` plays a level with whichever moves fit, until the game itself goes on to the
next one. Nothing else counts as finished. If a level needs something that an earlier one teaches, say so in `.game/order.py`:
`before(scene)` returns the scenes to play first.

**When it is stuck, look, then measure, then ask.** Most of what stops the bot is something in the level it does not understand.

1. *Look.* The report says what the engine has at the spot where it got stuck or was taken away: a wall that cannot be seen, a trigger,
   a hazard.
2. *Measure.* `--when-changes player.gd:health` says, each time that value changes, which lines of the move were at work, where the
   player was and what was near. That is quicker than guessing at what goes wrong over time.
3. *Have a person show it.* `/lean:show SCENE` opens the level for you to play once, with a save of its own. What came of it becomes a
   short list in `.game/shown/`: each change in the game, where you stood, what you had pressed just before, and where you waited. The
   session writes the technique down in words, and moves can start from the places with `bot.shown("health")`. Without a session:

```
uv run --no-project --python 3.12 show.py PROJECT SCENE.tscn
```

What the bot has learned is there for sessions too: when one asks about "the ink fight", the game's MCP names the move that wins it.

**Finding things by itself.** `--roam SCENE` plays a scene as a curious player would: it goes to the nearest person or thing it has not
been to, uses the game's own control for that, hears each talk once and moves on, and attacks only enemies. `--write` turns each find
into a routine, plays it again, and keeps it only if the same thing happens. `--everything` tries every control on everything instead.
That is odd to watch, and good for finding what nobody thought of. `--watch` slows any run down to the speed of the game.

**What looks different.** `bot.see("gardens")` compares the screen with the picture you accepted with `--accept`. It judges the picture
the player sees, with its light, weather and effects. A difference is told with the files that draw it, so that it says where to work:

- a thing that has another shape or place, or only another colour;
- an effect that changed or is gone, found by comparing with a second picture taken without light, weather and particles;
- the light of the whole picture.

What moves by itself, such as a waving tree, is seen in several of its places and left out. Accepted pictures stay on your computer, as
another graphics card draws a little differently.

**What changes by design.** Many games change with the time of day, the season or the story. The clock is left running, as other things
may hang on it. Instead, tell the bot which axes your game has:

```json
{
  "time of day": {
    "of": "TimeAndWeather/AnimationPlayer", "value": "current_animation_position",
    "near": 0.4, "around": 24,
    "set": {"TimeAndWeather": {"use_system_time": false, "start_time": "{}"}}
  }
}
```

This is `.game/axes.json`. `of` and `value` are the node and property that tell where the game is on the axis, `near` is how far apart
still looks the same, and `around` is where it starts again. Each accepted picture remembers its place, and is compared only with
pictures from the same one. A place without a picture is "not seen before", not a fault; there, only the things in the picture are
compared. `set` is optional: with it, `--at "time of day=22"` starts a run at night, to look at it or to accept it.

**Mind that** routines and moves are programs. Read a stranger's `.game/routines/` and `.game/moves/` before you run them.
