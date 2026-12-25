"""PLN-1 — seat tiers as data, and one live tier per member (Metorite task 1280).

Spec: ``project-docs/specs/seat_plans.md`` §3 and §11.1 · migration
``042_seat_tiers.sql``.

⚠️ **R8.** Every subject here is a trigger, a partial unique index, a CHECK or a
view. A fake would agree with anything, so this suite skips LOUDLY without a
server. ``tests/fences.json`` names it in the must-run list of CI.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5433/cc_platform
    uv run pytest tests/unit/test_customer_console_seat_tiers.py
"""
from __future__ import annotations

import os
import re
import uuid
from itertools import pairwise
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "infra" / "customer_console" / "042_seat_tiers.sql"


@pytest.fixture(scope="module")
def eng():
    engine = create_engine(_URL, future=True)
    with engine.begin() as conn:
        apply_ladder(conn)
    yield engine
    engine.dispose()


def _org_and_user(conn) -> tuple[str, str]:
    tag = uuid.uuid4().hex[:10]
    org = conn.execute(
        text("INSERT INTO organization (slug, name) VALUES (:s, :n) RETURNING id"),
        {"s": f"tier-{tag}", "n": f"Tier {tag}"},
    ).scalar_one()
    user = conn.execute(
        text("INSERT INTO user_identity (email) VALUES (:e) RETURNING id"),
        {"e": f"tier-{tag}@example.test"},
    ).scalar_one()
    return str(org), str(user)


def _seat(conn, org: str, user: str, plan: str) -> str:
    return str(conn.execute(
        text(
            "INSERT INTO seat_assignment (organization_id, plan_slug, user_identity_id) "
            "VALUES (:o, :p, :u) RETURNING id"
        ),
        {"o": org, "p": plan, "u": user},
    ).scalar_one())


def test_second_live_tier_for_one_member_fails_in_the_database(eng):
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            _seat(conn, org, user, "core")
            sp = conn.begin_nested()
            with pytest.raises(IntegrityError):
                _seat(conn, org, user, "pro")
            sp.rollback()
        finally:
            trans.rollback()


def test_a_released_tier_seat_lets_the_member_take_another(eng):
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            first = _seat(conn, org, user, "core")
            conn.execute(
                text("UPDATE seat_assignment SET released_at = now() WHERE id = :i"),
                {"i": first},
            )
            _seat(conn, org, user, "pro")
            rows = conn.execute(
                text(
                    "SELECT plan_slug FROM member_seat_tier "
                    "WHERE member_org_id = :o AND user_identity_id = :u"
                ),
                {"o": org, "u": user},
            ).all()
            assert [r[0] for r in rows] == ["pro"]
        finally:
            trans.rollback()


def test_moving_a_seat_to_a_second_tier_by_update_also_fails(eng):
    """The flag follows plan_slug on UPDATE, so an UPDATE cannot dodge the index."""
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            _seat(conn, org, user, "core")
            conn.execute(
                text("INSERT INTO plan_catalog (slug, name, kind, price_inr, active) "
                     "VALUES ('pln1-addon', 'Addon', 'addon', 0, FALSE) "
                     "ON CONFLICT DO NOTHING")
            )
            addon = _seat(conn, org, user, "pln1-addon")
            sp = conn.begin_nested()
            with pytest.raises(IntegrityError):
                conn.execute(
                    text("UPDATE seat_assignment SET plan_slug = 'max' WHERE id = :i"),
                    {"i": addon},
                )
            sp.rollback()
        finally:
            trans.rollback()


def test_a_non_tier_seat_does_not_count_as_a_tier(eng):
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            conn.execute(
                text("INSERT INTO plan_catalog (slug, name, kind, price_inr, active) "
                     "VALUES ('pln1-addon', 'Addon', 'addon', 0, FALSE) "
                     "ON CONFLICT DO NOTHING")
            )
            _seat(conn, org, user, "core")
            _seat(conn, org, user, "pln1-addon")
        finally:
            trans.rollback()


