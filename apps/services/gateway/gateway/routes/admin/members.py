"""Org administration — member roster, lifecycle, roles, and per-user access.

Spec: ``project-docs/specs/org_access_control.md`` §6.

The interesting endpoint here is ``GET /admin/members/{email}/access``: it
returns not just *what* the member can reach but *why* — which role granted it,
or which override took it away. An admin who has to simulate the resolution
algorithm in their head to answer "why can Priya still see WhatsApp?" will stop
trusting the model, so provenance is part of the API, not a debugging aid.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import Any

from acb_auth import (
    CAPABILITIES,
    FEATURES,
    EffectiveAccess,
    InvalidPermission,
    UserContext,
    agent_run_permission,
    feature_permission,
    integration_use_permission,
    require_permission,
    validate_permission,
)
from acb_auth.access import (
    mirror_identity_membership,
    mirror_membership_status,
    purge_identity_shadow,
    read_integration_rules,
)
from acb_auth.console_resolve import (
    ConsoleMemberWriteUnavailable,
    forget_signin_answer,
    invite_member_on_console,
    remove_member_on_console,
)
from acb_auth.integration_access import RULE_SOURCE, USE_ALL, USE_PREFIX
from acb_auth.permissions import matched_by
from acb_auth.seat_waiting import drop_waiting, people_waiting
from acb_common.assistant_profile import CLEAR_FOR_MEMBER_SQL_TEMPLATE, mark_changed
from acb_common.settings import get_settings
from fastapi import Depends, HTTPException
from gateway.assistant_summaries import clear_for_member
from gateway.package_host.sharing import OTHERS_SEE_THE_INSTALL
from gateway.routes.admin import _run_as
from gateway.routes.admin._common import (
    PURGE_OUTCOME,
    _iso,
    _load_overrides,
    _log,
    _role_permission_map,
    _tenant_session,
    assert_not_self_demotion,
    assert_not_self_lockout,
    assert_owner_survives,
    find_member,
    get_member,
    get_org_id,
    invalidate_for,
    member_rule_access,
    provision_member,
    record_admin_change,
    require_admin_user,
    resolve_assignable_roles,
    roles_for_user,
    router,
    set_roles,
)

# EM-G11f1b (email_app_master_plan.md §12.3.13.9.2). A purge deletes each
# mailbox of the member, so it tears each one down: the plans and the purge
# rows inside the transaction, and the teardown after the commit.
from gateway.routes.admin.leaver_access import end_access_by_address
from gateway.routes.email.memory_purge import RECORD_MEMBER_PURGES_SQL
from gateway.routes.email.teardown import (
    MEMBER_MAILBOXES_WHERE,
    MemberScope,
    TeardownCounts,
    TeardownPlan,
    finish_teardowns,
    read_teardown_plans,
)

# D63 (H-49). The Projects package owns what a personal tree IS, so the seal
# lives there and this module calls it. Putting the SQL here would be a second
# definition of "somebody's personal tree", and the two would drift the first
# time Areas changed shape.
from gateway.routes.projects.authority import end_person_roles
from gateway.routes.projects.seal import (
    seal_counts,
    seal_personal_tree,
    unseal_personal_tree,
)

# WS-63 PZ-9. The bound tenant of the session, as `/tasks/settings` names it.
# A member has one `user_settings` row for each organization (migration 239),
# so each statement on that table names the org beside RLS, not instead of it.
from gateway.routes.tasks.settings import _BOUND_ORG
from gateway.studio.skills_store import SHARED_WITH_ORG
from pydantic import BaseModel, Field
from sqlalchemy import text

VALID_STATUSES = ("invited", "active", "suspended", "removed")


async def _lock_settings_rows(db: Any, email: str) -> None:
    """Lock the settings rows of every spelling of *email* in ONE order (task 7541).

    It comes before a write that touches more than one of them. A save of the
    member at that moment then waits, and Postgres stops neither of the two."""
    from gateway.routes.shell.prefs import _LOCK_SPELLINGS_SQL

    await db.execute(text(_LOCK_SPELLINGS_SQL.replace("{org}", _BOUND_ORG)), {"uid": email})


async def forget_member_profile(db: Any, email: str) -> None:
    """Forget the member's assistant profile in the bound org (WS-63 PZ-9).

    ONE helper for every door that sets the status to ``removed``: the
    removal body and the lifecycle PATCH. It runs in the caller's session,
    so the clear commits with the status write, or neither does. The
    settings row and its other columns stay, because a removal can be
    reversed. A suspension keeps the profile (``personalization.md`` §7
    point 6). The privacy fence of PZ-9 fails on a status write of
    ``removed`` in a function that does not call this.

    It then moves the member's change count, so the executor reads the
    block again. A read before the commit can cache the old block until
    its TTL. The member has no access by then, so no turn of theirs runs.
    """
    await _lock_settings_rows(db, email)
    await db.execute(
        text(CLEAR_FOR_MEMBER_SQL_TEMPLATE.replace("{org}", _BOUND_ORG)),
        {"email": email},
    )
    # PZ-35: the chat summaries of the member go with the profile.
    await clear_for_member(db, email)
    mark_changed(email)


async def unlink_whatsapp(db: Any, org_id: str, email: str) -> None:
    """Unlink the phone of a member who leaves, in this org (task 7415).

    The owner's rule of 2027-01-01: a member who comes back links the phone
    again, and says yes to the messages again. ONE helper for every door that
    sets the status to ``removed``, for the purge, and for each way back: the
    PATCH here and ``_common.provision_member``. The way back covers a person whom
    an older version removed or purged. A suspension keeps the link.

    It runs in the caller's transaction, BEFORE the write of the member row
    (``people.before_unlink`` says why). Fence:
    ``tests/unit/test_member_remove_whatsapp_r8.py``.
    """
    from gateway.routes.whatsapp_channel.link import unlink_member
    from gateway.team_channels import people

    await people.before_unlink(db, email)
    count = await unlink_member(db, org_id, email)
    if count:
        _log.info("member_whatsapp_unlinked", organization_id=org_id, links=count)


async def drop_team_chat_reads(db: Any, user_id: str) -> None:
    """Take the member off the reader list of each team chat (TC-2a, D271).

    "Only people I name can read." So a member who stops being active loses
    each naming, and a member who comes back must be named again. ONE helper
    for every door that changes the status: the removal body and the
    lifecycle PATCH. A purge deletes the same rows (``team_chat_readers``).

    It runs AFTER the status write, in its transaction, because
    ``store._people`` locks the member row while an admin names the member.
    Fence: ``tests/unit/test_team_chats_r8.py``.
    """
    from gateway.team_channels.store import drop_reader

    await drop_reader(db, user_id)


# ── Models ──────────────────────────────────────────────────────────────────

class MemberEntry(BaseModel):
    email: str
    display_name: str = ""
    avatar_url: str = ""
    status: str = "active"
    roles: list[str] = Field(default_factory=list)
    invited_by: str = ""
    joined_at: str = ""
    last_login_at: str = ""


class WaitingPerson(BaseModel):
    email: str
    waiting_since: str = ""


class WaitingForSeat(BaseModel):
    """Who waits for a seat. ``count`` is the length of ``people``."""

    count: int = 0
    people: list[WaitingPerson] = Field(default_factory=list)


class InviteRequest(BaseModel):
    email: str
    display_name: str = ""
    #: Role slugs to assign. Empty means the seeded default, `member`.
    roles: list[str] = Field(default_factory=list)


class MemberPatch(BaseModel):
    status: str | None = None
    display_name: str | None = None


class RoleAssignment(BaseModel):
    roles: list[str]


class OverrideEntry(BaseModel):
    permission: str
    effect: str          # allow | deny
    reason: str = ""


class OverrideRequest(BaseModel):
    """Full replacement of a member's overrides — PUT semantics.

    Replace rather than merge so the admin UI can send exactly what the
    checkboxes show. A merge API makes "unset this deny" a second verb nobody
    remembers to call.
    """

    overrides: list[OverrideEntry]


# ── Roster ──────────────────────────────────────────────────────────────────

@router.get("/members", summary="List organization members")
async def list_members(
    include_removed: bool = False,
    admin: UserContext = Depends(require_admin_user),
) -> list[MemberEntry]:
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        sql = (
            "SELECT u.id::text AS id, u.email, u.display_name, u.avatar_url, "
            "       u.status, u.invited_by, u.joined_at, u.last_login_at, "
            "       COALESCE("
            "         (SELECT array_agg(r.slug ORDER BY r.rank)"
            "            FROM user_role ur JOIN org_role r ON r.id = ur.role_id"
            "           WHERE ur.user_id = u.id), ARRAY[]::text[]) AS roles "
            "  FROM app_user u "
            " WHERE u.organization_id = CAST(:org AS uuid) "
        )
        if not include_removed:
            sql += " AND u.status <> 'removed' "
        sql += " ORDER BY u.email"
        rows = (await db.execute(text(sql), {"org": org_id})).mappings().all()

    return [
        MemberEntry(
            email=r["email"],
            display_name=r["display_name"] or "",
            avatar_url=r["avatar_url"] or "",
            status=r["status"],
            roles=list(r["roles"] or []),
            invited_by=r["invited_by"] or "",
            joined_at=_iso(r["joined_at"]),
            last_login_at=_iso(r["last_login_at"]),
        )
        for r in rows
    ]


@router.get("/members/waiting", summary="Members who wait for a seat")
async def list_waiting_members(
    admin: UserContext = Depends(require_admin_user),
) -> WaitingForSeat:
    """Who signed in when no seat was free for them (SGN-7,
    ``signin_and_joining.md`` §3.2 and §4.5).

    It reads the tenant plane, because the Console seat overview refuses most
    admins. The floor is the floor of the roster, and each address here is on
    that roster. Off ``SEAT_WAITING_ORGS`` it answers zero.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        rows = await people_waiting(db, org_id=org_id)
    people = [
        WaitingPerson(email=r["email"], waiting_since=_iso(r["waiting_since"]))
        for r in rows
    ]
    return WaitingForSeat(count=len(people), people=people)


def _return_mirror_on() -> bool:
    """The switch ``MEMBER_RETURN_MIRROR_ENABLED`` (tasks 7084 and 7138). Off by default."""
    return get_settings().member_return_mirror_enabled == "true"


async def _end_own_rights(
    db: Any, member: dict[str, Any], *, actor_email: str | None
) -> None:
    """End the rights by name and the teams of this person (task 7138).

    A ``deny`` row stays, because without it the person gets more. A person who
    comes back starts with no team, as a new person does. The first call of
    ``end_lost_run_as`` takes the org lock, so it goes before the write.
    """
    await _run_as.end_lost_run_as(db, member=member["email"], actor_email=actor_email)
    ended = (await db.execute(
        text(
            "DELETE FROM user_permission_override "
            " WHERE user_id = CAST(:uid AS uuid) AND effect = 'allow' "
            "RETURNING permission"
        ),
        {"uid": member["id"]},
    )).scalars().all()
    teams = (await db.execute(
        text(
            "DELETE FROM org_group_member gm USING org_group g "
            " WHERE gm.user_id = CAST(:uid AS uuid) AND g.id = gm.group_id "
            "   AND g.organization_id = "
            "       CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
            "RETURNING g.slug"
        ),
        {"uid": member["id"]},
    )).scalars().all()
    await _run_as.end_lost_run_as(db, member=member["email"], actor_email=actor_email)
    if ended or teams:
        _log.info("member_own_rights_ended", email=member["email"],
                  permissions=sorted(ended), teams=sorted(teams))


async def _return_as_member(
    db: Any, org_id: str, member: dict[str, Any], *, admin: UserContext, status: str
) -> bool:
    """Give a ``removed`` person who comes back the role ``member`` only (task 7138).

    ``member`` is the row before the change, and ``status`` is the new status.
    Answers False, and writes nothing, for anybody else or with the switch off.
    """
    if member["status"] != "removed" or status == "removed" or not _return_mirror_on():
        return False
    role_ids = await resolve_assignable_roles(db, org_id, ["member"], admin)
    await _end_own_rights(db, member, actor_email=admin.email)
    await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
    await set_roles(db, member["id"], role_ids, admin.email)
    await sync_legacy_role(db, member["id"], role_ids)
    await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
    return True


@router.post("/members", summary="Invite a member",
             dependencies=[require_permission("admin:members:invite")])
