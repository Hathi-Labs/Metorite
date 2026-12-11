"""Task 4126: the bot route ``/live/wanted`` reads in the tenant of the meeting (R8).

The meeting-bot worker holds only ``MEETING_BOT_TOKEN``, so no member and no
tenant is bound. FORCE RLS hides ``meeting``, ``copilot_config`` and
``live_session`` from an unbound read. The route now finds the tenant of the
meeting through the SECURITY DEFINER ``notes_meeting_org`` and reads the
setting of the owner in ``tenant_session(org)``.

This suite runs the REAL ``gateway.main.app`` over HTTP, on the phase-4
promoted catalog of ``test_h3_rls_promotion_rehearsal``, as its NOSUPERUSER
NOBYPASSRLS role. ``tenant_engine_scope`` points the gateway engine at that
role.

Fences (R7):

* R8-1 ``notes-live-wanted-reads-its-tenant``: meeting M_A of org A, with
  the owner setting ``never``, answers false. M_B of org B, with ``always``,
  answers true.
* R8-2 ``notes-live-wanted-auto``: ``auto`` follows
  ``live_session.copilot_enabled``, false and then true.
* R8-3 the resolver: a role with no grant (and ``anon``, ``authenticated``,
  ``service_role``) gets permission denied. An owner without BYPASSRLS
  returns no row and a WARNING, and the route gives the D-1 answer. A
  session bound to org B reads nothing of M_A. A mutation that binds the
  wrong org turns R8-1 red.
* R8-4 the body has exactly two keys and no org id.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_live_wanted_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
import psycopg
from sqlalchemy import create_engine, text

from tests.unit import _definer_lookups as definer_mig
from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import member_of, replay_as_owners, session_is_superuser

# ``promoted`` is a fixture used by name, so the import is load-bearing even
# though ruff reads it as unused.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
_FN = "public.notes_meeting_org(uuid)"
_SUPABASE_ROLES = ("anon", "authenticated", "service_role")
_NO_GRANT_ROLE = "notes_mo_nogrant_r8"
TOKEN = "bot-token-4126-r8"

#: Distinct owners, so each setting names one member. Since task 3886 each org
#: may hold its own ``copilot_config`` row for one address.
A_OWNER = "ana@notes-lw-r8-a.test"
B_OWNER = "ben@notes-lw-r8-b.test"
AUTO_OWNER = "avi@notes-lw-r8-a.test"

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def _migration() -> Path:
    """The task 4126 migration, found by CONTENT and never by number (R1)."""
    hits = [
        p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
        if "FUNCTION public.notes_meeting_org" in p.read_text(encoding="utf-8")
        and not definer_mig.is_definer_migration(p)
    ]
    assert len(hits) == 1, f"expected one notes_meeting_org migration, found {hits}"
    return hits[0]


# ── The world ──────────────────────────────────────────────────────────────


def _seed_meeting(c: Any, org: str, owner: str, mode: str, *,
                  copilot: bool | None = None) -> str:
    mid = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
        "status, owner_email) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', "
        "now(), 'lw-r8', 'ready', :e)"), {"m": mid, "o": org, "e": owner})
    c.execute(text(
        "INSERT INTO copilot_config (organization_id, owner_email, "
        "live_transcription) VALUES (CAST(:o AS uuid), :e, :mode)"),
        {"o": org, "e": owner, "mode": mode})
    if copilot is not None:
        c.execute(text(
            "INSERT INTO live_session (meeting_id, organization_id, source, "
            "owner_email, status, copilot_enabled) VALUES (CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'bot', :e, 'live', :c)"),
            {"m": mid, "o": org, "e": owner, "c": copilot})
    return mid


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    """M_A in org A (``never``), M_B in org B (``always``), and M_AUTO in
    org A (``auto``, the copilot off). The resolver goes to ``acb_app`` only,
    and the rehearsal role has a suite-private name, so it gets the same
    grant here, as the superuser."""
    p = promoted
    with p.admin_engine.begin() as c:
        c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))
        m_a = _seed_meeting(c, p.org_a, A_OWNER, "never")
        m_b = _seed_meeting(c, p.org_b, B_OWNER, "always")
        m_auto = _seed_meeting(c, p.org_a, AUTO_OWNER, "auto", copilot=False)
    return SimpleNamespace(p=p, m_a=m_a, m_b=m_b, m_auto=m_auto)


@pytest.fixture(autouse=True)
def _bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEETING_BOT_TOKEN", TOKEN)


async def _ask(world, mid: str, *, auth: str | None = f"Bearer {TOKEN}") -> httpx.Response:
    """The REAL gateway app, as the worker reaches it, on the app role."""
    from gateway.main import app

    headers = {"Authorization": auth} if auth else {}
    url = world.p.app_url.render_as_string(hide_password=False)
    async with tenant_engine_scope(url):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://gateway.test") as client:
            return await client.get(f"/notes/meetings/{mid}/live/wanted",
                                    headers=headers)


def _app_role_is_plain(world) -> None:
    eng = create_engine(world.p.app_url, future=True)
    try:
        with eng.connect() as c:
            row = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles "
                "WHERE rolname = current_user")).one()
    finally:
        eng.dispose()
    assert (row.rolsuper, row.rolbypassrls) == (False, False), (
        "the suite must run as a role that RLS binds")


# ── R8-1: each meeting answers with the setting of its own org ─────────────


async def _check_r8_1(world) -> None:
    a = await _ask(world, world.m_a)
    b = await _ask(world, world.m_b)
    assert a.status_code == 200 and b.status_code == 200, (a.text, b.text)
    assert a.json() == {
        "wanted": False,
        "reason": "live transcription is switched off in Note Taker settings",
    }, a.json()
    assert b.json() == {"wanted": True, "reason": "wanted"}, b.json()


async def test_r8_1_each_meeting_reads_the_setting_of_its_own_org(world) -> None:
    _app_role_is_plain(world)
    await _check_r8_1(world)


async def test_r8_1_the_bot_check_still_runs_first(world) -> None:
    for auth in (None, "Bearer wrong"):
        r = await _ask(world, world.m_b, auth=auth)
        assert r.status_code == 401, r.text


# ── R8-2: auto follows the copilot of the live session ─────────────────────


async def test_r8_2_auto_follows_the_copilot(world) -> None:
    p = world.p
    off = await _ask(world, world.m_auto)
    assert off.status_code == 200
    assert off.json()["wanted"] is False
    assert "copilot is off" in off.json()["reason"]
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE live_session SET copilot_enabled = true "
            "WHERE meeting_id = CAST(:m AS uuid)"), {"m": world.m_auto})
    try:
        on = await _ask(world, world.m_auto)
        assert on.json() == {"wanted": True, "reason": "wanted"}
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE live_session SET copilot_enabled = false "
                "WHERE meeting_id = CAST(:m AS uuid)"), {"m": world.m_auto})


# ── R8-3a: only the app role may run the resolver ──────────────────────────


def test_r8_3a_a_role_with_no_grant_is_denied(world) -> None:
    """A role with no grant gets permission denied. So do ``anon``,
    ``authenticated`` and ``service_role`` after a replay of the migration,
    also when a Supabase default privilege gave them EXECUTE first."""
    p = world.p
    roles = (_NO_GRANT_ROLE, *_SUPABASE_ROLES)
    with p.admin_engine.begin() as c:
        for r in roles:
            # A role is cluster-wide, so two R8 runs on one scratch server can
            # race here. The loser catches the error and goes on.
            c.execute(text(
                f"DO $$ BEGIN CREATE ROLE {r} NOLOGIN; "
                f"EXCEPTION WHEN duplicate_object OR unique_violation "
                f"THEN NULL; END $$;"))
        for r in _SUPABASE_ROLES:
            c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {r}"))
    # acb_definer owns the lookup. A login that does not inherit it replaces
    # the function as that owner (AROH-1i 2c-e2, task 5247).
    with p.admin_engine.begin() as c:
        replay_as_owners(c, _migration().read_text(encoding="utf-8"))
    # The old file put its old guard back on a lookup that acb_definer owns.
    # The ladder runs 550 after it, so the replay does too (AROH-1c).
    definer_mig.reapply(p.admin_engine)
    # The replay drops the suite grant only if it revokes from the app role,
    # which it must not do.
    with p.admin_engine.connect() as c:
        assert c.execute(text(
            f"SELECT has_function_privilege('{_APP_ROLE}', '{_FN}', 'EXECUTE')"
        )).scalar_one() is True
        assert c.execute(text(
            f"SELECT has_function_privilege('public', '{_FN}', 'EXECUTE')"
        )).scalar_one() is False, "PUBLIC may run the cross-tenant resolver"
        for r in roles:
            held = c.execute(text(
                f"SELECT has_function_privilege('{r}', '{_FN}', 'EXECUTE')"
            )).scalar_one()
            assert held is False, f"{r} may run the cross-tenant resolver"
        definer, path, volatile, lang = c.execute(text(
            "SELECT p.prosecdef, p.proconfig, p.provolatile, l.lanname "
            "FROM pg_proc p JOIN pg_language l ON l.oid = p.prolang "
            "WHERE p.oid = CAST(:f AS regprocedure)"), {"f": _FN}).one()
    assert definer is True
    assert path == ["search_path=pg_catalog, pg_temp"]
    assert volatile == "s", "the resolver is not STABLE"
    assert lang == "plpgsql"
    for r in roles:
        # On Cloud SQL the admin is not a superuser, and it may SET ROLE only
        # to a role it is a member of (task 5247). Advisory (R7): CI runs as a
        # superuser, so only the aroh-sql-test run proves this path.
        with member_of(p.admin_engine, r), p.admin_engine.connect() as c:
            tx = c.begin()
            try:
                c.execute(text(f"SET LOCAL ROLE {r}"))
                with pytest.raises(Exception) as err:
                    c.execute(text(
                        "SELECT organization_id FROM public.notes_meeting_org("
                        "CAST(:m AS uuid))"), {"m": world.m_a})
                assert isinstance(err.value.orig, psycopg.errors.InsufficientPrivilege), (
                    r, err.value)
                assert "permission denied for function notes_meeting_org" in str(
                    err.value), (r, err.value)
            finally:
                tx.rollback()


def test_r8_3a_the_app_role_resolves_only_the_org(world) -> None:
    """The app role, unbound, gets the org of each meeting and no other
    column. An unknown id gives no row."""
    eng = create_engine(world.p.app_url, future=True)
    try:
        with eng.connect() as c:
            res = c.execute(text(
                "SELECT * FROM public.notes_meeting_org(CAST(:m AS uuid))"),
                {"m": world.m_a})
            assert list(res.keys()) == ["organization_id"]
            assert [str(r[0]) for r in res] == [world.p.org_a]
            b = c.execute(text(
                "SELECT organization_id FROM public.notes_meeting_org("
                "CAST(:m AS uuid))"), {"m": world.m_b}).scalars().all()
            assert [str(x) for x in b] == [world.p.org_b]
            none = c.execute(text(
                "SELECT organization_id FROM public.notes_meeting_org("
                "CAST(:m AS uuid))"), {"m": str(uuid.uuid4())}).all()
            assert none == []
    finally:
        eng.dispose()


# ── R8-3b: a blind owner returns no row and warns ──────────────────────────


async def test_r8_3b_a_blind_owner_returns_no_row_and_the_route_answers_unknown(
    world,
) -> None:
    p = world.p
    with p.admin_engine.connect() as c:
        if not session_is_superuser(c):
            # acb_definer owns the resolver (migration 550), and the admin
            # holds it WITH INHERIT FALSE, so only a superuser may move it, as
            # in test_kc_sources_r8 (task 5247).
            pytest.skip("notes_meeting_org belongs to acb_definer (migration 550); "
                        "only a superuser may move its owner")
        prior = c.execute(text(
            "SELECT pg_get_userbyid(proowner) FROM pg_proc "
            "WHERE oid = CAST(:f AS regprocedure)"), {"f": _FN}).scalar_one()
    with p.admin_engine.begin() as c:
        c.execute(text(f"ALTER FUNCTION {_FN} OWNER TO {_APP_ROLE}"))
    try:
        notices: list[str] = []
        eng = create_engine(p.app_url, future=True)
        try:
            with eng.connect() as c:
                c.connection.dbapi_connection.add_notice_handler(
                    lambda d: notices.append(
                        f"{d.severity}: {d.message_primary or ''}"))
                rows = c.execute(text(
                    "SELECT organization_id FROM public.notes_meeting_org("
                    "CAST(:m AS uuid))"), {"m": world.m_a}).all()
        finally:
            eng.dispose()
        assert rows == [], "a blind owner resolved a meeting"
        assert any(
            n.startswith("WARNING") and "cannot see through row level security" in n
            for n in notices
        ), notices
        r = await _ask(world, world.m_a)
        assert r.status_code == 200
        assert r.json() == {"wanted": True, "reason": "unknown"}
    finally:
        # A change of owner folds the grant of the new owner into its owner
        # entry, so the way back drops it. Grant it again.
        with p.admin_engine.begin() as c:
            c.execute(text(f'ALTER FUNCTION {_FN} OWNER TO "{prior}"'))
            c.execute(text(f"GRANT EXECUTE ON FUNCTION {_FN} TO {_APP_ROLE}"))


# ── R8-3c: a session of org B reads nothing of M_A ─────────────────────────


def test_r8_3c_a_session_of_org_b_reads_nothing_of_m_a(world) -> None:
    eng = create_engine(world.p.app_url, future=True)
    try:
        with eng.connect() as c, c.begin():
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": world.p.org_b})
            meetings = c.execute(text(
                "SELECT count(*) FROM meeting WHERE id = CAST(:m AS uuid)"),
                {"m": world.m_a}).scalar_one()
            settings = c.execute(text(
                "SELECT count(*) FROM copilot_config WHERE owner_email = :e"),
                {"e": A_OWNER}).scalar_one()
            sessions = c.execute(text(
                "SELECT count(*) FROM live_session WHERE meeting_id = CAST(:m AS uuid)"),
                {"m": world.m_auto}).scalar_one()
    finally:
        eng.dispose()
    assert (meetings, settings, sessions) == (0, 0, 0)


# ── R8-3d: the mutation that binds the wrong org turns R8-1 red ────────────


async def test_r8_3d_binding_the_wrong_org_turns_r8_1_red(world, monkeypatch) -> None:
    """Swap the org that the resolver gives. The route then reads each
    meeting in the other org, sees no row, and R8-1 must fail."""
    from gateway.routes.notes import live

    real = live._meeting_org
    p = world.p

    async def wrong(mid: str) -> str | None:
        org = await real(mid)
        return p.org_b if org == p.org_a else p.org_a

    monkeypatch.setattr(live, "_meeting_org", wrong)
    with pytest.raises(AssertionError):
        await _check_r8_1(world)
    monkeypatch.setattr(live, "_meeting_org", real)
    await _check_r8_1(world)


# ── R8-4 and D-1: the body ─────────────────────────────────────────────────


async def test_r8_4_the_body_has_two_keys_and_no_org_id(world) -> None:
    for mid in (world.m_a, world.m_b, world.m_auto):
        r = await _ask(world, mid)
        assert set(r.json()) == {"wanted", "reason"}, r.json()
        assert world.p.org_a not in r.text and world.p.org_b not in r.text
        assert _UUID.findall(r.text) == [], r.text


@pytest.mark.parametrize("mid", ["m-4126", "not-a-uuid", "NEW"])
async def test_d1_a_non_uuid_id_answers_unknown(world, mid) -> None:
    r = await _ask(world, mid)
    assert r.status_code == 200, r.text
    assert r.json() == {"wanted": True, "reason": "unknown"}


async def test_d1_an_id_of_no_meeting_answers_unknown(world) -> None:
    r = await _ask(world, str(uuid.uuid4()))
    assert r.status_code == 200, r.text
    assert r.json() == {"wanted": True, "reason": "unknown"}


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_live_wanted_r8.py" in r8_lists.must_run()
