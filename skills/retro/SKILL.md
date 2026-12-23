---
name: retro
description: Correct the game's .game/ folder from what finished tasks were asked and where they ended up.
disable-model-invocation: true
---
Run this in the project's top folder and show the person its answer, the diff included:

    uv run --no-project --python 3.12 "${CLAUDE_PLUGIN_ROOT}/game.py" . --retro

If it says that nothing is remembered yet, ask the person whether to turn that on, and on a yes run it with --remember in place of
--retro. It keeps the words of their requests in .claude/trails/, which git ignores. Then there is nothing more to do today.

Otherwise it has changed nothing yet. Say for each proposal whether it looks right, and why. For a place that is not there any more, find where it
went and propose the new one. Only when the person says yes, run it again with --apply, and make the other corrections they agreed to
by hand. Change nothing outside .game/, and leave committing to them.
