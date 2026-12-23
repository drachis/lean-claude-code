"""Stands in for Claude Code: writes down how it was started, runs the project's hooks through a shell the way Claude
Code does, does what the scenario said, and answers. Told what to do by $FAKE, a JSON file."""
import json
import os
import subprocess
import sys
from pathlib import Path

plan = json.loads(Path(os.environ["FAKE"]).read_text("utf-8"))
here = Path.cwd()
prompt = "" if sys.stdin is None or sys.stdin.isatty() or "-p" not in sys.argv else sys.stdin.read() if plan.get("stdin") else ""
session = str(os.getpid())


def rules(name):
    f = here / ".claude" / name
    return json.loads(f.read_text("utf-8")) if f.exists() else {}


def hooks(event, **data):
    said = ""
    if plan.get("no_hooks"):
        return said
    for name in ("settings.json", "settings.local.json"):
        for group in rules(name).get("hooks", {}).get(event, []):
            for hook in group["hooks"]:
                said += subprocess.run(hook["command"], shell=True, input=json.dumps({"cwd": str(here), "session_id": session, **data}),
                                       capture_output=True, text=True, encoding="utf-8").stdout
    if said or event == "Stop":
        print(json.dumps({"type": "system", "subtype": "hook_response", "hook_event": event, "output": said}))
    return said


told = hooks("UserPromptSubmit", prompt=prompt)
if plan.get("write"):
    (here / plan["file"]).write_text(plan["write"] + "\n", "utf-8")
hooks("PostToolUse", tool_name="Edit" if plan.get("write") else "Read",
      tool_input={"file_path": str(here / plan.get("file", "src/upload.py")), "new_string": plan.get("write", "")})
hooks("Stop", last_assistant_message=plan.get("answer", ""))
with open(os.environ["FAKE"] + ".log", "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": sys.argv[1:], "cache": os.environ.get("FORCE_PROMPT_CACHING_5M"), "cwd": str(here), "told": told,
                        "deny": len(rules("settings.json").get("permissions", {}).get("deny", [])),
                        "trails": "trails.py" in json.dumps(rules("settings.local.json"))}) + "\n")
print(json.dumps({"type": "result", "is_error": bool(plan.get("limit")), "result": "limit reached" if plan.get("limit") else plan.get("answer", ""),
                  "total_cost_usd": 0.01, "num_turns": 1, "duration_ms": 1000, "usage": {"input_tokens": 10, "output_tokens": 5}}))
sys.exit(plan.get("code", 0))
