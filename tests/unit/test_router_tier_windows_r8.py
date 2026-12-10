"""The Router reports the window of each chat tier (task 5883). R8.

Spec: owner decision of 2026-12-10, "Size the chat for Sonnet 5.5 and ensure
that we have the full token context". The tenant side budgets a prompt
against the window of a tier, and only the Router knows the chain that serves
the tier. So ``router.tier_windows`` reads the live chain of each tier and the
least ``model_profile`` window over it, and ``POST /v1/tiers/windows`` serves
it to a box.

⚠️ **R8, because each subject is SQL.** The newest set, the tombstone, a
future date, a NULL window and the join on ``model_profile`` are all
Postgres behaviour. A fake agrees with whatever it is handed.

The database is shared with other suites, so each test makes its own tiers
and models with a uuid, and asserts on those rows only.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_router_tier_windows_r8.py -v -rs
"""
from __future__ import annotations

import os
import uuid

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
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


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


def _tier() -> str:
    return f"t-{uuid.uuid4().hex[:10]}"


def _model() -> str:
    return f"vendor/m-{uuid.uuid4().hex[:10]}"


def _profile(db, model: str, window: int | None, output: int | None = None) -> None:
    with db.begin() as c:
        c.execute(
            text(
                "INSERT INTO model_profile (model, context_window, max_output) "
                "VALUES (:m, :w, :o)"
            ),
            {"m": model, "w": window, "o": output},
        )


def _bind(db, tier: str, models: list[str | None], *, when: str = "now()") -> None:
    """One chain set at one ``effective_from``, as the chain writer stores it."""
    with db.begin() as c:
        c.execute(
            text(
                "INSERT INTO tier_catalog (slug, label, blurb, sort_order, task, "
                "customer_visible) VALUES (:s, :s, '', 900, 'chat', false) "
                "ON CONFLICT DO NOTHING"
            ),
            {"s": tier},
        )
        stamp = c.execute(text(f"SELECT {when}")).scalar_one()
        for rank, model in enumerate(models, start=1):
            c.execute(
                text(
                    "INSERT INTO tier_binding (tier, model, effective_from, task, rank) "
                    "VALUES (:t, :m, :at, 'chat', :r)"
                ),
                {"t": tier, "m": model, "at": stamp, "r": rank},
            )


def _windows(db) -> dict:
    from customer_console import router as router_mod

    with db.begin() as c:
        return router_mod.tier_windows(c, router_mod.CHAT_TASK)


class TestTheChainMinimum:
    def test_the_least_window_and_output_over_the_chain(self, db):
        tier, big, small = _tier(), _model(), _model()
        _profile(db, big, 1_000_000, 128_000)
        _profile(db, small, 200_000, 393_216)
        _bind(db, tier, [big, small])

        row = _windows(db)[tier]

        assert row["models"] == [big, small]
        assert row["context_window"] == 200_000
        assert row["max_output"] == 128_000
        assert row["partial"] is False

    def test_a_step_with_no_profile_window_makes_the_tier_partial(self, db):
        tier, known, unknown = _tier(), _model(), _model()
        _profile(db, known, 1_000_000, 128_000)
        _profile(db, unknown, None, None)
        _bind(db, tier, [known, unknown])

        row = _windows(db)[tier]

        assert row["context_window"] == 1_000_000
        assert row["partial"] is True
        assert row["unprofiled"] == [unknown]

    def test_a_step_with_no_profile_row_makes_the_tier_partial(self, db):
        tier, known = _tier(), _model()
        _profile(db, known, 400_000)
        _bind(db, tier, [_model(), known])

        row = _windows(db)[tier]

        assert row["context_window"] == 400_000
        assert row["max_output"] is None
        assert row["partial"] is True

    def test_a_tier_with_no_known_window_is_left_out(self, db):
        tier, model = _tier(), _model()
        _profile(db, model, None)
        _bind(db, tier, [model])

        assert tier not in _windows(db)