async def invite_member(
    req: InviteRequest,
    admin: UserContext = Depends(require_admin_user),
) -> MemberEntry:
    """Create (or re-activate) a member row in the `invited` state.

    ⚠️ This docstring used to say *"No email is sent — sign-in is Entra ID SSO"*.
    **Both halves are false** (corrected 2026-08-24, D50): sign-in is Google /
    email OTP through Auth.js, and an invite notification email now exists —
    ``subscription_console.md`` SC-2c, sent by the BFF hop
    ``api/admin/members/invite`` AFTER this route answers 2xx, dark behind
    ``MEMBER_INVITE_EMAIL_ENABLED``. **This route still sends nothing itself**,
    and the mail carries **no token** (D50.1): identity is proven at sign-in, so
    the mail is a notification and not an acceptance event.

    "Inviting" means provisioning the row that turns a verified identity into a
    member with access. Until that row exists, an authenticated stranger resolves
    to no access (``resolve_access`` returns inactive for an unknown email).

    ⚠️ **This alone does not let anybody in.** `invited` is not `active`, and
    `is_active` is `status == "active"` exactly — the invited colleague sees
    the same dead-end screen as a stranger until somebody clicks Activate
    (`PATCH /admin/members/{email}`). That is §2 Step 1b of
    ``colleague_onboarding.md``, and the fact that the runbook did not say so
    is the whole of the 2026-08-04 incident. Approving a *sign-in request*
    does both at once, on purpose.
    """
    email = (req.email or "").strip().lower()

    comes_back = False
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        if _return_mirror_on():
            before = await find_member(db, org_id, email)
            comes_back = before is not None and before["status"] == "removed"
        member, _assigned = await provision_member(
            db, org_id,
            email=email,
            display_name=req.display_name or "",
            roles=req.roles,
            admin=admin,
            status="invited",
        )
        if comes_back:
            # After `provision_member`, which takes the org lock before its write.
            await _end_own_rights(db, member, actor_email=admin.email)
        roles = await roles_for_user(db, member["id"])

    # H6 (WS-29, DARK, D48): mirror the identity shadow AFTER the authoritative
    # `app_user` write is durably committed — the same post-commit posture
    # `update_member`/`remove_member` already use. Moved OUT of `provision_member`
    # (WS-29 H6 orphan-closure): mirroring inside the still-open caller txn meant
    # a caller rollback left a committed shadow orphan. The existence mirror is
    # create-only; the status mirror keeps `org_membership.status` current for the
    # invited→active/reactivate cases. Best-effort, own session, moves no read,
    # `app_user` byte-identical. See `acb_auth.access`.
    await mirror_identity_membership(
        email=member["email"],
        display_name=member.get("display_name") or "",
        org_id=org_id,
        status=member["status"],
    )
    await mirror_membership_status(
        email=member["email"], org_id=org_id, status=member["status"],
    )

    # CP-2f (WS-31, D50.2): mirror the member onto the CUSTOMER CONSOLE — a
    # different plane and a different database from the H6 shadow two calls
    # above, and the one that decides whether this person can ever join.
    #
    # ⚠️ **Why this matters more than it looks.** Until this existed, the
    # Console's ONLY membership writer was `POST /orgs/provision`'s founder
    # INSERT, so an invited colleague never reached the registry: invisible to
    # `GET /me/members`, a 404 at the seat-assign door, and — with sign-in
    # resolve ARMED — `store.deployment_visible_orgs` returned nothing for them,
    # so their first sign-in answered "zero organizations" and the self-serve
    # funnel offered to create them an org OF THEIR OWN. An invite, correctly
    # performed, produced a second tenant.
    #
    # POST-COMMIT, best-effort, own session (an HTTP hop, not a transaction) —
    # the same posture as the two mirrors above and for the same reason: the
    # authoritative `app_user` write has already committed and must stay
    # byte-identical, so a Console outage can never fail an invite that
    # happened. It ships dark by reach: an unwired box raises before any hop, and
    # no live deployment key carries the `member_admin` capability until the
    # owner grants it by hand (customer_console.md §8 gate 8).
    #
    # ⚠️ It supplies `actor_email` = the AUTHENTICATED ADMIN (R11 — never a body
    # field), names NO organization (the Console derives it from
    # placement ∩ membership) and names NO role (the registry's role vocabulary
    # is not the tenant's — D12). See `acb_auth.console_resolve`.
    #
    # Task 7138: a removed person comes back. The removal goes first, in case the
    # Console missed it. The Console accepts a repeat. A removal is an act of
    # ``admin:members:manage``, and this door needs only ``admin:members:invite``.
    if comes_back and admin.has_permission("admin:members:manage"):
        await _mirror_removal_to_console(
            actor_email=admin.email or "", member_email=member["email"],
        )
    elif comes_back:
        _log.info("member_invite_removal_not_repeated", email=email)
    try:
        cc_status, cc_body = await invite_member_on_console(
            actor_email=admin.email or "",
            member_email=member["email"],
            display_name=member.get("display_name") or "",
        )
        if cc_status >= 400:
            # The Console REFUSED the mirror — capability revoked, the actor's
            # registry membership suspended, org suspended, a two-org 409, or
            # field-name drift. Without this line a refusal is silent and the
            # invited colleague quietly falls back into the `console-empty`
            # signup funnel, which is the exact failure CP-2f exists to close.
            # (`ConsoleMemberWriteUnavailable`'s docstring promises the two are
            # distinguishable in a log line; this is the verdict half.)
            _log.warning(
                "member_invite_console_refused",
                email=email, status=cc_status, body=str(cc_body)[:200],
            )
        elif (cc_body.get("created") is False
              and cc_body.get("status") not in ("invited", "active")):
            # The Console kept an existing row in a status that does not
            # match the invite (`suspended`, or a status this gateway does
            # not know). The planes now disagree: the tenant says `invited`
            # and the registry does not, so the person's next sign-in takes
            # no seat. Review round 1, P1-a: a silent 200 here is how that
            # state went unseen.
            _log.warning(
                "member_invite_console_status_mismatch",
                email=email, console_status=cc_body.get("status"),
            )
    except ConsoleMemberWriteUnavailable as exc:
        # The box is unwired, or the Console gave no answer. Logged, never
        # raised: the tenant-plane invite stands.
        _log.warning("member_invite_console_unavailable",
                     email=email, error=str(exc)[:200])
    except Exception as exc:
        # Belt and braces around a best-effort mirror on a shipped write path.
        # `mirror_identity_membership` swallows internally; this client returns
        # verdicts instead, so the swallow lives at the call site. No ruff
        # suppression comment here on purpose: the broad-except rule is not
        # enabled in this repo's config, so a directive would only add an
        # unused-suppression finding.
        _log.warning("member_invite_console_failed",
                     email=email, error=str(exc)[:200])

    if comes_back:
        await forget_signin_answer(member["email"])

    invalidate_for(email)
    _log.info("member_invited", email=email, by=admin.email, roles=roles)
    record_admin_change(admin.email, "org.member_invited", f"user:{email}",
                        roles=roles)
    return MemberEntry(
        email=email,
        display_name=req.display_name or "",
        status="invited",
        roles=roles,
        invited_by=admin.email or "",
    )


@router.patch("/members/{email}", summary="Update a member's status or name",
              dependencies=[require_permission("admin:members:manage")])
async def update_member(
    email: str,
    patch: MemberPatch,
    admin: UserContext = Depends(require_admin_user),
) -> MemberEntry:
    if patch.status is not None and patch.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {list(VALID_STATUSES)}.",
        )

    # Declared before the session, because a display-name-only patch never
    # enters the status branch and both names are read after it, on every path.
    tree_action = "none"
    tree_projects = 0
    reset = False

    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)
        old_status = member["status"]

        # Invariant 4 — nobody locks themselves out. The same helper guards the
        # DELETE below: this route reaches the identical `is_active = False`,
        # and a check written into only one of the two doors is how they came
        # to disagree. Passing `patch.status` unconditionally is what makes a
        # display-name-only patch safe by construction rather than by luck.
        assert_not_self_lockout(admin, member, status=patch.status)

        # Suspending or removing the last owner locks everyone out of admin.
        # Independent of the guard above: this one is about the ORG keeping an
        # owner, and it happens to refuse self-suspension only while there is
        # exactly one.
        if patch.status in ("suspended", "removed"):
            await assert_owner_survives(db, org_id, excluding_user_id=member["id"])

        if patch.status == "removed" and _return_mirror_on():
            # Task 7138: the ONE body of a removal, as at the DELETE door.
            tree_action = "sealed"
            tree_projects = await remove_member_rows(
                db, org_id, member, actor_email=admin.email)
        elif patch.status is not None:
            # SHARE-4: the org lock and an old consent, before the write.
            # SHARE-1d: a removal also takes the app roles. A suspension keeps them.
            if patch.status == "removed":
                await _run_as.end_removed_member(
                    db, member=member["email"], actor_email=admin.email)
            else:
                await _run_as.end_lost_run_as(
                    db, member=member["email"], actor_email=admin.email)
            # Task 7415: a removal and a way back from it unlink the phone.
            if patch.status == "removed" or member["status"] in ("removed", "invited"):
                await unlink_whatsapp(db, org_id, member["email"])
            await db.execute(
                text(
                    "UPDATE app_user SET status = :status, updated_at = now(), "
                    "  joined_at = CASE WHEN :status = 'active' "
                    "                   THEN COALESCE(joined_at, now()) ELSE joined_at END "
                    " WHERE id = CAST(:uid AS uuid)"
                ),
                {"status": patch.status, "uid": member["id"]},
            )
            # D271: a suspension, a removal and the way back each end the
            # naming for a team chat. An active member who stays active keeps it.
            if patch.status != "active" or member["status"] != "active":
                await drop_team_chat_reads(db, member["id"])
            # SGN-7: a paused or a removed member waits for no seat.
            if patch.status in ("suspended", "removed"):
                await drop_waiting(db, org_id=org_id, user_id=member["id"])
            # SHARE-4: the run-as consent ends when the access ends.
            await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
            # WS-63 PZ-9: a removal by PATCH forgets the profile, as the
            # DELETE door does. A suspension keeps it (§7 point 6).
            if patch.status == "removed":
                await forget_member_profile(db, member["email"])
                # WS-64 PJM-6: a removal ends each project role, and a
                # suspension keeps it, as the DELETE door does.
                await end_person_roles(
                    db, org_id, member["email"], actor_email=admin.email)
            # Task 7546: the access by address ends too. The way back covers a
            # person whom an older version removed.
            if "removed" in (patch.status, member["status"]):
                await end_access_by_address(
                    db, org_id, member["email"], actor_email=admin.email)
            # D63 (H-49) — the personal tree follows the member's standing.
            #
            # IN THE SAME TRANSACTION as the status write, deliberately. A
            # status that says "gone" beside a workspace still visible to the
            # whole org is the exact state this decision exists to prevent, and
            # two statements in two transactions can land that way.
            #
            # `suspended` seals as well as `removed`: both mean the person
            # cannot sign in, and D63 is about the WORKSPACE being closed, not
            # about whether the departure is permanent. `active` unseals, which
            # is what makes a suspension reversible without a hand-written
            # UPDATE against production.
            #
            # ⚠️ Unsealing here returns the tree TO ITS OWNER, who is a member
            # again. It is not D63's watched door — that door lets somebody
            # ELSE read a sealed tree, is owner-only and logged, and no route
            # opens it yet.
            if patch.status in ("suspended", "removed"):
                tree_action = "sealed"
                tree_projects = await seal_personal_tree(
                    db, member["email"], org_id)
            elif patch.status == "active":
                tree_action = "unsealed"
                tree_projects = await unseal_personal_tree(
                    db, member["email"], org_id)
            # `invited` falls through on the declared defaults: somebody who
            # has not joined has no tree to close.
            reset = await _return_as_member(
                db, org_id, member, admin=admin, status=patch.status)
        if patch.display_name is not None:
            await db.execute(
                text(
                    "UPDATE app_user SET display_name = :name, updated_at = now() "
                    " WHERE id = CAST(:uid AS uuid)"
                ),
                {"name": patch.display_name, "uid": member["id"]},
            )
        member = await get_member(db, org_id, email)
        roles = await roles_for_user(db, member["id"])

    # H6 slice 3a (WS-29, DARK, D48): keep the RLS-EXEMPT identity shadow's
    # status CURRENT. A suspend / reactivate / activate here mutates
    # `app_user.status`; the create-only slice-1 mirror never touches the
    # existing `org_membership` row, so status would drift stale and the H6 read
    # cutover could admit a suspended member from it. Best-effort, own session,
    # after the authoritative commit — it moves no read and the `app_user` write
    # stays byte-identical. Only on a status change; a display-name-only patch
    # touches nothing. See `acb_auth.access.mirror_membership_status`.
    if patch.status is not None:
        await mirror_membership_status(
            email=member["email"], org_id=org_id, status=member["status"],
        )

    invalidate_for(member["email"])
    # ⚠️ `tree_action` and `tree_projects` ride on BOTH records, not just the
    # log. D63 requires that closing or reopening somebody's workspace is never
    # an invisible act, and `record_admin_change` is the half a human reads.
    _log.info("member_updated", email=member["email"], by=admin.email,
              status=member["status"], tree=tree_action,
              tree_projects=tree_projects)
    record_admin_change(admin.email, "org.member_updated",
                        f"user:{member['email']}", status=member["status"],
                        tree=tree_action, tree_projects=tree_projects,
                        **({"roles": roles} if reset else {}))
    # Task 7138. A removal by this door reaches the Console, as at the DELETE door.
    # A way back sends it first, in case the Console missed it. The Console
    # accepts a repeat, so an extra call is safe.
    if (patch.status is not None and "removed" in (old_status, patch.status)
            and _return_mirror_on()):
        await _mirror_removal_to_console(
            actor_email=admin.email or "", member_email=member["email"],
        )
    # Task 7084. `suspended` counts too: a person can go removed, suspended,
    # active. The Console changes only a `removed` row, so an extra call is safe.
    if (old_status in ("removed", "suspended")
            and patch.status in ("active", "invited")
            and _return_mirror_on()):
        await _mirror_return_to_console(
            actor_email=admin.email or "", member_email=member["email"],
            display_name=member["display_name"] or "",
        )
    return MemberEntry(
        email=member["email"],
        display_name=member["display_name"] or "",
        avatar_url=member["avatar_url"] or "",
        status=member["status"],
        roles=roles,
        invited_by=member["invited_by"] or "",
        joined_at=_iso(member["joined_at"]),
        last_login_at=_iso(member["last_login_at"]),
    )


