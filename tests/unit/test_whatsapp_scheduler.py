"""Unit tests for the WhatsApp enrichment scheduler (W9) — the pure gate/interval
helpers + the single-cycle sweep (per-account error resilience). The while-loop
lifecycle is trivial and not exercised here."""

from __future__ import annotations

import gateway.routes.whatsapp.scheduler as sched
import pytest
from acb_common.db import current_tenant


@pytest.fixture(autouse=True)
def _orgs(monkeypatch) -> None:
    async def _one() -> list[str]:
        return ["org-1"]

    async def _stays(_org: str, _member: str) -> None:
        return None

    monkeypatch.setattr("gateway.routes.whatsapp.org_events._organization_ids", _one)
    monkeypatch.setattr("gateway.my_day_loop.departed", _stays)


# ── pure gate + interval ──────────────────────────────────────────────────────

def test_enrichment_gate_off_by_default() -> None:
    assert sched.enrichment_enabled({}) is False
    assert sched.enrichment_enabled({"WHATSAPP_ENRICHMENT": "0"}) is False
    assert sched.enrichment_enabled({"WHATSAPP_ENRICHMENT": "off"}) is False


def test_enrichment_gate_on_forms() -> None:
    for v in ("1", "true", "TRUE", "yes", "on"):
        assert sched.enrichment_enabled({"WHATSAPP_ENRICHMENT": v}) is True


def test_resolve_interval_default_and_clamp() -> None:
    assert sched.resolve_interval(None) == 900          # default
    assert sched.resolve_interval("") == 900
    assert sched.resolve_interval("30") == 120          # clamped to the min
    assert sched.resolve_interval(1800) == 1800         # honored
    assert sched.resolve_interval("notanint") == 900    # bad → default


# ── single-cycle sweep ────────────────────────────────────────────────────────

async def test_cycle_sweeps_every_account_and_totals(monkeypatch) -> None:
    seen: list[str] = []

    async def _accounts():
        return [("a1", "o@x.test"), ("a2", "o@x.test")]

    async def _sum(aid):
        seen.append(f"sum:{aid}")
        return 2

    async def _tx(aid):
        seen.append(f"tx:{aid}")
        return 3

    async def _embed(aid):
        seen.append(f"emb:{aid}")
        return 1

    monkeypatch.setattr(sched, "_live_accounts", _accounts)
    monkeypatch.setattr(sched, "_embed_account", _embed)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.groups.summarize_stale_groups", _sum)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.transcription.transcribe_pending", _tx)

    out = await sched.run_enrichment_cycle()
    assert out == {"accounts": 2, "summarized": 4, "transcribed": 6, "embedded": 2}
    assert seen == ["sum:a1", "tx:a1", "emb:a1", "sum:a2", "tx:a2", "emb:a2"]


async def test_cycle_resilient_to_per_account_failure(monkeypatch) -> None:
    async def _accounts():
        return [("good", "o@x.test"), ("bad", "o@x.test")]

    async def _sum(aid):
        if aid == "bad":
            raise RuntimeError("llm down")
        return 1

    async def _tx(aid):
        return 1

    async def _embed(aid):
        return 0

    monkeypatch.setattr(sched, "_live_accounts", _accounts)
    monkeypatch.setattr(sched, "_embed_account", _embed)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.groups.summarize_stale_groups", _sum)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.transcription.transcribe_pending", _tx)

    out = await sched.run_enrichment_cycle()
    # 'bad' groups raised but was caught; both accounts still transcribed.
    assert out == {"accounts": 2, "summarized": 1, "transcribed": 2, "embedded": 0}


async def test_each_org_is_bound_for_its_own_accounts_and_released(monkeypatch) -> None:
    """A failed org does not stop the next one, and no tenant stays bound."""
    async def _orgs():
        return ["org-1", "org-bad", "org-2"]

    async def _accounts():
        if current_tenant() == "org-bad":
            raise RuntimeError("no such org")
        return [(f"acc of {current_tenant()}", "o@x.test")]

    seen: list[tuple[str, str | None]] = []

    async def _work(aid):
        seen.append((aid, current_tenant()))
        return 1

    monkeypatch.setattr("gateway.routes.whatsapp.org_events._organization_ids", _orgs)
    monkeypatch.setattr(sched, "_live_accounts", _accounts)
    monkeypatch.setattr(sched, "_embed_account", _work)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.groups.summarize_stale_groups", _work)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.transcription.transcribe_pending", _work)
    before = current_tenant()
    out = await sched.run_enrichment_cycle()
    assert out["accounts"] == 2 and len(seen) == 6
    assert {t for _a, t in seen} == {"org-1", "org-2"}
    assert all(a == f"acc of {t}" for a, t in seen)
    assert current_tenant() == before


async def test_an_owner_that_no_read_proves_gets_no_work(monkeypatch) -> None:
    """A failed identity read, and an account with no owner, spend nothing."""
    async def _accounts():
        return [("a1", "o@x.test"), ("a2", "")]

    async def _fails(_org, _member):
        raise RuntimeError("the directory is down")

    async def _work(_aid):
        raise AssertionError("an account with no proven owner got work")

    monkeypatch.setattr("gateway.my_day_loop.departed", _fails)
    monkeypatch.setattr(sched, "_live_accounts", _accounts)
    monkeypatch.setattr(sched, "_embed_account", _work)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.groups.summarize_stale_groups", _work)
    monkeypatch.setattr(
        "gateway.routes.whatsapp.automation.transcription.transcribe_pending", _work)
    assert (await sched.run_enrichment_cycle())["accounts"] == 0


async def test_start_returns_false_when_disabled(monkeypatch) -> None:
    monkeypatch.delenv("WHATSAPP_ENRICHMENT", raising=False)
    started = await sched.start_whatsapp_enrichment()
    assert started is False
    assert sched._task is None
