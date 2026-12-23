# Trails: where earlier work went

[Back to the README](../README.md)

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
