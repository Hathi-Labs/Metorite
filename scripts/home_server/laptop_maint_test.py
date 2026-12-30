"""The parts of the sweep that only Windows can prove (task 7235). laptop_maint.test.ps1 starts it.

It makes one worktree with a junction in it, and the sweep removes that worktree. The folder
behind the junction must stay. It runs on a GitHub runner only.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import maint  # noqa: E402
import sweep  # noqa: E402

if not os.environ.get("GITHUB_ACTIONS"):
    sys.exit("It runs on a GitHub runner only.")

bash = sweep.find_bash()
print("bash:", bash)
assert bash and "system32" not in bash.lower(), "that is the bash of WSL"


def freeze(now: str) -> int:
    return subprocess.run([bash, str(HERE.parent / "release_freeze.sh")], capture_output=True, timeout=120,
                          env={**maint.child_env(), "GH_REPO": maint.gh_repo(), "PREMERGE_NOW": now}).returncode


# 2027-01-05, 08:00 and 12:30 UTC. The rule must answer both: a bash that cannot run it always says "freeze".
print("freeze at 08:00 and 12:30:", freeze("1799136000"), freeze("1799152200"))
assert freeze("1799136000") == 0 and freeze("1799152200") != 0

root = Path(tempfile.mkdtemp()).resolve()  # git lists the long name of a folder
kept = root / "kept"
kept.mkdir()
(kept / "file.txt").write_text("work", encoding="utf-8")
tree = root / "wt-junction"
subprocess.run(["git", "-C", str(maint.REPO), "worktree", "add", "-q", "--detach", str(tree), "HEAD"], check=True)
modules = tree / "workbench" / "control_plane" / "node_modules"
subprocess.run(["cmd", "/c", "mklink", "/J", str(modules), str(kept)], check=True, capture_output=True)
assert modules.is_junction()
ok, why = sweep.remove_worktree(SimpleNamespace(name=str(tree)), SimpleNamespace(here=str(maint.REPO)), bash)
print("removed:", ok, why)
assert ok and why == "removed" and not tree.exists()
assert (kept / "file.txt").read_text(encoding="utf-8") == "work", "the removal went through the junction"
print("ok")
