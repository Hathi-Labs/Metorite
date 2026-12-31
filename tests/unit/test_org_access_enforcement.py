"""Org access control — enforcement at the gateway route layer.

Spec: ``project-docs/specs/org_access_control.md`` §5, seam 1.

``test_org_access_control.py`` covers the permission *model*. This file covers
the thing the model is for: that a member denied a feature is actually refused
by the API, and — equally important — that the machine entrypoints which carry
their own authentication are NOT caught by the feature gate.

That second half is not defensive padding. A provider webhook or an OAuth
redirect arrives with no session and no internal token; gating one silently
stops message ingestion or account linking rather than restricting access, and
the failure is invisible until someone notices missing data.
"""
from __future__ import annotations

import importlib
import inspect
import re

import pytest
from acb_auth import (
    UserContext,
    UserRole,
    build_access,
    get_current_user,
    require_feature_router,
)
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

# ── The gate itself ─────────────────────────────────────────────────────────

def _app(access, *, email: str | None = "a@fracktal.in") -> TestClient:
    router = APIRouter(
        prefix="/thing",
        dependencies=[require_feature_router("whatsapp", exempt=["/thing/webhook"])],
    )

    @router.get("/list")
    async def _list() -> dict[str, bool]:
        return {"ok": True}

    @router.post("/webhook")
    async def _webhook() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/items/{item_id}")
    async def _item(item_id: str) -> dict[str, str]:
        return {"id": item_id}

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=email, role=UserRole.EMPLOYEE, access=access
    )
    return TestClient(app)


def test_router_gate_allows_the_holder() -> None:
    client = _app(build_access(["feature:whatsapp"]))
    assert client.get("/thing/list").status_code == 200


def test_router_gate_refuses_a_denied_member() -> None:
    client = _app(
        build_access(["feature:*"], [("feature:whatsapp", "deny")])
    )
    res = client.get("/thing/list")
    assert res.status_code == 403
    assert "feature:whatsapp" in res.json()["detail"]


def test_router_gate_covers_every_route_under_the_prefix() -> None:
    """The point of gating at the router: a new endpoint is covered by default."""
    client = _app(build_access(["feature:chat"]))
    assert client.get("/thing/list").status_code == 403
    assert client.get("/thing/items/abc").status_code == 403


def test_exempt_route_stays_open_to_an_unauthenticated_caller() -> None:
    """The webhook case: no session, no token, must still reach the endpoint."""
    client = _app(build_access([]), email=None)
    assert client.post("/thing/webhook").status_code == 200
    # ...while everything else on the same router is still refused.
    assert client.get("/thing/list").status_code == 401


def test_gate_401s_anonymous_and_403s_a_signed_in_member() -> None:
    assert _app(build_access([]), email=None).get("/thing/list").status_code == 401
    assert _app(build_access(["feature:chat"])).get("/thing/list").status_code == 403


def test_path_parameters_cannot_impersonate_an_exempt_route() -> None:
    """Matching is on the route TEMPLATE, not the concrete URL.

    A member without the feature must not reach a gated route by crafting a
    path parameter that happens to spell an exempt path.
    """
    client = _app(build_access(["feature:chat"]))
    assert client.get("/thing/items/webhook").status_code == 403


def test_service_principal_passes_the_gate() -> None:
    from acb_auth.access import SERVICE_ACCESS

    client = _app(SERVICE_ACCESS, email="system:internal")
    assert client.get("/thing/list").status_code == 200


# ── The real routers ────────────────────────────────────────────────────────

