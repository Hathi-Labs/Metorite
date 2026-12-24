"""The child process that reads the text of one attachment (task 6072).

The parent, :mod:`acb_skills.attachment_child`, starts this file as a SCRIPT,
never with ``-m``::

    python -I <path>/attachment_text_worker.py '<spec as JSON>'

One process reads one file of one organization, and then it ends. So nothing of
an earlier read can be in it. The readers are :mod:`acb_skills.attachment_text`
and :mod:`acb_skills.attachment_mail`, and
:mod:`acb_skills.attachment_old_office`. They load through an empty ``acb_skills``
package, because the real ``__init__`` loads the whole tool set of the agents.

**The order of the steps** is the control. The child runs as the gateway's user:

1. ``close_inherited_fds``: shut each descriptor from 3 up.
2. ``_limit_self``: the memory cap, the CPU cap, no core file, a low priority,
   and the first place in an out-of-memory kill.
3. Load the readers. They lie in the app dir, which Landlock closes next.
4. ``confine``, while the child has ONE thread: Landlock and the seccomp filter
   of ``child_confine``. It fails closed on Linux.
5. Load ``pypdf`` for a PDF, or the libraries of an old Office file, and then ``close_limits``: no fork, no thread and
   no file growth.
6. Only then does the child read the file from stdin. It reads at most
   ``max_file_bytes`` of the spec for a large read (task 6227), else the
   ``MAX_FILE_BYTES`` of the readers.

**The contract.** One JSON object on each line of stdout, in UTF-8:

* ``{"text": {...}}`` and then ``{"part": "..."}`` for each piece of the text.
* ``{"table": {...}}``, then ``{"sheet": {...}}`` and its ``{"row": [...]}``. A
  long row goes on with ``{"cells": [...]}``.
* ``{"slides": {...}}`` and then ``{"slide": {...}}`` for each slide.
* ``{"end": true}`` last. An answer with no end is a crash.
* ``{"refused": "...", "fonts": bool}``: a sentence of the readers.
* ``{"fault": "unavailable" | "failed"}``: the parent owns the sentence.

Out of memory is no line, because a line needs memory too. It is the exit code
:data:`EXIT_MEMORY`, through ``os._exit``.

Fence: ``tests/unit/test_attachment_child.py``.
"""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import sys
import time
import types
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
#: The characters of one piece of the text.
_PART = 64 * 1024
#: ``attachment_child.EXIT_MEMORY``. A fence keeps the two equal.
EXIT_MEMORY = 71
#: A row of more bytes goes out in pieces, under ``MAX_LINE_BYTES`` of the parent.
_ROW_BYTES = 256 * 1024


def _load_confine() -> Any:
    """``child_confine.py`` of this dir, by its path and with no bytecode."""
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location("child_confine", _HERE / "child_confine.py")
        if spec is None or spec.loader is None:
            raise ImportError("child_confine.py does not load")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def _limit_self(confine: Any, memory: int, cpu: int) -> None:
    """The memory cap, the CPU cap, no core file and a lower priority. A system
    with no ``resource`` module is a Windows dev box, and it has no cap."""
    sys.dont_write_bytecode = True
    if os.name != "posix":
        return
    import resource

    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    except (OSError, ValueError):  # macOS refuses it, and it is a dev box
        if sys.platform == "linux":
            raise
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with contextlib.suppress(OSError):
        os.nice(5)  # under the event loop, and over the OCR child
    confine.oom_first()


def _readers() -> Any:
    """``acb_skills.attachment_text``, through an empty ``acb_skills``."""
    package = types.ModuleType("acb_skills")
    package.__path__ = [str(_HERE)]
    sys.modules["acb_skills"] = package
    import acb_skills.attachment_mail
    import acb_skills.attachment_old_office  # noqa: F401
    import acb_skills.attachment_text as readers

    return readers


def _raw(item: dict[str, Any]) -> bytes:
    return json.dumps(item, ensure_ascii=False).encode("utf-8", "surrogatepass") + b"\n"


def _emit(item: dict[str, Any]) -> None:
    sys.stdout.buffer.write(_raw(item))


def _emit_row(row: list[str]) -> None:
    """One row. A cell can be long, so a long row goes out in pieces."""
    raw = _raw({"row": row})
    if len(raw) <= _ROW_BYTES:
        sys.stdout.buffer.write(raw)
        return
    _emit({"row": row[:4]})
    for at in range(4, len(row), 4):
        _emit({"cells": row[at:at + 4]})


def _answer(readers: Any, data: bytes, op: str, suffix: str, seconds: float) -> None:
    """Run the reader *op*, and write its answer a piece at a time."""
    if op == "text":
        got = readers.extract_text(data, suffix, seconds=seconds)
        _emit({"text": {"kind": got.kind, "unit": got.unit, "read": got.read,
                        "total": got.total, "stopped": got.stopped, "limit": got.limit}})
        for at in range(0, len(got.text), _PART):
            _emit({"part": got.text[at:at + _PART]})
    elif op == "table":
        table = readers.extract_table(data, suffix, seconds=seconds)
        _emit({"table": {"stopped": table.stopped}})
        for sheet in table.sheets:
            _emit({"sheet": {k: v for k, v in sheet.items() if k != "rows"}})
            for row in sheet["rows"]:
                _emit_row(row)
    else:
        deck = readers.extract_slides(data, suffix, seconds=seconds)
        _emit({"slides": {"total": deck.total, "stopped": deck.stopped}})
        for slide in deck.slides:
            _emit({"slide": slide})
    _emit({"end": True})


def _large(readers: Any, spec: dict[str, Any], size: int) -> None:
    """Let the readers take a large file (task 6227), up to ``max_file_bytes``.

    A spec with no ``max_file_bytes`` changes nothing. A longer file keeps the
    refusal that the parent knows, because the parent refuses each other sentence.
    """
    if "max_file_bytes" not in spec:
        return
    limit = int(spec["max_file_bytes"])
    if size > limit:
        raise readers.AttachmentRefused(readers.too_large_sentence())
    readers.MAX_FILE_BYTES = max(readers.MAX_FILE_BYTES, limit)


def main(argv: list[str]) -> int:
    try:
        return _main(argv)
    except MemoryError:  # also one that the line of a fault raised
        os._exit(EXIT_MEMORY)


def _main(argv: list[str]) -> int:
    started = time.monotonic()
    fault = "unavailable"
    try:
        spec = json.loads(argv[1])
        confine = _load_confine()
        confine.close_inherited_fds()
        _limit_self(confine, spec["memory_bytes"], spec["cpu_seconds"])
        readers = _readers()
        confine.confine(spec["landlock_abi"])
        if spec["suffix"] == ".pdf":
            import pypdf  # noqa: F401
        elif spec["suffix"] in readers.OLD_OFFICE:
            import olefile  # noqa: F401
            import xlrd  # noqa: F401

        confine.close_limits()
        fault = "failed"
        try:
            # The untrusted bytes arrive only now, after the confinement.
            limit = int(spec.get("max_file_bytes") or readers.MAX_FILE_BYTES)
            data = sys.stdin.buffer.read(limit + 1)
            _large(readers, spec, len(data))
            seconds = spec["seconds"] - (time.monotonic() - started)
            _answer(readers, data, spec["op"], spec["suffix"], seconds)
        except readers.AttachmentRefused as exc:
            _emit({"refused": str(exc), "fonts": isinstance(exc, readers.FontsRefused)})
    except MemoryError:
        if fault == "failed":
            raise
        os._exit(1)  # before the file, so the file is not the cause
    except Exception:  # no traceback reaches the parent, only a code
        _emit({"fault": fault})
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
