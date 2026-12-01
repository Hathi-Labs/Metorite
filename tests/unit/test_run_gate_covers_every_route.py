"""H-444 gap 4 (task 4692): the run gate covers every route of the gateway.

Spec: ``project-docs/specs/project_management_app.md`` §6.4, gap 4. A
dispatched run (``UserContext.run_agent``) reaches only the routes of
``gateway.routes.projects.run_gate.RUN_ALLOWED_ROUTES``. The gate is the app
dependency ``acb_auth.require_authenticated(run_allowed=...)``. This fence
sends one request of a run to EVERY other route of the real app, and each
one must answer 404 with no detail. So a new route is closed to a run until
somebody narrows it, tests it and adds it to the list.

The identity step is real: the internal bearer, ``X-User-Email``,
``X-Run-Agent`` and ``X-Run-Task`` reach branch 1a of ``get_current_user``.
Only the database read of the member's access is a stand-in, because the
gate decides before any route reads a row.

Mutations this fence catches (R7):

* ``require_authenticated`` ignores ``run_allowed``: every denied route
  answers its own status, not 404;
* ``main.py`` drops ``run_allowed``: the allowed routes answer 404 too;
* an allowlist key names no route, or a test that does not exist.
"""
from __future__ import annotations

import ast
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

ROOT = Path(__file__).resolve().parents[2]
INTERNAL = "run-gate-internal-token"
MEMBER = "run-gate@gate.test"
TASK = str(uuid.uuid4())
TESTS = (
    ROOT / "tests" / "unit" / "test_projects_agent_dispatch_reach_r8.py",
    ROOT / "tests" / "unit" / "test_projects_agent_dispatch_actor_r8.py",
)

#: The denied routes that the review named. Each must be a route of the app,
#: so the sweep below sends a run to each one.
NAMED_DENIED: tuple[tuple[str, str], ...] = (
    ("GET", "/tasks/calendar/day-summary"),
    ("POST", "/tasks/ai/atomize"),
    ("POST", "/tasks/items/{item_id}/clarify"),
    ("GET", "/tasks/insights"),
    ("GET", "/projects/decisions"),
    ("GET", "/projects/my/reminders"),
    ("GET", "/projects/my/focus-sessions"),
    # Fix round 3: the doors the verifier proved to leak when allowed.
    ("GET", "/shell/waiting"),
    ("POST", "/tasks/calendar/plan-today"),
    ("POST", "/tasks/calendar/replan-today"),
    ("POST", "/tasks/calendar/rollover-today"),
    ("GET", "/tasks/calendar/rollover/log"),
    ("POST", "/tasks/items/{item_id}/enrich"),
    ("POST", "/tasks/items/{item_id}/suggest-title"),
)

#: One route each of email, notes and the knowledge base. A prefix, so a
#: rename inside the router does not break the fence.
NAMED_PREFIXES: tuple[str, ...] = ("/email/", "/notes", "/knowledge")


def _routes(app: Any) -> list[tuple[str, str]]:
    """Each ``(METHOD, full template)`` of the app's HTTP routes."""
    from fastapi.routing import APIRoute, iter_route_contexts

    out: list[tuple[str, str]] = []
    for ctx in iter_route_contexts(app.routes):
        if not isinstance(getattr(ctx, "original_route", None), APIRoute):
            continue
        for method in sorted(getattr(ctx, "methods", None) or ()):
            if method != "HEAD":
                out.append((method, ctx.path))
    return out


@pytest.fixture(scope="module")
def app() -> Any:
    from gateway.main import app as gateway_app

    return gateway_app


@pytest.fixture
def client(app, monkeypatch):
    """The real app, with the member's access read replaced."""
    from acb_auth import UserContext, build_access, deps
    from fastapi.testclient import TestClient

    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", "gate.test")

    async def resolved(user: UserContext) -> UserContext:
        return UserContext(
            email=user.email, role=user.role, organization_id=str(uuid.uuid4()),
            access=build_access(["*"]),
        )

    monkeypatch.setattr(deps, "_resolve_and_bind", resolved)
    return TestClient(app, raise_server_exceptions=False)


def _run_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {INTERNAL}", "X-User-Email": MEMBER,
            "X-Run-Agent": "projects-assistant", "X-Run-Task": TASK}


def _path(template: str) -> str:
    return re.sub(r"\{[^}]+\}", TASK, template)


def test_each_allowed_route_is_a_route_with_a_named_test(app) -> None:
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    routes = set(_routes(app))
    names: set[str] = set()
    for path in TESTS:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        names |= {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    missing = [k for k in RUN_ALLOWED_ROUTES if k not in routes]
    assert not missing, f"allowlist keys that name no route: {missing}"
    untested = {k: v for k, v in RUN_ALLOWED_ROUTES.items() if v not in names}
    assert not untested, f"allowlist keys whose narrowing test does not exist: {untested}"


def test_the_app_gate_carries_the_allowlist(client) -> None:
    """An allowed route passes the gate of the real app. ``/my/areas``
    answers a run with no row, before it reads the database."""
    r = client.get("/projects/my/areas", headers=_run_headers())
    assert (r.status_code, r.json()) == (200, {"rows": [], "total": 0}), r.text


def test_run_gate_covers_every_route(app, client) -> None:
    """Every route that is not on the allowlist answers 404 to a run, with
    no detail. The named routes of the review are among them."""
    from gateway.routes.projects.run_gate import RUN_ALLOWED_ROUTES

    routes = _routes(app)
    denied = [r for r in routes if r not in RUN_ALLOWED_ROUTES]
    for pair in NAMED_DENIED:
        assert pair in denied, f"{pair} is not a denied route of the app"
    for prefix in NAMED_PREFIXES:
        assert any(t.startswith(prefix) for _, t in denied), prefix
    open_to_a_run: list[str] = []
    for method, template in denied:
        r = client.request(method, _path(template), headers=_run_headers(), json={})
        if r.status_code != 404 or r.json() != {"detail": "Not Found"}:
            open_to_a_run.append(f"{method} {template} -> {r.status_code}")
            if len(open_to_a_run) >= 10:  # enough to name the defect
                break
    assert not open_to_a_run, (
        "routes that a dispatched run reaches without the allowlist:\n  "
        + "\n  ".join(open_to_a_run))
    assert len(denied) > 500, len(denied)
