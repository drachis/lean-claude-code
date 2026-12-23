# Lean Claude Code

A setup that makes small, well-defined code tasks in Claude Code cheaper, and a bench to check that on your own project.

On eight small tasks in one real project (a Godot game, with Sonnet), the files alone cut the estimated cost by **60%**,
and everything together by **82%**. Every run passed its check. [Results](#results) and [limits](#limits) are below.

It is a few Python scripts. [uv](https://docs.astral.sh/uv/) fetches the Python they need; there are no packages.

## What it does

| part | what changes | where |
|---|---|---|
| Fewer tools | Denies about 25 built-in tools a small edit does not need. Their descriptions otherwise sit in the context of every request | `.claude/settings.json` |
| Test list | Says which tests mention which source file, so a session need not search or run the whole suite | `CLAUDE.md` |
| Word list | About ten lines you write: what users call things, and what the code calls them | `CLAUDE.md` |
| 5-minute cache | Writes the prompt cache at the 5-minute price, not the dearer 1-hour one | `lean.py run` |
| Low effort | `--effort low` | `lean.py run` |
| Trails (optional) | Hooks that remember where work went, and offer it to later requests that sound alike | `setup --trails` |
| Short system prompt (optional) | Three sentences in place of Claude Code's own | `--short-prompt` |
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
uv run --project PATH/TO/lean-claude-code PATH/TO/lean-claude-code/lean.py run --short-prompt --three-tools -p "Make failed uploads retry 5 times"
```

**To undo it:** revert the commit, or remove the marked block in `CLAUDE.md` and the `deny` entries. For trails, delete
`.claude/trails/` and the three hooks in `.claude/settings.local.json`.

## Trails, for projects with a long history

Add `--trails` to the setup command. Three hooks then run beside your sessions, and nothing is asked of the model:

- **From git:** a request is matched against the subjects of up to 10,000 past commits, and the files those commits
  changed are offered as hints. This works from the first session.
- **From sessions:** the places a session edited, or opened and named in its answer, go into a small map with the words
  you used. Places used often and lately stay; the rest fade out.

It is all local Python and git, with no model calls, and git is only read. The hints do go into the session's context, up
to about ten paths. The hooks and the map are yours alone: the map holds words from your requests, so git ignores it, and
the hooks are in `settings.local.json` because they use this repo's Python by its full path. **Run setup again if you move
this repo.** Sizes are project settings in `.claude/trails/config.json`.

**Do they help? Finding files: yes, more so with a longer history. Cost: not shown.** We replayed two public projects: each
of the latest commits was taken as a request, and only the commits before it were searched. How often one of five
guesses was a file the commit changed:

| history searched | Godot engine (282 commits tried) | guessing its 5 busiest files | TIC-80 (261 tried) | guessing its 5 busiest files |
|---|---|---|---|---|
| 25 commits | 5% | 4% | 27% | 39% |
| 100 | 11% | 6% | 39% | 43% |
| 400 | 21% | 7% | 47% | 45% |
| 1,000 | 30% | 9% | 49% | 37% |
| 3,000 (TIC-80: 2,647) | 41% | 11% | 52% | 29% |
| 10,000 | 49% | 6% | | |
| 29,700 | 54% | 5% | | |

- **Below a few hundred commits it is no better than guessing** the busiest files.
- **Commit subjects are an easy test,** as people who know the code write them. Of six TIC-80 bugs we worded as a user
  would, an earlier version of the git hints named the right file for two.
- **Live, we saw no saving.** On those six (12 sessions, that same version, a map made from git alone), a question cost
  $0.058 with trails and $0.061 without (36 sessions), which is noise. 7 of 12 named the file the real fix changed,
  against 26 of 36 without, so hints can also mislead.
- **Not measured:** what a map gains from weeks of your own sessions, which is what it is for.

Check your own project first; it starts no session: `uv run bench/replay.py PATH/TO/PROJECT`

## Results

This repo's own scripts, December 2026: the same 8 tasks for every setup, run side by side, one session each, Sonnet 5.5.
Six tasks were small edits and two were questions about the code. Figures are means per task.

| setup | passed | $ est. | input tokens | output tokens | $ against raw |
|---|---|---|---|---|---|
| `raw`: Claude Code as it comes, no `CLAUDE.md` | 8/8 | $0.098 | 211k | 877 | |
| `lean`: the files only | 8/8 | $0.039 | 49k | 818 | -60% |
| `lean@fast`: and `lean.py run` | 8/8 | $0.024 | 39k | 584 | -75% |
| `lean@max`: and `--short-prompt --three-tools` | 8/8 | $0.018 | 25k | 408 | -82% |

A round just before it, with one line of the test list worded differently, gave -62%, -76% and -82%, also 32 of 32.

Input counts cached tokens too. MCP servers were off in every setup. With one run each, small gaps mean little. Sessions
ran close together, so they shared warm caches; a session on its own gains less from the 5-minute cache.

Earlier rounds, with a hand-tuned version of the same files on the same 8 tasks, came out alike: raw $0.102 (48 runs, 46
passed), files $0.031 (16 of 16), everything $0.017 (16 of 16). Raw ran in earlier rounds than the others there.

**Is the work as good?** The checks only see whether the requested change was made, so we also looked further:

- Lean sessions ran tests after 15 of their 18 edits, raw ones after 1 of 6. In the earlier rounds raw always ran them
  and the lean setups did in 10 to 12 of 12 runs. `bench/tested.py` counts this.
- We read the edits of the round before side by side. They matched, except on a task that added a keyboard shortcut:
  raw also fixed a side effect (the key would press the last button clicked) and the lean setups did not. Over all
  rounds raw caught it in 2 of 8 runs, and lean setups once in many more. Review the result as you would any change.
- Time is not a clear gain: lean sessions spent less time in the model, but several ran tests that raw skipped.

**One larger task,** a change across two systems, varied too much to give a saving: raw cost $0.20 and $0.23, the files
alone $0.09, $0.09, $0.21 and $0.35, and everything together $0.10 and $0.15.

**Haiku 5.5** with the files and the 5-minute cache cost $0.003 a task and read 95k tokens, more than twice what Sonnet
read. 14 of 16 runs passed; both misses set the right value and also made a refactor nobody asked for.

## Limits

- **Small tasks only.** One file or a few, with a clear goal. We have not shown this on long or open-ended work.
- **Other projects are untested.** The savings are from one project and mostly Sonnet. Use the bench before relying on it.
- **$ is Claude Code's own estimate at API prices.** How a monthly plan counts cached tokens or other models is not in
  these logs, so the effect on plan limits is unknown.
- **The 5-minute cache costs more after a break.** If you leave a session idle for over 5 minutes, its context is
  written again. For slow, stop-and-start work, start `claude` normally.
- **`--short-prompt` removes Claude Code's own instructions,** including its guidance on being careful with risky
  commands. Use it for contained tasks in a project under git.
- **The test list is a text match.** It says which tests mention a file, not which ones fully cover it.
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

`uv run python -m unittest discover tests` starts no Claude session. GitHub runs it on macOS, Linux and Windows. The
measurements above were made on Windows; no real session has been run on macOS yet.