@router.delete("/members/{email}", summary="Remove a member",
               dependencies=[require_permission("admin:members:manage")])
async def remove_member(
    email: str,
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, str]:
    """Soft-remove: status → `removed`, role assignments dropped.

    The row is kept because ~every user-scoped table in the schema references
    people by email (`apps.owner_email`, `app_audit.user_email`, chat sessions,
    tasks). Hard-deleting the identity would orphan all of it; what
    actually matters for access is that the member resolves to nothing, which
    the `removed` status guarantees.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)
        # Invariant 4, from the same helper the PATCH above calls — this route
        # used to hold its own copy of the comparison, which is precisely why
        # the other door never grew one.
        assert_not_self_lockout(admin, member, status="removed")
        # Invariant 1, the writes and the seal all live in the shared body.
        # The operator door (`routes/operator.py`) calls the same body, so the
        # two doors cannot come to disagree about what a removal IS.
        tree_projects = await remove_member_rows(
            db, org_id, member, actor_email=admin.email)

    # H6 slice 3a (WS-29, DARK, D48): propagate the off-boarding into the
    # RLS-EXEMPT shadow so `org_membership.status` is 'removed' too, or the H6
    # read cutover admits an off-boarded member from a stale row. Best-effort,
    # own session, after the authoritative commit — moves no read, the
    # `app_user` write stays byte-identical. See
    # `acb_auth.access.mirror_membership_status`.
    await mirror_membership_status(
        email=member["email"], org_id=org_id, status="removed",
    )

    invalidate_for(member["email"])
    _log.info("member_removed", email=member["email"], by=admin.email,
              tree="sealed", tree_projects=tree_projects)
    record_admin_change(admin.email, "org.member_removed",
                        f"user:{member['email']}",
                        tree="sealed", tree_projects=tree_projects)
    await _mirror_removal_to_console(
        actor_email=admin.email or "", member_email=member["email"],
    )
    return {"status": "removed", "email": member["email"]}


async def remove_member_rows(
    db: Any, org_id: str, member: dict[str, Any], *, actor_email: str | None
) -> int:
    """The in-transaction body of a removal. Returns the sealed project count.

    ONE copy, two callers: ``DELETE /admin/members/{email}`` above and the
    operator door ``DELETE /internal/operator/organizations/{slug}/members/
    {email}`` (``routes/operator.py``). Each caller opens its own tenant
    session and passes it in, so this function opens nothing and commits
    nothing.

    It holds invariant 1 (:func:`assert_owner_survives`), because both doors
    need it. It does NOT hold invariant 4 (``assert_not_self_lockout``). Only
    the admin door has a caller who is also a member, so that guard stays in
    the admin route, where the door-enumeration test looks for it.

    The row is kept and only its status changes, for the reason the admin
    route's docstring gives. The role grants go, so nothing re-grants access
    if somebody later sets the status back by hand.
    """
    await assert_owner_survives(db, org_id, excluding_user_id=member["id"])

    # SHARE-4 and SHARE-1d: the org lock, then the consents and the app roles of
    # the leaver, before the write.
    await _run_as.end_removed_member(db, member=member["email"], actor_email=actor_email)
    # Task 7415: the phone of the member is linked no more, in this org only.
    await unlink_whatsapp(db, org_id, member["email"])
    await db.execute(
        text("DELETE FROM user_role WHERE user_id = CAST(:uid AS uuid)"),
        {"uid": member["id"]},
    )
    if _return_mirror_on():
        await _end_own_rights(db, member, actor_email=actor_email)
    await db.execute(
        text(
            "UPDATE app_user SET status = 'removed', updated_at = now() "
            " WHERE id = CAST(:uid AS uuid)"
        ),
        {"uid": member["id"]},
    )
    # D271: the member reads no team chat any more, and a new invitation gives
    # none back.
    await drop_team_chat_reads(db, member["id"])
    # SGN-7: a removed member waits for no seat.
    await drop_waiting(db, org_id=org_id, user_id=member["id"])
    # H-375: a send that they scheduled would go out in their name after they
    # left. The job also refuses a member who is not active, so this is the
    # second of two locks (review of #1209, P1).
    await db.execute(
        text(
            "UPDATE email_scheduled_sends SET status = 'cancelled', updated_at = now() "
            " WHERE lower(owner_email) = lower(:email) AND status = 'queued'"
        ),
        {"email": member["email"]},
    )
    # SHARE-4: the run-as consent ends when the access ends.
    await _run_as.end_lost_run_as(db, member=member["email"], actor_email=actor_email)
    # WS-63 PZ-9 (personalization.md §7 point 6): access ended, so the
    # assistant forgets the member at once. The settings row stays.
    await forget_member_profile(db, member["email"])
    # WS-64 PJM-6: an invitation of the same address gives no old project role.
    await end_person_roles(db, org_id, member["email"], actor_email=actor_email)
    # Task 7546: and no old Knowledge space, draft or shared artifact.
    await end_access_by_address(
        db, org_id, member["email"], actor_email=actor_email)
    # D63 (H-49) — the SECOND door, and it reaches the same seal.
    #
    # ⚠️ The remove route's own docstring records why: it "used to hold its
    # own copy of the comparison, which is precisely why the other door never
    # grew one". The seal is written into both doors in the same change for
    # that exact reason. A removal that left the tree open would be the whole
    # defect, and it is the door an admin is most likely to use.
    return await seal_personal_tree(db, member["email"], org_id)


async def _mirror_removal_to_console(*, actor_email: str, member_email: str) -> None:
    """Tell the Customer Console about a committed removal. Never raises.

    POST-COMMIT, best-effort, in its own HTTP hop: the invite mirror's posture
    (``invite_member`` above), for the invite mirror's reason. The tenant-plane
    write has already committed, so a Console outage or refusal must never
    change the route's answer. Every outcome is a log line.

    The Console sets the membership to ``removed`` and releases the person's
    seats, so the seat cap stops counting them. Without it a removed person
    holds a paid seat, and the org's admin cannot free it.

    ⚠️ ``actor_email`` is the AUTHENTICATED ADMIN (R11). The Console derives
    the org from placement and membership, so this names no organization.
    """
    try:
        cc_status, cc_body = await remove_member_on_console(
            actor_email=actor_email, member_email=member_email,
        )
        if cc_status >= 400:
            # A verdict, not an outage: capability missing, the actor not an
            # active registry member, or a self-removal. The planes now
            # disagree, and this line is how anyone finds out.
            _log.warning(
                "member_remove_console_refused",
                email=member_email, status=cc_status, body=str(cc_body)[:200],
            )
        elif cc_body.get("owner_transferred_to"):
            # The removed person was the org's last active registry owner, so
            # the Console made the acting admin the owner in the same
            # transaction (P1-b, the owner's decision of 2026-10-15). A change
            # of who owns the account is never a silent 200.
            _log.warning(
                "member_remove_console_owner_transferred",
                email=member_email,
                new_owner=cc_body.get("owner_transferred_to"),
            )
    except ConsoleMemberWriteUnavailable as exc:
        _log.warning("member_remove_console_unavailable",
                     email=member_email, error=str(exc)[:200])
    except Exception as exc:
        # Belt and braces, as at the invite mirror: an unforeseen exception
        # type must not turn a committed removal into a 500.
        _log.warning("member_remove_console_failed",
                     email=member_email, error=str(exc)[:200])


async def _mirror_return_to_console(
    *, actor_email: str, member_email: str, display_name: str
) -> None:
    """Tell the Console that a person came back (task 7084). Never raises.

    The posture of :func:`_mirror_removal_to_console`, with the call of the
    invitation, so the next sign-in goes as after an invitation. The kept answer
    of an older sign-in goes too. The Console keeps its own ``suspended`` row,
    and the log line says so. A new invitation sends the person again.
    """
    try:
        cc_status, cc_body = await invite_member_on_console(
            actor_email=actor_email, member_email=member_email,
            display_name=display_name,
        )
        if cc_status >= 400:
            _log.warning("member_return_console_refused",
                         email=member_email, status=cc_status, body=str(cc_body)[:200])
        elif cc_body.get("status") not in ("invited", "active"):
            _log.warning("member_return_console_status_mismatch",
                         email=member_email, console_status=cc_body.get("status"))
    except ConsoleMemberWriteUnavailable as exc:
        _log.warning("member_return_console_unavailable",
                     email=member_email, error=str(exc)[:200])
    except Exception as exc:
        _log.warning("member_return_console_failed",
                     email=member_email, error=str(exc)[:200])
    await forget_signin_answer(member_email)


# ── Permanent deletion ──────────────────────────────────────────────────────
#
# The decision this section implements, so it is not re-litigated by whoever
# reads it next: **purge the person, keep their work.** Delete the identity and
# everything that exists only to grant them access or to let the platform act
# as them; leave what they authored readable. Purging their content too was
# considered and rejected — it is unrecoverable, and in this schema it silently
# takes shared artefacts (a room with other participants, an app other people
# use) along with the private ones.
#
# ⚠️ **"Delete the identity" cannot mean "erase the address everywhere."** The
# email address IS the join key across ~50 tables — `apps.owner_email`,
# `pm_tasks.created_by`, `workflows.owner_email`, `app_audit.user_email` — so
# scrubbing it is not a redaction, it is a deletion of the rows it keys. That
# is why nothing here is *anonymised*: an anonymised `owner_email` would not
# hide a person, it would orphan their apps. What a purge deletes is the
# `app_user` row (the org's member record) and every credential, grant, and
# private session keyed to it.

@dataclass(frozen=True)
class _PersonRows:
    """One table's worth of rows that belong to one person.

    ``count_sql`` and ``delete_sql`` are derived from the **same** ``where``
    clause, which is the only reason the counts in the response can be trusted:
    the number reported and the rows destroyed are the same predicate by
    construction, not by two statements that were written to agree.
    """

    #: How the count appears in the API response, and in the UI copy.
    key: str
    table: str
    #: Bound against ``:uid`` (``app_user.id``), ``:email`` (lower-cased
    #: address) and/or ``:actor`` (``user:<address>``, the audit-log form).
    where: str

    @property
    def count_sql(self) -> str:
        return f"SELECT count(*) FROM {self.table} WHERE {self.where}"

    @property
    def delete_sql(self) -> str:
        return f"DELETE FROM {self.table} WHERE {self.where}"


#: What each credential row takes with it, by FKs the schema already declares
#: `ON DELETE CASCADE`. The full closure, direct and transitive flattened
#: together — the distinction between "goes directly" and "goes through
#: `email_messages`" is not one an admin can act on; "these tables lose rows"
#: is.
#:
#: ⚠️ **HAND-MAINTAINED, and therefore stale the moment a migration adds a
#: child.** It is not derived at import time (parsing `infra/postgres/` in a
#: request path would be absurd), so the fence is a test:
#: `test_admin_member_purge.py::test_the_cascade_map_is_the_one_the_schema_declares`
#: re-derives it from the numbered migrations and fails on any drift. When it
#: fails, the map *and* the confirmation copy in the Members page owe an
#: update — on a route whose entire safety argument is "the admin is told the
#: blast radius before clicking", understating it is the wrong direction of
#: error, which is exactly how the first version of this comment named 15 of
#: 20 email tables and put `wa_media` one hop too high.
_CREDENTIAL_CASCADES: dict[str, tuple[str, ...]] = {
    # The whole mirrored mailbox — 19 direct children, 22 with transitives
    # (`crm_auto_lead_cursors` joined in migration 163: the auto-lead epoch
    # cursor is per-mailbox state and goes with the mailbox. `email_insights`
    # joined in migration 231: the Insights facts of the mailbox, EM-T14a).
    # WS-65 SM-1 adds the four tables of a shared mailbox. A member purge
    # reaches a shared row only while its user_id is the leaver, until SM-8
    # leaves a shared row out of the member scope (shared_mailbox.md §4.2).
    # WS-17 SG-2 adds `email_signature_settings`, the signature mode of the
    # mailbox. WS-MIQ MIQ-2 adds `email_attachment_texts`, the stored text of
    # each file. MIQ-9a adds `email_thread_counterparts`, the customer of
    # each thread. Task 6214 adds `email_embedding_bits`, the copy of each mail
    # vector for the search. It hangs off `email_embeddings`. Task 6680 adds
    # `email_own_label_changes`, the notes of our own label writes. It hangs
    # off `email_messages`. Task 599 adds `email_draft_sends`, the claim of a
    # draft send.
    "email_accounts": (
        "crm_auto_lead_cursors",
        "email_actions", "email_ai_drafts", "email_assistant_settings",
        "email_attachment_texts", "email_attachments", "email_cold_senders",
        "email_contacts", "email_draft_sends",
        "email_embedding_bits", "email_embeddings", "email_executed_rules",
        "email_folders", "email_insights", "email_knowledge", "email_learned_patterns",
        "email_mailbox_grants", "email_mailbox_member_prefs", "email_messages",
        "email_newsletters", "email_own_label_changes", "email_rule_guidance",
        "email_rule_patterns", "email_rules", "email_scheduled_sends", "email_send_log", "email_senders",
        "email_signature_settings", "email_sync_log", "email_thread_assignments",
        "email_thread_counterparts", "email_thread_status", "email_voice_profiles",
    ),
    # The whole WhatsApp mirror — 15 direct, 17 with transitives
    # (`wa_media` and `wa_message_embeddings` hang off `wa_messages`).
    # WS-WB WB-1a adds `wa_event`, the event ledger. Only an org number
    # writes it, and an org number has no `user_id`, so a member purge
    # never reaches one.
    "wa_accounts": (
        "wa_ai_drafts", "wa_categories", "wa_chat_avatars", "wa_chat_labels",
        "wa_chat_status", "wa_chats", "wa_commitments", "wa_contacts",
        "wa_event", "wa_group_summaries", "wa_labels", "wa_media",
        "wa_message_embeddings", "wa_messages", "wa_saved_replies",
        "wa_sync_log", "wa_templates",
    ),
    # Nothing, since migration 217 (WS-39 S8 PR 2, 2026-09-23). The account
    # used to cascade the SYNCED half of the retired task store. That store
    # is dropped, and no table left in the schema hangs off this one.
    "task_accounts": (),
}

#: WS-PKG PKG-4 and PKG-5b (package_host.md §5.1 decisions 3 and 5): the
#: member shared this private install with another person. It is the ONE
#: rule of `gateway/package_host/sharing.py`, which the resolve reads too. A
#: grant counts only when its subject is an address, is not the member, and
#: the member made it. So a consent row of a colleague, a grant to an agent
#: and a share by another owner of the app do not keep the install. The rule
#: names no parameter, and the member's own grants never count. So the count,
#: which runs before every delete, and the delete of the installs, which runs
#: after `_PURGE_DELETES` deletes her grants, read the same answer.
_OTHERS_SEE_THE_APP = OTHERS_SEE_THE_INSTALL

#: WS-STU J2d (TOF-4b): a skill that the org shares, the one test of
#: `gateway/studio/skills_store.py`. Its parentheses let the delete side
#: write `NOT` before it, so the delete and the keep split on it alone.
_SHARED_SKILL = SHARED_WITH_ORG

#: **Deleted.** Enumerated from `infra/postgres/` by grepping for every column
#: that names a person — FKs to `app_user(id)` and the email-string columns
#: (`owner_email`, `user_email`, `user_id`, `subject`, `*_by`) — not from
#: memory. Ordered children-before-parent so the statements read as the
#: dependency graph even though every count is taken first.
#:
#: The three credential rows carry `credentials_encrypted NOT NULL` — the live
#: OAuth/API tokens. The credential cannot be deleted without the row, and
#: leaving a departed colleague's tokens in the database is the hole a purge
#: exists to close; `_CREDENTIAL_CASCADES` above is what goes with them. The
#: mirrors are mirrors: the source systems stay authoritative (root AGENTS.md,
#: global constraint 8). The response reports every count so none of it is
#: silent, and the UI names it before the admin confirms.
_PURGE_DELETES: tuple[_PersonRows, ...] = (
    # Access grants keyed to app_user.id. All three declare ON DELETE CASCADE,
    # so deleting the member row would take them anyway — they are deleted
    # explicitly so the counts are real and so the purge does not depend on a
    # cascade a later migration could drop.
    _PersonRows("role_grants", "user_role", "user_id = CAST(:uid AS uuid)"),
    _PersonRows("permission_overrides", "user_permission_override",
                "user_id = CAST(:uid AS uuid)"),
    _PersonRows("group_memberships", "org_group_member",
                "user_id = CAST(:uid AS uuid)"),
    # TC-2a (team_chats.md §3): the team chats that an admin named the member
    # for. The table cascades from `app_user` too. The messages stay, because
    # the history of a group belongs to the org.
    _PersonRows("team_chat_readers", "team_channel_readers",
                "user_id = CAST(:uid AS uuid)"),
    # FO-77 (whatsapp_assistant_channel.md §19.3): the phone and the id of the
    # member that an admin matched. Mira then knows the person no more.
    _PersonRows("team_chat_matches", "team_chat_member_matches",
                "user_id = CAST(:uid AS uuid)"),
    # SGN-7 (signin_and_joining.md §4.5): the member waits for a seat. The
    # table cascades from `app_user` too.
    _PersonRows("seat_waiting", "seat_waiting", "user_id = CAST(:uid AS uuid)"),
    # USG-2 (operator_usage_analytics.md §5.2): the modules that the member had
    # on the screen, by the minute, and the daily totals. Both tables cascade
    # from `app_user` too.
    _PersonRows("usage_minutes", "usage_minute", "user_id = CAST(:uid AS uuid)"),
    _PersonRows("usage_days", "usage_day", "user_id = CAST(:uid AS uuid)"),
    # USG-3 (§5.3): what the box sent of the member to the Console. The forget
    # row stays (`purge_member_rows`), until the Console deleted its copy.
    _PersonRows("usage_push_marks", "usage_push_mark", "user_id = CAST(:uid AS uuid)"),
    _PersonRows("usage_push_members", "usage_push_member", "user_id = CAST(:uid AS uuid)"),
    # Access grants keyed by address. `chat_session_participant.subject` and
    # `app_grants.subject` share one vocabulary (email | group:<slug> | org),
    # so an address matches exactly the person's own rows.
    _PersonRows("room_participations", "chat_session_participant",
                "lower(subject) = :email"),
    _PersonRows("app_grants", "app_grants", "lower(subject) = :email"),
    # A remembered "always allow this app to use this tool" confirm is a
    # standing authorization to act as them, so it goes with the credentials.
    _PersonRows("app_tool_grants", "app_tool_grants",
                "lower(user_email) = :email"),
    # A send that they scheduled (H-375). It would go out in their name after
    # they left, so it goes before the mailbox, and the count is real.
    _PersonRows("scheduled_sends", "email_scheduled_sends",
                "lower(owner_email) = :email"),
    # The leaver's own grants on a shared mailbox (WS-65, D-SM-8). Only the
    # rows whose subject is the address: an `org` or a `group:` grant needs
    # no change, and the shared mailbox itself stays (MEMBER_MAILBOXES_WHERE).
    _PersonRows("mailbox_grants", "email_mailbox_grants", "lower(subject) = :email"),
    # Their own choices for each shared mailbox (sign-off line and the
    # like). The rows are the leaver's alone, and the mailbox stays.
    _PersonRows("mailbox_member_prefs", "email_mailbox_member_prefs", "lower(member_email) = :email"),
    # Credentials.
    # The clause is the teardown's own (EM-G11f1b), so the plans, the purge
    # rows and this delete name one set of mailboxes.
    _PersonRows("email_accounts", "email_accounts", MEMBER_MAILBOXES_WHERE),
    _PersonRows("whatsapp_accounts", "wa_accounts", "lower(user_id) = :email"),
    # The clause names the bound org beside RLS (task 3916). A role that bypasses
    # RLS would else delete the rows of the same address in another org.
    _PersonRows("task_accounts", "task_accounts",
                f"lower(user_id) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-CO CO-11: the member's own rows of THIS organization on each chat,
    # the pins today and the topic of CO-2 later. A row is the member's only,
    # so it goes with the member, on a shared room too, where the room stays.
    # The clause names the bound org beside RLS, as `reminders` does. It runs
    # before `private_chat_sessions`, whose cascade would take only the rows
    # on her private chats. So the count is each row of the member.
    _PersonRows("chat_member_rows", "chat_session_member",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-CO CO-17: the cards that the member approved, one row each, with no
    # card text. The rows are the member's only, so they go with the member.
    # Same clause as the line above, and the same place: before the chats.
    _PersonRows("chat_card_rows", "chat_card_record",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-CO CO-4: the shadow rows of the join match of THIS organization. A
    # row holds codes and ids of the member's own chats, and nobody else's,
    # so it goes with the member. The clause names the bound org beside RLS,
    # as `chat_member_rows` does. It runs before `private_chat_sessions`,
    # whose cascade would take only the rows of her private chats. So the
    # count is each row of the member.
    _PersonRows("chat_join_rows", "chat_join_log",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # Task 7246 (whatsapp_assistant_channel.md §5.3): the phone of the member in
    # THIS organization. Three tables hold the number: the cards that wait for a
    # yes, the log of the messages with Mira, and the link with its consent. The
    # log hangs off the chat by a key that only clears its chat id, so nothing
    # else deletes it. They stand before their parents, as the rest of this list
    # does. A link of the same phone in another org stays.
    _PersonRows("whatsapp_cards", "whatsapp_pending_acts",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    _PersonRows("whatsapp_messages", "whatsapp_bot_messages",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    _PersonRows("whatsapp_links", "whatsapp_member_links",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # Task 7246 (proactive_reach.md §14): the nudges that Metorite sent to the
    # member, with their text, the signals behind them, and the requests that
    # wait to become one. Only the member reads them.
    _PersonRows("nudges", "reach_outbox",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    _PersonRows("nudge_signals", "reach_signal_log",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    _PersonRows("nudge_requests", "reach_requests",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # Task 7546: the stars and the last opening of each artifact of the member.
    _PersonRows("artifact_stars", "artifact_member",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-TOF TOF-2b: the tool failure rows of THIS organization that name the
    # member (``failure_events.member_email``, 30 days of retention). They go
    # with the member. The clause names the bound org beside RLS. The platform
    # tables hold no address and stay.
    _PersonRows("failure_event_rows", "failure_events",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # SBX-1a (agent_sandbox.md §7.4): the tool gaps of the member in THIS
    # organization. The need of a row is text about the member's work, so it
    # goes with the member. The clause names the bound org beside RLS. It runs
    # before `private_chat_sessions`, whose cascade would take only the rows of
    # her private chats. So the count is each row of the member.
    _PersonRows("tool_gaps", "tool_gaps",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # SBX-4b1 (agent_sandbox.md §7.3, §12.4 decision 10): the tool run rows
    # of the member in THIS organization. A row holds her address. A Delete of
    # a chat keeps the row (ON DELETE SET NULL), so no cascade takes it, and
    # this entry deletes each row of hers. The clause names the bound org
    # beside RLS. SBX-7 reviews this rule when credits land.
    _PersonRows("user_tool_runs", "user_tool_runs",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # SBX-2 (agent_sandbox.md §12.2): the run capabilities of the member in
    # THIS organization. A row holds her address and a token hash. The table
    # is RLS-exempt, so the clause must name the bound org. The door already
    # refuses a capability whose member has no seat (step 10). The delete
    # removes the address at once, and does not wait for the daily sweep.
    _PersonRows("sandbox_capabilities", "sandbox_capabilities",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # Their own private conversations. ⚠️ `visibility = 'private'` is
    # load-bearing and is the line the rejected "purge their content too"
    # option would have crossed: a `people`/`org` room they created has OTHER
    # participants, and deleting it cascades `chat_message` — one person's
    # off-boarding would silently take a shared transcript with it. Shared
    # rooms are kept and counted as kept; only their participant row goes.
    _PersonRows("private_chat_sessions", "chat_session",
                "lower(user_id) = :email AND visibility = 'private'"),
    # The knock. A decided request is normally kept as the record of the
    # decision, but a purged person must be a stranger again: leaving an
    # `approved` row for somebody with no `app_user` row means their next
    # sign-in bumps a row the Requests tab never renders (it shows `pending`
    # only) — the invisible lockout §6 exists to end.
    _PersonRows("sign_in_requests", "access_request", "lower(email) = :email"),
    # WS-53 CRM-Q33: the member's own business rules of the CRM. An org rule
    # stays, and `purge_crm_member` takes the address off it.
    _PersonRows("crm_member_rules", "crm_business_rules",
                "scope = 'member' AND lower(member_email) = :email"),
    # WS-CRM CRM-M1: the Change history rows that only the member reads, the
    # changes of a private saved view or of an own business rule. They hold
    # the text of a private view or an own rule, which only the member
    # reads, so they go with the member. This purge deletes the own rules
    # (`crm_member_rules` above) and the private saved views
    # (`crm_private_views` below). An Undo row has the same readers as the
    # row it undoes (`change_log.log_change`), so the `ON DELETE CASCADE` key of
    # `undoes_id` takes only rows that this clause counts too, and no org
    # row goes with them. The clause names
    # the bound org beside RLS, as `reminders` does. The org's rows that the
    # member made stay with the address, as `app_audit` does, because a row
    # never changes (migration 341). They are not counted as kept: the table
    # cascades into itself, so `test_no_keep_clause_survives_a_cascade_on_
    # the_delete_side` takes a keep clause only as the exact complement of
    # this one, and the org's rows are keyed by `actor_email`, not by
    # `private_to`.
    _PersonRows("crm_private_changes", "crm_change_log",
                f"lower(private_to) = :email AND organization_id = {_BOUND_ORG}"),
    # Task 1570 (D175.5, the owner's decision of 2026-11-04): the member's
    # private CRM saved views of THIS organization. Only the owner reads a
    # private view, so a purged member leaves none behind. The Change history
    # rows that only the member reads went with `crm_private_changes` above.
    # A shared view stays with the address. It is not counted as kept, as the
    # org's rows of `crm_change_log` are not. The clause names the bound org
    # beside RLS, as `studio_private_views` does, so the same address in
    # another org keeps its views. No table hangs off `crm_views`, so the
    # count is each row that goes.
    _PersonRows("crm_private_views", "crm_views",
                "NOT shared AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-61 KB-2f: the member's starred Knowledge pages. A star is the
    # member's own shortcut, so it goes with the member. The page stays.
    _PersonRows("knowledge_favorites", "kb_favorites", "lower(member_email) = :email"),
    # WS-66 RM-1 (D114): the member's private reminders of THIS organization.
    # Only the owner reads a reminder, so nobody else could ever close one,
    # and a purged member leaves none behind. The clause names the bound org
    # beside RLS, as `member_settings` does, so the same address in another
    # org keeps its reminders. The ledger, `reminder_events`, goes by its
    # `ON DELETE CASCADE` key to `reminders`. A task that a promote made
    # stays: it is a `pm_tasks` row, and a purge deletes none (D63).
    _PersonRows("reminders", "reminders",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-MDC CC-5a (D-MD-5): the member's focus sessions of THIS organization.
    # Only the member reads their own minutes, so a purged member leaves none
    # behind. The clause names the bound org beside RLS, as `reminders` does,
    # so the same address in another org keeps its sessions. The task stays.
    _PersonRows("focus_sessions", "focus_sessions",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # SW-77a (task 1923, migration 539): the last health report of each box
    # that the member connected in THIS organization. It is telemetry about
    # the member's own machine, so a purged member leaves none behind. The
    # connection row stays (task 1993 sorts it), and its next heartbeat
    # writes a new report. The clause names the bound org, as `reminders` does.
    _PersonRows("box_health", "agent_box_health",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # MCAP-6a: the machines that the member set to "Not in use". A row holds
    # the address, the name of the machine and a time. The org clause keeps the
    # row of the same address in another org.
    _PersonRows("machine_marks", "agent_machine_marks",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # MCAP-6c: the last outage of each machine of the member. A row holds the
    # address, the name of the machine and times. The org clause keeps the row
    # of the same address in another org.
    _PersonRows("machine_outages", "agent_machine_outages",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # CLD-3a: the member's cloud places. A row holds the address and the kind,
    # and no other person reads it. No run points at it. The org clause keeps
    # the row of the same address in another org.
    _PersonRows("cloud_places", "agent_cloud_places",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-BRIEF BR-4: the member's briefs and close-outs of THIS organization.
    # A brief is the member's own text, and only the member reads it, so a
    # purged member leaves none behind. The clause names the bound org beside
    # RLS, as `reminders` does, so the same address in another org keeps its
    # briefs. The claims, `brief_claims`, go by their `ON DELETE CASCADE`
    # key to `brief_runs`.
    _PersonRows("brief_runs", "brief_runs",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-TOF TOF-3a (F12a): the runs of a skill that the member made in THIS
    # organization: live turns, tests and repair proposals. A row holds codes,
    # names and a hash, and it is the member's own record, so it goes with the
    # member. The clause names the bound org beside RLS, as `studio_skills`
    # does. It runs before `studio_skills`, whose cascade takes the runs of a
    # deleted skill. So the count is each row of the member.
    _PersonRows("studio_skill_runs", "studio_skill_runs",
                f"lower(created_by) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-STU F1 and J2d (TOF-4b): the member's AI Studio skills of THIS
    # organization that the org does not share. Only the owner reads such a
    # skill, so a purged member leaves none behind: a private skill, and a
    # skill with only a pending or a rejected ask. The clause names the bound
    # org beside RLS, as `brief_runs` does, so the same address in another
    # org keeps its skills. The versions, `studio_skill_versions`, go by
    # their `ON DELETE CASCADE` key to `studio_skills`. A skill that the org
    # shares stays with the address: see `studio_shared_skills` below.
    _PersonRows("studio_skills", "studio_skills",
                f"NOT {_SHARED_SKILL} AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-STU AF-10a: the member's private saved views of THIS organization.
    # Only the owner reads a private view, so a purged member leaves none
    # behind. The clause names the bound org beside RLS, as `studio_skills`
    # does. A shared view stays with the address: see `studio_shared_views`
    # below.
    _PersonRows("studio_private_views", "studio_saved_views",
                "NOT shared AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-STU C23c (task 3349): the member's favourite codes of THIS
    # organization. Only the member reads a favourite, so a purged member
    # leaves none behind. The code list stays with the org. The clause names
    # the bound org beside RLS, as `studio_private_views` does, so the same
    # address in another org keeps its favourites.
    _PersonRows("studio_code_favourites", "studio_code_favourites",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-PKG PKG-4 (package_host.md §5.1 decision 5): the member's private
    # installs of THIS organization that nobody else sees. `scope_subject` is
    # the owner's address on a private install, and the CHECK
    # `package_install_private_installer` (324) makes the owner its
    # installer. A share with named people stays private (decision 3), and
    # the resolve shows the install to each grantee. So an install of an app
    # that the member shared stays: see `shared_private_app_installs` below.
    # The contributions, `package_contribution`, go by their
    # `ON DELETE CASCADE` key to `package_install`. A group or an org install
    # that the member made stays: see `shared_app_installs` below.
    _PersonRows("private_app_installs", "package_install",
                "scope_kind = 'private' AND lower(scope_subject) = :email"
                f" AND organization_id = {_BOUND_ORG}"
                f" AND NOT {_OTHERS_SEE_THE_APP}"),
    # WS-WEB WEB-10: the member's goal records of THIS organization. A goal
    # is private to its member, and only the member reads it, so a purged
    # member leaves none behind. The clause names the bound org beside RLS,
    # as `studio_skills` does, so the same address in another org keeps its
    # goals. No table hangs off `goal_records`.
    _PersonRows("goal_records", "goal_records",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-63 PZ-9 (personalization.md §7 point 6): the member's settings row
    # of THIS organization, and with it the assistant profile. The row is the
    # member's own preferences, so the whole row goes. A member has one row
    # for each organization, so the clause names the bound org, and the row
    # of another organization stays.
    _PersonRows("member_settings", "user_settings",
                f"lower(user_id) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-66 PN-1: the member's web push devices of THIS organization. A row
    # left behind would keep a push going to the leaver's browser. The
    # clause names the bound org, as the settings row does, so the devices of
    # the same address in another organization stay.
    _PersonRows("push_devices", "push_subscriptions",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-CAL CE-4 (D138): the member's calendar entries of THIS organization,
    # the events they made and the copies of their own provider calendar.
    # Only the owner changes an entry, so nobody else could ever delete one.
    # The clause names the bound org, as `reminders` does. The attendee rows
    # of these entries go by their `ON DELETE CASCADE` key. ⚠️ This row runs
    # before any connection delete of the purge (`purge_knowledge_member`
    # runs after the list), because `calendar_entries.connection_id` has NO
    # cascade (migration 331).
    _PersonRows("calendar_entries", "calendar_entries",
                f"lower(owner_email) = :email AND organization_id = {_BOUND_ORG}"),
    # The member's own rows on the entries of colleagues: their seat, RSVP
    # and lead time. The entry stays with its owner. The clause leaves out
    # the rows on the member's own entries, which the cascade above deletes,
    # so the two counts never count one row twice.
    _PersonRows("calendar_attendances", "calendar_entry_attendees",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG} "
                "AND NOT EXISTS (SELECT 1 FROM calendar_entries AS e "
                "WHERE e.id = calendar_entry_attendees.entry_id "
                "AND lower(e.owner_email) = :email)"),
    # WS-STU I8b-1a: the member's asks of an admin for a connection, in THIS
    # organization. An ask is the member's own, and it waits on nothing after
    # the member goes. The clause names the bound org beside RLS, as
    # `goal_records` does. A `broken` row names no member, so it stays.
    _PersonRows("connection_asks", "integration_attention",
                "kind = 'ask' AND lower(member_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-CO CO-2a (D163.2): the member's private topics of THIS organization.
    # Only the owner reads a member topic, so a purged member leaves none
    # behind. A company topic names no owner, so it stays. The clause names
    # the bound org beside RLS, as `connection_asks` does. No table hangs off
    # `chat_topic` in CO-2a.
    _PersonRows("chat_topics", "chat_topic",
                "scope = 'member' AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # Task 3435 (chat_run_continuity.md §4.12.4 item 1): the chat cards that
    # asked the member, in THIS organization. A row holds the card, the
    # member's answer and, with RESUME, the arguments of a call. Only the
    # member who was asked may answer a card, so a row waits on nothing after
    # the member goes. The table has no key to `chat_session`, so the delete
    # of the private chats above takes none of these rows. The clause names
    # the bound org beside RLS, as `connection_asks` does. No table hangs off
    # `chat_pending_ask`.
    _PersonRows("chat_pending_asks", "chat_pending_ask",
                f"lower(actor_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-PZ MM-1 (personalization.md §19.4): the acts of the member in THIS
    # organization. The act record is the member's own, and a habit reads it,
    # so it goes with the member. The clause names the bound org beside RLS,
    # as `connection_asks` does. No table hangs off `member_action`.
    _PersonRows("member_actions", "member_action",
                f"lower(member_email) = :email AND organization_id = {_BOUND_ORG}"),
    # The identity itself. LAST.
    _PersonRows("member_record", "app_user", "id = CAST(:uid AS uuid)"),
)

#: **Kept**, and counted so the admin sees what survived rather than inferring
#: it. The first three are the audit trail: **an audit trail that disappears
#: when you delete the person is not an audit trail**, and `app_audit` says so
#: in its own schema — it carries `app_id UUID` with *no* FK, commented "audit
#: survives hard delete". The rest is authored work, kept per the decision
#: above. Nothing in this table is anonymised; see the section header for why.
#:
#: ⚠️ **A KEEP clause must exclude every row the delete side cascades away.**
#: "Kept" is a claim about rows that are still there when the transaction
#: commits, not about rows this list did not name — and a table can be
#: emptied by a cascade three entries up. `shared_rooms` carries
#: `visibility <> 'private'` for that reason. (The two task-store entries
#: carried `account_id IS NULL` for the same one, until migration 217 dropped
#: that store. D63 still holds: a purge deletes no `pm_tasks` row.) It is a structural fence, not a
#: convention: `test_no_keep_clause_survives_a_cascade_on_the_delete_side`
#: re-derives the cascade graph from the migrations and fails on any KEEP
#: clause inside the blast radius that is not the exact complement of a
#: matching DELETE clause.
_PURGE_KEEPS: tuple[_PersonRows, ...] = (
    _PersonRows("audit_entries", "app_audit", "lower(user_email) = :email"),
    _PersonRows("audit_events", "audit_event", "lower(actor) = :actor"),
    _PersonRows("agent_runs", "agent_run", "lower(user_id) = :email"),
    _PersonRows("shared_rooms", "chat_session",
                "lower(user_id) = :email AND visibility <> 'private'"),
    _PersonRows("apps", "apps", "lower(owner_email) = :email"),
    _PersonRows("workflows", "workflows", "lower(owner_email) = :email"),
    _PersonRows("meetings", "meeting", "lower(owner_email) = :email"),
    # WS-61 KB-5a: the edits that the assistant proposed for the member. A
    # proposal is authored work about a company page, as the member's pages
    # are, and a decided one is the record of who proposed and who accepted.
    # A pending one stays for a writer of the space to decide. KB-5c expires
    # it after 14 days. Kept whole, so the table is on one side only.
    _PersonRows("knowledge_proposals", "kb_page_proposals",
                "lower(proposer_email) = :email"),
    # WS-55 SW-10a (external_agent_access.md §12.6): the strands of the
    # member's agent runs, the nudges and the recovery records of the sweep.
    # Kept and counted, not deleted: a strand is part of the record of its
    # run, the run stays, and a purge deletes no `pm_` row (D63,
    # `test_the_purge_names_no_task_table_and_deletes_no_pm_row`). Kept
    # whole, so the table is on one side only.
    _PersonRows("agent_run_strands", "pm_agent_run_strands",
                "lower(member_email) = :email"),
    # Task 7546: the ledger of the agent runs that an assignment of the member
    # started. It is part of the record of its run, so it stays too (D63).
    _PersonRows("agent_dispatch_runs", "pm_agent_dispatch_runs",
                "lower(member) = :email"),
    # FORGE-3 (task 5956, metorite_forge.md §4.4): the start orders that the
    # member gave to a machine. Kept and counted, not deleted: an order is
    # part of the record of its run, the run stays, and a purge deletes no
    # `pm_` row (D63). Kept whole, so the table is on one side only.
    _PersonRows("agent_run_starts", "pm_agent_run_starts",
                "lower(member_email) = :email"),
    # FORGE-W8 (task 6065, metorite_forge.md §11.6a): the marks that say the
    # member saw an ended agent run. Kept and counted, not deleted: a purge
    # deletes no `pm_` row (D63), and a mark names one run that stays. Kept
    # whole, so the table is on one side only.
    _PersonRows("agent_run_seen", "pm_agent_run_seen",
                "lower(member_email) = :email"),
    # WS-39 SP-1 (project_management_app.md §13.2a): the member's review
    # minutes in the capacity snapshot of a started cycle. Kept and counted,
    # not deleted: a cycle's capacity snapshot is part of the record of the
    # cycle, no UPDATE may change it, and a purge deletes no `pm_` row (D63).
    # Kept whole, so the table is on one side only.
    _PersonRows("cycle_capacity", "pm_cycle_capacity",
                "lower(member_email) = :email"),
    # WS-PKG PKG-4 (package_host.md §5.1 decision 5): the group and org
    # installs that the member made. Other people use them, so they stay, as
    # a shared room does. `scope_kind <> 'private'` is load-bearing: it is the
    # complement of the private rows' `scope_kind = 'private'`, so no install
    # is counted on both sides. The clauses name different person columns,
    # because a private install belongs to its `scope_subject` and a shared
    # one to its `installed_by`.
    _PersonRows("shared_app_installs", "package_install",
                "scope_kind <> 'private' AND lower(installed_by) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-PKG PKG-4 (decisions 3 and 5): the member's private installs of an
    # app that the member shared with named people. Each grantee sees the
    # install, so it stays and is counted. The clause is the delete side's
    # `private_app_installs` with `EXISTS` for `NOT EXISTS`, so the two split
    # the member's private installs with no overlap and no gap.
    _PersonRows("shared_private_app_installs", "package_install",
                "scope_kind = 'private' AND lower(scope_subject) = :email"
                f" AND organization_id = {_BOUND_ORG}"
                f" AND {_OTHERS_SEE_THE_APP}"),
    # WS-STU AF-10a (D63): the shared saved views that the member made. Every
    # member who reads the app reads them, so they stay with the address, as
    # a shared room does. The clause is the delete side's
    # `studio_private_views` with `shared` for `NOT shared`, so the two split
    # the member's views with no overlap and no gap.
    _PersonRows("studio_shared_views", "studio_saved_views",
                "shared AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # WS-STU J2d (TOF-4b, the orchestrator's decision of 2026-11-19): the
    # skills of the member that the org shares. A holder approved a version,
    # and each member of the org loads it, so the skill stays with the org
    # and keeps the address, as a shared view does. Known limit: only the raw
    # DELETE share route unshares it. No surface lists the id of an approved
    # skill, and the chat unshare sends the owner-only read first (J2d).
    # The clause is the delete side's `studio_skills` with no `NOT`, so the
    # two split the member's skills with no overlap and no gap.
    _PersonRows("studio_shared_skills", "studio_skills",
                f"{_SHARED_SKILL} AND lower(owner_email) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
    # CRX 9c (task 6151): the targets of the member, in this organization. A
    # target is a figure of the plan of the company, so it keeps the address,
    # as a deal that the member owns does. The owner decides before the flip of
    # `CRM_TARGETS_ORGS` whether a purge deletes them (`crm_complete.md` §8).
    _PersonRows("crm_member_targets", "crm_targets",
                f"lower(owner_email) = :email AND organization_id = {_BOUND_ORG}"),
    # WS-39 LOG-3 (project_management_app.md §3.8a.11): the changes of shared
    # projects that the member made, and of their tasks. LOG-5 adds the policies,
    # the rules and the stand-ins. A row goes after one year. `NOT is_private`
    # is in the clause, because a role that bypasses RLS ignores the policy that
    # hides private rows, and an admin may not learn that they exist.
    _PersonRows("project_changes", "pm_change_log",
                "NOT is_private AND lower(actor) = :email"
                f" AND organization_id = {_BOUND_ORG}"),
)


def _purge_params(rows: _PersonRows, *, uid: str, email: str) -> dict[str, Any]:
    """Bind only the placeholders this clause actually names."""
    params: dict[str, Any] = {}
    if ":uid" in rows.where:
        params["uid"] = uid
    if ":email" in rows.where:
        params["email"] = email
    if ":actor" in rows.where:
        # How `record_admin_change` writes an actor, so the count matches the
        # rows this package itself appends.
        params["actor"] = f"user:{email}"
    return params


class PurgeResult(BaseModel):
    """What a purge actually did, per table.

    A destructive action that answers ``{"status": "ok"}`` is unauditable: the
    admin has no way to tell a purge that removed three sessions and a live
    OAuth token from one that matched nothing. Both halves are reported —
    `deleted` because it is irreversible, `kept` because "your audit trail and
    their apps are still there" is the reassurance that makes the irreversible
    half safe to click.
    """

    status: str = PURGE_OUTCOME
    email: str
    deleted: dict[str, int]
    kept: dict[str, int]
    #: EM-G11f1b, additive. The mailboxes that the teardown planned, the ones
    #: that finished before the answer, and the ones that continue after it.
    mailboxes: TeardownCounts = Field(default_factory=TeardownCounts)


@router.delete("/members/{email}/purge",
               summary="Permanently delete a member",
               dependencies=[require_permission("admin:members:manage")])
async def purge_member(
    email: str,
    admin: UserContext = Depends(require_admin_user),
) -> PurgeResult:
    """Hard delete: the identity, every credential and grant, in one transaction.

    A **second, harder action beside** ``DELETE /admin/members/{email}``, not a
    flag on it. Remove stays exactly what it was and its reasoning stands: the
    `app_user` row is kept because the rest of the schema refers to people by
    address, and what matters for access is that the member resolves to
    nothing. This route is for the other question — "delete them" — and it
    answers it by destroying the identity rather than by parking it.

    **The guards are the same two the other doors use.** Invariant 4 through
    :func:`assert_not_self_lockout` (this is its most destructive door, and a
    fourth private copy of the comparison is exactly how the first two came to
    disagree), then invariant 1 through :func:`assert_owner_survives` — purging
    the last owner is not a recoverable mistake, it is a permanently ownerless
    org.

    **One transaction.** Every statement runs on one session, committed once —
    by ``_tenant_session``, on clean exit of the block, and only then. A
    half-purge that deleted the credentials but left
    the member active is worse than either outcome, and a half-purge that
    deleted the member row but left an OAuth token behind is worse still.

    **The audit entry is written before the commit.** ``acb_audit.record`` opens
    its own session, so it is not inside this transaction and survives a
    rollback. The trade-off is deliberate and this way round: an audit line for
    a purge that then failed is a false positive an admin can reconcile against
    a roster that still shows the person; a completed purge with no audit line
    is unreconcilable, because every row that could have told you who it was
    is gone.

    ⚠️ **"The audit entry survives a rollback" is true. "A completed purge
    always leaves an audit row" is NOT** — and only the first of those is a
    property of this function. ``acb_audit.log.record`` wraps its write in
    ``except Exception`` and merely logs ``audit.persist_failed``, so an audit
    DB that is down turns the call into a no-op and the purge still commits.
    That is the right default for every other caller (a webhook must not 5xx
    over an audit write) and it is deliberately not overridden here, because
    refusing the purge would leave the credentials in place — but it means the
    only *guaranteed* record of a purge is the ``member_purged`` log line.
    Recorded rather than fixed: making one caller strict is a change to
    ``acb_audit``'s contract, not to this route.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)

        # Invariant 4, from the shared helper — same rule, fourth door. The
        # outcome name is not an `app_user.status`; the helper's rule is
        # "anything that is not `active`", which is what lets a door that
        # DELETES the row be covered by the sentence written for ones that
        # UPDATE it.
        assert_not_self_lockout(admin, member, status=PURGE_OUTCOME)
        # Invariant 1, the counts, the deletes and the pre-commit audit entry
        # all live in the shared body. The operator door calls the same body.
        knowledge_revokes: list[Any] = []
        deleted, kept, plans = await purge_member_rows(
            db, org_id, member, actor_email=admin.email,
            knowledge_revokes=knowledge_revokes,
        )

    addr = (member["email"] or "").strip().lower()

    # H6 (WS-29, DARK, D48) orphan-closure: the authoritative purge above deletes
    # `app_user` but NOT the RLS-EXEMPT shadow, so without this a purged ACTIVE
    # member left an active `org_membership` ORPHAN (no `app_user`) that reconcile
    # 183 can never fix (it joins `app_user`) and the H6 read cutover would
    # wrong-ADMIT. Deletes ONLY the org's `org_membership` row — the GLOBAL
    # `user_identity` is NEVER touched (deleting it on the last membership was a
    # check-then-cascade cross-tenant erasure race; a membership-less identity is
    # harmless and re-used on re-join — see `purge_identity_shadow`). Best-effort,
    # own session, AFTER the irreversible purge committed, so a failed shadow
    # delete can never roll the purge back.
    await purge_identity_shadow(email=addr, org_id=org_id)

    invalidate_for(member["email"])
    _log.info("member_purged", email=member["email"], by=admin.email,
              deleted=deleted, kept=kept)
    # The registry has no hard delete. A purged person is a `removed`
    # membership there, with every seat released, which is what the seat cap
    # needs. Post-commit and best-effort, as at Remove.
    await _mirror_removal_to_console(
        actor_email=admin.email or "", member_email=member["email"],
    )
    # EM-G11f1b: the mailboxes went with the commit, so tear each one down
    # now, with the session block closed. Stop each sync loop, remove the
    # filters, revoke the grant, drop the Graph subscription and the Redis
    # keys. It goes LAST (fix round 1): its wait can last 60 s, and a stop of
    # the process in that wait must not lose the log line or the mirror.
    mailboxes = await finish_teardowns(
        org_id, plans, open_session=partial(_tenant_session, org_id),
        stop_loops=True, bump_owners=False)

    # WS-61 KC-1a (review P1): the Google revokes of the leaver's Drive, after
    # the email teardown. Its check ran with the Drive rows already gone, so
    # an address that a Gmail plan covers is left to it: one grant, one revoke.
    from gateway.routes.knowledge import sources as kb_sources

    await kb_sources.finish_purge_revokes(
        org_id, knowledge_revokes,
        gmail_addresses={p.email_address or "" for p in plans if p.provider == "gmail"})
    return PurgeResult(email=member["email"], deleted=deleted, kept=kept,
                       mailboxes=mailboxes)


