"""A live page of the token bench runs: uv run bench/view.py, then open http://127.0.0.1:8770

This file only reads the runs and serves them as JSON; view.html draws them, with Vega-Lite for the charts and
Pico.css for the page.

    /                     the page (view.html)
    /runs.json            every run of every round, one flat row each
    /run.json?round=&run= one run turn by turn, with its answer
    /file?round=&f=       a run's saved .diff or .tests

Input counts new input and cache reads together, as the context the model read; output is what it wrote. The "$" is
the CLI's own estimate at API prices, not a plan's cost.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).parent))
from audit import audit  # noqa: E402

BENCH = Path(os.environ.get("TOKEN_BENCH", Path(__file__).resolve().parents[1] / "runs"))
PORT = int(os.environ.get("PORT", "8770"))
# A setup may hold @ (lean@fast); a task never holds a dash.
RUN = re.compile(r"^(?P<setup>[a-z][\w+@]*?(?:-[a-z]+)*?)-(?P<task>\d?[a-z_0-9]+)-r(?P<rep>\d+)$")
STALE = 15 * 60   # an unfinished run whose file has been still this long was stopped
_seen: dict[Path, tuple] = {}


def result_of(path: Path) -> dict | None:
    """The run's closing "result" event: the last line that is one, None while the run is going."""
    for line in reversed(path.read_bytes().splitlines()):
        if b'"result"' in line:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "result":
                return e
    return None


def summary(path: Path) -> dict:
    st = path.stat()
    stamp = (st.st_mtime_ns, st.st_size)
    if _seen.get(path, (None,))[0] != stamp:
        f = result_of(path)
        if f:
            u = f.get("usage") or {}
            new = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
            cached, out, turns = u.get("cache_read_input_tokens", 0), u.get("output_tokens", 0), f.get("num_turns", 0)
        else:
            ts = audit(path)["turns"]
            new, out, turns = sum(t["new"] for t in ts), sum(t["out"] for t in ts), len(ts)
            cached = sum(t["context"] - t["new"] for t in ts)
        m = RUN.match(path.stem)
        _seen[path] = (stamp, {
            "round": path.parent.name, "run": path.stem, "setup": m["setup"] if m else path.stem,
            "task": m["task"] if m else "?", "rep": int(m["rep"]) if m else 1,
            "state": "running" if not f else "error" if f.get("is_error") or new + cached == 0 else "done",
            "input": new + cached, "new": new, "cached": cached, "output": out, "turns": turns,
            "usd": (f or {}).get("total_cost_usd") or 0, "seconds": (f or {}).get("duration_ms", 0) / 1000})
    row = dict(_seen[path][1])
    if row["state"] == "running" and time.time() - st.st_mtime > STALE:
        row["state"] = "stopped"
    try:
        row["passed"] = bool(json.loads(path.with_suffix(".check").read_text("utf-8"))["ok"])
    except (OSError, ValueError, KeyError):
        row["passed"] = None
    row["files"] = [s for s in ("diff", "tests") if path.with_suffix("." + s).exists()]
    return row


def runs(bench: Path = BENCH) -> list[dict]:
    """Every run, the newest round first."""
    by_round = []
    for d in (bench.iterdir() if bench.exists() else []):
        files = sorted(d.glob("*.jsonl")) if d.is_dir() else []
        if files:
            by_round.append((max(p.stat().st_mtime for p in files), [summary(p) for p in files]))
    rows = [r for _, rs in sorted(by_round, key=lambda x: -x[0]) for r in rs]
    return rows


def inside(*parts: str) -> Path | None:
    """A file of the bench folder, or None: a request may not reach outside it."""
    p = BENCH.joinpath(*parts).resolve()
    return p if BENCH.resolve() in p.parents and p.is_file() else None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        q = {key: v[0] for key, v in parse_qs(u.query).items()}
        kind, body = "application/json", None
        if u.path == "/runs.json":
            body = json.dumps(runs())
        elif u.path == "/run.json":
            p = inside(q.get("round", ""), q.get("run", "") + ".jsonl")
            if p:
                a = audit(p)
                body = json.dumps({"turns": a["turns"], "answer": (a["final"] or {}).get("result", ""),
                                   "ask": p.with_suffix(".ask").read_text("utf-8") if p.with_suffix(".ask").exists() else ""})
        elif u.path == "/file":
            p = inside(q.get("round", ""), q.get("f", ""))
            if p and p.suffix in (".diff", ".tests"):
                kind, body = "text/plain", p.read_text("utf-8", "replace")
        elif u.path == "/":
            kind, body = "text/html", Path(__file__).with_name("view.html").read_text("utf-8")
        data = (body if body is not None else "not found").encode("utf-8")
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", f"{kind if body is not None else 'text/plain'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"token bench view: http://127.0.0.1:{PORT}  (reading {BENCH})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
