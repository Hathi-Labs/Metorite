"""EM-S11 (D-EM-73, §14.4.6b): ``rules_job`` on ``GET /email/accounts``.

The list of mailboxes carries the run of the rules that applies to each
mailbox of the viewer, so the sync banner draws it with no second poll. It
reads the memory of the process, so it adds no query. The job records a plain
cause for a member when it fails.
"""
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from gateway.routes import email as m
from gateway.routes.email.transport import accounts

from tests.unit._email_fakes import bind_db

runner = m.automation.runner
cleanup = m.automation.cleanup

A = "a0000000-0000-4000-8000-000000000001"
B = "a0000000-0000-4000-8000-000000000002"
ME = "me@contoso.example"


@pytest.fixture(autouse=True)
def _clear_jobs():
    runner._PAST_JOBS.clear()
    cleanup._SWEEP_JOBS.clear()
    yield
    runner._PAST_JOBS.clear()
    cleanup._SWEEP_JOBS.clear()


def _row(account_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=account_id, provider="imap", email_address=f"{account_id[-1]}@contoso.example",
        label="", avatar_color=None, sync_enabled=True, sync_status="idle",
        sync_error=None, last_synced_at=None, is_default=False, initial_sync_done=True,
        import_since=None, onboarding_done_at=None, color_slot=None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC), in_all_inboxes=True,
        import_phase=None, import_count=None, import_estimate=None,
        import_reached_at=None, stored_bytes=None,
    )


async def _list() -> tuple[dict[str, dict], int]:
    """The listed mailboxes as the wire sends them, and the query count."""
    db = AsyncMock()

    async def execute(statement, params=None):
        result = MagicMock()
        sql = str(statement)
        result.fetchall.return_value = [] if "count(*) AS unread" in sql else [_row(A), _row(B)]
        return result

    db.execute.side_effect = execute
    with patch.object(accounts, "_tenant_session", bind_db(db)):
        listed = await accounts.list_accounts(user=SimpleNamespace(email=ME))
    return {a.id: a.model_dump(mode="json") for a in listed}, db.execute.await_count


async def test_absent_when_no_job_runs() -> None:
    listed, _ = await _list()
    assert "rules_job" not in listed[A] and "rules_job" not in listed[B]


async def test_a_run_of_the_viewer_shows_on_its_mailbox_only_with_no_query() -> None:
    _, before = await _list()
    runner._past_job_start(A, ME, total=900, dry_run=False)
    for _ in range(3):
        runner._past_job_tick(A, applied=1)
    listed, after = await _list()
    assert listed[A]["rules_job"] == {"phase": "processing", "processed": 3, "total": 900}
    assert "rules_job" not in listed[B]
    assert after == before


async def test_the_downloading_phase_is_named() -> None:
    runner._past_job_start(A, ME, total=0, dry_run=False, downloading=True)
    listed, _ = await _list()
    assert listed[A]["rules_job"]["phase"] == "downloading"


async def test_never_for_another_member() -> None:
    runner._past_job_start(A, "other@contoso.example", total=5, dry_run=False)
    listed, _ = await _list()
    assert "rules_job" not in listed[A]


async def test_never_for_a_dry_run() -> None:
    runner._past_job_start(A, ME, total=5, dry_run=True)
    listed, _ = await _list()
    assert "rules_job" not in listed[A]


async def test_a_dry_run_after_an_apply_run_shows_nothing() -> None:
    runner._past_job_start(A, ME, total=5, dry_run=False)
    runner._past_job_finish(A)
    runner._past_job_start(A, ME, total=5, dry_run=True)
    listed, _ = await _list()
    assert "rules_job" not in listed[A]


@pytest.mark.parametrize("error", [None, "boom"])
async def test_an_ended_run_is_gone(error: str | None) -> None:
    runner._past_job_start(A, ME, total=5, dry_run=False)
    runner._past_job_finish(A, error=error)
    listed, _ = await _list()
    assert "rules_job" not in listed[A]


def test_a_failed_run_holds_a_plain_cause_and_a_done_run_none() -> None:
    runner._past_job_start(A, ME, total=5, dry_run=False)
    runner._past_job_finish(A, error="ConnectError: imap.contoso.example refused")
    job = runner._PAST_JOBS.get(A)
    assert job["error_cause"] == runner.PAST_CAUSE_UNKNOWN
    assert "contoso" not in job["error_cause"]
    runner._past_job_start(A, ME, total=5, dry_run=False)
    runner._past_job_finish(A)
    assert runner._PAST_JOBS.get(A)["error_cause"] is None