async def purge_crm_member(db: Any, org_id: str, email: str) -> None:
    """The CRM half of a purge (WS-53 CRM-Q33 fix round 1). The address
    leaves each org rule (``rules.scrub_member``), and the cursor row of the
    questions (``questions.purge_member_state``): the member's proposals go,
    and the record of who set an answer keeps no address. The address leaves
    each pin of a saved funnel (``saved_funnels.scrub_member``, CRX 5e). Then the member's
    CRM keys leave tenant Redis (``questions.forget_member_keys``), best
    effort. The SQL runs in the caller's transaction."""
    from gateway.routes.crm import questions as crm_questions
    from gateway.routes.crm import rules as crm_rules
    from gateway.routes.crm import saved_funnels

    await crm_rules.scrub_member(db, str(org_id), email)
    await saved_funnels.scrub_member(db, str(org_id), email)
    await crm_questions.purge_member_state(db, str(org_id), email)
    await crm_questions.forget_member_keys(str(org_id), email)


async def purge_knowledge_member(db: Any, org_id: str, email: str) -> list[Any]:
    """The Knowledge half of a purge (WS-61 KB-9a, KC-1a). The address leaves the
    ``askers`` and the ``dismissed_by`` of each gap (``gaps.scrub_member``).
    The gap and its count stay. Each member-scope Knowledge source of the
    member goes with its token, its tree and its connection row
    (``sources.purge_member_sources``, ``knowledge_curation.md`` §19). The SQL
    runs in the caller's transaction. Returns the Google revokes owed after
    the commit (``sources.finish_purge_revokes``)."""
    from gateway.routes.knowledge import gaps as kb_gaps
    from gateway.routes.knowledge import sources as kb_sources

    await kb_gaps.scrub_member(db, str(org_id), email)
    return await kb_sources.purge_member_sources(db, str(org_id), email)


