"""The child process of the document draft (API-8a S4a, review round 3).

Spec: ``project-docs/specs/api_connections.md`` §2.14, "Discovery (S4)", step
5. The parent (``api_discovery.draft_in_child``) starts this file as a SCRIPT,
never with ``-m``::

    python -I <path>/api_document_child.py

**Why a child.** A worker thread cannot be cancelled, and ``asyncio.to_thread``
shares the default executor with the DNS lookup of ``outbound_guard`` and many
other sites. Three review rounds found an input of the parse or the converter
that is superlinear. So each step that reads the text of the document runs
here, and the parent can kill this process at any moment. This bound holds for
an input that nobody has thought of. The earlier guards stay: this process is
the last line of defence, not a replacement.

**What it imports.** The standard library, PyYAML and the pure module
``gateway.connections.api_document``. That module loads ``api/template.py``
and ``api_org_rules``, and ``api_org_rules`` loads ``acb_skills.hidden_text``
and, through it, ``reply_card``. ``-I``
ignores ``PYTHONPATH`` and the user site. The package ``__init__`` files of
``gateway``, ``acb_common`` and ``acb_skills`` would load the settings, the
database driver and the whole tool set, so :func:`_stub_packages` puts empty
package modules in their place first, with the real dirs as their path. No
store, no model, no network client and no settings module loads here. This
file reads no environment. It loads the one confinement module of the
platform, ``acb_skills/child_confine.py``, by its path.

**The contract.** stdin holds one line of JSON (the document address, the T1
ids and the client hosts), then the bytes of the document. The child writes
one JSON object to stdout and exits 0:

* ``{"draft": {...}}``: the fields of ``api_document.Draft``.
* ``{"refused": {"status": int, "code": str, "extra": {...}}}``: a refusal of
  the parse or the converter.
* ``{"fault": "memory"}`` at the memory cap of the work,
  ``{"fault": "unavailable", "step": ...}`` for each fault before the first
  byte of stdin, with the closed name of the step (:data:`STEPS`), ``{"fault": "failed"}`` for each other fault of the work.

``acb_skills.hidden_text`` loads ``reply_card`` for its table of hidden
characters, and that module asks ``acb_common`` for a logger. The empty
``acb_common`` of the child gives :class:`_QuietLogger`, so no log module and
no settings load. :func:`_warm` runs each import before the closing limits.

**The limits**, in the order of :func:`_prepare`: close each inherited descriptor,
then cap the address space (:data:`MEMORY_BYTES`), the CPU time
(:data:`CPU_SECONDS`) and the core file, and lower the priority
(``os.nice(10)``). Then the imports and :func:`_warm`. Then, on
Linux only, ``confine.confine(1)``: Landlock (read of the Python and library dirs only,
no write) and the seccomp filter (no socket, no signal to another process).
The child has one thread here, and :func:`_warm` has run each import, so no
later step reads a file of the repo. After that: no fork, no new thread, no
file growth and at most :data:`OPEN_FILES` descriptors. Only then does it
read stdin. The parent also kills it at its wall-clock limit.

**Fail closed** (task 4900). A system that is not Linux, a kernel with no
Landlock, or a filter that does not install gives no confinement. So does
each other fault before the first byte of stdin: a missing
``child_confine.py``, an import, the warm-up (PyYAML with no libyaml fails
here) or a limit. The child then
reads no byte of the document and answers ``{"fault": "unavailable"}``
with the closed ``step`` of :data:`STEPS`, and
the parent answers 503 ``draft_unavailable``. No test hook turns this off.

Fences: ``tests/unit/test_api_discovery_draft.py`` (the ``r3_4`` and
``s4af`` tests).
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import sys
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

#: The CPU seconds of the child. One thread, so CPU time is about wall time.
#: The kill of the parent (``api_discovery.DRAFT_WALL_S``) is the second net.
CPU_SECONDS = 5
#: The address space of the child. A 4 MiB document of 200,000 nodes parses
#: in about 120 MB.
MEMORY_BYTES = 768 * 1024 * 1024
#: The descriptors of the child after its imports: stdin, stdout, stderr and
#: a few for the interpreter.
OPEN_FILES = 16
#: The longest first line (the header) of stdin.
MAX_HEADER_BYTES = 64 * 1024
#: The packages whose ``__init__`` must not run in the child.
STUB_PACKAGES: tuple[str, ...] = (
    "acb_common", "acb_common.app_manifests", "acb_skills",
    "gateway", "gateway.connections", "gateway.connections.api",
)


def _load_confine() -> Any:
    """``acb_skills/child_confine.py``, loaded by its path. ``find_spec`` of a
    top-level package finds its dir and runs no code of it."""
    spec = importlib.util.find_spec("acb_skills")
    if spec is None or not spec.submodule_search_locations:
        raise ImportError("acb_skills is not found")
    path = Path(next(iter(spec.submodule_search_locations))) / "child_confine.py"
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loaded = importlib.util.spec_from_file_location("child_confine", path)
        if loaded is None or loaded.loader is None:
            raise ImportError("child_confine.py does not load")
        module = importlib.util.module_from_spec(loaded)
        loaded.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = keep
    return module


def _limit_self() -> None:
    """The memory cap, the CPU cap and no core file, before any byte of the
    document. A system with no ``resource`` module has no cap."""
    sys.dont_write_bytecode = True
    try:
        import resource
    except ImportError:
        return
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _lower_priority() -> None:
    """A lower priority, as each confined child of the platform sets it. It
    runs before :func:`run` confines the child, because the filter refuses
    ``setpriority``."""
    with contextlib.suppress(OSError, AttributeError):  # AttributeError: no ``nice``
        os.nice(10)


def _close_files() -> None:
    """At most :data:`OPEN_FILES` descriptors, after the imports."""
    try:
        import resource
    except ImportError:
        return
    resource.setrlimit(resource.RLIMIT_NOFILE, (OPEN_FILES, OPEN_FILES))


def _stub_packages() -> None:
    """Empty package modules for :data:`STUB_PACKAGES`, with the real dirs
    as their path, so a submodule imports and no ``__init__`` runs."""
    for name in STUB_PACKAGES:
        parent, _, leaf = name.rpartition(".")
        if parent:
            path = [str(Path(p) / leaf) for p in sys.modules[parent].__path__]
        else:
            spec = importlib.util.find_spec(name)
            if spec is None or not spec.submodule_search_locations:
                raise ImportError(f"{name} is not found")
            path = list(spec.submodule_search_locations)
        module = types.ModuleType(name)
        module.__path__ = path
        module.__package__ = name
        if name == "acb_common":
            # ``acb_skills.hidden_text`` reads ``reply_card.is_invisible_char``,
            # and that module asks ``acb_common`` for a logger at import.
            module.get_logger = _QuietLogger  # type: ignore[attr-defined]
        sys.modules[name] = module
        if parent:
            setattr(sys.modules[parent], leaf, module)


class _QuietLogger:
    """The logger of a module that the child loads: each call does nothing.
    The child writes one answer and no log line."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def __getattr__(self, name: str) -> Callable[..., None]:
        return lambda *args, **kwargs: None


