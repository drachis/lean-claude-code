---
name: show
description: Have the person play a level once, and learn from it how it is done, for when the playtester is stuck on something it does not understand.
argument-hint: "SCENE.tscn"
disable-model-invocation: true
---
The person knows how this level is played. Let them show it once, and turn it into something every later session and the playtester
can use. The scene: $ARGUMENTS

1. Tell them in one line that a window with the level will open, that their own saves are not touched, and that they close it when
   they are done. Then run this in the background from the project's top folder, as they may play for a while:

    uv run --no-project --python 3.12 "${CLAUDE_PLUGIN_ROOT}/show.py" . SCENE.tscn

2. It prints a short list: each change in the game, where the player stood, what they had pressed just before, and where they waited.
   Read that, not the recording. Look up in the code only what the list leaves open.
3. Ask the person one question if the list does not say why: "you waited at (x, y) each time, what for?" What they answer in their own
   words is worth more than the numbers.
4. Write down what you understood as a technique, not as a list of places: why it works, and how to tell where it applies. It goes into
   the moment it belongs to in .game/moments/, or into the first lines of the move in .game/moves/ if there is one.
5. If a move is to be taught or repaired, tell them to type /lean:learn with the mechanic. In a move, bot.shown("value or script") gives
   what they did in that scene; use it as a first try, and let the move work without it in scenes nobody has shown.

.game/shown/ is for the repo: other people's playtesters learn from it too. The recording stays on this computer.
