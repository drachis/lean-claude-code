# Lean Claude Code

Helps [Claude Code](https://claude.com/claude-code) sessions find their way in a project that is already built, without reading it
all over again each time. There are three parts. Use any of them, or all.

| | what it does | for |
|---|---|---|
| **[The game's own MCP](docs/game.md)** | Tells a session what your game is *as its players know it*, and where each part lives in the code. Works next to your engine's MCP server | games, in any engine |
| **[A playtester](docs/playtest.md)** | Plays the game with a script instead of a model, and traces what looks different to the files that draw it | 2D games in Godot 4 |
| **[Cheaper sessions](docs/cheaper-sessions.md)** | Cuts what a small, well-defined task costs, by leaving out what it does not need | any project |

Python scripts, no packages, but for OpenCV in the playtester. You need git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and Claude Code. Works on
macOS, Linux and Windows.

## The game's own MCP

An engine's MCP server knows scenes, nodes, run and stop. It does not know your game. So you describe the game in a `.game/` folder
in its repo, in a player's words:

```toml
# .game/moments/door_opens.toml
says = "The door slides open and the way on lights up"
reach = "hold right for 3 seconds from the start"
where = ["core/door.gd:open_door", "core/room.tscn"]
values = ["timing:fade.*"]
```

Now "the exit is hard to see" takes a session to that moment: how to get there, the numbers that tune it, and its code.

**Install it**, in the game's folder. Commit the `.claude/settings.json` it writes, and the rest of the team only runs the second line:

```
claude plugin marketplace add drachis/lean-claude-code --scope project
claude plugin install lean@lean-claude-code --scope project
```

**Then**, in a session:

- `/lean:explore` plays the game and drafts the moments from what it saw. In Godot 4 the plugin does the playing: it presses things
  and takes pictures, out of your way. In other engines it needs an MCP server that can do that.
- `/lean:merge` brings together what several explorers found, each in a part of a large world.
- `/lean:playtest` runs the game's [playtest routines](docs/playtest.md), for no tokens, and has the session repair those that lost
  their way.
- `/lean:learn` teaches the playtester one mechanic of your game, such as a kind of puzzle or a fight.
- `/lean:show` lets you play a level once, recorded, when the playtester is stuck on something only a player knows.
- `/lean:retro` proposes corrections from what finished tasks were asked and where they ended up. You approve them.

Your game's repo holds only the description. The tooling stays in the plugin, and the files are small so that several people can
add to them and merge. [How it works, and every setting](docs/game.md).

## Cheaper sessions

```
git clone https://github.com/drachis/lean-claude-code
cd lean-claude-code
uv sync
uv run lean.py setup PATH/TO/PROJECT --test-command "pytest {tests}" --dry-run
```

That shows what would change. Run it again without `--dry-run` to do it. It turns off tools a small edit does not need, lists
which tests cover which file, and remembers where earlier work went. [What each part does, and how to undo it](docs/cheaper-sessions.md).

## What we measured

| | result | how sure |
|---|---|---|
| Cheaper sessions | **61% less** per task from the files alone, **77%** with everything on; every run passed | 8 small tasks in one project, one run each, Sonnet |
| The playtester | Plays 65 of one game's 69 levels to their end for no tokens, and found a bug that blocks three of the others. Teaching it took far longer than playing | one game; the moves are written for it |
| Trails | The right file among five guesses for 64% to 74% of past commits. **No gain seen in live sessions** | 543 commits in two projects; 6 bugs live |
| The game's own MCP | An agent can play a game, or a part of one, and draft its moments for $0.18 to $0.53. **No saving shown yet** | three games; a draft still needs a person |

Dollars are Claude Code's own estimates at API prices, not what a monthly plan charges. [The full numbers, what did not work, and
how to measure your own project](docs/results.md).

## Tests

What each part should do is written as scenarios in [features/](features), this page's commands and examples included:

```
uv run --group test behave
```

They use stand-ins for Claude Code and for Godot, so they cost nothing. GitHub runs only those that can differ between systems, on macOS,
Linux and Windows. No real session has been run on macOS or Linux yet.

## License

[MIT](LICENSE)
