"""uv run python -m unittest discover tests   (starts no Claude session)"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
import bench  # noqa: E402
import lean  # noqa: E402
import trails  # noqa: E402


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for path, body in {"src/upload.py": "X = 1\n", "src/lonely.py": "", "tests/test_up.py": "from src import upload\n",
                           "CLAUDE.md": "# Mine\nkeep this\n",
                           ".claude/settings.json": '{"model": "opus", "permissions": {"deny": ["Task", "Bash(rm:*)"]}}'}.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(body, "utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)

    def run_setup(self, *more):
        return subprocess.run([sys.executable, str(ROOT / "lean.py"), "setup", str(self.root), "--test-command",
                               "pytest {tests}", *more], capture_output=True, text=True)


class Setup(Project):
    def test_adds_to_what_is_there_and_can_be_repeated(self):
        self.assertEqual(self.run_setup("--keep", "Skill").returncode, 0)
        notes = (self.root / "CLAUDE.md").read_text("utf-8")
        rules = json.loads((self.root / ".claude/settings.json").read_text("utf-8"))
        self.assertIn("keep this", notes)
        self.assertIn("- src/upload.py: tests/test_up.py", notes)
        self.assertNotIn("lonely", notes)
        self.assertEqual(rules["model"], "opus")
        self.assertIn("Bash(rm:*)", rules["permissions"]["deny"])
        self.assertEqual(rules["permissions"]["deny"].count("Task"), 1)
        self.assertNotIn("Skill", rules["permissions"]["deny"])
        self.run_setup("--keep", "Skill")
        self.assertEqual(notes, (self.root / "CLAUDE.md").read_text("utf-8"))

    def test_dry_run_and_broken_settings_change_nothing(self):
        self.run_setup("--dry-run")
        self.assertNotIn("lean:tests", (self.root / "CLAUDE.md").read_text("utf-8"))
        (self.root / ".claude/settings.json").write_text("{oops", "utf-8")
        self.assertNotEqual(self.run_setup().returncode, 0)
        self.assertNotIn("lean:tests", (self.root / "CLAUDE.md").read_text("utf-8"))


class Trails(Project):
    def hook(self, mode, **event):
        return subprocess.run([sys.executable, "-I", str(self.root / ".claude/trails/trails.py"), mode], input=json.dumps({"cwd": str(self.root), **event}),
                              capture_output=True, text=True, encoding="utf-8", check=True).stdout

    def work(self, session, prompt, path, new):
        said = self.hook("prompt", session_id=session, prompt=prompt)
        self.hook("tool", session_id=session, tool_name="Edit", tool_input={"file_path": str(self.root / path), "new_string": new})
        return said

    def test_a_later_request_is_offered_the_place(self):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "Archive expired invoices nightly"],
                       cwd=self.root, check=True)
        (self.root / "src/upload.py").write_text("X = 1\n\ndef send(f):\n    retries = 5\n", "utf-8")
        self.assertIn("trails: ok, 1 commits", self.run_setup("--trails").stdout)
        self.run_setup("--trails")
        rules = json.loads((self.root / ".claude/settings.local.json").read_text("utf-8"))
        self.assertEqual([len(rules["hooks"][e]) for e in ("UserPromptSubmit", "PostToolUse", "Stop")], [1, 1, 1])
        # two sessions at once, each with its own record
        self.assertEqual(self.work("a", "Retry failed uploads five times", "src/upload.py", "retries = 5"), "")
        self.work("b", "Rename the lonely module header", "src/lonely.py", "")
        self.hook("stop", session_id="a", last_assistant_message="Done.")
        self.hook("stop", session_id="b", last_assistant_message="Done.")
        said = self.hook("prompt", session_id="c", prompt="Failed uploads should retry only twice")
        self.assertIn("src/upload.py:send (1x)", said)
        self.assertEqual(self.hook("prompt", session_id="d", prompt="Thanks, that upload looks good"), "")
        self.assertNotIn("lonely", said)
        # and the git search, with commits made after it was first read
        self.assertIn("src/upload.py", self.hook("prompt", session_id="d", prompt="Expired invoices are missing"))
        (self.root / "src/lonely.py").write_text("Y = 2\n", "utf-8")
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "Rotate signing certificates",
                        "src/lonely.py"], cwd=self.root, check=True)
        self.assertIn("src/lonely.py", self.hook("prompt", session_id="e", prompt="Which signing certificates expire?"))
        self.assertFalse((self.root / ".claude/trails/error.txt").exists())
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)
        staged = subprocess.run(["git", "ls-files", ".claude/trails"], cwd=self.root, capture_output=True, text=True).stdout
        self.assertNotIn("MAP.md", staged)

    def test_a_place_that_was_searched_and_named_is_kept(self):
        (self.root / "src/upload.py").write_text("class Sender:\n    def send(self):\n        pass\n", "utf-8")
        self.run_setup("--trails")
        full = str(self.root / "src" / "upload.py")
        self.hook("prompt", session_id="a", prompt="Which code sends uploads abroad?")
        self.hook("tool", session_id="a", tool_name="Grep", tool_input={"pattern": "send"},
                  tool_response={"content": f"{full}:2:    def send(self):\n{full}:3:        pass"})
        self.hook("stop", session_id="a", last_assistant_message="It is `src/upload.py:Sender::send`, not `src/lonely.py`.")
        kept = (self.root / ".claude/trails/MAP.md").read_text("utf-8")
        self.assertIn("- src/upload.py:send |", kept)
        self.assertNotIn("lonely", kept)

    def test_a_full_map_still_takes_new_places(self):
        cfg = {**trails.DEFAULTS, "cap_lines": 3}
        rows = {}
        for _ in range(4):
            rows = trails.fold(rows, "old busy work", ["a.py", "b.py", "c.py"], "2026-01-01", cfg)
        rows = trails.fold(rows, "brand new feature", ["d.py"], "2026-07-01", cfg)
        self.assertIn("d.py", rows)
        self.assertEqual(len(rows), 3)
        self.assertEqual(trails.read_map(trails.write_map(rows)), rows)


class Bench(unittest.TestCase):
    def test_a_flag_follows_the_list_of_tools(self):
        args, env = lean.cheap(short_prompt=True, three_tools=True)
        self.assertTrue(args[args.index("--tools") + 2].startswith("--"))
        self.assertEqual(env, {"FORCE_PROMPT_CACHING_5M": "1"})

    def test_the_report_only_counts_tasks_every_setup_finished(self):
        def row(setup, task, usd):
            return {"state": "done", "setup": setup, "task": task, "usd": usd, "input": 1000, "output": 10, "passed": True}
        text = bench.report([row("raw", "a", 0.10), row("raw", "big", 9.0), row("lean", "a", 0.04)])
        self.assertIn("1 tasks that every setup finished: a", text)
        self.assertIn("-60%", text)
        self.assertIn("nothing fair", bench.report([row("raw", "a", 1), row("lean", "b", 1)]))


if __name__ == "__main__":
    unittest.main()
