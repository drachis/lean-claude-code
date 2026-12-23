"""Would trails' git search help on this project? Replays its history; starts no Claude session.

    uv run bench/replay.py PROJECT [--last 200] [--commits 10000]

Each of the latest commits is taken as a request, its subject as the words. From only the commits before it, the
search names up to five files. A hit is when one of them is a file the commit changed. "busiest" is the plain guess to
beat: the five files changed most often. Every row tries the same commits. Subjects are written by people who know the
code, so real requests match less well than this.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trails as T  # noqa: E402


GUESSES = 5


def to_try(log: list, last: int) -> dict[int, set[str]]:
    """Which of the latest commits are tried, and the files to find: the same for every length of history."""
    first, known, found = len(log) - last, set(), {}
    for i, (_, subject, files) in enumerate(log):
        if i >= first and len(files) <= T.SWEEP and len(T.words(subject)) >= 2 and known & set(files):
            found[i] = known & set(files)              # a commit of only new files has nothing to find
        known.update(files)
    return found


def replay(log: list, last: int, back: int) -> tuple[int, int, dict[str, int], int]:
    """log is oldest first; the search sees the `back` commits before the one tried.
    Returns back, the commits tried, the hits, and how often the search had a guess."""
    past = [(T.words(subject), files if len(files) <= T.SWEEP else []) for _, subject, files in log]
    hits, spoke, tried = Counter(), 0, to_try(log, last)
    for i, want in tried.items():
        seen = past[max(0, i - back):i]
        found = T.from_git(past[i][0], seen, GUESSES)
        busiest = Counter(f for _, files in seen for f in files).most_common(GUESSES)
        spoke += bool(found)
        hits["search"] += bool(want & set(found))
        hits["busiest"] += bool(want & {f for f, _ in busiest})
    return back, len(tried), hits, spoke


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("project", type=Path)
    p.add_argument("--last", type=int, default=200, help="how many commits to try")
    p.add_argument("--commits", type=int, default=10000, help="how far back to read")
    a = p.parse_args()
    log = T.history(a.project.resolve(), a.commits)[::-1]
    last = min(a.last, len(log) // 2)
    print(f"{len(log)} commits read, the latest {last} looked at. Hits in {GUESSES} guesses:")
    print(f"{'history':>8}{'tried':>7}{'search':>8}{'busiest':>9}{'search had a guess':>20}")
    full = len(log) - last
    lengths = [n for n in (25, 100, 400, 1000, 3000, 10000, 30000) if n < full] + [full]
    with ProcessPoolExecutor(min(len(lengths), 8)) as pool:
        for back, n, hits, spoke in pool.map(replay, repeat(log), repeat(last), lengths):
            print(f"{back:>8}{n:>7}{hits['search'] / max(n, 1):>8.0%}{hits['busiest'] / max(n, 1):>9.0%}{spoke / max(n, 1):>20.0%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
