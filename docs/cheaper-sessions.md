# Cheaper sessions for small tasks

[Back to the README](../README.md)

For any kind of project, not only games.

| part | what changes | where |
|---|---|---|
| Fewer tools | Denies about 25 built-in tools a small edit does not need. Their descriptions otherwise sit in the context of every request | `.claude/settings.json` |
| Test list | Says which tests mention which source file, so a session need not search or run the whole suite | `CLAUDE.md` |
| Word list | About ten lines you write: what users call things, and what the code calls them | `CLAUDE.md` |
| [Trails](trails.md) | Hooks that remember where work went, and offer it to later requests that sound alike | `.claude/settings.local.json`, yours alone |
| 5-minute cache | Writes the prompt cache at the 5-minute price, not the dearer 1-hour one | `lean.py run` |
| Low effort | `--effort low` | `lean.py run` |
| Three tools (optional) | Only Bash, Read and Edit | `lean.py run --three-tools` |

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
