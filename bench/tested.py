"""How often the sessions that changed files also ran tests: uv run bench/tested.py runs/r1 "run_tests|pytest" [task ...]

The bench's checks see whether the change was made, not whether the session checked its own work. This shows that.
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path


def ran(log: Path, pattern: str) -> bool:
    for line in log.read_text("utf-8", "replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        content = e["message"].get("content") if e.get("type") == "assistant" else None
        for b in content if isinstance(content, list) else []:
            if b.get("type") == "tool_use" and re.search(pattern, str(b["input"].get("command", ""))):
                return True
    return False


if __name__ == "__main__":
    count = defaultdict(lambda: [0, 0])
    for log in sorted(Path(sys.argv[1]).glob("*.jsonl")):
        setup, task, _ = log.stem.rsplit("-", 2)
        diff = log.with_suffix(".diff")
        if diff.exists() and diff.stat().st_size > 2 and (len(sys.argv) < 4 or task in sys.argv[3:]):
            count[setup][0] += ran(log, sys.argv[2])
            count[setup][1] += 1
    for setup, (tested, edits) in count.items():
        print(f"{setup:40} ran tests in {tested} of {edits} runs that changed files")
