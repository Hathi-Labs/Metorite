"""The Salesforce mirror: the read tools of the chat (WS-MIR MIR-4, task 4709).

Spec: ``project-docs/specs/crm_connectors.md`` §4.7 and §7.4 (MR1 to MR17).
Three native tools read the Metorite copy of Salesforce. They make no
outbound call, so they carry no MCP marker, and their risk note says
``read_only`` and ``open_world=False``:

* ``mirror_find_objects(source, words)``: the objects of the copy, with
  their fields.
* ``mirror_read_records(source, object, filters, fields, limit, after)``: one
  page of records, newest first.
* ``mirror_count_records(source, object, filters, group_by, sum_field)``: an
  exact count, or the largest groups of one field, and the sum of one number
  field (CAPS-4).

``source`` takes only ``salesforce``.

**The call path.** Each tool calls ``gateway.crm_sync.salesforce_mirror_read``
in process. That read checks the ``api:salesforce`` row again, THE grant of
the routes (``routes/api_connections.granted``) and the source of the copy,
in the tenant session of the run, on each call (MR3 to MR5).

**The attach (MR1, MR2, MR17).** ``_tool_injection._inject_api_connections``
applies the rules of API-4, then calls :func:`attach` in its own step after
``api_tools.attach``. So a change of the Salesforce template, which blocks
``api_read``, does not block these tools. :func:`attach` also needs
``SALESFORCE_MIRROR_ORGS``, and attaches nothing in a run that refuses cards:
a WhatsApp run (``whatsapp_ui.current_run()``) and a stream that shows no
card (``_maf_mcp._refuses_cards``). Each call reads the four flags, the run
binding and that check again.

**The org and the member (R5, R11).** They come from the run binding only. No
tool takes an org, a member, a host or a credential.

**The answer (MR8, MR9, MR12, MR14).** Each answer goes through
``acb_skills.hidden_text.strip_hidden``, value by value, and then into ONE
``UntrustedFrame`` with the label ``TOOL DATA``. Object names, field labels
and values are all inside it. The note before it names Salesforce and the
time of the copy, and says that a deleted record can still show. One answer
is at most :data:`MAX_ANSWER_BYTES`. CAPS-4: when the spill covers the run
(``_tool_injection.spill_covers``, read at the attach), the cap is
:data:`SPILLED_ANSWER_BYTES`, and the spill gives the model a preview and a
handle. A refusal is a fixed text
(:func:`refusal_text`). The ``mirror.read`` log line holds the tool, the
object, the count and the code only. Nothing here marks the session (D-API-9,
MR16).

Fences: ``tests/unit/test_mirror_chat_tools.py`` and
``tests/unit/test_mirror_chat_r8.py`` (R8).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded

_log = get_logger("orchestrator.mirror_tools")

FIND_TOOL = "mirror_find_objects"
READ_TOOL = "mirror_read_records"
COUNT_TOOL = "mirror_count_records"
#: The three tools, in the order of the tool list.
TOOL_NAMES = (FIND_TOOL, READ_TOOL, COUNT_TOOL)
#: The sources that a tool takes.
SOURCES = ("salesforce",)

#: The most bytes of one answer, in UTF-8 (MR9), when the spill does not cover
#: the run. Such an answer goes into the prompt whole.
MAX_ANSWER_BYTES = 32 * 1024
#: CAPS-4 (task 5431, the owner table of task 5428): the most bytes of one
#: answer when ``TOOL_RESULT_SPILL`` covers the run. The spill keeps the
#: answer (``tool_result_spill.MAX_STORED_CHARS`` is 2,000,000 characters)
#: and gives the model a preview and a ``tr_`` handle, so the prompt holds
#: the preview only. Fence: ``tests/unit/test_caps4_files_mirror.py``.
SPILLED_ANSWER_BYTES = 1024 * 1024
#: CAPS-4 fix round 1: the most records of one read when the spill does not
#: cover the run. A 32 KiB answer shows about 30 records, so a read of
#: ``salesforce_mirror_read.MAX_LIMIT`` (1,000) would only waste memory.
INLINE_LIMIT = 50
#: The cut of one text value, as the reader cuts it. A guard of this side.
CUT = 2000
#: The cuts that ONE record, object or group takes, in order, when it alone
#: is over :data:`MAX_ANSWER_BYTES` (MR9). The JSON of a frame writes each
#: character outside ASCII as 6 or 12 bytes, so 3 values of 2,000 Hindi
#: characters are over 32 KiB. A pinned list.
SHRINK_STEPS = (500, 100, 16)
#: The longest key of a record that an answer shows.
KEY_CHARS = 100
#: The marker of a cut value. It names the full length of the value.
_MARK = re.compile(r"… \[cut: (\d+) characters in all\]$")
#: The risk note of each tool: it reads the copy in Metorite, and sends
#: nothing off the platform (H-236).
_LOCAL_READ_RISK = {"read_only": True, "destructive": False, "idempotent": True,
                    "open_world": False}

# ── The fixed texts ─────────────────────────────────────────────────────────

NOT_FOUND_TEXT = ("Not found: no copy of that source or object is open to you in this chat. "
                  "Call mirror_find_objects to see the objects.")
BAD_ARGUMENT_TEXT = ("An argument is not allowed or has the wrong shape. Use the field keys "
                     "that mirror_find_objects gives, at most 5 filter terms, the operators "
                     "eq, contains, gte or lte, and values of at most 200 characters.")
TOO_SLOW_TEXT = ("The copy did not answer in time. Narrow the filter, then ask again. Do not "
                 "guess a number.")
#: CAPS-4 fix round 1: the refusals and notes of a sum.
SUM_PERCENT_TEXT = ("A percent field is not added: a sum of rates means nothing. Count the "
                    "records, or give the value of each record.")
#: DATA-3c: the same text refuses a sum and an average.
MIXED_CURRENCY_TEXT = ("This org holds more than one currency, so a plain sum or average of an "
                       "amount mixes unlike money. Group by CurrencyIsoCode, then give the "
                       "figure of each currency.")
NO_CURRENCY_NOTE = "No currency field: the amounts are added as numbers."
BY_CURRENCY_NOTE = ("Each group is one currency, and its value is the currency code. No whole "
                    "sum is given, because it would add more than one currency. Give the sum "
                    "of each group with its currency code.")
#: DATA-3c: the notes of an average of a currency field.
NO_CURRENCY_AVERAGE_NOTE = "No currency field: the mean treats the amounts as numbers."
BY_CURRENCY_AVERAGE_NOTE = ("Each group is one currency, and its value is the currency code. No "
                            "whole average is given, because it would mix currencies. Give the "
                            "average of each group with its currency code.")
EMPTY_TEXT = branded("The Metorite copy of Salesforce holds no records yet. An admin syncs it on "
                     "the Salesforce mirror. Say so, and do not guess its data.")
FAILED_TEXT = "The read failed. Say so, and do not guess its data."
#: MR9: the answer of a record that does not fit, also with each value cut.
TOO_LARGE_TEXT = ("One record of this page is too large to show in one answer, also with each "
                  "value cut. Ask again with fewer fields. To read on after that one record, "
                  "send after {after}.")
#: MR9: the note of an answer whose values Metorite cut more to fit it.
CUT_NOTE = branded("Metorite cut the values below more, so that they fit one answer. Each cut value "
                   "ends with its full length. Ask for fewer fields to see more of each value.")
#: MR12: the fixed line of each answer.
DELETED_LINE = "A record that someone deleted in Salesforce after that time can still show here."
_UNKNOWN_TIME = branded("a time that Metorite does not know")


def next_step_text(code: str) -> str:
    """MR5: the next step of the runner for *code*
    (``salesforce_mirror.NEXT_STEPS``, the one source of these texts), and
    the rule of the answer."""
    from gateway.crm_sync import salesforce_mirror

    return f"{salesforce_mirror.NEXT_STEPS[code]} Say so, and do not guess its data."


def source_changed_text() -> str:
    """MR5: the text of a copy of another Salesforce host or org."""
    from gateway.crm_sync import salesforce_mirror

    return next_step_text(salesforce_mirror.SOURCE_CHANGED)


def refusal_text(code: str) -> str:
    """The fixed text of one code of the reader. It never holds a value."""
    from gateway.crm_sync import salesforce_mirror_read as reader

    return {
        reader.NOT_FOUND: NOT_FOUND_TEXT,
        reader.BAD_ARGUMENT: BAD_ARGUMENT_TEXT,
        reader.TOO_SLOW: TOO_SLOW_TEXT,
        reader.EMPTY: EMPTY_TEXT,
        reader.SUM_PERCENT: SUM_PERCENT_TEXT,
        reader.MIXED_CURRENCY: MIXED_CURRENCY_TEXT,
    }.get(code) or (next_step_text(code) if code in (
        reader.SOURCE_CHANGED, reader.CREDENTIAL_UNREADABLE, reader.ORG_ID_UNKNOWN,
        reader.COPY_ORG_UNKNOWN, reader.NEEDS_RECONNECT) else FAILED_TEXT)


# ── The binding of one run ──────────────────────────────────────────────────


@dataclass(frozen=True)
class Binding:
    """What the tools of ONE run hold: the org and the verified member of the
    run binding, and the folded permission check of the run."""

    org: str
    member: str
    has: Callable[[str], bool] = field(repr=False)
    #: CAPS-4: True when the spill covers the agent of this run
    #: (``_tool_injection.spill_covers``, read at the attach). False keeps the
    #: cap of :data:`MAX_ANSWER_BYTES`, so it fails closed.
    spill: bool = False

    @property
    def cap(self) -> int:
        """The most bytes of one answer of this run."""
        return SPILLED_ANSWER_BYTES if self.spill else MAX_ANSWER_BYTES

    def limit(self, asked: Any) -> Any:
        """*asked*, cut to :data:`INLINE_LIMIT` when the spill does not
        cover the run. Each other shape goes on to the reader, which refuses
        it with the fixed text."""
        if self.spill or isinstance(asked, bool) or not isinstance(asked, int):
            return asked
        return min(asked, INLINE_LIMIT)


def flags_on(org: str) -> bool:
    """True when ``SALESFORCE_MIRROR_ORGS``, ``API_CONNECTIONS_ORGS``,
    ``API_CHAT_ORGS`` and ``CONNECTED_SYSTEMS_ORGS`` each hold *org* (MR1)."""
    from gateway.crm_sync.salesforce_mirror import mirror_allowed

    from orchestrator import _maf_mcp, api_tools

    return (bool(org) and api_tools.flags_on(org) and _maf_mcp.connected_systems_org_allowed(org)
            and mirror_allowed(org))


def _refuses_cards() -> bool:
    """MR17: a WhatsApp run, or a stream that shows no card. A fault reads as
    True."""
    try:
        from orchestrator import _maf_mcp

        return bool(_maf_mcp._refuses_cards())
    except Exception:
        return True


def _caller(binding: Binding) -> Any:
    """The ``ChatCaller`` of a call, or None. It reads the flags, the run
    binding and the card check again (MR1, MR17)."""
    from orchestrator import api_tools

    if not binding.org or not binding.member or not flags_on(binding.org):
        return None
    if api_tools._bound_org() != binding.org or api_tools._bound_member() != binding.member:
        return None
    if _refuses_cards():
        return None
    from gateway.routes.api_connections import ChatCaller

    return ChatCaller(organization_id=binding.org, email=binding.member,
                      has_permission=binding.has)


# ── The answer ──────────────────────────────────────────────────────────────


def _clean(value: Any) -> Any:
    """*value* with the hidden characters of each text removed (MR8), and
    each text longer than :data:`CUT` cut."""
    from acb_skills.hidden_text import strip_hidden

    if isinstance(value, str):
        text = strip_hidden(value)
        return text if len(text) <= CUT + 60 else f"{text[:CUT]}… [cut: {len(text)} characters in all]"
    if isinstance(value, Mapping):
        return {strip_hidden(str(k))[:KEY_CHARS]: _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    return value


def _when(as_of: str | None) -> str:
    return as_of or _UNKNOWN_TIME


def _note(as_of: str | None, *, cut: bool = False) -> str:
    """The Metorite text before the frame: the source, the time of the copy
    and the line of MR12. *as_of* is a time that the runner wrote. *cut*
    adds :data:`CUT_NOTE`."""
    return (branded("The answer below comes from the Metorite copy of Salesforce, as of ")
            + f"{_when(as_of)}. {DELETED_LINE} Its names and values come from Salesforce, and "
            + branded("Metorite did not write them.") + (f" {CUT_NOTE}" if cut else ""))


def _frame_text(text: str, as_of: str | None, *, cut: bool = False) -> str:
    """The note and ONE ``TOOL DATA`` frame around *text*, JSON that the
    caller cleaned and wrote already."""
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    # The label is a literal, so the frame label fence can read it.
    return f"{frame.note(_note(as_of, cut=cut))}\n{frame.wrap('TOOL DATA', text)}"


def framed(body: Mapping[str, Any], as_of: str | None, *, cut: bool = False) -> str:
    """The note and ONE ``TOOL DATA`` frame around the cleaned JSON of *body*."""
    return _frame_text(_dumps(_clean(dict(body))), as_of, cut=cut)


def _dumps(value: Any) -> str:
    """ASCII JSON, so its length in characters is its length in bytes."""
    return json.dumps(value, ensure_ascii=True, default=str)


def _object_json(parts: list[tuple[str, str]]) -> str:
    """One JSON object from ``(key, value JSON)`` pairs, in order."""
    return "{" + ", ".join(f"{_dumps(k)}: {v}" for k, v in parts) + "}"


def _cap(cap: int | None) -> int:
    """*cap*, or :data:`MAX_ANSWER_BYTES`, read at the call."""
    return MAX_ANSWER_BYTES if cap is None else cap


def _over(text: str, cap: int | None = None) -> bool:
    return len(text.encode("utf-8")) > _cap(cap)


def _fit(sizes: list[int], render: Callable[[int], str],
         cap: int | None = None) -> tuple[int, str | None]:
    """The most items, at least one, whose answer fits *cap*
    (:data:`MAX_ANSWER_BYTES` by default), and that answer. ``(0, None)``
    when one item alone does not fit.

    O(n): *sizes* holds the JSON length of each item, measured once. The
    sum of the sizes picks the count, and one render checks it. Only when
    the frame grew the text does a binary search run, with log2(n) renders
    more. No render cleans or writes the items again."""
    if not sizes:
        return 0, None
    most = _cap(cap)
    used = len(render(0))
    k = 0
    for size in sizes:
        if used + size + 2 > most:
            break
        used += size + 2
        k += 1
    k = max(k, 1)
    text = render(k)
    if not _over(text, most):
        return k, text
    best: tuple[int, str | None] = (0, None)
    lo, hi = 1, k - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        text = render(mid)
        if _over(text, most):
            hi = mid - 1
        else:
            best, lo = (mid, text), mid + 1
    return best


def recut(value: Any, limit: int) -> Any:
    """*value* cut at *limit* characters, with the marker of MR9. A value
    that holds a marker keeps its full length, so the marker still names the
    length of the value in Salesforce. Each other value stays."""
    if not isinstance(value, str):
        if isinstance(value, Mapping):
            return {k: recut(v, limit) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [recut(v, limit) for v in value]
        return value
    found = _MARK.search(value)
    base, full = (value[:found.start()], int(found.group(1))) if found else (value, len(value))
    if len(base) <= limit:
        return value
    return f"{base[:limit]}… [cut: {full} characters in all]"


def _labels_cut(rows: list[dict[str, Any]], limit: int | None) -> list[dict[str, Any]]:
    """Field rows with each label cut at *limit*. A key and a type stay, so the
    model can still name the field."""
    if limit is None:
        return rows
    return [{**row, "label": recut(row.get("label"), limit)} for row in rows]


def _record_cut(record: dict[str, Any], limit: int | None) -> dict[str, Any]:
    """*record* with each value cut at *limit*. ``Id`` stays."""
    if limit is None:
        return record
    return {k: v if k == "Id" else recut(v, limit) for k, v in record.items()}


def _field_rows(fields: Any) -> list[dict[str, str]]:
    """The cleaned rows of *fields*. A key and a type are cut at
    :data:`KEY_CHARS`, as the keys of a record are."""
    from acb_skills.hidden_text import strip_hidden

    return [{"key": strip_hidden(str(f.key))[:KEY_CHARS], "label": _clean(f.label),
             "type": strip_hidden(str(f.type))[:KEY_CHARS]} for f in fields]


def find_answer(found: Any, cap: int | None = None) -> str:
    """The answer of a find (MR9). It keeps the most whole objects that fit.
    ONE object that does not fit gets its labels cut, and then loses its
    field list. An answer never holds no object when the copy has one, and
    ``more`` says that more objects exist. It cleans and writes each object
    once (O(n))."""
    objects = [_clean({"object": o.name, "records": o.records, "read_at": o.read_at})
               | ({"fields": _field_rows(o.fields)} if o.fields else {})
               for o in found.objects]
    written = [_dumps(o) for o in objects]

    def _render(k: int, items: list[str] | None = None, cut: bool = False) -> str:
        more = found.more + len(objects) - k
        return _frame_text(_object_json([
            ("source", _dumps("Salesforce")), ("as_of", _dumps(found.as_of)),
            ("objects", "[" + ", ".join(written[:k] if items is None else items) + "]"),
            ("more_objects", str(more)), ("more", "true" if more > 0 else "false"),
        ]), found.as_of, cut=cut)

    _k, text = _fit([len(w) for w in written], _render, cap)
    if text is not None or not objects:
        return text if text is not None else _render(0)
    first = objects[0]
    for limit in SHRINK_STEPS:
        cut = {**first, **({"fields": _labels_cut(first["fields"], limit)}
                           if "fields" in first else {})}
        text = _render(1, [_dumps(cut)], cut=True)
        if not _over(text, cap):
            return text
    bare = {k: v for k, v in first.items() if k != "fields"}
    bare["fields_left_out"] = len(first.get("fields") or [])
    text = _render(1, [_dumps(bare)], cut=True)
    return text if not _over(text, cap) else FAILED_TEXT  # the last cap check


def page_answer(page: Any, cap: int | None = None) -> tuple[str, int]:
    """The answer of one page, and the records that it holds (MR9).

    It keeps the most whole records that fit :data:`MAX_ANSWER_BYTES`, and
    gives the ``after`` cursor of the last record it holds, with ``more``.
    It cleans and writes each record once, and renders the page a constant
    number of times (O(n), :func:`_fit`). It never drops the first record:
    ONE record that does not fit gets its values cut harder by
    :data:`SHRINK_STEPS`, and the note says so. Then the field list goes. A
    record that still does not fit gives :data:`TOO_LARGE_TEXT` with the
    cursor after it. An empty page gets the same cuts of its field list. So
    no answer passes the cap, and a page with records never answers "no
    records"."""
    records = [_clean(dict(r)) for r in page.records]
    fields = _field_rows(page.fields)
    written = [_dumps(r) for r in records]
    fields_json = _dumps(fields)
    sobject = _dumps(_clean(page.object))

    def _render(n: int, items: list[str] | None = None, rows: str | None = None,
                cut: bool = False, left_out: int | None = None) -> str:
        more = bool(page.more or n < len(records))
        parts = [("source", _dumps("Salesforce")), ("as_of", _dumps(page.as_of)),
                 ("object", sobject),
                 ("fields", fields_json if rows is None else rows)]
        if left_out is not None:
            parts.append(("fields_left_out", str(left_out)))
        parts += [("records", "[" + ", ".join(written[:n] if items is None else items) + "]"),
                  ("more", "true" if more else "false"),
                  ("after", _dumps(page.afters[n - 1] if more and n > 0 else None))]
        return _frame_text(_object_json(parts), page.as_of, cut=cut)

    if not records:
        text = _render(0)
        for limit in SHRINK_STEPS:
            if not _over(text, cap):
                return text, 0
            text = _render(0, rows=_dumps(_labels_cut(fields, limit)), cut=True)
        return (text if not _over(text, cap) else _render(0, rows="[]", cut=True,
                                                          left_out=len(fields))), 0
    n, text = _fit([len(w) for w in written], _render, cap)
    if text is not None:
        return text, n
    for limit in SHRINK_STEPS:
        one = [_dumps(_record_cut(records[0], limit))]
        text = _render(1, one, _dumps(_labels_cut(fields, limit)), cut=True)
        if not _over(text, cap):
            return text, 1
    text = _render(1, one, "[]", cut=True, left_out=len(fields))
    if not _over(text, cap):
        return text, 1
    return TOO_LARGE_TEXT.format(after=page.afters[0]), 0


