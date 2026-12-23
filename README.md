# Lean Claude Code

A setup that makes small, well-defined code tasks in Claude Code cheaper, and a bench to check that on your own project.

On eight small tasks in one real project (a Godot game, with Sonnet), the files alone cut the estimated cost by **61%**,
and everything together by **77%**. Every run passed its check. [Results](#results) and [limits](#limits) are below.

It is a few Python scripts. [uv](https://docs.astral.sh/uv/) fetches the Python they need; there are no packages.

## What it does

| part | what changes | where |
|---|---|---|
| Fewer tools | Denies about 25 built-in tools a small edit does not need. Their descriptions otherwise sit in the context of every request | `.claude/settings.json` |
| Test list | Says which tests mention which source file, so a session need not search or run the whole suite | `CLAUDE.md` |
| Word list | About ten lines you write: what users call things, and what the code calls them | `CLAUDE.md` |
| 5-minute cache | Writes the prompt cache at the 5-minute price, not the dearer 1-hour one | `lean.py run` |
| Low effort | `--effort low` | `lean.py run` |
| Trails | Hooks that remember where work went, and offer it to later requests that sound alike | `.claude/settings.local.json`, yours alone |
| The game's own MCP (optional) | Tells a session what the game is, [as its players know it](#the-game-as-software-with-an-mcp-of-its-own) | a plugin, and `.game/` in the game |
| Three tools (optional) | Only Bash, Read and Edit | `--three-tools` |

## Set it up

You need git, [uv](https://docs.astral.sh/uv/getting-started/installation/), and Claude Code signed in (written against
2.1.353). It works the same on macOS, Linux and Windows. Commit your project first, so git can undo everything.

**1. Get this repo**

```
git clone https://github.com/drachis/lean-claude-code
cd lean-claude-code
uv sync
```

`uv sync` downloads Python 3.12 if uv does not have it yet and makes a `.venv` here. Your own Python is not touched.

**2. See what would change, then do it.** `{tests}` stands for the test files a session picks.

```
uv run lean.py setup PATH/TO/PROJECT --test-command "pytest {tests}" --dry-run
uv run lean.py setup PATH/TO/PROJECT --test-command "pytest {tests}"
```

- Your own `CLAUDE.md` text and settings are kept. Run it again when tests are added; only its own block is rewritten.
- `--keep Skill,ToolSearch,WebFetch` leaves those tools on. **Keep `ToolSearch` if you use MCP servers**: their tools
  may load through it.
- **On Windows without Git Bash, use `--keep PowerShell`**, or the session has no shell. `--three-tools` needs Bash.
- The settings apply to everyone who uses the project. `--local` changes only yours (`settings.local.json`).

**3. Write the word list** at the end of the project's `CLAUDE.md`. Ten lines or so:

```
## Words: the user's, then the code's
- basket = cart: src/cart/store.ts
- the welcome screen = src/pages/onboarding.tsx
- saved settings = src/prefs.py:save_settings
```

Or ask Claude Code for a draft, and check every line. Sessions believe what is written there: in our tests one wrong
line went with four needless refactors.

> Read this project and draft a "## Words" list for CLAUDE.md: at most ten lines, each a word a user of this product
> would use, then the code's name for it and the file. Only include words that a search for the user's word would not
> find. Open each file you name.

**4. Start sessions with it.** From the project's folder; anything `lean.py` does not know is passed to `claude`:

```
uv run --project PATH/TO/lean-claude-code PATH/TO/lean-claude-code/lean.py run
uv run --project PATH/TO/lean-claude-code PATH/TO/lean-claude-code/lean.py run --three-tools -p "Make failed uploads retry 5 times"
```

**To undo it:** revert the commit, or remove the marked block in `CLAUDE.md` and the `deny` entries. For trails, run setup
with `--no-trails`, then delete `.claude/trails/`.

## Trails, for projects with a long history

Setup turns trails on; `--no-trails` leaves them out, or turns them off again. Three hooks run beside your sessions, and
nothing is asked of the model:

- **From git:** a request is matched against the subjects of all past commits and the words in file paths, and the files
  they point to are offered as hints. It follows renames, and works from the first session.
- **From sessions:** the places a session edited, or opened and named in its answer, go into a small map with the words
  you used. Places used often and lately stay; the rest fade out.

It is all local Python and git, with no model calls, and git is only read. The hints do go into the session's context, up
to about ten paths. The hooks and the map are yours alone: the map holds words from your requests, so git ignores it, and
the hooks are in `settings.local.json` because they use this repo's Python by its full path. **Run setup again if you move
this repo.** Sizes are project settings in `.claude/trails/config.json`.

Setup indexes the history once: about 15 seconds for the Godot engine's 47,559 commits. After that a request waits about half
a second there, and only new commits are read. Off-topic requests mostly get no hints: at least two of their words have
to point to a file.

**Do they help? In replays they find files well, and better with a longer history. In live sessions we have not measured a
gain.** They are on by default as a bet on long-lived projects.

We replayed two public projects. Each of the latest commits was taken as a request, and only what came before it was
searched. How often one of five guesses was a file the commit changed:

| commits searched | Godot engine (282 tried) | its 5 busiest files | TIC-80 (261 tried) | its 5 busiest files |
|---|---|---|---|---|
| none, only file paths | 23% | 6% | 52% | 45% |
| 100 | 26% | 6% | 56% | 44% |
| 1,000 | 42% | 9% | 69% | 44% |
| 3,000 (TIC-80: all 2,647) | 50% | 11% | 74% | 23% |
| 10,000 | 62% | 6% | | |
| 30,000 | 67% | 6% | | |
| all 47,259 | 64% | 6% | | |

- **Commit subjects are an easy test,** as people who know the code write them. We chose between ways of searching partly
  on these commits, so expect somewhat less elsewhere: on older TIC-80 commits, looked at separately, it was 63%.
- **Live, we saw no gain.** We described six TIC-80 bugs as a user would, on the project as it was before the fixes, and
  asked which file to change (Sonnet, three sessions each, every copy with trails of its own). The file named first was
  the right one in 10 of 18 sessions with trails and 10 of 18 without. A question cost $0.064 with and $0.059 without,
  which is within the spread between runs.
- **Not measured:** what the map gains from weeks of your own sessions, which is what it is for.
- **Tried and left out:** links between files that import each other. They made the search slightly worse on both projects.

Check your own project first; it starts no session: `uv run bench/replay.py PATH/TO/PROJECT`

## The game as software with an MCP of its own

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

You need not start from nothing:

- `/lean:explore` has a session play the game through your engine's MCP server, then write the moments from what it saw.
- `uv run game.py PROJECT`, in a clone of this repo, drafts the kinds of thing from your content files.

**Keep it right, together.**

- `/lean:retro` compares what finished tasks were asked with where they ended up, and proposes corrections as a diff: words that two
  or more tasks used for a moment that did not know them, and places they ended up in. The comparing is a script, not a model. It
  needs trails, and changes nothing until you say so, as a wrong entry would mislead everyone's later sessions.
- **Merging:** two people adding moments, or places to different moments, do not conflict. Words added on both sides are both kept
  (`merge=union`, which git does itself; we have not checked what GitHub's merge button does with it). Two people rewriting the same
  moment get an ordinary conflict, and until it is settled only that moment is left out.
- **On your build server:** `uv run game.py PROJECT --check` fails when a moment points at code that has moved or gone.

Without the plugin, `lean.py run --parts` starts a single session with the same tools.

**What has been tried.** On one small TIC-80 game with that engine's MCP server, a Sonnet session played it and wrote 11 moments
for $0.18, then corrected the names it had got wrong for $0.07. The times it gave for two of them were checked against the game and
held. On a larger Godot game, with Coding-Solo/godot-mcp and a helper to press buttons and take pictures, it wrote 8 moments for
$0.32 before it ran out of usage. Eight real playtest notes on that game were then looked up: its draft led to the right moment for 2,
one written by hand for 3. So treat a draft as a start. A single small change to the TIC-80 game cost about the same with and without
all this ($0.035 and $0.030, one run each), so no saving is claimed. It has not been tried with a Unity MCP server, or by a team.

## Results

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

## Limits

- **Small tasks only.** One file or a few, with a clear goal. We have not shown this on long or open-ended work.
- **Other projects are untested.** The savings are from one project and mostly Sonnet. Use the bench before relying on it.
- **$ is Claude Code's own estimate at API prices.** How a monthly plan counts cached tokens or other models is not in
  these logs, so the effect on plan limits is unknown.
- **The 5-minute cache costs more after a break.** If you leave a session idle for over 5 minutes, its context is
  written again. For slow, stop-and-start work, start `claude` normally.
- **Claude Code's own system prompt is left alone.** Replacing it saved a little more in our tests, but it drops guidance
  on risky commands and any system prompt you have customized.
- **The test list is a text match.** It says which tests mention a file, not which ones fully cover it.
- **`run --brief` is off for a reason.** It sends the parts of the code that match along with each request. It cost 19% less on
  6 bugs of one project and 15% less on 10 bugs of another, but there the range ran from 28% less to 6% more, and the typical
  run cost slightly more. Try it on your project before you keep it.
- **What did not help here:** a full map of the code, an index file, notes in every folder, and headers in
  every script. Ten lines of vocabulary did as well or better.

## Measure it on your project

Commit the setup on a branch of its own (here `lean`), write a few tasks with checks as in
[bench/tasks.example.json](bench/tasks.example.json), then:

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

## Tests

What each part should do is written as scenarios in [features/](features). `uv run --group test behave` checks them, with a
stand-in for Claude Code, so it uses no plan or credit. GitHub runs them on macOS, Linux and Windows. The
measurements above were made on Windows; no real session has been run on macOS yet.