def test_a_failed_download_names_its_cause() -> None:
    from email_ingestion.scheduler import DOWNLOAD_BUSY_ERROR

    token = "Client error '401 Unauthorized' for url 'https://login.microsoftonline.com/common/oauth2/v2.0/token'"
    for refused in ("Provider authentication failed", token, "invalid_grant"):
        assert (runner._download_cause(f"The download of older mail failed: {refused}")
                == runner.PAST_CAUSE_SIGN_IN), refused
    assert runner._download_cause(DOWNLOAD_BUSY_ERROR) == runner.PAST_CAUSE_BUSY
    assert (runner._download_cause("The download of older mail failed: x@contoso.example")
            == runner.PAST_CAUSE_DOWNLOAD)


@pytest.mark.parametrize(("signed_in", "status"), [(False, "error"), (True, "done")])
async def test_a_run_with_a_failed_sign_in_does_not_read_done(
    signed_in: bool, status: str,
) -> None:
    """A failed sign-in applies nothing, so the sync banner must not say
    "Sorted" for it."""
    db = AsyncMock()
    result = MagicMock()
    result.fetchall.return_value = [SimpleNamespace(
        id="m1", thread_id=None, from_address={"email": "a@contoso.example"})]
    result.fetchone.return_value = SimpleNamespace(
        c=0, user_id=ME, email_address=ME, multi_rule_execution=False,
        provider="imap", credentials_encrypted="x")
    db.execute.return_value = result
    provider = MagicMock()
    provider.authenticate = AsyncMock(return_value=signed_in)
    provider.credentials_dirty.return_value = False
    store = MagicMock()
    store.decrypt.return_value = "{}"
    match = AsyncMock(return_value=None)
    apply = AsyncMock()
    token = runner._past_job_start(A, ME, total=1, dry_run=False)
    with patch.object(runner, "_tenant_session", bind_db(db)), \
            patch.object(runner, "_download_past_range", AsyncMock(return_value=None)), \
            patch.object(runner, "_instantiate_provider", return_value=provider), \
            patch("acb_llm.key_store.get_key_store", return_value=store), \
            patch.object(runner, "_load_assistant_about", AsyncMock(return_value=("", ""))), \
            patch.object(runner, "resolve_org_domains", AsyncMock(return_value=[])), \
            patch.object(runner, "resolve_self_addresses", AsyncMock(return_value=[])), \
            patch.object(runner, "_attachment_summaries", AsyncMock(return_value={})), \
            patch.object(runner, "email_dict_from_row", return_value={}), \
            patch.object(runner, "_match_email_to_rule", match), \
            patch.object(runner, "_apply_matches", apply), \
            patch.object(runner, "_stamp_processed_watermark", AsyncMock()):
        await runner._process_past_emails_job(
            A, None, None, 10, False, ME, False, token)
    job = runner._PAST_JOBS.get(A)
    assert job["status"] == status
    assert job["error_code"] == (None if signed_in else "sign_in")
    assert job["error_cause"] == (None if signed_in else runner.PAST_CAUSE_SIGN_IN)
    # A refused sign-in stops the run before the first model call.
    assert match.await_count == int(signed_in)
    assert apply.await_count == int(signed_in)
    assert job["applied"] == 0


# ── EM-S11b: the cleaner sweep in the same field ────────────────────────────


def _sweep(owner: str = ME, **fields) -> int:
    row = {"owner": owner, "status": "running", "applied": 0, **fields}
    return cleanup._SWEEP_JOBS.start(A, **row)


async def test_a_sweep_of_the_viewer_shows_with_no_query() -> None:
    _, before = await _list()
    _sweep(applied=12, scanned=40)
    listed, after = await _list()
    assert listed[A]["sweep_job"] == {"phase": "processing", "processed": 12, "total": 0}
    assert "rules_job" not in listed[A] and "sweep_job" not in listed[B]
    assert after == before


async def test_a_backfill_names_its_download_phase() -> None:
    _sweep(phase="downloading")
    assert (await _list())[0][A]["sweep_job"]["phase"] == "downloading"
    cleanup._SWEEP_JOBS.get(A)["phase"] = "cleaning"
    assert (await _list())[0][A]["sweep_job"]["phase"] == "processing"