def _warm(doc: Any) -> None:
    """Each import that a parse needs, before the closing limits: a JSON
    text, a YAML text and a text that is not ASCII (the hidden text table)."""
    doc.parse_document(b'{"a": [1]}')
    doc.parse_document("a: [1, 2020-01-01, 1.5]\nb: \u00e9\n".encode())
    doc.text_ok("\u00e9\u200b")


def _build(doc: Any, header: dict[str, Any], body: bytes) -> dict[str, Any]:
    """The work of the child: the parse and the converter of ``api_document``."""
    draft = doc.build_draft(
        body, header["url"], reserved=frozenset(header["reserved"]),
        client_hosts={k: frozenset(v) for k, v in header["client_hosts"].items()})
    return {"draft": draft.to_json()}


def _answer(work: Callable[[Any, dict[str, Any], bytes], dict[str, Any]], doc: Any) -> dict[str, Any]:
    stdin = sys.stdin.buffer
    try:
        header = json.loads(stdin.readline(MAX_HEADER_BYTES))
        if not isinstance(header, dict):
            raise ValueError("header")
        body = stdin.read(doc.DOCUMENT_MAX_BYTES + 1)
        if len(body) > doc.DOCUMENT_MAX_BYTES:
            return {"refused": {"status": 413, "code": "document_too_large", "extra": {}}}
        return work(doc, header, body)
    except doc.Refused as exc:
        return {"refused": {"status": exc.status, "code": exc.code, "extra": exc.extra}}
    except MemoryError:
        return {"fault": "memory"}
    except Exception:  # the class only: the parent owns each word
        return {"fault": "failed"}