def _sum_rest(whole: str | None, sums: list[str | None]) -> str | None:
    """The sum of the groups that an answer does not show: the whole sum less
    the sums shown. Exact, by ``Decimal``. None with no whole sum."""
    from decimal import Decimal

    if whole is None:
        return None
    rest = Decimal(whole) - sum((Decimal(s) for s in sums if s is not None), Decimal(0))
    return format(rest, "f")


def _group_measures(counted: Any) -> list[dict[str, Any]]:
    """The measure of each group of *counted*: its ``sum`` (CAPS-4), or its
    ``average`` and ``averaged`` (DATA-3c), or nothing."""
    n = len(counted.groups)
    if getattr(counted, "sum_field", None):
        sums = list(getattr(counted, "group_sums", ()) or ())
        return [{"sum": sums[i] if i < len(sums) else None} for i in range(n)]
    if getattr(counted, "average_field", None):
        means = list(getattr(counted, "group_averages", ()) or ())
        used = list(getattr(counted, "group_averaged", ()) or ())
        return [{"average": means[i] if i < len(means) else None,
                 "averaged": used[i] if i < len(used) else 0} for i in range(n)]
    return [{} for _ in range(n)]


def _measure_parts(counted: Any) -> list[tuple[str, str]]:
    """The parts of the whole measure of *counted*. A measure grouped by
    currency gives no whole figure, because it would mix currencies."""
    from gateway.crm_sync import salesforce_mirror_read as reader

    if getattr(counted, "sum_field", None):
        name, field_key, used, note_key = "sum", counted.sum_field, "summed", "sum_note"
        notes = {reader.NO_CURRENCY_FIELD: NO_CURRENCY_NOTE, reader.BY_CURRENCY: BY_CURRENCY_NOTE}
    elif getattr(counted, "average_field", None):
        name, field_key, used, note_key = (
            "average", counted.average_field, "averaged", "average_note")
        notes = {reader.NO_CURRENCY_FIELD: NO_CURRENCY_AVERAGE_NOTE,
                 reader.BY_CURRENCY: BY_CURRENCY_AVERAGE_NOTE}
    else:
        return []
    code = getattr(counted, note_key, "")
    parts = [(f"{name}_field", _dumps(_clean(field_key)))]
    if code != reader.BY_CURRENCY:
        parts.append((name, _dumps(getattr(counted, name))))
    parts.append((used, str(getattr(counted, used))))
    if notes.get(code):
        parts.append((note_key, _dumps(notes[code])))
    return parts


