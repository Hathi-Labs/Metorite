"""``setup_status(org, member)``: the one status function of the setup steps (OB-1a).

Spec: ``project-docs/specs/onboarding.md`` §4, §5, §7.1 and §7.2.
``personalization.md`` §12.5 names the same function. PZ-16 adds the profile
items to the same registry later. A second "setup status" or "onboarding
status" function is a defect. Fence: ``tests/unit/test_setup_status_source.py``.

**One registry row per step.** A :class:`Step` holds the id, the audience (a
permission and a feature, both optional), the app, and the "done when" query.
Each query reads the REAL row, under the bound tenant, and gives one row:
``(n, done_at)``. A step is ``done`` when ``n`` is above 0. A click never
makes a step done.

**The answer per step** is ``done``, ``open`` or ``skipped``:

* ``done`` wins. A member who skipped a step and then did it reads ``done``.
* ``skipped`` comes from ``user_settings.my_day_prefs`` key ``setup``, key
  ``skipped`` (spec §7.2). This module only reads it. OB-1b writes it.
* A snoozed step stays ``open`` and also holds ``snoozed_until`` (SH-12a),
  from the key ``snoozed_until`` of ``setup``. An old card drops a status that
  it does not know, and then it can say "You're set up" for good. So a snooze
  is a field and not a status.
* ``done_at`` is the time of the real row, or None where the row has no
  timestamp that we can read.

**Tenancy (R5).** The session is ``tenant_session(org)``, so FORCE row level
security binds each query. Each statement also names the bound tenant, so a
role that bypasses RLS still reads one org only. The caller gives the org and
the member from its own session, and never from request input.

**The audience.** A step shows to a member when the member holds its
permission and its feature. With no checks given, every step shows. The route
passes the session's own checks. ``connect_calendar`` waits on CE-10
(``calendar_events_reminders.md``) and is not in the registry yet.

**Two places (SH-12, ``personalization.md`` §18.15).** A row with ``place``
``start`` is a step of the Get started card. A row with ``place`` ``company`` is
an item of the company list. :func:`visible_steps`, and so
:func:`setup_status`, reads ``start`` rows only, so a company row never reaches
the card or the chat view. ``gateway.setup_company`` reads the company rows.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.connections.store import CONNECTED_BY_MEMBER_SQL, ORG_CRM_CONNECTION_SQL
from gateway.retrieval.sources import crm_forms_href

#: The tenant that the session binds. Each statement names it beside RLS.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The three answers of a step.
DONE, OPEN, SKIPPED = "done", "open", "skipped"

#: The key of ``my_day_prefs`` that holds the card's state (spec §7.2).
SETUP_PREFS_KEY = "setup"

#: The two values of ``Step.place``.
START, COMPANY = "start", "company"

#: The areas of the company list: "Company", "Communication", and the areas of
#: the Manufacturer pack (``company_model.md`` §3.6). ONT-1c adds the fence that
#: compares them with the pack.
AREAS: tuple[str, ...] = (
    "company", "communication", "sales", "finance", "product_design", "operations",
    "inventory", "procurement", "bill_of_materials", "after_sales",
)


@dataclass(frozen=True)
class Step:
    """One row of the registry."""

    id: str
    #: The app that the step's act opens (a nav slug).
    app: str
    #: The permission the member needs to see the step, or None.
    permission: str | None
    #: The feature the member needs to see the step, or None.
    feature: str | None
    #: "Done when": a statement that gives one row ``(n, done_at)``. It takes
    #: ``:m``, the member's address, and names the bound tenant itself. A company
    #: row may also give ``have``, ``total``, ``attention`` and ``live``. ``None``
    #: on a row that names a ``reader`` or a ``same_as``.
    done_sql: str | None
    #: One more test of the audience, for a step that is dark for some orgs:
    #: ``(org, member, feature check)``. ``None`` lets the step through.
    offered: Callable[[str, str, Callable[[str], bool]], bool] | None = None
    #: ``start`` or ``company``. Each field below is of a company row (SH-12).
    place: str = START
    #: One id of :data:`AREAS`.
    area: str | None = None
    #: What the item gives the company, in one line.
    unlocks: str = ""
    #: The ids of the items that come first. Empty for each row of v1.
    needs: tuple[str, ...] = ()
    weight: int = 0
    #: The permission of the act. ``None``: each member does their own part.
    fix_permission: str | None = None
    #: The access rules of the app, all of them: ``feature:<slug>``, or
    #: :data:`CRM_ACCESS_RULE`. A viewer outside a rule never sees the row.
    app_rule: tuple[str, ...] = ()
    #: The page of the act. ``None``: the row has no page.
    href: str | None = None
    #: The feature that opens the page, where the row itself has no app rule.
    href_feature: str | None = None
    #: The built step whose query answers the same fact, so it has one query.
    same_as: str | None = None
    #: A reader of ``gateway.setup_company``, for a fact that is no SQL.
    reader: str | None = None


#: The member's own settings rows, in any spelling of the address (a row keys
#: on the spelling of the session that wrote it).
_MY_SETTINGS = (
    f"FROM user_settings WHERE organization_id = {_BOUND_ORG} "
    "AND lower(user_id) = lower(:m)"
)


#: "Done when" of ``ask_assistant`` (task 7135): a question of the member, in a
#: chat that the member owns or joined. Three rows of the member count:
#:
#: - ``member_typed`` is not FALSE: typed in the app, in WhatsApp, or a row from
#:   before the mark (the rule of the Usage tab, ``routes/admin/usage.py``);
#: - the mark ``example_ask``: the member tapped an example question
#:   (``lib/exampleAsk.ts``), which is never typed;
#: - the mark ``edited``: the member wrote the question again. The edit takes the
#:   place of the first row, so without this the step would open again.
#:
#: A forwarded WhatsApp message holds the words of another person, so it never
#: counts. A choice in a reply, a card act and Continue do not count. The read
#: takes a count and a time, never the text. The close of the chat hint writes
#: ``chat_first_message_at``, so that stamp is NOT this fact. The bound tenant
#: bounds the read, as in the Usage tab.
_ASKED_SQL = (
    "SELECT count(*) AS n, min(m.created_at) AS done_at FROM chat_message m "
    f"WHERE m.organization_id = {_BOUND_ORG} "
    "AND m.session_id IN ("
    "SELECT s.id FROM chat_session s "
    f"WHERE s.organization_id = {_BOUND_ORG} AND lower(s.user_id) = lower(:m) "
    "UNION SELECT p.session_id FROM chat_session_participant p "
    f"WHERE p.organization_id = {_BOUND_ORG} AND lower(p.subject) = lower(:m)) "
    "AND m.role = 'user' AND (m.member_typed IS NOT FALSE "
    """OR m.custom_events @> CAST('[{"name": "example_ask"}]' AS jsonb) """
    """OR m.custom_events @> CAST('[{"name": "edited"}]' AS jsonb)) """
    "AND NOT COALESCE(m.custom_events, CAST('[]' AS jsonb)) "
    """@> CAST('[{"name": "forwarded"}]' AS jsonb) """
    "AND lower(m.author_email) = lower(:m)"
)


def _phone_push_offered(org: str, member: str, feature: Callable[[str], bool]) -> bool:
    """True where the control on My Profile draws (task 7135).

    It holds each condition of ``GET /push/public-key``: the feature of the
    router, the switch, the public key and the subject. It adds no flag."""
    from gateway.push import flags

    return (
        feature("chat")
        and flags.enabled()
        and flags.public_key() is not None
        and flags.subject() is not None
    )


def _know_me_offered(org: str, member: str, feature: Callable[[str], bool]) -> bool:
    """True where the assistant profile is on for the org (task 7399).

    With it off, the page of the step has no interview. It adds no flag."""
    from acb_common.assistant_profile import enabled_for

    return enabled_for(org)


def _connect_surfaces_offered(org: str, member: str, feature: Callable[[str], bool]) -> bool:
    from gateway.connect_surfaces import step_offered

    return step_offered(org, member, feature)


#: The access rule of the CRM, by the name of its gate (``routes/crm/access.py``).
CRM_ACCESS_RULE = "require_crm_access"

#: The people that ``co.reporting_lines`` counts. ``employment_type`` may be NULL.
#: ``IN`` reads the set once. A correlated ``EXISTS`` in a ``FILTER`` reads it
#: again for each person, which takes seconds with some thousands of people.
_REPORTING_LINES_SQL = (
    "WITH live AS (SELECT id, manager_id FROM people "
    f"WHERE organization_id = {_BOUND_ORG} AND status = 'active' "
    "AND employment_type IS DISTINCT FROM 'agent'), "
    "tally AS (SELECT count(*) AS total, count(*) FILTER ("
    "WHERE manager_id IN (SELECT id FROM live) AND manager_id <> id) AS have FROM live) "
    "SELECT CASE WHEN total >= 2 AND total - have <= 1 THEN 1 ELSE 0 END AS n, "
    "NULL AS done_at FROM tally"
)

#: Each active member against their own mailbox rows. A shared mailbox stands in
#: the same table, with ``shared_since`` and the member who connected it
#: (migration 296). It is not a mailbox of that member, so it does not count.
_MAILBOXES_SQL = (
    "WITH tally AS (SELECT count(*) AS total, count(*) FILTER ("
    "WHERE lower(member.email) IN (SELECT lower(box.user_id) FROM email_accounts box "
    f"WHERE box.organization_id = {_BOUND_ORG} AND box.shared_since IS NULL)) AS have "
    f"FROM app_user member WHERE member.organization_id = {_BOUND_ORG} "
    "AND member.status = 'active') "
    "SELECT CASE WHEN total > 0 AND have = total THEN 1 ELSE 0 END AS n, "
    "NULL AS done_at, have, total FROM tally"
)

#: One deal, or one CRM connection of the org that is not disconnected. A broken
#: connection stays done and asks for attention. An org that works in the CRM of
#: Metorite needs no connection, so there it asks for nothing.
_CRM_SQL = (
    f"WITH link AS ({ORG_CRM_CONNECTION_SQL}), "
    "deal AS (SELECT min(created_at) AS first_at FROM crm_deals "
    f"WHERE organization_id = {_BOUND_ORG}) "
    "SELECT link.n + CASE WHEN deal.first_at IS NULL THEN 0 ELSE 1 END AS n, "
    "LEAST(link.done_at, deal.first_at) AS done_at, "
    "link.broken > 0 AND NOT EXISTS (SELECT 1 FROM crm_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND mode = 'native') AS attention "
    "FROM link, deal"
)

#: A live form, and one real enquiry. The outcomes are of migrations 612 and 651:
#: ``failed`` and ``retrying`` made no lead. A deleted form does not count.
_FORM_SQL = (
    "WITH form AS (SELECT id, status FROM crm_forms "
    f"WHERE organization_id = {_BOUND_ORG} AND deleted_at IS NULL), "
    "enquiry AS (SELECT min(sent.created_at) AS first_at FROM crm_form_submissions sent "
    f"JOIN form ON form.id = sent.form_id WHERE sent.organization_id = {_BOUND_ORG} "
    "AND sent.outcome IN ('created', 'linked', 'needs_fix', 'duplicate')), "
    "door AS (SELECT count(*) AS live FROM form WHERE status = 'live') "
    "SELECT CASE WHEN door.live > 0 AND enquiry.first_at IS NOT NULL THEN 1 ELSE 0 END AS n, "
    "enquiry.first_at AS done_at, door.live > 0 AS live FROM door, enquiry"
)

#: A source that one discovery finished, and that nobody disconnected. ``state``
#: alone is not the fact: each new discovery moves a ready source back to
#: ``discovering`` (``kb_sync/discovery.py``).
_DOCUMENTS_SQL = (
    "SELECT count(*) AS n, min(discovered_at) AS done_at, "
    "count(*) FILTER (WHERE state IN ('ready', 'discovering')) = 0 AS attention "
    f"FROM kb_sources WHERE organization_id = {_BOUND_ORG} "
    "AND discovered_at IS NOT NULL AND state <> 'disconnected'"
)


#: The steps, in the order of the card (spec §4, with D153's order in §12.3).
REGISTRY: tuple[Step, ...] = (
    Step(
        "invite_team", "admin", "admin:members:invite", None,
        # A member other than this one, invited or active, in the bound org.
        "SELECT count(*) AS n, min(COALESCE(invited_at, joined_at, created_at)) AS done_at "
        f"FROM app_user WHERE organization_id = {_BOUND_ORG} "
        "AND status IN ('invited', 'active') AND lower(email) <> lower(:m)",
    ),
    Step(
        "connect_email", "email", None, "email",
        # The member's own mailbox rows. A shared grant is not a connection.
        "SELECT count(*) AS n, min(created_at) AS done_at "
        f"FROM email_accounts WHERE organization_id = {_BOUND_ORG} "
        "AND lower(user_id) = lower(:m)",
    ),
    Step(
        "first_project", "projects", None, "projects",
        # A project of the org. A personal project has `personal_owner` set.
        "SELECT count(*) AS n, min(created_at) AS done_at "
        f"FROM pm_projects WHERE organization_id = {_BOUND_ORG} "
        "AND personal_owner IS NULL",
    ),
    Step(
        "ask_assistant", "chat", None, "chat",
        _ASKED_SQL,
    ),
    Step(
        "org_profile", "settings", "admin:settings:manage", None,
        # The org's 'branding' row holds a logo (`routes/settings.py`).
        "SELECT count(*) AS n, min(updated_at) AS done_at "
        f"FROM org_settings WHERE organization_id = {_BOUND_ORG} "
        "AND key = 'branding' AND jsonb_typeof(value->'logo') = 'object'",
    ),
    Step(
        "phone_push", "settings", None, None,
        "SELECT count(*) AS n, min(created_at) AS done_at "
        f"FROM push_subscriptions WHERE organization_id = {_BOUND_ORG} "
        "AND lower(member_email) = lower(:m)",
        offered=_phone_push_offered,
    ),
    Step(
        "know_me", "chat", None, "chat",
        "SELECT count(*) AS n, min(stamp) AS done_at FROM ("
        "SELECT NULLIF(assistant_profile->'interview'->>'started_at', '') AS stamp "
        f"{_MY_SETTINGS}) s WHERE stamp IS NOT NULL",
        offered=_know_me_offered,
    ),
    Step(
        "connect_surfaces", "settings", None, None,
        # One surface beside mail that this member connected (OB-15a): a
        # calendar or a Drive of their own, or the CRM of the org. The store holds
        # the statement, because only the store names its table.
        CONNECTED_BY_MEMBER_SQL,
        offered=_connect_surfaces_offered,
    ),
    # ── The company list (SH-12, `personalization.md` §18.15 b) ────────────────
    Step(
        "co.profile", "settings", None, None, None, same_as="org_profile",
        place=COMPANY, area="company", weight=2,
        unlocks="Your name and logo on what you send",
        fix_permission="admin:settings:manage",
        href="/settings/organization?tab=branding",
    ),
    Step(
        "co.members", "admin", None, None, None, same_as="invite_team",
        place=COMPANY, area="company", weight=5,
        unlocks="Work can go to the right person",
        fix_permission="admin:members:invite",
        href="/settings/organization?tab=members",
    ),
    Step(
        "co.reporting_lines", "people", None, None, _REPORTING_LINES_SQL,
        place=COMPANY, area="company", weight=3,
        unlocks="Mira knows who leads whom, so a question goes to the right person",
        fix_permission="admin:members:manage",
        href="/people/chart", href_feature="people",
    ),
    Step(
        "co.member_mailboxes", "email", None, None, _MAILBOXES_SQL,
        place=COMPANY, area="communication", weight=3,
        unlocks="The whole team gets help with mail, not only you",
    ),
    Step(
        "co.crm", "crm", None, None, _CRM_SQL,
        place=COMPANY, area="sales", weight=5,
        unlocks="Your pipeline, and the deals that went quiet",
        fix_permission="admin:access:manage",
        app_rule=("feature:crm", CRM_ACCESS_RULE), href="/crm",
    ),
    Step(
        "co.website_form", "crm", None, None, _FORM_SQL,
        place=COMPANY, area="sales", weight=4,
        unlocks="Each enquiry from your website arrives as a lead",
        fix_permission="admin:access:manage",
        app_rule=("feature:crm", CRM_ACCESS_RULE), href=crm_forms_href(),
    ),
    Step(
        "co.books", "integrations", None, None, None, reader="books",
        place=COMPANY, area="finance", weight=5,
        unlocks="Who owes you money, and for how long",
        fix_permission="integrations:manage",
        app_rule=("feature:integrations",), href="/integrations",
    ),
    Step(
        "co.documents", "knowledge", None, None, _DOCUMENTS_SQL,
        place=COMPANY, area="product_design", weight=3,
        unlocks="Answers from your drawings and documents",
        app_rule=("feature:knowledge",), href="/knowledge/sources",
    ),
)


def rows_of(place: str) -> tuple[Step, ...]:
    """The rows of the registry with that ``place``, in their order."""
    return tuple(s for s in REGISTRY if s.place == place)


#: The skip marks and the snoozes of the member (spec §7.2). ``->`` gives NULL on a value
#: that is not an object, so a stray scalar reads as no mark.
_SKIPPED_SQL = (
    f"SELECT my_day_prefs->'{SETUP_PREFS_KEY}'->'skipped' AS skipped, "
    f"my_day_prefs->'{SETUP_PREFS_KEY}'->'snoozed_until' AS snoozed_until {_MY_SETTINGS}"
)


def _iso(value: Any) -> str | None:
    """An aware ISO time for *value*, or None when it reads as no time.

    A column gives a ``datetime``. A JSON stamp gives text. A stamp that does
    not parse gives None, and the step is still ``done``.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        return datetime.fromisoformat(str(value).strip()).isoformat()
    except ValueError:
        return None


