---
name: merge
description: Bring together what several explorers found, each in a copy or worktree of the game of its own, into this .game/ folder.
argument-hint: "FOLDER..."
disable-model-invocation: true
---
The folders to take from, copies or git worktrees of this project: $ARGUMENTS
If none is named here, show the person `git worktree list` and ask which.

Run this in the project's top folder and show the person what it would take in:

    uv run --no-project --python 3.12 "${CLAUDE_PLUGIN_ROOT}/game.py" . --merge FOLDER...

It has changed nothing yet. When the person says yes, run it again with --apply. Then go through "To settle" with them, one by one:

- Two names that may be one moment: read both files and look at the code they name. If they are one, keep the name a player would
  use, put the other name in its also, join their lists and delete the other file. If they are two, make their says tell them apart.
- One name for two moments, now with a number: give both a name that says which place it is.
- Two different says or reach: play it if you can, and keep what is so. Do not blend two texts into one that nobody saw happen.

Then call things() and correct what it lists. Change nothing outside .game/, and leave committing, and removing worktrees, to them.