#: WS-STU B6b. Why the audit row of a clear of ``run_as`` by a purge exists.
RUN_AS_PURGE_REASON = "member_purged"


def run_as_purger(actor_email: str | None) -> str:
    """The stamp of a clear of ``run_as`` by a purge (WS-STU B6b).

    The admin door passes the address of the admin, and the stamp is that
    address in lower case. The operator door passes ``operator``, which is no
    address, so the stamp is ``system:operator``. The store takes a
    ``system:`` actor for a clear only (``store._run_as_setter``)."""
    actor = (actor_email or "").strip().lower()
    if "@" in actor:
        return actor
    return f"system:{actor or 'purge'}"


async def purge_package_run_as(db: Any, email: str, actor_email: str | None) -> int:
    """The Studio half of a purge (WS-STU B6b). Each install of the bound org
    whose ``run_as`` or ``role_map`` names *email* is cleared in one update
    (``package_host/store.clear_run_as_of``). A map that changed writes one
    ``package.roles`` row, with counts only (SHARE-1d).
    Each clear of the name writes one ``app_audit`` row (op ``package.run_as``) with the
    shape of the route ``PUT /studio/packages/{id}/install/run-as``. The row
    names the install, the old member (``was``) and the actor. The SQL runs in
    the caller's transaction, so a refused purge clears nothing. Answers the
    number of installs that it cleared.

    The same address in another org stays, because each read names the bound
    org. An install that names another member stays. A ``run_as_set_by`` that
    names the leaver on such an install stays too (D63)."""
    from gateway.package_host import store as host_store
    from gateway.routes.apps._common import record_app_audit_in

    by = run_as_purger(actor_email)
    cleared = await host_store.clear_run_as_of(db, member=email, set_by=by)
    for one in cleared:
        # The audit rows commit with the clear, or neither does.
        await _run_as.record_roles_cleared(db, one, by)
        if one.was is None:
            continue
        await record_app_audit_in(
            db, app_id=one.app_id, user_email=by, kind="action", app_version=one.version,
            detail={"op": "package.run_as", "scope_kind": one.scope_kind,
                    "scope": one.scope_subject, "install_id": one.install_id,
                    "run_as": None, "was": one.was, "reason": RUN_AS_PURGE_REASON})
    return len(cleared)


