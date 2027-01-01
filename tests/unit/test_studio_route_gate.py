"""The gate of every AI Studio route (STU-J1-1), the hermetic half.

Spec: ``project-docs/specs/ai_studio.md`` §9 and §14 J1, and the owner's
answers STU-Q4 and STU-Q4b (§12). Code: the one router of
``gateway/routes/studio/actions.py``, which carries
``require_feature_router("studio")``. ``invoke.py``, ``packages.py`` and
``skills.py`` register their routes on it. The R8 half, with the real role
bundles of ``provision_org_roles`` and the real ``resolve_access``, is
``test_studio_route_gate_r8.py``.

**Acceptance (J1-1).**

a. A member without ``feature:studio`` gets 403 on each Studio route.
b. The interim gate of B1 is gone. A member with only ``feature:workflows``
   gets 403 on each route, when ``STUDIO_ORGS`` holds the org and when it
   does not. So the 403 of the gate comes before the 404 of the switch.
c. A holder of ``feature:studio`` passes the gate on each route. With the
   org outside ``STUDIO_ORGS``, each route answers 404, and no handler reads
   a store.
d. The router carries one feature gate, ``feature:studio``. No route adds a
   second gate. Only the org and group install of WS-PKG PKG-8b, its
   uninstall of PKG-8e, the member of a run with no viewer of WS-STU B6a, the
   share with people of J2b-2, the list, the approve and the reject of
   WS-STU J2b-1, and the list, the approve, the reject and the unshare of the
   skill share of J2c read ``studio:publish``, in their handlers. Such an install
   is a share to others (D180.3, ``package_host.md`` §6.1), and J2b-1 is its
   review. No other route reads it. The fence reads the syntax tree, so a second read
   in another quote style fails too.
e. ``EXPECTED_ROUTES`` pins the routes. A new route fails here until a person
   adds it, and so adds its 403 case.
f. No file of ``routes/studio`` names the ``workflows`` gate.
g. In a chat, a Studio tool that a member without the feature runs gets the
   refusal text, and the handler never runs.
h. The R8 half is in the ``--must-run`` list of the CI skip guard.
i. A member with a ``feature:workflows`` deny override passes the gate. The
   owner accepted this edge on 2026-11-06 (task 1199, D180).

**The mutations (R7).** Each ran on 2026-11-05, M1 again on 2026-11-06
with 16 routes, and each test named here went red.

* M1: in ``actions.py``, restore ``require_feature_router("workflows")``.
  116 tests went red: ``test_a_workflows_member_gets_403_on_each_route`` (32),
  ``test_a_member_without_studio_gets_403_on_each_route`` (32, the two
  override cases), ``test_a_studio_holder_passes_the_gate_on_each_route``
  (16), ``test_a_workflows_deny_override_no_longer_closes_studio`` (16),
  ``test_no_route_adds_a_second_gate_or_the_share_verb`` (16),
  ``test_the_router_carries_one_feature_gate_and_it_is_studio``,
  ``test_no_studio_file_names_the_workflows_gate`` and both chat tests. The
  R8 half went red too (its docstring names the tests).
* M2: add ``GET /studio/ping`` to the router with no case here. Red:
  ``test_expected_routes_are_the_routes_of_the_router``.
* M3: add ``dependencies=[require_permission("studio:publish")]`` to the
  publish route. Red: ``test_no_route_adds_a_second_gate_or_the_share_verb``
  and ``test_a_studio_holder_passes_the_gate_on_each_route`` (the
  ``feature:studio`` and ``feature:*`` holders) on that route, and
  ``test_the_share_verb_is_read_by_the_install_only``.
* M5: remove ``"studio"`` from ``FEATURES`` and ``"studio:publish"`` from
  ``CAPABILITIES``. Red: ``test_the_share_verb_is_read_by_the_install_only``,
  and the pins in ``test_org_access_control.py`` and
  ``test_auth_me_features.py``.
* M6 (STU-A5c-2 fix round 1): read ``ADMIN_RIGHT`` in ``install_package``,
  or the text ``"admin:members:manage"`` in a function of another module of
  ``routes/studio``. Red: ``test_the_admin_right_is_read_by_the_delete_mode_only``.
  ``test_a_second_read_of_the_admin_right_fails`` runs both changes on the
  real sources on each run, and holds the scan to them.
"""

from __future__ import annotations

