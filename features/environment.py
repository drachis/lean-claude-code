import os
import stat
import shutil
import tempfile
from pathlib import Path


def before_scenario(context, scenario):
    context.tmp = Path(tempfile.mkdtemp())
    context.env = {"CLAUDE_CONFIG_DIR": str(context.tmp), **{k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "FORCE_PROMPT"))}}


def after_scenario(context, scenario):
    if server := getattr(context, "server", None):     # it works in the folder that is about to go
        server.stdin.close()
        server.wait(10)
        server.stdout.close()

    def force(remove, path, _):
        os.chmod(path, stat.S_IWRITE)
        remove(path)
    shutil.rmtree(context.tmp, onerror=force)