async def purge_member_rows(
    db: Any,
    org_id: str,
    member: dict[str, Any],
    *,
    actor_email: str | None,
    knowledge_revokes: list[Any] | None = None,
) -> tuple[dict[str, int], dict[str, int], list[TeardownPlan]]:
    """The in-transaction body of a purge. Returns ``(deleted, kept, plans)``.

    WS-61 KC-1a (review P1): the member's Knowledge sources go in this
    transaction too. Their pending Google revokes are added to
    *knowledge_revokes* when the caller passes a list. Each door passes one
    and hands it to ``sources.finish_purge_revokes`` AFTER
    ``finish_teardowns``.

    ONE copy, two callers: ``DELETE /admin/members/{email}/purge`` above and
    the operator door with ``mode=purge`` (``routes/operator.py``). Each caller
    opens its own tenant session and passes it in. This function opens
    nothing and commits nothing, so the whole purge stays one transaction,
    the caller's.

    It holds invariant 1 (:func:`assert_owner_survives`). Unlike a removal,
    a purge cannot be undone by re-inviting: the org would have no owner and
    no row to promote back. Invariant 4 stays in the admin route, for the
    reason :func:`remove_member_rows` gives.

    ``actor_email`` names who did it on the audit entry, which this function
    writes BEFORE the caller's commit (the admin route's docstring says why).

    EM-G11f1b (``email_app_master_plan.md`` §12.3.13.9.2): before the first
    statement of ``_PURGE_DELETES``, it reads the teardown plan of each
    mailbox of the member and writes one ``email_mailbox_purges`` row for
    each, in one set-based statement. Both commit with the deletes, or
    neither does. The caller passes ``plans`` to ``finish_teardowns`` after
    its session block exits. A refusal of invariant 1 raises before the
    read, so it reaches no provider and stops no loop. More than
    ``TEARDOWN_MAX_MAILBOXES`` mailboxes raise a 409 before any delete.

    ACC-1 fix round 1 (``integrations_console.md`` §3.9.2): the FIRST
    statement takes the member's address off each integration access rule of
    the org, under the row lock of the org (``_common.ORG_RULE_LOCKS``). It is
    first because the lock must come before each row lock of the deletes
    below. A refusal after it rolls it back with the rest. This body is the
    one place that deletes an ``app_user`` row of a live org. The org purge
    (``acb_auth.offboard``) deletes the org row, and the rules go with it.

    WS-STU B6b: after invariant 1, each install of the org whose ``run_as``
    names the member is cleared (:func:`purge_package_run_as`). Its org lock
    of ``package_install`` comes AFTER the lock of the first statement, so
    the order of the two locks is the same in each purge. WS-STU SHARE-1d: the
    same update takes the member out of each ``role_map``.
    """
    from gateway.routes.admin.integration_access import scrub_member_rules

    addr = (member["email"] or "").strip().lower()
    uid = member["id"]

    await scrub_member_rules(db, org_id, addr)
    await assert_owner_survives(db, org_id, excluding_user_id=member["id"])
    # WS-STU B6b: no install of this org runs as the leaver any more, and
    # SHARE-1d: no role map names them. It comes
    # after the scrub, so the org rule lock stays the first lock.
    await purge_package_run_as(db, addr, actor_email)
    # Task 7246: the links go in the deletes below. This ends what they outvote,
    # and it takes the lock of a code that a member asks for at the same moment.
    await unlink_whatsapp(db, org_id, addr)

    # EM-G11f1b: the plans, then the purge rows, before any delete. The
    # cascade of `email_accounts` deletes the filter ids, and the purge row
    # must commit with the delete that owes it.
    plans = await read_teardown_plans(db, MemberScope(addr))
    await db.execute(text(RECORD_MEMBER_PURGES_SQL), {"email": addr})
    # USG-3 (operator_usage_analytics.md §5.3): the Console must forget the
    # member too, when the box ever sent a row. It reads the evidence, so it
    # comes before the deletes. It comes after the plans, because more than the
    # cap of mailboxes refuses the purge before any write.
    # The lock order for the usage rows: the lock of the totals job, then
    # `app_user` (FOR UPDATE), then the deletes of the usage rows below. The
    # push job also takes `app_user` before the usage rows.
    from gateway import usage_push
    await usage_push.record_forget(db, uid, addr)

    # Count everything BEFORE anything is deleted — including the kept
    # side, which is the half that makes the report legible.
    deleted: dict[str, int] = {}
    for rows in _PURGE_DELETES:
        result = await db.execute(
            text(rows.count_sql), _purge_params(rows, uid=uid, email=addr)
        )
        deleted[rows.key] = int(result.scalar() or 0)
    kept: dict[str, int] = {}
    for rows in _PURGE_KEEPS:
        result = await db.execute(
            text(rows.count_sql), _purge_params(rows, uid=uid, email=addr)
        )
        kept[rows.key] = int(result.scalar() or 0)

    # EM-G11f1b, fix round 1. A mailbox that the member connected after the
    # plan read goes with the delete, and it has no plan, so nothing revokes
    # its grant. The line says so. It names counts and no address.
    if deleted.get("email_accounts", 0) > len(plans):
        _log.warning("email.teardown.unplanned_mailbox",
                     planned=len(plans), deleted=deleted["email_accounts"])

    # Task 7541: the deletes take each spelling of the settings row, and the rows
    # of ``reach_outbox`` before it. A save of the member takes the settings first.
    # The lock comes late, so a save waits only for the deletes.
    await _lock_settings_rows(db, addr)
    for rows in _PURGE_DELETES:
        if rows.key == "nudges":
            # Task 7531: no nudge of the member starts after this
            # (``outbox.STILL_HERE``), and one that runs now commits first. So the
            # deletes take each row. It comes after the usage rows, because the hourly
            # job holds those first and then needs the key of the member.
            await db.execute(text("SELECT 1 FROM app_user WHERE id = CAST(:uid AS uuid) "
                                  f"AND organization_id = {_BOUND_ORG} FOR UPDATE"),
                             {"uid": uid})
        await db.execute(
            text(rows.delete_sql), _purge_params(rows, uid=uid, email=addr)
        )
    # WS-63 PZ-33a: the private chats went above, with their summaries. A
    # shared room of the member stays, so its summary is cleared here, in
    # this transaction, through the one module of the column.
    await clear_for_member(db, addr)

    # WS-64 PJM-6: their roles on the company's projects. The tasks and the
    # personal tree stay (D63).
    deleted["project_grants"] = await end_person_roles(
        db, org_id, addr, actor_email=actor_email)
    # Task 7546: the access by address in Knowledge and on shared artifacts.
    deleted.update(await end_access_by_address(
        db, org_id, addr, actor_email=actor_email))

    # WS-53 CRM-Q33: the member's address in the CRM state that no delete
    # above reaches, in this transaction, and the member's CRM keys.
    await purge_crm_member(db, org_id, addr)
    # Task 3639: the cached habits of the member hold the addresses of their
    # acts, so a purge clears them at once, best effort, as the CRM keys do.
    from acb_common import member_habits

    await member_habits.forget_member(str(org_id), addr)
    # WS-61 KB-9a: the member's address in the Knowledge gaps. KC-1a: the
    # member's Drive sources, with their token and their tree.
    revokes = await purge_knowledge_member(db, org_id, addr)
    # WS-CAL CE-10: the member's calendar connections go AFTER their entries
    # (the list above), because calendar_entries.connection_id has no cascade.
    from gateway.calendar_sync.connections import purge_calendar_member
    await purge_calendar_member(db, org_id, addr)
    # WS-DATA DATA-2a: the member's datasets, with their rows, through the one
    # writer of the dataset store. It reads no flag.
    from gateway.datasets import store as datasets_store
    await datasets_store.purge_member(db, org_id, addr)
    # TC-2a (team_chats.md §3): each import of a team chat that the member made
    # stays, with its messages, and it names the member no more. The readers
    # went above (`team_chat_readers`).
    from gateway.team_channels import ingest as team_chats
    await team_chats.forget_importer(db, addr)
    # TC-WA-1 (team_chats.md §7.12.4 item 13): the device of the org and each
    # link of a group stay, and they name the member no more. The member row
    # goes last, and its key would clear them too.
    from gateway.team_channels import wa_link
    await wa_link.forget_member(db, uid)
    # FO-77: the matches and the guests that this member set stay.
    from gateway.team_channels import people as team_chat_people
    await team_chat_people.forget_member(db, uid)
    if knowledge_revokes is not None:
        knowledge_revokes.extend(revokes)
    # WS-63 PZ-9: the settings row went above, so the executor must read the
    # member's block again (`forget_member_profile` says why this is early).
    mark_changed(addr)

    # Before the commit, on its own connection — see the admin route's
    # docstring.
    # Task 2221: the org of this purge. The operator door binds no tenant.
    record_admin_change(actor_email, "org.member_purged", f"user:{addr}",
                        organization_id=org_id, deleted=deleted, kept=kept)
    return deleted, kept, plans


