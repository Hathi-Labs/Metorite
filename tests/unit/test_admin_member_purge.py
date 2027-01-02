"""Deleting a member permanently — ``DELETE /admin/members/{email}/purge``.

Spec: ``project-docs/specs/colleague_onboarding.md`` §2 Step 5 (WS-24 / N8).

A **second, harder action beside** Remove, not a flag on it. Remove is a soft
off-boarding and its reasoning stands; this one destroys the identity and every
credential, grant and private session keyed to it, and leaves what the person
authored — and the audit trail — alone.

Three things this file has to keep apart, because getting any of them wrong is
silent:

* **the self-guard** (invariant 4, ``_common.assert_not_self_lockout``) — you
  may not purge yourself, whoever else holds `owner`;
* **invariant 1** (``assert_owner_survives``) — the org may not be left
  ownerless, whoever is asking;
* **what is deleted vs what is kept** — an audit trail that disappears with the
  person is not an audit trail, and a purge that silently took a shared room
  with it would be the "purge their content too" option that was rejected.

⚠️ **The first two both answer 409**, and this route calls both. Every refusal
below is discriminated by its detail text *and* by what was and was not
written; a bare ``status_code == 409`` would pass against either.

⚠️ **The third is decided in SQL**, in ``members._PURGE_DELETES`` /
``_PURGE_KEEPS``, and ``_admin_fakes._FakeDB`` can only answer from rows a test
seeded. A behavioural case here proves the route ran the statement it holds; it
cannot prove the statement names the right tables. §4 is the fence: it asserts
against the constants themselves — in particular that no audit table appears on
the delete side at all.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access
from fastapi import HTTPException

from tests.unit._admin_fakes import ORG, _FakeDB, bind_admin_db

ADMIN_PERMISSIONS = [
    "admin:members:read",
    "admin:members:invite",
    "admin:members:manage",
]


def _caller(email: str, *, roles: list[str] | None = None) -> UserContext:
    """A caller who already passed ``admin:members:manage``.

    The routes are invoked directly, so FastAPI's dependencies do not run; the
    permission gate is a separate, already-tested concern
    (`test_org_access_enforcement`) and every case here is about what happens
    after it has been satisfied.
    """
    return UserContext(
        email=email,
        role=UserRole.EXECUTIVE,
        access=build_access(ADMIN_PERMISSIONS, roles=roles or ["owner"]),
    )


OWNER = _caller("owner@fracktal.in")
ADMIN = _caller("admin@fracktal.in", roles=["admin"])

PRIYA = "priya@fracktal.in"
#: A colleague who stays. Priya shared one app with him (WS-PKG PKG-4).
RAVI = "ravi@fracktal.in"
#: Ravi's grant on the app that Priya shared with him. It is his, so it stays.
#: Priya made it, so it is a share (``package_host/sharing.py``, PKG-5b).
RAVI_GRANT = {"app_id": "app-shared", "subject": RAVI, "granted_by": PRIYA}

#: Her connected task workspace. Seeded with a real id because the GTD store
#: is DUAL-SOURCE: `account_id IS NULL` is a LOCAL row she authored, a set
#: `account_id` is a mirror of a provider task that the credential cascades
#: away. A fixture that seeded neither would make the two halves
#: indistinguishable, which is the state in which the counts were wrong.
TASK_ACCOUNT = "ta-1"


@pytest.fixture()
def db(monkeypatch: pytest.MonkeyPatch) -> _FakeDB:
    """An org with one owner, one admin, and one colleague who has a life.

    Priya is seeded with something in every category the purge touches, so a
    step that silently stops running shows up as a count of 0 rather than as
    an absent key.
    """
    from gateway.routes.admin import members

    fake = _FakeDB()
    bind_admin_db(monkeypatch, fake, (members,))

    fake.seed_user("u-owner", "owner@fracktal.in", joined_at="then")
    fake.user_roles["u-owner"] = ["owner"]
    fake.seed_user("u-admin", "admin@fracktal.in", joined_at="then")
    fake.user_roles["u-admin"] = ["admin"]
    fake.seed_user("u-priya", PRIYA, joined_at="then")
    fake.user_roles["u-priya"] = ["member"]

    # ── access grants ──
    fake.seed_rows("user_permission_override", {"user_id": "u-priya"})
    fake.seed_rows("org_group_member", {"user_id": "u-priya"},
                   {"user_id": "u-priya"})
    # TC-2a: an admin named Priya and Ravi for one team chat.
    fake.seed_rows("team_channel_readers", {"user_id": "u-priya"},
                   {"user_id": "u-ravi"})
    # Her own grant on the app of her unshared private install. It is not a
    # share, so the install still goes (WS-PKG PKG-4).
    fake.seed_rows("app_grants",
                   {"app_id": "app-mine", "subject": PRIYA, "granted_by": PRIYA},
                   dict(RAVI_GRANT))
    fake.seed_rows("app_tool_grants", {"user_email": PRIYA})
    # ── credentials ──
    fake.seed_rows("email_accounts", {"user_id": PRIYA})
    fake.seed_rows("wa_accounts", {"user_id": PRIYA})
    fake.seed_rows("task_accounts", {"id": TASK_ACCOUNT, "user_id": PRIYA})
    # ── sessions: two private, one shared room she started ──
    fake.seed_rows(
        "chat_session",
        {"id": "s-1", "user_id": PRIYA, "visibility": "private"},
        {"id": "s-2", "user_id": PRIYA, "visibility": "private"},
        {"id": "s-room", "user_id": PRIYA, "visibility": "org"},
    )
    fake.seed_rows("chat_session_participant", {"subject": PRIYA})
    # ── the knock that let her in ──
    fake.seed_request(PRIYA, status="approved")
    # ── audit, and work she authored ──
    fake.seed_rows("app_audit", *({"user_email": PRIYA} for _ in range(47)))
    fake.seed_rows("audit_event", {"actor": f"user:{PRIYA}"},
                   {"actor": f"user:{PRIYA}"})
    fake.seed_rows("agent_run", {"user_id": PRIYA})
    fake.seed_rows("apps", {"owner_email": PRIYA})
    fake.seed_rows("workflows", {"owner_email": PRIYA})
    # ── her tasks, in the one store. Migration 217 (WS-39 S8) dropped the
    #    retired task store, so the purge names no task table at all (D63).
    fake.seed_rows("pm_tasks", {"id": "t-1", "created_by": PRIYA})
    fake.seed_rows("meeting", {"owner_email": PRIYA})
    # ── her settings row, and with it her assistant profile (WS-63 PZ-9) ──
    fake.seed_rows("user_settings", {"user_id": PRIYA})
    # ── her two private reminders (WS-66 RM-1) ──
    fake.seed_rows("reminders", {"member_email": PRIYA}, {"member_email": PRIYA})
    # ── her three focus sessions (WS-MDC CC-5a) ──
    fake.seed_rows("focus_sessions", *({"member_email": PRIYA} for _ in range(3)))
    # ── her two calendar entries, and her seat on a colleague's event (CE-4) ──
    fake.seed_rows("calendar_entries", {"id": "entry-p1", "owner_email": PRIYA},
                   {"id": "entry-p2", "owner_email": PRIYA})
    # Her seat on a colleague's entry. The ids matter: the purge clause leaves
    # out a seat on her own entry, which the cascade of her entries deletes.
    fake.seed_rows("calendar_entry_attendees",
                   {"member_email": PRIYA, "entry_id": "entry-colleague"})
    # ── her AI Studio skills (WS-STU F1 and J2d): a private one, one with
    #    only a pending ask, and one that the org shares. Only the shared one
    #    stays. ──
    fake.seed_rows("studio_skills", {"owner_email": PRIYA},
                   {"owner_email": PRIYA, "visibility": "private",
                    "share_state": "pending", "share_version": 1},
                   {"owner_email": PRIYA, "visibility": "org", "shared_version": 1})
    # ── her app installs (WS-PKG PKG-4): a private one that nobody else
    #    sees, a private one of the app she shared with Ravi, and two that
    #    she made for the org and for a group. Only the first one goes. ──
    fake.seed_rows(
        "package_install",
        {"app_id": "app-mine", "scope_kind": "private", "scope_subject": PRIYA,
         "installed_by": PRIYA},
        {"app_id": "app-shared", "scope_kind": "private", "scope_subject": PRIYA,
         "installed_by": PRIYA},
        {"app_id": "app-mine", "scope_kind": "org", "scope_subject": "org",
         "installed_by": PRIYA},
        {"app_id": "app-mine", "scope_kind": "group", "scope_subject": "group:ops",
         "installed_by": PRIYA},
    )
    # ── her machine "Not in use" (MCAP-6a), and the one of Ravi ──
    fake.seed_rows("agent_machine_marks", {"member_email": PRIYA}, {"member_email": RAVI})
    fake.seed_rows("agent_machine_outages", {"member_email": PRIYA}, {"member_email": RAVI})
    # ── her Claude cloud place (CLD-3a), and the one of Ravi ──
    fake.seed_rows("agent_cloud_places", {"member_email": PRIYA}, {"member_email": RAVI})
    # ── her one private goal record (WS-WEB WEB-10) ──
    fake.seed_rows("goal_records", {"member_email": PRIYA})
    # ── her saved views of a Studio app (WS-STU AF-10a): two private views and
    #    one shared view. Only the private ones go. ──
    fake.seed_rows("studio_saved_views",
                   {"owner_email": PRIYA, "shared": False},
                   {"owner_email": PRIYA, "shared": False},
                   {"owner_email": PRIYA, "shared": True})
    # ── her CRM saved views (task 1570, D175.5): two private views and one
    #    shared view, and a private view of Ravi. Only her private ones go. ──
    fake.seed_rows("crm_views",
                   {"owner_email": PRIYA, "shared": False},
                   {"owner_email": PRIYA, "shared": False},
                   {"owner_email": PRIYA, "shared": True},
                   {"owner_email": RAVI, "shared": False})
    return fake


def _second_owner(db: _FakeDB) -> None:
    """The state §2 Step 2 exists to produce — and the one that opens the hole.

    With this row present ``assert_owner_survives`` passes for every case that
    seeds it, so any refusal that still happens can only be the self-guard.
    """
    db.seed_user("u-owner2", "second@fracktal.in", joined_at="then")
    db.user_roles["u-owner2"] = ["owner"]


def _nothing_was_written(db: _FakeDB) -> None:
    """No commit, no cache invalidation, no audit entry.

    A guard that refuses *after* something landed, or that records the act it
    declined, is only half a refusal — and for a purge the "something" is
    unrecoverable.
    """
    assert db.committed == 0
    assert db.invalidated == []
    assert db.audit == []


# ════════════════════════════════════════════════════════════════════════════
# 1. The guards — both answer 409, so every case discriminates
# ════════════════════════════════════════════════════════════════════════════

async def test_purging_yourself_is_refused_when_another_owner_survives(
    db: _FakeDB,
) -> None:
    """Two owners, so invariant 1 is satisfied and has nothing to say.

    The refusal that remains can only be the self-guard, and it is checked by
    its wording. A version of this test seeded with one owner would stay green
    with the self-guard deleted — `assert_owner_survives` would answer instead
    — and would prove nothing.

    ⚠️ Mutation-checked: removing the ``assert_not_self_lockout`` call from
    ``purge_member`` makes this fail — the purge goes through and the owner's
    row is gone from ``app_user``.
    """
    from gateway.routes.admin.members import purge_member

    _second_owner(db)

    with pytest.raises(HTTPException) as exc:
        await purge_member("owner@fracktal.in", admin=OWNER)

    assert exc.value.status_code == 409
    detail = str(exc.value.detail)
    assert "cannot permanently delete yourself" in detail
    assert "no owner" not in detail, (
        "this is invariant 1 firing, not the self-guard — the two-owner world "
        "was supposed to make invariant 1 silent here"
    )
    assert "u-owner" in db.users, "the caller's own member record was deleted"
    assert db.user_roles["u-owner"] == ["owner"]
    _nothing_was_written(db)


async def test_that_same_world_still_lets_the_other_owner_be_purged(
    db: _FakeDB,
) -> None:
    """The control: identical world, identical route, only the identity differs.

    Without it, a guard that simply refused every purge would look correct.
    """
    from gateway.routes.admin.members import purge_member

    _second_owner(db)

    out = await purge_member("second@fracktal.in", admin=OWNER)

    assert out.status == "purged"
    assert "u-owner2" not in db.users
    assert db.committed == 1


async def test_purging_the_last_owner_is_refused_by_invariant_1(
    db: _FakeDB,
) -> None:
    """An *admin* purging the org's only owner is not a self-lockout — it is
    the permanently ownerless org invariant 1 exists to prevent.

    Unlike a soft removal this cannot be undone by re-inviting: there would be
    no owner left to do the inviting and no row to promote back.
    """
    from gateway.routes.admin.members import purge_member

    with pytest.raises(HTTPException) as exc:
        await purge_member("owner@fracktal.in", admin=ADMIN)

    assert exc.value.status_code == 409
    detail = str(exc.value.detail)
    assert "no owner" in detail
    assert "yourself" not in detail, (
        "the self-guard answered for a caller who is not the target"
    )
    assert "u-owner" in db.users
    _nothing_was_written(db)


async def test_the_last_owner_purging_themselves_hears_the_self_refusal(
    db: _FakeDB,
) -> None:
    """One owner, so BOTH guards would refuse. The self-guard must answer.

    It runs first deliberately: "you cannot delete yourself" is the actionable
    half, where "assign another owner first" invites the caller to do exactly
    that and then hit the real wall.
    """
    from gateway.routes.admin.members import purge_member

    with pytest.raises(HTTPException) as exc:
        await purge_member("owner@fracktal.in", admin=OWNER)

    assert "cannot permanently delete yourself" in str(exc.value.detail)
    assert "no owner" not in str(exc.value.detail)
    _nothing_was_written(db)


@pytest.mark.parametrize(
    ("row_email", "caller_email"),
    [
        ("owner@fracktal.in", "Owner@Fracktal.IN"),   # IdP re-cased the UPN
        ("Owner@Fracktal.IN", "owner@fracktal.in"),   # …or the row is the odd one
        ("Owner@Fracktal.IN", "OWNER@FRACKTAL.IN"),   # neither matches literally
        ("owner@fracktal.in", " owner@fracktal.in "),  # header whitespace
    ],
)
async def test_a_change_of_upn_casing_does_not_switch_the_guard_off(
    db: _FakeDB, row_email: str, caller_email: str,
) -> None:
    """The most destructive door must not be one directory quirk from absent.

    Two owners again, so only the self-guard can be answering.
    """
    from gateway.routes.admin.members import purge_member

    _second_owner(db)
    db.users["u-owner"]["email"] = row_email

    with pytest.raises(HTTPException) as exc:
        await purge_member(row_email, admin=_caller(caller_email))

    assert "cannot permanently delete yourself" in str(exc.value.detail)
    assert "u-owner" in db.users


async def test_purging_somebody_who_is_not_a_member_is_a_404(
    db: _FakeDB,
) -> None:
    """No row, nothing to purge — and no half-run statement either."""
    from gateway.routes.admin.members import purge_member

    with pytest.raises(HTTPException) as exc:
        await purge_member("stranger@fracktal.in", admin=OWNER)

    assert exc.value.status_code == 404
    _nothing_was_written(db)


# ════════════════════════════════════════════════════════════════════════════
# 2. What is deleted
# ════════════════════════════════════════════════════════════════════════════

async def test_the_identity_and_every_grant_and_credential_are_gone(
    db: _FakeDB,
) -> None:
    """The whole point: after a purge, nothing that could let the platform act
    as this person — or let this person in — is left in the database."""
    from gateway.routes.admin.members import purge_member

    await purge_member(PRIYA, admin=OWNER)

    # the identity
    assert "u-priya" not in db.users
    assert db.user_by_email(PRIYA) is None
    # access grants
    assert "u-priya" not in db.user_roles
    assert db.rows["user_permission_override"] == []
    assert db.rows["org_group_member"] == []
    # TC-2a: she reads no team chat any more, and Ravi still reads his.
    assert db.rows["team_channel_readers"] == [{"user_id": "u-ravi"}]
    # The imports of the team chats name her no more.
    assert [who for _s, who in db.importer_clears] == [PRIYA]
    # Her grants are gone. Ravi's grant on the app she shared is his own.
    assert db.rows["app_grants"] == [RAVI_GRANT]
    assert db.rows["chat_session_participant"] == []
    # a standing "always allow this app to act for me"
    assert db.rows["app_tool_grants"] == []
    # credentials — the live OAuth/API tokens
    assert db.rows["email_accounts"] == []
    assert db.rows["wa_accounts"] == []
    assert db.rows["task_accounts"] == []
    # the knock: they are a stranger again, so a future sign-in is visible in
    # the Requests tab instead of bumping a decided row nobody renders
    assert db.requests == {}


async def test_their_private_sessions_go_but_a_shared_room_does_not(
    db: _FakeDB,
) -> None:
    """The line the rejected "purge their content too" option would cross.

    A `people`/`org` room has OTHER participants and cascades `chat_message`,
    so deleting one person's account would silently take a shared transcript
    with it. Their participant row goes; the room stays.

    ⚠️ Mutation-checked: dropping ``AND visibility = 'private'`` from the
    delete clause makes this fail on the surviving room.
    """
    from gateway.routes.admin.members import purge_member

    out = await purge_member(PRIYA, admin=OWNER)

    surviving = [r["id"] for r in db.rows["chat_session"]]
    assert surviving == ["s-room"], (
        "a shared room was destroyed along with the private sessions"
    )
    assert out.deleted["private_chat_sessions"] == 2
    assert out.kept["shared_rooms"] == 1


async def test_the_address_is_matched_case_insensitively_when_deleting(
    db: _FakeDB,
) -> None:
    """The rows are keyed by an address the IdP may have cased differently
    from the one on the roster row.

    ⚠️ Mutation-checked: removing ``lower(...)`` from the clauses makes this
    fail — the credentials survive the purge, which is the one outcome that
    must never happen quietly.
    """
    from gateway.routes.admin.members import purge_member

    db.rows["email_accounts"] = [{"user_id": "Priya@Fracktal.IN"}]
    db.users["u-priya"]["email"] = "PRIYA@FRACKTAL.IN"

    out = await purge_member("priya@fracktal.in", admin=OWNER)

    assert out.deleted["email_accounts"] == 1
    assert db.rows["email_accounts"] == []


# ════════════════════════════════════════════════════════════════════════════
# 3. What is kept — and the report
# ════════════════════════════════════════════════════════════════════════════

async def test_the_audit_trail_survives_the_person(db: _FakeDB) -> None:
    """An audit trail that disappears when you delete the person is not an
    audit trail.

    ⚠️ Mutation-checked: moving `app_audit` from ``_PURGE_KEEPS`` to
    ``_PURGE_DELETES`` makes this fail on both halves — the rows are gone AND
    the response stops claiming they were kept.
    """
    from gateway.routes.admin.members import purge_member

    out = await purge_member(PRIYA, admin=OWNER)

    assert len(db.rows["app_audit"]) == 47
    assert len(db.rows["audit_event"]) == 2
    assert out.kept["audit_entries"] == 47
    assert out.kept["audit_events"] == 2
    assert "audit_entries" not in out.deleted
    assert "audit_events" not in out.deleted


async def test_what_they_authored_is_left_readable(db: _FakeDB) -> None:
    """"Purge the person, keep their work." Their apps, workflows, tasks,
    meetings and run traces are content, not access."""
    from gateway.routes.admin.members import purge_member

    out = await purge_member(PRIYA, admin=OWNER)

    for table, count in (("apps", 1), ("workflows", 1), ("pm_tasks", 1),
                         ("meeting", 1), ("agent_run", 1)):
        assert len(db.rows[table]) == count, f"{table} was purged"
    assert out.kept["apps"] == 1
    assert out.kept["workflows"] == 1
    assert out.kept["meetings"] == 1
    assert out.kept["agent_runs"] == 1


def test_the_purge_names_no_task_table_and_deletes_no_pm_row() -> None:
    """D63: a departed member's tasks are SEALED, never deleted.

    The purge took the SYNCED half of the retired task store with the task
    account, and kept the LOCAL half. Migration 217 (WS-39 S8 PR 2) dropped
    that store, so the purge must name no `gtd_` table on either side. It must
    also delete no `pm_` row, because the one store is the member's work.
    """
    from gateway.routes.admin.members import (
        _CREDENTIAL_CASCADES,
        _PURGE_DELETES,
        _PURGE_KEEPS,
    )

    tables = {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)}
    assert not {t for t in tables if t.startswith("gtd_")}, sorted(tables)
    assert not {r.table for r in _PURGE_DELETES if r.table.startswith("pm_")}
    assert _CREDENTIAL_CASCADES["task_accounts"] == ()


async def test_the_response_says_what_happened_table_by_table(
    db: _FakeDB,
) -> None:
    """A purge that answers ``{"status": "ok"}`` is unauditable.

    The counts are taken BEFORE anything is deleted; a route that counted
    afterwards would report zeros for everything it had just destroyed, and
    this asserts the real numbers rather than the keys being present.
    """
    from gateway.routes.admin.members import (
        _PURGE_DELETES,
        _PURGE_KEEPS,
        purge_member,
    )

    out = await purge_member(PRIYA, admin=OWNER)

    assert out.status == "purged"
    assert out.email == PRIYA
    # Every step reports, so a step that stopped running is a 0 rather than a
    # missing key nobody notices.
    # PJM-6: the grants on company projects end through ``authority.end_person_roles``.
    assert set(out.deleted) == {r.key for r in _PURGE_DELETES} | {
        "project_grants", *ACCESS_BY_ADDRESS}
    assert set(out.kept) == {r.key for r in _PURGE_KEEPS}
    assert out.deleted == {
        "role_grants": 1,
        "permission_overrides": 1,
        "group_memberships": 2,
        # TC-2a: her one named read of a team chat. The chat stays.
        "team_chat_readers": 1,
        # FO-77: the fake holds no matched phone of the member.
        "team_chat_matches": 0,
        # SGN-7: the fake holds no waiting row of the member.
        "seat_waiting": 0,
        # USG-2: the fake holds no usage row of the member.
        "usage_minutes": 0,
        "usage_days": 0,
        "usage_push_marks": 0,
        "usage_push_members": 0,
        "room_participations": 1,
        "app_grants": 1,
        "app_tool_grants": 1,
        # H-375: the fake holds no scheduled send of the member.
        "scheduled_sends": 0,
        "mailbox_grants": 0,
        "mailbox_member_prefs": 0,
        "project_grants": 0,
        "email_accounts": 1,
        "whatsapp_accounts": 1,
        "task_accounts": 1,
        # WS-CO CO-11: the fake holds no chat pin of the member.
        "chat_member_rows": 0,
        # WS-CO CO-17: the fake holds no approved-card row of the member.
        "chat_card_rows": 0,
        # WS-CO CO-4: the fake holds no shadow row of the member.
        "chat_join_rows": 0,
        # Task 7246: the fake holds no WhatsApp link and no nudge of the member.
        "whatsapp_cards": 0,
        "whatsapp_messages": 0,
        "whatsapp_links": 0,
        "nudges": 0,
        "nudge_signals": 0,
        "nudge_requests": 0,
        # Task 7546: the fake holds no access by address and no star.
        **dict.fromkeys(ACCESS_BY_ADDRESS, 0),
        "artifact_stars": 0,
        # WS-TOF TOF-2b: the fake holds no tool failure row of the member.
        "failure_event_rows": 0,
        # SBX-2: the fake holds no run capability of the member.
        "sandbox_capabilities": 0,
        # SBX-1a: the fake holds no tool gap of the member.
        "tool_gaps": 0,
        # SBX-4b1: the fake holds no tool run row of the member.
        "user_tool_runs": 0,
        "private_chat_sessions": 2,
        "sign_in_requests": 1,
        # WS-53 CRM-Q33: the fake holds no CRM rule of the member.
        "crm_member_rules": 0,
        # WS-CRM CRM-M1: the fake holds no private Change history row.
        "crm_private_changes": 0,
        # Task 1570 (D175.5): her two private CRM saved views. Her shared
        # view and the view of Ravi stay.
        "crm_private_views": 2,
        # WS-61 KB-2f: the fake holds no star of the member.
        "knowledge_favorites": 0,
        # WS-66 RM-1: her two private reminders. The ledger goes by cascade.
        "reminders": 2,
        # WS-MDC CC-5a: her three focus sessions. The task stays.
        "focus_sessions": 3,
        # SW-77a: the fake holds no machine health report of the member.
        "box_health": 0,
        # CLD-3a: her one Claude cloud place. The place of Ravi stays.
        "machine_marks": 1,
        "machine_outages": 1,
        "cloud_places": 1,
        # WS-BRIEF BR-4: the fake holds no brief of the member.
        "brief_runs": 0,
        # WS-TOF TOF-3a (F12a): the fake holds no skill run of the member.
        "studio_skill_runs": 0,
        # WS-STU F1 and J2d: her private skill and the skill with only a
        # pending ask. The versions go by cascade.
        "studio_skills": 2,
        # WS-STU AF-10a: her two private saved views.
        "studio_private_views": 2,
        # WS-STU C23c: the fake holds no favourite code of the member.
        "studio_code_favourites": 0,
        # WS-PKG PKG-4: her one private install that nobody else sees. The
        # claims go by cascade.
        "private_app_installs": 1,
        # WS-WEB WEB-10: her one private goal record.
        "goal_records": 1,
        # WS-63 PZ-9: her settings row of this org, with the profile.
        "member_settings": 1,
        # WS-66 PN-1: the fake holds no push device of the member.
        "push_devices": 0,
        # WS-CAL CE-4: her two entries (their attendee rows go by cascade),
        # and her seat on the event of a colleague.
        "calendar_entries": 2,
        "calendar_attendances": 1,
        # WS-STU I8b-1a: the fake holds no ask of the member.
        "connection_asks": 0,
        # WS-CO CO-2a: the fake holds no private topic of the member.
        "chat_topics": 0,
        # Task 3435: the fake holds no chat card that asked the member.
        "chat_pending_asks": 0,
        # WS-PZ MM-1: the fake holds no act of the member.
        "member_actions": 0,
        "member_record": 1,
    }
    assert out.kept == {
        "audit_entries": 47,
        "audit_events": 2,
        "agent_runs": 1,
        "shared_rooms": 1,
        "apps": 1,
        "workflows": 1,
        "meetings": 1,
        # WS-61 KB-5a: the fake holds no proposal of the member. It stays.
        "knowledge_proposals": 0,
        # WS-55 SW-10a: the fake holds no strand of her agent runs. They stay.
        "agent_run_strands": 0,
        # FORGE-3: the fake holds no start order of hers. They stay.
        "agent_run_starts": 0,
        # Task 7546: nor a run that an assignment of the member started.
        "agent_dispatch_runs": 0,
        # FORGE-W8: the fake holds no seen mark of hers. They stay.
        "agent_run_seen": 0,
        # WS-39 SP-1: the fake holds no cycle capacity row of hers. It stays.
        "cycle_capacity": 0,
        # WS-PKG PKG-4: the org install and the group install she made.
        "shared_app_installs": 2,
        # WS-PKG PKG-4: her private install of the app she shared with Ravi.
        "shared_private_app_installs": 1,
        # WS-STU AF-10a: her one shared saved view stays with her address (D63).
        "studio_shared_views": 1,
        # WS-STU J2d: her one skill that the org shares stays with the org.
        "studio_shared_skills": 1,
        # CRX 9c: the fake holds no target of hers. A target stays with the plan.
        "crm_member_targets": 0,
        # WS-39 LOG-3: the fake holds no logged change of hers. The log stays.
        "project_changes": 0,
    }


async def test_purging_somebody_with_nothing_reports_zeros_not_silence(
    db: _FakeDB,
) -> None:
    """The member record is the one count that is always 1. Everything else
    may legitimately be 0, and the admin should be able to see the difference
    between "nothing to delete" and "the step did not run"."""
    from gateway.routes.admin.members import purge_member

    db.rows.clear()
    db.requests.clear()

    out = await purge_member(PRIYA, admin=OWNER)

    assert out.deleted["member_record"] == 1
    assert out.deleted["email_accounts"] == 0
    assert out.deleted["private_chat_sessions"] == 0
    assert out.kept["audit_entries"] == 0


# ════════════════════════════════════════════════════════════════════════════
# 4. The fence — asserted against the constants, not against the fake
#
# `_FakeDB` answers from rows a test seeded, so §2 and §3 prove the route ran
# the statements it holds and bound them correctly. They cannot prove those
# statements name the right tables, and a mirror can only agree with itself.
# Everything decided *in* the SQL is pinned here.
# ════════════════════════════════════════════════════════════════════════════

def test_no_audit_table_appears_on_the_delete_side_at_all() -> None:
    """The invariant behind "audit history must be kept", stated over the
    whole delete list rather than over the two tables a test remembered.

    A behavioural case only sees the tables it seeded; this sees every table
    the purge will ever touch, so an audit table added to `_PURGE_DELETES`
    later — or a new audit table added to the schema and wired to the wrong
    list — fails here.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    #: Every table in the schema whose purpose is to record what happened.
    AUDIT_TABLES = {"app_audit", "audit_event", "agent_run",
                    "agent_file_history", "pending_actions", "pending_commit"}

    deleted_tables = {r.table for r in _PURGE_DELETES}
    assert not (deleted_tables & AUDIT_TABLES), (
        f"the purge deletes audit history: "
        f"{sorted(deleted_tables & AUDIT_TABLES)}"
    )
    # STU-MCP S3a: the backup of the data of an app belongs to the org (D63).
    assert not any(t.startswith(("studio_data_backup", "studio_backup_", "studio_migration_")) for t in deleted_tables)
    kept_tables = {r.table for r in _PURGE_KEEPS}
    assert {"app_audit", "audit_event"} <= kept_tables, (
        "the two audit tables are not even reported as kept, so an admin "
        "cannot tell they survived"
    )
    # And no table is on both sides except the two that are legitimately
    # split, by a column the schema forces on us, each asserted below.
    # `chat_session` splits on `visibility`, and `package_install` (WS-PKG
    # PKG-4) on `scope_kind` and on a grant to another person, and
    # `studio_saved_views` (WS-STU AF-10a) on `shared`, and `studio_skills`
    # (WS-STU J2d) on the share term of the store. (The retired task store was
    # split too, until migration 217 dropped it.)
    split = {"chat_session", "package_install", "studio_saved_views", "studio_skills"}
    assert not (deleted_tables & kept_tables) - split, (
        "a table is both deleted and kept; only chat_session (by visibility), "
        "package_install (by scope_kind and grants), studio_saved_views "
        "(by shared) and studio_skills (by the share term) are legitimately split"
    )


