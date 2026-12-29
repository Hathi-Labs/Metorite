"""The role matrix, cell by cell — WS-31 **CP-12c**.

Spec: ``project-docs/specs/operator_identity_and_access.md`` §5 · §8.1
done-whens 13-15 · **D64.3**.

Until this slice, anybody who signed in could do anything — including
destroying a customer's tenant plane (spec §2, F4). This suite is the proof
that the matrix binds, and it is written cell by cell **from the matrix
itself** so a row added later cannot go untested.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
    uv run pytest tests/unit/test_operator_roles.py
"""
from __future__ import annotations

import os
import pathlib
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHARED = "test-operator-token"
INTERNAL = "test-internal-token"


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def eng():
    e = create_engine(_URL, future=True)
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", INTERNAL)
    from customer_console.main import app
    return TestClient(app)


def _token(eng, role: str) -> str:
    """An operator holding *role*, with a live session. Returns the token."""
    from customer_console import operator_sessions, store

    email = f"{role}-{uuid.uuid4().hex[:8]}@fracktal.in"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with eng.begin() as conn:
        row = conn.execute(
            text("INSERT INTO operator (email, role) VALUES (:e, :r) "
                 "RETURNING id"),
            {"e": email, "r": role},
        ).first()
        store.operator_session_insert(
            conn,
            operator_id=str(row[0]),
            prefix=issued.prefix,
            key_hash=issued.key_hash,
            expires_at=now + timedelta(hours=12),
        )
    return issued.token


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _org(eng) -> str:
    slug = f"acme-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO organization (slug, name) VALUES (:s, 'Acme')"),
            {"s": slug},
        )
    return slug


# ── Done-when 14 lives in `test_operator_role_matrix_source.py` now ─────────
#
# 🔴 **Moved on 2026-08-30, because this module is R8-gated and they are not.**
# The three matrix checks read a file and a dict. They need no database — but
# the `pytestmark` above skipped them with everything else, so on a developer
# machine they never ran and CI was the only place they could fail. That is
# what happened to `GET /admin/usage/orgs`: shipped with no matrix row, caught
# one push later. Keep them out of here.

# ── Done-when 13: the cells, driven off the matrix itself ───────────────────

#: One safe, side-effect-free probe per method. A `no` cell must refuse BEFORE
#: the body runs, so the body never executes and the payload only has to parse.
_PROBES: dict[tuple[str, str], dict] = {
    ("GET", "/orgs"): {},
    ("GET", "/billing/summary"): {"params": {"org_slug": "nope"}},
    ("GET", "/credits/balance"): {"params": {"org_slug": "nope"}},
    ("GET", "/credits/check"): {},
    ("GET", "/keys"): {"params": {"org_slug": "nope"}},
    ("POST", "/orgs/lifecycle"): {
        "json": {"org_slug": "nope", "target": "suspended", "reason": "t"}
    },
    ("POST", "/orgs/purge"): {"json": {"org_slug": "nope", "confirm": "nope"}},
    ("POST", "/billing/seats"): {"json": {"org_slug": "nope",
                                          "email": "a@b.c",
                                          "plan_slug": "core"}},
    ("POST", "/billing/seats/release"): {"json": {"org_slug": "nope",
                                                  "email": "a@b.c",
                                                  "plan_slug": "core"}},
    # 2026-10-15 — the member-REMOVE door. EDITOR, like the seat release
    # above. An unknown org answers 404 past the gate, so nothing is written.
    ("POST", "/registry/members/remove"): {"json": {"org_slug": "nope",
                                                    "member_email": "a@b.c"}},
    # Task 6438 — the make-owner door. EDITOR. An unknown org answers 404
    # past the gate, so nothing is written, and a viewer gets 403.
    ("POST", "/registry/members/make-owner"): {"json": {"org_slug": "nope",
                                                        "member_email": "a@b.c"}},
    # CP-8, 2026-10-27 — the org-rename door. EDITOR. An unknown org answers
    # 404 past the gate, so nothing is written, and a viewer gets 403.
    ("POST", "/registry/orgs/rename"): {"json": {"org_slug": "nope",
                                                 "name": "X"}},
    # Task 5900 — the record of taking a public form down. ADMIN.
    ("POST", "/orgs/forms/takedown"): {"json": {"org_slug": "nope", "form_id": "f-1",
                                                "reason": "phishing", "step": "asked"}},
    ("POST", "/credits/grant"): {"json": {"org_slug": "nope", "credits": "1",
                                          "reason": "manual"}},
    ("POST", "/keys"): {"json": {"org_slug": "nope", "label": "t"}},
    ("POST", "/keys/revoke"): {"json": {"org_slug": "nope", "prefix": "x"}},
    # CP-13b. No questions, so an admin meets clause 13's 400 before the
    # chain resolves. No vendor is ever called from this probe.
    ("POST", "/catalog/decide/try"): {"json": {"state": "x", "questions": {}}},
    # VOX-4. A body that is no clip and no image, so an admin meets the
    # route's own refusal before any vendor is called.
    ("POST", "/catalog/transcribe/try"): {"files": {"file": ("x.wav", b"x")}},
    ("POST", "/catalog/vision/try"): {"files": {"file": ("x.png", b"x")}},
    # MS-1. Two reads, and a fix whose empty list an admin meets as a 422
    # before any chain is read.
    ("GET", "/catalog/providers"): {},
    ("GET", "/catalog/health"): {},
    ("POST", "/catalog/health/fix"): {"json": {"entries": []}},
}

