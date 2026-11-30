"""Task 4126: ``GET /notes/meetings/{id}/live/wanted`` is open to the worker.

The meeting-bot worker polls this route to decide whether to pay for
streaming ASR. Task 4120 kept the route gated, because with no member there
was no bound tenant, and FORCE RLS hid the meeting from the read. Task 4126
adds the tenant resolver that the old docstring asked for. The route now:

1. calls ``_check_bot_auth`` first (task 4113),
2. resolves the tenant of the meeting through the SECURITY DEFINER
   ``notes_meeting_org`` on an unbound session (``live._meeting_org``),
3. opens ``tenant_session(org)`` and calls ``live_wanted(meeting_id, db)``.

The body is ``{wanted, reason}`` only. The org id never leaves the gateway.
A non-UUID id, an id that does not resolve, and a failed read answer the D-1
answer ``(True, "unknown")``, never a 500.

These cases run through the REAL ``gateway.main.app``, with its app-wide
``require_authenticated`` and the feature gate of the router. The database
is a fake here. ``test_notes_live_wanted_r8.py`` proves the read against a
real database under FORCE RLS.
"""
from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

TOKEN = "s3cret-bot-token-4126"
PATH = "/notes/meetings/{meeting_id}/live/wanted"
MEETING = "7b0c6c56-0000-4000-8000-000000004126"
ORG = "0e0e0e0e-0000-4000-8000-000000004126"
URL = f"/notes/meetings/{MEETING}/live/wanted"


class _World:
    """Records what the route did. Each list fills only when its step ran."""

    def __init__(self) -> None:
        self.resolved: list[str] = []
        self.bound: list[str | None] = []
        self.wanted: list[tuple[str, Any]] = []
        self.org: str | None = ORG
        self.answer: tuple[bool, str] = (False, "switched off")
        self.resolve_error: Exception | None = None
        self.session_error: Exception | None = None


@pytest.fixture
def world(monkeypatch) -> _World:
    from gateway.routes.notes import live

    w = _World()

    async def meeting_org(meeting_id: str) -> str | None:
        w.resolved.append(meeting_id)
        if w.resolve_error is not None:
            raise w.resolve_error
        return w.org

    @asynccontextmanager
    async def bound(organization_id: str | None = None):
        if w.session_error is not None:
            raise w.session_error
        w.bound.append(organization_id)
        yield f"db-of-{organization_id}"

    async def wanted(meeting_id: str, db: Any = None) -> tuple[bool, str]:
        w.wanted.append((meeting_id, db))
        return w.answer

    monkeypatch.setattr(live, "_meeting_org", meeting_org)
    monkeypatch.setattr(live, "_tenant_session", bound)
    monkeypatch.setattr(live, "live_wanted", wanted)
    monkeypatch.setenv("MEETING_BOT_TOKEN", TOKEN)
    return w


@pytest.fixture(scope="module")
def client() -> TestClient:
    """The real gateway app. No ``with`` block, so no startup work runs."""
    from gateway.main import app

    return TestClient(app)


def _get(client: TestClient, url: str = URL, auth: str | None = f"Bearer {TOKEN}"):
    headers = {"Authorization": auth} if auth is not None else {}
    return client.get(url, headers=headers)


# ── G5: the worker reaches the route ───────────────────────────────────────


def test_a_bot_token_caller_with_no_member_gets_200(world, client) -> None:
    """No member and no ``X-User-Email``. The route reads in the tenant of
    the meeting and gives the setting of its owner."""
    r = _get(client)
    assert r.status_code == 200, r.text
    assert r.json() == {"wanted": False, "reason": "switched off"}
    assert world.resolved == [MEETING]
    assert world.bound == [ORG], "the route did not bind the tenant of the meeting"
    assert world.wanted == [(MEETING, f"db-of-{ORG}")]


def test_a_wanted_meeting_answers_true(world, client) -> None:
    world.answer = (True, "wanted")
    r = _get(client)
    assert r.status_code == 200
    assert r.json() == {"wanted": True, "reason": "wanted"}


# ── G2: the body holds two keys, and no org id ─────────────────────────────


def test_the_body_holds_two_keys_and_no_org_id(world, client) -> None:
    r = _get(client)
    assert set(r.json()) == {"wanted", "reason"}
    assert ORG not in r.text


# ── The bot check runs first ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "auth", [None, "Bearer wrong", TOKEN], ids=["missing", "wrong", "no-scheme"]
)
def test_a_wrong_bearer_is_401_and_resolves_nothing(world, client, auth) -> None:
    r = _get(client, auth=auth)
    assert r.status_code == 401, r.text
    assert world.resolved == [] and world.wanted == []


def test_an_unset_token_is_503_and_resolves_nothing(world, client, monkeypatch) -> None:
    monkeypatch.delenv("MEETING_BOT_TOKEN", raising=False)
    r = _get(client)
    assert r.status_code == 503
    assert r.json()["detail"] == "MEETING_BOT_TOKEN is not configured"
    assert world.resolved == [] and world.wanted == []


# ── G6 and D-1: no id gives a 500 ──────────────────────────────────────────