def _skipped_ids(rows: list[Any]) -> set[str]:
    """The step ids that the member skipped, over every spelling row."""
    out: set[str] = set()
    for value in rows:
        if isinstance(value, dict):
            out.update(k for k, v in value.items() if isinstance(k, str) and v)
    return out


def _snoozes(rows: list[Any], now: datetime) -> dict[str, str]:
    """The snoozes that still run, over every spelling row. The latest end of a
    step wins. A value that is no time with an offset is no snooze."""
    ends: dict[str, datetime] = {}
    for value in rows:
        if not isinstance(value, dict):
            continue
        for step, raw in value.items():
            try:
                when = datetime.fromisoformat(str(raw).strip())
            except ValueError:
                continue
            if when.utcoffset() is None or when <= now:
                continue
            ends[step] = max(when, ends.get(step, when))
    return {step: when.isoformat() for step, when in ends.items()}


def visible_steps(
    org: str | None = None,
    member: str = "",
    *,
    permission: Callable[[str], bool] | None = None,
    feature: Callable[[str], bool] | None = None,
) -> list[Step]:
    """The ``start`` steps whose audience holds. A missing check lets the step through.

    A step with an ``offered`` test shows only when *org* is given and the test
    says yes, so a dark step never shows by accident."""
    return [
        s for s in rows_of(START)
        if (s.permission is None or permission is None or permission(s.permission))
        and (s.feature is None or feature is None or feature(s.feature))
        and (s.offered is None
             or (org is not None and s.offered(org, member, feature or (lambda _f: True))))
    ]