def test_the_counts_and_the_deletes_are_the_same_predicate() -> None:
    """Why the numbers in the response can be trusted.

    Both statements are derived from one ``where`` clause, so the count and
    the delete cannot describe different sets. Written as two hand-maintained
    strings they could — and the drift would be invisible, because the count
    is the only evidence the admin ever sees.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    for rows in (*_PURGE_DELETES, *_PURGE_KEEPS):
        assert rows.count_sql == (
            f"SELECT count(*) FROM {rows.table} WHERE {rows.where}"
        )
        assert rows.delete_sql == f"DELETE FROM {rows.table} WHERE {rows.where}"
        assert rows.count_sql.endswith(rows.where)
        assert rows.delete_sql.endswith(rows.where)


def test_every_clause_is_scoped_to_one_person() -> None:
    """A purge clause that binds no person-parameter would empty a table.

    Each `where` must name at least one of the three bindings, and each must
    compare an address case-insensitively — an address clause without
    ``lower()`` is the mutation that leaves credentials behind (or, on the
    delete side of a differently-cased row, leaves them behind silently).
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    for rows in (*_PURGE_DELETES, *_PURGE_KEEPS):
        bound = [p for p in (":uid", ":email", ":actor") if p in rows.where]
        assert bound, f"{rows.table}: clause {rows.where!r} is unscoped"
        for param in (":email", ":actor"):
            if param in rows.where:
                assert re.search(rf"lower\(\w+\) = {param}", rows.where), (
                    f"{rows.table}: {param} is compared without lower(), so a "
                    "differently-cased address slips through"
                )