GATED_ROUTERS: dict[str, set[str]] = {
    # module → route templates deliberately exempt from the feature gate.
    "gateway.routes.whatsapp": {
        "/whatsapp/webhook",
    },
    "gateway.routes.email": {
        # The OAuth callback left this set in EM-T1a: it runs behind the
        # session now (email_app_master_plan.md §10.4.1, risk R-4).
        "/email/webhook/microsoft",
        # WS-17 SG-1 (D-EM-68): a mail reader fetches a signature logo with
        # no session. The 256-bit token is the capability, read under
        # tenant_session(org) and RLS. It is in main.PUBLIC_ROUTES too.
        "/email/signature-image/{org}/{token}.{ext}",
    },
    "gateway.routes.notes": {
        "/notes/meetings/{meeting_id}/live/segment",
        "/notes/stt/bot-live-token",
        # Task 4126: the meeting-bot worker polls this to decide whether to
        # keep paying for streaming ASR. Same bot-token auth as the two above.
        # The route binds the tenant of the meeting through the SECURITY
        # DEFINER `notes_meeting_org`, and the router exempts it too.
        "/notes/meetings/{meeting_id}/live/wanted",
    },
    "gateway.routes.tasks": set(),
    # WS-26 — the native CRM. No exemptions and none expected: every /crm route
    # is a member-facing read or write, there is no provider webhook and no
    # worker callback in the package, and WS-26b's importer will be gated on
    # `admin:access:manage` ON TOP of the feature rather than exempted from it.
    # This entry is the registry's OPINION that /crm must stay gated — the
    # router carrying a gate is not self-evidence, which is why the module is
    # named here deliberately rather than discovered.
    "gateway.routes.crm": set(),
    # WS-27 — native project management. No exemptions and none expected: every
    # /projects route is member-facing, and WS-27b's ClickUp importer will be
    # gated on `admin:access:manage` ON TOP of the feature rather than exempted
    # from it. Same registry-as-opinion rule as the CRM entry above — and it
    # matters more here, because this feature gates DATA as well as navigation:
    # a route that lost its gate would expose another department's work, not
    # just a nav pane.
    "gateway.routes.projects": set(),
    # The People Center's directory. Registered here rather than left out,
    # because this registry is hand-maintained: a router absent from it is not
    # "passing", it is unchecked — and this one serves a person's skills,
    # capacity and open work.
    "gateway.routes.people": set(),
    "gateway.routes.chat": set(),
    # WS-47 WAC-1 — Chat on WhatsApp (`/me/whatsapp-link`). Gated on
    # `feature:chat`, because the run of WAC-3 is a Chat run. No exemptions:
    # both routes serve the signed-in member, and the webhook stays on the
    # `/whatsapp` router.
    "gateway.routes.whatsapp_channel": set(),
    # WS-59 RE-1a — Reach (`/reach/preview`, `/reach/brief`), and RE-5
    # `/reach/tell-me`. Gated on `feature:chat`, because Reach speaks through
    # the WhatsApp channel. No exemptions: each route serves the signed-in
    # member only.
    "gateway.reach.routes": set(),
    # WS-66 PN-1 — web push (`/push/public-key`, `/push/subscriptions`,
    # `/push/test`). Gated on `feature:chat`, as `/reach` is. No exemptions:
    # each route serves the signed-in member's own devices only.
    "gateway.push.routes": set(),
    # WS-BRIEF BR-2c-1 — `GET /brief/today`, the member's stored brief.
    # Gated on `feature:chat`, as the chat's first turn is. No exemptions:
    # the route serves the signed-in member's own run only.
    "gateway.routes.brief_today": set(),
    "gateway.routes.actions": set(),
    "gateway.routes.integrations": set(),
    # WS-54 — the three routers of the Integrations console. Each one is
    # gated on `feature:integrations` at the router, and none was named here
    # until WS-55 EA-4b. That left them unchecked. The client-metadata
    # document of IN-8a is exempt from the feature gate only: it names
    # nobody, and an auth server fetches it with no session.
    "gateway.routes.integrations_connections": set(),
    "gateway.routes.integrations_skills": set(),
    "gateway.routes.integrations_mcp_oauth": {
        "/integrations/mcp/oauth/client-metadata",
    },
    # WS-55 EA-4b — every agent connection of the org. Gated on
    # `feature:integrations` AND `integrations:manage`, so the AI agents view
    # of a member who holds neither cannot reach it. The member's own pair is
    # `/agent-access/connections`, which needs no feature (D-EA-9).
    "gateway.routes.integrations_agents": set(),
    # WS-54 GH-3 — the connect flow of the Metorite GitHub App. Gated on
    # `feature:integrations`, and each route also needs `integrations:manage`.
    # No exemption: the callback runs behind the member session through the
    # BFF. The webhook is a separate router in PUBLIC_ROUTES.
    "gateway.routes.github.connect": set(),
    # API-2 — the connect flow of an API template (Zoho Books). Gated on
    # `feature:integrations` after the `API_CONNECTIONS_ORGS` 404, and each
    # route also needs `integrations:manage`. No exemption: the callback runs
    # behind the member session through the CRM BFF callback.
    "gateway.routes.integrations_api_connect": set(),
    # MIR-1b — the three routes of the Salesforce mirror. Gated on
    # `feature:integrations` after the two flag 404s, and each route also
    # needs `integrations:manage`. No exemption.
    "gateway.routes.integrations_salesforce_mirror": set(),
    # WS-LNK LNK-2 — the approve form of a local connector. Gated on
    # `feature:integrations` after the `LINK_CONNECTOR_ORGS` 404, and each
    # route also needs `integrations:manage`. No exemption: the program's two
    # public routes live on the agent edge, not here.
    "gateway.routes.integrations_connectors": set(),
    "gateway.routes.workflows": {
        "/workflows/hooks/{hook_token}",
    },
}


