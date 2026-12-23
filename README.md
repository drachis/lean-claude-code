# Lean Claude Code

A setup that makes small, well-defined code tasks in Claude Code cheaper, and a bench to check that on your own project.

On eight small tasks in one real project (a Godot game, with Sonnet), the files alone cut the estimated cost by **60%**,
and everything together by **82%**. Every run passed its check. [Results](#results) and [limits](#limits) are below.

It is two Python scripts with no packages to install.

## What it does

| part | what changes | where |
|---|---|---|
| Fewer tools | Denies about 25 built-in tools a small edit does not need. Their descriptions otherwise sit in the context of every request | `.claude/settings.json` |
| Test list | Says which tests mention which source file, so a session need not search or run the whole suite | `CLAUDE.md` |
| Word list | About ten lines you write: what users call things, and what the code calls them | `CLAUDE.md` |
| 5-minute cache | Writes the prompt cache at the 5-minute price, not the dearer 1-hour one | `lean.py run` |
| Low effort | `--effort low` | `lean.py run` |
| Short system prompt (optional) | Three sentences in place of Claude Code's own | `--short-prompt` |
| Three tools (optional) | Only Bash, Read and Edit | `--three-tools` |

## Set it up

You need Python 3.10+, git, and Claude Code signed in (written against 2.1.353). Commit your project first, so git can
undo everything. On macOS and Linux, use `python3`.

**1. Get this repo**

```
git clone https://github.com/drachis/lean-claude-code
cd lean-claude-code
```

**2. See what would change, then do it.** `{tests}` stands for the test files a session picks.

```
python lean.py setup PATH/TO/PROJECT --test-command "pytest {tests}" --dry-run
python lean.py setup PATH/TO/PROJECT --test-command "pytest {tests}"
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
python PATH/TO/lean-claude-code/lean.py run
python PATH/TO/lean-claude-code/lean.py run --short-prompt --three-tools -p "Make failed uploads retry 5 times"
```

**To undo it:** revert the commit, or remove the marked block in `CLAUDE.md` and the `deny` entries.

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
- **Other projects are untested.** All of this is one project and mostly Sonnet. Use the bench before relying on it.
- **$ is Claude Code's own estimate at API prices.** How a monthly plan counts cached tokens or other models is not in
  these logs, so the effect on plan limits is unknown.
- **The 5-minute cache costs more after a break.** If you leave a session idle for over 5 minutes, its context is
  written again. For slow, stop-and-start work, start `claude` normally.
- **`--short-prompt` removes Claude Code's own instructions,** including its guidance on being careful with risky
  commands. Use it for contained tasks in a project under git.
- **The test list is a text match.** It says which tests mention a file, not which ones fully cover it.
- **What did not help here:** a full map of the code, an index file, notes in every folder, headers in every script,
  and a map that sessions update as they work. Ten lines of vocabulary did as well or better.

## Measure it on your project

Commit the setup on a branch of its own (here `lean`), write a few tasks with checks as in
[bench/tasks.example.json](bench/tasks.example.json), then:

```
python bench/bench.py my_tasks.json --project PATH/TO/PROJECT --raw main --lean lean --out runs/r1
python bench/view.py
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

`python -m unittest discover tests` starts no Claude session.