def test_every_core_seat_reads_as_the_lowest_tier(eng):
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            _seat(conn, org, user, "core")
            row = conn.execute(
                text(
                    "SELECT tier_rank, tier_name FROM member_seat_tier "
                    "WHERE member_org_id = :o AND user_identity_id = :u"
                ),
                {"o": org, "u": user},
            ).one()
            assert tuple(row) == (1, "Standard")
            lowest = conn.execute(text("SELECT plan_slug FROM seat_tier ORDER BY rank LIMIT 1")).scalar_one()
            assert lowest == "core"
            # No live core seat anywhere is left unflagged.
            unflagged = conn.execute(
                text("SELECT count(*) FROM seat_assignment "
                     "WHERE plan_slug = 'core' AND NOT is_seat_tier")
            ).scalar_one()
            assert unflagged == 0
        finally:
            trans.rollback()


def test_try_assign_seat_absorbs_the_tier_conflict(eng):
    """A tier seat for a member who holds another tier returns False, not a 500."""
    from customer_console import store

    with eng.connect() as conn:
        trans = conn.begin()
        try:
            org, user = _org_and_user(conn)
            _seat(conn, org, user, "pro")
            assert store.try_assign_seat(
                conn, org_id=org, plan_slug="core", identity_id=user, source="core"
            ) is False
        finally:
            trans.rollback()


def test_pro_and_max_land_inactive(eng):
    with eng.connect() as conn:
        rows = dict(conn.execute(
            text("SELECT slug, active FROM plan_catalog WHERE slug IN ('pro', 'max')")
        ).all())
        assert rows == {"pro": False, "max": False}


def test_a_replay_changes_nothing(eng):
    sql = _MIGRATION.read_text(encoding="utf-8")
    counts_sql = text(
        "SELECT (SELECT count(*) FROM seat_tier), "
        "(SELECT count(*) FROM seat_tier_version), "
        "(SELECT count(*) FROM seat_tier_price), "
        "(SELECT count(*) FROM plan_catalog)"
    )
    with eng.begin() as conn:
        before = tuple(conn.execute(counts_sql).one())
        flags_before = conn.execute(text("SELECT count(*) FROM seat_assignment WHERE is_seat_tier")).scalar_one()
        kind_checks = conn.execute(text(
            "SELECT count(*) FROM pg_constraint WHERE conrelid = 'plan_catalog'::regclass "
            "AND contype = 'c' AND conname = 'plan_catalog_kind_known'")).scalar_one()
        assert kind_checks == 1
        conn.exec_driver_sql(sql)
        conn.exec_driver_sql(sql)
        after = tuple(conn.execute(counts_sql).one())
    assert before == after
    with eng.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM seat_assignment WHERE is_seat_tier")).scalar_one() == flags_before
        assert conn.execute(text(
            "SELECT count(*) FROM pg_constraint WHERE conrelid = 'plan_catalog'::regclass "
            "AND contype = 'c' AND conname = 'plan_catalog_kind_known'")).scalar_one() == 1


def test_a_version_or_price_row_is_never_edited_or_deleted(eng):
    for table, set_clause in (
        ("seat_tier_version", "storage_gb_per_seat = storage_gb_per_seat + 1"),
        ("seat_tier_price", "amount = amount + 1"),
    ):
        for stmt in (f"UPDATE {table} SET {set_clause}", f"DELETE FROM {table}"):
            with eng.connect() as conn:
                trans = conn.begin()
                try:
                    with pytest.raises(DBAPIError, match="never changed"):
                        conn.exec_driver_sql(stmt)
                finally:
                    trans.rollback()


def test_a_change_is_a_new_row_and_the_current_view_picks_it(eng):
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text(
                "INSERT INTO seat_tier_version (plan_slug, effective_from, allowance_multiple, "
                "storage_gb_per_seat, max_background_agents, max_automations, max_file_mb) "
                "VALUES ('core', '2026-12-01T00:00:00Z', 2, 40, 1, 10, 100)"
            ))
            row = conn.execute(text(
                "SELECT allowance_multiple, storage_gb_per_seat FROM seat_tier_current "
                "WHERE plan_slug = 'core'"
            )).one()
            # 2026-12-01 may still be in the future: then the first row applies.
            now_after = conn.execute(text("SELECT now() >= '2026-12-01T00:00:00Z'")).scalar_one()
            assert tuple(row) == ((2, 40) if now_after else (1, 30))
        finally:
            trans.rollback()