def count_answer(counted: Any, cap: int | None = None) -> str:
    """The answer of a count (MR9). It keeps the most groups that fit, and
    adds the others to ``rest``. ONE group that does not fit gets its value
    cut. ``more`` says that more groups exist, and it is false with no
    ``group_by``. It cleans and writes each group once (O(n)).

    CAPS-4: with a ``sum_field``, the answer holds ``sum`` (all matching
    records) and ``summed`` (the values that it added), each group holds its
    ``sum``, and ``rest_sum`` is the sum of the groups not shown.

    DATA-3c: with an ``average_field``, the answer holds ``average`` (all
    matching records) and ``averaged`` (the values in the mean), and each
    group holds both. No ``rest_average`` is given."""
    from gateway.crm_sync import salesforce_mirror_read as reader

    summing = getattr(counted, "sum_field", None)
    # Fix round 2: a sum grouped by currency gives no whole sum and no
    # rest_sum, because each would add more than one currency. The answer
    # check then finds no mixed total to take as sourced.
    by_currency = getattr(counted, "sum_note", "") == reader.BY_CURRENCY
    sums = list(getattr(counted, "group_sums", ()) or ())
    measures = _group_measures(counted)
    groups = [_clean({"value": v, "count": n} | measures[i])
              for i, (v, n) in enumerate(counted.groups)]
    written = [_dumps(g) for g in groups]
    head = _measure_parts(counted)

    def _render(k: int, items: list[str] | None = None, cut: bool = False) -> str:
        parts = [("source", _dumps("Salesforce")), ("as_of", _dumps(counted.as_of)),
                 ("object", _dumps(_clean(counted.object))), ("count", str(counted.total)),
                 *head]
        if counted.group_by:
            shown = sum(g["count"] for g in groups[:k])
            more = k < len(groups) or counted.rest > 0
            parts += [("group_by", _dumps(_clean(counted.group_by))),
                      ("groups", "[" + ", ".join(written[:k] if items is None else items) + "]"),
                      ("rest", str(counted.total - shown))]
            if summing and not by_currency:
                parts.append(("rest_sum", _dumps(_sum_rest(counted.sum, sums[:k]))))
            parts.append(("more", "true" if more else "false"))
        else:
            parts.append(("more", "false"))
        return _frame_text(_object_json(parts), counted.as_of, cut=cut)

    if not counted.group_by or not groups:
        return _render(len(groups))
    _k, text = _fit([len(w) for w in written], _render, cap)
    if text is not None:
        return text
    for limit in SHRINK_STEPS:
        text = _render(1, [_dumps({**groups[0], "value": recut(groups[0]["value"], limit)})],
                       cut=True)
        if not _over(text, cap):
            break
    return text if not _over(text, cap) else FAILED_TEXT  # the last cap check


