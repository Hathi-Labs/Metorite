"""pytest plugin: which part of the repo does ONE test file look at? (CIV-33f, task 6838)

``scripts/scan_map.py`` runs one test file in one process with this plugin. An audit hook
sees each folder listing and each file that opens, whatever library does it. The open of an
import is left out there. Each repo module that is loaded at the end is a list of its own.

Start pytest in the root of the repo, with ``--scan-map-out=<the JSON file to write>``.
"""
from __future__ import annotations

import json
import os
import re
import sys

_ROOT = os.getcwd().rstrip("/") + "/"
_LIST = ("os.scandir", "os.listdir")
# A child process can read the tree, and no hook sees it there.
_CHILD = ("subprocess.Popen", "os.fork", "os.forkpty", "os.posix_spawn", "os.exec", "os.system")
# The direct caller: an import, or a search of sys.path for an installed package's metadata.
_NOT_A_SCAN = re.compile(r"^<frozen importlib|/importlib/metadata/|/importlib_metadata/")
_OUTSIDE = (".git/", ".venv/", "node_modules/")

folders: set[str] = set()
files: set[str] = set()
written: set[str] = set()
sources: set[str] = set()
child = False
outcomes: dict[str, int] = {}
_done = False


def _inside(path: object) -> str | None:
    """The path below the repo, "." for the repo itself, or None."""
    try:
        if isinstance(path, int):  # os.fwalk and shutil list a folder by its descriptor
            path = os.readlink(f"/proc/self/fd/{path}")
        full = os.path.abspath(os.fsdecode(path))  # type: ignore[arg-type]
    except (TypeError, ValueError, OSError):
        return None
    if full + "/" == _ROOT:
        return "."
    if not full.startswith(_ROOT):
        return None
    rel = full[len(_ROOT):]
    if "__pycache__" in rel or any(rel.startswith(o) or f"/{o}" in rel for o in _OUTSIDE):
        return None
    return rel


def _callers() -> set[str] | None:
    """The repo files on the stack. None when an import statement or pytest asks.

    The walk ends at an import: a module that imports the scanning module lists nothing. An app
    module that calls a listing function while it is imported counts only when it lists itself.
    ``routes/admin/me.py`` fills a constant that way, and each edit of it aged 149 entries."""
    frame = sys._getframe(2)
    if _NOT_A_SCAN.search(frame.f_code.co_filename.replace("\\", "/")):
        return None
    out = set()
    while frame is not None:
        name = frame.f_code.co_filename  # "<string>" and the like name no file
        if out and name.startswith("<frozen importlib"):
            break
        rel = None if name.startswith("<") else _inside(name)
        app = rel is not None and rel.startswith(("apps/", "packages/"))
        if rel and rel != "." and not (out and app and frame.f_code.co_name == "<module>"):
            out.add(rel)
        frame = frame.f_back
    return out or None


def _hook(event: str, args: tuple) -> None:
    global child
    if _done:
        return
    if event in _LIST:
        rel = _inside("." if args[0] is None else args[0])
        seen = folders
    elif event == "open":
        # An int here is a descriptor that is open already. Its own open was seen.
        rel = _inside(args[0]) if isinstance(args[0], str | bytes | os.PathLike) else None
        if rel is not None and os.path.isdir(_ROOT + rel):
            # os.open(name, dir_fd=folder) reports only the bare name, so an open folder counts
            # as a listed one: the test can read each file below it.
            seen = folders
        elif args[2] & os.O_DIRECTORY:
            return  # A folder of another place, by its bare name. Its parent is on record.
        else:
            seen = written if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT) else files
    elif event in _CHILD:
        child = True
        return
    else:
        return
    if rel is None:
        return
    who = _callers()
    if who is not None:
        seen.add(rel)
        # An app module that lists a folder decides what the test sees. One that only opens a
        # file (the settings do, in each test) does not, and its next edit must not age the map.
        sources.update(w for w in who if seen is folders or w.startswith(("tests/", "scripts/")))


def pytest_runtest_logreport(report) -> None:
    if report.when == "call" or report.outcome != "passed":
        outcomes[report.outcome] = outcomes.get(report.outcome, 0) + 1


def pytest_collectreport(report) -> None:
    if report.outcome != "passed":
        outcomes[f"collect-{report.outcome}"] = outcomes.get(f"collect-{report.outcome}", 0) + 1


def pytest_addoption(parser) -> None:
    parser.addoption("--scan-map-out", default="")


def pytest_unconfigure(config) -> None:
    global _done
    _done = True
    # A test can load a router by a name from a manifest. No import rule sees that.
    loads = {_inside(f) for m in list(sys.modules.values()) if (f := getattr(m, "__file__", None))}
    out = config.getoption("--scan-map-out")
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump({"folders": sorted(folders), "files": sorted(files), "written": sorted(written),
                       "sources": sorted(sources), "loads": sorted(x for x in loads if x),
                       "child": child, "outcomes": outcomes}, f)


sys.addaudithook(_hook)
