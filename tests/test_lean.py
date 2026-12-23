"""python -m unittest discover tests   (starts no Claude session)"""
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


class Setup(unittest.TestCase):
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