async def _guarded(tool: str, call: Callable[[], Any]) -> tuple[Any, str | None, str]:
    """Run *call*. A refusal of the reader gives its fixed text and code. Any
    other fault gives :data:`FAILED_TEXT`, with the class in the log only."""
    from gateway.crm_sync import salesforce_mirror_read as reader

    try:
        return await call(), None, "ok"
    except reader.Refused as refused:
        return None, refusal_text(refused.code), refused.code
    except Exception as exc:  # the class only: a DB text can echo a value
        _log.warning("mirror.tool_failed", tool=tool, error=type(exc).__name__)
        return None, FAILED_TEXT, "failed"


def _logged(tool: str, sobject: str | None, count: int | None, code: str) -> None:
    """MR14: the tool, the object, the count and the code only. The object
    is a name that the copy holds, or None."""
    _log.info("mirror.read", tool=tool, object=sobject, count=count, code=code)


# ── The three tools ─────────────────────────────────────────────────────────

_SOURCE_SCHEMA = {"type": "string", "enum": list(SOURCES)}
_OBJECT_SCHEMA = {"type": "string",
                  "description": "The object name that mirror_find_objects gives."}
_FILTERS_SCHEMA = {"type": "array", "maxItems": 5, "description": "All terms must match.",
    "items": {"type": "object", "properties": {
        "field": {"type": "string"},
        "op": {"type": "string", "enum": ["eq", "contains", "gte", "lte"]},
        "value": {"type": "string"},
    }, "required": ["field", "value"], "additionalProperties": False}}
