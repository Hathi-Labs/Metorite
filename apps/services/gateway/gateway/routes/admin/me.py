"""``GET /auth/me`` — the caller's own identity and effective access.

Separate router (no ``/admin`` prefix, no admin permission) because every
signed-in member needs this: it is what the Control Plane filters the sidebar
and guards routes with. Asking for your own access is not an administrative
action.

It returns *resolved outcomes* — a list of allowed feature slugs and runnable
agents — rather than raw permission patterns for the client to evaluate. Two
implementations of the matching rule (one Python, one TypeScript) is one
implementation too many; the server decides and the client renders.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_auth import (
    UserContext,
    get_current_user,
    identity_has_no_org,
    identity_read_failed,
)
from acb_auth.access import PersonReadFailed, read_person_row
from acb_auth.landing import landing_is_on
from acb_auth.permissions import CAPABILITIES
from acb_common import get_logger
from acb_common.app_manifests.shell_manifest import load_vocabulary
from acb_common.chat_continue_flag import (
    move_allowed,
    move_offer_allowed,
    new_chat_items_allowed,
)
from acb_common.guide_flags import guide_allowed
from acb_common.maps_flag import maps_on, place_on, route_on
from acb_common.studio_flags import code_first_on, file_upload_on
from acb_memory import artifacts as artifacts_registry
from fastapi import APIRouter, Body, Depends, HTTPException
from gateway.agent_lenses_flag import agent_lenses_allowed
from gateway.app_home_flag import app_home_allowed
from gateway.chat_session_member import pin_allowed
from gateway.chat_topic import topics_allowed
from gateway.integrations_catalog_flag import integrations_catalog_allowed
from gateway.membership import lacks_membership
from gateway.module_runs import module_runs_allowed
from gateway.package_host.flags import package_host_allowed
from gateway.routes.admin._common import (
    _tenant_session,
    get_org_id,
    member_usage_allowed,
)
from gateway.routes.studio.flags import (
    art_allowed,
    logo_allowed,
    screen_click_writes_allowed,
    skill_offer_allowed,
    studio_allowed,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)

me_router = APIRouter(prefix="/auth", tags=["auth"])

_log = get_logger("gateway.auth.me")


async def _catalog_slugs(db: Any) -> list[str]:
    """Every feature slug the DATABASE knows about, in catalog order.

    ``feature_catalog`` is the registry — 130's own header says so: *"the nav-pane
    registry the admin UI renders from, so adding a pane is a seeded row, not a
    code change in the gateway AND the frontend."* ``FEATURES`` is a mirror of it
    kept in code for the places that cannot reach a database.

    Reading the catalog here is what stops a stale mirror from hiding a pane.
    ``allowed_features()`` iterates ``FEATURES`` alone, so a slug seeded by a
    migration but missing from the deployed ``acb_auth`` is invisible to the
    sidebar even for a caller holding ``*`` — the pane simply is not there, with
    no error anywhere to explain it.
    """
    from sqlalchemy import text

    rows = (await db.execute(
        text("SELECT slug FROM feature_catalog ORDER BY category, sort_order"),
    )).fetchall()
    return [r.slug for r in rows if getattr(r, "slug", None)]


def _every_feature(_slug: str) -> bool:
    """The ``can_use`` that :func:`_install_slugs` gives the resolve.

    Step 3 of the resolve drops a claim whose feature the viewer lacks. Then
    the slug could not reach ``features_denied``. So the resolve keeps every
    claim that the viewer sees, and :func:`resolve_features` splits the slugs
    by the access set, as it does for a system slug. This grants nothing.
    """
    return True


async def _install_slugs(db: Any, user: UserContext) -> list[str]:
    """The feature slugs of the installs that the viewer sees (WS-PKG PKG-7).

    ``package_host.md`` §10, the PKG-7 row. The org is the bound tenant of
    the session, and the viewer is ``user.email``, never request input (R5).

    While ``PACKAGE_HOST_ORGS`` leaves the org out, this answers ``[]`` and
    runs no statement. So the body of ``/auth/me`` stays as it was.

    It fails closed. The resolve runs in a savepoint, and an error gives
    ``[]`` and a log line, never a 500. ``install_feature_slugs`` drops a
    slug that is not text or that breaks the grammar of a permission.
    """
    if not package_host_allowed(user.organization_id):
        return []
    from gateway.package_host import resolve as _resolve

    try:
        async with db.begin_nested():
            body = await _resolve.resolve_for(
                db, viewer=user.email or "", can_use=_every_feature)
        return _resolve.install_feature_slugs(body)
    except Exception as exc:
        _log.warning("auth.me.install_features_failed", error=type(exc).__name__)
        return []


async def _joined_at(db: Any, email: str) -> str | None:
    """The time the member joined the bound organization, or None (THEME-1).

    It is ``COALESCE(app_user.joined_at, app_user.created_at)`` of the session
    member. ``created_at`` is the time of the invite for an invited member.
    ``joined_at`` (migration 130) is the time of the activation, so it wins.
    A row with no ``joined_at`` falls back to ``created_at``. ``app_user`` is
    under FORCE RLS, and this runs in the tenant session, so the row is the
    member's row in THIS organization. The email comes from the session,
    never from request input (R5).

    The client keys the default colour mode on it
    (``workbench/control_plane/src/lib/theme/defaultMode.ts``). A member who
    joined before the cut-over keeps dark, and a new member gets light.

    It fails to None: the read runs in a savepoint, and an error gives None
    and a log line, never a 500. None keeps the old default, dark.
    """
    if not email:
        return None
    from sqlalchemy import text

    try:
        async with db.begin_nested():
            row = (
                await db.execute(
                    text(
                        "SELECT COALESCE(joined_at, created_at) AS joined "
                        "  FROM app_user "
                        " WHERE lower(email) = lower(:e) "
                        " ORDER BY created_at LIMIT 1"
                    ),
                    {"e": email},
                )
            ).first()
        at = row[0] if row else None
    except Exception as exc:
        _log.warning("auth.me.joined_at_failed", error=type(exc).__name__)
        return None
    return at.isoformat() if isinstance(at, datetime) else None


#: The day of the visit stamp is a calendar day in India, the day of the
#: usage report (``usage.REPORT_TZ``). ``test_org_usage_sql.py`` holds the
#: two equal.
VISIT_TZ = "Asia/Kolkata"

#: The one write of ``GET /auth/me`` (ORG-USAGE-3b, task 6313). It sets
#: ``app_user.last_active_at`` of the session member, in the org of the
#: session. The last clause matches no row when the stamp falls on today in
#: India already, so a member gets one write each India day at most. A load
#: that matches no row takes no row lock and writes nothing.
VISIT_SQL = """
UPDATE app_user
   SET last_active_at = now()
 WHERE organization_id = CAST(:org AS uuid)
   AND lower(email) = lower(:e)
   AND status = 'active'
   AND (last_active_at IS NULL
        OR last_active_at < (date_trunc('day', now() AT TIME ZONE CAST(:tz AS text))
                             AT TIME ZONE CAST(:tz AS text)))
