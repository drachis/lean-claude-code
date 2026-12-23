import os
import stat
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def real_godot(context, scenario):
    """For scenarios tagged @godot: skipped where there is no Godot or no demo projects. GODOT_DEMOS says where those are."""
    import play
    context.demos = Path(os.environ.get("GODOT_DEMOS") or Path(__file__).resolve().parents[2] / "reference/godot-demos")
    try:
        context.real_godot = play.godot()
    except play.CannotPlay as e:
        return scenario.skip(str(e))
    if not (context.demos / "2d").is_dir():
        scenario.skip(f"no demo projects in {context.demos}")


def before_scenario(context, scenario):
    context.tmp = Path(tempfile.mkdtemp())
    context.env = {"CLAUDE_CONFIG_DIR": str(context.tmp), **{k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "FORCE_PROMPT"))}}
    if "godot" in scenario.effective_tags:
        real_godot(context, scenario)


def after_scenario(context, scenario):
    if server := getattr(context, "server", None):     # it works in the folder that is about to go
        server.stdin.close()
        server.wait(10)
        server.stdout.close()

    def force(remove, path, _):
        os.chmod(path, stat.S_IWRITE)
        remove(path)
    shutil.rmtree(context.tmp, onerror=force)
