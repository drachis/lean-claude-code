"""Read stream-json transcripts of headless runs and say where each run's tokens went.

    uv run bench/audit.py <run.jsonl> ...

Per turn: the context the model read (fresh input + cache read + cache write),
what it wrote, the tool it called and how big that tool's answer was.
"""
import json
import sys
from pathlib import Path


def audit(path: Path) -> dict:
    turns, results, final = [], {}, None
    seen = set()
    for line in path.read_text("utf-8", "replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            msg = ev["message"]
            u = msg.get("usage", {})
            key = msg.get("id")
            calls = [f"{b['name']}({_args(b.get('input', {}))})" for b in msg.get("content", []) if b.get("type") == "tool_use"]
            if key in seen and turns:
                turns[-1]["calls"] += calls
                continue
            seen.add(key)
            turns.append({"context": u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                          "new": u.get("cache_creation_input_tokens", 0) + u.get("input_tokens", 0),
                          "out": u.get("output_tokens", 0), "calls": calls})
        elif ev.get("type") == "user":
            for b in ev["message"].get("content", []) if isinstance(ev["message"].get("content"), list) else []:
                if b.get("type") == "tool_result":
                    c = b.get("content")
                    text = c if isinstance(c, str) else " ".join(x.get("text", "<image>") if x.get("type") == "text" else "<image 1.6k>" for x in c or [])
                    results[b["tool_use_id"]] = len(text)
        elif ev.get("type") == "result":
            final = ev
    return {"turns": turns, "results": results, "final": final}


def _args(a: dict) -> str:
    text = ", ".join(f"{k}={str(v)[:40]!s}" for k, v in a.items() if k not in ("description",))
    return text[:90]


if __name__ == "__main__":
    total = []
    for p in sys.argv[1:]:
        a = audit(Path(p))
        f = a["final"] or {}
        u = f.get("usage", {})
        print(f"\n## {Path(p).stem}: {len(a['turns'])} model calls, cost ${f.get('total_cost_usd', 0):.3f}, "
              f"input {u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0):,}, output {u.get('output_tokens', 0):,}")
        total.append((Path(p).stem, len(a["turns"]), f.get("total_cost_usd", 0)))
        for i, t in enumerate(a["turns"], 1):
            print(f"  {i:2} context {t['context']:7,}  +{t['new']:6,} new  out {t['out']:5,}  {'; '.join(t['calls']) or '(answer)'}")
    if total:
        print("\nrun, model calls, cost")
        for name, n, cost in total:
            print(f"{name}, {n}, ${cost:.3f}")
        print(f"mean ${sum(c for *_, c in total) / len(total):.3f} a run")