class TestTheLiveSetOnly:
    def test_only_the_newest_set_counts(self, db):
        tier, old, new = _tier(), _model(), _model()
        _profile(db, old, 64_000)
        _profile(db, new, 1_000_000)
        _bind(db, tier, [old], when="now() - interval '2 days'")
        _bind(db, tier, [new], when="now() - interval '1 day'")

        row = _windows(db)[tier]

        assert row["models"] == [new]
        assert row["context_window"] == 1_000_000

    def test_a_future_set_does_not_count_yet(self, db):
        tier, live, staged = _tier(), _model(), _model()
        _profile(db, live, 1_000_000)
        _profile(db, staged, 32_000)
        _bind(db, tier, [live], when="now() - interval '1 day'")
        _bind(db, tier, [staged], when="now() + interval '1 day'")

        assert _windows(db)[tier]["models"] == [live]

    def test_a_tombstone_takes_the_tier_out(self, db):
        tier, model = _tier(), _model()
        _profile(db, model, 1_000_000)
        _bind(db, tier, [model], when="now() - interval '2 days'")
        _bind(db, tier, [None], when="now() - interval '1 day'")

        assert tier not in _windows(db)


class TestTheDoor:
    @pytest.fixture
    def client(self):
        from customer_console.main import app

        return TestClient(app)

    def _key(self, db, capabilities: list[str]) -> str:
        with db.begin() as c:
            deployment_id = ensure_deployment(c)
            return mint_deployment_key(
                c, deployment_id=deployment_id, capabilities=capabilities,
            )

    def _org_key(self, db) -> str:
        from customer_console import store
        from customer_console.keys import mint_key

        minted = mint_key()
        with db.begin() as c:
            org = store.ensure_organization(
                c, slug=f"o-{uuid.uuid4().hex[:10]}", name="Window test",
            )
            store.issue_key(c, org_id=org, prefix=minted.prefix, key_hash=minted.key_hash)
        return minted.token

    def test_a_serve_key_reads_the_windows_with_no_member(self, client, db):
        from customer_console.auth import SERVE_CAPABILITY

        tier, model = _tier(), _model()
        _profile(db, model, 1_000_000, 128_000)
        _bind(db, tier, [model])
        token = self._key(db, [SERVE_CAPABILITY])

        r = client.post("/v1/tiers/windows", headers={"Authorization": f"Bearer {token}"})

        assert r.status_code == 200, r.text
        body = r.json()
        assert body["task"] == "chat"
        assert body["tiers"][tier] == {
            "models": [model], "context_window": 1_000_000,
            "max_output": 128_000, "partial": False, "unprofiled": [],
        }

    def test_an_org_key_reads_the_windows(self, client, db):
        tier, model = _tier(), _model()
        _profile(db, model, 500_000)
        _bind(db, tier, [model])

        r = client.post(
            "/v1/tiers/windows", headers={"Authorization": f"Bearer {self._org_key(db)}"},
        )

        assert r.status_code == 200, r.text
        assert r.json()["tiers"][tier]["context_window"] == 500_000

    def test_a_key_without_serve_is_refused(self, client, db):
        from customer_console.auth import RESOLVE_CAPABILITY

        token = self._key(db, [RESOLVE_CAPABILITY])

        r = client.post("/v1/tiers/windows", headers={"Authorization": f"Bearer {token}"})

        assert r.status_code == 403, r.text


class TestTheBoxReadsTheRealDoor:
    """The tenant client against the real Console app and the real database.

    The unit tests stub each half, so only this test proves that the box's
    client, the path, the credential and the body agree.
    """

    def test_refresh_then_get_limits_answers_the_router(self, monkeypatch, db):
        from types import SimpleNamespace

        import httpx
        from acb_auth import console_resolve as cr
        from acb_llm import model_limits as ml
        from acb_llm import routed
        from customer_console.main import app

        tier, big, small = _tier(), _model(), _model()
        _profile(db, big, 1_000_000, 128_000)
        _profile(db, small, 400_000, 393_216)
        _bind(db, tier, [big, small])

        settings = SimpleNamespace(
            customer_console_url="http://console.test",
            customer_console_org_key=TestTheDoor()._org_key(db),
            customer_console_deployment_key="",
            customer_console_router_uses_deployment_key=False,
        )
        monkeypatch.setattr(cr, "get_settings", lambda: settings)
        monkeypatch.setattr(
            cr, "_new_http_client",
            lambda timeout=cr._HTTP_TIMEOUT_SECONDS: httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), timeout=timeout,
            ),
        )
        monkeypatch.setattr(routed, "routing_is_on", lambda: True)
        ml.reset_router_tiers()
        try:
            assert ml.refresh_router_tiers(timeout=5.0) is True
            limits = ml.get_limits(tier)
        finally:
            ml.reset_router_tiers()

        assert limits.context_source == "router"
        assert limits.context_window == 400_000
        assert limits.max_output == 128_000