def test_the_member_record_is_deleted_last() -> None:
    """Order is the readable form of the dependency graph.

    Not load-bearing for correctness — the FKs cascade and it is one
    transaction — but a list that deletes `app_user` in the middle reads as
    though the rows after it were an afterthought, which is how one gets
    forgotten.
    """
    from gateway.routes.admin.members import _PURGE_DELETES

    assert _PURGE_DELETES[-1].table == "app_user"
    assert _PURGE_DELETES[-1].key == "member_record"
    assert [r.table for r in _PURGE_DELETES].count("app_user") == 1


def test_the_task_accounts_of_this_org_go_and_no_other() -> None:
    """Task 3916. The real rows: ``test_task_routes_per_org_r8.py``."""
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "task_accounts"]
    assert rows.where == f"lower(user_id) = :email AND organization_id = {_BOUND_ORG}"


def test_the_settings_row_of_this_org_goes_and_no_other() -> None:
    """WS-63 PZ-9 (``personalization.md`` §7 point 6): the purge deletes the
    member's ``user_settings`` row, and so the assistant profile.

    A member has one row for each organization (migration 239), so the
    clause must name the bound org. Without it, the purge of a member in
    one org deletes the rows of the same address in every org that RLS
    lets the session see, and an owner role sees all of them.

    ⚠️ Mutation-checked: dropping the org predicate fails here, and
    ``test_assistant_profile_offboarding_r8.py`` P1 fails on the real
    database. Dropping the entry fails the count dict above.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "user_settings"]
    assert rows.key == "member_settings"
    assert rows.where == f"lower(user_id) = :email AND organization_id = {_BOUND_ORG}"
    # Before the member record, as every other row of the member.
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("member_settings") < keys.index("member_record")


def test_the_push_devices_of_this_org_go_and_no_other() -> None:
    """WS-66 PN-1: a purged member leaves no web push device behind. A device
    row would keep a push going to the leaver's browser.

    One browser endpoint can sit in two orgs (one account each), so the
    clause names the bound org, as the settings row does.
    ``test_push_subscriptions.py`` runs this clause on a real Postgres (R8).
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "push_subscriptions"]
    assert rows.key == "push_devices"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("push_devices") < keys.index("member_record")


def test_the_reminders_of_this_org_go_and_their_ledger_by_cascade() -> None:
    """WS-66 RM-1 (D114): the purge deletes the member's private reminders.

    Only the owner reads a reminder, so a reminder that a purge left behind
    could never be closed. The clause names the member and the bound org,
    because the same address may hold reminders in another org.
    ``reminder_events`` is not a row of the list: its foreign key cascades
    from ``reminders``, and the schema must keep it so.

    ⚠️ Mutation-checked: dropping the org predicate fails here, and
    ``test_reminders_r8.py`` fails on the real database. Dropping the entry
    fails the count dict above.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "reminders"]
    assert rows.key == "reminders"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("reminders") < keys.index("member_record")
    assert "reminder_events" in cascade_closure("reminders")
    assert "reminder_events" not in {r.table for r in _PURGE_DELETES}


def test_the_focus_sessions_of_this_org_go() -> None:
    """WS-MDC CC-5a (D-MD-5): the purge deletes the member's focus sessions.

    Only the member reads their own minutes. The clause names the member and
    the bound org, because the same address may hold sessions in another org.
    The task of a session stays: a purge deletes no `pm_tasks` row (D63).
    ``test_focus_session_rls_r8.py`` runs this clause on a real Postgres.
    Mutation: drop the entry, and the count dict above and
    ``test_every_table_with_a_person_column_is_on_a_list`` fail.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "focus_sessions"]
    assert rows.key == "focus_sessions"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("focus_sessions") < keys.index("member_record")


def test_the_briefs_of_this_org_go_and_their_claims_by_cascade() -> None:
    """WS-BRIEF BR-4: the purge deletes the member's briefs and close-outs.

    A brief is the member's own text, and only the member reads it, so a
    purge leaves none behind. The clause names the member and the bound org,
    because the same address may hold briefs in another org.
    ``brief_claims`` is not a row of the list: its foreign key cascades from
    ``brief_runs``, and the schema must keep it so.

    ⚠️ Mutation-checked: dropping the org predicate fails here, and
    ``test_brief_store_r8.py`` fails on the real database. Dropping the entry
    fails the count dict above.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "brief_runs"]
    assert rows.key == "brief_runs"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("brief_runs") < keys.index("member_record")
    assert "brief_claims" in cascade_closure("brief_runs")
    assert "brief_claims" not in {r.table for r in _PURGE_DELETES}


def test_the_calendar_entries_of_this_org_go_before_any_connection() -> None:
    """WS-CAL CE-4 (D138): the purge deletes the member's calendar entries
    and their seats on the events of colleagues.

    Only the owner changes an entry, so an entry that a purge left behind
    could never be deleted. Both clauses name the bound org, because the same
    address may hold entries in another org. The attendee rows of the
    member's own entries go by the cascade of migration 331, so the seat
    clause leaves them out, and no row is counted twice.

    ⚠️ ``calendar_entries.connection_id`` has NO cascade (migration 331). A
    connection delete fails while an entry names it. So the delete loop of
    ``_PURGE_DELETES`` must run before ``purge_knowledge_member``, the one
    connection delete of the purge, and the registry must not cascade to the
    entries.

    ⚠️ Mutation-checked: dropping the org predicate fails here, and
    ``test_calendar_entries_r8.py`` fails on the real database. Dropping an
    entry fails the count dict above.
    """
    import inspect

    from gateway.routes.admin import members
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [entries] = [r for r in _PURGE_DELETES if r.table == "calendar_entries"]
    assert entries.key == "calendar_entries"
    assert entries.where == (
        f"lower(owner_email) = :email AND organization_id = {_BOUND_ORG}")
    [seats] = [r for r in _PURGE_DELETES if r.table == "calendar_entry_attendees"]
    assert seats.key == "calendar_attendances"
    assert seats.where.startswith(
        f"lower(member_email) = :email AND organization_id = {_BOUND_ORG} ")
    assert "NOT EXISTS" in seats.where and "lower(e.owner_email) = :email" in seats.where
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("calendar_entries") < keys.index("member_record")
    assert keys.index("calendar_attendances") < keys.index("member_record")
    assert "calendar_entry_attendees" in cascade_closure("calendar_entries")
    assert "calendar_entries" not in cascade_closure("integration_" + "connections")
    body = inspect.getsource(members.purge_member_rows)
    deletes = body.index("text(rows.delete_sql)")
    assert deletes < body.index("purge_knowledge_member(")


def test_the_skills_of_this_org_go_and_their_versions_by_cascade() -> None:
    """WS-STU F1 and J2d: the purge deletes the member's AI Studio skills
    that the org does not share, and keeps the ones that it shares.

    Only the owner reads a skill that the org does not share, so a purge
    leaves none behind. A skill that the org shares stays with the org (the
    orchestrator's decision of 2026-11-19, ``ai_studio_rows/J2d.md``). The
    two clauses split on the one share term of the store, so no skill is on
    both sides or on none. Each names the owner and the bound org, because
    the same address may hold skills in another org.
    ``studio_skill_versions`` is not a row of the list: its foreign key
    cascades from ``studio_skills``, and the schema must keep it so.

    ⚠️ Mutation-checked: dropping the entry fails here and in the count dict
    above. Dropping the ``NOT`` fails here, in the count dict, and in
    ``test_studio_skill_share_chat_r8.py`` on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG
    from gateway.studio.skills_store import SHARED_WITH_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "studio_skills"]
    [kept] = [r for r in _PURGE_KEEPS if r.table == "studio_skills"]
    tail = f"lower(owner_email) = :email AND organization_id = {_BOUND_ORG}"
    assert SHARED_WITH_ORG == "(visibility = 'org' AND shared_version IS NOT NULL)"
    assert (rows.key, rows.where) == ("studio_skills", f"NOT {SHARED_WITH_ORG} AND {tail}")
    assert (kept.key, kept.where) == ("studio_shared_skills", f"{SHARED_WITH_ORG} AND {tail}")
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("studio_skills") < keys.index("member_record")
    assert "studio_skill_versions" in cascade_closure("studio_skills")
    assert "studio_skill_versions" not in {r.table for r in _PURGE_DELETES}


