"""The child process that checks one large Studio app (STU-ISO-1, task 7363).

The parent, :mod:`acb_skills.studio_child`, starts this file as a SCRIPT, never
with ``-m``::

    python -I <path>/studio_child_worker.py '<limits as JSON>'

One process does one step for one organization, and then it ends. It is the pattern
of ``attachment_text_worker.py``, with the same :mod:`acb_skills.child_confine`.

**The order of the steps** is the control. The child runs as the gateway's user:

1. ``close_inherited_fds``: shut each descriptor from 3 up.
2. ``_limit_self``: the memory cap, the CPU cap, no core file, a low priority, and
   the first place in an out-of-memory kill.
3. ``_load``: the pure checks, through EMPTY packages. A real package ``__init__``
   loads the settings, the database driver and the tools of the agents, and a check
   needs none of them. Each file that a check reads later is read now.
4. ``confine``, while the child has ONE thread: Landlock closes the files, and the
   seccomp filter closes the network. It fails closed on Linux.
5. ``close_limits``: no fork, no thread and no file growth.
6. Only then does the child read the app from stdin.

**Stdin** is one JSON line ``{"step", "params", "sizes"}``, and then the documents,
one after the other, with the byte counts of ``sizes``.

**Stdout** is ONE line of JSON, and it ends with a line break:

* ``{"sha": "...", "ok": ...}``: the step ended, and ``ok`` holds what it gives.
* ``{"sha": "...", "refused": {...}}``: a refusal of the checks, for the builder.
* ``{"fault": "unavailable" | "failed"}``: the parent owns the sentence.

``sha`` is the SHA-256 of all the bytes of stdin, so an answer about a part of an
app is no answer. Out of memory is no line, because a line needs memory too. It is
the exit code :data:`EXIT_MEMORY`, through ``os._exit``.

Fence: ``tests/unit/test_studio_child.py``.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.util
import json
import os
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
#: ``studio_child.EXIT_MEMORY``. A fence keeps the two equal.
EXIT_MEMORY = 71
#: The refusals of one answer. The routes show fewer.
MAX_ERRORS = 500
#: The packages that load with no ``__init__``.
_EMPTY = ("acb_common", "acb_skills", "acb_playbook", "gateway", "gateway.studio")


class _QuietLog:
    """The logger of a pure module. The child has no log."""

    def __init__(self, *_a: Any, **_k: Any) -> None:
        return

    def __getattr__(self, _name: str) -> Callable[..., None]:
        return lambda *_a, **_k: None


def _load_confine() -> Any:
    """``child_confine.py`` of this dir, by its path and with no bytecode."""
    spec = importlib.util.spec_from_file_location("child_confine", _HERE / "child_confine.py")
    if spec is None or spec.loader is None:
        raise ImportError("child_confine.py does not load")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _limit_self(confine: Any, memory: int, cpu: int) -> None:
    """The memory cap, the CPU cap, no core file and a lower priority. A system
    with no ``resource`` module is a Windows dev box, and it has no cap."""
    if os.name != "posix":
        return
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    except (OSError, ValueError):  # macOS refuses it, and it is a dev box
        if sys.platform == "linux":
            raise
    # The soft limit gives SIGXCPU, which the parent can tell from another kill.
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with contextlib.suppress(OSError):
        os.nice(5)  # under the event loop of the gateway
    confine.oom_first()


def _empty(name: str) -> None:
    """Register the package *name* with its real path and no ``__init__``."""
    parent, _, leaf = name.rpartition(".")
    if parent:
        path = [str(Path(p) / leaf) for p in sys.modules[parent].__path__]
    else:
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.submodule_search_locations:
            raise ImportError(f"{name} is not installed")
        path = list(spec.submodule_search_locations)
    module: Any = types.ModuleType(name)
    module.__path__ = path
    module.__package__ = name
    if name == "acb_common":
        module.get_logger = _QuietLog
    sys.modules[name] = module
    if parent:
        setattr(sys.modules[parent], leaf, module)


def _load(step: str) -> tuple[Any, Any]:
    """The checks, and the import check of the screens for its step only. It runs
    before Landlock, so it also reads each file that a check reads on demand."""
    for name in _EMPTY:
        _empty(name)
    checks = importlib.import_module("acb_skills.studio_checks")
    importlib.import_module("acb_common.app_manifests")
    importlib.import_module("acb_skills.reply_card")
    importlib.import_module("acb_common.connector_list").connector("gmail")
    screens = None
    if step == "imports":
        screens = importlib.import_module("gateway.studio.screen_imports")
        screens.load_policy()
    return checks, screens


def _held(params: dict[str, Any]) -> frozenset[tuple[str, str, str]]:
    return frozenset((a, b, c) for a, b, c in params["held"])


def _join(checks: Any, params: dict[str, Any], folder: dict[str, str]) -> dict[str, Any]:
    """The answer of ``studio_checks.join_checked``. A file of the folder goes back
    by its path and not by its text, because the parent holds the text."""
    from acb_common.studio_folder import folder_path

    manifest, files, problems, record = checks.join_checked(
        folder, name=params["name"], stored=params["stored"], keep_id=params["keep_id"])
    if any(folder.get(folder_path(p)) != t for p, t in files.items()):
        raise ValueError("the join changed the text of a file")
    checked = None
    if manifest is not None and files and (
            params["stored"] is None or checks.shas(files) != params["stored"]):
        checked = checks._sha256(checks.files_text(files))
    return {"manifest": manifest, "files": [[p, folder_path(p)] for p in files],
            "problems": problems[:MAX_ERRORS], "record": record, "files_sha": checked}


def _run(checks: Any, screens: Any, step: str, params: dict[str, Any], docs: list[Any]) -> Any:
    """The closed table of the steps. Each one is a function of ``studio_checks``."""
    if step == "manifest":
        checks.check_manifest(docs[0], held=_held(params), package_id=params["package_id"])
        return None
    if step == "publishable":
        checks._check_publishable(docs[0], params["catalog"], params["package_id"],
                                  old_views=params["old_views"])
        return None
    if step == "structure":
        errors = checks.validate_manifest(docs[0], held=_held(params), catalog=params["catalog"])
        return [[e.path, e.message] for e in errors[:MAX_ERRORS]]
    if step == "files":
        return checks.check_draft_files(docs[0])[1]
    if step == "tool_files":
        return checks.check_files(docs[0])[1]
    if step == "diff":
        return checks.revision_diff(docs[0], docs[1], params["seq"],
                                    before_files=docs[2], after_files=docs[3])
    if step == "join":
        return _join(checks, params, docs[0])
    if step == "imports":
        return screens.screen_import_problems(
            docs[0], code_first=params["code_first"], maps=params["maps"])[:MAX_ERRORS]
    raise ValueError("unknown step")


def _refusal(checks: Any, exc: Exception) -> dict[str, Any] | None:
    """The refusal *exc* as data, or None for a fault of the code."""
    from acb_common.studio_folder import FolderRefused

    if isinstance(exc, checks.PackageStoreError):
        return {"kind": "store", "message": str(exc),
                "errors": [[e.path, e.message] for e in exc.errors[:MAX_ERRORS]]}
    if isinstance(exc, checks.FilesLimitExceeded):
        return {"kind": "limit", "size": exc.size, "count": exc.count}
    if isinstance(exc, FolderRefused):
        return {"kind": "folder", "path": exc.path}
    if isinstance(exc, RecursionError):
        return {"kind": "deep"}
    return None


def _emit(item: dict[str, Any]) -> None:
    raw = json.dumps(item, ensure_ascii=False).encode("utf-8", "surrogatepass")
    sys.stdout.buffer.write(raw + b"\n")


def _answer(checks: Any, screens: Any, step: str, raw: bytes) -> dict[str, Any]:
    head, _, body = raw.partition(b"\n")
    sha = hashlib.sha256(raw).hexdigest()
    asked = json.loads(head.decode("utf-8", "surrogatepass"))
    if asked["step"] != step or sum(asked["sizes"]) != len(body):
        raise ValueError("the parent sent another step, or a part of it")
    docs, at = [], 0
    try:
        for size in asked["sizes"]:
            docs.append(json.loads(body[at:at + size].decode("utf-8", "surrogatepass")))
            at += size
        return {"sha": sha, "ok": _run(checks, screens, step, asked["params"], docs)}
    except Exception as exc:
        refused = _refusal(checks, exc)
        if refused is None:
            raise
        return {"sha": sha, "refused": refused}


def main(argv: list[str]) -> int:
    try:
        return _main(argv)
    except MemoryError:  # also one that the line of a fault raised
        os._exit(EXIT_MEMORY)


def _main(argv: list[str]) -> int:
    sys.dont_write_bytecode = True
    fault = "unavailable"
    try:
        spec = json.loads(argv[1])
        confine = _load_confine()
        confine.close_inherited_fds()
        _limit_self(confine, spec["memory_bytes"], spec["cpu_seconds"])
        checks, screens = _load(spec["step"])
        confine.confine(spec["landlock_abi"])
        confine.close_limits()
        fault = "failed"
        # The app of the builder arrives only now, after the confinement.
        _emit(_answer(checks, screens, spec["step"], sys.stdin.buffer.read()))
    except MemoryError:
        if fault == "failed":
            raise
        os._exit(1)  # before the app, so the app is not the cause
    except Exception:  # no traceback reaches the parent, only a code
        _emit({"fault": fault})
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
