"""The layout report of the first page of a draft, from the browser of the owner (LOOK-4c-1).

Spec: ``project-docs/specs/studio_layouts.md`` §11.7, "Slice 4c". The page of
LOOK-4c-2 measures the first page of the draft and sends one
``LayoutReport`` (``acb_common.studio_look``) to ``PUT
/studio/packages/{id}/layout-report``. ``studio_check_look`` reads it with the
GET of the same path. The routes are in ``routes/studio/packages.py``. This
module holds the body check and the store.

**The store.** One Redis string for each (org, member, package,
``manifest_hash`` of the draft). The value is the JSON text of one report. The
key goes through the tenant wrapper (``acb_common.tenant_redis``), under
``organization_scope`` of the session org, so the key carries the org. It ends
after :data:`REPORT_SECONDS`. No migration and no raw client. It copies the
pattern of ``studio/screen_checks.py`` (G16c-1).

**The body.** ``{based_on, report}`` and no other key. The report is strict:
an extra key anywhere is refused. A string that holds a character that no
person sees is refused, by the one rule of ``acb_skills.hidden_text`` in its
strict mode. The report holds text of the page, so the tool strips it again
and frames it.

Fences: ``tests/unit/test_studio_layout_report.py`` and its R8 twin.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.studio_look import LayoutReport
from acb_common.tenant_redis import get_tenant_redis, organization_scope
from acb_common.tenant_redis import key as redis_key
from acb_skills.hidden_text import hidden_problem
from pydantic import ValidationError

_log = get_logger(__name__)

#: The namespace of the key in the tenant Redis.
REPORT_NAMESPACE = "studio-layout-report"
#: The life of the key: two hours after the last report.
REPORT_SECONDS = 7200
#: The cap of the body of a report, in bytes.
MAX_REPORT_BODY_BYTES = 16 * 1024
#: The most empty-state rows of one viewport.
MAX_EMPTY_STATES = 40
#: The most characters of the text of the first element.
MAX_FIRST_TEXT_CHARS = 300
_HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)
_KEYS = frozenset({"based_on", "report"})

#: The refusal of a body with a character that no person sees. It echoes no text.
REPORT_HIDDEN_TEXT = ("A layout report holds a character that no person sees, such as a bidi "
                      "control, a zero-width space or a tag character. Nothing was stored.")
REPORT_BODY_OVER_CAP = "The layout report is too large. Nothing was stored."
#: The 503 of a Redis fault. It names no key and no fault.
REPORT_UNAVAILABLE = "The layout report cannot be read or stored now. Try again."


class ReportRefused(ValueError):
    """A body that is not a layout report. The route answers 422. Nothing was
    stored. :attr:`path` names the field, never its value."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(message)
        self.path = path
        self.message = message


class ReportUnavailable(RuntimeError):
    """The tenant Redis failed. The route answers 503."""


@dataclass(frozen=True)
class StoredReport:
    """One report, after the checks of :func:`parse_report`."""

    based_on: str
    report: LayoutReport

    def stored(self) -> str:
        """The value of the key. The hash is in the key, so the value holds
        only the report."""
        return json.dumps(self.report.model_dump(mode="json"), ensure_ascii=False,
                          separators=(",", ":"))


def _strings(value: Any) -> list[str]:
    """Each key and each string value of *value*, at any depth. The walk is
    iterative, so no depth of the body can overflow the stack."""
    out: list[str] = []
    stack: list[Any] = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, Mapping):
            for k, v in item.items():
                stack.extend((k, v))
        elif isinstance(item, list):
            stack.extend(item)
    return out


def _hidden(body: Mapping[str, Any]) -> bool:
    """True when a string of *body* holds a hidden character (strict mode)."""
    return any(hidden_problem(v, "$", strict=True) is not None for v in _strings(body))