# ── Role assignment ─────────────────────────────────────────────────────────
#
# The two helpers this section used to define — `_resolve_assignable_roles` and
# `_set_roles` — now live in `_common.py` as `resolve_assignable_roles` /
# `set_roles`. They enforce invariant 2 ("nobody grants above themselves") and
# are shared by BOTH provisioning callers via `provision_member`, so the leaf is
# their home; a second copy is a second place for the invariant to be missed.

async def sync_legacy_role(
    db: Any, user_id: str, role_ids: list[tuple[str, str]]
) -> None:
    """Keep the legacy coarse ``app_user.role`` column truthful (spec §7).

    ``require_role()`` and any route not yet on the role model read it. The
    role write of ``PUT /admin/members/{email}/roles`` and the operator
    make-owner door (task 6438) both call it after ``set_roles``, so the two
    doors cannot disagree on the column.
    """
    legacy = "executive" if any(
        s in ("owner", "admin") for _rid, s in role_ids
    ) else "employee"
    await db.execute(
        text(
            "UPDATE app_user SET role = :role, updated_at = now() "
            " WHERE id = CAST(:uid AS uuid)"
        ),
        {"role": legacy, "uid": user_id},
    )


@router.put("/members/{email}/roles", summary="Set a member's roles",
            dependencies=[require_permission("admin:members:manage")])
