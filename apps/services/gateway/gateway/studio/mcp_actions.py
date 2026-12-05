"""The MCP source of the action catalog (STU-B1b-1, ``ai_studio.md`` §3.2 source 3).

Each tool of an MCP server of the org becomes one catalog row with the id
``mcp:<server>.<tool>`` (``studio_manifest.parse_uses``, source ``mcp``).

**Pure.** This module calls no server, keeps no cache and opens no session.
The CALLER gives it two things:

* ``servers``: the servers of ONE org. The caller reads them with
  ``gateway.connections.mcp.enabled_meta(org)``, for the bound org, and never
  from request input (R5). That read opens no header blob and refreshes no
  token. A tools list for a server outside this list gives no row, so a
  wrong key in ``tools`` cannot reach another org.
* ``tools``: the ``tools/list`` answer of each server, keyed by the server
  name. B1b-1 has no client, so the catalog passes an empty map and serves
  no ``mcp`` row. B1b-2 adds the read and its cache.

**The one class rule** (:func:`mcp_tool_class`). A tool is class A when
``acb_skills.permission_policy.mcp_needs_confirmation`` says that it needs no
confirmation AND its server has no ``always_confirm``. Each other tool is
class B. A ``destructiveHint`` tool is a write, so it is B, and no MCP tool
is class C. The class is a read test, and the preview reads class A only, so
a preview sends nothing (I11). ⚠️ MCP-NC1 (owner directive, 2026-11-16, task
3603): the gate of a verified member's run in Metorite
(``orchestrator._maf_mcp``) runs a class B tool with no card, unless its
server is set to always confirm. WhatsApp still refuses it. The admin's
read-only key (``read_only_key``) lets such a refused run use the tool, but
it never makes a catalog row class A. The class of a row comes from the
hints and "always confirm" only, so the catalog can be stricter than the gate
and never looser.

**Data only.** A row holds the server key, the tool name, the description
and the hints, and nothing else of the server: no url, no header, no scope.
The server writes the name, the description and the hints, and a hostile
server can write anything there. So the description is a capped string that
nothing reads as an instruction, a colour or a size. A hint counts only as
a real boolean. A tool name that the ``uses`` grammar refuses gives no row.

**A duplicate name takes the stricter class** (B1b-2, :func:`unique_tools`).
A hostile server can list one name twice, first as read-only and then as a
write. The item that needs the confirmation wins, wherever it sits in the
list. Two items of one class keep the first. The cache of
``gateway.connections.mcp_tools`` and :func:`mcp_rows` call the same rule.

**A changed tool is class B** (B1b-3, :func:`tool_text_hash`). An admin of
the org approves the text of a tool: its name, its cleaned description and
its hints. ``gateway.studio.mcp_approvals`` keeps the SHA-256 of that text.
:func:`mcp_rows` takes the approved hashes of the org. A tool with no
approval, or with a text that hashes another way, gets ``changed: true``,
and its row is class B whatever its hints say. So a new tool, and a tool
that a server changed after the approval, never reads as class A. With no
approvals (``None``, the read failed) every tool is changed (fail closed).

**Hash version 2** (B1b-6 S2, :func:`tool_text_hash_v2`). The approved hash
covers all the text that a model reads: the name, the title, the FULL
cleaned description, the hints, and the canonical input and output schemas
(:func:`canonical_schema`). An approval writes version 2 only, and
``mcp_approvals.approved_hashes`` gives version 2 rows only. So a version 1
row reads as changed, and nothing approves a tool again by itself. A tool
over the approve cap (:func:`tool_too_large`) is always changed, and the
approval refuses it. A tool with a hidden character in its title, its
description, or a key or a string of a schema (:func:`tool_hidden_text`) is
always changed too, and the approval refuses it. The clean drops the
character, so the ``hidden_text`` flag joins the hash. :func:`tool_text_hash` stays as it was, for the rows of
version 1 and for its pin.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Protocol

from acb_common.studio_manifest import parse_uses
from acb_skills.hidden_text import find_hidden, strip_hidden
from acb_skills.permission_policy import MCP_HINT_NAMES, mcp_needs_confirmation
from acb_skills.skill_packs import action_tool

#: The source name of a row, and of ``UsesRef.source``.
MCP_SOURCE = "mcp"
#: The longest description that a row holds. A longer one is cut.
DESCRIPTION_CHARS = 1000

#: B1b-6 S2. The longest clean description, and the longest clean title, that
#: an admin may approve, in code points. ⚠️ An owner question is open on task
#: 4269 for this cap. The owner may change it.
APPROVE_DESCRIPTION_MAX = 8000
#: B1b-6 S2. The most bytes of the canonical UTF-8 JSON of ONE schema that an
#: admin may approve. ⚠️ The owner may change it (task 4269).
APPROVE_SCHEMA_MAX_BYTES = 32 * 1024
#: The deepest nesting of a schema that :func:`canonical_schema` reads.
SCHEMA_MAX_DEPTH = 32
#: The key of the marker of a schema over :data:`APPROVE_SCHEMA_MAX_BYTES`.
SCHEMA_TOO_LARGE = "_too_large"
#: The key of the marker of a schema with no canonical form: a key that is
#: not text, two keys that clean to one text, a number that is not finite, a
#: value that is not JSON, or a nesting deeper than :data:`SCHEMA_MAX_DEPTH`.
SCHEMA_UNREADABLE = "_unreadable"


class Server(Protocol):
    """The fields of ``connections.mcp.StoredServer`` that a row reads."""

    name: str
    enabled: bool
    always_confirm: bool


def tool_hints(annotations: Any) -> dict[str, bool] | None:
    """The MCP hints of one tool, or None when it sent none.

    Only a real boolean of a name in ``MCP_HINT_NAMES`` is kept. So a hint of
    ``"true"`` counts as missing, as it does for the gate."""
    if not isinstance(annotations, Mapping):
        return None
    hints = {n: annotations[n] for n in MCP_HINT_NAMES if isinstance(annotations.get(n), bool)}
    return hints or None


def mcp_tool_class(hints: Any, *, always_confirm: bool) -> str:
    """The ONE class rule of an MCP tool: ``A`` or ``B``.

    ``A`` only when the server has no "always confirm" and the live seam
    ``mcp_needs_confirmation`` says the hints show a read. Each other case,
    a missing hint and a damaged value too, is ``B``. MCP-NC1 leaves this
    rule as it was: a member's run calls a ``B`` tool with no card, and a
    preview still never calls one."""
    if always_confirm is not False or mcp_needs_confirmation(hints):
        return "B"
    return "A"


def action_id(server: str, tool: str) -> str | None:
    """The id ``mcp:<server>.<tool>``, or None when the grammar refuses it.

    The id must parse back to the same server and the same tool, so no name
    can make an id of another source or of another server."""
    if not isinstance(server, str) or not isinstance(tool, str):
        return None
    uses = f"{MCP_SOURCE}:{server}.{tool}"
    ref = parse_uses(uses)
    if ref is None or ref.source != MCP_SOURCE or ref.server != server or ref.tool != tool:
        return None
    return uses


def _description(raw: Any) -> str:
    return raw[:DESCRIPTION_CHARS] if isinstance(raw, str) else ""


def clean_description_cut(raw: Any) -> tuple[str, bool]:
    """The clean, capped description, and whether the page shows all of it.

    ``strip_hidden`` runs before and after the cut, because a cut can leave
    a joiner at the end of the text, where it is hidden. The rule of the flag
    (fail closed): it means "the page does not show the whole text that the
    hash covers". A catalog row shows ``raw[:DESCRIPTION_CHARS]``, so the flag
    is True exactly when the raw text has more than ``DESCRIPTION_CHARS`` code
    points. Hidden characters count, because the page cannot tell them from
    visible text it never saw. A clean text that the cut dropped always
    follows from that. Not a string gives ``("", False)``."""
    if not isinstance(raw, str):
        return "", False
    return strip_hidden(strip_hidden(raw)[:DESCRIPTION_CHARS]), len(raw) > DESCRIPTION_CHARS


def clean_description(raw: Any) -> str:
    """The description of a tool as clean, capped text: the ONE cleaning.

    It is :func:`clean_description_cut` without the flag. The cache of
    ``connections.mcp_tools`` and :func:`tool_text_hash` both call it, so a
    cached description and a raw one hash the same."""
    return clean_description_cut(raw)[0]


def tool_text_hash(tool: Mapping[str, Any]) -> str:
    """The SHA-256 hex of the text of ONE tool that an admin approves (B1b-3).

    The text is the tool name, its description after
    :func:`clean_description`, and each hint of ``MCP_HINT_NAMES`` as a real
    boolean or null (:func:`tool_hints`). It is canonical JSON with sorted
    keys, so the order of the keys of a server never changes the hash. A
    hidden character and a lone surrogate are cleaned out first, so the
    hash of a cached tool equals the hash of the same raw tool."""
    item: Mapping[str, Any] = tool if isinstance(tool, Mapping) else {}
    name = item.get("name")
    hints = tool_hints(item.get("annotations")) or {}
    text = json.dumps({
        "name": name if isinstance(name, str) else "",
        "description": clean_description(item.get("description")),
        "hints": {n: hints.get(n) for n in MCP_HINT_NAMES},
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def approve_text(raw: Any) -> tuple[str | None, bool]:
    """B1b-6 S2. The clean text of a title or a description, and whether it is
    over :data:`APPROVE_DESCRIPTION_MAX`.

    The text is ``strip_hidden`` of the WHOLE raw text, with no cut. A text
    over the cap gives its first :data:`APPROVE_DESCRIPTION_MAX` clean code
    points and True. The flag comes from the clean length BEFORE the cut, so
    a second clean after the cut can never make a long text read as short.
    Not a string gives ``(None, False)``."""
    if not isinstance(raw, str):
        return None, False
    clean = strip_hidden(raw)
    if len(clean) > APPROVE_DESCRIPTION_MAX:
        return strip_hidden(clean[:APPROVE_DESCRIPTION_MAX]), True
    return clean, False


def _item_text(item: Mapping[str, Any], field: str) -> tuple[str | None, bool]:
    """:func:`approve_text` of *field* of a raw or a cached item. The cache
    keeps a text over the cap cut, with ``<field>_too_large`` set
    (``mcp_tools.clean_tools``). So the cached item and its raw item give the
    same text and the same flag."""
    text, big = approve_text(item.get(field))
    return text, big or item.get(f"{field}_too_large") is True


class _Unreadable(ValueError):
    """A schema value with no canonical form."""


def _hidden(text: Any) -> bool:
    """True when *text* holds a character that ``find_hidden`` finds."""
    return isinstance(text, str) and bool(find_hidden(text))


def _canon(value: Any, depth: int, seen: list[bool]) -> Any:
    """The canonical form of *value*. ``seen[0]`` turns True when a string or a
    key of *value* holds a hidden character (B1b-6 S2 review P1)."""
    if depth > SCHEMA_MAX_DEPTH:
        raise _Unreadable
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _Unreadable
        return value
    if isinstance(value, str):
        if _hidden(value):
            seen[0] = True
        return strip_hidden(value)
    if isinstance(value, list | tuple):
        return [_canon(v, depth + 1, seen) for v in value]
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, child in value.items():
            if not isinstance(key, str):
                raise _Unreadable
            if _hidden(key):
                seen[0] = True
            clean = strip_hidden(key)
            if clean in out:
                raise _Unreadable
            out[clean] = _canon(child, depth + 1, seen)
        return dict(sorted(out.items()))
    raise _Unreadable


def _schema_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def _canonical(raw: Any) -> tuple[Any, bool]:
    """:func:`canonical_schema` of *raw*, and whether the walk found a hidden
    character in a string or a key. The walk order is fixed, so a raw schema
    always gives the same flag."""
    if raw is None:
        return None, False
    seen = [False]
    try:
        value = _canon(raw, 0, seen)
    except (_Unreadable, RecursionError):
        return {SCHEMA_UNREADABLE: True}, seen[0]
    if len(_schema_json(value).encode("utf-8")) > APPROVE_SCHEMA_MAX_BYTES:
        return {SCHEMA_TOO_LARGE: True}, seen[0]
    return value, seen[0]


def canonical_schema(raw: Any) -> Any:
    """B1b-6 S2. The canonical form of ONE ``inputSchema`` or ``outputSchema``.

    ``None`` stays ``None``. Each string, each key and each parameter
    description goes through ``strip_hidden``. The keys of each object are
    sorted, and each array keeps its order. A value with no canonical form
    gives the marker ``{SCHEMA_UNREADABLE: True}``. A canonical form of more
    than :data:`APPROVE_SCHEMA_MAX_BYTES` bytes of UTF-8 JSON gives the
    marker ``{SCHEMA_TOO_LARGE: True}``. The form of a form is the same form.
    The clean drops a hidden character, so :func:`cache_fields` and
    :func:`tool_text_hash_v2` keep the ``hidden_text`` flag beside it."""
    return _canonical(raw)[0]


def _schema_marked(schema: Any) -> bool:
    return isinstance(schema, Mapping) and (
        schema.get(SCHEMA_TOO_LARGE) is True or schema.get(SCHEMA_UNREADABLE) is True)


def cache_fields(*, title: Any, description: Any, input_schema: Any,
                 output_schema: Any) -> dict[str, Any]:
    """B1b-6 S2. The text fields of ONE cached tool, from the RAW fields.

    ``title`` and ``description`` are :func:`approve_text`. ``inputSchema``
    and ``outputSchema`` are :func:`canonical_schema`. A text over the cap
    adds ``title_too_large`` or ``description_too_large``. Review P1: a
    hidden character in the raw title, the raw description, or a key or a
    string of a raw schema adds ``hidden_text``. The clean drops the
    character, so the flag is the one trace of it, and the v2 hash covers it."""
    title_text, title_big = approve_text(title)
    text, text_big = approve_text(description)
    inp, inp_hidden = _canonical(input_schema)
    out, out_hidden = _canonical(output_schema)
    fields: dict[str, Any] = {"title": title_text, "description": text or "",
                              "inputSchema": inp, "outputSchema": out}
    if title_big:
        fields["title_too_large"] = True
    if text_big:
        fields["description_too_large"] = True
    if _hidden(title) or _hidden(description) or inp_hidden or out_hidden:
        fields["hidden_text"] = True
    return fields


class _View:
    """What version 2 reads of ONE raw or cached item. Each schema is
    canonical once (review P3)."""

    __slots__ = ("description", "description_big", "hidden", "hints", "inp", "name",
                 "out", "title", "title_big")

    def __init__(self, tool: Any) -> None:
        item: Mapping[str, Any] = tool if isinstance(tool, Mapping) else {}
        name = item.get("name")
        self.name = name if isinstance(name, str) else ""
        self.hints = tool_hints(item.get("annotations")) or {}
        self.title, self.title_big = _item_text(item, "title")
        self.description, self.description_big = _item_text(item, "description")
        self.inp, inp_hidden = _canonical(item.get("inputSchema"))
        self.out, out_hidden = _canonical(item.get("outputSchema"))
        # A cached item carries the flag. A raw item shows the character.
        self.hidden = (item.get("hidden_text") is True or _hidden(item.get("title"))
                       or _hidden(item.get("description")) or inp_hidden or out_hidden)

    @property
    def too_large(self) -> bool:
        return (self.title_big or self.description_big
                or _schema_marked(self.inp) or _schema_marked(self.out))

    def hash(self) -> str:
        text = json.dumps({
            "v": 2,
            "name": self.name,
            "title": self.title,
            "title_too_large": self.title_big,
            "description": self.description or "",
            "description_too_large": self.description_big,
            "hidden_text": self.hidden,
            "hints": {n: self.hints.get(n) for n in MCP_HINT_NAMES},
            "input_schema": self.inp,
            "output_schema": self.out,
        }, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        return hashlib.sha256(text.encode("ascii")).hexdigest()


def tool_too_large(tool: Mapping[str, Any]) -> bool:
    """B1b-6 S2. True when its clean title or description is over
    :data:`APPROVE_DESCRIPTION_MAX`, or a schema is over
    :data:`APPROVE_SCHEMA_MAX_BYTES` or has no canonical form. An admin may
    not approve such a tool, and it is always changed (:func:`tool_changed`)."""
    return _View(tool).too_large


def tool_hidden_text(tool: Mapping[str, Any]) -> bool:
    """B1b-6 S2 review P1. True when the title, the description, or a key or a
    string of a schema of *tool* holds a hidden character, raw or flagged by
    the cache. An admin may not approve such a tool, and it is always
    changed (:func:`tool_changed`)."""
    return _View(tool).hidden


def tool_text_hash_v2(tool: Mapping[str, Any]) -> str:
    """The SHA-256 hex of ALL the text of ONE tool that a model reads (B1b-6 S2).

    The text is canonical JSON with sorted keys of: the version (2), the
    name, the title or null, the FULL description after :func:`approve_text`
    with its flag, the title flag, the ``hidden_text`` flag, each hint of
    ``MCP_HINT_NAMES`` as a real boolean or null, and the input and output
    schemas after :func:`canonical_schema`. The order of the keys of a server
    never changes the hash. A hidden character sets ``hidden_text``, so it
    changes the hash. The hash of a cached tool equals the hash of the same
    raw tool."""
    return _View(tool).hash()


def _changed(approved: Mapping[tuple[str, str], str] | None, server: str,
             view: _View) -> bool:
    if approved is None or view.too_large or view.hidden:
        return True
    want = approved.get((server, view.name)) if view.name else None
    return not isinstance(want, str) or want != view.hash()


def tool_changed(approved: Mapping[tuple[str, str], str] | None, server: str,
                 tool: Mapping[str, Any]) -> bool:
    """True when *tool* of *server* has no approval in *approved*, or its text
    hashes another way. ``None`` (no approvals were read) is True for each
    tool, so a failed read fails closed.

    B1b-6 S2: *approved* holds the version 2 hashes only
    (``mcp_approvals.approved_hashes``), and the compare is with
    :func:`tool_text_hash_v2`. So a version 1 row reads as changed. A tool
    that :func:`tool_too_large` or :func:`tool_hidden_text` names is always
    changed."""
    return _changed(approved, server, _View(tool))


def skill_tool_map(ids: Iterable[str], tools: Mapping[str, Sequence[Mapping[str, Any]]], *,
                   approved: Mapping[tuple[str, str], str] | None,
                   ) -> tuple[dict[str, str], frozenset[str]]:
    """TOF-5a-1. The MCP tools that a skill may name, and the ids not approved.

    Pure. *ids* are the ``mcp:<server>.<tool>`` ids that the skills of ONE
    turn name. *tools* holds the cached ``tools/list`` of each server that the
    member can reach, and only of those servers. *approved* is the read of
    ``mcp_approvals.approved_hashes`` for the bound org.

    Returns ``(served, unapproved)``. *served* maps an id to its local name
    (``skill_packs.mcp_local_name``). An id is served when its tool is in the
    cached list AND :func:`tool_changed` says False: a row alone is not
    enough. An id whose server is in *tools* but whose tool has no approval,
    has another hash, or is not in the list is in *unapproved*. An id of a
    server that *tools* does not hold is in neither, so it gives
    ``action_unserved``. ``None`` for *approved* (a failed read) gives
    nothing at all, so no ``mcp:`` action is served (fail closed)."""
    from acb_skills.skill_packs import mcp_local_name

    served: dict[str, str] = {}
    refused: set[str] = set()
    if approved is None:
        return served, frozenset()
    for raw in ids:
        uses = str(raw).strip()
        ref = parse_uses(uses)
        local = mcp_local_name(uses)
        if ref is None or ref.source != MCP_SOURCE or local is None:
            continue
        server, tool = str(ref.server), str(ref.tool)
        if server not in tools:
            continue
        item = next((t for t in unique_tools(tools[server]) if t.get("name") == tool), None)
        if item is None or tool_changed(approved, server, item):
            refused.add(uses)
            continue
        served[uses] = local[1]
    return served, frozenset(refused)


def _needs_card(item: Mapping[str, Any]) -> bool:
    return mcp_needs_confirmation(tool_hints(item.get("annotations")))


def unique_tools(items: Iterable[Any]) -> list[Mapping[str, Any]]:
    """The items of one ``tools/list``, one for each name, in the first order.

    An item that is not a mapping, or has no text name, is left out. When two
    items of one name disagree, the item that needs the confirmation (class
    B) takes the place of the other. So a later read-only copy can never make
    a write look like a read."""
    kept: dict[str, Mapping[str, Any]] = {}
    for item in items:
        if not isinstance(item, Mapping):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name:
            continue
        old = kept.get(name)
        if old is None or (_needs_card(item) and not _needs_card(old)):
            kept[name] = item
    return list(kept.values())


def mcp_rows(servers: Iterable[Server],
             tools: Mapping[str, Sequence[Mapping[str, Any]]], *,
             approved: Mapping[tuple[str, str], str] | None) -> list[dict[str, Any]]:
    """The catalog rows of the MCP tools of ONE org.

    *servers* is the server list of that org, from the caller (see the module
    text). *tools* maps a server name to its ``tools/list`` items. A server
    that is not enabled, a server name that is not in *servers*, an item that
    is not a mapping, and a name that the grammar refuses give no row. Two
    items of one name give one row, with the stricter class
    (:func:`unique_tools`). The order is the server name, then the order of
    the list.

    *approved* maps ``(server, tool)`` to the approved hash of the org (B1b-3).
    A tool that :func:`tool_changed` names gets ``changed: true`` and class
    B. ``None`` makes each tool changed. Each row carries ``text_hash``, the
    hash of the text that it shows, so an approval names that text."""
    rows: list[dict[str, Any]] = []
    for server in sorted(servers, key=lambda s: str(s.name)):
        if server.enabled is not True:
            continue
        for item in unique_tools(tools.get(server.name) or ()):
            name = item.get("name")
            uses = action_id(server.name, name) if isinstance(name, str) else None
            if uses is None:
                continue
            hints = tool_hints(item.get("annotations"))
            # B1b-6 S2 review P3: one view, so each schema is canonical once.
            view = _View(item)
            changed = _changed(approved, server.name, view)
            # B1b-3 review: the hash that an admin sends back to approve
            # exactly the text that this row shows (compare and approve).
            # B1b-6 S2: the hash of version 2, which an approval writes.
            text_hash = view.hash()
            rows.append({
                "id": uses,
                "title": name,
                "source": MCP_SOURCE,
                # B1b-3: a changed tool is B, whatever its hints say.
                "class": "B" if changed else mcp_tool_class(
                    hints, always_confirm=server.always_confirm),
                # B1b-6 S3: the canonical schemas that the hash covers, so the
                # admin reads what they approve. A marker names a schema that
                # is too large or unreadable.
                "input_schema": view.inp,
                "output_schema": view.out,
                "connection": f"{MCP_SOURCE}:{server.name}",
                "app": None,
                # The ONE map from an action to a chat tool. It gives None for
                # an ``mcp:`` id. TOF-5a-1 serves a skill through the map of
                # :func:`skill_tool_map`, never through this column.
                "tool": action_tool(uses),
                "server": server.name,
                "mcp_tool": name,
                # B1b-6 S3: the FULL cleaned description that the hash covers
                # (up to the approve cap), not the first 1,000 characters.
                "description": view.description or "",
                # B1b-6 S1, S3: True when the text shown is cut at the cap.
                "description_cut": view.description_big,
                # B1b-6 S3: the title of the tool (the row `title` is its name),
                # and the two reasons that make a tool not approvable.
                "tool_title": view.title,
                "hidden_text": view.hidden,
                "too_large": view.too_large,
                "hints": hints,
                "changed": changed,
                "text_hash": text_hash,
            })
    return rows