import inspect
import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from gateway.routes.studio import actions

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_STUDIO_DIR = _ROOT / "apps/services/gateway/gateway/routes/studio"

ORG = str(uuid.uuid4())
ANA = "ana@example.test"

#: Every route of the Studio router, as ``(method, path template)``.
#: ⚠️ A route that you add to the router fails
#: ``test_expected_routes_are_the_routes_of_the_router`` until you add it
#: here. The parametrized 403 tests then cover it.
EXPECTED_ROUTES: tuple[tuple[str, str], ...] = (
    # B1, the action catalog.
    ("GET", "/studio/actions"),
    # F2a, the skill routes.
    ("GET", "/studio/skills"),
    ("POST", "/studio/skills"),
    # TOF rung 1 (task 3830): does a saved skill match these words.
    ("POST", "/studio/skills/match"),
    ("GET", "/studio/skills/{skill_id}"),
    ("GET", "/studio/skills/{skill_id}/versions/{version}"),
    ("POST", "/studio/skills/{skill_id}/versions"),
    ("GET", "/studio/skills/{skill_id}/versions"),
    ("POST", "/studio/skills/{skill_id}/undo"),
    ("PATCH", "/studio/skills/{skill_id}/state"),
    # WS-STU J2c, the share of a skill with the org.
    ("POST", "/studio/skills/{skill_id}/versions/{version}/share"),
    ("GET", "/studio/skill-shares"),
    ("POST", "/studio/skills/{skill_id}/versions/{version}/share/approve"),
    ("POST", "/studio/skills/{skill_id}/versions/{version}/share/reject"),
    ("DELETE", "/studio/skills/{skill_id}/share"),
    # WS-STU J2d (TOF-4b), the owner's read of the share. It reads no right.
    ("GET", "/studio/skills/{skill_id}/share"),
    # TOF-3b F4b, the test run of a skill.
    ("POST", "/studio/skills/{skill_id}/tests/run"),
    # TOF-3a F12c, the history, the repair and the approve of a skill.
    ("GET", "/studio/skills/{skill_id}/runs"),
    ("POST", "/studio/skills/{skill_id}/repairs"),
    ("POST", "/studio/skills/{skill_id}/repairs/{proposal_id}/approve"),
    # A5, the package routes.
    ("POST", "/studio/packages"),
    # K1a, the template list and the one-step create from a template.
    ("GET", "/studio/templates"),
    ("POST", "/studio/packages/from-template"),
    ("GET", "/studio/packages"),
    ("GET", "/studio/packages/{package_id}"),
    ("PUT", "/studio/packages/{package_id}/draft"),
    # WS-STU ONE-3, the draft as a folder (behind STUDIO_FOLDER_ORGS).
    ("GET", "/studio/packages/{package_id}/tree"),
    ("PUT", "/studio/packages/{package_id}/tree"),
    # STU-ONE-5, the two checks and the create from a folder (same flag).
    ("POST", "/studio/packages/{package_id}/tree/check"),
    ("POST", "/studio/folder/check"),
    ("POST", "/studio/packages/tree"),
    # WS-STU G8a, the draft files of a package (behind the code-right gate).
    ("GET", "/studio/packages/{package_id}/files"),
    ("PUT", "/studio/packages/{package_id}/files"),
    # WS-STU G16c-1, the compile results of the draft screens.
    ("GET", "/studio/packages/{package_id}/files/check"),
    ("PUT", "/studio/packages/{package_id}/files/check"),
    # L1b D4: the screen files of the approved installed version that the caller sees.
    ("GET", "/studio/packages/{package_id}/screen"),
    # WS-STU LOOK-4c-1, the layout report of the first page of a draft.
    ("GET", "/studio/packages/{package_id}/layout-report"),
    ("PUT", "/studio/packages/{package_id}/layout-report"),
    # STU-LOGO (task 5588): the logo of an app.
    ("GET", "/studio/packages/{package_id}/logo"),
    ("POST", "/studio/packages/{package_id}/logo"),
    ("PUT", "/studio/packages/{package_id}/logo"),
    # STU-ART (task 6523): the graphics of an app.
    ("GET", "/studio/packages/{package_id}/assets"),
    ("GET", "/studio/packages/{package_id}/assets/{name}"),
    ("POST", "/studio/packages/{package_id}/assets/{name}"),
    ("PUT", "/studio/packages/{package_id}/assets/{name}"),
    ("DELETE", "/studio/packages/{package_id}/assets/{name}"),
    # C11b, the CSV import of an object.
    ("POST", "/studio/packages/{package_id}/objects/{object_name}/import"),
    ("POST", "/studio/packages/{package_id}/objects/{object_name}/import/preview"),
    # WS-STU D13b, the file of one record.
    ("GET", "/studio/packages/{package_id}/objects/{object_name}/records/{record_id}/files/{file_id}"),
    # STU-FILE slice 2, the upload of a file to a file field.
    ("POST", "/studio/packages/{package_id}/objects/{object_name}/files"),
    ("POST", "/studio/packages/{package_id}/versions"),
    ("GET", "/studio/packages/{package_id}/versions"),
    ("GET", "/studio/packages/{package_id}/versions/{version}"),
    # G17 routes (task 5293), the save history of a draft.
    ("GET", "/studio/packages/{package_id}/revisions"),
    ("GET", "/studio/packages/{package_id}/revisions/{seq}"),
    ("POST", "/studio/packages/{package_id}/revisions/{seq}/revert"),
    # A5c-1, the package delete.
    ("GET", "/studio/packages/{package_id}/delete-preview"),
    ("DELETE", "/studio/packages/{package_id}"),
    # WS-PKG PKG-8b, the org and group install.
    ("POST", "/studio/packages/{package_id}/install"),
    # WS-STU J6b-1, what the install asks the installer to agree to.
    ("GET", "/studio/packages/{package_id}/install/consent"),
    # WS-PKG PKG-8e, the org and group uninstall.
    ("DELETE", "/studio/packages/{package_id}/install"),
    # WS-STU B6a, the member of a run with no viewer.
    ("PUT", "/studio/packages/{package_id}/install/run-as"),
    # WS-STU B6c-2, the consent of that member and its withdraw.
    ("POST", "/studio/packages/{package_id}/install/run-as/consent"),
    ("DELETE", "/studio/packages/{package_id}/install/run-as/consent"),
    # WS-STU SHARE-1a, the roles of the members of an install.
    ("GET", "/studio/packages/{package_id}/install/roles"),
    ("PUT", "/studio/packages/{package_id}/install/roles"),
    # WS-STU SHARE-1c-3a, what a change of the roles does, before it happens.
    ("POST", "/studio/packages/{package_id}/install/roles/check"),
    # STU-B6c-3b, the installs that name the session member in run_as.
    ("GET", "/studio/run-as/consent"),
    # WS-STU J2b-2, the share with people.
    ("POST", "/studio/packages/{package_id}/share"),
    # WS-STU J2b-5, the per-person unshare.
    ("DELETE", "/studio/packages/{package_id}/share/{email}"),
    # WS-PKG PKG-10d, Keep and Restore of the private install.
    ("POST", "/studio/packages/{package_id}/keep"),
    ("POST", "/studio/packages/{package_id}/restore"),
    # SBX-12d, a member removes their own repair pin.
    ("DELETE", "/studio/packages/{package_id}/pin"),
    # WS-PKG PKG-10e-1, the lifetime read of the private install.
    ("GET", "/studio/packages/{package_id}/lifetime"),
    # WS-STU SHARE-3a-1, who can use the app, for its owner.
    ("GET", "/studio/packages/{package_id}/audience"),
    # WS-STU SHARE-3a-3a, what a share or an unshare does, before it happens.
    ("POST", "/studio/packages/{package_id}/share/check"),
    # WS-STU J2b-1, the approval for the org.
    ("POST", "/studio/packages/{package_id}/versions/{version}/approval"),
    ("GET", "/studio/approvals"),
    ("POST", "/studio/packages/{package_id}/versions/{version}/approval/approve"),
    # WS-STU I9b-2: the approval of the org account of one version.
    ("POST", "/studio/packages/{package_id}/versions/{version}/approval/account"),
    ("POST", "/studio/packages/{package_id}/versions/{version}/approval/reject"),
    # SBX-6c, the approver's read of one pending version.
    ("GET", "/studio/approvals/{package_id}/versions/{version}"),
    # STU-MCP S3a, the backup of the data (behind STUDIO_DATA_HANDOVER_ORGS).
    ("POST", "/studio/packages/{package_id}/backups"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/records"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files"),
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/files/{file_id}"),
    # STU-MCP S3b-1, the import (behind STUDIO_DATA_MIGRATE_ORGS too).
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/import"),
    # STU-MCP S3c, the restore, and the list and the delete of the page.
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/restore"),
    ("GET", "/studio/packages/{package_id}/backups"),
    ("DELETE", "/studio/packages/{package_id}/backups/{backup_id}"),
    # STU-MCP S3d, the prepared version: the read and the press of the owner.
    ("GET", "/studio/packages/{package_id}/backups/{backup_id}/prepared"),
    ("POST", "/studio/packages/{package_id}/backups/{backup_id}/publish"),
    # I8a, the connections of a draft (Connect in place).
    ("GET", "/studio/packages/{package_id}/connections"),
    # I8b-1a, the ask of an admin and its withdraw.
    ("POST", "/studio/packages/{package_id}/connections/ask"),
    ("DELETE", "/studio/packages/{package_id}/connections/ask"),
    # AF-10a, the saved views of an app.
    ("GET", "/studio/packages/{package_id}/views"),
    ("POST", "/studio/packages/{package_id}/views"),
    ("PATCH", "/studio/packages/{package_id}/views/{view_id}"),
    ("DELETE", "/studio/packages/{package_id}/views/{view_id}"),
    # B2a to B2c, the action door.
    ("POST", "/studio/apps/{app_id}/actions/{action}"),
    # B1b-2, the refresh of the tools of one MCP server.
    ("POST", "/studio/mcp/{server}/refresh"),
    # B1b-3, the approval of the text of one MCP tool.
    ("POST", "/studio/mcp/{server}/tools/{tool}/approve"),
    # SBX-1a, the gap view of an approver (agent_sandbox.md §9.2).
    ("GET", "/studio/tool-gaps"),
    # WS-STU J7a, the admin routes of the code right.
    ("GET", "/studio/settings/code"),
    ("PUT", "/studio/settings/code"),
    ("POST", "/studio/settings/code/pause"),
    ("POST", "/studio/settings/code/resume"),
    # WS-STU G16a, the gate for the caller (no admin right, writes nothing).
    ("GET", "/studio/settings/code/mine"),
)

