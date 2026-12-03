"""The document draft of an API template (API-8a S4a, task 4739, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.14, "Discovery (S4)". The
admin gives the https address of an OpenAPI document. The draft route
(``POST /integrations/api/org/draft`` in
``routes/integrations_api_connect.py``) checks the address, spends the
limits, and then calls this module. It fetches the document ONCE, and a
child process parses it and converts it to a DRAFT in the wire shape of
``api_org_templates.plan_connect``. Nothing is saved. The document mode calls
no model.

**The fetch** (:func:`fetch_document`). One GET through
``outbound_guard.request_https`` with :data:`DOCUMENT_MAX_BYTES` and
:data:`DOCUMENT_TOTAL_S`. The request holds ``Accept`` only: no sign-in
header, no cookie and no key. The guard refuses a private or local address
and a redirect, and it reads raw bytes, so no answer is decompressed. This
file is the one file outside ``crm_sources/salesforce/`` that passes a cap to
the guard (fence: ``tests/unit/test_outbound_guard_cap.py``).

**The child** (:func:`draft_in_child`, review round 3). The parse and the
converter live in the pure module ``api_document``. The route never runs
them in the gateway process. ``api_document_child.py`` runs them in a child
process that caps its own CPU time, memory, descriptors and processes. The
parent gives it the allowlisted env of ``acb_common.child_env`` (no secret),
a new temp dir as its cwd and a new session. It reads at most
:data:`MAX_CHILD_ANSWER_BYTES` of the answer and kills the process group at
:data:`DRAFT_WALL_S`. A child that ends any other way than with one valid
answer gives 422 ``document_too_costly``. At most :data:`MAX_DRAFT_CHILDREN`
children live in one gateway process, and a caller that finds no slot in
:data:`DRAFT_SLOT_WAIT_S` gets 503 ``busy``.

**The child confines itself on Linux** (task 4900) with Landlock and the
seccomp filter of ``acb_skills/child_confine.py``. Off Linux, on a box where
that cannot apply, or after any other fault before the first byte of stdin,
it reads no byte and answers the fault ``unavailable``. The route then
answers 503 ``draft_unavailable``: it FAILS CLOSED.

**The parent trusts no field of the answer** (task 4900). It computes
``document_host`` from the checked address, and :func:`_check_draft` runs
the closed draft shape of ``api_org_templates`` and the ONE builder
``template_from_body`` (so ``validate_org``) again. A field off its rule is
the fault ``bad_answer``, so 422 ``document_too_costly``. Each fault logs
``api.draft_child_fault`` with the closed fault class only
(:data:`CHILD_FAULTS`) and, for ``bad_answer``, the name of the check. No
log line holds the address, the document or the answer.

The AI draft of S4b is ``api_discovery_ai.py``. This module calls no model.

A refusal raises :class:`Refused`, whose code and extra keys hold no input
value: no path, no query and no text of the document. This module reads no
environment and imports no ``acb_skills.integrations``
(``tests/unit/test_api_no_env_credentials.py``). Fences:
``tests/unit/test_api_discovery_draft.py`` and
``tests/unit/test_api_discovery_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from acb_common import get_logger
from acb_common.child_env import child_env
from acb_skills.attachment_ocr import _kill_group, _reap, _talk

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import api_document
from gateway.connections import api_org_templates as org_templates
from gateway.connections.api.template import TemplateError
from gateway.connections.api_document import (
    DOCUMENT_MAX_BYTES,
    DRAFT_MAX_BYTES,
    DRAFT_SUMMARY,
    MAX_DEPTH,
    MAX_DROPPED,
    MAX_NODES,
    MAX_OPERATIONS,
    MAX_PATH_ITEMS,
    MAX_REF_CHARS,
    MAX_REF_RESOLUTIONS,
    MAX_REF_STEPS,
    PAGE_SIZE_NAMES,
    UNSUPPORTED_KINDS,
    Draft,
    Refused,
    _size,
    check_document_url,
    check_tree,
    json_node_count,
    parse_document,
    scan_yaml,
)
from gateway.connections.api_document_child import STEPS as CHILD_STEPS
from gateway.connections.api_org_rules import template_id_of, text_ok

_log = get_logger("gateway.api_discovery")

# ── The constants ───────────────────────────────────────────────────────────

#: The seconds of the whole fetch: the lookup and the read of the answer.
DOCUMENT_TOTAL_S = 20.0
#: The ``Accept`` header of the fetch, and its only header.
ACCEPT = "application/json, application/yaml, text/yaml, */*;q=0.1"

#: The limits of the draft route (§2.14 "The limits").
DISCOVER_NAMESPACE = "api-discover"
DISCOVER_DAILY_CAP = 30
DISCOVER_DAILY_CODE = "discover_daily_cap"
DISCOVER_DAILY_COUNTER = "org"

#: The child: the script, the children that live at one time in one gateway
#: process, the seconds that a caller waits for a slot, the seconds that one
#: child lives, and the bytes of its answer that the parent reads. One more
#: byte kills the child. A draft answer is under 64 KiB.
CHILD_SCRIPT = Path(__file__).resolve().with_name("api_document_child.py")
MAX_DRAFT_CHILDREN = 2
DRAFT_SLOT_WAIT_S = 3.0
DRAFT_WALL_S = 10.0
MAX_CHILD_ANSWER_BYTES = 256 * 1024
#: The seconds between two looks for a free slot.
_SLOT_POLL_S = 0.05

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})

#: The two modes of a draft body.
MODE_DOCUMENT = "document"
MODE_NAME = "name"
#: The longest name of an API that the admin may type.
MAX_NAME = 100


#: The refusal codes that a child may send, with their status. Any other
#: answer of a child is ``document_too_costly``.
_CHILD_REFUSALS: dict[str, int] = {
    "document_too_large": 413, "document_unsafe": 422, "not_openapi": 422,
    "no_usable_server": 422, "sign_in_unsupported": 422, "no_operations": 422,
    "no_test_op": 422, "id_reserved": 409, "bad_document_url": 400,
}

#: The fault classes of a child, and no other word goes in the log line
#: ``api.draft_child_fault``. ``unavailable`` (no Landlock or no seccomp)
#: and ``no_start`` are 503 ``draft_unavailable``. Each other one is 422
#: ``document_too_costly``.
CHILD_FAULTS: frozenset[str] = frozenset({
    "no_start", "timeout", "flooded", "crash", "bad_answer", "memory", "failed",
    "unavailable"})
_UNAVAILABLE_FAULTS: frozenset[str] = frozenset({"no_start", "unavailable"})

#: The children that live now in this process (a counter, so it binds to no
#: event loop).
_in_use = [0]


# ── Step 1: the address ─────────────────────────────────────────────────────


def read_draft_body(raw: bytes) -> tuple[str, str]:
    """The mode and the checked value of a draft body.

    The body is JSON with exactly one key: ``document_url`` (S4a) or
    ``name`` (S4b), never both. Each other body is 422 ``bad_body``. A bad
    address is 400 ``bad_document_url``, and a bad name is 400 ``bad_name``.
    No refusal echoes a value."""
    data: Any = None
    if len(raw) <= 4096:
        try:
            data = json.loads(raw) if raw else None
        except (ValueError, UnicodeDecodeError, RecursionError):
            data = None
    if not isinstance(data, dict) or set(data) not in ({"document_url"}, {"name"}):
        raise Refused(422, "bad_body")
    if "name" in data:
        return MODE_NAME, check_name(data["name"])
    return MODE_DOCUMENT, check_document_url(data["document_url"])


def read_body(raw: bytes) -> str:
    """The checked ``document_url`` of a body of the document mode. A body
    of the name mode is 422 ``bad_body`` here."""
    mode, value = read_draft_body(raw)
    if mode != MODE_DOCUMENT:
        raise Refused(422, "bad_body")
    return value


def check_name(value: object) -> str:
    """The name of an API that the admin typed, stripped, or 400
    ``bad_name``. It is 1 to :data:`MAX_NAME` characters and passes
    ``text_ok``, so it holds no control or hidden character."""
    name = value.strip() if isinstance(value, str) else ""
    if not name or len(name) > MAX_NAME or not text_ok(name, MAX_NAME):
        raise Refused(400, "bad_name")
    return name


# ── Step 2: the one fetch ───────────────────────────────────────────────────


async def fetch_document(url: str) -> bytes:
    """The bytes of the document at *url*, through the ONE guard call.

    A redirect is 400 ``document_redirects``, and each other refusal of the
    guard is 400 ``untrusted_document_host``. A timeout, a host name that
    does not resolve, or a fault of the transport is 502
    ``document_unreachable``. A status that is not 2xx is
    502 ``document_unreachable`` with the status only. A ``Content-Encoding``
    that is not identity, or HTML, is 415 ``bad_document_type``. A cut answer
    is 413 ``document_too_large``. No refusal holds the path, the query or
    the body.
    """
    try:
        answer = await outbound_guard.request_https(
            "GET", url, headers={"Accept": ACCEPT},
            max_bytes=DOCUMENT_MAX_BYTES, total_s=DOCUMENT_TOTAL_S)
    except outbound_guard.OutboundRefused as exc:
        reason = str(exc.reason or "")
        if reason.startswith("redirect"):
            raise Refused(400, "document_redirects") from None
        if reason in ("timeout", "unresolvable"):
            raise Refused(502, "document_unreachable") from None
        raise Refused(400, "untrusted_document_host") from None
    except (httpx.HTTPError, OSError):
        raise Refused(502, "document_unreachable") from None
    if not answer.is_success:
        raise Refused(502, "document_unreachable", status=int(answer.status_code))
    coding = str(answer.headers.get("content-encoding") or "").strip().lower()
    if coding not in ("", "identity"):
        raise Refused(415, "bad_document_type")
    media = str(answer.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if media in _HTML_TYPES:
        raise Refused(415, "bad_document_type")
    if answer.cut:
        raise Refused(413, "document_too_large")
    return bytes(answer.body)


# ── Step 3: the parse and the converter, in a child process ─────────────────


def draft_from_document(document: Any, *, document_url: str) -> Draft:
    """``api_document.draft_from_document`` with the facts of the template
    registry. The tests call it in the process."""
    return api_document.draft_from_document(
        document, document_url=document_url, reserved=frozenset(api_templates.TEMPLATES),
        client_hosts=api_templates.CLIENT_HOSTS)


def build_draft(body: bytes, document_url: str) -> Draft:
    """:func:`parse_document`, then :func:`draft_from_document`, in the
    process. The route never calls it: it calls :func:`draft_in_child`."""
    return draft_from_document(parse_document(body), document_url=document_url)


def _child_argv() -> list[str]:
    """The command line of the child. A test replaces it to drive a test
    child."""
    return [sys.executable, "-I", str(CHILD_SCRIPT)]


def _payload(body: bytes, document_url: str) -> bytes:
    """The stdin of the child: one header line, then the document bytes."""
    header = {"url": document_url, "reserved": sorted(api_templates.TEMPLATES),
              "client_hosts": {k: sorted(v) for k, v in api_templates.CLIENT_HOSTS.items()}}
    return json.dumps(header, separators=(",", ":")).encode() + b"\n" + body


class _ChildAnswer:
    """The bytes of a child's answer, up to :data:`MAX_CHILD_ANSWER_BYTES`.
    ``attachment_ocr._talk`` and ``_reap`` feed it."""

    def __init__(self) -> None:
        self.raw = bytearray()
        self.flooded = False

    def feed(self, chunk: bytes) -> bool:
        """Take ``chunk``. False past the cap: the caller kills the child."""
        if not self.flooded:
            self.raw += chunk
            self.flooded = len(self.raw) > MAX_CHILD_ANSWER_BYTES
        return not self.flooded


async def run_child(payload: bytes, argv: list[str]) -> dict[str, Any] | str:
    """The ONE driver of a draft child: *payload* on its stdin, its answer.

    The answer is the one JSON object of the child, or a fault code:
    ``no_start``, ``timeout``, ``flooded``, ``crash`` or ``bad_answer``. The
    process group is killed and reaped at the end of each call, also after a
    clean exit, so no parse outlives its call."""
    answer = _ChildAnswer()
    with tempfile.TemporaryDirectory(prefix="api-draft-") as cwd:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=child_env(),
                cwd=cwd,
                start_new_session=True,
            )
        except (OSError, NotImplementedError):
            return "no_start"
        timed_out = False
        try:
            async with asyncio.timeout(DRAFT_WALL_S):
                await _talk(proc, payload, answer)
        except TimeoutError:
            timed_out = True
        finally:
            _kill_group(proc)
            await _reap(proc, answer)
    if timed_out:
        return "timeout"
    if answer.flooded:
        return "flooded"
    if proc.returncode != 0:
        return "crash"
    try:
        item = json.loads(bytes(answer.raw))
    except (ValueError, RecursionError):  # a forged deep answer is no 500
        return "bad_answer"
    return item if isinstance(item, dict) else "bad_answer"


async def _take_slot() -> None:
    """One of the :data:`MAX_DRAFT_CHILDREN` slots, or 503 ``busy`` after
    :data:`DRAFT_SLOT_WAIT_S`."""
    loop = asyncio.get_running_loop()
    ends = loop.time() + DRAFT_SLOT_WAIT_S
    while _in_use[0] >= MAX_DRAFT_CHILDREN:
        if loop.time() >= ends:
            raise Refused(503, "busy")
        await asyncio.sleep(_SLOT_POLL_S)
    _in_use[0] += 1


def _fault(fault: str, check: str = "", step: object = None) -> Refused:
    """The refusal of a child fault, after ONE log line with the fault class
    (and the name of a failed check) only. A word off :data:`CHILD_FAULTS`
    logs as ``bad_answer``, so a child never writes the log. For
    ``unavailable``, the log also holds *step* when it is a name of
    ``api_document_child.STEPS``, the closed causes before stdin. The parent
    uses *step* for nothing else."""
    fault = fault if fault in CHILD_FAULTS else "bad_answer"
    extra: dict[str, str] = {"check": check} if check else {}
    if fault == "unavailable" and isinstance(step, str) and step in CHILD_STEPS:
        extra["step"] = step
    _log.warning("api.draft_child_fault", fault=fault, **extra)
    if fault in _UNAVAILABLE_FAULTS:
        return Refused(503, "draft_unavailable")
    return Refused(422, "document_too_costly")


def _check_draft(found: Draft, document_url: str) -> str:
    """The name of the first check that the child's draft fails, or ``""``.

    The parent trusts no field of the child (task 4900). It computes the
    document host from the checked address. The draft must name the address
    as ``source_url``, the id as ``service_id`` and the host as ``host``.
    Then the existing rules run again, never a second validator: the id rule
    of ``template_id_of`` and the T1 ids, the host rule of
    ``api_document.public_host``, the closed draft shape and the text rule of
    ``api_org_templates`` (``DRAFT_KEYS``, ``OP_KEYS``, ``text_ok``), and the
    ONE builder ``template_from_body``, which runs ``validate_org`` (the key
    header of ``ORG_KEY_HEADERS``, the presets and the caps). Last, the test
    candidates are distinct op names with no path key, and the counts agree
    with the ops and with ``dropped``. At most 50 ops, so the cost is near
    zero."""
    draft = found.draft
    try:
        # A walk with a list, never recursion: a forged draft nested 3,000
        # deep gives ``depth`` here, not a RecursionError in ``_check_texts``.
        api_document.check_tree(draft)
    except Refused:
        return "depth"
    if found.document_host != (urlsplit(document_url).hostname or "").lower():
        return "document_host"
    if draft.get("source_url") != document_url:
        return "source_url"
    if draft.get("service_id") != found.template_id:
        return "service_id"
    if draft.get("host") != found.host:
        return "host"
    if draft.get("source") != "openapi" or draft.get("summary") != DRAFT_SUMMARY:
        return "source"
    if (template_id_of(found.template_id) != found.template_id
            or found.template_id in api_templates.TEMPLATES):
        return "template_id"
    if not api_document.public_host(found.host) or found.host != found.host.lower():
        return "host"
    try:
        org_templates._draft(draft)
        ops = draft["operations"]
        body = {"label": draft["label"], "summary": draft["summary"],
                "sign_in": draft["sign_in"],
                "operations": [{k: op[k] for k in org_templates.OP_KEYS if k in op} for op in ops]}
        org_templates.template_from_body(found.template_id, 1, found.host, body)
    except (org_templates.Refused, org_templates.BodyError, TemplateError,
            KeyError, TypeError, ValueError, RecursionError):
        return "template"
    by_name = {op["name"]: op for op in ops}
    candidates = found.test_op_candidates
    if len(set(candidates)) != len(candidates) or any(
            name not in by_name or by_name[name].get("path_keys") for name in candidates):
        return "test_op"
    if (found.kept != len(ops) or found.seen < found.kept
            or len(found.dropped) != min(found.dropped_count, MAX_DROPPED)
            or not isinstance(found.truncated, bool)):
        return "counts"
    return ""


def _from_child(result: dict[str, Any] | str, document_url: str) -> Draft:
    """The draft of a child's answer, or the refusal (:func:`_fault`). A
    child that does not start, or that cannot confine itself, is 503
    ``draft_unavailable``. Each other fault, a code off
    :data:`_CHILD_REFUSALS`, a field off its shape, or a draft that fails
    :func:`_check_draft` is 422 ``document_too_costly``."""
    if isinstance(result, str):
        raise _fault(result)
    if isinstance(result, dict) and result.get("fault") == "unavailable" and set(result) == {
            "fault", "step"}:
        raise _fault("unavailable", step=result["step"])
    if not isinstance(result, dict) or len(result) != 1:
        raise _fault("bad_answer", "shape")
    if "fault" in result:
        fault = result["fault"]
        if isinstance(fault, str) and fault in ("memory", "failed", "unavailable"):
            raise _fault(fault)
        raise _fault("bad_answer", "fault")
    if "draft" in result:
        try:
            found = Draft.from_json(result["draft"])
        except ValueError:
            raise _fault("bad_answer", "shape") from None
        check = _check_draft(found, document_url)
        if check:
            raise _fault("bad_answer", check)
        return found
    refused = result.get("refused")
    if isinstance(refused, dict) and set(refused) == {"status", "code", "extra"}:
        code, extra = refused["code"], refused["extra"]
        if _CHILD_REFUSALS.get(code) == refused["status"] and _extra_ok(code, extra):
            raise Refused(refused["status"], code, **extra)
    raise _fault("bad_answer", "refusal")


def _extra_ok(code: object, extra: object) -> bool:
    """True for the closed extra keys of a refusal: ``kind`` of the closed
    list, or ``dropped`` in its closed shape."""
    if not isinstance(extra, dict):
        return False
    if code == "sign_in_unsupported":
        return set(extra) == {"kind"} and extra["kind"] in UNSUPPORTED_KINDS
    if code in ("no_operations", "no_test_op"):
        dropped = extra.get("dropped")
        return (set(extra) == {"dropped"} and isinstance(dropped, list)
                and len(dropped) <= MAX_DROPPED and all(api_document._dropped_ok(d) for d in dropped))
    return extra == {}


async def draft_in_child(body: bytes, document_url: str) -> Draft:
    """The draft of *body*, made by a child process (see the module doc).

    It takes a slot, runs one child, and gives the slot back."""
    await _take_slot()
    try:
        result = await run_child(_payload(body, document_url), _child_argv())
    finally:
        _in_use[0] -= 1
    return _from_child(result, document_url)


__all__ = [
    "ACCEPT",
    "CHILD_FAULTS",
    "CHILD_SCRIPT",
    "DISCOVER_DAILY_CAP",
    "DISCOVER_DAILY_CODE",
    "DISCOVER_DAILY_COUNTER",
    "DISCOVER_NAMESPACE",
    "DOCUMENT_MAX_BYTES",
    "DOCUMENT_TOTAL_S",
    "DRAFT_MAX_BYTES",
    "DRAFT_SLOT_WAIT_S",
    "DRAFT_SUMMARY",
    "DRAFT_WALL_S",
    "MAX_CHILD_ANSWER_BYTES",
    "MAX_DEPTH",
    "MAX_DRAFT_CHILDREN",
    "MAX_DROPPED",
    "MAX_NAME",
    "MAX_NODES",
    "MAX_OPERATIONS",
    "MAX_PATH_ITEMS",
    "MAX_REF_CHARS",
    "MAX_REF_RESOLUTIONS",
    "MAX_REF_STEPS",
    "MODE_DOCUMENT",
    "MODE_NAME",
    "PAGE_SIZE_NAMES",
    "UNSUPPORTED_KINDS",
    "Draft",
    "Refused",
    "_size",
    "build_draft",
    "check_document_url",
    "check_name",
    "check_tree",
    "draft_from_document",
    "draft_in_child",
    "fetch_document",
    "json_node_count",
    "parse_document",
    "read_body",
    "read_draft_body",
    "run_child",
    "scan_yaml",
]