_FIND_DESCRIPTION = branded(
    "Find the objects of the Metorite copy of Salesforce by words, with their record "
    "counts and field keys. With no words, list the objects that hold records."
)
_READ_DESCRIPTION = branded(
    "Read the records of one object of the Metorite copy, newest first. Send after to "
    "read the next page."
)
_COUNT_DESCRIPTION = branded(
    "Count the records of one object of the Metorite copy exactly. Set group_by to a "
    "field key to count each value of it. Set sum_field to a number field key to total it, "
    "or average_field to get its mean."
)


def build_tools(binding: Binding) -> tuple[Any, Any, Any]:
    """The three tools of one run, bound to *binding*."""
    from agent_framework import FunctionTool
    from gateway.crm_sync import salesforce_mirror_read as reader

    async def mirror_find_objects(source: str, words: str = "") -> str:
        caller = _caller(binding)
        if caller is None or source not in SOURCES:
            _logged(FIND_TOOL, None, None, reader.NOT_FOUND)
            return NOT_FOUND_TEXT
        found, refused, code = await _guarded(FIND_TOOL, lambda: reader.find_objects(
            caller, words if isinstance(words, str) else ""))
        _logged(FIND_TOOL, None, len(found.objects) if found is not None else None, code)
        return refused or find_answer(found, binding.cap)

    async def mirror_read_records(source: str, object: str,
                                  filters: list[dict[str, Any]] | None = None,
                                  fields: list[str] | None = None, limit: int | None = None,
                                  after: str | None = None) -> str:
        caller = _caller(binding)
        if caller is None or source not in SOURCES:
            _logged(READ_TOOL, None, None, reader.NOT_FOUND)
            return NOT_FOUND_TEXT
        page, refused, code = await _guarded(READ_TOOL, lambda: reader.read_records(
            caller, object, filters, fields, binding.limit(limit), after))
        if refused is not None:
            _logged(READ_TOOL, None, None, code)
            return refused
        text, held = page_answer(page, binding.cap)
        _logged(READ_TOOL, page.object, held, code)
        return text

    async def mirror_count_records(source: str, object: str,
                                   filters: list[dict[str, Any]] | None = None,
                                   group_by: str | None = None,
                                   sum_field: str | None = None,
                                   average_field: str | None = None) -> str:
        caller = _caller(binding)
        if caller is None or source not in SOURCES:
            _logged(COUNT_TOOL, None, None, reader.NOT_FOUND)
            return NOT_FOUND_TEXT
        counted, refused, code = await _guarded(COUNT_TOOL, lambda: reader.count_records(
            caller, object, filters, group_by, sum_field, average_field))
        if refused is not None:
            _logged(COUNT_TOOL, None, None, code)
            return refused
        _logged(COUNT_TOOL, counted.object, counted.total, code)
        return count_answer(counted, binding.cap)

    for fn in (mirror_find_objects, mirror_read_records, mirror_count_records):
        fn.__tool_risk__ = dict(_LOCAL_READ_RISK)  # type: ignore[attr-defined]

    find = FunctionTool(
        name=FIND_TOOL, description=_FIND_DESCRIPTION, func=mirror_find_objects,
        input_model={"type": "object", "properties": {
            "source": _SOURCE_SCHEMA,
            "words": {"type": "string"},
        }, "required": ["source"], "additionalProperties": False},
    )
    read = FunctionTool(
        name=READ_TOOL, description=_READ_DESCRIPTION, func=mirror_read_records,
        input_model={"type": "object", "properties": {
            "source": _SOURCE_SCHEMA, "object": _OBJECT_SCHEMA, "filters": _FILTERS_SCHEMA,
            "fields": {"type": "array", "items": {"type": "string"}, "maxItems": 20,
                       "description": "Field keys to show. Empty: the main fields."},
            "limit": {"type": "integer", "minimum": 1,
                      "maximum": reader.MAX_LIMIT if binding.spill else INLINE_LIMIT},
            "after": {"type": "string"},
        }, "required": ["source", "object"], "additionalProperties": False},
    )
    count = FunctionTool(
        name=COUNT_TOOL, description=_COUNT_DESCRIPTION, func=mirror_count_records,
        input_model={"type": "object", "properties": {
            "source": _SOURCE_SCHEMA, "object": _OBJECT_SCHEMA, "filters": _FILTERS_SCHEMA,
            "group_by": {"type": "string"},
            "sum_field": {"type": "string"},
            "average_field": {"type": "string"},
        }, "required": ["source", "object"], "additionalProperties": False},
    )
    return find, read, count


