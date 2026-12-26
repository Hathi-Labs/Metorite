"""pytest plugin: record which files of the repo run a function in each test file (CIV-33g).

Load it with ``-p ran_map_plugin`` and set ``SHARD_RAN_DIR`` to a folder. Each process that
runs tests writes one ``ran-*.json`` there: ``{"ran": {test file: [files]}, "child": {test
file: [programs]}}``. With no ``SHARD_RAN_DIR`` the plugin does nothing. It takes the name out
of the environment, so that a pytest that a test starts records nothing.

``sys.monitoring`` (Python 3.12) calls ``_start`` once for each code object, and then no more
until the next test file. So the cost is one call for each function that a test file runs. A
function that runs in an import stays armed, because a test can call it later.

What it does not see:
- what runs while a module is imported (a constant, a class body, a decorator). A module runs once
  in a process, in the first test file that imports it, so that would name one test file and hide
  the others. A script that ``runpy`` runs is no import,
- a child process. ``child`` names the programs, so that a reader can leave such a test out,
- a call that a cache or a session fixture of an earlier test file in the same process made.

It must never break a test. So ``_start`` raises nothing, and when another tool holds the
monitoring slot, the plugin records nothing.

Fence: tests/unit/test_ran_map.py.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import os
import sys
import uuid
from pathlib import Path

ENV = "SHARD_RAN_DIR"
TOOL = 4  # free: the standard library names 0 (debugger), 1 (coverage), 2 (profiler), 5 (optimizer)
ROOT = str(Path(__file__).resolve().parents[1]) + os.sep
SKIP = (ROOT + "tests" + os.sep, ROOT + ".venv" + os.sep, str(Path(__file__).resolve()))

CHILD = {"subprocess.Popen", "os.system", "os.fork", "os.forkpty", "os.posix_spawn"}

_ran: dict[str, set[str]] = {}
_child: dict[str, set[str]] = {}
_now: str | None = None  # the test file that runs
_folder: Path | None = None  # set while the plugin records


def _in_import(frame) -> bool:
    while frame:
        if frame.f_code.co_name == "exec_module" and frame.f_code.co_filename.startswith("<frozen importlib"):
            return True
        frame = frame.f_back
    return False


def _start(code, _offset):
    try:
        name = code.co_filename
        # The code of a module and of a class body has no CO_OPTIMIZED.
        if name.endswith(".py"):
            name = os.path.abspath(name)  # runpy keeps the relative path that it got
        ours = code.co_flags & inspect.CO_OPTIMIZED and name.startswith(ROOT) and not name.startswith(SKIP)
        if ours and _now:
            if _in_import(sys._getframe(1)):
                return None
            _ran[_now].add(name)
    except Exception:  # at the end of the process the globals of this module are gone
        pass
    return sys.monitoring.DISABLE


def _audit(event, args):
    if event in CHILD and _folder and _now:
        name = event
        with contextlib.suppress(Exception):
            if event == "subprocess.Popen":
                name = os.path.basename(os.fsdecode(args[0]))
        _child.setdefault(_now, set()).add(name)


def _hands_tests_to_workers(config) -> bool:
    return not hasattr(config, "workerinput") and getattr(config.option, "dist", "no") != "no"


def pytest_configure(config):
    global _folder
    if not os.environ.get(ENV) or _hands_tests_to_workers(config):
        return
    folder = Path(os.environ.pop(ENV)).absolute()
    try:
        sys.monitoring.use_tool_id(TOOL, "ran_map")
    except ValueError:
        return
    _folder = folder
    sys.addaudithook(_audit)
    sys.monitoring.register_callback(TOOL, sys.monitoring.events.PY_START, _start)
    sys.monitoring.set_events(TOOL, sys.monitoring.events.PY_START)


def pytest_runtest_logstart(nodeid, location):
    """The start of a test. The teardown of the last test file is over then."""
    global _now
    test = nodeid.split("::", 1)[0]
    if _folder and test != _now:
        _ran.setdefault(test, set())
        _now = test
        sys.monitoring.restart_events()


def pytest_unconfigure(config):
    global _folder, _now
    if not _folder:
        return
    folder, _folder, _now = _folder, None, None
    sys.monitoring.set_events(TOOL, 0)
    sys.monitoring.free_tool_id(TOOL)
    out = {
        "ran": {t: sorted(f[len(ROOT):].replace(os.sep, "/") for f in fs) for t, fs in _ran.items()},
        "child": {t: sorted(p) for t, p in _child.items()},
    }
    folder.mkdir(parents=True, exist_ok=True)
    # The machines of GitHub share one host name, and two shards can have the same process id.
    (folder / f"ran-{uuid.uuid4().hex}.json").write_text(json.dumps(out), encoding="utf-8")