#: Routers that deliberately carry **no** feature gate, with the reason.
#:
#: The point of this second registry is that "unchecked" and "deliberately
#: open" must not look the same. A router absent from `GATED_ROUTERS` is
#: unchecked — nobody decided anything about it. A router named HERE is one
#: somebody argued for, and the argument is next to it.
#:
#: Every route on an ungated router is asserted below to be **self-scoped**:
#: the person is never taken from the request. Two halves, and the second is
#: the one that matters —
#:
#:   1. no path parameter names a PERSON, and
#:   2. every endpoint resolves the row through the self predicate
#:      (`_my_row` / `find_self_row`).
#:
#: ⚠️ **Refined by WS-28k, deliberately.** This first forbade *any* path
#: parameter, which was a proxy for the real invariant and a good enough one
#: until a route needed to address a child row: `/me/absences/{absence_id}`
#: names a SPAN, not a person, and forbidding it would have forced an awkward
#: URL to satisfy a test rather than a rule. A fence should assert the property
#: it protects — the same correction the People registration test's
#: "Center-forked path" check needed.
UNGATED_ROUTERS: dict[str, str] = {
    "gateway.routes.people.selfservice": (
        "WS-28g-2 / people_center_app.md D-PC-15 — `/people/me`. The directory "
        "is gated on `feature:people`, which is `is_default false`; gating the "
        "self surface on it meant an ordinary colleague could not open their "
        "own profile, which is the one thing that surface exists for. Same "
        "argument as the ungated `/access` pane. Every path here is the literal "
        "`/me`, so there is no id to supply and no other row to reach."
    ),
}


@pytest.mark.parametrize("module", sorted(UNGATED_ROUTERS))
def test_an_ungated_router_carries_a_reason(module: str) -> None:
    assert UNGATED_ROUTERS[module].strip(), f"{module} is ungated with no reason"


@pytest.mark.parametrize("module", sorted(UNGATED_ROUTERS))
def test_no_ungated_route_takes_a_person_from_the_request(module: str) -> None:
    """A `{person_id}` here would turn "we check the id is yours" into the only
    thing standing between an ungranted caller and the whole roster — and that
    check is exactly the kind a later refactor drops silently."""
    for route in _routes(module):
        for param in re.findall(r"\{([a-z_]+)\}", route.path):
            assert "person" not in param and param not in {"id", "email"}, (
                f"{module} {route.path} takes a person from the path on an "
                "UNGATED router."
            )