_CELLS = [
    (method, path, role)
    for (method, path) in _PROBES
    for role in ("viewer", "editor", "admin")
]


@pytest.mark.parametrize("method,path,role", _CELLS)
def test_each_matrix_cell(client, eng, method, path, role):
    """Done-when 13. A `no` cell answers **403**. A `yes` cell does not.

    A `yes` cell is asserted as *"not 403"* rather than as 200, because these
    probes deliberately name an organization that does not exist — the point
    here is the GATE, and the route's own 404 or 400 proves the gate opened.
    """
    from customer_console import operator_roles

    rule = operator_roles.rule_for(method, path)
    assert rule is not None, f"{method} {path} left the matrix"

    allowed = operator_roles.rank(role) >= operator_roles.rank(rule.min_role)
    probe = _PROBES[(method, path)]
    token = _token(eng, role)

    # ⚠️ CP-12e: an `elevated` row needs a WINDOW as well as the rank, so an
    # allowed cell has to open one or it would refuse for the right reason at
    # the wrong layer and this test would prove nothing about the matrix.
    if rule.elevated and allowed:
        opened = client.post(
            "/operators/elevate", headers=_auth(token),
            json={"reason": "matrix cell under test"},
        )
        assert opened.status_code == 200, opened.text

    r = client.request(method, path, headers=_auth(token), **probe)

    if allowed:
        assert r.status_code != 403, (
            f"{role} should reach {method} {path} and was refused: {r.text}"
        )
    else:
        assert r.status_code == 403, (
            f"{role} must NOT reach {method} {path}, got {r.status_code}"
        )


def test_a_viewer_cannot_purge_an_organization(client, eng):
    """Named on its own because it is the worst cell in the matrix.

    Spec §2's F4 in one line: before CP-12c, anybody who signed in could
    destroy a customer's tenant plane.
    """
    r = client.post(
        "/orgs/purge",
        headers=_auth(_token(eng, "viewer")),
        json={"org_slug": _org(eng), "confirm": "x"},
    )
    assert r.status_code == 403


# ── Done-when 15: the refusal is not an oracle ──────────────────────────────


def test_the_403_is_identical_for_a_real_and_an_imaginary_company(client, eng):
    """Done-when 15. The role is checked BEFORE the organization is read.

    Otherwise a `viewer` could enumerate our customers by watching a 404 turn
    into a 403.
    """
    viewer = _auth(_token(eng, "viewer"))
    real, imaginary = _org(eng), f"ghost-{uuid.uuid4().hex[:8]}"

    responses = [
        client.post("/orgs/lifecycle", headers=viewer,
                    json={"org_slug": slug, "target": "suspended",
                          "reason": "t"})
        for slug in (real, imaginary)
    ]
    assert {r.status_code for r in responses} == {403}
    assert len({r.text for r in responses}) == 1, (
        "the refusal differs between a real and an imaginary company, so it "
        "is an oracle for which customers exist"
    )


