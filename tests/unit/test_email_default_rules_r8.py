"""R8 for task 5636: the default email rules run by default.

Spec: ``email_app_master_plan.md`` §12.3.13.7 (owner 2026-12-08). Each test
runs on a real Postgres, under FORCE RLS, as the role ``acb_app_h3rls``
(NOSUPERUSER, NOBYPASSRLS). The rig is the one of
``test_email_history_extend_r8.py``.

It proves:

* the seed at connect: once, idempotent, one set under two hooks at once, no
  seed for a mailbox with rules, no reseed after a delete, no DRAFT_EMAIL
  with no settings row (D-EM-6), and nothing with the flag off;
* the Auto-run read: Gmail with no row reads ON only under the flag, and a
  stored false stays OFF;
* the seeded rules reach new mail only, never older mail and never history;
* the backfill: a dry run writes nothing, and ``--apply`` seeds only a
  mailbox with zero rules and no mark, and runs no rule;
* task 5759: Email Cleaner log rows do not stop the seed, a row of a deleted
  member rule does, and the dry run reads the log as the seed does.

Run (real Postgres)::

    export METORITE_SCRATCH_SLOT=<n>
    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_default_rules_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import importlib.util
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole
from acb_common.settings import get_settings
from gateway.routes.email import core
from gateway.routes.email.automation import rules, runner
from sqlalchemy import text

from tests.unit.test_email_history_extend_r8 import _ago, _now
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv
from tests.unit.test_gmail_send_and_drafts import _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ROOT = Path(__file__).resolve().parents[2]
PRESETS = len(rules._PRESET_RULES)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_default_rules_orgs", value)


def _box(p: Any, org: str, *, provider: str = "gmail",
         synced: bool = True) -> SimpleNamespace:
    owner = f"dr-{uuid.uuid4().hex[:8]}@default-rules.test"
    with p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_enabled, sync_interval_secs, "
            "sync_status, initial_sync_done, import_phase, organization_id) "
            "VALUES (:u, :prov, :u, 'x', true, 300, 'idle', :done, "
            ":phase, CAST(:o AS uuid)) RETURNING id"),
            {"u": owner, "o": org, "prov": provider, "done": synced,
             "phase": "done" if synced else "importing"}).scalar_one())
    return SimpleNamespace(
        p=p, admin=p.admin_engine, org=org, aid=aid, owner=owner,
        me=UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=org))


def _drop(*boxes: SimpleNamespace) -> None:
    for m in boxes:
        with m.admin.begin() as c:
            for table in ("email_executed_rules", "email_rules",
                          "email_messages", "email_assistant_settings"):
                c.execute(text(f"DELETE FROM {table} WHERE account_id = "
                               "CAST(:a AS uuid)"), {"a": m.aid})
            c.execute(text("DELETE FROM email_accounts WHERE id = "
                           "CAST(:a AS uuid)"), {"a": m.aid})


def _state(m: SimpleNamespace) -> tuple[int, Any, set[str]]:
    """(rule count, the mark, the action types of the mailbox)."""
    with m.admin.connect() as c:
        n = c.execute(text("SELECT count(*) FROM email_rules WHERE account_id "
                           "= CAST(:a AS uuid)"), {"a": m.aid}).scalar_one()
        mark = c.execute(text("SELECT preset_rules_seeded_at FROM email_accounts "
                              "WHERE id = CAST(:a AS uuid)"), {"a": m.aid}).scalar_one()
        types = set(c.execute(text(
            "SELECT DISTINCT x.type FROM email_actions x JOIN email_rules r "
            "ON r.id = x.rule_id WHERE r.account_id = CAST(:a AS uuid)"),
            {"a": m.aid}).scalars())
    return int(n), mark, types


def _rule(m: SimpleNamespace, name: str = "mine") -> None:
    with m.admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_rules (account_id, name, enabled, "
            "organization_id) VALUES (CAST(:a AS uuid), :n, true, "
            "CAST(:o AS uuid))"), {"a": m.aid, "n": name, "o": m.org})


async def _seed(m: SimpleNamespace) -> list[str] | None:
    async with _as_member(m), core._tenant_session() as db:
        return await rules.seed_default_rules_once(db, m.aid)


async def _auto(m: SimpleNamespace) -> bool:
    async with _as_member(m), core._tenant_session() as db:
        return await rules.auto_run_on(db, m.aid)


# ── 1. The seed at connect ──────────────────────────────────────────────────


async def test_flag_off_seeds_nothing_and_stamps_nothing(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "")
    m = _box(promoted, promoted.org_b)
    try:
        assert await _seed(m) is None
        assert _state(m)[:2] == (0, None)
    finally:
        _drop(m)


async def test_flag_on_seeds_once_after_the_first_sync(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    early = _box(promoted, promoted.org_b, synced=False)
    m = _box(promoted, promoted.org_b)
    try:
        assert await _seed(early) is None  # the first sync is not done
        assert _state(early)[:2] == (0, None)

        installed = await _seed(m)
        assert installed is not None and len(installed) == PRESETS
        n, mark, types = _state(m)
        assert n == PRESETS and mark is not None
        assert "DRAFT_EMAIL" not in types  # no settings row (D-EM-6)
        assert await _seed(m) is None  # once
        assert _state(m)[0] == PRESETS
    finally:
        _drop(early, m)


async def test_two_hooks_at_once_give_one_set(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        async def _one() -> list[str] | None:
            async with core._tenant_session() as db:
                return await rules.seed_default_rules_once(db, m.aid)

        async with _as_member(m):
            got = await asyncio.gather(_one(), _one(), _one())
        assert sorted(len(g) for g in got if g) == [PRESETS]
        assert _state(m)[0] == PRESETS
    finally:
        _drop(m)


async def test_a_mailbox_with_rules_gets_the_mark_only_and_never_a_reseed(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_b, provider="imap")
    try:
        _rule(m)
        assert await _seed(m) == []
        n, mark, _ = _state(m)
        assert n == 1 and mark is not None
        with m.admin.begin() as c:  # the member deletes every rule
            c.execute(text("DELETE FROM email_rules WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": m.aid})
        assert await _seed(m) is None
        assert _state(m)[0] == 0
    finally:
        _drop(m)


async def test_reply_drafts_on_gives_the_reply_preset_a_draft(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """D-EM-6: DRAFT_EMAIL only when the member turned on reply drafts."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        with m.admin.begin() as c:
            c.execute(text("INSERT INTO email_assistant_settings (account_id, "
                           "draft_replies, organization_id) VALUES "
                           "(CAST(:a AS uuid), true, CAST(:o AS uuid))"),
                      {"a": m.aid, "o": m.org})
        await _seed(m)
        assert "DRAFT_EMAIL" in _state(m)[2]
    finally:
        _drop(m)


