"""Would trails' git search help on this project? Replays its history; starts no Claude session.

    uv run bench/replay.py PROJECT [--last 300]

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


def replay(log: list, last: int, back: int, skip: int) -> tuple[int, int, int, int]:
    """Each commit is asked about before it is learned. The `back` commits before the first one tried are learned with
    their words; older ones only for the files they left. Returns back, commits tried, hits, and hits of "busiest"."""
    s, busy, tried, hits, plain = T.Search(), Counter(), 0, 0, 0
    first = len(log) - last - skip
    for i, (subject, changes) in enumerate(log[:len(log) - skip]):
        known = i >= first - back
        want = {c[1] for c in changes if c[0] != "A"} & s.number.keys()
        if i >= first and want and len(changes) <= T.SWEEP and len(T.words(subject)) >= 2:
            tried += 1
            hits += bool(want & set(s.ask(T.words(subject), GUESSES)))
            plain += bool(want & {f for f, _ in busy.most_common(GUESSES)})
        s.learn(subject if known else "", changes)
        if known and len(changes) <= T.SWEEP:
            busy.update(c[-1] for c in changes)
    return back, tried, hits, plain


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("project", type=Path)
    p.add_argument("--last", type=int, default=300, help="how many commits to look at")
    p.add_argument("--skip", type=int, default=0, help="leave out this many of the newest, such as to tune on older ones")
    a = p.parse_args()
    log = T.history(a.project.resolve())
    last = min(a.last, (len(log) - a.skip) // 2)
    full = len(log) - last - a.skip
    print(f"{len(log)} commits. A changed file is among {GUESSES} guesses:")
    print(f"{'history':>8}{'tried':>7}{'search':>8}{'busiest':>9}")
    lengths = [n for n in (0, 25, 100, 400, 1000, 3000, 10000, 30000) if n < full] + [full]
    with ProcessPoolExecutor(min(len(lengths), 5)) as pool:
        for back, n, hits, plain in pool.map(replay, repeat(log), repeat(last), lengths, repeat(a.skip)):
            print(f"{back:>8}{n:>7}{hits / max(n, 1):>8.0%}{plain / max(n, 1):>9.0%}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
