---
name: learn
description: Teach the game's playtester one mechanic, such as a kind of puzzle or a fight, as a move it can use everywhere that mechanic occurs.
argument-hint: "MECHANIC [scenes to try it in]"
disable-model-invocation: true
---
The game's playtester is a script that can walk, talk and look, but does not know how this game is won. Teach it one mechanic: $ARGUMENTS

A move is one Python file, .game/moves/short_name.py, that works in every scene with that mechanic, not only in the one you try it in:

    """Solves a puzzle in which objects are struck in the right order"""

    def when(bot):          # is there one here, not done yet? Asked in every scene, so it must be quick and never raise
        return any(not bot.value(p, "solved") for p in bot.nodes("order_puzzle.gd"))

    def do(bot):            # plays it as a player could, with the controls only, and ends with what has to be so
        ...
        bot.aim(x, y) aims that way at any angle with a controller's stick and holds it; press what throws; aim(0, 0) lets go
      (bot.point() moves no real cursor, so a game that asks where the cursor is does not see it: use aim there)
   bot.ask(["rays", layers, [x1, y1, x2, y2, ...]])[0] -> "010...": 1 where something in those collision layers is in the way of a line
   bot.ask(["grid", player, x, y, n, cell])[0] -> 2n+1 rows around (x, y), "1" where the player's body does not fit
   bot.tick(frames, (path, "property"), ...) -> [values] after that many frames of 60 a second; quick, for what has to be timed
   bot.use(path) goes up to it, faces it and uses it   bot.finish() plays the scene to its end with all moves that fit
   bot.until(lambda b: not when(b), "the puzzle to be solved", 5)

0. Ask the game's tools about the mechanic first: about(ask=...) names the moves that solve it already, and what a person has shown.
   Extend a move that is there rather than writing a second one.
1. Read the code of the mechanic, and only that: what starts it, what the player does, what wins, what loses. Ask the game for the
   solution (which object is next, where the shot is) instead of guessing from pictures, and never write a scene's own names or places
   into the move.
2. Write the move, and try it with a throw-away routine in each scene, where the file name begins with try_ and the
   name of your move:
     scene = "path/to/scene.tscn"
     def play(bot):
         bot.dismiss()              # the opening talk
         bot.do("short_name")
   Run it from the project's top folder:
     uv run --no-project --python 3.12 --with opencv-python-headless "${CLAUDE_PLUGIN_ROOT}/bot.py" . try_one try_two
   A GAP says where it stopped, with a picture. Print what you need with bot.log.append("...").
3. It is done when it works twice in at least two scenes. The game has to be beaten with the controls: never change a value of the
   game, and change no file outside .game/. After eight runs stop, keep the move if it works somewhere, and say in its first lines
   where it does not.
4. Delete the try_ routines you made. Say in three lines what the move does, where it worked, and where not.

When it stalls or dies in one spot, look at that spot in the level before you change any code: the report tells what the engine has there
(taken from ..., there was ...; stuck at ..., there is ...), bot.around((x, y)) asks it, bot.shot("name.png") takes a picture, and the
scene file has the rest. What you did not understand is usually there: a hazard, a trigger, a wall that cannot be seen.
Do not guess at what goes wrong over time; measure it. --when-changes player.gd:health says at each change of that value which lines of
the move were at work, where the player was and what was near. If you are still stuck after that, say so and tell the person to type
/lean:show SCENE: they play it once, and bot.shown("value or script") gives where they stood and what they pressed.

What the bot can do, all positions in the game's own units; keys are named as the game's controls:
   bot.nodes("script_file.gd" or class) -> paths      bot.value(path or name, "property") -> now; nodes come as paths, positions as [x, y]
   bot.walk_to(path, name or (x, y), near=80, seconds=30, unless=lambda b: ...)   finds its way, stands still while unless is true
   bot.press(control, seconds=0.05)   bot.hold({bot.keys_of(control), ...}) until bot.hold(set())   bot.wait(seconds)
   bot.point(x, y) aims the mouse, bot.click(x, y, right=False) clicks: places on the screen, as in thing["screen"]
   bot.until(lambda b: ..., "what", seconds)   bot.expect(true or false, "what")   bot.me["at"]   bot.texts   bot.scene
   bot.things(name or group) -> [{"path", "at", "screen", "groups"}]   bot.dismiss()   bot.do("another move")
bot.me, things and texts are as of the last call that let time pass; bot.value asks the game at that moment.
