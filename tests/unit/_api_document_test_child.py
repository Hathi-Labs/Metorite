"""A TEST child of the document draft (API-8a S4a, review round 3).

The tests start it as ``python -I <this file> <real child path> <mode>``. It
loads the REAL child (``api_document_child.py``) by its path and calls its
``run`` with a test work in place of the parse. So the order of the real
child (the descriptors, the limits, the imports, the closing limits) runs as
it is, and the production child holds no test hook. The modes:

* ``spin``: a loop that never ends, with a CPU cap of 1 second, so the test
  of the CPU cap is quick.
* ``sleep``: a sleep of 60 seconds, for the wall-clock kill of the parent.
* ``nap``: a sleep of 2 seconds, then a valid refusal, for the slot cap.
* ``alloc``: an allocation of 1.5 GiB, past the memory cap.
* ``env``: the environment, the limits and the modules of the child.
* ``flood``: an answer of 1 MiB, past the cap of the parent.
* ``escape`` (task 4900): a work that acts as a hostile parser. It tries to
  read ``/etc/passwd`` and its own file, to write a file in its cwd, to open
  a socket and to signal the parent. It answers what each try got.
* ``no_landlock`` (task 4900): the real child on a kernel that reports no
  Landlock. The test child changes ``landlock_abi`` of the loaded
  confinement module to answer 0. The real child must fail closed.
* ``not_linux`` (task 4900): the loaded confinement module sees the platform
  ``win32``, where ``confine`` does nothing. The real child must fail closed,
  on every system.
* ``no_confine_file`` (task 4900): ``_load_confine`` raises ``ImportError``,
  as when ``child_confine.py`` moved. The real child must fail closed.

The production child holds no hook for these modes. Each one lives here.
"""
from __future__ import annotations

import importlib.util
import sys
import time
from typing import Any

child_path, mode = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("api_document_child", child_path)
assert spec is not None and spec.loader is not None
child = importlib.util.module_from_spec(spec)
spec.loader.exec_module(child)


def _spin(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    while True:
        pass


def _sleep(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    time.sleep(60)
    return {"fault": "failed"}


def _nap(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    time.sleep(2)
    return {"refused": {"status": 422, "code": "not_openapi", "extra": {}}}


def _alloc(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    block = bytearray(1536 * 1024 * 1024)
    return {"allocated": len(block)}


def _env(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    import os
    import resource

    limits = {name: resource.getrlimit(getattr(resource, name))[0]
              for name in ("RLIMIT_AS", "RLIMIT_CPU", "RLIMIT_CORE", "RLIMIT_NOFILE",
                           "RLIMIT_NPROC", "RLIMIT_FSIZE")}
    return {"env": dict(os.environ), "limits": limits, "modules": sorted(sys.modules),
            "cwd": os.getcwd(), "body": len(body), "url": header.get("url"),
            "nice": os.getpriority(os.PRIO_PROCESS, 0)}


def _flood(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    return {"pad": "x" * (1024 * 1024)}


def _try(act: Any) -> str:
    """``done`` when *act* runs, else the class of its error and its errno."""
    try:
        act()
    except OSError as exc:
        return f"{type(exc).__name__}:{exc.errno}"
    return "done"


def _escape(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    import os
    import socket

    def _read(path: str) -> Any:
        return lambda: open(path, "rb").read(1)

    def _connect() -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.connect(("127.0.0.1", 9))

    def _write() -> None:
        with open("escape.txt", "wb") as out:
            out.write(b"x")

    return {"passwd": _try(_read("/etc/passwd")), "own_file": _try(_read(child_path)),
            "write": _try(_write), "socket": _try(_connect),
            "signal": _try(lambda: os.kill(os.getppid(), 0))}


def _no_landlock() -> None:
    real = child._load_confine

    def _load() -> Any:
        module = real()
        module.landlock_abi = lambda: 0
        return module

    child._load_confine = _load


def _not_linux() -> None:
    import types

    real = child._load_confine

    def _load() -> Any:
        module = real()
        module.sys = types.SimpleNamespace(platform="win32")
        return module

    child._load_confine = _load


def _no_confine_file() -> None:
    def _load() -> Any:
        raise ImportError("child_confine.py does not load")

    child._load_confine = _load


if mode == "spin":
    child.CPU_SECONDS = 1
if mode == "no_landlock":
    _no_landlock()
if mode == "not_linux":
    _not_linux()
if mode == "no_confine_file":
    _no_confine_file()
child.run({"spin": _spin, "sleep": _sleep, "nap": _nap, "alloc": _alloc, "env": _env,
           "flood": _flood, "escape": _escape, "no_landlock": _escape, "not_linux": _escape,
           "no_confine_file": _escape}[mode])
