"""premerge.sh and worktree.sh try a fetch again when another lane wins the race (task 6874).

All worktrees of a user share refs/remotes/origin/main. Two fetches at the same moment make
one of them end with "cannot lock ref". On 2026-12-26 a premerge died of that after four hours
in the queue. A `git` in front on PATH fails the first fetches here with the text of git.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(os.name == "nt" or _BASH is None or shutil.which("git") is None,
                                reason="needs a POSIX shell and git")
_LOCK = "error: cannot lock ref 'refs/remotes/origin/main': is at 09bde27 but expected 491d296"
_SHIM = """#!/usr/bin/env bash
case " $* " in *" fetch "*)
  echo x >> "$SHIM_DIR/fetches"
  if [ "$(wc -l < "$SHIM_DIR/fetches")" -le "$SHIM_FAILS" ]; then echo "$SHIM_ERROR" >&2; exit 1; fi;;
esac
exec "$REAL_GIT" "$@"
"""


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd,
                          check=True, capture_output=True, text=True, encoding="utf-8").stdout


@pytest.fixture()
def run(tmp_path: Path):
    origin, app, shim = tmp_path / "origin.git", tmp_path / "app", tmp_path / "shim"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(app))
    _git(app, "checkout", "-q", "-b", "main")
    _git(app, "commit", "-q", "--allow-empty", "-m", "init")
    _git(app, "push", "-q", "origin", "main")
    _git(app, "checkout", "-q", "-b", "feat")
    shim.mkdir()
    (shim / "git").write_text(_SHIM, encoding="utf-8")
    (shim / "git").chmod(0o755)
    # The wait between two tries is real time, so `sleep` does nothing here.
    (shim / "sleep").write_text("#!/bin/sh\n", encoding="utf-8")
    (shim / "sleep").chmod(0o755)

    def call(script: str, *args: str, fails: int) -> tuple[int, str, int]:
        env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}", "SHIM_DIR": str(shim),
               "SHIM_FAILS": str(fails), "SHIM_ERROR": _LOCK, "REAL_GIT": shutil.which("git"),
               "METORITE_WT_ROOT": str(tmp_path / "wt"), "METORITE_LANE": "t",
               "PREMERGE_HEAVY": "0", "PREMERGE_NOW": "36000", "PREMERGE_LINT_LOG": os.devnull}
        res = subprocess.run([_BASH, str(ROOT / "scripts" / script), *args], cwd=app, env=env,
                             capture_output=True, text=True, encoding="utf-8", timeout=120)
        return res.returncode, res.stdout + res.stderr, len((shim / "fetches").read_text().split())
    return call


_CASES = pytest.mark.parametrize("script,args", [("premerge.sh", ()), ("worktree.sh", ("new", "slug"))])


@_CASES
def test_a_fetch_that_loses_the_race_tries_again(run, script, args):
    code, out, fetches = run(script, *args, fails=2)
    assert code == 0, out
    assert fetches == 3


@_CASES
def test_a_fetch_that_always_fails_stops_the_script_with_the_error_of_git(run, script, args):
    code, out, fetches = run(script, *args, fails=99)
    assert code != 0
    assert out.rstrip().endswith(_LOCK), "nothing runs after the last failed fetch"
    assert fetches == 4