def test_the_seeded_offer_matches_the_spec(eng):
    with eng.connect() as conn:
        prices = {
            (r[0], r[1], r[2]): float(r[3])
            for r in conn.execute(text(
                "SELECT plan_slug, currency, billing_interval, amount FROM seat_tier_price"
            ))
        }
        assert prices[("core", "USD", "month")] == 20.0
        assert prices[("pro", "USD", "month")] == 100.0
        assert prices[("max", "USD", "month")] == 200.0
        assert prices[("core", "INR", "month")] == 1699.0
        assert prices[("max", "INR", "year")] == 169990.0
        mult = dict(conn.execute(text(
            "SELECT plan_slug, allowance_multiple FROM seat_tier_current"
        )).all())
        assert [float(mult[s]) for s in ("core", "pro", "max")] == [1.0, 5.0, 10.0]


def test_a_higher_tier_holds_all_that_the_tier_below_holds(eng):
    """The rows are immutable, so a key that a tier misses stays missed."""
    with eng.connect() as conn:
        rows = conn.execute(text(
            "SELECT plan_slug, features, ai_tiers FROM seat_tier_current ORDER BY rank"
        )).all()
    # From the files, not the table: other suites add their own tiers to it.
    known: set[str] = set()
    for path in _MIGRATION.parent.glob("*.sql"):
        for block in re.findall(
            r"INSERT INTO tier_catalog\b.*?;", path.read_text(encoding="utf-8"), re.S
        ):
            known |= set(re.findall(r"\(\s*'(tier-[a-z-]+)'", block))
    assert [r[0] for r in rows] == ["core", "pro", "max"]
    for low, high in pairwise(rows):
        assert set(low[1]) < set(high[1]), (low[0], high[0])
        assert set(low[2]) < set(high[2]), (low[0], high[0])
    # The Router reads `tier_catalog` slugs. Max may call each one of the slate.
    assert set(rows[-1][2]) <= known
    # The app picks these two, so no seat lists them and no seat gate refuses them.
    assert known - set(rows[-1][2]) == {"tier-decide", "tier-sandbox"}
    assert "tier-image" not in rows[0][2] and "tier-video" not in rows[1][2]


# ── The doors ───────────────────────────────────────────────────────────────