def _error_path(exc: ValidationError) -> str:
    """The JSON path of the first error of *exc*, under ``$.report``. It names
    a field, never a value."""
    errors = exc.errors()
    loc = errors[0].get("loc", ()) if errors else ()
    return "$.report" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in loc)


def parse_report(body: object) -> StoredReport:
    """The report of *body*, or :class:`ReportRefused`.

    The body holds the two keys ``based_on`` and ``report``, and no other key.
    ``based_on`` is 64 hexadecimal digits. ``report`` is a ``LayoutReport``
    in its strict shape, with no extra key. A viewport holds at most
    :data:`MAX_EMPTY_STATES` empty states, and the text of the first element
    holds at most :data:`MAX_FIRST_TEXT_CHARS` characters. A hidden character
    anywhere is refused first, before any other rule."""
    if not isinstance(body, Mapping):
        raise ReportRefused("$", "The layout report is a JSON object.")
    if _hidden(body):
        raise ReportRefused("$", REPORT_HIDDEN_TEXT)
    if any(k not in _KEYS for k in body):
        raise ReportRefused("$", "The layout report body holds only based_on and report.")
    based_on = body.get("based_on")
    if not isinstance(based_on, str) or not _HASH.fullmatch(based_on):
        raise ReportRefused("$.based_on", "based_on is the manifest_hash of the draft: 64 "
                                          "hexadecimal digits.")
    try:
        report = LayoutReport.model_validate(body.get("report"))
    except ValidationError as exc:
        raise ReportRefused(_error_path(exc), "report is not a layout report. It holds "
                                              "mobile_390 and desktop, with no other key.") from None
    for name, vp in (("mobile_390", report.mobile_390), ("desktop", report.desktop)):
        if len(vp.empty_states) > MAX_EMPTY_STATES:
            raise ReportRefused(f"$.report.{name}.empty_states",
                                f"empty_states holds at most {MAX_EMPTY_STATES} rows.")
        if len(vp.first_element.text or "") > MAX_FIRST_TEXT_CHARS:
            raise ReportRefused(f"$.report.{name}.first_element.text",
                                f"The first text holds at most {MAX_FIRST_TEXT_CHARS} characters.")
    return StoredReport(based_on=based_on, report=report)


def _member_part(member: str) -> str:
    """The member part of the key: a hash of the address, as the slot of
    ``studio/screen_checks.py`` keys it. So no address sits in a key."""
    return hashlib.sha256(member.strip().lower().encode("utf-8")).hexdigest()[:24]


def _key(member: str, package_id: str, sha: str) -> Any:
    return redis_key(REPORT_NAMESPACE, _member_part(member), package_id, sha)


async def store_report(org: str, member: str, package_id: str, found: StoredReport) -> None:
    """Keep *found* under (org, member, package, ``found.based_on``), and start
    its life again. The caller has checked the owner and the hash. *org* is the
    session org, never request input. A Redis fault raises
    :class:`ReportUnavailable`."""
    try:
        with organization_scope(org):
            await get_tenant_redis().setex(_key(member, package_id, found.based_on),
                                           REPORT_SECONDS, found.stored())
    except Exception as exc:  # fail closed, and name no key
        _log.warning("studio.layout_report.store_failed", error_type=type(exc).__name__)
        raise ReportUnavailable(REPORT_UNAVAILABLE) from None


async def read_report(org: str, member: str, package_id: str, sha: str) -> dict[str, Any] | None:
    """The stored report of the hash *sha*, or None. A stored value that is
    not a layout report reads as None. A Redis fault raises
    :class:`ReportUnavailable`."""
    try:
        with organization_scope(org):
            raw = await get_tenant_redis().get(_key(member, package_id, sha))
    except Exception as exc:
        _log.warning("studio.layout_report.read_failed", error_type=type(exc).__name__)
        raise ReportUnavailable(REPORT_UNAVAILABLE) from None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str):
        return None
    try:
        return LayoutReport.model_validate_json(raw).model_dump(mode="json")
    except ValidationError:
        return None