def test_the_skill_runs_of_this_org_go_before_her_skills() -> None:
    """WS-TOF TOF-3a (F12a, ``ai_studio_rows/F12.md``): the purge deletes the
    runs of a skill that the member made in this org, on ``created_by``.

    A run row is the member's own record of a turn, a test or a repair. The
    clause names the member and the bound org, because the same address may
    hold runs in another org. The entry runs before ``studio_skills``, whose
    cascade takes the runs of a deleted skill, so the count holds each row.

    Mutation: drop the entry, and this and the count dict above fail. Drop
    the org predicate, and this fails, and so does
    ``test_studio_skill_runs_r8.py`` as the superuser.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "studio_skill_runs"]
    assert rows.key == "studio_skill_runs"
    assert rows.where == f"lower(created_by) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("studio_skill_runs") < keys.index("studio_skills")
    assert keys.index("studio_skill_runs") < keys.index("member_record")
    assert "studio_skill_runs" in cascade_closure("studio_skills")


def test_the_private_saved_views_go_and_the_shared_ones_stay() -> None:
    """WS-STU AF-10a: only the owner reads a private saved view, so a purge
    deletes it. A shared view is read by each member of the app, so it stays
    with the address (D63). The two clauses split the member's views of this
    org on ``shared`` alone, so no view is on both sides or on none.

    ⚠️ Mutation-checked: dropping ``NOT`` from the delete clause fails here
    and in the count dict above, and ``test_studio_saved_views_r8.py`` fails
    on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    [gone] = [r for r in _PURGE_DELETES if r.table == "studio_saved_views"]
    [kept] = [r for r in _PURGE_KEEPS if r.table == "studio_saved_views"]
    tail = f"lower(owner_email) = :email AND organization_id = {_BOUND_ORG}"
    assert (gone.key, gone.where) == ("studio_private_views", f"NOT shared AND {tail}")
    assert (kept.key, kept.where) == ("studio_shared_views", f"shared AND {tail}")
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("studio_private_views") < keys.index("member_record")


_STUDIO_OBJECT_TABLES = frozenset({
    "studio_objects", "studio_object_fields", "studio_records", "studio_record_hot",
    "studio_record_changes", "studio_record_vectors"})


def test_the_records_of_studio_objects_stay() -> None:
    """WS-STU C1: a Studio record is company data, as a `pm_tasks` row is (D63).

    The purge deletes no row of the four object tables, by a clause or by a
    cascade. An email in a person field of a record stays too. The change
    history of C4a-1 (`studio_record_changes`) stays the same way. Its
    `actor` is an address, as `studio_records.updated_by` and
    `app_audit.user_email` are, and no code changes a history row. The package,
    an `apps` row, stays on the KEEP side, because its foreign key cascades
    to the objects and their records. A change to this rule is a decision,
    so it must change this test on purpose.

    ⚠️ Mutation-checked: a `_PersonRows` entry for `studio_records` fails here.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    from tests.unit._schema_cascade import cascade_closure

    named = {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)}
    assert not named & _STUDIO_OBJECT_TABLES, sorted(named & _STUDIO_OBJECT_TABLES)
    assert not _blast_radius() & _STUDIO_OBJECT_TABLES
    assert "apps" in {r.table for r in _PURGE_KEEPS}
    assert "apps" not in {r.table for r in _PURGE_DELETES}
    assert cascade_closure("apps") >= _STUDIO_OBJECT_TABLES


def test_the_gauge_of_studio_records_stays() -> None:
    """WS-STU C10a: ``studio_org_usage`` counts the records of the org. The
    records stay at a member purge, so the gauge stays too. It holds no
    address, and its one foreign key names ``organization``.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    named = {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)}
    assert "studio_org_usage" not in named
    assert "studio_org_usage" not in _blast_radius()


def test_the_goals_of_this_org_go_and_no_other() -> None:
    """WS-WEB WEB-10: the purge deletes the member's goal records.

    A goal is private to its member, and only the member reads it, so a
    purge leaves none behind. The clause names the member and the bound org,
    because the same address may hold goals in another org. No table hangs
    off ``goal_records``, so its cascade is empty.

    ⚠️ Mutation-checked: dropping the entry fails here and in the count dict
    above, and ``test_goal_record_r8.py`` fails on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "goal_records"]
    assert rows.key == "goal_records"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("goal_records") < keys.index("member_record")
    assert cascade_closure("goal_records") == set()


def test_the_connection_asks_of_this_org_go_and_no_other() -> None:
    """WS-STU I8b-1a (``ai_studio.md`` §8.2): the purge deletes the member's
    asks of an admin for a connection. The clause names the kind, the member
    and the bound org, so a ``broken`` row and the asks of the same address in
    another org stay. No table hangs off ``integration_attention``."""
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "integration_attention"]
    assert rows.key == "connection_asks"
    assert rows.where == (
        f"kind = 'ask' AND lower(member_email) = :email AND organization_id = {_BOUND_ORG}")
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("connection_asks") < keys.index("member_record")
    assert cascade_closure("integration_attention") == set()


def test_the_private_topics_of_this_org_go_and_the_company_topics_stay() -> None:
    """WS-CO CO-2a (``chat_organization.md`` §6, D163.2): the purge deletes the
    member's private topics. The clause names the scope, the member and the
    bound org. So a company topic, which names no owner, and the topics of the
    same address in another org stay. No table hangs off ``chat_topic``.

    ⚠️ Mutation-checked: dropping the entry fails here and in the count dict
    above, and ``test_chat_topic_r8.py`` fails on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "chat_topic"]
    assert rows.key == "chat_topics"
    assert rows.where == (
        f"scope = 'member' AND lower(owner_email) = :email AND organization_id = {_BOUND_ORG}")
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("chat_topics") < keys.index("member_record")
    assert "chat_topic" not in {r.table for r in _PURGE_KEEPS}
    assert cascade_closure("chat_topic") == set()


def test_the_acts_of_the_member_in_this_org_go_and_no_other() -> None:
    """WS-PZ MM-1 (``personalization.md`` §19.4): the purge deletes the
    member's act record in the bound org. The clause names the bound org beside
    RLS, so the same address in another org keeps its rows. No table hangs off
    ``member_action``."""
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "member_action"]
    assert rows.key == "member_actions"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("member_actions") < keys.index("member_record")
    assert cascade_closure("member_action") == set()


def test_the_chat_cards_that_asked_the_member_in_this_org_go_and_no_other() -> None:
    """Task 3435 (``chat_run_continuity.md`` §4.12.4 item 1): the purge
    deletes the ``chat_pending_ask`` rows that asked the member. A row holds
    the card, the answer and the arguments of a stored call, and only the
    member who was asked may answer it. The clause names the member and the
    bound org, so the rows of the same address in another org stay. The
    table has no key to ``chat_session``, so the delete of the private chats
    takes none of them, and no table hangs off it.

    ⚠️ Mutation-checked: dropping the org term fails here, and
    ``test_pending_ask_prune_r8.py`` fails on the real database."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "chat_pending_ask"]
    assert rows.key == "chat_pending_asks"
    assert rows.where == f"lower(actor_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("chat_pending_asks") < keys.index("member_record")
    assert "chat_pending_ask" not in {r.table for r in _PURGE_KEEPS}
    assert cascade_closure("chat_pending_ask") == set()


def test_the_chat_rows_of_this_org_go_before_her_private_chats() -> None:
    """WS-CO CO-11 (``chat_organization.md`` §18): the purge deletes the
    member's own rows of ``chat_session_member``, her pins. The clause names
    the member and the bound org, so the rows of the same address in another
    org stay. It runs before ``private_chat_sessions``: that cascade takes
    only the rows on her private chats, and her pin on a kept room would
    stay. No table hangs off ``chat_session_member``.

    ⚠️ Mutation-checked: dropping the entry fails here and in the count dict
    above, and ``test_chat_pin_r8.py`` fails on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_children, cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "chat_session_member"]
    assert rows.key == "chat_member_rows"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("chat_member_rows") < keys.index("private_chat_sessions")
    assert keys.index("chat_member_rows") < keys.index("member_record")
    assert "chat_session_member" not in {r.table for r in _PURGE_KEEPS}
    assert "chat_session_member" in cascade_children("chat_session")
    assert cascade_closure("chat_session_member") == set()


def test_the_shadow_join_rows_of_this_org_go_before_her_private_chats() -> None:
    """WS-CO CO-4 (``chat_organization.md`` §7 and §10): the purge deletes the
    member's own rows of ``chat_join_log``. The clause names the member and
    the bound org, so the rows of the same address in another org stay. It
    runs before ``private_chat_sessions``, whose cascade takes only the rows
    of her private chats. No table hangs off ``chat_join_log``.

    Mutation-checked: dropping the entry fails here and in the count dict
    above, and ``test_chat_join_shadow_r8.py`` fails on the real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_children, cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "chat_join_log"]
    assert rows.key == "chat_join_rows"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("chat_join_rows") < keys.index("private_chat_sessions")
    assert keys.index("chat_join_rows") < keys.index("member_record")
    assert "chat_join_log" not in {r.table for r in _PURGE_KEEPS}
    assert "chat_join_log" in cascade_children("chat_session")
    assert cascade_closure("chat_join_log") == set()


def test_the_phone_and_the_nudges_of_this_org_go_before_their_parents() -> None:
    """Task 7246. Three tables hold the phone of a member, and three hold the
    nudges that Metorite sent to them. Each clause names the member and the
    bound org, so a link of the same address in another org stays. They stand
    before the link and the chat that they hang off, as the list reads.

    The real rows: ``test_member_purge_whatsapp_r8.py``.
    """
    from gateway.routes.admin.members import _PURGE_DELETES
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_children

    found = {r.table: r for r in _PURGE_DELETES}
    for table in ("whatsapp_pending_acts", "whatsapp_bot_messages", "whatsapp_member_links",
                  "reach_outbox", "reach_signal_log", "reach_requests"):
        assert found[table].where == (
            f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"), table
    order = [r.table for r in _PURGE_DELETES]
    assert "whatsapp_pending_acts" in cascade_children("whatsapp_member_links")
    assert order.index("whatsapp_pending_acts") < order.index("whatsapp_member_links")
    for table in ("whatsapp_pending_acts", "whatsapp_bot_messages"):
        assert order.index(table) < order.index("chat_session"), table


def test_the_member_s_private_change_history_goes() -> None:
    """WS-CRM CRM-M1: the Change history rows private to the member go.

    A row private to the member holds the text of a private view or an own
    rule, which only the member reads, so the row goes too. The purge
    deletes the own rules and the private saved views too (task 1570, the
    test below). The clause keys on
    ``private_to``, not on the actor, because an admin may change a
    member's rule and that row is still the member's. The org's rows stay
    with the address, as ``app_audit`` does, and are not on the keep side.

    ⚠️ Mutation-checked: dropping the entry fails here and in the count dict
    above.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    [gone] = [r for r in _PURGE_DELETES if r.table == "crm_change_log"]
    assert gone.key == "crm_private_changes"
    assert gone.where == (
        f"lower(private_to) = :email AND organization_id = {_BOUND_ORG}")
    assert "crm_change_log" not in {r.table for r in _PURGE_KEEPS}
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("crm_private_changes") < keys.index("member_record")


def test_the_private_crm_views_of_this_org_go_and_the_shared_ones_stay() -> None:
    """Task 1570 (D175.5, the owner's decision of 2026-11-04): the purge
    deletes the member's private CRM saved views. Only the owner reads a
    private view. A shared view stays with the address, and it is not
    counted as kept, as the org's rows of ``crm_change_log`` are not.

    The clause names ``NOT shared``, the member and the bound org. So a
    shared view and the views of the same address in another org stay. No
    table hangs off ``crm_views``, so the count misses no cascade.

    ⚠️ Mutation-checked (2026-11-21): removing the entry fails here and in
    the count dict above, and so does dropping ``NOT``. The purge tests (R8)
    in ``test_crm_change_history.py`` hold the four cases on a real database.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [gone] = [r for r in _PURGE_DELETES if r.table == "crm_views"]
    assert gone.key == "crm_private_views"
    assert gone.where == (
        f"NOT shared AND lower(owner_email) = :email AND organization_id = {_BOUND_ORG}")
    assert "crm_views" not in {r.table for r in _PURGE_KEEPS}
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("crm_private_views") < keys.index("member_record")
    assert cascade_closure("crm_views") == set()


def test_the_two_halves_of_chat_session_partition_it() -> None:
    """The one table split by `visibility`. The two clauses must be
    complements — a gap would leave sessions belonging to nobody, an overlap
    would report a room as both destroyed and kept."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    deleted = next(r for r in _PURGE_DELETES if r.table == "chat_session")
    kept = next(r for r in _PURGE_KEEPS if r.table == "chat_session")

    assert deleted.where == "lower(user_id) = :email AND visibility = 'private'"
    assert kept.where == "lower(user_id) = :email AND visibility <> 'private'"