_PARAMS = {
    "skill_id": str(uuid.uuid4()),
    "package_id": str(uuid.uuid4()),
    "app_id": str(uuid.uuid4()),
    "version": "1",
    # G17 routes, a draft revision.
    "seq": "1",
    "action": "peek",
    "email": "ben@example.test",
    "view_id": str(uuid.uuid4()),
    "server": "github",
    "tool": "get_issue",
    "object_name": "ledger",
    # STU-ART, the name of one graphic.
    "name": "urgent",
    # D13b, the file of one record.
    "record_id": str(uuid.uuid4()),
    "file_id": str(uuid.uuid4()),
    "backup_id": str(uuid.uuid4()),
    "proposal_id": str(uuid.uuid4()),
}

STUDIO = ["feature:studio"]
WORKFLOWS_ONLY = ["feature:workflows"]
GUEST = ["feature:chat", "apps:use:*"]


def _router_routes() -> list[tuple[str, str]]:
    return sorted(
        (m, r.path) for r in actions.router.routes if isinstance(r, APIRoute) for m in r.methods
    )


def _url(path: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: _PARAMS[m.group(1)], path)


def _client(grants: list[str], overrides: list[tuple[str, str]] | None = None) -> TestClient:
    app = FastAPI()
    app.include_router(actions.router)

    def _user() -> UserContext:
        return UserContext(
            email=ANA,
            role=UserRole.EMPLOYEE,
            organization_id=ORG,
            access=build_access(grants, overrides or []),
        )

    app.dependency_overrides[get_current_user] = _user
    return TestClient(app, raise_server_exceptions=False)


