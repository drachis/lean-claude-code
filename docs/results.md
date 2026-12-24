# What we measured

[Back to the README](../README.md)

## Cheaper sessions

This repo's own scripts, December 2026: the same 8 tasks for every setup, run side by side, one session each, Sonnet 5.5.
Six tasks were small edits and two were questions about the code. Figures are means per task.

| setup | passed | $ est. | input tokens | output tokens | $ against raw |
|---|---|---|---|---|---|
| `raw`: Claude Code as it comes, no `CLAUDE.md` | 8/8 | $0.090 | 172k | 685 | |
| `notrails`: the files, without trails | 8/8 | $0.038 | 46k | 756 | -57% |
| `lean`: the files and trails, as setup installs them | 8/8 | $0.035 | 43k | 682 | -61% |
| `lean@fast`: and `lean.py run` | 8/8 | $0.025 | 45k | 628 | -72% |
| `lean@max`: and `--three-tools` | 8/8 | $0.021 | 34k | 443 | -77% |

Two rounds before it, without trails, gave -60% and -62% for the files and -75% and -76% with `lean.py run`, with every run
passing. The gap between `lean` and `notrails` is too small to call with one run each.

Input counts cached tokens too. MCP servers were off in every setup. With one run each, small gaps mean little. Sessions
ran close together, so they shared warm caches; a session on its own gains less from the 5-minute cache.

Earlier rounds, with a hand-tuned version of the same files on the same 8 tasks, came out alike: raw $0.102 (48 runs, 46
passed), files $0.031 (16 of 16). Raw ran in earlier rounds than the others there.

**Is the work as good?** The checks only see whether the requested change was made, so we also looked further:

- In the last two rounds lean sessions ran tests after 35 of 42 edits, raw ones after 2 of 12. In earlier
  rounds raw always ran them and the lean setups did in 10 to 12 of 12 runs. `bench/tested.py` counts this.
- We read the edits of an earlier round side by side. They matched, except on a task that added a keyboard shortcut:
  raw also fixed a side effect (the key would press the last button clicked) and the lean setups did not. Over all
  rounds raw caught it in 2 of 9 runs, and lean setups once in many more. Review the result as you would any change.
- Time is not a clear gain: lean sessions spent less time in the model, but several ran tests that raw skipped.

**One larger task,** a change across two systems, varied too much to give a saving: raw cost $0.20 and $0.23, the files
alone $0.09, $0.09, $0.21 and $0.35.

**Haiku 5.5** with the files and the 5-minute cache cost $0.003 a task and read 95k tokens, more than twice what Sonnet
read. 14 of 16 runs passed; both misses set the right value and also made a refactor nobody asked for.

## The game's own MCP

On one small TIC-80 game with that engine's MCP server, a Sonnet session played it and wrote 11 moments
for $0.18, then corrected the names it had got wrong for $0.07. The times it gave for two of them were checked against the game and
held. On a larger Godot game, with Coding-Solo/godot-mcp and a helper to press buttons and take pictures, it wrote 8 moments for
$0.32 before it ran out of usage. Eight real playtest notes on that game were then looked up: its draft led to the right moment for 2,
one written by hand for 3. So treat a draft as a start. A single small change to the TIC-80 game cost about the same with and without
all this ($0.035 and $0.030, one run each), so no saving is claimed. It has not been tried with a Unity MCP server, or by a team.