def test_the_two_halves_of_package_install_do_not_overlap() -> None:
    """WS-PKG PKG-4 (``package_host.md`` §5.1 decisions 3 and 5). The purge
    deletes the member's private installs of this org that nobody else sees.
    It keeps and counts the private installs of an app that the member
    shared with named people, and the group and org installs that the
    member made.

    Three rows split the table, so no install is on two sides:

    * ``scope_kind`` splits the two private rows from ``shared_app_installs``.
    * ``NOT EXISTS`` and ``EXISTS`` of one subquery split the two private
      rows. The subquery is the share rule of ``package_host/sharing.py``
      (PKG-5b). It names no parameter and never counts the member's own
      grants, which the delete side deletes first. So the count before the
      deletes and the delete agree.

    The rows name different person columns on purpose: a private install
    belongs to its ``scope_subject`` (the owner), and a shared one to its
    ``installed_by``. The CHECK ``package_install_private_installer`` makes
    the two the same on a private install, so the three rows find each row
    with the member's address. That is safe only because no table on the
    delete side cascades into ``package_install``: the kept rows are still
    there at the commit. The last assertion holds that, and
    ``test_no_keep_clause_survives_a_cascade_on_the_delete_side`` would fail
    if a migration changed it.

    ⚠️ Mutation-checked: dropping ``scope_kind <> 'private'`` from the KEEP
    clause fails here, and the count dict above then reads 3 kept installs.
    Dropping the ``NOT EXISTS`` term fails here, and
    ``test_package_registry_r8.py`` then deletes the shared install.
    That file runs the three clauses on a real database.
    """
    from gateway.routes.admin.members import (
        _OTHERS_SEE_THE_APP,
        _PURGE_DELETES,
        _PURGE_KEEPS,
    )
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [deleted] = [r for r in _PURGE_DELETES if r.table == "package_install"]
    kept = {r.key: r for r in _PURGE_KEEPS if r.table == "package_install"}
    assert deleted.key == "private_app_installs"
    assert set(kept) == {"shared_app_installs", "shared_private_app_installs"}
    private = ("scope_kind = 'private' AND lower(scope_subject) = :email"
               f" AND organization_id = {_BOUND_ORG}")
    assert deleted.where == f"{private} AND NOT {_OTHERS_SEE_THE_APP}"
    assert kept["shared_private_app_installs"].where == (
        f"{private} AND {_OTHERS_SEE_THE_APP}")
    assert kept["shared_app_installs"].where == (
        "scope_kind <> 'private' AND lower(installed_by) = :email"
        f" AND organization_id = {_BOUND_ORG}")
    # The grant test names the install's app, an address, a person other
    # than the owner, and the owner as the one who made the grant (PKG-5b).
    # A test that counted her own grant would keep each install that she
    # granted to herself, and the delete would then disagree with the count,
    # because her grants go first. A test that counted a grant that she did
    # not make would keep an install for a colleague's consent row.
    from gateway.package_host.sharing import OTHERS_SEE_THE_INSTALL, SHARE_ROW

    assert _OTHERS_SEE_THE_APP is OTHERS_SEE_THE_INSTALL
    # The purge and the resolve of PKG-5b part 2 read one share rule.
    assert f"WHERE {SHARE_ROW})" in _OTHERS_SEE_THE_APP
    assert _OTHERS_SEE_THE_APP == (
        "EXISTS (SELECT 1 FROM app_grants AS g"
        " WHERE g.app_id = package_install.app_id"
        " AND strpos(g.subject, '@') > 0"
        " AND lower(g.subject) <> package_install.installed_by"
        " AND lower(g.granted_by) = package_install.installed_by)")
    assert (_conjuncts(deleted.where)[0], _conjuncts(kept["shared_app_installs"].where)[0]) == (
        "scope_kind = 'private'", "scope_kind <> 'private'")
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("app_grants") < keys.index("private_app_installs")
    assert keys.index("private_app_installs") < keys.index("member_record")
    # The claims go by cascade, so no list names them.
    assert "package_contribution" in cascade_closure("package_install")
    assert "package_contribution" not in {
        r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)}
    assert "package_install" not in _blast_radius()
    assert "app_grants" not in _blast_radius()


async def test_her_private_install_goes_and_her_shared_installs_stay(
    db: _FakeDB,
) -> None:
    """The behavioural half of the rule above. After the purge, her private
    install of the app she shared with Ravi is still there, and so are the
    org install and the group install that she made. Her private install of
    the app that only she holds a grant on goes.

    ⚠️ Mutation-checked: dropping the ``NOT EXISTS`` term deletes the shared
    install here too, and the fake reads the term from the statement."""
    from gateway.routes.admin.members import purge_member

    out = await purge_member(PRIYA, admin=OWNER)

    left = db.rows["package_install"]
    assert sorted((r["scope_kind"], r["app_id"]) for r in left) == [
        ("group", "app-mine"), ("org", "app-mine"), ("private", "app-shared")]
    assert out.deleted["private_app_installs"] == 1
    assert out.kept["shared_app_installs"] == 2
    assert out.kept["shared_private_app_installs"] == 1
    assert db.rows["app_grants"] == [RAVI_GRANT]


@pytest.mark.parametrize("spacing", ["EXISTS (", "EXISTS(", "EXISTS  ("],
                         ids=["one-space", "no-space", "two-spaces"])
def test_the_fake_reads_an_exists_clause_at_any_spacing(spacing: str) -> None:
    """``EXISTS(`` with no space is the same SQL as ``EXISTS (``. The fake
    reads each form, so a body with no space can never get past it. A form
    that the fake cannot read, here a subquery with no ``AS``, is an error,
    never a pass. Before this test, the guard counted ``"EXISTS ("`` only,
    so ``NOT EXISTS(`` got past the guard and the regex, and the clause was
    ignored (PKG-5b repair round 1)."""
    from gateway.package_host.sharing import OTHERS_SEE_THE_INSTALL

    fake = _FakeDB()
    fake.rows["package_install"] = [
        {"app_id": "app-shared", "scope_kind": "private", "scope_subject": PRIYA,
         "installed_by": PRIYA},
        {"app_id": "app-mine", "scope_kind": "private", "scope_subject": PRIYA,
         "installed_by": PRIYA}]
    fake.rows["app_grants"] = [RAVI_GRANT]
    private = "scope_kind = 'private' AND lower(scope_subject) = :email"
    term = OTHERS_SEE_THE_INSTALL.replace("EXISTS (", spacing)
    assert term.count(spacing) == 1

    kept = fake._person_rows(f"{private} AND {term}", "package_install", {"email": PRIYA})
    gone = fake._person_rows(f"{private} AND NOT {term}", "package_install", {"email": PRIYA})
    assert [r["app_id"] for r in kept] == ["app-shared"]
    assert [r["app_id"] for r in gone] == ["app-mine"]

    unreadable = term.replace("app_grants AS g", "app_grants g")
    with pytest.raises(AssertionError, match="unreadable EXISTS clause"):
        fake._person_rows(f"{private} AND NOT {unreadable}", "package_install",
                          {"email": PRIYA})


#: (app, grant subject, granted by, the install stays). ``routes/apps/grants.py``
#: (``is_valid_subject``) takes an address, ``agent:<name>`` and
#: ``agents:*``, and the consent route writes the address of the member who
#: consents as both the subject and ``granted_by``. Only a share that Priya
#: made to another address keeps her private install (PKG-5b).
_SHARE_CASES = (
    ("app-share", RAVI, "Priya@Fracktal.IN", True),
    ("app-agent", "agent:helper", PRIYA, False),
    ("app-agents", "agents:*", PRIYA, False),
    ("app-consent", RAVI, RAVI, False),
    ("app-other-owner", RAVI, "owner@fracktal.in", False),
    ("app-self", "Priya@Fracktal.IN", PRIYA, False),
)


@pytest.mark.parametrize(("app", "subject", "granted_by", "stays"), _SHARE_CASES,
                         ids=[c[0] for c in _SHARE_CASES])
async def test_only_a_share_that_she_made_keeps_her_private_install(
    db: _FakeDB, app: str, subject: str, granted_by: str, stays: bool,
) -> None:
    """A grant keeps her private install only when its subject is an address,
    is not her own in any case, and she made it. A grant to an agent or to
    every agent names no person. A colleague's consent row names the
    colleague as ``granted_by``, and so does a share that another owner of
    the app made. Neither one is her share, so the install goes.

    ⚠️ Mutation-checked: dropping the ``@`` test keeps the two agent cases,
    and dropping the ``granted_by`` test keeps the consent and the
    other-owner cases. The fake reads each test from the statement."""
    from gateway.routes.admin.members import purge_member

    db.rows["package_install"] = [
        {"app_id": app, "scope_kind": "private", "scope_subject": PRIYA,
         "installed_by": PRIYA}]
    db.rows["app_grants"] = [
        {"app_id": app, "subject": subject, "granted_by": granted_by}]

    out = await purge_member(PRIYA, admin=OWNER)

    left = [r["app_id"] for r in db.rows["package_install"]]
    assert left == ([app] if stays else [])
    assert out.deleted["private_app_installs"] == (0 if stays else 1)
    assert out.kept["shared_private_app_installs"] == (1 if stays else 0)


# ── The cross-table half: what the delete side cascades away ────────────────
#
# Everything above compares a row-spec to itself or to its own table's other
# half. The defect that shipped was neither: `_PURGE_KEEPS` counted `gtd_items`
# with no exclusion while `_PURGE_DELETES` took `task_accounts`, whose FK
# cascades that very table — so the count and the delete were "the same
# predicate" (they were) and the report was still wrong, because a THIRD
# statement destroyed the rows. `_FakeDB` models no foreign keys, so no
# behavioural case in this file could have seen it. These two derive the
# cascade graph from `infra/postgres/` and check the clauses against it.

#: Predicate pairs that partition a table. Order-insensitive.
_COMPLEMENTARY = (("= 'private'", "<> 'private'"), ("IS NULL", "IS NOT NULL"))


def _conjuncts(where: str) -> list[str]:
    return [c.strip() for c in where.split(" AND ")]


def _are_complements(a: str, b: str) -> bool:
    """Do `a` and `b` cover the same rows, split on exactly one predicate?"""
    ca, cb = _conjuncts(a), _conjuncts(b)
    if len(ca) != len(cb):
        return False
    differing = [(x, y) for x, y in zip(ca, cb, strict=True) if x != y]
    if len(differing) != 1:
        return False
    x, y = differing[0]
    for left, right in _COMPLEMENTARY:
        for p, q in ((left, right), (right, left)):
            if (x.endswith(f" {p}") and y.endswith(f" {q}")
                    and x[: -len(p)].strip() == y[: -len(q)].strip()):
                return True
    return False


def _blast_radius() -> set[str]:
    """Every table Postgres empties of the purged person's rows, transitively."""
    from gateway.routes.admin.members import _PURGE_DELETES

    from tests.unit._schema_cascade import cascade_closure

    radius: set[str] = set()
    for rows in _PURGE_DELETES:
        radius |= cascade_closure(rows.table)
    return radius


def test_no_keep_clause_survives_a_cascade_on_the_delete_side() -> None:
    """**"Kept" is a claim about rows that are still there when it commits.**

    Not a claim about rows this list did not name. A table three entries up
    can empty it, and then the response reports a destruction as a survival —
    the worst direction for the number to be wrong in, because `kept` is the
    reassurance that makes the irreversible half clickable.

    ⚠️ Mutation-checked: dropping `AND account_id IS NULL` from the `tasks`
    KEEP clause fails here, naming `gtd_items` and the cascade parent.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    radius = _blast_radius()
    deletes = {r.table: r for r in _PURGE_DELETES}

    for kept in _PURGE_KEEPS:
        if kept.table not in radius:
            continue
        assert kept.table in deletes, (
            f"{kept.table} is reported as KEPT, but the purge cascades it away "
            f"and no delete-side row-spec counts what goes. Either exclude the "
            f"destroyed rows from the keep clause and count them on the delete "
            f"side, or stop claiming they survive."
        )
        assert _are_complements(deletes[kept.table].where, kept.where), (
            f"{kept.table}: the kept clause {kept.where!r} is not the exact "
            f"complement of the deleted one {deletes[kept.table].where!r}, so "
            f"the two counts overlap or leave a gap — and this table is inside "
            f"the cascade blast radius, where an overlap means rows counted as "
            f"kept are destroyed anyway."
        )


#: TC-5a (``team_chats.md`` §6.2). The marks of a member on what happened in a
#: team chat. No count, no audit row and no list may say that an insight
#: exists, and the purge shows the count of each table on its lists. So the
#: marks are on no list, and they go with the ``app_user`` row in the same
#: transaction. The R8 proof is ``test_team_chats_insights_r8.py``.
_PURGED_WITH_NO_COUNT = frozenset({"team_channel_insight_marks"})


def test_a_table_that_is_purged_with_no_count_goes_with_the_member() -> None:
    from tests.unit._schema_cascade import cascade_closure

    assert cascade_closure("app_user") >= _PURGED_WITH_NO_COUNT


def test_every_person_keyed_cascade_child_is_reported_on_one_side_or_other(
) -> None:
    """The rule that forces `gtd_projects` onto the list at all.

    Most of the blast radius is legitimately summarised rather than counted:
    the 20 tables under `email_accounts` and the 16 under `wa_accounts` are
    keyed by `account_id` alone — they are mirror-of-a-credential and nothing
    else, and "the whole mailbox goes" is the honest report.

    The exceptions are the cascade children that carry **their own person
    column**. Those are dual-source: the same table holds rows the person
    authored directly, which the purge is not entitled to take, so the split
    has to be stated and both halves have to be counted. Today that is exactly
    `gtd_items` and `gtd_projects` (plus the three access-grant tables under
    `app_user`, which are wholly deleted and already listed).

    ⚠️ Mutation-checked, and the wording matters: this fires on a table that
    is on **neither** list — removing both `gtd_projects` row-specs, which is
    the state that shipped. Removing only the delete-side one is caught by
    `test_no_keep_clause_survives_a_cascade_on_the_delete_side` instead, and
    the two together are what make a dual-source table impossible to
    half-report. A migration that hangs another dual-source table off a
    credential fails here — which is the point, since nobody will notice it
    by reading.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    from tests.unit._schema_cascade import columns_of

    listed = {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)} | _PURGED_WITH_NO_COUNT
    person_columns = {"user_id", "owner_email", "user_email"}

    unreported = sorted(
        table for table in _blast_radius()
        if (columns_of(table) & person_columns) and table not in listed
    )
    assert not unreported, (
        f"these tables are destroyed by the purge's cascades and carry their "
        f"own person column, so they hold rows the person authored — and they "
        f"appear on neither list: {unreported}"
    )


