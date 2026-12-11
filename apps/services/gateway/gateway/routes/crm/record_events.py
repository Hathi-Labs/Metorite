"""The events of a lead or a deal write: note them in the transaction, send
them after the commit (CRX rung 4b, task 6060).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4b. H2, CRM events".

``core_events`` owns the five topics, the payloads and the one bus. This module
owns WHEN. A write path makes one :class:`Staged` and calls :meth:`Staged.lead`,
:meth:`Staged.deal` or :meth:`Staged.moves` INSIDE its session. Then it calls
:meth:`Staged.send` AFTER the ``async with`` block, which is the commit. So a
write that rolls back sends nothing, because the code after the block never
runs. :meth:`Staged.send` never raises.

* A note reads the flag first (``CORE_EVENTS_ORGS``, never the journey-log
  flag). With the flag off it sends no SQL. With the flag on, it asks for the
  Mirror mode once, and a Mirror org notes nothing.
* The paths that call it are the four that the journey log covers
  (``records.create_record``, ``pipeline._create_deal``, ``form_lead`` and
  ``form_deal``) and the one stage move (``pipeline.apply_status_transition``).
  The two form paths send from the thank-you task instead, because the door
  commits after the target returns (``core_events.emit_form_submitted``).
  The import, the mirror sync and the own modules never call it.

Fence: ``tests/unit/test_crm_events.py``, ``tests/unit/test_crm_events_r8.py``.
"""

from __future__ import annotations

from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from gateway import core_events
from gateway.routes.crm.core import is_mirror_mode

_log = get_logger("gateway.crm.record_events")


class Staged:
    """The events of one transaction, in order. Plain data until :meth:`send`."""

    def __init__(self, actor_kind: str = "member") -> None:
        self.actor_kind = actor_kind
        self._items: list[tuple[str, tuple[Any, ...]]] = []
        self._open: bool | None = None

    async def _wanted(self, db: Any) -> bool:
        """True when this org takes events. The flag first, then the Mirror
        mode, each read once."""
        if self._open is None:
            org = current_tenant()
            self._open = bool(
                core_events.core_events_allowed(org) and not await is_mirror_mode(db, org))
        return self._open

    async def lead(self, db: Any, row: Any) -> None:
        """Note ``crm.lead.created`` for the row that the INSERT returned."""
        if await self._wanted(db):
            self._items.append((core_events.LEAD_CREATED, (
                str(row.id), getattr(row, "pipeline_id", None),
                getattr(row, "status_id", None), self.actor_kind)))

    async def deal(self, db: Any, row: Any) -> None:
        """Note ``crm.deal.created`` for the row that the INSERT returned."""
        if await self._wanted(db):
            self._items.append((core_events.DEAL_CREATED, (
                str(row.id), getattr(row, "pipeline_id", None),
                getattr(row, "status_id", None), self.actor_kind)))

    async def moves(self, db: Any, record_id: str, moved: list[dict[str, Any]]) -> None:
        """Note the events of the stage moves of one deal. *moved* is what
        ``apply_status_transition`` collected. Each move notes
        ``crm.deal.stage_changed``, and a move into a Won or Lost stage notes
        ``crm.deal.won`` or ``crm.deal.lost`` after it."""
        if not moved or not await self._wanted(db):
            return
        for move in moved:
            args = (str(record_id), move.get("pipeline_id"), move.get("from_stage_id"),
                    move.get("to_stage_id"), self.actor_kind)
            self._items.append((core_events.DEAL_STAGE_CHANGED, args))
            if move.get("to_kind") == "won":
                self._items.append((core_events.DEAL_WON, args))
            elif move.get("to_kind") == "lost":
                self._items.append((core_events.DEAL_LOST, args))

    def topics(self) -> list[str]:
        """The topics that :meth:`send` will send, in order."""
        return [topic for topic, _ in self._items]

    async def send(self) -> int:
        """Send each noted event, in order, ONCE. Answer how many went out.
        Call it after the commit only. It never raises, and the list is empty
        after it, so a second call sends nothing."""
        items, self._items = self._items, []
        sent = 0
        for topic, args in items:
            try:
                if await core_events.EMIT_SITES[topic](*args):
                    sent += 1
            except Exception as exc:  # the write is committed and stands
                _log.warning("crm.record_events.send_failed", topic=topic,
                             error_class=type(exc).__name__)
        return sent
