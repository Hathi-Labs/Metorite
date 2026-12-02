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
            "cwd": os.getcwd(), "body": len(body), "url": header.get("url")}


def _flood(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    return {"pad": "x" * (1024 * 1024)}


if mode == "spin":
    child.CPU_SECONDS = 1
child.run({"spin": _spin, "sleep": _sleep, "nap": _nap, "alloc": _alloc, "env": _env,
           "flood": _flood}[mode])