async def setup_status(
    org: str,
    member: str,
    *,
    permission: Callable[[str], bool] | None = None,
    feature: Callable[[str], bool] | None = None,
) -> list[dict[str, Any]]:
    """The state of each setup step of *member* in *org*.

    Each item is ``{id, app, status, done_at}``, and an ``open`` item that the
    member snoozed also holds ``snoozed_until``. *org* and *member* come from
    the caller's session (R5). *permission* and *feature* are the session's
    own checks, for example ``user.has_permission`` and ``user.can_use_feature``.
    """
    steps = visible_steps(org, member, permission=permission, feature=feature)
    answers: list[dict[str, Any]] = []
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_SKIPPED_SQL), {"m": member})).all()
        marks = _skipped_ids([r[0] for r in rows])
        snoozes = _snoozes([r[1] for r in rows], datetime.now(UTC))
        for step in steps:
            row = (await db.execute(text(step.done_sql or ""), {"m": member})).first()
            n, done_at = (row[0], row[1]) if row else (0, None)
            if n and int(n) > 0:
                status = DONE
            elif step.id in marks:
                status = SKIPPED
            else:
                status = OPEN
            answer = {
                "id": step.id,
                "app": step.app,
                "status": status,
                "done_at": _iso(done_at) if status == DONE else None,
            }
            if status == OPEN and step.id in snoozes:
                answer["snoozed_until"] = snoozes[step.id]
            answers.append(answer)
    return answers