#: WS-61 KC-1a (review P1). The person-keyed tables under the connection
#: registry, and the one function of the purge that deletes each. The registry
#: may be named in ``connections/store.py`` only, so the purge reaches it
#: through ``store.delete`` and never through ``_PURGE_DELETES``.
_PURGED_THROUGH_THE_REGISTRY = {
    "integration_connections": "sources.purge_member_sources (store.delete)",
    "kb_sources": "the cascade of that delete (migration 300)",
    "calendar_task_links": "the cascade of that delete (migration 426, CE-13)",
}


def test_a_member_keyed_table_under_the_registry_cannot_be_forgotten() -> None:
    """The sibling of the rule above, for the tables ``_PURGE_DELETES`` cannot name.

    ``_blast_radius`` starts from ``_PURGE_DELETES``, and the connection
    registry is never on it (``test_crm_connection.py`` keeps its name in the
    store). So a member-keyed table that hangs off the registry is invisible
    to the rule above. KC-1a shipped that shape: ``kb_sources`` carries
    ``owner_email`` under ``integration_connections``, and the first purge
    left the leaver's Drive token and tree behind.

    This test reads the schema. Each person-keyed table in the cascade of the
    registry must be named in ``_PURGED_THROUGH_THE_REGISTRY``, and the purge
    body must reach ``sources.purge_member_sources``. A migration that adds a
    new one fails here until its author decides how the purge takes it.
    """
    import inspect

    from gateway.routes.admin import members
    from gateway.routes.knowledge import sources

    from tests.unit._schema_cascade import cascade_closure, columns_of

    registry = "integration_" + "connections"
    person_columns = {"user_id", "owner_email", "user_email", "member_email", "run_as"}
    keyed = {t for t in {registry, *cascade_closure(registry)}
             if columns_of(t) & person_columns}
    assert keyed == set(_PURGED_THROUGH_THE_REGISTRY), (
        f"person-keyed tables under the registry: {sorted(keyed)}. Each needs a "
        "purge path, named in _PURGED_THROUGH_THE_REGISTRY.")
    assert "purge_member_sources(" in inspect.getsource(members.purge_knowledge_member)
    assert "purge_knowledge_member(" in inspect.getsource(members.purge_member_rows)
    assert "store.delete(" in inspect.getsource(sources.purge_member_sources)


#: The person columns of the schema-wide rule below.
#: WS-STU B6b adds ``run_as``: the member that a run with no viewer runs as.
_PERSON_COLUMNS = frozenset({"member_email", "user_email", "owner_email", "user_id",
                             "run_as"})

#: WS-DATA DATA-2a. The person-keyed tables whose one writer module runs the
#: purge, and the function of that module. A table here may be named in its
#: writer only, so ``_PURGE_DELETES`` cannot name it. ``purge_member_rows``
#: calls the function in its transaction.
_PURGED_THROUGH_A_STORE = {
    "data_sets": "datasets_store.purge_member(db, org_id, addr)",
}


def test_a_store_purge_is_called_by_the_purge_body() -> None:
    """Each entry of ``_PURGED_THROUGH_A_STORE`` is a call in
    ``purge_member_rows``. The R8 case of ``test_datasets_r8.py`` proves the
    rows go. Mutation: drop the call, and this test names the table."""
    from gateway.routes.admin import members

    body = inspect.getsource(members.purge_member_rows)
    missing = sorted(t for t, call in _PURGED_THROUGH_A_STORE.items() if call not in body)
    assert not missing, f"purge_member_rows does not purge: {missing}"

#: The counts of ``leaver_access.end_access_by_address`` (task 7546).
ACCESS_BY_ADDRESS = ("knowledge_grants", "knowledge_spaces_owned", "knowledge_reviews",
                     "artifact_shares")

#: The person-keyed tables that were on neither list when the rule below went
#: schema-wide (WS-MDC CC-5a review F3, 2026-11-07). Each one is a finding: this
#: change does not decide its purge rule (task 1993). A table leaves the set when
#: its slice puts it on a list. The set may only shrink, and a new table never
#: joins it: the test pins the size and the highest migration that may create a
#: member of the set. 2026-11-23: `crm_views` left the set, because task 1570
#: put it on `_PURGE_DELETES` (`crm_private_views`). 33 became 32.
#: 2027-01-01: task 7246 sorted the three WhatsApp tables and the three nudge
#: tables of a member. 32 became 26.
_PERSON_TABLES_FROZEN_AT_MIGRATION = 348
#: 2027-01-02: task 7546 sorted `artifact_member`. 26 became 25.
_PERSON_TABLES_FROZEN_COUNT = 25
_PERSON_TABLES_NOT_YET_SORTED = frozenset({
    "agent_connection", "app_pins", "artifacts", "attachments",
    "calendar_day_state", "calendar_rollover_log", "copilot_config",
    "crm_companies", "crm_contacts", "crm_deals", "crm_leads",
    "crm_module_records", "email_detached_purges",
    "email_mailbox_purges", "kb_pages", "kb_spaces", "live_session",
    "my_day_card_state", "my_day_judgments", "my_tasks_horizons",
    "my_tasks_reviews", "notes_glossary", "org_membership", "pm_agent_runs",
    "pm_task_personal",
})


def test_every_table_with_a_person_column_is_on_a_list() -> None:
    """Each table of the schema with one of the four person columns of
    ``_PERSON_COLUMNS`` is on the delete list, the keep list or the registry
    list, or in the frozen set above. A table that keys a person by another
    column (``email``, ``subject``, ``assignee``) is not checked here.

    The rule above reads only the cascade of the purge, so a new member-keyed
    table that hangs off nothing was invisible to it. ``focus_sessions`` (WS-MDC
    CC-5a) was that shape. The schema is the numbered migrations, as
    ``_schema_cascade`` reads them, because ``schema.generated.sql`` is stale.

    ⚠️ Mutation-checked: drop the ``focus_sessions`` row of ``_PURGE_DELETES``,
    and this test names the table.
    """
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    from tests.unit._schema_cascade import columns_of, tables

    keyed = {t for t in tables() if columns_of(t) & _PERSON_COLUMNS}
    sorted_out = {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)} | set(
        _PURGED_THROUGH_THE_REGISTRY) | set(_PURGED_THROUGH_A_STORE) | _PURGED_WITH_NO_COUNT
    unsorted = sorted(keyed - sorted_out - _PERSON_TABLES_NOT_YET_SORTED)
    assert not unsorted, (
        f"these tables carry a person column and are on no list: {unsorted}. "
        "Put each on _PURGE_DELETES or _PURGE_KEEPS of members.py, with its reason.")
    left = sorted(_PERSON_TABLES_NOT_YET_SORTED & sorted_out)
    assert not left, f"these are on a list now. Take them out of the frozen set: {left}"
    gone = sorted(_PERSON_TABLES_NOT_YET_SORTED - keyed)
    assert not gone, f"these hold no person column now. Take them out of the frozen set: {gone}"

    # Shrink only (CC-5a re-review P2). The set never grows, and a table that a
    # later migration creates can never hide in it.
    assert len(_PERSON_TABLES_NOT_YET_SORTED) <= _PERSON_TABLES_FROZEN_COUNT, (
        "the frozen set grew. Put the new table on _PURGE_DELETES or _PURGE_KEEPS.")
    from tests.unit._schema_cascade import MIGRATIONS

    born: dict[str, int] = {}
    for path in sorted(MIGRATIONS.glob("[0-9]*.sql")):
        number = int(re.match(r"\d+", path.name).group())
        sql = path.read_text(encoding="utf-8")
        for name in re.findall(
                r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?\"?(\w+)\"?",
                sql, re.I):
            born.setdefault(name.lower(), number)
    late = sorted(t for t in _PERSON_TABLES_NOT_YET_SORTED
                  if born.get(t, 10**6) > _PERSON_TABLES_FROZEN_AT_MIGRATION)
    assert not late, (
        f"these are created after migration {_PERSON_TABLES_FROZEN_AT_MIGRATION}, "
        f"so they cannot join the frozen set: {late}. Put each on a purge list.")


#: WS-STU B6b. The tables with a ``run_as`` column, and the function of the
#: purge that clears it. A purge keeps the row, because other people use the
#: install, and clears the column in place.
_RUN_AS_CLEARED_IN_PLACE = {
    "package_install": "purge_package_run_as (store.clear_run_as_of, store._take_out)",
}


def test_every_run_as_column_is_cleared_by_the_purge() -> None:
    """A ``run_as`` column names the member that a run with no viewer runs as
    (B6a). The schema-wide rule above sees the table on a list, but a keep
    list keeps the address too. So each table with the column must be in
    ``_RUN_AS_CLEARED_IN_PLACE``, and the purge body must reach the clear.

    ⚠️ Mutation-checked (B6b): drop the call of ``purge_package_run_as`` from
    ``purge_member_rows``, and this test and the R8 purge cases of
    ``test_studio_run_as_r8.py`` go red."""
    from gateway.package_host import store
    from gateway.routes.admin import members

    from tests.unit._schema_cascade import columns_of, tables

    # SHARE-1d: ``role_map`` is JSON, so no rule on a person column sees its
    # addresses. The same update clears it.
    for column in ("run_as", "role_map"):
        assert {t for t in tables() if column in columns_of(t)} == set(_RUN_AS_CLEARED_IN_PLACE)
    body = inspect.getsource(members.purge_member_rows)
    assert "purge_package_run_as(db, addr, actor_email)" in body
    # The order of the locks: the scrub first, then invariant 1, then the clear.
    assert (body.index("await scrub_member_rules(")
            < body.index("await assert_owner_survives(")
            < body.index("await purge_package_run_as("))
    assert "clear_run_as_of(" in inspect.getsource(members.purge_package_run_as)
    assert "record_app_audit_in(" in inspect.getsource(members.purge_package_run_as)
    assert "leaver=True, purged_by=by" in inspect.getsource(store.clear_run_as_of)
    assert inspect.getsource(store._take_out).count("await db.execute(text(_TAKE_OUT_SQL)") == 1
    for column in ("run_as", "run_as_consented_at", "run_as_declined_at"):
        assert f"{column} = CASE WHEN CAST(:" in store._TAKE_OUT_SQL
    assert "SET role_map = CAST(:map AS jsonb)" in store._TAKE_OUT_SQL
    # STU-B6c-2: the consent of the member is a column of the same row. The
    # clear of set_run_as sets it NULL, so a purge never keeps a consent.
    assert "run_as_consented_at" in columns_of("package_install")
    assert ("run_as_consented_at = CASE WHEN CAST(:consented AS boolean) THEN now() "
            "ELSE NULL END") in store._SET_RUN_AS_SQL
    assert "member is not None and member == by" in inspect.getsource(store.set_run_as)
    # STU-B6c-3b: the refusal is a column of the same row too. Each change of
    # set_run_as clears it, so a purge never keeps a refusal.
    assert "run_as_declined_at = NULL" in store._SET_RUN_AS_SQL


async def test_the_purge_reads_the_run_as_installs_after_invariant_1(db: _FakeDB) -> None:
    """The purge asks for the installs that run as the leaver, with her address
    in lower case, after the owner check. The fake holds no such install, so
    no clear runs here: the R8 cases prove the clear.

    STU-B6c-1: the org lock of ``package_install`` comes before that read,
    also with no install to clear."""
    from gateway.routes.admin.members import purge_member

    _second_owner(db)
    await purge_member("Priya@Fracktal.in", admin=OWNER)
    assert [who for _s, who in db.run_as_reads] == [PRIYA]
    assert db.install_locks == [f"package_install:{ORG}"]
    owner_check = next(i for i, s in enumerate(db.statements) if "r.slug = 'owner'" in s)
    lock = next(i for i, s in enumerate(db.statements) if "pg_advisory_xact_lock" in s)
    read = next(i for i, s in enumerate(db.statements) if "run_as = :subject" in s)
    assert owner_check < lock < read


async def test_a_refused_purge_never_reads_the_run_as_installs(db: _FakeDB) -> None:
    from gateway.routes.admin.members import purge_member

    with pytest.raises(HTTPException) as exc:
        await purge_member("owner@fracktal.in", admin=ADMIN)
    assert exc.value.status_code == 409
    assert db.run_as_reads == []


@pytest.mark.parametrize(("actor", "want"), [
    ("Owner@Fracktal.in", "owner@fracktal.in"), ("operator", "system:operator"),
    (None, "system:purge"), ("", "system:purge")])
def test_the_stamp_of_a_purge_clear_is_the_admin_or_a_system_actor(actor: Any,
                                                                   want: str) -> None:
    """The operator door passes ``operator``, which is no member. The store
    takes the ``system:`` form for a clear, and refuses it for a set."""
    from gateway.package_host import store
    from gateway.routes import operator
    from gateway.routes.admin.members import run_as_purger

    assert run_as_purger(actor) == want
    assert store._run_as_setter(want, clear=True) == want
    assert run_as_purger(operator._OPERATOR_ACTOR) == "system:operator"
    if want.startswith("system:"):
        with pytest.raises(store.ScopeRefused):
            store._run_as_setter(want, clear=False)


