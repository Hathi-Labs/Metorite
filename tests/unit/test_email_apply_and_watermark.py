"""The shared apply+watermark tail (email item 2.2).

``_apply_matches`` and ``_stamp_processed_watermark`` are the ONE place the
runner, the single-message re-run, and process-past now run matches and stamp
the processed watermark — collapsing four hand-rolled copies. These lock the
behaviour those copies each carried so it can't drift back apart:
  * the watermark is stamped only when the run could act (not dry-run, provider
    present) — the permanent watermark must never burn mail the run didn't touch,
  * every match goes through _apply_and_log_match with the sole_match guard,
  * a no-match logs one SKIPPED row (unless the caller has a guaranteed match),
  * the cold-email blocker fires only for a real policy on a live run.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from gateway.routes.email.automation import runner as r
from gateway.routes.email.automation.drafting import _NO_FORMS

_R = SimpleNamespace(
    id="m1", provider_message_id="PMID", thread_id="t1", subject="Hi",
)
_FRM = {"email": "sender@x.com"}
_EMAIL = {"subject": "Hi", "from": "sender@x.com", "body": "b"}


def _sql_of(call) -> str:
    return str(call.args[0])


def _executed(db: AsyncMock) -> list[str]:
    return [_sql_of(c) for c in db.execute.await_args_list]


# ── _stamp_processed_watermark ──────────────────────────────────────────────

async def test_watermark_written_on_a_live_run() -> None:
    db = AsyncMock()
    await r._stamp_processed_watermark(db, "m1", provider=object())
    assert any("rules_processed_at = now()" in s for s in _executed(db))


async def test_watermark_skipped_on_dry_run() -> None:
    db = AsyncMock()
    await r._stamp_processed_watermark(db, "m1", provider=object(), dry_run=True)
    db.execute.assert_not_awaited()


async def test_watermark_skipped_when_no_provider() -> None:
    db = AsyncMock()
    await r._stamp_processed_watermark(db, "m1", provider=None)
    db.execute.assert_not_awaited()


# ── _apply_matches ──────────────────────────────────────────────────────────

async def _run_apply(matches, **kw):
    db = AsyncMock()
    with patch.object(r, "_apply_and_log_match", AsyncMock()) as alm, \
            patch.object(r, "_maybe_block_cold", AsyncMock()) as cold:
        await r._apply_matches(
            db, object(), _R, _FRM, _EMAIL, matches,
            apply=kw.get("apply", True), dry_run=kw.get("dry_run", False),
            about="", forms=_NO_FORMS, account_user="u", account_id="acc",
            log_no_match=kw.get("log_no_match", True),
            run=kw.get("run"),
        )
    return db, alm, cold


async def test_each_match_is_applied_with_sole_flag() -> None:
    _db, alm, _cold = await _run_apply([{"rule": {}}, {"rule": {}}])
    assert alm.await_count == 2
    # sole_match is False when there are two matches.
    assert alm.await_args.kwargs["sole_match"] is False


async def test_no_match_logs_one_skipped_row() -> None:
    db, alm, _cold = await _run_apply([])
    alm.assert_not_awaited()
    skipped = [s for s in _executed(db) if "SKIPPED" in s]
    assert len(skipped) == 1
    assert "No rule matched this email." in skipped[0]


async def test_no_match_stays_silent_when_log_no_match_off() -> None:
    db, _alm, _cold = await _run_apply([], log_no_match=False)
    assert not any("SKIPPED" in s for s in _executed(db))


async def test_no_match_on_dry_run_logs_nothing() -> None:
    db, _alm, _cold = await _run_apply([], dry_run=True)
    assert not any("SKIPPED" in s for s in _executed(db))


async def test_the_cold_blocker_looks_only_at_a_run_with_a_cold_check() -> None:
    for cold_check in (None, object()):
        run = SimpleNamespace(cold=cold_check, pmid="PMID", at_end=AsyncMock(),
                              recheck_hold=AsyncMock())
        _db, _alm, cold = await _run_apply([], run=run)
        assert cold.await_count == (1 if cold_check else 0)
    _db, _alm, cold = await _run_apply([])
    cold.assert_not_awaited()


@pytest.mark.parametrize(("policy", "apply", "matches", "asked"), [
    ("LABEL", True, [], True), ("ARCHIVE", True, [], True),
    ("OFF", True, [], False), (None, True, [], False),
    ("LABEL", False, [], False),  # a preview, or no provider
    ("LABEL", True, [{"rule": {}, "suppressed": "conversation"}], False),
])
async def test_the_cold_check_needs_a_real_policy_and_no_match(
    policy, apply, matches, asked, monkeypatch,
) -> None:
    check = AsyncMock(return_value="check")
    monkeypatch.setattr(r, "read_cold_check", check)
    monkeypatch.setattr(r.mark_done, "thread_is_held", AsyncMock(return_value=False))
    monkeypatch.setattr(r, "plan_run", AsyncMock(return_value=SimpleNamespace()))
    run = await r._plan_split(
        AsyncMock(), object(), "acc", _R, _EMAIL, matches, apply=apply,
        cold_blocker=policy)
    assert check.await_count == (1 if asked else 0)
    assert (run is not None and run.cold == "check") is asked


async def test_a_known_sender_keeps_the_one_block(monkeypatch) -> None:
    monkeypatch.setattr(r, "read_cold_check", AsyncMock(return_value=None))
    monkeypatch.setattr(r.mark_done, "thread_is_held", AsyncMock(return_value=False))
    assert await r._plan_split(
        AsyncMock(), object(), "acc", _R, _EMAIL, [], apply=True,
        cold_blocker="LABEL") is None