def test_every_role_refusal_reads_identically(client, eng):
    """One body for a rank refusal and for an unmapped route alike."""
    viewer = _auth(_token(eng, "viewer"))
    bodies = {
        client.post("/orgs/purge", headers=viewer,
                    json={"org_slug": "x", "confirm": "x"}).text,
        client.post("/keys", headers=viewer,
                    json={"org_slug": "x", "label": "t"}).text,
        client.post("/discounts", headers=viewer,
                    json={"label": "t", "kind": "percent", "value": 100}).text,
    }
    assert len(bodies) == 1, f"role refusals differ: {bodies}"


# ── The credit threshold — the half a dependency cannot see ─────────────────


def test_an_editor_may_grant_below_the_threshold(client, eng):
    from customer_console import operator_roles

    slug = _org(eng)
    under = operator_roles.credit_elevation() - 1
    r = client.post(
        "/credits/grant",
        headers=_auth(_token(eng, "editor")),
        json={"org_slug": slug, "credits": str(under), "reason": "manual"},
    )
    assert r.status_code == 200, r.text


def test_an_editor_may_not_grant_above_the_threshold(client, eng):
    """⚠️ The rule the matrix cannot apply at the door, because it is a BODY."""
    from customer_console import operator_roles

    slug = _org(eng)
    over = operator_roles.credit_elevation() + 1
    r = client.post(
        "/credits/grant",
        headers=_auth(_token(eng, "editor")),
        json={"org_slug": slug, "credits": str(over), "reason": "manual"},
    )
    assert r.status_code == 403, r.text


def test_an_admin_grant_above_the_threshold_needs_the_WINDOW(
    client, eng, monkeypatch,
):
    """Spec §5: "Grant credits above the threshold" is **elevated** - admin
    AND a live window. Until 2026-08-30 this test asserted plain-admin 200,
    encoding the exact weakening the console review caught."""
    # ⚠️ **D72 turned elevation OFF by default (2026-09-18).** This test is
    # about the WINDOW, which is still the mechanism when a deployment asks
    # for one — so it pins the flag ON rather than being deleted. The rank
    # half it also covers is unaffected by D72 and still binds either way.
    monkeypatch.setenv("OPERATOR_ELEVATION_REQUIRED", "true")
    from customer_console import operator_roles

    slug = _org(eng)
    over = operator_roles.credit_elevation() + 1
    token = _token(eng, "admin")
    body = {"org_slug": slug, "credits": str(over), "reason": "manual"}

    r = client.post("/credits/grant", headers=_auth(token), json=body)
    assert r.status_code == 403, "admin with NO window must be refused"

    assert client.post("/operators/elevate", headers=_auth(token), json={
        "reason": "window for the above-threshold grant test",
    }).status_code == 200
    r2 = client.post("/credits/grant", headers=_auth(token), json=body)
    assert r2.status_code == 200, r2.text


def test_a_large_NEGATIVE_grant_is_a_correction_not_an_escalation(client, eng):
    """An editor may reverse their own mistake without finding an admin.

    Holding corrections to the admin bar would push people to fix an error by
    granting MORE, which is the opposite of what the threshold is for.
    """
    from customer_console import operator_roles

    slug = _org(eng)
    big = -(operator_roles.credit_elevation() + 1)
    r = client.post(
        "/credits/grant",
        headers=_auth(_token(eng, "editor")),
        json={"org_slug": slug, "credits": str(big), "reason": "manual"},
    )
    assert r.status_code == 200, r.text


def test_a_broken_threshold_falls_back_rather_than_disabling_the_rule(
    monkeypatch,
):
    """A typo must not read as "no ceiling"."""
    from customer_console import operator_roles

    default = Decimal(operator_roles.DEFAULT_CREDIT_ELEVATION)
    for bad in ("", "0", "-5", "banana"):
        assert operator_roles.credit_elevation(
            {"OPERATOR_CREDIT_ELEVATION": bad}
        ) == default, bad


