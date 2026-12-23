---
name: playtest
description: Run the game's playtest routines, repair the ones that cannot find their way any more, and tell what looks different or is broken.
argument-hint: "[routine...]"
disable-model-invocation: true
---
The game's playtester is a script. It costs nothing to run, so let it do the playing and do only what it cannot. In the project's
top folder:

    uv run --no-project --python 3.12 --with opencv-python-headless "${CLAUDE_PLUGIN_ROOT}/bot.py" . $ARGUMENTS

1. Everything ok and nothing looks different: say so, and stop.
2. LOOKS DIFFERENT names the files that draw what changed. Look at the picture it gives. If the person's own work explains it, say so
   and offer --accept. If not, it may be a bug: tell which files.
3. GAP: the routine could not go on. Look at its picture and the routine in .game/routines/, then decide which it is:
   - The way there has changed, or was never good enough: repair the routine in Python, so that it needs nobody next time, and run
     only that one until it passes twice.
   - The game does not do what it should: do not touch the routine. Tell the person what is broken and where.
   A repair changes the way, never what has to be so. Do not remove or weaken an expect, until or see: if the script says
   NO LONGER EXPECTED, put it back. If you cannot tell which it is, ask.
4. After five tries at one routine stop, and say what you learned about the game.

What a routine can call, all positions in the game's own units:
   bot.walk_to(name or (x, y), near=80, seconds=30, unless=None)   finds its way; unless=lambda b: ... stands still while that is true
   bot.press(control or key, seconds=0.05)   bot.click(x, y)   bot.click_text(text)   bot.talk(control) -> what was said
   bot.wait(seconds)   bot.until(lambda b: ..., "what", seconds)
   bot.me["at"]   bot.thing(name)["at"]   bot.things(name or group)   bot.texts   bot.scene   bot.value(name, property)
   bot.expect(true or false, "what")   bot.expect_text(text)   bot.expect_scene(part)   bot.see(name)
bot.me, things and texts are as of the last call that let time pass; inside unless use bot.value, which asks the game each time.
If a picture differs though nothing changed, something in it follows the clock or chance. Hold it from the start, at the top of the
routine: hold = {"Weather": {"use_system_time": False}} (node name, property, value; set before the node is ready).
Read the code of the thing that is in the way for the properties to ask for. The names of guards, doors and people are in the scene.