#: The closed names of the step that failed before stdin. The answer
#: ``{"fault": "unavailable", "step": ...}`` holds one of them and no other
#: text, so an operator can tell a box with no Landlock from a moved file.
STEPS: tuple[str, ...] = (
    "load_confine", "close_fds", "limits", "priority", "stubs", "imports", "warm",
    "no_libyaml", "not_linux", "no_landlock", "confine", "close_limits")


def _confined(confine: Any) -> str:
    """``confine.confine(1)``: ``""`` when it applied, else the name of the
    cause in :data:`STEPS`. The child then FAILS CLOSED. ``confine`` does
    nothing off Linux, so a system that is not Linux, or a kernel that
    reports no Landlock, is refused here before ``confine`` runs (task 4900)."""
    if confine.sys.platform != "linux":
        return "not_linux"
    if confine.landlock_abi() < 1:
        return "no_landlock"
    try:
        confine.confine(1)
    except Exception:  # confine.Refused, or a fault of a step: the box
        return "confine"
    return ""


def _prepare() -> tuple[Any, str]:
    """Each step before the first byte of stdin: the confinement module, the
    descriptors, the limits, the priority, the imports, the warm-up, the
    confinement and the closing limits. It gives the module ``api_document``
    and ``""``, or ``None`` and the name of the failed step (:data:`STEPS`).
    No document reaches the child before this point, so a fault here is a
    fault of the box (task 4900)."""
    step = "load_confine"
    try:
        confine = _load_confine()
        step = "close_fds"
        confine.close_inherited_fds()
        step = "limits"
        _limit_self()
        step = "priority"
        _lower_priority()
        step = "stubs"
        _stub_packages()
        step = "imports"
        from gateway.connections import api_document as doc

        step = "warm"
        try:
            _warm(doc)
        except doc.Refused as exc:  # PyYAML with no libyaml refuses each YAML text
            step = "no_libyaml" if exc.code == "bad_document_type" else "warm"
            raise
        cause = _confined(confine)
        if cause:
            return None, cause
        step = "close_limits"
        confine.close_limits()
        _close_files()
    except Exception:  # an ImportError, a MemoryError, confine.Refused: the box
        return None, step
    return doc, ""


def run(work: Callable[[Any, dict[str, Any], bytes], dict[str, Any]]) -> None:
    """The order of the child: :func:`_prepare`, then stdin, *work* and ONE
    line of JSON on stdout. Each fault of :func:`_prepare` answers
    ``{"fault": "unavailable", "step": <a name of STEPS>}``, because it comes
    before the document."""
    doc, step = _prepare()
    out = {"fault": "unavailable", "step": step} if doc is None else _answer(work, doc)
    sys.stdout.write(json.dumps(out, separators=(",", ":")))
    sys.stdout.flush()


def main() -> None:
    run(_build)


if __name__ == "__main__":
    main()
