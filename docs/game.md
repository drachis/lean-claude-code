# The game as software with an MCP of its own

[Back to the README](../README.md)

An engine's MCP server knows the engine: scenes, nodes, run, stop. It does not know your game, so every fresh session finds its
way through it again. A `.game/` folder in the game's repo says what the game is **as its players know it**, and this repo's MCP
server gives that to a session, next to the engine's own server.

| what | where it lives | who shares it |
|---|---|---|
| What the game is: moments, things, actions, words | `.game/` in the game's repo | everyone, through git |
| Which tooling the game uses | a few lines in the game's `.claude/settings.json` | everyone, through git |
| The tooling | a Claude Code plugin, installed beside the game | the same version for everyone |
| What your sessions did (trails) | `.claude/trails/`, ignored by git | only you |

**Set it up.** Once, in the game's folder, by one person, who then commits `.claude/settings.json`:

```
claude plugin marketplace add drachis/lean-claude-code --scope project
claude plugin install lean@lean-claude-code --scope project
```

Everyone else runs the second line once in their clone. It needs [uv](https://docs.astral.sh/uv/) on the PATH. A new version
reaches people when they run `claude plugin update lean@lean-claude-code`.

**Describe the game.** One small file for each thing, so that people adding things do not meet in one file:

```toml
# .game/moments/door_opens.toml                         something the player goes through
says = "The door slides open and the way on lights up"
reach = "hold right for 3 seconds from the start"     # how to get there, for a person or the engine's tools
where = ["core/door.gd:open_door", "core/room.tscn"]  # what makes it happen
values = ["timing:fade.*"]                            # what tunes it

# .game/things/timing.toml                              a kind of thing the game is made of
says = "How long something takes, in seconds"
files = "data/timing.json"
each = "value"                                        # or "entry", or "file" for one thing in each file

# .game/things/gun.toml                                 a table kept as text in the code, as PICO-8 games do: guns=parse_table[[ ...
says = "A gun: its colour, pattern and damage"        # the first row names the columns
files = "data.lua"
each = "entry"
under = "guns"

# .game/things/level.toml
says = "A level of the game"
files = "levels/*.json"
each = "file"

# .game/actions/play_level.toml                         something the game can do: becomes a tool
says = "Start the game at a level"
run = ["$GODOT", "--path", ".", "--", "--level", "{level}"]
args = { level = "level" }                            # only names of things of that kind are let through

# .game/words.txt                                       more words people use, one on a line
door_opens: exit
door_opens: way out
```

Then "the exit is hard to see" leads to that moment, how to get there, its numbers and its code. The tools are `about`, `look`,
`change`, `things`, `set` (changes one value, checks its type, runs the tests that cover it) and one for each action. Claude Code
asks before it uses them, as for any MCP server; allow the reading ones to be asked less. An action runs the program its file names,
so read a stranger's `.game/actions/` before you allow one.

**In a Godot project there is one more: `play`.** Many engine MCP servers can start the game but not press anything or show it. `play` clicks,
moves the mouse, presses keys, takes pictures and returns the engine's errors. It starts at the title screen, or in any scene it is given.
It leaves your game as it was, with two exceptions. For the length of a run there is a temporary `override.cfg`, so that the window does
not take your keyboard. And a copy that Godot never opened has to be imported first, which can take minutes and can rewrite `.import`
files that git tracks, as the editor would; it says so when that happens. A git worktree takes the import over from the main copy
instead. Your saves are not touched. It finds Godot 4 through the
environment variable `GODOT` or `GODOT_PATH`, or on the PATH. Tried on Windows only.

You need not start from nothing:

- `/lean:explore` has a session play the game through `play` or your engine's MCP server, then write the moments from what it saw.
- `uv run game.py PROJECT`, in a clone of this repo, drafts the kinds of thing from your content files.

**A large world: several explorers at once.** Give each a git worktree and a part of the game, such as `/lean:explore the desert`. Runs
of one game can go at the same time. Each keeps its own save, and `start_from` makes a save a copy of another, so that explorers can
branch off from the point one of them reached. Then, in the main copy:

- `/lean:merge ../game-desert ../game-harbour` takes in what they found. New moments are added. For a moment that several found, their
  words, places and numbers are joined.
- What a script cannot know is listed for a person to settle: two texts that differ, one name used for two parts of the world, and two
  names that may be one moment. Nothing found is dropped.
- A session is never shown all of a large world: lists stop at 60, and `about` finds the moments a task is about.

**Keep it right, together.**

- `/lean:retro` compares what finished tasks were asked with where they ended up, and proposes corrections as a diff: words that two
  or more tasks used for a moment that did not know them, and places they ended up in. The comparing is a script, not a model. The
  first time, it offers to start remembering your tasks, in a folder that git ignores ([trails](trails.md)). It changes nothing in
  `.game/` until you say so, as a wrong entry would mislead everyone's later sessions.
- **Merging:** two people adding moments, or places to different moments, do not conflict. Words added on both sides are both kept
  (`merge=union`, which git does itself; we have not checked what GitHub's merge button does with it). Two people rewriting the same
  moment get an ordinary conflict, and until it is settled only that moment is left out.
- **What is solved stays solved.** `about` also names the playtester's moves that fit the question, and the levels a person has shown
  ([how](playtest.md)), so that the next session starts from them.
- **On your build server:** `uv run game.py PROJECT --check` fails when a moment points at code that has moved or gone.

**In a large project** (over 300 files) what the files define and use is kept in `.claude/lean/`, a folder that tells git to ignore it and that
is safe to delete. It is made at the first question: about 10 seconds for Freeciv's 2,100 files, about 40 seconds and 410 MB for the Godot engine's
9,700. After that each question reads again only the files that changed, saved or not yet committed, so it follows your edits. Nothing is written in `.git`.

Without the plugin, `lean.py run --parts` starts a single session with the same tools.