async def test_the_other_org_is_not_seeded(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    m = _box(promoted, promoted.org_a)
    try:
        assert await _seed(m) is None
        assert _state(m)[:2] == (0, None)
    finally:
        _drop(m)


# ── 2. The Auto-run read ────────────────────────────────────────────────────


async def test_gmail_with_no_row_reads_on_only_under_the_flag(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    g = _box(promoted, promoted.org_b)
    o = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        _flag(monkeypatch, "")
        assert await _auto(g) is False
        assert await _auto(o) is True
        _flag(monkeypatch, promoted.org_a)
        assert await _auto(g) is False
        _flag(monkeypatch, promoted.org_b)
        assert await _auto(g) is True
        assert await _auto(o) is True
        with g.admin.begin() as c:  # any stored OFF wins (D-EM-75)
            c.execute(text("INSERT INTO email_assistant_settings (account_id, "
                           "auto_run, organization_id) VALUES "
                           "(CAST(:a AS uuid), false, CAST(:o AS uuid))"),
                      {"a": g.aid, "o": g.org})
        assert await _auto(g) is False, "a stored OFF wins, stamp or not"
    finally:
        _drop(g, o)


async def test_a_save_under_the_flag_answers_what_the_read_gives(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Review round 2. The PUT answer, the stored row and the GET agree, so
    the switch never shows OFF while the rules run. A save with no Auto-run
    act stores what the read gives (as on main). The member's own OFF stays
    OFF under the flag. A save while the flag is on stores ON, and that ON
    stays after the flag is emptied (the one-way edge of §12.3.13.7)."""
    from gateway.routes.email.automation import assistant

    _assert_non_priv(app_engine)
    _flag(monkeypatch, promoted.org_b)
    g = _box(promoted, promoted.org_b)
    try:
        async with _as_member(g):
            got = await assistant.get_assistant_settings(g.aid, user=g.me)
        assert got["auto_run"] is True and got["auto_run_chosen"] is False
        body = {k: v for k, v in got.items()
                if k in assistant.AssistantSettingsModel.model_fields}
        body["signature"] = None
        body.pop("auto_run")  # a body that does not say
        async with _as_member(g):
            put = await assistant.put_assistant_settings(
                assistant.AssistantSettingsModel(**body), user=g.me)
            again = await assistant.get_assistant_settings(g.aid, user=g.me)
        assert put["auto_run"] is True and again["auto_run"] is True
        assert await _auto(g) is True
        # The one-way edge: an empty flag keeps the stored ON.
        _flag(monkeypatch, "")
        assert await _auto(g) is True
        _flag(monkeypatch, promoted.org_b)
        # The member's own OFF, with its stamp, stays OFF under the flag.
        body["auto_run"], body["auto_run_choice"] = False, True
        async with _as_member(g):
            put = await assistant.put_assistant_settings(
                assistant.AssistantSettingsModel(**body), user=g.me)
        assert put["auto_run"] is False and await _auto(g) is False
        # A later save that does not say keeps the OFF.
        body.pop("auto_run"), body.pop("auto_run_choice")
        async with _as_member(g):
            put = await assistant.put_assistant_settings(
                assistant.AssistantSettingsModel(**body), user=g.me)
        assert put["auto_run"] is False and await _auto(g) is False
    finally:
        _drop(g)


async def test_the_claim_refuses_a_stamped_mailbox(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Verify defect 1: ``seed_presets_once`` itself refuses a mailbox with
    the mark, so a plan that read NULL before another path seeded and the
    member deleted the rules never seeds again."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET preset_rules_seeded_at "
                           "= now() WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        async with _as_member(m), core._tenant_session() as db:
            assert await rules.seed_presets_once(db, m.aid) is None
        assert _state(m)[0] == 0
    finally:
        _drop(m)


async def test_a_mailbox_that_ran_rules_before_gets_the_mark_only(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Review P2: a member emptied the mailbox before the mark existed."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        with m.admin.begin() as c:
            c.execute(text(
                "INSERT INTO email_executed_rules (account_id, status, "
                "organization_id) VALUES (CAST(:a AS uuid), 'APPLIED', "
                "CAST(:o AS uuid))"), {"a": m.aid, "o": m.org})
        assert await _seed(m) == []
        n, mark, _ = _state(m)
        assert n == 0 and mark is not None
    finally:
        _drop(m)


def _cleaner_rows(m: SimpleNamespace, *names: str) -> None:
    """Log rows as the Email Cleaner writes them (``cleanup.py``): no rule,
    no match source, ``["LABEL"]``, APPLIED and automated."""
    with m.admin.begin() as c:
        for name in names:
            c.execute(text(
                "INSERT INTO email_executed_rules (account_id, rule_id, "
                "rule_name, status, automated, actions_taken, reason, "
                "organization_id) VALUES (CAST(:a AS uuid), NULL, :n, "
                "'APPLIED', true, '[\"LABEL\"]', 'Categorized as X from Y.', "
                "CAST(:o AS uuid))"), {"a": m.aid, "n": name, "o": m.org})


def _deleted_rule_row(m: SimpleNamespace, name: str) -> None:
    """A row of a member rule, as ``runner._apply_and_log_match`` writes it.
    Then the member deletes the rule, and ON DELETE SET NULL clears the id."""
    with m.admin.begin() as c:
        rid = c.execute(text(
            "INSERT INTO email_rules (account_id, name, enabled, "
            "organization_id) VALUES (CAST(:a AS uuid), :n, true, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": m.aid, "n": name, "o": m.org}).scalar_one()
        c.execute(text(
            "INSERT INTO email_executed_rules (account_id, rule_id, rule_name, "
            "status, automated, actions_taken, reason, match_source, "
            "organization_id) VALUES (CAST(:a AS uuid), :r, :n, 'APPLIED', "
            "true, '[\"LABEL\"]', 'Matched.', 'static', CAST(:o AS uuid))"),
            {"a": m.aid, "r": rid, "n": name, "o": m.org})
        c.execute(text("DELETE FROM email_rules WHERE id = :r"), {"r": rid})
        left = c.execute(text(
            "SELECT count(*) FROM email_executed_rules WHERE account_id = "
            "CAST(:a AS uuid) AND rule_id IS NULL AND rule_name = :n"),
            {"a": m.aid, "n": name}).scalar_one()
    assert left == 1, "the delete keeps the log row with rule_id NULL"


def _cleaner_names() -> tuple[str, ...]:
    from gateway.routes.email.automation import cleanup

    return (f"{cleanup.CLEANER_LOG_NAME} · Newsletter",
            "Email Cleaner · Notification", "Email Cleaner · Receipt",
            "Inbox Cleaner · Marketing")


async def test_a_mailbox_with_only_cleaner_rows_is_seeded(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (a). The Email Cleaner rows are not a member's choice."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        _cleaner_rows(m, *_cleaner_names())
        installed = await _seed(m)
        assert installed is not None and len(installed) == PRESETS
        n, mark, types = _state(m)
        assert n == PRESETS and mark is not None
        assert "DRAFT_EMAIL" not in types  # no settings row (D-EM-6)
    finally:
        _drop(m)


async def test_a_deleted_member_rule_in_the_log_gives_the_mark_only(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (b). A row of a deleted member rule still counts. That holds
    for a member rule with a Cleaner-like name too."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    plain = _box(promoted, promoted.org_b)
    alike = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        _deleted_rule_row(plain, f"Newsletters {uuid.uuid4().hex[:8]}")
        _deleted_rule_row(alike, f"Email Cleaner · {uuid.uuid4().hex[:8]}")
        for m in (plain, alike):
            assert await _seed(m) == []
            n, mark, _ = _state(m)
            assert n == 0 and mark is not None
    finally:
        _drop(plain, alike)


async def test_cleaner_rows_and_a_deleted_member_rule_give_the_mark_only(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (c). The member emptied the rules, and the Cleaner ran too."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        _cleaner_rows(m, *_cleaner_names())
        _deleted_rule_row(m, f"Receipts {uuid.uuid4().hex[:8]}")
        assert await _seed(m) == []
        n, mark, _ = _state(m)
        assert n == 0 and mark is not None
    finally:
        _drop(m)


async def test_a_stamped_mailbox_with_only_cleaner_rows_returns_none(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (d). The claim stays first: a stamp wins over the log."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        _cleaner_rows(m, *_cleaner_names())
        with m.admin.begin() as c:
            c.execute(text("UPDATE email_accounts SET preset_rules_seeded_at "
                           "= now() WHERE id = CAST(:a AS uuid)"), {"a": m.aid})
        async with _as_member(m), core._tenant_session() as db:
            assert await rules.seed_presets_once(db, m.aid) is None
        assert _state(m)[0] == 0
    finally:
        _drop(m)


async def test_a_cleaner_like_row_with_other_actions_gives_the_mark_only(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (e). The ``actions_taken`` term: no rule id, no match source
    and a Cleaner name are not enough. The actions must be ``["LABEL"]``."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        name = f"Email Cleaner · {uuid.uuid4().hex[:8]}"
        _cleaner_rows(m, name)
        with m.admin.begin() as c:
            c.execute(text(
                "UPDATE email_executed_rules SET actions_taken = '[]' "
                "WHERE account_id = CAST(:a AS uuid) AND rule_name = :n"),
                {"a": m.aid, "n": name})
        assert await _seed(m) == []
        n, mark, _ = _state(m)
        assert n == 0 and mark is not None
    finally:
        _drop(m)


async def test_a_cleaner_like_row_with_a_live_rule_id_counts(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759 (f). The ``rule_id IS NULL`` term: a row of a live rule, with
    no match source, ``["LABEL"]`` and a Cleaner name, still counts."""
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        name = f"Email Cleaner · {uuid.uuid4().hex[:8]}"
        with m.admin.begin() as c:
            rid = c.execute(text(
                "INSERT INTO email_rules (account_id, name, enabled, "
                "organization_id) VALUES (CAST(:a AS uuid), :n, true, "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": m.aid, "n": name, "o": m.org}).scalar_one()
            c.execute(text(
                "INSERT INTO email_executed_rules (account_id, rule_id, "
                "rule_name, status, automated, actions_taken, reason, "
                "organization_id) VALUES (CAST(:a AS uuid), :r, :n, "
                "'APPLIED', true, '[\"LABEL\"]', 'Matched.', "
                "CAST(:o AS uuid))"),
                {"a": m.aid, "r": rid, "n": name, "o": m.org})
        async with _as_member(m), core._tenant_session() as db:
            assert await rules.ran_rules_before(db, m.aid) is True
    finally:
        _drop(m)


async def test_the_seed_and_add_defaults_at_once_both_succeed(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Review P2: ``ON CONFLICT DO NOTHING`` in the one seeder."""
    _assert_non_priv(app_engine)
    m = _box(promoted, promoted.org_b)
    try:
        async def _one() -> list[str]:
            async with core._tenant_session() as db:
                return await rules._seed_preset_rules(
                    db, m.aid, "gmail", skip_existing=True)

        async with _as_member(m):
            got = await asyncio.gather(_one(), _one())
        assert sum(len(g) for g in got) == PRESETS
        assert _state(m)[0] == PRESETS
    finally:
        _drop(m)


# ── 3. The seeded rules reach new mail only ─────────────────────────────────


async def test_seeded_rules_skip_older_mail_and_history(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    _flag(monkeypatch, "*")
    m = _box(promoted, promoted.org_b)
    try:
        def _mail(pid: str, at: Any) -> None:
            with m.admin.begin() as c:
                c.execute(text(
                    "INSERT INTO email_messages (account_id, "
                    "provider_message_id, thread_id, folder, subject, "
                    "from_address, to_addresses, received_at, organization_id)"
                    " VALUES (CAST(:a AS uuid), :p, :t, 'inbox', 'S', "
                    "'{}'::jsonb, '[]'::jsonb, :at, CAST(:o AS uuid))"),
                    {"a": m.aid, "p": pid, "t": f"t-{pid}", "at": at,
                     "o": m.org})

        _mail("before", _ago(2))  # synced before the seed
        with m.admin.begin() as c:  # a history mark, as an extend writes it
            c.execute(text(
                "UPDATE email_accounts SET history_before = :hb, "
                "history_set_at = :hs WHERE id = CAST(:a AS uuid)"),
                {"hb": _ago(30), "hs": _ago(1), "a": m.aid})
        _mail("hist", _ago(50))  # stored after the mark, below it
        await _seed(m)
        _mail("new", _now())  # the next new mail
        async with _as_member(m), core._tenant_session() as db:
            rows = set((await db.execute(text(
                "SELECT em.provider_message_id FROM email_messages em "
                "WHERE em.account_id = :aid " + runner._NEW_MAIL_ONLY),
                {"aid": m.aid})).scalars())
        assert rows == {"new"}
    finally:
        _drop(m)


# ── 4. The backfill ─────────────────────────────────────────────────────────


def _script() -> Any:
    path = ROOT / "scripts" / "seed_default_email_rules.py"
    spec = importlib.util.spec_from_file_location("seed_default_email_rules", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


async def test_backfill_dry_run_writes_nothing_and_apply_seeds_only_the_empty(
        promoted, app_engine, monkeypatch):  # noqa: F811
    _assert_non_priv(app_engine)
    mod = _script()

    async def _no_run(*a: Any, **kw: Any) -> None:
        raise AssertionError("the backfill must run no rule")

    monkeypatch.setattr(runner, "_run_rules_job", _no_run)
    empty = _box(promoted, promoted.org_b)
    full = _box(promoted, promoted.org_b, provider="microsoft")
    gone = _box(promoted, promoted.org_b, provider="imap")
    try:
        _rule(full)
        with gone.admin.begin() as c:  # seeded before, then emptied
            c.execute(text("UPDATE email_accounts SET preset_rules_seeded_at "
                           "= now() WHERE id = CAST(:a AS uuid)"),
                      {"a": gone.aid})
        mine = {empty.aid, full.aid, gone.aid}

        def _lines(out: dict[str, Any]) -> dict[str, str]:
            return {ln.split(" ")[0]: ln.split("-> ")[1]
                    for ln in out["lines"] if ln.split(" ")[0] in mine}

        _flag(monkeypatch, "")
        async with _as_member(empty):
            out = await mod.run_org(promoted.org_b, apply=True)
        assert _lines(out)[empty.aid] == "flag off"
        assert _state(empty)[:2] == (0, None)

        _flag(monkeypatch, promoted.org_b)
        async with _as_member(empty):
            out = await mod.run_org(promoted.org_b, apply=False)
        assert _lines(out) == {empty.aid: "would seed", full.aid: "has rules",
                               gone.aid: "seeded before"}
        assert _state(empty)[:2] == (0, None)

        async with _as_member(empty):
            out = await mod.run_org(promoted.org_b, apply=True)
        assert _lines(out)[empty.aid] == f"seeded {PRESETS}"
        assert _state(empty)[0] == PRESETS
        assert _state(full)[0] == 1 and _state(full)[1] is None
        assert _state(gone)[0] == 0
        # A second run changes nothing.
        async with _as_member(empty):
            out = await mod.run_org(promoted.org_b, apply=True)
        assert _lines(out)[empty.aid] == "has rules"
        assert _state(empty)[0] == PRESETS
    finally:
        _drop(empty, full, gone)


async def test_backfill_dry_run_reads_the_log_as_the_seed_does(
        promoted, app_engine, monkeypatch):  # noqa: F811
    """Task 5759. The dry run says "would seed" only where the seed seeds."""
    _assert_non_priv(app_engine)
    mod = _script()
    _flag(monkeypatch, promoted.org_b)
    cleaner = _box(promoted, promoted.org_b)
    emptied = _box(promoted, promoted.org_b, provider="microsoft")
    try:
        _cleaner_rows(cleaner, *_cleaner_names())
        _deleted_rule_row(emptied, f"Mine {uuid.uuid4().hex[:8]}")
        mine = {cleaner.aid, emptied.aid}

        def _lines(out: dict[str, Any]) -> dict[str, str]:
            return {ln.split(" ")[0]: ln.split("-> ")[1]
                    for ln in out["lines"] if ln.split(" ")[0] in mine}

        async with _as_member(cleaner):
            out = await mod.run_org(promoted.org_b, apply=False)
        assert _lines(out) == {cleaner.aid: "would seed",
                               emptied.aid: "would mark only"}
        assert _state(cleaner)[:2] == (0, None)
        assert _state(emptied)[:2] == (0, None)

        async with _as_member(cleaner):
            out = await mod.run_org(promoted.org_b, apply=True)
        assert _lines(out) == {cleaner.aid: f"seeded {PRESETS}",
                               emptied.aid: "marked only"}
        assert _state(cleaner)[0] == PRESETS
        n, mark, _ = _state(emptied)
        assert n == 0 and mark is not None
    finally:
        _drop(cleaner, emptied)