@pytest.mark.parametrize(
    "mid", ["m-4126", "not-a-uuid", "7b0c6c56-0000-4000-8000", "%27%3B--"],
)
def test_a_non_uuid_id_answers_unknown(world, client, mid) -> None:
    r = _get(client, url=f"/notes/meetings/{mid}/live/wanted")
    assert r.status_code == 200, r.text
    assert r.json() == {"wanted": True, "reason": "unknown"}
    assert world.resolved == [], "a non-UUID id reached the database"
    assert world.wanted == []


def test_an_id_that_does_not_resolve_answers_unknown(world, client) -> None:
    world.org = None
    r = _get(client)
    assert r.status_code == 200
    assert r.json() == {"wanted": True, "reason": "unknown"}
    assert world.bound == [] and world.wanted == []


def test_a_failed_resolve_answers_unknown(world, client) -> None:
    world.resolve_error = RuntimeError("permission denied for function")
    r = _get(client)
    assert r.status_code == 200
    assert r.json() == {"wanted": True, "reason": "unknown"}
    assert world.wanted == []


def test_a_failed_bound_session_answers_unknown(world, client) -> None:
    world.session_error = RuntimeError("connection refused")
    r = _get(client)
    assert r.status_code == 200
    assert r.json() == {"wanted": True, "reason": "unknown"}


def test_the_route_reads_with_the_canonical_id(world, client) -> None:
    """An upper-case id resolves in the one form that Postgres reads."""
    r = _get(client, url=f"/notes/meetings/{MEETING.upper()}/live/wanted")
    assert r.status_code == 200
    assert world.resolved == [MEETING]


# ── The two lists that open the route ──────────────────────────────────────


def test_both_lists_open_the_route() -> None:
    """The route is public and exempt from the feature gate, as its two
    siblings are. ``test_org_access_enforcement.py`` checks that the router's
    exempt list equals the registry both ways."""
    from gateway import main
    from gateway.routes.notes import core

    assert PATH in main.PUBLIC_ROUTES
    dep = core.router.dependencies[0].dependency
    exempt: set[str] = set()
    for cell in dep.__closure__ or ():
        if isinstance(cell.cell_contents, frozenset):
            exempt |= set(cell.cell_contents)
    assert "/notes/meetings/{meeting_id}/live/segment" in exempt
    assert PATH in exempt


def test_the_resolver_reads_only_through_the_definer_function() -> None:
    """``_meeting_org`` runs one statement, and that statement names only the
    SECURITY DEFINER function. It never reads ``meeting`` itself."""
    from gateway.routes.notes import live

    sql = live._MEETING_ORG_SQL
    assert "public.notes_meeting_org(" in sql
    assert "FROM meeting" not in sql and "JOIN" not in sql.upper()


# ── M1 to M4: the migration, read by content (R1) ──────────────────────────


def _migration_text() -> str:
    """The task 4126 migration, found by CONTENT and never by number."""
    root = Path(__file__).resolve().parents[2] / "infra" / "postgres"
    hits = [
        p for p in sorted(root.glob("*.sql"))
        if "FUNCTION public.notes_meeting_org" in p.read_text(encoding="utf-8")
        # 550 (AROH-1c) replaces it as acb_definer. This test reads the original.
        and "CREATE ROLE acb_definer" not in p.read_text(encoding="utf-8")
    ]
    assert len(hits) == 1, f"expected one notes_meeting_org migration, found {hits}"
    return hits[0].read_text(encoding="utf-8")


def test_the_migration_is_a_safe_definer_resolver() -> None:
    sql = _migration_text()
    code = re.sub(r"--[^\n]*", "", sql)
    assert re.search(
        r"CREATE OR REPLACE FUNCTION public\.notes_meeting_org\(\s*p_meeting_id uuid\s*\)"
        r"\s+RETURNS TABLE \(organization_id uuid\)\s+LANGUAGE plpgsql\s+STABLE"
        r"\s+SECURITY DEFINER\s+SET search_path = pg_catalog, pg_temp",
        code,
    ), "the resolver lost its plpgsql, STABLE, DEFINER or fixed-path shape"
    # M2: the visibility check of 230, and a warning when the owner is blind.
    assert "r.rolsuper OR r.rolbypassrls" in code
    assert "'public.meeting'::pg_catalog.regclass" in code
    assert "RAISE WARNING" in code
    # Every name is qualified, and the body reads one column of one table.
    assert "FROM public.meeting m" in code
    assert re.search(r"SELECT m\.organization_id\s+FROM public\.meeting m", code)
    assert "pg_catalog.pg_roles" in code and "pg_catalog.pg_class" in code
    # M3: revoke from PUBLIC and the three Supabase roles, grant acb_app only.
    assert "REVOKE ALL ON FUNCTION public.notes_meeting_org(uuid) FROM PUBLIC;" in code
    assert "ARRAY['anon', 'authenticated', 'service_role']" in code
    grants = re.findall(r"GRANT EXECUTE ON FUNCTION public\.notes_meeting_org\(uuid\)"
                        r"\s+TO (\w+);", code)
    assert grants == ["acb_app"], grants
    # M4: expand only. No table, column or index, and no write.
    for word in ("CREATE TABLE", "ALTER TABLE", "CREATE INDEX", "CREATE UNIQUE INDEX",
                 "INSERT INTO", "UPDATE ", "DELETE FROM", "DROP "):
        assert word not in code.upper(), word
