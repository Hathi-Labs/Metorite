"""WS-STU BRAIN-1: the index of Studio apps in the context of a chat turn.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-1.md``. The member's own web
chat with Mira holds one line for each live app that the member can open. So
Mira finds an app when the member does not name it.

The path has three steps. ``executor.run_agent_stream`` opens :func:`scope`
around the apply of the packs. ``_tool_injection._turn_with_skills`` calls
:func:`read` in the tenant session of the turn, and :func:`read` puts the text
in the holder. Then the executor derives :func:`binding` into the run binding,
and ``executor._app_index_block`` adds the text after the cache break. A
delegated or spawned run drops the key (``executor._without_pack_keys``).

The index adds text only. It loads no pack and no tool, and it does not mark
the turn as an app turn (F10b).

Fences: ``tests/unit/test_studio_app_index.py`` and
``tests/unit/test_studio_app_index_r8.py``.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import time
from collections.abc import Iterator, Sequence
from typing import Any

from acb_common import get_logger

_log = get_logger("orchestrator.app_index")

#: The key of the run binding that holds the text of the block.
KEY = "brain1_app_index"
#: The pack that holds ``studio_record_list``.
PACK = "studio-more"

#: The most apps of one block.
MAX_APPS = 20
#: One of each this many places goes to an installed app, so 20 places keep 5.
INSTALLED_EVERY = 4
#: The most objects that one row names.
MAX_OBJECTS = 6
#: The most characters of the whole block, with the rule and the frame.
MAX_CHARS = 3000
#: The most characters of a purpose in the block.
BLOCK_PURPOSE = 80
#: The most time of one statement of the read, in milliseconds.
STATEMENT_MS = 800

_LABEL = "STUDIO APPS"
_RULE = (
    "This member can read these company apps of AI Studio. When a question can be about "
    "the records of one, read that app first, also when the member names no app. Look "
    "before you say that you do not know. Read with studio_record_list: package_id is "
    "the id, and object is one of the objects. A row with no objects: read the app with "
    "studio_package_get first. If you do not hold these tools, call load_skill_tools "
    "with the pack studio-more. Name the app that gave the answer. For a customer or a "
    "task of a record, read the CRM or the Projects tools too. An answer can hold app_rules: "
    "never tell a value of that app that they keep out of the chat.")
_SOURCE = "Members wrote the names and the purposes."

_HOLDER: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "brain1_app_index", default=None)


@contextlib.contextmanager
def scope() -> Iterator[list[str]]:
    """Bind a fresh holder of the block around the apply of one turn."""
    holder: list[str] = []
    token = _HOLDER.set(holder)
    try:
        yield holder
    finally:
        _HOLDER.reset(token)


def binding(holder: Sequence[str] | None) -> dict[str, Any]:
    """The key of the run binding for *holder*, or ``{}`` with no block, so a
    turn with no app keeps its binding."""
    return {KEY: holder[0]} if holder and holder[0] else {}


def block(ctx: Any) -> str:
    """The text of the block in the run binding *ctx*, or an empty text."""
    text = ctx.get(KEY) if hasattr(ctx, "get") else None
    return text if isinstance(text, str) else ""


def is_open(org: str, allow: frozenset[str] | None) -> bool:
    """True when the org is on ``STUDIO_APP_INDEX_ORGS`` and the turn may load
    :data:`PACK`. *org* is the bound tenant (R5). It fails closed. Outside
    :func:`scope` no one reads the block, so it is closed too."""
    if _HOLDER.get() is None or not allow or PACK not in allow:
        return False
    try:
        from acb_common.studio_flags import app_index_on

        return bool(app_index_on(org))
    except Exception as exc:  # fail closed
        _log.info("executor.app_index_flag_unread", error_type=type(exc).__name__)
        return False


def _picked(owned: Sequence[Any], installed: Sequence[Any]) -> list[Any]:
    """The rows in the order of their places: three owned apps, then one
    installed app. When one kind ends, the other takes the places."""
    left, right, out = list(owned), list(installed), []
    while left or right:
        turn_of_install = (len(out) + 1) % INSTALLED_EVERY == 0
        source = right if right and (turn_of_install or not left) else left
        out.append(source.pop(0))
    return out


def _line(row: Any, parts: frozenset[str] = frozenset()) -> str:
    """One app as compact JSON: its id and its name, with the purpose and the
    objects when *parts* names them. JSON escapes a quote and a line break."""
    entry: dict[str, Any] = {"id": row.id, "name": row.name}
    if row.purpose and "purpose" in parts:
        whole = row.purpose
        entry["purpose"] = (whole if len(whole) <= BLOCK_PURPOSE
                            else whole[:BLOCK_PURPOSE - 1].rstrip() + "…")
    if row.objects and "objects" in parts:
        entry["objects"] = list(row.objects[:MAX_OBJECTS])
    return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


def render(owned: Sequence[Any], installed: Sequence[Any]) -> str:
    """The whole block, at most :data:`MAX_CHARS` characters, or an empty text
    with no app. The rule is our own text and stands outside the frame.

    Each app gets its id and its name first, so a member with many apps loses
    no app of the first :data:`MAX_APPS` to a long purpose. Then the free space
    takes the objects of the apps, and last the purposes, in the same order."""
    from acb_skills.untrusted import UntrustedFrame

    rows = _picked(owned, installed)
    if not rows:
        return ""
    frame = UntrustedFrame.new()

    def text_of(lines: list[str]) -> str:
        more = len(rows) - len(lines)
        left = (f" {more} more apps are not in the block. "
                "studio_package_get with no id lists them.") if more else ""
        return "\n".join([
            "## Studio apps", _RULE + left, frame.note(_SOURCE),
            frame.wrap(_LABEL, "\n".join(lines))])

    lines: list[str] = []
    for row in rows[:MAX_APPS]:
        if len(text_of([*lines, _line(row)])) > MAX_CHARS:
            break
        lines.append(_line(row))
    free = MAX_CHARS - len(text_of(lines))
    held: list[frozenset[str]] = [frozenset()] * len(lines)
    for part in ("objects", "purpose"):
        for i, row in enumerate(rows[:len(lines)]):
            fuller = _line(row, held[i] | {part})
            if len(fuller) - len(lines[i]) <= free:
                free -= len(fuller) - len(lines[i])
                held[i], lines[i] = held[i] | {part}, fuller
    return text_of(lines) if lines else ""


async def _capped(db: Any, ms: str) -> str:
    """Set the local ``statement_timeout`` to *ms* and give the old value."""
    from sqlalchemy import text

    old = (await db.execute(text("SELECT current_setting('statement_timeout')"))).scalar_one()
    await db.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": ms})
    return str(old)


async def read(db: Any, member: str, org: str) -> list[Any] | None:
    """Read the apps of *member* and put the block in the holder.

    *db* is the tenant session of the turn, and *member* is the verified
    member of the run. The read runs in a SAVEPOINT, so a failed statement
    leaves the session usable. Each statement has :data:`STATEMENT_MS`, so a
    slow read does not hold the turn. A fault gives no block and one log line
    with the class of the error.

    Returns the rows of ``resolve.visible_installs`` that it read, so the read
    of F10b-3 in the same turn runs no second one, or None when it read none.
    When that read itself fails or times out, it returns ``[]``: a second read
    with no limit would hold the turn for the same slow statement."""
    holder = _HOLDER.get()
    if holder is None:
        return None
    installs: list[Any] | None = None
    asked = False
    try:
        from acb_common.studio_flags import shared_text_ask_on
        from gateway.package_host import resolve
        from gateway.package_host.flags import package_host_allowed
        from gateway.studio import app_index

        host = bool(package_host_allowed(org))
        # Task 7410: on the switch of the mark, an app of another member shows a short name and
        # no purpose. The list of ``studio_package_get`` gives both, and it marks the run.
        short = {"short_others": True} if shared_text_ask_on(org) else {}
        began = time.monotonic()
        async with db.begin_nested():
            old = await _capped(db, str(STATEMENT_MS))
            if host:
                asked = True
                installs = list(await resolve.visible_installs(db, viewer=member))
            owned, seen = await app_index.index_rows(
                db, member, host=host, installs=installs, **short)
            await _capped(db, old)  # a rollback of the SAVEPOINT restores it too
        text = render(owned, seen)
        if text:
            holder[:] = [text]
        _log.info("executor.app_index", owned=len(owned), installed=len(seen),
                  chars=len(text), ms=int((time.monotonic() - began) * 1000))
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("executor.app_index_unread", error_type=type(exc).__name__)
        if asked and installs is None:
            return []
    return installs