@pytest.mark.parametrize("module", sorted(UNGATED_ROUTERS))
def test_every_ungated_endpoint_resolves_the_person_from_the_identity(
        module: str) -> None:
    """**The half that actually protects the roster.**

    Whatever else a route takes, the PERSON comes from the authenticated
    identity — so there is no id to validate and nothing for a later change to
    forget. A route that stopped calling the self resolver would be one that
    got its person from somewhere else, which is the whole failure mode.
    """
    for route in _routes(module):
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            continue
        body = inspect.getsource(endpoint)
        assert "_my_row(" in body or "find_self_row(" in body, (
            f"{module} {route.path} does not resolve the person from the "
            "caller's identity — see people_center_app.md D-PC-15."
        )


@pytest.mark.parametrize("module", sorted(UNGATED_ROUTERS))
def test_an_ungated_router_still_resolves_an_identity(module: str) -> None:
    """Ungated is not unauthenticated. Every route still takes a UserContext —
    without one there is no self to resolve, and the route would be answering
    for nobody."""
    for route in _routes(module):
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            continue
        params = inspect.signature(endpoint).parameters.values()
        assert any("UserContext" in str(p.annotation) for p in params), (
            f"{module} {route.path} is ungated AND takes no identity"
        )


#: Routers whose routes check a feature PER ITEM, not once at the router.
#:
#: The command bar's routes (`navigation_shell.md` §6.3) serve every app at
#: once. A member who holds Email and not Projects must get Email's answer, so
#: a router-level gate on one feature would be wrong. Each provider checks its
#: own app's feature instead, before it calls that app.
#:
#: ⚠️ ROUTE BY ROUTE, with the argument beside each. A route added to such a
#: router fails `test_every_delegated_route_is_named` until somebody names it
#: here and says where its gate is (security review of NS-4a, 2026-10-08: a
#: router in neither registry is unchecked, and NS-4b adds routes to this one).
DELEGATED_ROUTERS: dict[str, dict[str, str]] = {
    "gateway.routes.shell": {
        "/shell/manifest": (
            "PKG-5b part 2. The resolve keeps a claim that names a feature only "
            "when `user.can_use_feature(payload.feature)` holds, so a member "
            "without the app's feature gets no claim of it. A claim with no "
            "feature is open to every member (spec §5.2 step 3) "
            "(`test_package_host_resolve.py::test_a_feature_the_viewer_lacks_hides_the_entry`, "
            "`test_package_host_resolve_r8.py` case 5). The tenant is the bound "
            "session under FORCE RLS and the viewer is `user.email`. The route "
            "reads no input but `If-None-Match`, and the flag "
            "`PACKAGE_HOST_ORGS` answers 404 first."
        ),
        "/shell/layout": (
            "PKG-17a. The org default of the shell layout is a UI default and "
            "grants nothing. `GET` is open to every signed-in member, who reads "
            "only their own org's document (the tenant is the bound session "
            "under FORCE RLS, never a request value). `PUT` needs "
            "`admin:settings:manage`. Both answer 404 first for an org outside "
            "`PACKAGE_HOST_ORGS` "
            "(`test_shell_layout.py::test_flag_off_is_404_before_403`, "
            "`test_a_non_admin_put_is_403`, `test_shell_layout_r8.py`)."
        ),
        "/shell/search": (
            "NS-4a. Each provider in `PROVIDERS` checks "
            "`user.has_permission('feature:<app>')` before it calls the app's own "
            "search, and a member without the app gets no group "
            "(`test_shell_search.py::TestTheFeatureGate`)."
        ),
        "/shell/intent": (
            "NS-4b. The coordinator offers the model only `held_jobs(user)`, each "
            "job gated on its app's feature, and never returns a job outside that "
            "list (`test_shell_intent.py::TestTheModelSeesOnlyWhatTheMemberCanOpen`). "
            "It reads no app data: a job is a link to a form the member then fills."
        ),
        "/shell/needs": (
            "NS-3 slice A. Each provider in `needs.PROVIDERS` checks "
            "`user.has_permission('feature:<app>')` before it calls the app's own "
            "read, and a member without the app gets no row and the source "
            "`absent` (`test_shell_needs.py::TestTheFeatureGate`)."
        ),
        "/shell/feed": (
            "WS-58 MD-1a. The same run of `needs.REGISTRY`: each provider checks "
            "every feature in its `features` (and the admin test where it names "
            "one) before it calls the app's own read. The Calendar provider "
            "needs both `feature:tasks` and `feature:projects`, and a member "
            "without either gets no card and the source `absent` "
            "(`test_shell_feed.py::TestTheCalendarGates`)."
        ),
        "/shell/feed/prefs": (
            "WS-58 MD-2d. It needs no feature, as `/auth/me/shell` needs none: "
            "it reads and writes the caller's own `user_settings.my_day_prefs` "
            "row, keyed on the session's address in the bound tenant, and the "
            "body cannot name a member or an organization "
            "(`test_my_day_prefs.py::TestTheMember`). It reads no app data."
        ),
        "/shell/feed/state": (
            "WS-58 MD-2a. It reads no app data and calls no app. It writes only "
            "the caller's own rows of `my_day_card_state`, keyed on the session's "
            "member in the bound tenant, so it needs no feature, as "
            "`/auth/me/shell` needs none. A body that names a member or an org "
            "gets 422 (`test_my_day_state.py::TestTheBodyContract`, "
            "`test_my_day_state_r8.py::TestTheTenancyBoundary`)."
        ),
        "/shell/feed/open-chat": (
            "NDG-3. `item_chat._require_on` answers 404 with ITEM_CHAT_ORGS off, for "
            "a signed agent, and without `feature:chat`. The item is read again with "
            "the providers of `/shell/feed`, each behind its own app's gate. Fence: "
            "tests/unit/test_item_chat_r8.py."
        ),
        "/shell/feed/open-item": (
            "WN-4. `open_item._require_on` answers 404 with Reach and ITEM_CHAT_ORGS off "
            "for the org, and for a signed agent. The key counts only in a message to "
            "the session's member, and the item is read again with the providers of "
            "`/shell/feed`, each behind its own app's gate. Fence: "
            "tests/unit/test_reach_open_link_r8.py."
        ),
        "/shell/feed/decide-measure": (
            "WS-58 MD-6a-3. It needs `ADMIN_PERMISSION` through "
            "`require_permission`, and a member without it gets 403 "
            "(`test_feed_measure.py::TestTheAdminGate`). It reads no app data, "
            "only counts from `my_day_judgments`, `my_day_card_state` and the "
            "zone column of `user_settings`, of the bound org, and it takes no org "
            "and no member from the request "
            "(`test_feed_measure_r8.py::TestTheTenancyBoundary`)."
        ),
        "/shell/setup": (
            "OB-1a. It needs no feature, as `/shell/feed/prefs` needs none. Each "
            "step of `setup_status.REGISTRY` carries its own permission and "
            "feature, and the route passes the session's own checks, so a "
            "member never sees a step of an app they lack. It reads rows of the "
            "caller only, in the bound tenant, and a signed agent gets 404. The "
            "route takes no member and no org from the request "
            "(`test_setup_status_r8.py`, `test_setup_status_source.py`)."
        ),
        "/shell/setup/company": (
            "SH-12. `SETUP_HEALTH_ORGS` off gives 404, and so does a signed agent. "
            "Then it needs `admin:members:read`, or 403. Each row checks the access "
            "rule of its own app (`Step.app_rule`): `user.can_use_feature`, and for "
            "the CRM also `require_crm_access`. It answers states, dates and counts "
            "of the bound org, never content and never an address of a connection "
            "(`test_setup_company.py`, `test_setup_company_r8.py`)."
        ),
        "/shell/setup/company/{item_id}": (
            "SH-12. The gates of `/shell/setup/company`, then the permission of the "
            "act of the item, or `admin:settings:manage` for an item with none. A "
            "row that the admin may not see is 404. It writes only the one key "
            "`setup` of `org_settings`, in the bound org, and the body names no "
            "member and no org (`test_setup_company.py`, `test_setup_company_r8.py`)."
        ),
        "/shell/connect": (
            "OB-15a. `CONNECT_SURFACES_ORGS` off gives 404, and so does a signed "
            "agent. Each surface checks its own features through "
            "`user.can_use_feature`, so a member never sees a row of an app they "
            "lack, and an org act needs `admin:access:manage`. The answer holds "
            "states of the caller's own connections and of the org's, never an "
            "owner or an address. The route takes no member and no org from the "
            "request (`test_connect_surfaces.py`, `test_connect_surfaces_r8.py`)."
        ),
        "/shell/waiting": (
            "WS-AP AP-1a. `WAITING_ORGS` answers 404 first, and a signed agent "
            "gets 404. Each provider in `waiting.PROVIDERS` checks the features "
            "of its app's own route through `Provider.held_by` before it calls "
            "that route's read. `held_write` also needs `ADMIN_PERMISSION`. "
            "`app_request` has no feature, as its own routes have none: the "
            "flag and agent access gate it, and it lists the member's own rows. "
            "The route takes no member and no org from the request "
            "(`test_waiting_seam_r8.py`)."
        ),
        "/shell/waiting/count": (
            "WS-AP AP-1a. The same run of `waiting.PROVIDERS` and the same "
            "gates as `/shell/waiting` (`test_waiting_seam_r8.py`)."
        ),
    },
    "gateway.retrieval.company": {
        "/search/company": (
            "WS-61 KR-1. The route asks each source of "
            "`gateway.retrieval.sources.REGISTRY`, and `Source.find` checks "
            "`user.has_permission('feature:<app>')` before it calls the app's own "
            "search. A member without the app gets no hit and no call "
            "(`test_company_search_sources.py::TestTheFeatureGate`). The CRM "
            "source also applies the kill switch and the access rule. The route "
            "takes no member and no org from the request "
            "(`test_company_search_sources.py::TestTheRouteTakesNoTenant`)."
        ),
    },
    "gateway.retrieval.names": {
        "/search/names": (
            "WS-FIND FIND-5. `FIND_ORGS` answers 404 first. The route asks only "
            "a source that `Source.reaches` the member: `feature:<app>` and the "
            "app's switch. The CRM source also applies the access rule, and a "
            "refusal gives no row (`test_resolve_name_tool.py`). The route takes "
            "no member and no org from the request "
            "(`test_resolve_name_tool.py::TestTheRouteTakesNoTenant`). FIND-6b: "
            "a member row comes through People, so it needs `feature:people`. The "
            "saved names are the session member's own, read only with the "
            "assistant profile on for the org (`sources.aliases_reach`)."
        ),
    },
}