def _call(client: TestClient, method: str, path: str) -> httpx.Response:
    body = {} if method in ("POST", "PUT", "PATCH") else None
    return client.request(method, _url(path), json=body)


@pytest.fixture
def no_store(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Each store and session that a handler can reach records a call. A
    test that expects no handler asserts that the list stays empty."""
    reached: list[str] = []

    def _trip(name: str) -> Any:
        def _fn(*_a: Any, **_k: Any) -> Any:
            reached.append(name)
            raise RuntimeError(f"{name} ran")

        return _fn

    from gateway.routes.studio import (
        backups,
        code_settings,
        connections,
        files,
        invoke,
        packages,
        skills,
        tool_gaps,
        views,
    )

    for module in (actions, backups, code_settings, connections, files, invoke, packages, skills,
                   tool_gaps, views):
        if hasattr(module, "_tenant_session"):
            monkeypatch.setattr(module, "_tenant_session", _trip(f"{module.__name__}.session"))
    monkeypatch.setattr(actions, "catalog_rows", _trip("catalog_rows"))
    # B1b-2: the refresh and the cache read of the MCP tools.
    monkeypatch.setattr(actions.mcp_tools, "refresh", _trip("mcp_tools.refresh"))
    monkeypatch.setattr(actions.mcp_tools, "catalog_tools", _trip("mcp_tools.catalog_tools"))
    # B1b-3: the approval of the text of one tool.
    monkeypatch.setattr(actions.mcp_tools, "approve_tool", _trip("mcp_tools.approve_tool"))
    monkeypatch.setattr(actions, "package_rows", _trip("package_rows"))
    return reached


def _open(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", value)


# ── e. The pinned routes ───────────────────────────────────────────────────


def test_expected_routes_are_the_routes_of_the_router() -> None:
    assert _router_routes() == sorted(EXPECTED_ROUTES), (
        "The Studio router changed. Add the new route to EXPECTED_ROUTES, so "
        "the 403 tests of J1 cover it."
    )


# ── d. One gate, and it is `feature:studio` ───────────────────────────────


def _permissions_of(call: Any) -> list[str]:
    """The permission strings that a gate closure of ``acb_auth.deps`` holds:
    ``permission`` (``require_feature_router``) or ``required``
    (``require_permission`` and ``require_any_permission``)."""
    try:
        names = inspect.getclosurevars(call).nonlocals
    except (TypeError, ValueError):
        return []
    found: list[str] = []
    if isinstance(names.get("permission"), str):
        found.append(names["permission"])
    if isinstance(names.get("required"), tuple):
        found += [p for p in names["required"] if isinstance(p, str)]
    return found


def _gates_of(route: APIRoute) -> list[str]:
    seen: list[str] = []
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if dep.call is not None:
            seen += _permissions_of(dep.call)
        stack.extend(dep.dependencies)
    return seen


def test_the_router_carries_one_feature_gate_and_it_is_studio() -> None:
    assert len(actions.router.dependencies) == 1
    assert _permissions_of(actions.router.dependencies[0].dependency) == ["feature:studio"]


@pytest.mark.parametrize("method,path", EXPECTED_ROUTES)
def test_no_route_adds_a_second_gate_or_the_share_verb(method: str, path: str) -> None:
    route = next(
        r
        for r in actions.router.routes
        if isinstance(r, APIRoute) and r.path == path and method in r.methods
    )
    assert _gates_of(route) == ["feature:studio"], (method, path)


# ── a, b. 403 before the handler ──────────────────────────────────────────


@pytest.mark.parametrize("listed", ["", "*"])
@pytest.mark.parametrize("method,path", EXPECTED_ROUTES)
def test_a_workflows_member_gets_403_on_each_route(
    monkeypatch: pytest.MonkeyPatch,
    no_store: list[str],
    method: str,
    path: str,
    listed: str,
) -> None:
    """B1's interim gate is gone. The 403 comes before the 404 of the switch."""
    _open(monkeypatch, listed)
    r = _call(_client(WORKFLOWS_ONLY), method, path)
    assert r.status_code == 403, (method, path, r.status_code)
    assert "feature:studio" in r.json()["detail"]
    assert no_store == []


@pytest.mark.parametrize(
    "who,grants,overrides",
    [
        ("guest", GUEST, []),
        ("denied member", ["feature:*"], [("feature:studio", "deny")]),
        (
            "workflows yes, studio no",
            ["feature:*"],
            [("feature:workflows", "allow"), ("feature:studio", "deny")],
        ),
    ],
)
@pytest.mark.parametrize("method,path", EXPECTED_ROUTES)
def test_a_member_without_studio_gets_403_on_each_route(
    monkeypatch: pytest.MonkeyPatch,
    no_store: list[str],
    method: str,
    path: str,
    who: str,
    grants: list[str],
    overrides: list[tuple[str, str]],
) -> None:
    _open(monkeypatch, "*")
    r = _call(_client(grants, overrides), method, path)
    assert r.status_code == 403, (who, method, path, r.status_code)
    assert no_store == []


# ── c. A holder passes the gate ───────────────────────────────────────────


@pytest.mark.parametrize("grants", [STUDIO, ["feature:*"], ["*"]])
@pytest.mark.parametrize("method,path", EXPECTED_ROUTES)
def test_a_studio_holder_passes_the_gate_on_each_route(
    monkeypatch: pytest.MonkeyPatch,
    no_store: list[str],
    method: str,
    path: str,
    grants: list[str],
) -> None:
    """Past the gate, the switch of each handler answers 404 for an org
    outside ``STUDIO_ORGS``. That proves the gate let the call through and
    that no handler reached a store."""
    _open(monkeypatch, "")
    r = _call(_client(grants), method, path)
    assert r.status_code == 404, (method, path, r.status_code)
    assert r.json() == {"detail": "Not found"}
    assert no_store == []


@pytest.mark.parametrize("query", ["", "?object=x&limit=0", "?object=" + "x" * 60])
def test_a_dark_backup_route_never_names_a_parameter(
        monkeypatch: pytest.MonkeyPatch, no_store: list[str], query: str) -> None:
    """STU-MCP S3a. The switch answers before the parser of the query."""
    _open(monkeypatch, "")
    path = "/studio/packages/{package_id}/backups/{backup_id}/records"
    assert _client(STUDIO).get(_url(path) + query).status_code == 404
    assert no_store == []


@pytest.mark.parametrize("method,path", EXPECTED_ROUTES)
def test_a_workflows_deny_override_no_longer_closes_studio(
    monkeypatch: pytest.MonkeyPatch,
    no_store: list[str],
    method: str,
    path: str,
) -> None:
    """The edge that the owner accepted on 2026-11-06 (task 1199, D180). Before
    J1-1, a member with a ``feature:workflows`` deny override got 403 here.
    Now ``feature:*`` decides ``feature:studio``, so that member passes the
    gate. An admin denies ``feature:studio`` by hand to close Studio for them."""
    _open(monkeypatch, "")
    r = _call(_client(["feature:*"], [("feature:workflows", "deny")]), method, path)
    assert r.status_code == 404, (method, path, r.status_code)
    assert no_store == []


def test_an_anonymous_caller_gets_401() -> None:
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=None, role=UserRole.EMPLOYEE, access=build_access(STUDIO)
    )
    assert TestClient(app).get("/studio/actions").status_code == 401


