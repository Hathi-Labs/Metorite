"""The hand-off of a private part to the asker (FO-43c, rule 3b, task 5513).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, the FO-43c
block, §19.1b (D-CHT-5), and ``front_office_apps.md`` §2.7 rule 3b.

When the send check removes a part of a post (``SendVerdict.removed``), the
asker of the tag gets the hand-off. It holds one line for each removed
reference of a known kind:

* a bare link to the record, when the asker can open it alone
  (``read_scope.asker_opens_record``). The link holds no title and no field
  value. A CRM link comes from ``retrieval/sources.crm_href``, as the send
  check reads it. A task link is the projects link of the task.
* :data:`CANNOT_SHARE` for each other one. It names no record: no id and no
  title.

A reference of the ``unknown`` kind gets no line. A run with no asker (a
workflow post) and a paused run get an empty hand-off.

Rules that must stay true:

* This module builds the hand-off, and it delivers nothing. It calls no
  send, and it starts no 1:1 turn (D-CHT-5). Only the owner writes
  ``HEADLESS_TURN_ORGS``. A later slice delivers the hand-off.
* "Cannot share" goes only into the asker's hand-off, never into the group
  (Q5 of the FO-43c block).
* The channel run never reads the removed part. The asker check reads only
  whether the asker can open the record.

Fences: ``tests/unit/test_team_channel_private_part_r8.py`` (R8 and hermetic)
and ``tests/unit/test_team_channel_structure.py``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from gateway.retrieval.sources import CRM_KINDS as _LINK_KINDS
from gateway.retrieval.sources import crm_href
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.policy import CRM_KINDS
from gateway.team_channels.read_scope import TASK_KIND, asker_opens_record
from gateway.team_channels.send_check import TypedRef
from gateway.team_channels.store import _channel_uuid

#: The line for a removed part that the asker cannot open alone. It names
#: no record.
CANNOT_SHARE = (
    "One part of my answer stayed out of the channel. "
    "I cannot share that part with you."
)

#: Each kind of ``policy.CRM_KINDS``, to its key of ``retrieval/sources``.
_LINK_KEYS: dict[str, str] = {
    tab: key
    for key, (_noun, _fields, tab, _param) in _LINK_KINDS.items()
    if tab in CRM_KINDS
}


@dataclass(frozen=True)
class Handoff:
    """The hand-off of one post for its asker. It is data, and it goes
    nowhere by itself."""

    asker: str | None
    channel_id: str
    lines: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.lines

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def is_known(ref: TypedRef) -> bool:
    """True when *ref* has a kind that the hand-off can link."""
    return ref.kind in CRM_KINDS or ref.kind == TASK_KIND


def record_link(kind: str, record_id: Any) -> str | None:
    """The bare link of one record, or None. It holds the id only.

    The link is a relative path, as the send check reads it. The slice that
    delivers the hand-off in a 1:1 chat must make it absolute.
    """
    rid = _channel_uuid(record_id)
    if rid is None:
        return None
    if kind == TASK_KIND:
        return f"/projects?task={rid}"
    key = _LINK_KEYS.get(kind)
    return crm_href(key, rid) if key else None


def _gets_nothing(run: Any) -> bool:
    """True when the run has no asker, or its scope is paused."""
    return not getattr(run, "asker", None) or bool(run.scope.paused)


def build_handoff(run: Any, removed: Iterable[TypedRef],
                  opens: Mapping[TypedRef, bool]) -> Handoff:
    """The hand-off of *run* for the references in *removed*.

    *run* is a ``run_tools.ChannelRun``. *removed* is ``SendVerdict.removed``.
    *opens* maps each known reference to the answer of the asker check. A
    reference with no answer counts as one that the asker cannot open. It is
    pure: it makes no read.
    """
    if _gets_nothing(run):
        return Handoff(getattr(run, "asker", None), run.channel_id)
    lines: list[str] = []
    for ref in removed:
        if not is_known(ref):
            continue
        link = record_link(ref.kind, ref.id) if opens.get(ref) is True else None
        lines.append(link or CANNOT_SHARE)
    return Handoff(run.asker, run.channel_id, tuple(lines))


async def asker_handoff(db: Any, run: Any, removed: Iterable[TypedRef]) -> Handoff:
    """The hand-off of *run*, with the asker check for each known reference.

    It runs in the caller's tenant session. It reads only the asker's own
    read (``read_scope.asker_opens_record``), and then it calls
    :func:`build_handoff`.
    """
    refs = tuple(removed)
    if _gets_nothing(run):
        return build_handoff(run, refs, {})
    opens: dict[TypedRef, bool] = {}
    # D241.13: while a guest is in the channel, a post holds no record, and so
    # no link to one. A guest can join during the run, so it reads again.
    now = await channel_audience(db, run.channel_id)
    if now is None or now.guests:
        return build_handoff(run, refs, {})
    for ref in refs:
        if is_known(ref) and ref not in opens:
            opens[ref] = await asker_opens_record(db, run.asker, ref.kind, ref.id)
    return build_handoff(run, refs, opens)