_TOKEN = "test-operator-token"
_OP = {"Authorization": f"Bearer {_TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", _TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    from customer_console.main import app
    return TestClient(app)


@pytest.fixture
def org_with_pro_seats(client, eng):
    """An org whose owner holds `core`, with two free `pro` seats."""
    from customer_console import store

    slug = f"tier-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    with eng.begin() as conn:
        ensure_deployment(conn)
    r = client.post("/orgs/provision", headers=_OP, json={
        "slug": slug, "name": "N", "owner_email": owner, "core_seats": 3,
        "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
    assert r.status_code == 200, r.text
    org_id = r.json()["organization_id"]
    with eng.begin() as conn:
        store.grant_seats(conn, org_id=org_id, plan_slug="pro", quantity=2, reason="test")
    return {"slug": slug, "owner": owner, "id": org_id}


def _plans_and_audits(eng, org_id: str) -> tuple[list[str], int]:
    with eng.connect() as conn:
        plans = conn.execute(text(
            "SELECT plan_slug FROM seat_assignment WHERE organization_id = :o "
            "AND released_at IS NULL ORDER BY plan_slug"), {"o": org_id}).scalars().all()
        audits = conn.execute(text(
            "SELECT count(*) FROM control_audit WHERE organization_id = :o "
            "AND action = 'seat.assign'"), {"o": org_id}).scalar_one()
    return list(plans), int(audits)


def test_the_operator_door_refuses_a_second_tier_and_writes_nothing(client, eng, org_with_pro_seats):
    org = org_with_pro_seats
    before = _plans_and_audits(eng, org["id"])
    r = client.post("/billing/seats", headers=_OP, json={
        "org_slug": org["slug"], "email": org["owner"], "plan_slug": "pro"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["reason"] == "holds_another_tier"
    assert _plans_and_audits(eng, org["id"]) == before


def test_the_self_serve_door_refuses_a_second_tier_and_writes_nothing(client, eng, org_with_pro_seats):
    from customer_console.auth import SEAT_ADMIN_CAPABILITY

    org = org_with_pro_seats
    with eng.begin() as conn:
        dep = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                           {"l": DEFAULT_DEPLOYMENT_LABEL}).scalar_one()
        key = mint_deployment_key(conn, deployment_id=str(dep), capabilities=[SEAT_ADMIN_CAPABILITY])
    before = _plans_and_audits(eng, org["id"])
    r = client.post("/registry/seats", headers={"Authorization": f"Bearer {key}"}, json={
        "member_email": org["owner"], "plan_slug": "pro", "actor_email": org["owner"]})
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["reason"] == "holds_another_tier"
    assert _plans_and_audits(eng, org["id"]) == before


def test_a_sign_in_of_a_pro_member_does_not_claim_a_new_seat(eng, org_with_pro_seats):
    """The member holds only `pro`. The answer is "already held", and no row lands."""
    from customer_console import main

    org = org_with_pro_seats
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            _, user = _org_and_user(conn)
            _seat(conn, org["id"], user, "pro")
            said = main._allocate_member_seat(
                conn, org_id=org["id"], identity_id=user, seats_locked=False)
            assert said == main._SEAT_ALREADY_HELD
            held = conn.execute(text(
                "SELECT plan_slug FROM seat_assignment WHERE user_identity_id = :u "
                "AND released_at IS NULL"), {"u": user}).scalars().all()
            assert held == ["pro"]
        finally:
            trans.rollback()


@pytest.mark.parametrize("seats_locked", [False, True])
def test_a_pro_member_signs_in_when_the_core_pool_is_full(eng, org_with_pro_seats, seats_locked):
    """A full Core pool, or a locked org, says nothing about a Pro seat."""
    from customer_console import main

    org = org_with_pro_seats
    with eng.connect() as conn:
        trans = conn.begin()
        try:
            for _ in range(2):
                _, filler = _org_and_user(conn)
                _seat(conn, org["id"], filler, "core")
            _, user = _org_and_user(conn)
            _seat(conn, org["id"], user, "pro")
            said = main._allocate_member_seat(
                conn, org_id=org["id"], identity_id=user, seats_locked=seats_locked)
            assert said == main._SEAT_ALREADY_HELD
        finally:
            trans.rollback()


def test_the_door_names_the_tier_and_not_the_cap_when_the_pool_is_empty(client, eng, org_with_pro_seats):
    """`max` has no seat here. "Buy more" would be the wrong advice."""
    org = org_with_pro_seats
    r = client.post("/billing/seats", headers=_OP, json={
        "org_slug": org["slug"], "email": org["owner"], "plan_slug": "max"})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"reason": "holds_another_tier", "buy_more": None}


def test_a_seat_of_an_app_is_not_another_tier(eng, org_with_pro_seats):
    from customer_console import store

    org = org_with_pro_seats
    with eng.connect() as conn:
        user = conn.execute(text(
            "SELECT user_identity_id FROM seat_assignment WHERE organization_id = :o"),
            {"o": org["id"]}).scalar_one()
        ask = {"org_id": org["id"], "identity_id": user}
        assert store.holds_another_tier(conn, plan_slug="pro", **ask)
        assert not store.holds_another_tier(conn, plan_slug="core", **ask)
        assert not store.holds_another_tier(conn, plan_slug="sales", **ask)


def test_the_migration_is_expand_only():
    sql = _MIGRATION.read_text(encoding="utf-8")
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    upper = code.upper()
    for banned in ("DROP TABLE", "DROP COLUMN", "RENAME"):
        assert banned not in upper
    assert "%" not in sql  # psycopg reads a per-cent sign as a placeholder