def test_the_cascade_map_is_the_one_the_schema_declares() -> None:
    """`_CREDENTIAL_CASCADES` is hand-maintained, so it is pinned.

    The first version of that comment named 15 of the 20 tables under
    `email_accounts` (missing `email_embeddings`, `email_executed_rules`,
    `email_ai_drafts`, `email_rule_guidance`), listed `wa_media` as a direct
    child of `wa_accounts` when it hangs off `wa_messages`, and omitted
    `wa_chat_status` and `wa_sync_log`. On a route whose safety argument is
    "the admin is told the blast radius before clicking", understating it is
    the wrong direction of error — so the map is compared against the
    migrations rather than reviewed.

    This failing means a migration widened a cascade. Update the map AND the
    Members-page confirmation copy that summarises it.
    """
    from gateway.routes.admin.members import _CREDENTIAL_CASCADES

    from tests.unit._schema_cascade import cascade_closure

    for parent, listed in _CREDENTIAL_CASCADES.items():
        assert set(listed) == set(cascade_closure(parent)), (
            f"{parent}: the map says {sorted(listed)}, the migrations say "
            f"{sorted(cascade_closure(parent))}"
        )
        assert list(listed) == sorted(listed), f"{parent}: keep it sorted"

    # And every credential the purge deletes has an entry, so a fourth one
    # cannot be added with no blast radius recorded at all.
    from gateway.routes.admin.members import _PURGE_DELETES

    credentials = {
        r.table for r in _PURGE_DELETES if r.table.endswith("_accounts")
    }
    assert credentials == set(_CREDENTIAL_CASCADES), (
        f"credential tables on the delete list: {sorted(credentials)}; "
        f"tables with a recorded cascade: {sorted(_CREDENTIAL_CASCADES)}"
    )


# ── The gate on the door itself ─────────────────────────────────────────────

def test_the_purge_route_is_gated_on_admin_members_manage() -> None:
    """The permission is asserted; it was previously only assumed.

    Deleting ``dependencies=[require_permission("admin:members:manage")]`` from
    this route — leaving ``Depends(require_admin_user)`` in place — left **162
    tests green**. The remaining floor is `admin:members:read`, which a seeded
    `manager` holds (D14 says so, and `_admin_fakes.ROLE_PERMISSIONS` seeds
    it), so that mutation silently hands hard-delete of any member to every
    manager. The nearest existing wiring test filters on
    ``path.startswith("/admin/members/requests")`` and cannot see this route.

    The exact slug is read out of ``require_permission``'s closure rather than
    matched by name, so widening it to a weaker permission fails too.
    """
    from gateway.routes.admin._common import require_admin_user, router

    route = next(
        r for r in router.routes
        if getattr(r, "path", "") == "/admin/members/{email}/purge"
    )
    assert sorted(route.methods) == ["DELETE"]

    granted: list[tuple[str, ...]] = []
    for dep in getattr(route, "dependencies", []):
        fn = dep.dependency
        free = getattr(fn, "__code__", None)
        if free is None or "required" not in free.co_freevars:
            continue
        cell = fn.__closure__[free.co_freevars.index("required")]
        granted.append(tuple(cell.cell_contents))

    assert granted == [("admin:members:manage",)], (
        "the most destructive route in this package does not require "
        f"admin:members:manage (found {granted!r}). Without it the floor is "
        "admin:members:read, which a manager holds."
    )
    # And the package floor, which is per-route and not a router property.
    assert any(
        getattr(p.default, "dependency", None) is require_admin_user
        for p in inspect.signature(route.endpoint).parameters.values()
    ), "the purge route declares no require_admin_user floor"


def test_the_purge_outcome_name_is_not_a_member_status() -> None:
    """``PURGE_OUTCOME`` is what the route passes to the shared self-guard.

    It is deliberately not one of ``VALID_STATUSES``: a purge deletes the row
    rather than writing the column. The guard's rule — "anything that is not
    `active`" — is what makes a delete-shaped door fall under a sentence
    written for update-shaped ones, and it is worded because otherwise the
    caller would be told they cannot set their membership to 'purged', which
    is not what they asked to do.
    """
    from gateway.routes.admin._common import (
        _SELF_LOCKOUT_WORDING,
        PURGE_OUTCOME,
    )
    from gateway.routes.admin.members import VALID_STATUSES

    assert PURGE_OUTCOME not in VALID_STATUSES
    assert PURGE_OUTCOME != "active"
    assert PURGE_OUTCOME in _SELF_LOCKOUT_WORDING
    assert "delete" in _SELF_LOCKOUT_WORDING[PURGE_OUTCOME].lower()


# ════════════════════════════════════════════════════════════════════════════
# 5. One transaction, and an audit entry that cannot be lost with the data
# ════════════════════════════════════════════════════════════════════════════

async def test_the_whole_purge_is_one_transaction(db: _FakeDB) -> None:
    """A half-purge that deleted the credentials but left the account active —
    or deleted the account and left an OAuth token — is worse than either
    outcome.

    ⚠️ Mutation-checked: adding a ``commit()`` inside the delete loop makes
    this fail with 12 commits instead of 1.
    """
    from gateway.routes.admin.members import purge_member

    await purge_member(PRIYA, admin=OWNER)

    assert db.committed == 1


def test_the_route_holds_exactly_one_commit() -> None:
    """The structural half of the test above.

    Since H2 the one commit is ``_tenant_session``'s, issued on clean exit of
    the ``async with`` block — so the structural facts to pin are that the
    route opens exactly ONE tenant-bound block, writes no commit of its own
    (a hand-rolled ``db.commit()`` inside the block would END the transaction
    early and drop the tenant GUC for everything after it), and keeps every
    destructive statement INSIDE the block, before that commit.
    """
    from gateway.routes.admin.members import purge_member, purge_member_rows

    src = inspect.getsource(purge_member)
    assert src.count("async with _tenant_session() as db:") == 1
    assert src.count("await db.commit()") == 0, (
        "a mid-block commit would end the transaction (and the tenant "
        "binding) before the wrapper's own commit"
    )
    # Since 2026-10-15 the deletes live in `purge_member_rows`, the body the
    # operator door shares. So the route must call that body INSIDE its one
    # block, and the body must open no session and commit nothing.
    block_indent = " " * 8
    after_block = src[src.index("async with _tenant_session() as db:"):]
    calls = [ln for ln in after_block.splitlines()[1:]
             if "purge_member_rows(" in ln]
    assert calls, "the route no longer calls the shared purge body"
    for line in calls:
        assert line.startswith(block_indent), (
            "the shared purge body runs outside the one transaction"
        )
    body = inspect.getsource(purge_member_rows)
    assert "rows.delete_sql" in body, "the shared body no longer deletes"
    assert "commit(" not in body, (
        "the shared body commits — the caller's transaction would end early"
    )
    assert "_tenant_session" not in body and "tenant_session" not in body, (
        "the shared body opens its own session — the deletes would leave the "
        "caller's one transaction"
    )


async def test_the_purge_is_audited_before_it_is_committed(
    db: _FakeDB,
) -> None:
    """``acb_audit.record`` opens its own session, so an entry written before
    the commit survives a rollback of the purge itself.

    That trade-off is deliberate and this way round: an audit line for a purge
    that then failed is a false positive an admin can reconcile against a
    roster that still shows the person; a completed purge with no audit line
    is unreconcilable, because every row that could say who it was is gone.

    ⚠️ Mutation-checked: moving `record_admin_change` after `db.commit()` — the
    order every other write in this package uses — makes this fail, because
    the audit list is empty at commit time.
    """
    from gateway.routes.admin.members import purge_member

    await purge_member(PRIYA, admin=OWNER)

    assert db.audit_at_commit == [1], (
        "the audit entry was not written before the commit"
    )
    assert db.audit == [("org.member_purged", f"user:{PRIYA}")]


async def test_the_audit_entry_carries_the_counts(db: _FakeDB) -> None:
    """"Somebody was purged" is not a record of a purge. What was destroyed
    and what survived is the only thing anybody can act on afterwards."""
    from gateway.routes.admin.members import purge_member

    out = await purge_member(PRIYA, admin=OWNER)

    assert len(db.audit_payloads) == 1
    payload = db.audit_payloads[0]
    assert payload["deleted"] == out.deleted
    assert payload["kept"] == out.kept


async def test_the_cached_access_is_dropped(db: _FakeDB) -> None:
    """Otherwise a purged person keeps resolving for up to the resolver's 60s
    TTL — against a member row that no longer exists."""
    from gateway.routes.admin.members import purge_member

    await purge_member(PRIYA, admin=OWNER)

    assert PRIYA in db.invalidated