@pytest.mark.parametrize("module", sorted(DELEGATED_ROUTERS))
def test_every_delegated_route_is_named(module: str) -> None:
    served = {route.path for route in _routes(module)}
    named = set(DELEGATED_ROUTERS[module])
    assert served == named, (
        f"{module}: routes {sorted(served - named)} have no named gate, "
        f"and {sorted(named - served)} are named but gone"
    )
    for path, why in DELEGATED_ROUTERS[module].items():
        assert why.strip(), f"{module} {path} delegates its gate with no reason"


def test_the_shell_providers_each_name_a_feature() -> None:
    from gateway.routes.shell.search import PROVIDERS

    for app, (feature, _label, _fn) in PROVIDERS.items():
        assert feature and feature.isidentifier(), f"provider {app} has no feature"

    from gateway.routes.shell.needs import PROVIDERS as NEEDS

    for source, (feature, _fn) in NEEDS.items():
        assert feature and feature.isidentifier(), f"needs provider {source} has no feature"

    from gateway.routes.shell.needs import REGISTRY

    for source, provider in REGISTRY.items():
        assert provider.features, f"feed provider {source} has no feature"
        for feature in provider.features:
            assert feature.isidentifier(), f"feed provider {source} names {feature!r}"


def test_the_two_registries_do_not_overlap() -> None:
    """A module cannot be both. If one grows routes of the other kind, it needs
    splitting, not two entries."""
    assert not set(GATED_ROUTERS) & set(UNGATED_ROUTERS)
    assert not set(DELEGATED_ROUTERS) & (set(GATED_ROUTERS) | set(UNGATED_ROUTERS))