# ── The attach of one run ───────────────────────────────────────────────────


async def attach(agent: Any, *, org: str, member: str, has: Callable[[str], bool]) -> list[str]:
    """Give *agent* the three tools and the one brief line (MR1 to MR3,
    MR15, MR17).

    The caller applied the rules of API-4. This checks the four flags and
    the card check, then the row and THE grant of the routes, and that the
    copy holds an object (``salesforce_mirror_read.attachable``). Nothing
    attaches when the agent holds a tool of one of the three names. Returns
    the names that attached."""
    from acb_skills import server_brief
    from gateway.crm_sync import salesforce_mirror_read as reader
    from gateway.routes.api_connections import ChatCaller

    from orchestrator import _maf_mcp

    if not flags_on(org) or _refuses_cards():
        return []
    caller = ChatCaller(organization_id=org, email=member, has_permission=has)
    if not await reader.attachable(caller):
        return []
    clash = sorted(_maf_mcp._names_held(agent) & set(TOOL_NAMES))
    if clash:
        _log.warning("mirror.name_collision", tools=clash)
        return []
    opts = getattr(agent, "default_options", None)
    if not isinstance(opts, dict):
        return []
    from orchestrator._tool_injection import spill_covers

    tools = build_tools(Binding(org=org, member=member, has=has, spill=spill_covers(agent)))
    # A NEW dict and list, so an agent object that another run holds never
    # changes (a per-run view shares the dict of its agent).
    agent.default_options = {**opts, "tools": [*list(opts.get("tools") or []), *tools]}
    server_brief.set_mirror_attached([(MIRROR_BRIEF_NAME, server_brief.MIRROR_LINE)])
    _log.info("mirror.attached", source="salesforce")
    return list(TOOL_NAMES)


#: The name of the brief line of the copy, for the order of the block.
MIRROR_BRIEF_NAME = "mirror:salesforce"


__all__ = [
    "BAD_ARGUMENT_TEXT",
    "DELETED_LINE",
    "EMPTY_TEXT",
    "FAILED_TEXT",
    "MAX_ANSWER_BYTES",
    "NOT_FOUND_TEXT",
    "TOOL_NAMES",
    "TOO_LARGE_TEXT",
    "TOO_SLOW_TEXT",
    "Binding",
    "attach",
    "build_tools",
    "flags_on",
    "refusal_text",
]