"""


async def _stamp_visit(db: Any, org_id: str, user: UserContext) -> bool:
    """Stamp the visit of the session member, once each India day (ORG-USAGE-3b).

    ``launch_surface.md`` §12.8, ORG-USAGE-3 item 3. The usage report reads
    the stamp as last active (``usage.LAST_ACTIVE_SQL``).

    * It writes only when ``MEMBER_USAGE_ORGS`` holds the org of the session.
      Off the flag, no statement runs.
    * The org and the email come from the session, never from request input
      (R5). The write runs in the caller's tenant session, so FORCE RLS binds
      it too. It adds no connection site and no Redis key.
    * It writes only for access that is active. A suspended member reads
      ``/auth/me`` and gets no stamp.
    * It writes only for a human request. A signed agent call
      (``user.agent``), a sandbox call (``user.sandbox``) and a dispatched
      run (``user.run_agent``) get no stamp. A workflow agent node and a
      WhatsApp bot run carry no marker here, so they can still stamp the
      member they run for (§12.8, a known limit).
    * ``org_membership.last_active_at`` stays as it is: D120 owns that table.

    It fails to False: the write runs in a savepoint, and an error gives a log
    line, never a 500 and never a change to the answer of ``/auth/me``.
    Returns True when a row changed.
    """
    email = str(user.email or "").strip()
    if not org_id or "@" not in email or not user.access.is_active:
        return False
    # An agent acts FOR the member, and the member did not visit. §12.3 keeps
    # a bot run out of the counts, and the stamp follows it, so a watch never
    # keeps an idle member "active". Three agent paths reach this route: a
    # signed agent call (branch 0, ``agent``), a sandbox call (``sandbox``)
    # and a dispatched Projects run (branch 1a, ``run_agent``). Plain reads,
    # so a renamed field fails loudly in the tests.
    if user.agent is not None or user.sandbox is not None or user.run_agent:
        return False
    if not member_usage_allowed(user.organization_id):
        return False
    from sqlalchemy import text

    try:
        async with db.begin_nested():
            result = await db.execute(
                text(VISIT_SQL), {"org": org_id, "e": email, "tz": VISIT_TZ},
            )
        return bool(result.rowcount)
    except Exception as exc:
        _log.warning("auth.me.visit_stamp_failed", error=type(exc).__name__)
        return False


def resolve_features(
    access: Any, catalog: list[str], installed: list[str] | None = None,
) -> dict[str, list[Any]]:
    """Split every known feature into what this caller may reach and what they
    may not, naming the permission each absent one needs.

    **The union, not one or the other.** The catalog can carry a slug the code
    has never heard of (a pane added by migration); the code can carry one the
    database has not been seeded with yet (a fresh box mid-deploy). Taking
    either alone loses a real pane, and the failure looks identical both ways:
    nothing renders and nothing says why.

    **This grants nothing.** The gate is ``require_feature_router`` on each
    router, which asks ``access.has("feature:<slug>")`` directly and does not
    consult either list. Everything here is a *report* about that same
    decision — so widening the report can only stop the UI hiding a pane the
    API would already have served.

    ``denied`` is what makes the failure legible: "Projects needs
    `feature:projects`" is something a person can act on. A pane that silently
    is not there is something they can only guess at.

    **The third source (WS-PKG PKG-7).** ``installed`` holds the slugs that
    the installs of the viewer declare (:func:`_install_slugs`). They come
    after the catalog and the code list. The same access set splits them, so
    a ``*`` or ``feature:*`` holder sees each one in ``features``, and a
    guest sees it in ``features_denied``.
    """
    from acb_auth.permissions import FEATURES, feature_permission

    known: list[str] = []
    for slug in [*catalog, *FEATURES, *(installed or ())]:
        if slug and slug not in known:
            known.append(slug)

    allowed = [s for s in known if access.has(feature_permission(s))]
    denied = [
        {"slug": s, "permission": feature_permission(s)}
        for s in known
        if s not in set(allowed)
    ]
    return {"features": allowed, "features_denied": denied}


def _agent_names() -> list[str]:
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

async def _registry_projection(db, org_id: str) -> dict[str, str | None]:
    """What the REGISTRY last said about this organization. Display only.

    ``registry_status`` (migration 177) and ``registry_trial_ends_at`` (199) are
    cached by the sign-in resolve, so the app can tell an admin *"Trial — 12
    days left"* instead of leaving them to discover their commercial state on
    the day something stops working (CP-2j).

    ⚠️ **Neither is a gate, and nothing may make one of them.** Access is the
    access set this endpoint already returns, resolved per call at the gateway.
    A second gate keyed on a CACHED status — or worse, on a cached DATE — is how
    a stale row or a clock skew locks out a customer who is paying.

    ⚠️ **Its own try/except, and that is the point.** These columns are NEWER
    than this endpoint. Folded into the organization SELECT above, a box whose
    ladder has not reached 199 raised, the caller's broad handler set
    ``organization = {}``, and every member lost their org's slug and display
    name — a banner's optional data taking out the identity beside it. R6 says
    old code meets new schema, and this is the other direction: new code meeting
    an old schema degrades to silence, which is exactly what an absent projection
    means anyway.
    """
    from sqlalchemy import text  # noqa: PLC0415

    try:
        row = (
            await db.execute(
                text(
                    "SELECT registry_status, registry_trial_ends_at "
                    "  FROM organization WHERE id = CAST(:id AS uuid)"
                ),
                {"id": org_id},
            )
        ).mappings().first()
        if not row:
            return {}
        # ⚠️ The row READ is inside the guard, not just the query. An old
        # schema can fail either way round — the SELECT can raise, or a row can
        # come back without the columns — and a guard that covered only the
        # first would still take the caller's whole organization block down.
        deadline = row["registry_trial_ends_at"]
        return {
            "registry_status": row["registry_status"],
            "trial_ends_at": (
                deadline.isoformat() if deadline is not None else None
            ),
        }
    except Exception:  # noqa: BLE001
        return {}



#: The person-row statuses that each have a screen of their own
#: (``signin_and_joining.md`` §3.5). ``active`` is none of them.
_STATES_WITH_A_SCREEN = frozenset({"invited", "suspended", "removed"})


async def _membership_state(
    user: UserContext, no_membership: bool,
) -> tuple[str | None, str | None]:
    """``(state, company name)`` of a person whom no company admits (SGN-2).

    ``signin_and_joining.md`` §4.1. The state is ``none``, ``invited``,
    ``suspended`` or ``removed``. It is None for an active member, and also
    while ``SIGNIN_LANDING_ENABLED`` is off, where no statement runs.

    It asks on two conditions, because the identity leg has two forms. With
    ``IDENTITY_CUTOVER`` on, a paused person resolves to no organization. With
    it off, that person has an organization and access that is not active.

    The address is the session's, never request input (R11). The row is the
    one that the landing reads. The Console is not asked, so no seat moves.
    A failed read of the name gives None, and the screen then says "your
    company".

    Raises:
        HTTPException: 503, when the row of a person with no company could not
            be read. A paused person must not read "create a company" then.
    """
    email = user.email or ""
    if "@" not in email or not landing_is_on():
        return None, None
    if user.access.is_active and not no_membership:
        return None, None
    try:
        person = await read_person_row(email)
    except PersonReadFailed as exc:
        _log.warning("auth.me.membership_state_failed", error=str(exc)[:200])
        if no_membership:
            raise HTTPException(
                status_code=503, detail="unavailable", headers={"Retry-After": "2"},
            ) from exc
        return None, None
    if person is None:
        return ("none" if no_membership else None), None
    if person.status not in _STATES_WITH_A_SCREEN:
        return None, None
    from sqlalchemy import text

    company: str | None = None
    try:
        async with _tenant_session(person.org_id) as db:
            company = (
                await db.execute(
                    text(
                        "SELECT display_name FROM organization "
                        " WHERE id = CAST(:id AS uuid)"
                    ),
                    {"id": person.org_id},
                )
            ).scalar_one_or_none()
    except Exception as exc:
        _log.warning("auth.me.membership_company_failed", error=type(exc).__name__)
    return person.status, (company or "").strip() or None


@me_router.get("/me", summary="Current user's identity and effective access")
async def get_me(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    access = user.access

    # Task 6025: the workbench shows "not a member of any company" on
    # `no_membership` below, and that screen replaces the whole app. So an
    # unread directory must never look like it. 503 means "keep what you have".
    # A bug of ours that drops the organization of a real member must not look
    # like it either, so it needs the fact of the identity read.
    lacks = lacks_membership(user)
    if lacks and identity_read_failed():
        raise HTTPException(
            status_code=503, detail="unavailable", headers={"Retry-After": "2"},
        )
    no_membership = lacks and identity_has_no_org(user.email)
    if lacks and not no_membership:
        _log.error(
            "tenant.lost_for_a_member",
            extra={"tenant_path": "/auth/me", "tenant_method": "GET"},
        )

    # `str | None` since CP-2j: `registry_status` and `trial_ends_at` are
    # legitimately absent on a box whose resolve flag has never been on.
    organization: dict[str, str | None] = {}
    catalog: list[str] = []
    installed: list[str] = []
    joined_at: str | None = None
    try:
        async with _tenant_session() as db:
            # The CALLER's organization, not the deployment's. This line used to
            # report the `default` org's slug and display name to every
            # signed-in member of every tenant, so the frontend's "which org am
            # I in" — `access.organization` in `lib/access.ts`, rendered on the
            # Members header — was wrong for all but one
            # (`multi_tenancy_leak_audit.md` S1-1).
            org_id = await get_org_id(db, user)
            from sqlalchemy import text  # noqa: PLC0415

            row = (
                await db.execute(
                    text(
                        "SELECT slug, display_name FROM organization "
                        " WHERE id = CAST(:id AS uuid)"
                    ),
                    {"id": org_id},
                )
            ).mappings().first()
            if row:
                organization = {
                    "id": org_id,
                    "slug": row["slug"],
                    "display_name": row["display_name"],
                }
                # CP-2j, and SEPARATE on purpose — see the helper.
                organization.update(await _registry_projection(db, org_id))
            catalog = await _catalog_slugs(db)
            # PKG-7: the slugs of the installs. Flag off, no statement runs.
            installed = await _install_slugs(db, user)
            # THEME-1: last, in its own savepoint, so a fault here cannot
            # change any answer above it.
            joined_at = await _joined_at(db, user.email or "")
            # ORG-USAGE-3b: the visit stamp, after every read, in its own
            # savepoint. At most one write each India day, and none off the
            # flag. It changes no part of the answer.
            await _stamp_visit(db, org_id, user)
    except HTTPException as exc:
        # `get_org_id` answers 403 when the read worked and no account row of
        # this person exists. That is the same state (task 6025).
        organization = {}
        no_membership = no_membership or (
            exc.status_code == 403 and "@" in (user.email or ""))
    except Exception:  # noqa: BLE001
        # An unprovisioned org must not stop a member from loading the app —
        # the access set is authoritative either way. An unreachable catalog
        # falls back to the code mirror inside `resolve_features`, which is the
        # behaviour this endpoint had before the catalog was consulted at all.
        organization = {}

    # SGN-2: last, because the reads above can still find "no company".
    membership_state, membership_company = await _membership_state(user, no_membership)

    return {
        "email": user.email or "",
        # An opaque identity token for display/correlation, NOT an app_user
        # foreign key — the backend keys on email. Its id-space depends on
        # IDENTITY_CUTOVER (H6 slice 3b): OFF it is `app_user.id`, ON it is the
        # RLS-EXEMPT `user_identity.id` (a stable per-human id). A consumer that
        # joins this to `app_user.id` breaks the day the flag flips; use email.
        "user_id": user.user_id or "",
        "authenticated": bool(user.email),
        "is_active": access.is_active,
        # Task 6025: True only for a person who the directory says has no ACTIVE
        # membership, so a suspended or an invited account is here too. An empty
        # `organization` can also be a failed read.
        "no_membership": no_membership,
        # SGN-2: which screen a person with no open company reads, and the name
        # of the company for it. Both are None for an active member, and while
        # `SIGNIN_LANDING_ENABLED` is off. Display data, never a gate.
        "membership_state": membership_state,
        "membership_company": membership_company,
        "organization": organization,
        "roles": sorted(access.roles),
        # Legacy coarse role, still consumed by pre-migration UI checks.
        "legacy_role": user.role.value,
        # Resolved against the CATALOG unioned with the code mirror, so a pane
        # seeded by a migration is reachable even if the deployed `acb_auth`
        # predates its slug — and `features_denied` names the permission each
        # absent pane needs, so "why is Projects missing" has an answer on
        # screen instead of being a silent nothing.
        **resolve_features(access, catalog, installed),
        "agents": [n for n in _agent_names() if access.can_run_agent(n)],
        "permissions": sorted(access.granted),
        # Resolved yes/no for every concrete capability, so the browser never
        # re-implements the wildcard rule (an owner holds "*", not the literal
        # string). `permissions` above stays the raw grant patterns for the
        # admin screens that display them. Wildcard capabilities are omitted:
        # they are answered per-target ("agents" above), not as a flat yes.
        "capabilities": [
            c for c in CAPABILITIES if "*" not in c and access.has(c)
        ],
        "denied": sorted(access.denied),
        "is_admin": access.has("admin:members:read"),
        # THEME-1: when the member joined this organization (ISO 8601), or
        # None. Display data for the default colour mode, never a gate.
        "joined_at": joined_at,
    }


# ── /auth/me/shell — the member's shell layout (WS-44 NS-7) ────────────────
#
# `navigation_shell.md` §8. A preset only ARRANGES: the pins, the My Day card
# order and the order of the jobs in the command bar. It never grants. The
# shell draws every pin through `visibleSections`, so a stored pin for an app
# the member lacks, or one that is not live, draws nothing.
#
# ⚠️ Why a route of its own and not `/tasks/settings`: that router requires
# `feature:tasks`, and a guest does not hold it (§8.2). This router needs only
# a signed-in member, as `GET /auth/me` does.
#
# ⚠️ The member and the tenant come from the session only (R5,
# `user_management_contract.md` R11). The body names neither, and the model
# refuses a key it does not know.
#
# What the gateway checks is the VOCABULARY, not the content. `presets.ts`
# holds what each preset arranges, and the role's default is the client's to
# apply (`presetForRole`). So one rule lives in one place. These sets come from
# the shell manifests, and `tests/unit/test_auth_me_shell.py::TestOneVocabulary`
# fails when the workbench drifts from them.

#: The names come from the shell manifests (`load_vocabulary`, WS-PKG PKG-2).
#: The eight presets of §8.1 are by id, and the content is in `presets.ts`.
#: The cards are the My Day cards a preset may order. Team pulse and Out today
#: wait on NS-5, and a key for a card that is not built draws nothing.
#: The panes are every `href` that `src/lib/nav.ts` declares. A star
#: (``pins``) and a ``known`` entry each name one of these. A preview pane
#: (CRM) may be stored, and it draws when it goes live.
_VOCABULARY = load_vocabulary()
SHELL_PRESETS: frozenset[str] = frozenset(_VOCABULARY.presets)
SHELL_CARDS: frozenset[str] = frozenset(_VOCABULARY.cards)
SHELL_PANES: frozenset[str] = frozenset(_VOCABULARY.panes)

#: Caps on each list. There are 21 panes, 5 cards and 23 jobs today.
#: ``pins`` and ``known`` also hold install panes while ``PACKAGE_HOST_ORGS``
#: holds the org (WS-PKG PKG-6c-1), so their cap is 64 (PKG-Q24).
MAX_PINS = 64
MAX_CARDS = 8
MAX_JOBS = 16

#: The longest ISO 8601 timestamp a mark takes (WS-62 CF-2, WS-OB GD-5a).
MAX_STAMP = 40


def _stamp(v: Any) -> str | None:
    """An ISO 8601 timestamp, or None. Anything else is not a mark.

    ``chat_first_message_at`` (`chat_first_surface.md` §4.7, D-CF-7) is the
    time of the member's first message to the assistant, or the time they
    dismissed the nudge. The server keeps the time, and never reads it as a
    gate: the nudge shows while it is null, and never again after.

    ``tour_seen_at`` (WS-OB GD-5a, `assistant_guide.md` §5.3) is the time the
    member first started the tour. It is a record for GD-14, and no gate.
    """
    if not isinstance(v, str) or not v or len(v) > MAX_STAMP:
        return None
    try:
        datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return v


def _job_ids() -> frozenset[str]:
    """The command bar's job ids, from the gateway's one job list.

    Imported here, not at module load: `intent.py` brings the model client,
    and `/auth/me` must not depend on it to answer.
    """
    from gateway.routes.shell.intent import JOBS

    return frozenset(j.id for j in JOBS)


def _unique(values: list[str]) -> list[str]:
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


def _known(values: list[str], vocabulary: frozenset[str], what: str) -> list[str]:
    unknown = sorted({v for v in values if v not in vocabulary})
    if unknown:
        raise ValueError(f"unknown {what}: {', '.join(unknown)[:200]}")
    return _unique(values)


class ShellPrefs(BaseModel):
    """What `PUT /auth/me/shell` accepts. Each field is optional.

    ``answered`` is ``"skipped"`` when the member chose "Skip for now". That
    is a choice, and the shell does not ask again. ``None`` means never asked.
    ⚠️ ``pins`` holds the STARRED apps since the star model (owner,
    2026-10-11, `navigation_shell.md` §3.2). The field keeps its NS-7 name, so
    no stored row changes (R6). ``None`` means the member never chose, and
    every held app shows. An empty list means that no app is starred.

    ``known`` holds the hrefs the member could see when they last saved. An
    app that is not in it is new to them, and the shell shows it starred
    (`starredHrefs` in `presets.ts`). A row with no ``known`` is a row that
    NS-7 saved, when ``pins`` were shortcuts on top of the full sidebar, so
    the shell shows EVERY held app for it. The member's first save writes
    ``known``, and the stars filter from then on.

    ``chat_first_message_at`` (WS-62 CF-2, `chat_first_surface.md` §4.7) is
    the ISO time of the member's first message to the assistant, or of the
    nudge's dismissal. While it is null the nudge shows. ⚠️ A body that does
    NOT name it keeps the stored value (``_write_shell``): a layout save is
    about the layout, and the welcome dialog's one write must not bring the
    nudge back. A body that names it null clears it on purpose.

    ``tour_seen_at`` (WS-OB GD-5a) follows the same rules, and the first
    start stays: a stored time is never overwritten (``stamp-first``). The client sends it
    alone when the member starts the tour (``markTourSeen``). A body that
    names it with a time stores the SERVER's time (``_server_stamp``), so a
    wrong device clock never reaches the record.

    ``openOn`` (AH-1, `navigation_shell.md` §4.6.5) maps an app href to
    ``"home"`` or ``"last"`` ("Where I left off"). A missing app opens on
    Home. A body that does NOT name it keeps the stored value
    (``KEPT_LAYOUT_KEYS``), so a layout save from an older bundle never drops
    it. A body that holds it alone merges it into the stored layout.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    preset: str | None = None
    answered: Literal["answered", "skipped"] | None = None
    pins: list[str] | None = Field(default=None, max_length=MAX_PINS)
    known: list[str] | None = Field(default=None, max_length=MAX_PINS)
    card_order: list[str] | None = Field(
        default=None, alias="cardOrder", max_length=MAX_CARDS)
    new_order: list[str] | None = Field(
        default=None, alias="newOrder", max_length=MAX_JOBS)
    chat_first_message_at: str | None = Field(default=None, max_length=MAX_STAMP)
    tour_seen_at: str | None = Field(default=None, max_length=MAX_STAMP)
    buddy_hello_at: str | None = Field(default=None, max_length=MAX_STAMP)
    #: CRM-SET SET-2 (task 6265): when the member chose "I'll set it up myself"
    #: on the empty CRM. A first mark: the server's time, first write wins, and
    #: a layout save never writes it.
    crm_start_closed_at: str | None = Field(default=None, max_length=MAX_STAMP)
    open_on: dict[str, Literal["home", "last"]] | None = Field(
        default=None, alias="openOn", max_length=MAX_PINS)

    @field_validator("preset")
    @classmethod
    def _preset(cls, v: str | None) -> str | None:
        if v is not None and v not in SHELL_PRESETS:
            raise ValueError(f"unknown preset: {v[:40]}")
        return v

    @field_validator("chat_first_message_at", "tour_seen_at", "buddy_hello_at", "crm_start_closed_at")
    @classmethod
    def _a_mark(cls, v: str | None, info: ValidationInfo) -> str | None:
        if v is not None and _stamp(v) is None:
            raise ValueError(f"{info.field_name} is an ISO 8601 timestamp")
        return v

    @field_validator("pins", "known")
    @classmethod
    def _pins(cls, v: list[str] | None, info: ValidationInfo) -> list[str] | None:
        """A system pane, always. An install href too, when the context says
        ``install_hrefs`` (WS-PKG PKG-6c-1). That is the check of the syntax
        only: ``put_my_shell`` then keeps the hrefs that the viewer's own
        resolve holds. With no context, the check is the system list only."""
        if v is None:
            return None
        if not (info.context or {}).get("install_hrefs"):
            return _known(v, SHELL_PANES, "pane")
        from gateway.package_host.shell_pins import safe_href

        unsafe = sorted({x for x in v if x not in SHELL_PANES and safe_href(x) is None})
        if unsafe:
            raise ValueError(f"unknown pane: {', '.join(unsafe)[:200]}")
        return _unique(v)

    @field_validator("open_on")
    @classmethod
    def _open_on(cls, v: dict[str, str] | None) -> dict[str, str] | None:
        """"Open on" for each app (AH-1, `navigation_shell.md` §4.6.5). A key
        is a system pane, so an unknown app is refused and never stored."""
        if v is None:
            return None
        _known(list(v), SHELL_PANES, "app")
        return v

    @field_validator("card_order")
    @classmethod
    def _cards(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _known(v, SHELL_CARDS, "card")

    @field_validator("new_order")
    @classmethod
    def _jobs(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _known(v, _job_ids(), "job")


#: The answer for a member with no stored layout. The client applies the
#: role's preset (`presetForRole` in `presets.ts`), so the gateway holds no
#: second copy of that rule.
EMPTY_SHELL: dict[str, Any] = {
    "preset": None, "answered": None, "pins": None, "known": None,
    "cardOrder": None, "newOrder": None, "chat_first_message_at": None,
    "tour_seen_at": None, "buddy_hello_at": None, "crm_start_closed_at": None,
    "openOn": None,
}

#: The marks of the layout. A save keeps each one that the body omits.
KEPT_KEYS: tuple[str, ...] = (
    "chat_first_message_at", "tour_seen_at", "buddy_hello_at", "crm_start_closed_at")

#: Choices of the layout that a save keeps when the body omits them, as it
#: keeps a mark (AH-1). An older bundle does not know them, so its layout
#: save must not drop them. The stored key is the JSON name.
KEPT_LAYOUT_KEYS: tuple[str, ...] = ("openOn",)

#: How a write changes an existing row's ``shell_prefs`` (WS-62 CF-2). Each
#: is ONE statement, so two writes never race through a read-then-write
#: (review of #1206). ``CAST``, not ``::``, beside a bind
#: (``test_sql_bindparam_jsonb_cast.py``).
#:
#: ``layout``: the body is the whole layout, marks included. It replaces.
_SET_LAYOUT = "EXCLUDED.shell_prefs"


def _set_layout_keep(keys: tuple[str, ...]) -> str:
    """``layout-keep``: the body is the whole layout and omits the marks in
    *keys*. Each stored mark survives, in SQL. A key is a name of
    :data:`KEPT_KEYS` or :data:`KEPT_LAYOUT_KEYS`, never request input, so it
    may stand in the text."""
    expr = "EXCLUDED.shell_prefs"
    for key in keys:
        if key not in KEPT_KEYS and key not in KEPT_LAYOUT_KEYS:
            raise ValueError(f"not a mark: {key}")
        expr = (
            f"jsonb_set({expr}, ARRAY['{key}'], "
            f"COALESCE(user_settings.shell_prefs->'{key}', CAST('null' AS jsonb)), true)"
        )
    return expr


#: The keep of a save that omits every mark, which is each layout save.
_SET_LAYOUT_KEEP = _set_layout_keep(KEPT_KEYS + KEPT_LAYOUT_KEYS)
#: ``stamp``: the body is one mark or more, alone. It merges into the
#: stored layout.
_SET_STAMP = (
    "CASE WHEN jsonb_typeof(user_settings.shell_prefs) = 'object' "
    "THEN user_settings.shell_prefs ELSE CAST('{}' AS jsonb) END || EXCLUDED.shell_prefs"
)
#: ``stamp-first``: a ``stamp`` that also keeps a stored ``tour_seen_at`` and
#: a stored ``buddy_hello_at``. The first start of the tour stays on the
#: server (WS-OB GD-5a), and so does the first hello (WS-BUD BUD-1, D177).
#: Only these two marks keep their first value. The nudge mark still takes
#: the new one. ``NULLIF`` turns a stored JSON null into "none", so the new
#: time lands then. A body that does not name a mark leaves it alone: the
#: merge keeps the stored value, and ``EXCLUDED`` holds no such key.
_FIRST_MARKS = ("tour_seen_at", "buddy_hello_at", "crm_start_closed_at")
_SET_STAMP_FIRST = _SET_STAMP
for _k in _FIRST_MARKS:
    # The last COALESCE arm keeps a body that omits the mark from writing a
    # SQL NULL, which would void the whole value.
    _SET_STAMP_FIRST = (
        f"jsonb_set({_SET_STAMP_FIRST}, ARRAY['{_k}'], "
        f"COALESCE(NULLIF(user_settings.shell_prefs->'{_k}', CAST('null' AS jsonb)), "
        f"EXCLUDED.shell_prefs->'{_k}', CAST('null' AS jsonb)), true)"
    )
#: ``stamp-open-on``: a ``stamp`` whose ``openOn`` merges entry by entry
#: (AH-1). ``saveOpenOn`` sends the one app it changes, so a choice that
#: another tab saved for another app stays. A stored value that is not an
#: object reads as an empty map.
_SET_STAMP_OPEN_ON = (
    f"jsonb_set({_SET_STAMP}, ARRAY['openOn'], "
    "CASE WHEN jsonb_typeof(user_settings.shell_prefs->'openOn') = 'object' "
    "THEN user_settings.shell_prefs->'openOn' ELSE CAST('{}' AS jsonb) END "
    "|| (EXCLUDED.shell_prefs->'openOn'), true)"
)
_SET_BY_MODE = {
    "layout": _SET_LAYOUT,
    "layout-keep": _SET_LAYOUT_KEEP,
    "stamp": _SET_STAMP,
    "stamp-first": _SET_STAMP_FIRST,
    "stamp-open-on": _SET_STAMP_OPEN_ON,
}

#: Fields of the ANSWER that are facts of the server, not of the layout. A
#: tab on an older bundle spreads the whole answer back into its save, so the
#: PUT drops these before it validates, and never stores them.
READ_ONLY_ANSWER_KEYS: tuple[str, ...] = (
    "guide", "module_runs", "skill_offer", "chat_pin", "chat_topics", "chat_move",
    "chat_move_offer", "new_chat_items",
    "agent_lenses", "integrations_catalog", "app_home", "studio_code_first", "studio_logo",
    "studio_file_upload", "studio_screen_click_writes", "chat_files_stay", "studio_maps",
    "studio_maps_route", "studio_maps_place", "studio_art")


def _server_stamp() -> str:
    """Now, in UTC, as the ISO 8601 text that ``_stamp`` reads back."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def stored_shell(raw: Any, installs: bool = False) -> dict[str, Any]:
    """A stored value, as the route answers it. Lenient on purpose.

    A pane leaves `nav.ts`, or a job is renamed, after a member saved it. A
    read must still answer, so this drops what it does not know rather than
    refuse the whole layout. The write is the strict half (`ShellPrefs`).

    *installs* is true while ``PACKAGE_HOST_ORGS`` holds the session's org
    (WS-PKG PKG-6c-1). Then ``pins`` and ``known`` also keep a stored install
    href that is safe and that no system pane owns. The write checked it
    against the resolve. With the flag off, the read drops it.
    """
    from gateway.package_host.shell_pins import install_href
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return dict(EMPTY_SHELL)
    if not isinstance(raw, dict):
        return dict(EMPTY_SHELL)

    def _list(key: str, vocabulary: frozenset[str], cap: int, *, hrefs: bool = False) -> list[str] | None:
        v = raw.get(key)
        if not isinstance(v, list):
            return None
        return _unique([x for x in v if isinstance(x, str) and (
            x in vocabulary or (hrefs and install_href(x) is not None))])[:cap]

    def _open_on() -> dict[str, str] | None:
        v = raw.get("openOn")
        if not isinstance(v, dict):
            return None
        kept = {k: x for k, x in v.items() if k in SHELL_PANES and x in ("home", "last")}
        return dict(list(kept.items())[:MAX_PINS])

    preset = raw.get("preset")
    answered = raw.get("answered")
    return {
        "preset": preset if preset in SHELL_PRESETS else None,
        "answered": answered if answered in ("answered", "skipped") else None,
        "pins": _list("pins", SHELL_PANES, MAX_PINS, hrefs=installs),
        "known": _list("known", SHELL_PANES, MAX_PINS, hrefs=installs),
        "cardOrder": _list("cardOrder", SHELL_CARDS, MAX_CARDS),
        "newOrder": _list("newOrder", _job_ids(), MAX_JOBS),
        "chat_first_message_at": _stamp(raw.get("chat_first_message_at")),
        "tour_seen_at": _stamp(raw.get("tour_seen_at")),
        "buddy_hello_at": _stamp(raw.get("buddy_hello_at")),
        "crm_start_closed_at": _stamp(raw.get("crm_start_closed_at")),
        "openOn": _open_on(),
    }


def _answer(layout: dict[str, Any], user: UserContext) -> dict[str, Any]:
    """The layout, and eighteen facts of the server about the session's org.

    ``guide`` is true when ``GUIDE_ORGS`` holds it (WS-OB GD-5a).
    ``module_runs`` is true when ``MODULE_RUN_ORGS`` holds it (WS-STU
    STU-Q15a), and `/studio` shows the Module Studio tab only then. The org
    comes from the session, never from the request (R5). ``skill_offer`` is
    true when ``STUDIO_SKILL_OFFER_ORGS`` and ``STUDIO_ORGS`` both hold the org
    (WS-TOF TOF-1d), and the chat draws the skill offer only then.
    ``chat_pin`` is true when ``CHAT_PIN_ORGS`` holds it (WS-CO CO-11), and the
    chat list shows Pin and the Pinned group only then. ``chat_topics`` is
    true when ``CHAT_TOPICS_ORGS`` holds it (WS-CO CO-2b), and the chat list
    shows the topic groups and the chat shows the topic chip only then.
    ``agent_lenses`` is true when ``AGENT_LENSES_ORGS`` holds it (WS-MCP
    AMR-1), and the Agents view draws its new lenses only then.
    ``integrations_catalog`` is true when ``INTEGRATIONS_CATALOG_ORGS`` holds
    it (task 4701), and the console draws the new integrations catalog only
    then. ``app_home`` is true when ``APP_HOME_ORGS`` holds it (AH-1, task
    5128), and the sidebar opens an app on its ``home.href`` only then.
    ``studio_code_first`` is true when ``STUDIO_CODE_FIRST_ORGS`` holds it
    (STU-LAND, task 5554), and the Studio screens, the frame of a screen and
    the Studio cards take their code-first shape only then. Off, each is
    main's. ``studio_logo`` is true when ``STUDIO_LOGO_ORGS`` and
    ``STUDIO_ORGS`` both hold it (STU-LOGO, task 5588), and the bar of the
    Studio IDE shows the logo menu only then. Off, the bar is main's, with no
    Generate and no Upload. ``studio_file_upload`` is true when
    ``STUDIO_FILE_UPLOAD_ORGS`` and ``STUDIO_CODE_FIRST_ORGS`` both hold it
    (STU-FILE), and the frame of a screen has its file methods only then.
    ``studio_screen_click_writes`` is true when
    ``STUDIO_SCREEN_CLICK_WRITES_ORGS`` and ``STUDIO_ORGS`` both hold it
    (STU-L1e, task 6191), and a real click on Save in a custom screen stores
    a create or an update with no card only then.
    ``studio_maps`` is true when ``MAPS_ORGS`` and ``STUDIO_CODE_FIRST_ORGS``
    both hold it (STU-MAPS MAPS-1a D1), and the frame of a screen may draw a
    map only then, because only a code-first screen imports a curated library.
    ``studio_maps_route`` is true when ``maps_flag.route_on`` holds the org
    (``MAPS_ROUTE_ORGS``, with the tiles on) and ``studio_maps`` is true
    (STU-MAPS MAPS-2 D1, task 6250). The SDK of a screen frame has
    ``cc.maps.route`` only then.
    ``studio_maps_place`` is true when ``maps_flag.place_on`` holds the org
    (``MAPS_PLACE_ORGS``, with the tiles on) and ``studio_maps`` is true
    (STU-MAPS MAPS-3b D1, task 6452). The SDK of a screen frame has
    ``cc.maps.place`` only then. It does not need ``MAPS_ROUTE_ORGS``.
    ``studio_art`` is true when ``STUDIO_ART_ORGS`` and ``STUDIO_ORGS`` both
    hold it (STU-ART, task 6545), and the frame of a code-first screen has
    ``cc.door.asset`` only then.
    ``chat_files_stay`` is true while ``ARTIFACT_REGISTRY_ENABLED`` is on, for
    every org (WS-60 AM-10), and the delete question of a chat says only then
    that its files stay. ``chat_move`` is true when ``CHAT_MOVE_ORGS`` holds it
    (WS-CO CO-19a), and the chat offers the move to a new chat only then.
    ``chat_move_offer`` is true when ``CHAT_MOVE_OFFER_ORGS`` and
    ``CHAT_MOVE_ORGS`` both hold it (WS-CO CO-19b), and the chat shows the
    offer line of a new request only then.
    ``new_chat_items`` is true when ``NEW_CHAT_ITEMS_ORGS`` holds it (NDG-1,
    ``proactive_reach.md`` §19.2), and the empty state of a new chat lists the
    open items only then.
    None of the twenty is a fact of the layout, so ``ShellPrefs`` refuses
    each in a body."""
    org = getattr(user, "organization_id", None)
    bound = str(org) if org else None
    return {
        **layout,
        "guide": guide_allowed(bound),
        "module_runs": module_runs_allowed(bound),
        "skill_offer": studio_allowed(bound) and skill_offer_allowed(bound),
        "chat_pin": pin_allowed(bound),
        "chat_topics": topics_allowed(bound),
        "chat_move": move_allowed(bound),
        "chat_move_offer": move_allowed(bound) and move_offer_allowed(bound),
        "new_chat_items": new_chat_items_allowed(bound),
        "agent_lenses": agent_lenses_allowed(bound),
        "integrations_catalog": integrations_catalog_allowed(bound),
        "app_home": app_home_allowed(bound),
        "studio_code_first": code_first_on(bound),
        "studio_logo": logo_allowed(bound),
        "studio_file_upload": file_upload_on(bound),
        "studio_screen_click_writes": screen_click_writes_allowed(bound),
        "chat_files_stay": artifacts_registry.enabled(),
        "studio_maps": maps_on(bound) and code_first_on(bound),
        "studio_maps_route": route_on(bound) and maps_on(bound) and code_first_on(bound),
        "studio_maps_place": place_on(bound) and maps_on(bound) and code_first_on(bound),
        "studio_art": art_allowed(bound),
    }


def _member(user: UserContext) -> str:
    """The session's address, the same key `/tasks/settings` writes under."""
    return getattr(user, "email", None) or ""


#: The row of this member in the BOUND tenant. The tenant predicate is beside
#: RLS, not instead of it: an owner role that bypasses RLS still reads one row.
_READ_SHELL_SQL = (
    "SELECT shell_prefs FROM user_settings "
    "WHERE organization_id = {org} AND user_id = :uid"
)
_RESET_SHELL_SQL = (
    "UPDATE user_settings SET shell_prefs = NULL, updated_at = now() "
    "WHERE organization_id = {org} AND user_id = :uid"
)


async def _read_shell(db: Any, uid: str) -> Any:
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    return (await db.execute(
        text(_READ_SHELL_SQL.format(org=_BOUND_ORG)), {"uid": uid},
    )).first()


async def _write_shell(
    db: Any, uid: str, prefs: dict[str, Any] | None, mode: str = "layout",
    keep: tuple[str, ...] = KEPT_KEYS,
) -> Any:
    """Store the layout, or reset it with ``None``. Returns the stored column.

    ⚠️ A member with no row yet gets one here, and `/tasks/settings` reads "no
    row" as "seed the calendar from the People schedule" (D-PC-16). So the
    new row carries that seed, and the calendar opens as it did before. An
    existing row changes in `shell_prefs` only.

    ``mode`` picks the one-statement expression for an existing row
    (``_SET_BY_MODE``). The read before the write decides the seed only. It
    never carries a value into the write, so a concurrent stamp and a star
    save cannot write each other over (review of #1206). ``keep`` names the
    marks that a ``layout-keep`` write keeps: the ones the body omitted.
    """
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    if prefs is None:
        await db.execute(text(_RESET_SHELL_SQL.format(org=_BOUND_ORG)), {"uid": uid})
        return None
    merge = _set_layout_keep(keep) if mode == "layout-keep" else _SET_BY_MODE[mode]
    row = await _upsert_shell(db, uid, prefs, merge)
    return row[0] if row is not None else prefs


async def _upsert_shell(db: Any, uid: str, prefs: dict[str, Any], merge: str, where: str = "") -> Any:
    """The ONE upsert of ``shell_prefs``, for ``_write_shell`` and
    ``_claim_first_mark``. A new row carries the calendar seed (D-PC-16).
    *where* guards the update of an existing row. Returns the row of
    ``RETURNING``, or None when the guard kept the row as it was."""
    from gateway.routes.tasks.settings import _seed_from_work_schedule, upsert_settings_sql
    from sqlalchemy import text

    params: dict[str, Any] = {"uid": uid, "shell_prefs": json.dumps(prefs)}
    if await _read_shell(db, uid) is None:
        params.update(await _seed_from_work_schedule(db, uid))
    cols = [k for k in params if k != "uid"]

    # The space before the cast matters (`test_sql_bindparam_jsonb_cast.py`).
    def _ph(k: str) -> str:
        return ":shell_prefs ::jsonb" if k == "shell_prefs" else f":{k}"

    sql = upsert_settings_sql(cols, _ph, update=["shell_prefs"], merge={"shell_prefs": merge})
    guard = f" WHERE {where}" if where else ""
    return (await db.execute(text(f"{sql}{guard} RETURNING shell_prefs"), params)).first()


async def _claim_first_mark(db: Any, uid: str, key: str) -> bool:
    """Claim the first mark *key* with the server's time. True when this call
    took it (task 3537).

    The ``WHERE`` of the upsert decides, never a compare of times. Two calls
    in the same millisecond carry the same time, so each would read the
    stored time as its own. The update runs only while the mark is free: a
    missing key, a JSON null (a released claim), or no layout. A taken mark
    keeps the row, and ``RETURNING`` gives that call no row. Postgres locks
    the row and checks the guard on its newest version, so one call wins.
    """
    if key not in _FIRST_MARKS:
        raise ValueError(f"not a first mark: {key}")
    free = f"NULLIF(user_settings.shell_prefs->'{key}', CAST('null' AS jsonb)) IS NULL"
    row = await _upsert_shell(db, uid, {key: _server_stamp()}, _SET_STAMP_FIRST, where=free)
    return row is not None


@me_router.get("/me/shell", summary="The caller's shell layout (NS-7)")
async def get_my_shell(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The stored layout, or all-null for a member who was never asked.

    A failed read answers 503, never an empty layout. All-null means "ask the
    first sign-in question", and a database fault must not ask it again.
    The answer also carries ``guide`` (WS-OB GD-5a), ``module_runs``
    (WS-STU STU-Q15a), ``skill_offer`` (WS-TOF TOF-1d), ``chat_pin``
    (WS-CO CO-11), ``chat_topics`` (WS-CO CO-2b), ``chat_move`` (WS-CO
    CO-19a), ``chat_move_offer`` (WS-CO CO-19b), ``agent_lenses`` (WS-MCP
    AMR-1), ``integrations_catalog`` (task 4701) and ``app_home`` (AH-1),
    through ``_answer``.
    """
    from gateway.package_host.flags import package_host_allowed

    uid = _member(user)
    if not uid:
        return _answer(dict(EMPTY_SHELL), user)
    installs = package_host_allowed(getattr(user, "organization_id", None))
    try:
        async with _tenant_session() as db:
            row = await _read_shell(db, uid)
    except Exception as exc:
        _log.warning("auth.shell.read_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return _answer(stored_shell(row[0], installs) if row is not None else dict(EMPTY_SHELL), user)


def _has_install_href(prefs: dict[str, Any] | None) -> bool:
    """True when ``pins`` or ``known`` names an href outside ``SHELL_PANES``."""
    return prefs is not None and any(
        v not in SHELL_PANES for k in ("pins", "known") for v in (prefs.get(k) or ()))


async def _keep_install_hrefs(db: Any, user: UserContext, prefs: dict[str, Any]) -> None:
    """Drop from *prefs* each install href that the viewer's resolve does not
    hold (WS-PKG PKG-6c-1). *db* is the session of the write, bound to the
    session's org. The viewer is ``user.email``, never request input (R5).
    A fault in the resolve raises, and the caller answers 503."""
    from gateway.package_host import resolve as _resolve
    from gateway.package_host import shell_pins

    manifest = await _resolve.resolve_for(db, viewer=user.email, can_use=user.can_use_feature)
    held = shell_pins.install_nav_hrefs(manifest)
    for k in ("pins", "known"):
        if k in prefs:
            prefs[k] = shell_pins.keep_held(prefs[k], held)


def _write_plan(model: ShellPrefs) -> tuple[dict[str, Any], str, tuple[str, ...]]:
    """The stored value, the write mode and the kept keys of a valid body.

    Marks alone (``markChatFirstMessage``, ``markTourSeen``), or "Open on"
    alone (``saveOpenOn``, AH-1), are a ``stamp``: they merge into the stored
    layout and keep the rest. An ``openOn`` map merges entry by entry
    (``stamp-open-on``), so a save changes only the apps it names. Any other
    body is the whole layout (``layout-keep``). A mark the body did not name keeps its stored value
    (CF-2). ``tour_seen_at`` is kept even when named: an old tab copies the
    whole answer back, so a layout save never writes the tour mark. Only the
    key-only stamp sets it (WS-OB GD-5a). A body that omits ``openOn`` keeps
    the stored choice (AH-1), so a layout save from an older bundle never
    drops it.
    """
    named = model.model_fields_set
    if named and named <= set(KEPT_KEYS) | {"open_on"}:
        prefs = {k: getattr(model, k) for k in KEPT_KEYS if k in named}
        if "open_on" in named:
            prefs["openOn"] = model.open_on
            # A map merges entry by entry. A null clears every choice.
            # With a mark beside it, the ``stamp`` keeps "first write wins".
            if named == {"open_on"} and model.open_on is not None:
                return prefs, "stamp-open-on", ()
        return prefs, "stamp", ()
    prefs = model.model_dump(by_alias=True)
    keep = tuple(k for k in KEPT_KEYS if k not in named or k in _FIRST_MARKS)
    if "open_on" not in named:
        keep += KEPT_LAYOUT_KEYS
    for k in _FIRST_MARKS:
        prefs[k] = None
    return prefs, "layout-keep", keep


@me_router.put("/me/shell", summary="Save or reset the caller's shell layout (NS-7)")
async def put_my_shell(
    body: dict[str, Any] | None = Body(default=None),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save the layout. A body of ``null`` resets the member to the preset.

    It needs a signed-in member and no feature, so a guest can pin an app.

    **An install pane (WS-PKG PKG-6c-1).** While ``PACKAGE_HOST_ORGS`` holds
    the session's org, ``pins`` and ``known`` may name a safe href outside
    ``SHELL_PANES``. In the session of the write, and before it,
    ``resolve.resolve_for`` reads the viewer's own manifest. The org is the
    bound session and the viewer is ``user.email``, never request input (R5).
    A href that the resolve does not hold drops in silence, so no answer
    tells an install that exists from one that does not (PKG-Q20). A fault
    in the resolve answers 503 and writes nothing. With the flag off, the
    href answers 422 and runs no SQL, as before.
    """
    from gateway.package_host.flags import package_host_allowed

    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=403, detail="Sign in to save a layout")
    installs = package_host_allowed(getattr(user, "organization_id", None))
    prefs: dict[str, Any] | None = None
    mode = "layout"
    keep: tuple[str, ...] = ()
    if body is not None:
        # An old tab sends back the answer it read, each key of
        # ``READ_ONLY_ANSWER_KEYS`` included.
        body = {k: v for k, v in body.items() if k not in READ_ONLY_ANSWER_KEYS}
        # The hello route is the ONLY writer of ``buddy_hello_at`` (BUD-1).
        # A client PUT never claims it, so it never blocks the hello.
        if "buddy_hello_at" in body:
            body.pop("buddy_hello_at")
            if not body:
                # The mark was all the body held: write nothing, answer the read.
                return await get_my_shell(user)
        try:
            model = ShellPrefs.model_validate(body, context={"install_hrefs": installs})
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=exc.errors(include_url=False, include_context=False),
            ) from exc
        if model.answered == "answered" and model.preset is None:
            raise HTTPException(status_code=422, detail="An answer names its preset")
        prefs, mode, keep = _write_plan(model)
        # GD-5a: a first mark is the SERVER's time, never the device's.
        stamped = False
        for k in _FIRST_MARKS:
            if prefs.get(k) is not None:
                prefs[k] = _server_stamp()
                stamped = True
        # The first time stays: a stored time wins over this one.
        if stamped and mode == "stamp":
            mode = "stamp-first"
    # PKG-6c-1: an href outside the system list needs the resolve.
    extra = installs and _has_install_href(prefs)
    try:
        async with _tenant_session() as db:
            if extra and prefs is not None:
                await _keep_install_hrefs(db, user, prefs)
            stored = await _write_shell(db, uid, prefs, mode, keep)
    except Exception as exc:
        _log.warning("auth.shell.write_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return _answer(stored_shell(stored, installs) if stored is not None else dict(EMPTY_SHELL), user)


# ── /auth/me/zone — the member's time zone (RX-7) ──────────────────────────
#
# `calendar_events_reminders.md` §5.6 (RX-7). The gateway reads a member's day
# from `user_settings.timezone`: the morning summary, "tomorrow at 5" in chat,
# and the window of My Day. The shell saves the browser's zone once (RX-5,
# `lib/shell/saveZone.ts`), and `/tasks/settings` needs `feature:tasks`. A
# member without it could not save a zone, so the summary used UTC for them.
#
# This route needs only a signed-in member, as `/auth/me/shell` does. It reads
# and writes the member's OWN row in the session's tenant. The write is the
# one write of the settings row (`write_member_settings`), so no second writer
# exists. The member and the tenant come from the session only (R5). The body
# names neither, and the model refuses a key it does not know.
#
# Fence: `tests/unit/test_auth_me_zone.py`.

#: The longest zone name the route takes. The longest IANA name is under 40.
MAX_ZONE = 64

_READ_ZONE_SQL = (
    "SELECT timezone FROM user_settings "
    "WHERE organization_id = {org} AND user_id = :uid"
)


def valid_zone(value: Any) -> str | None:
    """``value`` when it is an IANA zone name, else None."""
    if not isinstance(value, str) or not value or len(value) > MAX_ZONE:
        return None
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        # OSError: "America" is a directory of the zone database, not a zone.
        return None
    return value


class ZoneIn(BaseModel):
    """What `PUT /auth/me/zone` accepts: one IANA zone name."""

    model_config = ConfigDict(extra="forbid")

    timezone: str = Field(max_length=MAX_ZONE)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        if valid_zone(v) is None:
            raise ValueError("timezone is an IANA zone name, such as Asia/Kolkata")
        return v


@me_router.get("/me/zone", summary="The caller's saved time zone (RX-7)")
async def get_my_zone(user: UserContext = Depends(get_current_user)) -> dict[str, str]:
    """The saved zone. A member with no row reads ``UTC``, the column default,
    as `GET /tasks/settings` does. A failed read answers 503, never a zone."""
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=403, detail="Sign in to read your time zone")
    try:
        async with _tenant_session() as db:
            row = (await db.execute(
                text(_READ_ZONE_SQL.format(org=_BOUND_ORG)), {"uid": uid},
            )).first()
    except Exception as exc:
        _log.warning("auth.zone.read_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return {"timezone": valid_zone(row[0] if row is not None else None) or "UTC"}


@me_router.put("/me/zone", summary="Save the caller's time zone (RX-7)")
async def put_my_zone(
    body: ZoneIn, user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """Save the zone in the member's own settings row. It needs a signed-in
    member and no app feature."""
    from gateway.routes.tasks.settings import write_member_settings

    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=403, detail="Sign in to save your time zone")
    try:
        await write_member_settings(uid, {"timezone": body.timezone})
    except Exception as exc:
        _log.warning("auth.zone.write_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return {"timezone": body.timezone}


# ── /auth/me/appearance — the member's mode, density and accent (PKG-20) ────
#
# `package_host.md` §9.5. Mode, density and accent lived in the browser only
# (`lib/theme/storage.ts`), so a second device opened in the defaults. This
# route keeps one copy for each member in each organization, in the column
# `user_settings.appearance`. The workbench reads it once after the first
# paint (`lib/theme/syncAppearance.ts`), and writes it only on a member's
# change. The Design choice (`cc-look`) is not part of the record.
#
# **Dark.** Both routes check `package_host_allowed` FIRST, as `GET
# /shell/manifest` does, and before the sign-in check. An org outside
# `PACKAGE_HOST_ORGS` (the default, empty) gets 404 and no session opens.
#
# It needs only a signed-in member, as `/auth/me/zone` does. It reads and
# writes the member's OWN row in the session's tenant. The write is the one
# write of the settings row (`write_member_settings`), so no second writer
# exists. The member and the tenant come from the session only (R5). The body
# names neither, and the model refuses a key it does not know. The SERVER
# stamps `updated_at`, never the client. The last write wins.
#
# Fences: `tests/unit/test_auth_me_appearance.py` (with the accent sample
# list that the TypeScript test reads too) and
# `tests/unit/test_auth_me_appearance_r8.py`.

#: The colour modes. next-themes runs with `enableSystem={false}`.
APPEARANCE_MODES: tuple[str, ...] = ("dark", "light")

#: The densities of `lib/theme/types.ts` `DENSITY_SCALE`. Null follows the org.
APPEARANCE_DENSITIES: tuple[str, ...] = ("compact", "default", "comfortable")

#: The longest accent, after the trim. The TypeScript rule has the same cap.
MAX_ACCENT = 64

#: The characters of `\s` and of `String.prototype.trim` in JavaScript. Python's
#: own `\s` and `str.strip()` read a different set, so the port names them.
_JS_SPACE = (
    "\t\n\v\f\r \u00a0\u1680"
    + "".join(chr(c) for c in range(0x2000, 0x200B))
    + "\u2028\u2029\u202f\u205f\u3000\ufeff"
)

#: A port of `SAFE_COLOR` in `workbench/control_plane/src/lib/theme/css.ts`.
#: `re.ASCII` keeps `[a-z]` with IGNORECASE to the ASCII letters, as the
#: JavaScript rule without the `u` flag does. The character class spells the
#: JavaScript `\s` set. `fullmatch` stands for `^...$`. The fence that the two
#: rules agree is the shared sample list `tests/fixtures/accent_samples.json`.
SAFE_COLOR = re.compile(
    "(#[0-9a-f]{3,8}|(rgb|hsl|oklch|lab|lch)a?\\([0-9a-z%.,/"
    + _JS_SPACE
    + "+-]*\\)|[a-z]{3,20})",
    re.IGNORECASE | re.ASCII,
)


def is_safe_color(value: Any) -> bool:
    """The Python half of `isSafeColor` in `lib/theme/css.ts`."""
    if not isinstance(value, str):
        return False
    v = value.strip(_JS_SPACE)
    return 0 < len(v) <= MAX_ACCENT and SAFE_COLOR.fullmatch(v) is not None


#: The answer for a member with no server copy.
EMPTY_APPEARANCE: dict[str, Any] = {
    "mode": None, "density": None, "accent": None, "updated_at": None,
}

_READ_APPEARANCE_SQL = (
    "SELECT appearance FROM user_settings "
    "WHERE organization_id = {org} AND user_id = :uid"
)


class AppearanceIn(BaseModel):
    """What `PUT /auth/me/appearance` accepts: the whole record, less the stamp."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["dark", "light"]
    density: Literal["compact", "default", "comfortable"] | None = None
    accent: str | None = None

    @field_validator("accent")
    @classmethod
    def _accent(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if not is_safe_color(v):
            raise ValueError("accent is a colour literal, such as #e11d48")
        return v.strip(_JS_SPACE)


def stored_appearance(raw: Any) -> dict[str, Any]:
    """A stored value, as the route answers it. Lenient on purpose: a field
    that is not valid reads as null, and the other fields still answer."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return dict(EMPTY_APPEARANCE)
    if not isinstance(raw, dict):
        return dict(EMPTY_APPEARANCE)
    mode = raw.get("mode")
    density = raw.get("density")
    accent = raw.get("accent")
    return {
        "mode": mode if mode in APPEARANCE_MODES else None,
        "density": density if density in APPEARANCE_DENSITIES else None,
        "accent": accent.strip(_JS_SPACE) if is_safe_color(accent) else None,
        "updated_at": _stamp(raw.get("updated_at")),
    }


@me_router.get("/me/appearance", summary="The caller's saved appearance (PKG-20)")
async def get_my_appearance(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The saved record, or all-null for a member with no server copy. A
    failed read answers 503, never a default, so the browser changes nothing."""
    from gateway.package_host.flags import package_host_allowed
    from gateway.routes.tasks.settings import _BOUND_ORG
    from sqlalchemy import text

    if not package_host_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not found")
    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=403, detail="Sign in to read your appearance")
    try:
        async with _tenant_session() as db:
            row = (await db.execute(
                text(_READ_APPEARANCE_SQL.format(org=_BOUND_ORG)), {"uid": uid},
            )).first()
    except Exception as exc:
        _log.warning("auth.appearance.read_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return stored_appearance(row[0] if row is not None else None)


@me_router.put("/me/appearance", summary="Save the caller's appearance (PKG-20)")
async def put_my_appearance(
    body: AppearanceIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save the whole record in the member's own settings row. It needs a
    signed-in member and no app feature. The server stamps ``updated_at``."""
    from gateway.package_host.flags import package_host_allowed
    from gateway.routes.tasks.settings import write_member_settings

    if not package_host_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not found")
    uid = _member(user)
    if not uid:
        raise HTTPException(status_code=403, detail="Sign in to save your appearance")
    record = {**body.model_dump(), "updated_at": _server_stamp()}
    try:
        await write_member_settings(uid, {"appearance": record})
    except Exception as exc:
        _log.warning("auth.appearance.write_failed", error=str(exc)[:160])
        raise HTTPException(status_code=503, detail="unavailable") from exc
    return record