async def test_the_sweep_of_another_member_never_shows() -> None:
    _sweep(owner="other@contoso.example")
    assert "sweep_job" not in (await _list())[0][A]


@pytest.mark.parametrize("status", ["done", "error"])
async def test_an_ended_sweep_is_gone(status: str) -> None:
    _sweep()
    cleanup._SWEEP_JOBS.get(A)["status"] = status
    assert "sweep_job" not in (await _list())[0][A]


async def test_a_sweep_and_a_rules_run_show_side_by_side() -> None:
    _sweep()
    runner._past_job_start(A, ME, total=5, dry_run=False)
    listed = (await _list())[0][A]
    assert listed["rules_job"]["total"] == 5
    assert listed["sweep_job"]["total"] == 0


async def test_a_sweep_that_fails_keeps_the_count_of_labelled_mail() -> None:
    """The second page read fails after one label. The run says 1, not 0."""
    row = SimpleNamespace(id="m1", provider_message_id="p1", subject="s",
                          from_address={"email": "a@contoso.example"})
    pages = AsyncMock(side_effect=[[row] * cleanup._SWEEP_PAGE, RuntimeError("db lost")])
    provider = MagicMock()
    provider.authenticate = AsyncMock(return_value=True)
    token = _sweep()
    with patch.object(cleanup, "_tenant_session", bind_db(AsyncMock())), \
            patch.object(cleanup, "_load_rule_patterns", AsyncMock(return_value=[])), \
            patch.object(cleanup, "_rule_label_by_id", AsyncMock(return_value={})), \
            patch.object(cleanup, "_label_tallies", AsyncMock(return_value=({}, {}))), \
            patch.object(cleanup, "_internal_domains", AsyncMock(return_value=set())), \
            patch.object(cleanup, "_sweep_provider", AsyncMock(return_value=(provider, None))), \
            patch.object(cleanup, "_uncategorized_inbox", pages), \
            patch.object(cleanup, "_decide", side_effect=[("News", "r")] + [None] * 600), \
            patch.object(runner, "push_label", AsyncMock(return_value="News")), \
            patch.object(runner, "mirror_label", AsyncMock()):
        await cleanup._sweep_job(A, 10_000, ME, token)
    job = cleanup._SWEEP_JOBS.get(A)
    assert (job["status"], job["categorized"]) == ("error", 1)


def test_an_automatic_sweep_writes_nothing_into_a_members_run() -> None:
    token = _sweep(applied=7)
    cleanup._sweep_tick(A, 99, 500)
    assert cleanup._SWEEP_JOBS.get(A)["applied"] == 7
    cleanup._sweep_tick(A, 8, 500, token=token)
    assert cleanup._SWEEP_JOBS.get(A)["applied"] == 8


async def _status(job: dict) -> dict:
    cleanup._SWEEP_JOBS.set(A, {"owner": ME, **job})
    with patch.object(cleanup, "resolve_account_filter", AsyncMock(return_value=A)):
        return await cleanup.cleanup_status(account_id=A, user=SimpleNamespace(email=ME))


@pytest.mark.parametrize(("error", "code"), [
    ("provider authentication failed", "sign_in"),
    ("The download of older mail failed: invalid_grant", "sign_in"),
    ("The download of older mail failed: x@contoso.example", "download"),
    ("account not found", "unknown"),
    ("RuntimeError: x@contoso.example", "unknown"),
])
async def test_a_failed_sweep_names_a_plain_cause(error: str, code: str) -> None:
    out = await _status({"status": "error", "error": error})
    assert out["error_code"] == code
    assert "contoso" not in out["error_cause"]


async def test_the_status_of_a_done_sweep_has_no_cause() -> None:
    assert "error_cause" not in await _status({"status": "done", "error": None})


async def test_a_backfill_whose_clean_step_fails_does_not_read_done() -> None:
    db = AsyncMock()
    result = MagicMock()
    result.fetchone.return_value = SimpleNamespace(n=3)
    result.rowcount = 0
    db.execute.return_value = result
    token = _sweep(phase="downloading")
    with patch.object(cleanup, "_tenant_session", bind_db(db)), \
            patch("email_ingestion.scheduler._sync_account",
                  AsyncMock(return_value={"fetched": 0})), \
            patch.object(cleanup, "sweep_uncategorized",
                         AsyncMock(return_value={"error": "provider authentication failed"})):
        await cleanup._backfill_and_clean_job(A, None, ME, token)
    assert cleanup._SWEEP_JOBS.get(A)["status"] == "error"
