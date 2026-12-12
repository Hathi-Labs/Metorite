"""CRM · which lead first (CRX rung 10c, task 6190). Spec ``crm_complete.md`` 10c.

    GET /crm/lead-points    the points that count, and what each is for
    PUT /crm/lead-points    a CRM admin changes the points

**The rule.** Code gives each open lead points from five facts that exist. No model
gives a number, and no person gets a score (``crm_conversational.md`` §14.2). The
score is of a LEAD, never of a member.

* **source** — the ``source`` of the lead (``form``, ``email``, ``agent``, ...).
* **form answer** — a form post that made or found the lead, with an answer.
* **mail thread** — a mail from the lead's address, in the mailboxes of the VIEWER,
  in the last :data:`MAIL_DAYS` days, whose thread no one closed. A private mailbox
  stays private, so this one fact depends on who looks (``activities._email_entries``).
* **age** — the lead is :data:`AGE_TIERS` days old at most. One tier counts.
* **next step** — an open task, or a call or meeting ahead (``core.NEXT_ACTIVITY_SQL``).

**One lead, one score.** :func:`score` is a pure function of the facts, the points and
the day. The parts add up to the total, and a fact whose points are 0 is not a fact.
A lead with no fact has NO score (``None``), and it is not 0. It sorts last.

**The store.** The points of an org are one row of ``org_settings`` under
:data:`SETTING_KEY` (tenant-scoped since migration 234). Nothing is a new table.

**The sort.** ``?sort=best_first`` is not an entry of ``core.LEADS.sorts``. The sort
needs facts from other tables, so :func:`rank` orders in code, and ``records._list``
asks for it only when ``CRM_LEAD_POINTS_ORGS`` names the org. Off the flag the key is
a 422, as before.

Fence: ``tests/unit/test_crm_lead_points.py`` and ``test_crm_lead_points_r8.py``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_permission
from fastapi import Depends, HTTPException
from gateway.routes.crm import flags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.activities import _email_account_scope
from gateway.routes.crm.core import NEXT_ACTIVITY_SQL, _tenant_session, actor, router
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The query key of the sort, and the key of ``org_settings``. One name each.
SORT_KEY = "best_first"
SETTING_KEY = "crm_lead_points"

#: A mail older than this does not count.
MAIL_DAYS = 14
#: A lead older than the last tier has no age fact.
AGE_TIERS = (("age_fresh", 2), ("age_week", 7), ("age_month", 30))
#: The most leads that one "Best first" read ranks. A bigger set keeps its newest.
MAX_RANKED = 5000
#: The most points one fact gives.
MAX_POINTS = 100

#: The points of an org that has set none, in the order that the parts show.
DEFAULTS: dict[str, int] = {
    "source_form": 15, "source_email": 10, "source_agent": 5,
    "source_import": 0, "source_manual": 0,
    "form_answer": 15, "mail_thread": 25, "next_step": 10,
    "age_fresh": 20, "age_week": 10, "age_month": 5,
}

#: What each key says on a card. The reason of a lead reads these.
LABELS: dict[str, str] = {
    "source_form": "Came from a form", "source_email": "Came by mail",
    "source_agent": "Found by an agent", "source_import": "Imported",
    "source_manual": "Added by hand",
    "form_answer": "Sent a form answer", "mail_thread": "Open mail thread",
    "next_step": "Has a next step",
}


@dataclass(frozen=True)
class Facts:
    """What is known of one lead. ``age_days`` is whole days since it was made."""

    source: str | None = None
    form_answer: bool = False
    mail_thread: bool = False
    next_step: bool = False
    age_days: int | None = None


@dataclass(frozen=True)
class Part:
    key: str
    points: int
    label: str


@dataclass(frozen=True)
class LeadPoints:
    """The score of one lead: the parts, and the one reason that a card shows."""

    total: int
    parts: tuple[Part, ...]
    reason: str

    def wire(self) -> dict[str, Any]:
        return {
            "total": self.total, "reason": self.reason,
            "parts": [{"key": p.key, "points": p.points, "label": p.label} for p in self.parts],
        }


def merged(stored: Any) -> dict[str, int]:
    """The points that count: the defaults, then each valid stored value.

    Lenient on read, as ``settings.stored_labels``: a key that is not known and a
    value that is not a whole number from 0 to :data:`MAX_POINTS` are left out.
    The write path refuses both.
    """
    out = dict(DEFAULTS)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in DEFAULTS and type(value) is int and 0 <= value <= MAX_POINTS:
                out[key] = value
    return out


def age_text(days: int) -> str:
    if days <= 0:
        return "today"
    return "1 day ago" if days == 1 else f"{days} days ago"


def score(facts: Facts, points: dict[str, int]) -> LeadPoints | None:
    """The points of one lead, or ``None`` when no fact holds.

    The same facts and points give the same answer. The parts add up to the total.
    """
    parts: list[Part] = []
    if facts.source:
        key = f"source_{facts.source}"
        if points.get(key, 0) > 0:
            parts.append(Part(key, points[key], LABELS[key]))
    for key, held in (
        ("form_answer", facts.form_answer),
        ("mail_thread", facts.mail_thread),
        ("next_step", facts.next_step),
    ):
        if held and points.get(key, 0) > 0:
            parts.append(Part(key, points[key], LABELS[key]))
    when = ""
    if facts.age_days is not None:
        for key, limit in AGE_TIERS:
            if facts.age_days <= limit:
                if points.get(key, 0) > 0:
                    when = age_text(facts.age_days)
                    parts.append(Part(key, points[key], f"Added {when}"))
                break
    if not parts:
        return None
    lead = max(
        (p for p in parts if not p.key.startswith("age_")), key=lambda p: p.points, default=None,
    )
    reason = parts[0].label if lead is None else (f"{lead.label}, {when}" if when else lead.label)
    return LeadPoints(sum(p.points for p in parts), tuple(parts), reason)


# ── The read of the facts ────────────────────────────────────────────────────

_POINTS_SQL = (
    "SELECT value FROM org_settings "
    "WHERE organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND key = :key"
)

_UPSERT_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    "VALUES (CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid), :key, "
    "CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO UPDATE SET value = EXCLUDED.value, "
    "updated_by = EXCLUDED.updated_by, updated_at = now() RETURNING value"
)

#: One read of the facts of many leads. The mail is one scan of the viewer's recent
#: mail, joined by address, and not one scan for each lead.
_FACTS_SQL = (
    "WITH mail AS ("
    " SELECT DISTINCT lower(em.from_address->>'email') AS addr"
    " FROM email_messages em"
    " LEFT JOIN email_thread_status ts"
    " ON ts.account_id = em.account_id AND ts.thread_id = em.thread_id"
    " WHERE {scope} AND em.received_at > :since"
    " AND (ts.status IS NULL OR ts.status IN ('NEEDS_REPLY', 'AWAITING'))) "
    "SELECT l.id, l.source, l.created_at,"
    " EXISTS (SELECT 1 FROM crm_form_submissions s WHERE s.record_kind = 'lead'"
    "  AND s.record_id = l.id AND s.outcome IN ('created', 'linked')"
    "  AND s.answers <> '{{}}'::jsonb) AS form_answer,"
    " (l.email IS NOT NULL AND EXISTS (SELECT 1 FROM mail WHERE mail.addr = lower(l.email)))"
    "  AS mail_thread,"
    " EXISTS (SELECT 1 FROM crm_activities a WHERE a.lead_id = l.id AND "
    + NEXT_ACTIVITY_SQL
    + ") AS next_step "
    "FROM crm_leads l WHERE l.id = ANY(CAST(:ids AS uuid[]))"
)


async def load_points(db: Any) -> dict[str, int]:
    """The points of the bound org: its stored ones over the defaults."""
    row = (await db.execute(text(_POINTS_SQL), {"key": SETTING_KEY})).first()
    value = row.value if row else None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = None
    return merged(value)


async def score_leads(
    db: Any, ids: list[str], user: Any, *, now: datetime | None = None,
    points: dict[str, int] | None = None,
) -> dict[str, LeadPoints | None]:
    """The score of each lead id: ONE read of the facts, then :func:`score`.

    The viewer sets only the mail fact: it reads the mailboxes of ``user`` and no
    other. A lead that is not found has no entry.
    """
    if not ids:
        return {}
    now = now or datetime.now(UTC)
    points = points if points is not None else await load_points(db)
    params: dict[str, Any] = {
        "ids": [str(i) for i in ids], "since": now - timedelta(days=MAIL_DAYS),
        "uid": getattr(user, "email", None) or "anonymous",
    }
    scope = _email_account_scope(None, params)
    rows = (await db.execute(text(_FACTS_SQL.format(scope=scope)), params)).fetchall()
    out: dict[str, LeadPoints | None] = {}
    for r in rows:
        made = r.created_at
        age = max(0, (now - made).days) if made is not None else None
        out[str(r.id)] = score(
            Facts(
                source=r.source, form_answer=bool(r.form_answer),
                mail_thread=bool(r.mail_thread), next_step=bool(r.next_step), age_days=age,
            ),
            points,
        )
    return out


def rank(
    ids: list[str], scores: dict[str, LeadPoints | None], *, direction: str = "desc",
) -> list[str]:
    """The ids, best first (``desc``) or least first (``asc``). No score goes last.

    A tie keeps the order of *ids*, which the caller gives newest first. It is
    the NULLS LAST of the other sorts.
    """
    scored = [i for i in ids if scores.get(i) is not None]
    bare = [i for i in ids if scores.get(i) is None]
    scored.sort(key=lambda i: scores[i].total, reverse=direction != "asc")  # type: ignore[union-attr]
    return [*scored, *bare]


def attach(rows: list[dict[str, Any]], scores: dict[str, LeadPoints | None]) -> None:
    """Set ``lead_points`` on each lead row, in place: the wire form, or ``None``."""
    for row in rows:
        found = scores.get(str(row.get("id")))
        row["lead_points"] = found.wire() if found else None


# ── The routes ───────────────────────────────────────────────────────────────

class PointsOut(BaseModel):
    #: The points that count now.
    points: dict[str, int]
    #: The points of an org that set none.
    defaults: dict[str, int]
    #: What each key is for.
    labels: dict[str, str]
    max_points: int = MAX_POINTS


class PointsIn(BaseModel):
    """The body of ``PUT /crm/lead-points``. No other field (R11).

    A key that is left out keeps the default. The map replaces the stored one.
    """

    model_config = ConfigDict(extra="forbid")

    points: dict[str, int] = Field(default_factory=dict)


def _out(points: dict[str, int]) -> PointsOut:
    labels = {**LABELS, **{k: f"Added {n} days ago or less" for k, n in AGE_TIERS}}
    return PointsOut(points=points, defaults=dict(DEFAULTS), labels=labels)


@router.get("/lead-points", response_model=PointsOut,
            dependencies=[Depends(flags.require_crm_lead_points)])
async def read_points(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> PointsOut:
    """The points that count, for the screen and for a member who asks why."""
    # The org comes from the bound tenant of the session, never from the request.
    async with _tenant_session() as db:
        return _out(await load_points(db))


@router.put("/lead-points", response_model=PointsOut,
            dependencies=[Depends(flags.require_crm_lead_points),
                          require_permission(ADMIN_PERMISSION)])
async def save_points(
    body: PointsIn, user: Annotated[UserContext, Depends(get_current_user)],
) -> PointsOut:
    """A CRM admin sets the points. An unknown key, or a value that is not a whole
    number from 0 to :data:`MAX_POINTS`, is a 422 before any SQL."""
    for key, value in body.points.items():
        if key not in DEFAULTS:
            raise HTTPException(status_code=422, detail=f"Unknown points key '{key}'. "
                                f"One of: {sorted(DEFAULTS)}.")
        if not 0 <= value <= MAX_POINTS:
            raise HTTPException(status_code=422,
                                detail=f"'{key}' is from 0 to {MAX_POINTS} points.")
    value = merged(body.points)
    async with _tenant_session() as db:
        await db.execute(
            text(_UPSERT_SQL),
            {"key": SETTING_KEY, "value": json.dumps(value), "by": actor(user)},
        )
    return _out(value)