# ── f. The source names no `workflows` gate ───────────────────────────────


# ── g. The chat gets the refusal ──────────────────────────────────────────


@pytest.fixture
def chat(monkeypatch: pytest.MonkeyPatch) -> Any:
    """The Studio tools call the REAL router over an ASGI transport, as the
    member of the run. ``STUDIO_ORGS`` holds every org."""
    from acb_skills import studio_tools as st

    _open(monkeypatch, "*")
    box: dict[str, Any] = {"grants": WORKFLOWS_ONLY}
    app = FastAPI()
    app.include_router(actions.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email=ANA, role=UserRole.EMPLOYEE, organization_id=ORG, access=build_access(box["grants"])
    )
    real = httpx.AsyncClient
    monkeypatch.setattr(
        st.httpx, "AsyncClient", lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw)
    )
    monkeypatch.setattr(st, "_current_user_email", lambda: ANA)
    box["st"] = st
    return box


def test_a_chat_tool_of_a_member_without_the_feature_gets_the_refusal(
    chat: Any,
    no_store: list[str],
) -> None:
    import asyncio

    st = chat["st"]
    listed = asyncio.run(st.studio_list_actions())
    assert listed["ok"] is False
    assert [e["message"] for e in listed["errors"]] == ["The action catalog is not open to you."]
    skills = asyncio.run(st.studio_skill_list())
    assert skills["ok"] is False
    assert [e["message"] for e in skills["errors"]] == ["AI Studio is not open to you."]
    assert no_store == []


def test_a_chat_tool_of_a_holder_reaches_the_handler(
    chat: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    async def _rows(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return []

    monkeypatch.setattr(actions, "catalog_rows", _rows)
    monkeypatch.setattr(actions, "package_rows", _rows)
    chat["grants"] = STUDIO
    listed = asyncio.run(chat["st"].studio_list_actions())
    assert listed["ok"] is True, listed


# ── h. The R8 half runs in CI ─────────────────────────────────────────────


def test_the_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    """A fence that never runs is no fence. The ``--must-run`` list names the
    pytest ARGUMENT, so a mention in a comment does not count."""
    must_run = r8_lists.must_run()
    assert "tests/unit/test_studio_route_gate_r8.py" in must_run