async def test_the_purge_tears_down_each_mailbox_after_the_commit(
    db: _FakeDB, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EM-G11f1b (``email_app_master_plan.md`` §12.3.13.9.2). The purge rows
    go in the transaction, and the sync loop of each mailbox stops after the
    commit. The answer counts the mailboxes. The other half of the fence is
    ``test_email_mailbox_teardown.py``."""
    import email_ingestion.scheduler as sched
    from gateway.routes.admin.members import purge_member

    stops: list[tuple[str, int]] = []

    async def _stop(account_id: str) -> None:
        stops.append((account_id, db.committed))

    monkeypatch.setattr(sched, "remove_account_sync", _stop)
    monkeypatch.setattr(sched, "get_scheduler_status", lambda: {"accounts": []})

    out = await purge_member(PRIYA, admin=OWNER)

    assert db.purge_rows == [PRIYA], "the purge wrote no purge row for the mailbox"
    assert stops == [("acc-0", 1)], "the loop did not stop after the one commit"
    assert out.mailboxes.model_dump() == {
        "planned": 1, "finished": 1, "failed": 0, "continuing": 0}


async def test_the_purge_is_recorded_and_mirrored_before_the_teardown_wait(
    db: _FakeDB, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EM-G11f1b fix round 1. The teardown wait can last 60 s, and a deploy
    stop ends the process after 5 s of grace. So the `member_purged` line and
    the Console mirror go first, and the teardown goes last."""
    import email_ingestion.scheduler as sched
    from gateway.routes.admin import members

    order: list[str] = []

    async def _stop(account_id: str) -> None:
        order.append("teardown")

    async def _mirror(**_kw: Any) -> tuple[int, dict]:
        order.append("mirror")
        return 200, {"found": True, "released": ["core"]}

    class _Log:
        def info(self, event: str, **_kw: Any) -> None:
            order.append(event)

        warning = error = info

    monkeypatch.setattr(sched, "remove_account_sync", _stop)
    monkeypatch.setattr(sched, "get_scheduler_status", lambda: {"accounts": []})
    monkeypatch.setattr(members, "remove_member_on_console", _mirror)
    monkeypatch.setattr(members, "_log", _Log())

    await members.purge_member(PRIYA, admin=OWNER)

    assert order.index("member_purged") < order.index("teardown")
    assert order.index("mirror") < order.index("teardown")


async def test_a_mailbox_with_no_plan_is_named_in_a_warning(
    db: _FakeDB, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EM-G11f1b fix round 1. A mailbox that the member connects after the
    plan read goes with the delete and has no teardown. The purge says so."""
    from gateway.routes.admin import members

    warnings: list[tuple[str, dict]] = []

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            pass

        def warning(self, event: str, **kw: Any) -> None:
            warnings.append((event, kw))

        error = warning

    async def _no_plans(_db: Any, _scope: Any) -> list:
        return []

    monkeypatch.setattr(members, "read_teardown_plans", _no_plans)
    monkeypatch.setattr(members, "_log", _Log())

    await members.purge_member(PRIYA, admin=OWNER)

    assert ("email.teardown.unplanned_mailbox",
            {"planned": 0, "deleted": 1}) in warnings


def test_purge_is_a_separate_route_and_remove_is_unchanged() -> None:
    """N8 adds a door; it does not widen the existing one.

    Remove's docstring reasoning — the row is kept because the rest of the
    schema refers to people by address — stays true of Remove, and a `?hard=`
    flag on it would have made the soft path one typo from the hard one.
    """
    from gateway.routes.admin._common import router
    from gateway.routes.admin.members import remove_member, remove_member_rows

    paths = {
        (route.path, tuple(sorted(route.methods)))
        for route in router.routes
        if getattr(route, "path", "").startswith("/admin/members/{email}")
    }
    assert ("/admin/members/{email}", ("DELETE",)) in paths
    assert ("/admin/members/{email}/purge", ("DELETE",)) in paths

    # Since 2026-10-15 the writes live in `remove_member_rows`, the body the
    # operator door shares. The route must call THAT body and no purge body,
    # and the body must stay the soft removal.
    route_src = inspect.getsource(remove_member)
    assert "remove_member_rows(" in route_src
    assert "purge_member_rows" not in route_src
    assert "_PURGE_DELETES" not in route_src
    src = inspect.getsource(remove_member_rows)
    assert "UPDATE app_user SET status = 'removed'" in src
    assert "DELETE FROM app_user" not in src
    assert "_PURGE_DELETES" not in src


# ════════════════════════════════════════════════════════════════════════════
# 6. The Members page
#
# There is no jsdom/component-test harness in this repo (only `*.test.ts` over
# pure modules), so the page is fenced two ways: the RULE lives in
# `settings/members/selfGuard.ts` and is unit-tested by vitest, and the WIRING
# is asserted here against the source. Every assertion is positional or scoped
# to the block it is about — a bare `"something" in page` is satisfied by a
# declaration, which is a mistake this workstream has now shipped four times.
# ════════════════════════════════════════════════════════════════════════════

REPO_ROOT = Path(__file__).resolve().parents[2]
# ⚠️ Path moved by D49 (2026-08-24): the roster is now a TAB of Organisation
# (`launch_surface.md` §6.2), so the page these assertions read is
# `settings/organization/OrganizationAdmin.tsx` and the rule module is
# `settings/organization/lib/selfGuard.ts`. `settings/members/page.tsx` is a
# redirect with no markup; `settings/members/[email]` — the per-person editor —
# did NOT move. Only the paths changed here: every claim below is about the same
# JSX and is asserted the same way.
ORG_DIR = REPO_ROOT / "workbench/control_plane/src/app/settings/organization"


def _page() -> str:
    # Task 7049 (2026-12-29): the danger acts and their dialogs moved from the
    # roster row to the Danger zone of the person page. The claims are the same.
    return (ORG_DIR / "MemberDangerZone.tsx").read_text(encoding="utf-8")


def _member_row() -> str:
    """The Danger zone component, where the control is."""
    body = _page().split("export default function MemberDangerZone(", 1)
    assert len(body) == 2, "the Danger zone is no longer its own component"
    return body[1].split("\nfunction ", 1)[0]


def test_delete_permanently_is_not_offered_on_the_viewers_own_page() -> None:
    """Reuses `rowActions`, like Suspend and Remove — the gateway refuses
    anyway, and a button whose only outcome is a 409 is worse than none.

    Asserted on the JSX condition, not on position: `void actions.canPurge;`
    above a `{true && (` satisfies `index(flag) < index(call)` while the
    control renders on the viewer's own row.
    """
    row = _member_row()

    assert "actions.canPurge" in row, "the row never asks the guard about purge"
    assert "{actions.canPurge && (" in row, (
        "Delete permanently is not rendered behind `{actions.canPurge && (` — "
        "merely mentioning the flag first does not gate anything"
    )
    assert row.count('setAsking("purge")') == 1, (
        "a second, ungated call site further down the section"
    )
    # The button opens the dialog. Only the dialog's confirm sends the DELETE.
    assert row.count("await purgeMember()") == 1
    assert "await purgeMember()" in row.split("<PurgeDialog", 1)[1]


def test_every_purge_count_has_a_label() -> None:
    """The confirm copy names each count with ``PURGE_LABELS``. A key with no
    label falls back to the raw key plus "s", so a new table read "3 focus
    sessionss" and "2 calendar entriess" (CC-5a, 2026-11-07). Every key that
    the purge counts, on the delete side and the keep side, needs a label.
    """
    from gateway.routes.admin import members

    page = _page()
    block = page.split("const PURGE_LABELS", 1)[1].split("\n};", 1)[0]
    labels = set(re.findall(r"^\s+([a-z_]+):", block, re.M))
    keys = [rows.key for rows in (*members._PURGE_DELETES, *members._PURGE_KEEPS)]
    missing = [key for key in keys if key not in labels]
    assert not missing, (
        f"purge counts with no label in PURGE_LABELS: {missing}. Add a "
        "singular noun that takes a plain 's'."
    )


def test_the_confirmation_names_what_goes_and_what_stays() -> None:
    """A confirmation that says "are you sure?" is not informed consent for an
    irreversible act. It must name both halves — including that the audit
    trail survives, which is the reassurance that makes the rest clickable."""
    page = _page()

    assert "function PurgeDialog(" in page, "there is no confirmation step"
    dialog = page.split("function PurgeDialog(", 1)[1].split("\nfunction ", 1)[0]

    assert "member.display_name || member.email" in dialog, (
        "the confirmation does not name the person it is about"
    )
    for phrase in ("Deleted", "Kept", "audit"):
        assert phrase in dialog, f"the confirmation never mentions {phrase!r}"
    # The two categories that must be named because they are irreversible and
    # bigger than the admin expects.
    assert "mailbox" in dialog.lower()
    assert "role" in dialog.lower()
    # And it points at the reversible action for anybody who wanted that.
    assert "Remove" in dialog


def test_the_typed_confirmation_is_a_rule_and_not_a_paragraph() -> None:
    """Done-when 6 says the dialog "requires the address to be typed".

    The first version tested that by grepping the dialog for the word "Type",
    which is a claim about copy. Replacing the comparison itself with
    ``const confirmed = true;`` left **32 pytest and 173 vitest cases green** —
    the last barrier in front of the one irreversible action on the screen,
    with nothing behind it.

    The rule now lives in `confirmPurge.ts` (unit-tested by vitest, including
    that an empty address confirms nothing) and this asserts the WIRING: the
    dialog calls it, passes the member's own address, and holds no second
    opinion of its own.
    """
    page = _page()
    dialog = page.split("function PurgeDialog(", 1)[1].split("\nfunction ", 1)[0]

    # `./lib/confirmPurge` since D49 moved the roster into Organisation —
    # asserted as the import PATH the page actually carries, not a substring
    # that would also match a comment mentioning the module.
    assert 'from "./lib/confirmPurge"' in page, (
        "the dialog does not import the rule; a comparison written inline here "
        "is fenced by nothing but a grep for the copy around it"
    )
    assert "const confirmed = purgeConfirmed(typed, member.email);" in dialog, (
        "the confirm flag is not the rule's answer about THIS member"
    )
    # The button is disabled by it, and the input feeds it.
    assert "disabled={busy || !confirmed}" in dialog
    assert "onChange={(e) => setTyped(e.target.value)}" in dialog
    # No second copy of the comparison anywhere on the page.
    assert "member.email.toLowerCase()" not in page, (
        "an inline address comparison is back on the page"
    )


def test_the_purge_call_reads_the_counts_back_and_surfaces_refusals() -> None:
    """The gateway returns counts; throwing them away would make the response
    unauditable at exactly the place a human is looking.

    And the N6a rule: a refusal reads the person again, because what is on
    screen is the stale thing. `act` owns that for each danger act.
    """
    page = _page()
    body = page.split("const purgeMember = async (", 1)
    assert len(body) == 2, "purgeMember is missing"
    body = body[1].split("\n  };", 1)[0]

    assert "/purge" in body, "the hard-delete route is not the one being called"
    assert 'method: "DELETE"' in body
    assert "await act(" in body, (
        "the purge does not go through the sender that shows a refusal"
    )
    assert "onDeleted(summarisePurge(" in body, "the counts never reach the screen"
    sender = page.split("const act = async (", 1)[1].split("\n  };", 1)[0]
    assert "await onChanged();" in sender
    assert "onError(body?.detail ?? failed)" in sender, (
        "the gateway's refusal is swallowed, so a 409 looks like nothing "
        "happening"
    )


def test_the_browsers_copy_of_the_purge_rule_is_still_only_a_courtesy() -> None:
    """`canPurge` is presentation. The boundary is
    `_common.assert_not_self_lockout`, and the failure mode of a client-side
    mirror is that somebody later "simplifies" the server by trusting it."""
    guard = (ORG_DIR / "lib" / "selfGuard.ts").read_text(encoding="utf-8")

    assert "canPurge" in guard
    assert "not a boundary" in guard or "courtesy" in guard


# ════════════════════════════════════════════════════════════════════════════
# 7. The Customer Console mirror (owner request, 2026-10-15)
#
# The registry has no hard delete. A purged person becomes a `removed`
# membership there, with every seat released. The hop is post-commit and
# best-effort, the invite mirror's posture.
# ════════════════════════════════════════════════════════════════════════════

async def test_purge_mirrors_onto_the_console_after_the_commit(
    db: _FakeDB, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """⚠️ Mutation-checked: deleting the `_mirror_removal_to_console` call
    from `purge_member` makes this fail with no call recorded."""
    from gateway.routes.admin import members

    seen: list[dict] = []

    async def _fake(**kw):
        seen.append({**kw, "committed_at_call": db.committed})
        return 200, {"found": True, "released": ["core"]}

    monkeypatch.setattr(members, "remove_member_on_console", _fake)
    out = await members.purge_member(PRIYA, admin=OWNER)

    assert out.email == PRIYA
    assert seen == [{
        "actor_email": "owner@fracktal.in",
        "member_email": PRIYA,
        "committed_at_call": 1,
    }]


@pytest.mark.parametrize("boom", ["outage", "refusal", "crash"])
async def test_a_console_failure_never_changes_the_purge_answer(
    db: _FakeDB, monkeypatch: pytest.MonkeyPatch, boom: str,
) -> None:
    from acb_auth.console_resolve import ConsoleMemberWriteUnavailable
    from gateway.routes.admin import members

    async def _fake(**_kw):
        if boom == "outage":
            raise ConsoleMemberWriteUnavailable("HTTP 503")
        if boom == "crash":
            raise TypeError("a changed signature")
        return 409, {"detail": "no owner would remain"}

    monkeypatch.setattr(members, "remove_member_on_console", _fake)
    out = await members.purge_member(PRIYA, admin=OWNER)

    assert out.deleted["member_record"] == 1
    assert "u-priya" not in db.users
    assert db.committed == 1


def _route_node(name: str):
    import ast

    src = (REPO_ROOT / "apps/services/gateway/gateway/routes/admin/"
           "members.py").read_text(encoding="utf-8-sig")
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"members.py has no `{name}` — this fence is vacuous")


def _called(node) -> set[str]:
    import ast

    return {
        sub.func.id for sub in ast.walk(node)
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
    }


@pytest.mark.parametrize("route", ["remove_member", "purge_member"])
def test_the_console_mirror_runs_outside_the_tenant_transaction(
    route: str,
) -> None:
    """POST-COMMIT, by the shape of each route, as the invite fence pins it.

    Inside the ``_tenant_session`` block the hop would run before the commit,
    so a rollback would leave the registry saying `removed` for a member the
    tenant plane kept. A slow Console would also hold the transaction open.
    """
    import ast

    node = _route_node(route)
    assert "_mirror_removal_to_console" in _called(node), (
        f"`{route}` no longer mirrors the removal onto the Console"
    )
    inside: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.AsyncWith):
            for item in sub.items:
                call = item.context_expr
                if (isinstance(call, ast.Call)
                        and isinstance(call.func, ast.Name)
                        and call.func.id == "_tenant_session"):
                    for stmt in sub.body:
                        inside |= _called(stmt)
    assert "_mirror_removal_to_console" not in inside


def test_the_console_mirror_swallows_both_failure_kinds() -> None:
    """A verdict, an outage and an unforeseen exception all end as a log
    line. Both handlers are required, as at the invite mirror."""
    import ast

    node = _route_node("_mirror_removal_to_console")
    handlers = [
        h for sub in ast.walk(node) if isinstance(sub, ast.Try)
        and "remove_member_on_console" in _called(sub)
        for h in sub.handlers
    ]
    caught = {h.type.id for h in handlers if isinstance(h.type, ast.Name)}
    assert {"ConsoleMemberWriteUnavailable", "Exception"} <= caught, caught


def test_the_tool_failure_rows_of_the_member_go_with_the_member() -> None:
    """WS-TOF TOF-2b: ``failure_events.member_email`` is a person's address, so the
    purge deletes those rows in the bound org. Mutation: drop the entry and this
    fails, and so does ``test_every_table_keyed_by_a_member_email_is_in_the_purge``."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "failure_events"]
    assert rows.key == "failure_event_rows"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    assert "failure_events" not in {r.table for r in _PURGE_KEEPS}
    assert not {"failure_fingerprints", "failure_daily", "failure_config"} & {
        r.table for r in _PURGE_DELETES}


def test_the_run_capabilities_of_the_member_go_in_the_bound_org_only() -> None:
    """SBX-2 (``agent_sandbox.md`` §12.2): a ``sandbox_capabilities`` row
    holds the member's address. The table is RLS-exempt, so the clause names
    the bound org itself. Without it, the purge of a member in org A would
    delete her capabilities in org B too.

    Mutation: drop the org clause, and this test fails. Drop the entry, and
    this test, the count dict above and
    ``test_every_table_keyed_by_a_member_email_is_in_the_purge`` fail."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    [rows] = [r for r in _PURGE_DELETES if r.table == "sandbox_capabilities"]
    assert rows.key == "sandbox_capabilities"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    assert "sandbox_capabilities" not in {r.table for r in _PURGE_KEEPS}


def test_the_tool_gaps_of_the_member_go_before_her_chats() -> None:
    """SBX-1a (``agent_sandbox.md`` §7.4): the need of a ``tool_gaps`` row is
    text about the member's work, so the purge deletes her rows in the bound
    org. The entry runs before ``private_chat_sessions``, whose cascade takes
    the rows of her private chats, so the count holds each row.

    Mutation: drop the entry, and this and the count dict above fail, and so
    does ``test_every_table_keyed_by_a_member_email_is_in_the_purge``."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "tool_gaps"]
    assert rows.key == "tool_gaps"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    assert "tool_gaps" not in {r.table for r in _PURGE_KEEPS}
    keys = [r.key for r in _PURGE_DELETES]
    assert keys.index("tool_gaps") < keys.index("private_chat_sessions")
    assert "tool_gaps" in cascade_closure("chat_session")


def test_the_tool_run_rows_of_the_member_go_in_the_bound_org_only() -> None:
    """SBX-4b1 (``agent_sandbox.md`` §7.3, §12.4 decision 10): a
    ``user_tool_runs`` row holds the address of the member. A Delete of a
    chat sets its ``thread_id`` to NULL and keeps it, so no chat cascade takes
    it. The purge deletes each row of hers in the bound org.
    ``test_user_tool_registry.py::test_the_member_purge_deletes_run_rows``
    runs this entry on a real database.

    Mutation: drop the entry, and this and the count dict above fail, and so
    does ``test_every_table_keyed_by_a_member_email_is_in_the_purge``."""
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS
    from gateway.routes.tasks.settings import _BOUND_ORG

    from tests.unit._schema_cascade import cascade_closure

    [rows] = [r for r in _PURGE_DELETES if r.table == "user_tool_runs"]
    assert rows.key == "user_tool_runs"
    assert rows.where == f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"
    assert "user_tool_runs" not in {r.table for r in _PURGE_KEEPS}
    assert "user_tool_runs" not in cascade_closure("chat_session")