async def set_member_roles(
    email: str,
    req: RoleAssignment,
    admin: UserContext = Depends(require_admin_user),
) -> MemberEntry:
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)
        role_ids = await resolve_assignable_roles(db, org_id, req.roles, admin)

        # Invariant 4, third door: this route never touches `status`, so
        # `assert_not_self_lockout` cannot see it — yet demoting yourself out
        # of `admin:members:manage` is the same lockout, and the floor for
        # undoing it is the permission you just gave up. Runs before invariant
        # 1 so the caller hears the true reason: "assign another owner first"
        # invites them to do exactly that and then hit the real wall.
        await assert_not_self_demotion(db, admin, member, role_ids=role_ids)

        # Demoting the last owner is the same lockout as removing them.
        if "owner" not in req.roles:
            await assert_owner_survives(db, org_id, excluding_user_id=member["id"])

        # SHARE-4: the org lock and an old consent, before the write.
        await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
        await set_roles(db, member["id"], role_ids, admin.email)
        await sync_legacy_role(db, member["id"], role_ids)
        # SHARE-4: the run-as consent ends when the access ends.
        await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
        roles = await roles_for_user(db, member["id"])

    invalidate_for(member["email"])
    _log.info("member_roles_set", email=member["email"], by=admin.email, roles=roles)
    record_admin_change(admin.email, "org.member_roles_set",
                        f"user:{member['email']}", roles=roles)
    return MemberEntry(
        email=member["email"],
        display_name=member["display_name"] or "",
        status=member["status"],
        roles=roles,
    )


# ── Per-user access + overrides ─────────────────────────────────────────────

# `_load_overrides` and `_role_permission_map` live in `_common` (ACC-3), so
# `my_integrations.py` reads the same rows. They are imported above under the
# same names.


def _agent_names() -> list[str]:
    """Registered agent names, static + dynamic. Best-effort.

    Imported lazily: the admin package must not fail to load because the agent
    registry is unavailable — an access screen that 500s is worse than one
    that shows only feature toggles.
    """
    try:
        from gateway.routes.agent import (  # noqa: PLC0415
            _AGENT_REGISTRY,
            _load_dynamic_agents,
        )

        names = {a["name"] for a in _AGENT_REGISTRY}
        try:
            names |= {a["name"] for a in _load_dynamic_agents()}
        except Exception:  # noqa: BLE001
            pass
        return sorted(names)
    except Exception:  # noqa: BLE001
        return []


def _integration_names() -> list[str]:
    """Registered integration service names. Best-effort.

    Lazily imported for the same reason as the agent registry: an access
    screen that 500s because one registry is unavailable is worse than one
    showing fewer rows.
    """
    try:
        from acb_skills.integrations import list_registered  # noqa: PLC0415

        return sorted(list_registered())
    except Exception:  # noqa: BLE001
        return []


def _explain(
    access: EffectiveAccess, permission: str, role_perms: dict[str, list[str]]
) -> dict[str, Any]:
    """Resolve one permission and name what decided it."""
    decision = access.decide(permission)
    via_role = ""
    if decision.source == "role" and decision.pattern:
        # Name the role that contributed the deciding pattern, so the UI can
        # say "granted by role member" rather than "granted by feature:chat".
        for slug, perms in role_perms.items():
            if decision.pattern in perms:
                via_role = slug
                break
    return {
        "permission": permission,
        "allowed": decision.allowed,
        "source": decision.source,
        "pattern": decision.pattern or "",
        "via_role": via_role,
    }


def _explain_ruled(
    base: EffectiveAccess, ruled: EffectiveAccess, permission: str,
    role_perms: dict[str, list[str]], *, all_refused: bool,
) -> dict[str, Any]:
    """:func:`_explain` after the integration rules (ACC-1).

    A permission that the member's roles and overrides allow and a rule
    refuses shows the source ``integration-rule``, so the cause is named.
    """
    out = _explain(ruled, permission, role_perms)
    if not out["allowed"] and base.has(permission):
        out["source"] = RULE_SOURCE
        out["via_role"] = ""
        out["pattern"] = USE_ALL if all_refused else (
            permission if permission.startswith(USE_PREFIX) else USE_ALL
        )
    return out


@router.get("/members/{email}/access", summary="Resolved access for one member")
async def get_member_access(
    email: str,
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    """The member's effective access, with provenance for every decision.

    ACC-1: the integration rules of the org apply here as in the resolver,
    through the same function (``acb_auth.integration_access.narrow``), in
    the one step ``_common.member_rule_access`` (ACC-3). The
    list of integrations holds each ruled service too, so an MCP server or an
    API connection with a rule shows here.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)
        roles = await roles_for_user(db, member["id"])
        role_perms = await _role_permission_map(db, member["id"])
        overrides = await _load_overrides(db, member["id"])
        rules = await read_integration_rules(db, org_id, member["id"])

    # ACC-3: the one base-and-narrow step, shared with `GET /auth/me/integrations`.
    base, narrowed = member_rule_access(
        role_perms, overrides, roles=roles,
        is_active=member["status"] == "active", email=member["email"], rules=rules,
    )
    access = narrowed.access
    explain = partial(
        _explain_ruled, base, access, role_perms=role_perms,
        all_refused=narrowed.all_refused,
    )

    return {
        "email": member["email"],
        "display_name": member["display_name"] or "",
        "status": member["status"],
        "roles": roles,
        # The member's own grants and overrides. A rule shows on its row below.
        "granted": sorted(base.granted),
        "denied": sorted(base.denied),
        "features": [
            explain(feature_permission(f)) | {"slug": f}
            for f in FEATURES
        ],
        "capabilities": [
            explain(c) for c in CAPABILITIES
        ],
        "agents": [
            explain(agent_run_permission(n)) | {"name": n}
            for n in _agent_names()
        ],
        # Which third-party services an agent may use ON THIS MEMBER'S BEHALF.
        # Separate from `integrations:manage` (adding/rotating the credentials),
        # which appears under capabilities.
        "integrations": [
            explain(integration_use_permission(s)) | {"name": s}
            for s in sorted(set(_integration_names()) | narrowed.ruled)
        ],
        "overrides": [
            {
                "permission": o["permission"],
                "effect": o["effect"],
                "reason": o["reason"] or "",
                "set_by": o["set_by"] or "",
                "set_at": _iso(o["set_at"]),
            }
            for o in overrides
        ],
    }


@router.put("/members/{email}/overrides", summary="Replace a member's overrides",
            dependencies=[require_permission("admin:access:manage")])
async def set_member_overrides(
    email: str,
    req: OverrideRequest,
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    """Replace the member's allow/deny overrides wholesale.

    This is the endpoint behind "no WhatsApp, no app creator, but these two
    agents": deny ``feature:whatsapp`` and ``feature:build.apps``, allow
    ``agents:run:<name>``.
    """
    cleaned: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for entry in req.overrides:
        if entry.effect not in ("allow", "deny"):
            raise HTTPException(
                status_code=400,
                detail=f"effect must be 'allow' or 'deny', got '{entry.effect}'.",
            )
        try:
            perm = validate_permission(entry.permission)
        except InvalidPermission as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if perm in seen:
            raise HTTPException(
                status_code=400,
                detail=f"Duplicate override for '{perm}' — one effect per permission.",
            )
        seen.add(perm)
        cleaned.append((perm, entry.effect, entry.reason or ""))

    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        member = await get_member(db, org_id, email)

        # An owner who denies themselves admin cannot undo it from the UI.
        if (member["email"] or "").lower() == (admin.email or "").lower():
            self_denied = [
                p for p, effect, _ in cleaned
                if effect == "deny" and matched_by([p], "admin:access:manage")
            ]
            if self_denied:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "This would revoke your own access management "
                        "permission. Ask another admin to make this change."
                    ),
                )

        # SHARE-4: the org lock and an old consent, before the write.
        await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)
        await db.execute(
            text(
                "DELETE FROM user_permission_override WHERE user_id = CAST(:uid AS uuid)"
            ),
            {"uid": member["id"]},
        )
        for perm, effect, reason in cleaned:
            await db.execute(
                text(
                    # H6 slice 4 (D48) DUAL-WRITE: shadow `user_identity_id` via
                    # the lower(email) bridge so migration 184's column stays
                    # current. app_user.id stays authoritative; READS user_identity.
                    "INSERT INTO user_permission_override "
                    "  (user_id, permission, effect, reason, set_by, user_identity_id) "
                    "VALUES (CAST(:uid AS uuid), :perm, :effect, :reason, :by, "
                    "        (SELECT ui.id FROM user_identity ui "
                    "           JOIN app_user au ON lower(au.email) = lower(ui.email) "
                    "          WHERE au.id = CAST(:uid AS uuid)))"
                ),
                {"uid": member["id"], "perm": perm, "effect": effect,
                 "reason": reason, "by": admin.email},
            )
        # SHARE-4: the run-as consent ends when the access ends.
        await _run_as.end_lost_run_as(db, member=member["email"], actor_email=admin.email)

    invalidate_for(member["email"])
    _log.info("member_overrides_set", email=member["email"], by=admin.email,
              count=len(cleaned))
    # The overrides themselves, not just the count: "who lost WhatsApp and
    # when" is the question this record exists to answer.
    record_admin_change(admin.email, "org.member_overrides_set",
                        f"user:{member['email']}",
                        overrides=[{"permission": p, "effect": e, "reason": r}
                                   for p, e, r in cleaned])
    return await get_member_access(member["email"], admin)  # type: ignore[arg-type]


@router.get("/members/{email}/seal-preview",
            summary="What off-boarding this member would seal")
async def get_seal_preview(
    email: str,
    admin: UserContext = Depends(require_admin_user),
) -> dict[str, Any]:
    """The D63 split, in numbers, BEFORE the click.

    D63's last requirement, and it is quoted rather than paraphrased because
    the wording carries the policy: *"The deactivation dialog must state the
    split in numbers before the click"* — ``"14 tasks — 3 handed over, 11
    sealed, not deleted; later access is recorded"``. **A policy nobody is told
    about at the moment it applies is one they discover by being surprised.**

    A READ, and only a read. It seals nothing, and a caller who never presses
    the button changes nothing by asking. That is why it sits on
    ``require_admin_user`` (``admin:members:read``) rather than the manage
    permission the write doors carry: an admin who may look at the roster may
    know what off-boarding would cost, and making them hold the destructive
    permission to see the warning would be backwards.

    ⚠️ **``handed_over`` is normally 0, and that is correct.**
    ``assert_move_keeps_privacy`` and ``assert_assignable_here`` both refuse to
    create a task in a personal tree assigned to somebody else, so only rows
    predating those guards can carry it. Measured on production 2026-09-23: 2
    tasks in 1 personal tree, 0 of them cross-assigned. The dialog should say
    "0 handed over" plainly rather than hide the line — a zero here is the
    reassuring answer, not a missing one.
    """
    async with _tenant_session() as db:
        org_id = await get_org_id(db, admin)
        # Resolves the member first, so an unknown address 404s here rather
        # than returning a tidy row of zeros that reads as "nothing to lose".
        member = await get_member(db, org_id, email)
        counts = await seal_counts(db, member["email"], org_id)

    return {
        "email": member["email"],
        "status": member["status"],
        **counts,
        # Stated by the SERVER, so the dialog cannot soften it. D63 is explicit
        # that the tree is "retained, invisible, NEVER deleted", and the
        # sentence a person reads at the moment of the act is the only place
        # that promise does any work.
        "deleted": False,
        "reversible": True,
    }