# ── The shared token, and unknown roles ─────────────────────────────────────


def test_the_shared_token_still_bypasses_the_matrix(client):
    """⚠️ Documented, not accidental — it is the break-glass path.

    The shared token carries no role, so the matrix cannot judge it and
    deliberately does not try. It keeps reaching everything, which is exactly
    why using it is an owner act (`work_plan.md` §6.1, CP-12 block (f)) and
    why CP-12e alerts on it.
    """
    assert client.get("/orgs", headers=_auth(SHARED)).status_code == 200
    r = client.post("/orgs/purge", headers=_auth(SHARED),
                    json={"org_slug": "nope", "confirm": "nope"})
    assert r.status_code != 403, "the shared token lost its break-glass reach"


def test_a_takedown_names_the_person_and_the_reason(client, eng):
    """Task 5900. The gateway closes a public form, and these rows say who asked
    and what came of it. An editor writes none, and a body that says no reason
    writes none. Mutations: an actor of "operator" -> red. EDITOR -> red."""
    slug = _org(eng)
    body = {"org_slug": slug, "form_id": "f-1", "form": "Launch", "reason": "a fake bank page",
            "step": "asked"}

    def rows() -> list:
        with eng.begin() as conn:
            return list(conn.execute(text(
                "SELECT a.actor, a.action, a.detail FROM control_audit a JOIN organization o "
                "ON o.id = a.organization_id WHERE o.slug = :s AND a.action LIKE 'org.form%' "
                "ORDER BY a.created_at"), {"s": slug}))

    for role in ("viewer", "editor"):
        assert client.post("/orgs/forms/takedown", headers=_auth(_token(eng, role)),
                           json=body).status_code == 403
    token = _token(eng, "admin")
    for bad in ({**body, "reason": ""}, {**body, "organization_id": "x"}, {**body, "form_id": ""},
                {**body, "step": "x"}, {k: v for k, v in body.items() if k != "step"}):
        assert client.post("/orgs/forms/takedown", headers=_auth(token), json=bad).status_code == 422
    assert rows() == []
    for step in ("asked", "closed", "not_closed", "unconfirmed"):
        r = client.post("/orgs/forms/takedown", headers=_auth(token), json={**body, "step": step})
        assert (r.status_code, r.json()) == (200, {"slug": slug, "recorded": True})
    got = rows()
    assert [action for _a, action, _d in got] == [
        "org.form_close_asked", "org.form_closed", "org.form_close_failed",
        "org.form_close_unconfirmed"]
    for actor, _action, detail in got:
        assert actor.startswith("admin-") and actor.endswith("@fracktal.in")
        assert detail == {"form_id": "f-1", "form": "Launch", "reason": "a fake bank page"}
    # The team reads it in the Activity page.
    seen = client.get("/activity", headers=_auth(token), params={"action": "org.form_closed"}).json()
    assert any(a["actor"] == got[0][0] for a in seen["activity"])


def test_an_unknown_role_ranks_below_viewer(client, eng):
    """A role this module does not know is refused everywhere, never admitted."""
    from customer_console import operator_roles

    assert operator_roles.rank("superuser") < operator_roles.rank("viewer")
    assert operator_roles.rank(None) < operator_roles.rank("viewer")
    assert operator_roles.rank("") < operator_roles.rank("viewer")


def test_an_unmapped_route_fails_closed():
    """The matrix refuses what it does not name."""
    from customer_console import operator_roles

    with pytest.raises(operator_roles.RoleForbidden):
        operator_roles.check_route("admin", "POST", "/a/route/nobody/mapped")


# ── The R8 gate cannot silently disarm ──────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_roles.py" in r8_lists.must_run()


def test_this_suite_is_named_in_the_spec_verification_block() -> None:
    spec = (
        _ROOT / "project-docs" / "specs" / "operator_identity_and_access.md"
    ).read_text(encoding="utf-8")
    assert "tests/unit/test_operator_roles.py" in spec
