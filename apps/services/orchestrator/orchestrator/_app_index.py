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

_LABEL = "STUDIO APPS"
_RULE = (
    "The company built these apps in AI Studio, and this member can read them. "
    "When a question can be about the records of one of them, read that app first, "
    "also when the member names no app. Do not say that you do not know before you "
    "look. Read with studio_record_list: package_id is the id, and object is one of "
    "the objects. When you do not hold that tool, call load_skill_tools with the pack "
    "studio-more. Name the app that gave the answer. To name a customer or a task of a "
    "record, read it with the CRM tools or the Projects tools too.")
_SOURCE = "The rows of the block are the names and the purposes that members wrote."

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


def _line(row: Any) -> str:
    """One app as compact JSON. JSON escapes a quote and a line break."""
    entry: dict[str, Any] = {"id": row.id, "name": row.name}
    if row.purpose:
        entry["purpose"] = row.purpose
    if row.objects:
        entry["objects"] = list(row.objects[:MAX_OBJECTS])
    return json.dumps(entry, ensure_ascii=False, separators=(",", ":"))


def render(owned: Sequence[Any], installed: Sequence[Any]) -> str:
    """The whole block, at most :data:`MAX_CHARS` characters, or an empty text
    with no app. The rule is our own text and stands outside the frame."""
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
    return text_of(lines) if lines else ""


async def read(db: Any, member: str, org: str) -> list[Any] | None:
    """Read the apps of *member* and put the block in the holder.

    *db* is the tenant session of the turn, and *member* is the verified
    member of the run. The read runs in a SAVEPOINT, so a failed statement
    leaves the session usable. A fault gives no block and one log line with
    the class of the error.

    Returns the rows of ``resolve.visible_installs`` that it read, so the read
    of F10b-3 in the same turn runs no second one, or None when it read none."""
    holder = _HOLDER.get()
    if holder is None:
        return None
    installs: list[Any] | None = None
    try:
        from gateway.package_host import resolve
        from gateway.package_host.flags import package_host_allowed
        from gateway.studio import app_index

        host = bool(package_host_allowed(org))
        async with db.begin_nested():
            if host:
                installs = list(await resolve.visible_installs(db, viewer=member))
            owned, seen = await app_index.index_rows(
                db, member, host=host, installs=installs)
        text = render(owned, seen)
        if text:
            holder[:] = [text]
        _log.info("executor.app_index", owned=len(owned), installed=len(seen),
                  chars=len(text))
    except Exception as exc:  # the class only: a DB message can echo a value
        _log.warning("executor.app_index_unread", error_type=type(exc).__name__)
    return installs