def _routes(module: str):
    return importlib.import_module(module).router.routes


@pytest.mark.parametrize("module", sorted(GATED_ROUTERS))
def test_every_gated_router_actually_carries_a_gate(module: str) -> None:
    """Guards the wiring: a router that lost its dependency fails here."""
    for route in _routes(module):
        deps = getattr(route, "dependencies", [])
        names = [getattr(d, "dependency", None) for d in deps]
        assert any(
            getattr(n, "__qualname__", "").startswith("require_feature_router")
            for n in names
        ), f"{module} {route.path} is not behind require_feature_router"


@pytest.mark.parametrize("module,exempt", sorted(GATED_ROUTERS.items()))
def test_no_unexempted_machine_entrypoint(module: str, exempt: set[str]) -> None:
    """Every route with no user context is either exempt or a plain UI read.

    A route that takes no ``UserContext`` is a candidate machine entrypoint.
    If a new one is added without an exemption, this fails loudly instead of
    silently breaking ingestion in production.
    """
    # `/tasks/providers` was the one entry until S8 PR 1 deleted the route.
    known_userless_ui_reads: set[str] = set()
    for route in _routes(module):
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None:
            continue
        try:
            params = inspect.signature(endpoint).parameters.values()
        except (TypeError, ValueError):
            continue
        has_user = any(
            "UserContext" in str(p.annotation) or p.name in ("user", "_user", "admin")
            for p in params
        )
        if has_user:
            continue
        assert route.path in exempt or route.path in known_userless_ui_reads, (
            f"{route.path} takes no user context and is not exempt — if it is a "
            f"machine entrypoint the gate will break it; if it is a UI read, "
            f"add it to known_userless_ui_reads."
        )