Then two Sonnet sessions explored [Threadbare](https://github.com/endlessm/threadbare), an open-source Godot 4 game, at the same time:
one its village, one a quest, each in a git worktree. Together they wrote 10 moments for $0.75 ($0.23 and $0.53), and the merge took all of them in with
no conflict. Two of the claims were replayed, and what they said happens did happen, though one of the ways to get there had to be
adjusted, as a guard was elsewhere at that second. Neither session got far: one never passed the first guard, and the other never found
how to talk to people. `play` has listed a game's keys since then. The two areas did not overlap, so joining moments that both sides
found has only been checked in the scenarios. Of five made-up player remarks, three led to a moment, and one of those three was not
the best one.

### A PICO-8 game, and what a missing place costs

On a PICO-8 game of about ten Lua files, one change asked for in a player's words was made by five Sonnet sessions. It had a catch: a level
generator in another language counts on the number being changed.

| | cost | found the generator |
|---|---|---|
| without the game's MCP | $0.223, $0.112 | 1 of 2 |
| with it, its moment not naming the generator | $0.105 | 0 of 1 |
| with it, after the generator was added to the moment | $0.155, $0.169 | 2 of 2 |

So no saving here either: the cheapest runs were those that missed something. What it bought is that a place found once is found again, and
what it can cost is that a session trusts a moment that leaves a place out. After a task, add what the moment did not know, as `/lean:retro` does.

Then three more PICO-8 games, each at the state before a change its author had really asked for, so that the author's own fix shows what
was needed. A Sonnet session that did not know the change described each game, for $0.28 to $0.44. Two sessions with the MCP and two
without were given the author's wish:

| game, wish | with | without | right, as we read the changes |
|---|---|---|---|
| cards: a hand that bobs should rest still | $0.072, $0.070 | $0.078, $0.078 | all four, the same one line |
| city: an empty plot should use no power | $0.176, $0.172 | $0.154, $0.170 | all four |
| dragon: no rest in the middle of a fight | $0.166, $0.147 | $0.156, $0.160 | all four; they differ in whether sheep count as foes |

About the same cost, $0.80 for the six sessions on each side, before the price of describing the games. In a game of 7 to 22 short files a
session finds its way by itself. The changes were read, not played.

### Next to a code graph

[CodeGraph](https://github.com/colbymchenry/codegraph) (1.6.7) keeps a graph of which function calls which, and hands a session the code in one
call. We asked Sonnet the same questions with neither, with this MCP, with CodeGraph and with both. Sessions could only read. The bugs are
real ones with known fixes, told as a user would, on the code as it was before the fix; right means that the first file named was the one
the fix changed. One session each, but two for the PICO-8 game.

| | neither | the game's MCP | CodeGraph | both |
|---|---|---|---|---|
| Godot, 14,500 files: 6 bugs, right | 5 | 5 | 6 | 5 |
| Godot: those and 2 questions on how something flows, each | $0.084 | $0.096 | $0.161 | $0.156 |
| Freeciv, 6,800 files: 5 bugs, right | 4 | 4 | 4 | 4 |
| Freeciv, each | $0.130 | $0.100 | $0.188 | $0.173 |
| the PICO-8 game with a `.game/`, 2 questions, each | $0.075 | $0.065 | $0.107 | $0.091 |

- **They work side by side** and did not get in each other's way. On the PICO-8 game both together gave the fullest lists.
- **CodeGraph took fewer steps, and cost more here.** Its answers are long. Its own benchmark finds it 44% cheaper, with questions about
  architecture and a dearer model; ours were mostly bugs, and Sonnet may know both big projects from its training.
- **In a player's words it can miss.** Asked about "the giants' twister" it left out the file the twister is in, as the code calls it
  `spit`. Given that name it found every caller. Neither the graph nor a search by name knows of a place that only repeats a number.
- **It does not read GDScript:** in a Godot game of 7,000 files it saw 58, none of them the game's scripts.
- Godot and Freeciv have no `.game/`, so there this MCP could only search the code, and sessions hardly used it.
- Its index took 22 seconds and 120 MB for Freeciv, 6.5 minutes and 960 MB for Godot, and as long again after going back a month.

### What it took to describe a whole game

All 18 quests of Threadbare are now described: one Sonnet session per quest, $6.65 together, from $0.23 to $0.51 each. That is the
price once the tools worked. With everything before it, it took 43 sessions and about $29.92: the first explorers, the sessions that
learned how to solve a mechanic, and those that failed. One of these amounts, $1.00, is an estimate.

These are API prices as Claude Code reports them, not what a monthly plan costs. The work of the session that built the tools and led the
others was not measured and comes on top. The bot's own play costs no tokens.

## The playtester

On the same game, Threadbare. All of this ran without a model, except the repair:

- Roaming the village walked up to a villager and heard her out, which the $0.23 session above never managed.
- A routine that walked straight at the first checkpoint of a stealth level was stopped by a guard, as the $0.53 session had been. A
  Sonnet session read the guard's code and rewrote the way: $0.36, 37 turns. It passed for us again afterwards, with no model.
- The village was accepted at 10:00 in the game and played again. Unchanged, nothing was reported. With the shadows of the clouds
  switched off, it was told as an effect, in one of the two places looked at. At 22:00 it was "not seen before". With a villager moved
  a little and 22:00 on the clock, she was found, and the scene she is in was named.
- An earlier version took light and weather off every picture and judged that. It would have missed the clouds, so now it judges what
  the player sees.

**Playing whole levels.** Of Threadbare's 69 levels the bot plays 65 from their start to the next scene, with the controls only, and
it goes through all 41 cinematics. Seven moves cover them: sneaking, fighting with ink, fleeing, grappling, sequence puzzles, using
what is there, and leaving. Three of the other four levels cannot be finished by anyone who starts them, because of a bug in the game
that the bot found. The last is a boss fight in which it has filled every jar, but not yet played on to the end in the same run.

What it took is worth knowing. The easy levels came for free once a move was written; the last few took most of the hours. Two of them
were settled by a person who played each level once, recorded. That showed what the code does not say: that ink can be hit from much
further away than the bot tried, that some shots need a second hit, and that an enemy can be made to throw where you want it. Guessing
at why the bot was hurt cost several long runs; measuring what it was doing at that moment took one short one. Some levels are still slow:
one with 20 guards takes more than
15 minutes of planning. After the last changes to the sneaking and the ink moves, not every level was played again.

One game and one repair. How often routines break as a game grows, and what that costs, is not known.

Trails have [numbers of their own](trails.md).

## Measure it on your project

Commit the setup on a branch of its own (here `lean`), write a few tasks with checks as in
[bench/tasks.example.json](../bench/tasks.example.json), then:

```
uv run bench/bench.py my_tasks.json --project PATH/TO/PROJECT --raw main --lean lean --out runs/r1
uv run bench/view.py
```

The first prints a table. The second serves charts at http://127.0.0.1:8770, with every run turn by turn; the page
loads Vega-Lite and Pico.css from a CDN.

- **The setups** are `raw`, `lean`, `lean@fast` (as `lean.py run`), `lean@max` (and `--three-tools`) and `notrails` (`lean`
  without trails). Commit the branch with `setup --no-trails`: the bench gives each copy trails of its own.
- **It spends real usage:** tasks × setups × `--reps` sessions. Start with 3 tasks and `--reps 1`. If you reach a
  limit it stops, and the same command carries on later.
- **Sessions run commands without asking.** They work in copies of the project, but are not sandboxed, so only use
  tasks you trust.
- **If `.claude/` is in your `.gitignore`,** add the settings with `git add -f`, or the copies will not have them.
- **It only compares like with like:** the table covers just the tasks that every setup finished. Look at how many passed before
  you look at the cost.

Checks a task can have: `reply_has` (words in the answer), `file_has` (a pattern in a file), `unchanged` (no file
touched) and `command` (has to exit with 0).