@pytest.mark.parametrize("module,exempt", sorted(GATED_ROUTERS.items()))
def test_exemptions_match_real_routes(module: str, exempt: set[str]) -> None:
    """A typo'd exemption is dead text that silently gates a machine callback."""
    live = {r.path for r in _routes(module)}
    assert exempt <= live, f"{module}: exemptions not matching any route: {exempt - live}"


def _wired_exemptions(module: str) -> set[str]:
    """The ``exempt=[...]`` list a router really passes to the gate.

    ``require_feature_router`` keeps it in the closure of ``_check`` as
    ``exempt_paths``. Reading it there means the test sees the code, not a
    copy of it.
    """
    found: set[frozenset[str]] = set()
    for route in _routes(module):
        for dep in getattr(route, "dependencies", []):
            fn = getattr(dep, "dependency", None)
            if not getattr(fn, "__qualname__", "").startswith("require_feature_router"):
                continue
            paths = inspect.getclosurevars(fn).nonlocals.get("exempt_paths")
            if paths is not None:
                found.add(frozenset(paths))
    assert len(found) == 1, f"{module}: expected one gate, found {len(found)}"
    return set(next(iter(found)))


#: Routers this fence covers. A run over every router on 2026-10-02 found
#: ``gateway.routes.notes`` declaring ``/notes/meetings/{meeting_id}/live/wanted``
#: exempt while its router did not exempt it. Task 4126 wired the exemption,
#: so notes is checked too.
_WIRED_CHECKED = ("gateway.routes.email", "gateway.routes.notes")


@pytest.mark.parametrize("module", _WIRED_CHECKED)
def test_the_wired_exemptions_equal_the_declared_ones(module: str) -> None:
    """R7 fence (EM-T3b review F1). ``GATED_ROUTERS`` is the registry of
    record, and the router's own ``exempt=[...]`` must equal it both ways.

    Before this, the registry only had to name real routes. An exemption
    added in code, such as ``/email/oauth/{provider}/app``, left every case
    green while it took a route out of the feature gate.
    """
    assert _wired_exemptions(module) == GATED_ROUTERS[module]
