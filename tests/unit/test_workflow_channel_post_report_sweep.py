"""CH-TEAM-2f — a restart never loses a report of Act and report (task 6333). Hermetic.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3
``CH-TEAM-2f`` and D131.3. Code: ``team_channels/posts.py``
(``claim_report``, ``open_reports``), ``routes/workflows/channel_post.py``
(``_report_sent``, ``swept_post``, ``report_open_post``),
``routes/workflows/scheduler.py`` (``scan_channel_reports``) and migration
792 (``team_channel_posts.reported_at``).

CH-TEAM-3d (task 6437) adds migration 795 (``team_channel_posts.digest_text``):
the claim of a computed post at Act and report stores its exact text, and
the sweep files that text. Done-when → test:

| # | Here | R8 file |
|---|---|---|
| 1. A lost standup report from the sweep holds the exact text | ``test_open_reports_reads_the_stored_text``, ``test_kept_text_is_only_on_a_sending_row_at_act_and_report``; ``test_workflow_channel_post_digest.py`` ``test_act_and_report_gives_the_claim_the_text_that_goes``, ``test_the_swept_report_of_a_computed_post_holds_the_stored_text`` | ``test_3d_dw1_a_lost_standup_report_holds_the_exact_text`` |
| 2. The literal path does not change | ``test_the_insert_of_a_literal_or_refused_row_keeps_no_text``, ``test_the_state_words_with_the_post_text`` | ``test_3d_dw2_a_literal_post_keeps_no_text_and_the_same_report`` |
| 3. The migration applies and runs again | ``test_migration_795_adds_one_nullable_text_and_no_grant`` | ``test_3d_dw3_digest_text_is_a_nullable_text_and_795_runs_again`` |
| 4. The column widens no reader | ``test_only_the_sweep_read_names_digest_text`` | ``test_3d_dw4_digest_text_has_the_readers_of_its_table`` |

CH-TEAM-3e (task 6450) clears the text of a row older than the lookback,
with no migration. Done-when → test:

| # | Here | R8 file |
|---|---|---|
| 1. A row older than 24 h has no text after one pass | ``test_3e_the_clear_takes_the_complement_of_the_lookback``, ``test_3e_the_sweep_clears_each_open_org_after_its_reports`` | ``test_3e_dw1_a_row_older_than_the_lookback_loses_its_text`` |
| 2. A row inside the lookback keeps its text for the report | ``test_3e_the_clear_takes_the_complement_of_the_lookback`` | ``test_3e_dw2_a_row_inside_the_lookback_keeps_its_text_for_the_report`` |
| Dark, and a fault | ``test_3e_an_org_off_the_lists_gets_no_clear``, ``test_3e_a_fault_of_the_clear_keeps_the_reports_and_the_next_org``, ``test_3e_a_fault_of_the_read_still_clears_the_org`` | ``test_3e_an_org_off_the_lists_keeps_its_text`` |

This file needs no database. The R8 half, with a real run, the real claim
under FORCE RLS and a second org, is
``tests/unit/test_workflow_channel_post_report_sweep_r8.py``.

**Mutations.** Each was run once with the mutation in place, and each turned
the named tests red. Then it was reverted.

| # | Mutant | Red |
|---|---|---|
| F1 | ``_report_sent`` drops ``claim_report`` | ``test_the_run_takes_the_claim_before_it_files``, ``test_a_refused_claim_of_the_run_files_and_bumps_nothing``. R8 ``test_dw2_a_post_that_the_run_reported_gets_no_report_from_the_sweep``, ``test_dw2_a_run_and_a_sweep_at_the_same_time_file_one_report``, ``test_dw6_a_cancel_whose_settle_failed_gets_one_unsure_report`` |
| F2 | ``report_open_post`` drops ``claim_report`` | ``test_a_refused_claim_of_the_sweep_files_nothing``, ``test_the_state_words_with_the_post_text``. R8 ``test_dw1_*``, ``test_dw2_a_run_and_a_sweep_*``, ``test_dw5_a_fault_of_one_row_*``, ``test_dw6_a_lost_cancel_*`` |
| F3 | ``scan_channel_reports`` drops the ``org_allowed`` gate | ``test_the_org_gate_comes_before_any_read`` (and two more of the sweep). R8 ``test_dw3_an_org_off_the_lists_reads_no_row`` |
| F4 | ``_OPEN_REPORTS_SQL`` drops the lookback | ``test_the_read_takes_the_grace_and_the_lookback``. R8 ``test_dw4_a_row_older_than_the_lookback_gets_no_report`` |
| F5 | ``REPORT_OPEN`` drops ``sending`` | ``test_the_open_states_are_sending_sent_and_unsure``. R8 ``test_dw6_a_cancel_whose_settle_failed_gets_one_unsure_report``, ``test_dw6_a_lost_cancel_report_of_a_sending_row_comes_from_the_sweep`` |
| F6 | The backfill of 792 takes the unbound UPDATE for each role | R8 ``test_dw7_the_backfill_binds_each_org_for_a_role_that_rls_binds`` |
| F7 | ``report_open_post`` drops the ``park._owner_in_org`` check | ``test_a_reader_who_left_the_org_gets_no_report_and_the_row_closes``. R8 ``test_a_reader_who_left_the_org_gets_no_report_from_the_sweep`` |
| F8 | ``_report_sent`` keeps the claim after a fault of ``file_owner_report`` | R8 ``test_dw5_a_fault_of_the_run_report_rolls_back_its_claim`` |
| F9 | ``run_post`` gives the claim no ``digest_text`` | ``test_workflow_channel_post_digest.py`` ``test_act_and_report_gives_the_claim_the_text_that_goes``. R8 ``test_3d_dw1_a_lost_standup_report_holds_the_exact_text`` |
| F10 | ``swept_post`` drops the stored text of a computed post | ``test_workflow_channel_post_digest.py`` ``test_the_swept_report_of_a_computed_post_holds_the_stored_text``. R8 ``test_3d_dw1_a_lost_standup_report_holds_the_exact_text`` |
| F11 | ``run_post`` keeps the text of a literal post too | R8 ``test_3d_dw2_a_literal_post_keeps_no_text_and_the_same_report`` |
| F12 | Migration 795 drops ``IF NOT EXISTS`` | ``test_migration_795_adds_one_nullable_text_and_no_grant``. R8 ``test_3d_dw3_digest_text_is_a_nullable_text_and_795_runs_again`` |
| F13 | Migration 795 grants ``SELECT (digest_text)`` to PUBLIC | ``test_migration_795_adds_one_nullable_text_and_no_grant``. R8 ``test_3d_dw4_digest_text_has_the_readers_of_its_table`` |
| F14 | ``_RECENT_SQL`` reads ``digest_text`` | ``test_only_the_sweep_read_names_digest_text``, ``test_open_reports_reads_the_stored_text`` |
| F15 | ``_CLAIM_REPORT_SQL`` keeps ``digest_text`` after the report | ``test_the_claim_is_one_conditional_update_of_the_run_and_the_node``, ``test_only_the_sweep_read_names_digest_text``. R8 ``test_3d_the_run_report_clears_the_text``, ``test_3d_the_sweep_report_clears_the_text``, ``test_3d_a_failed_run_report_keeps_the_text_for_the_sweep``. The digest R8 ``test_act_and_report_*`` |
| F16 | ``_FINISH_SQL`` keeps ``digest_text`` on a ``failed`` row | ``test_only_the_sweep_read_names_digest_text``. R8 ``test_3d_a_failed_send_clears_the_text`` |
| F17 | ``_CLEAR_STALE_TEXT_SQL`` takes ``<`` for ``<=`` | ``test_3e_the_clear_takes_the_complement_of_the_lookback``. No R8 test sits on the exact bound |
| F18 | ``_CLEAR_STALE_TEXT_SQL`` drops the lookback bound | ``test_3e_the_clear_takes_the_complement_of_the_lookback``. R8 ``test_3e_dw2_a_row_inside_the_lookback_keeps_its_text_for_the_report`` |
| F19 | ``scan_channel_reports`` drops the call of ``_clear_stale_texts`` | ``test_3e_the_sweep_clears_each_open_org_after_its_reports``. R8 ``test_3e_dw1_a_row_older_than_the_lookback_loses_its_text`` |
| F20 | ``_clear_stale_texts`` drops its ``try`` | ``test_3e_a_fault_of_the_clear_keeps_the_reports_and_the_next_org`` |
| F21 | The call of ``_clear_stale_texts`` moves into ``_report_org``, after the reports | ``test_3e_a_fault_of_the_read_still_clears_the_org`` |
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from gateway.routes.workflows import channel_post, park, scheduler
from gateway.routes.workflows.engine.graph import compile_graph
from gateway.team_channels import posts, store

from tests.unit import _r8_lists as r8_lists

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_MIGRATIONS = _ROOT / "infra" / "postgres"

ORG = "0d4b8f5e-0000-4000-8000-0000000000a1"
ORG_B = "0d4b8f5e-0000-4000-8000-0000000000b2"
CHANNEL = "6b2f1c3a-0000-4000-8000-0000000000a2"
RUN = "9a1b2c3d-0000-4000-8000-0000000000a3"
OWNER = "asha@sweep.test"
TEXT = "The weekly price list is out."


def _serialized(body: str = TEXT) -> dict:
    nodes = [{"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
              "data": {"label": nid, "config": config}}
             for nid, ntype, config in (
                 ("start", "trigger", {"kind": "schedule"}), ("gate", "approval", {}),
                 ("post", "channel_post", {"channel_id": CHANNEL, "text": body, "refs": []}))]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _digest(body: str = TEXT, reader: str = OWNER) -> str:
    return channel_post.post_digest(CHANNEL, body, (), reader)


def _row(state: str = posts.SENT, *, org: str = ORG, run: str = RUN,
         digest: str | None = None, rid: str = "row-1") -> Any:
    return SimpleNamespace(id=rid, organization_id=org, channel_id=CHANNEL,
                           workflow_id="wf-1", run_id=run, node_id="post", reader=OWNER,
                           post_digest=digest or _digest(), state=state)


# ── The suite lists and the migration ──────────────────────────────────────


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_workflow_channel_post_report_sweep_r8.py" in r8_lists.must_run()


def _migration() -> str:
    """Migration 792, found by CONTENT, so a renumber at merge (R1) does not
    break this test."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "ADD COLUMN IF NOT EXISTS reported_at" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def test_the_migration_adds_a_nullable_mark_and_fills_the_old_rows() -> None:
    sql = " ".join(_migration().split())
    assert "BEGIN; SET LOCAL lock_timeout = '5s';" in sql
    assert ("ALTER TABLE team_channel_posts ADD COLUMN IF NOT EXISTS reported_at "
            "TIMESTAMPTZ NULL;") in sql
    assert "SET reported_at = updated_at" in sql
    assert "AND level = 'act_and_report' AND state IN ('sending', 'sent', 'unsure') " \
           "AND reported_at IS NULL" in sql
    # FORCE RLS binds a table owner that is not a superuser, so that role
    # binds each org in turn. The bind ends as '' (the shape of 620).
    assert "(rolsuper OR rolbypassrls)" in sql
    assert "FOR org IN SELECT o.id FROM organization o LOOP" in sql
    assert "PERFORM set_config('app.tenant_id', org::text, true);" in sql
    assert "WHERE organization_id = org AND level = 'act_and_report'" in sql
    assert "PERFORM set_config('app.tenant_id', '', true);" in sql
    assert "COMMENT ON COLUMN team_channel_posts.reported_at" in sql
    assert sql.rstrip().endswith("COMMIT;")
    body = re.sub(r"--[^\n]*", "", _migration()).upper()
    for word in ("DROP ", "NOT NULL", "RENAME", "DEFAULT "):
        assert word not in body, word


# ── The open states, the claim and the read ────────────────────────────────


def test_the_open_states_are_sending_sent_and_unsure() -> None:
    """Mutant F5 (``sending`` dropped) goes red here. A crash during the
    send, or a cancel whose last write failed, leaves a ``sending`` row."""
    assert posts.REPORT_OPEN == (posts.SENDING, posts.SENT, posts.UNSURE)
    for sql in (posts._CLAIM_REPORT_SQL, posts._OPEN_REPORTS_SQL):
        flat = " ".join(sql.split())
        assert "state IN ('sending', 'sent', 'unsure')" in flat
        assert "level = 'act_and_report'" in flat
        assert "reported_at IS NULL" in flat
        assert f"organization_id = {store._BOUND_ORG}" in flat


def test_the_claim_is_one_conditional_update_of_the_run_and_the_node() -> None:
    """The claim also clears ``digest_text`` (CH-TEAM-3d). Mutant F15 goes
    red here."""
    flat = " ".join(posts._CLAIM_REPORT_SQL.split())
    assert flat.startswith(
        "UPDATE team_channel_posts SET reported_at = now(), digest_text = NULL WHERE ")
    assert "AND run_id = CAST(:run AS uuid) AND node_id = :node RETURNING id" in flat
    assert flat.count("UPDATE ") == 1


def test_the_read_takes_the_grace_and_the_lookback() -> None:
    """Mutant F4 (no lookback) goes red here. The DB clock decides both."""
    flat = " ".join(posts._OPEN_REPORTS_SQL.split())
    assert "updated_at <= now() - make_interval(secs => :grace)" in flat
    assert "updated_at > now() - make_interval(secs => :lookback)" in flat
    assert "LIMIT :n" in flat and flat.startswith("SELECT ")


def test_the_grace_is_10_minutes_and_the_lookback_24_hours() -> None:
    assert scheduler.REPORT_GRACE == 600.0
    assert scheduler.REPORT_LOOKBACK == 86400.0
    assert scheduler.REPORT_GRACE < scheduler.REPORT_LOOKBACK


class _Db:
    """A fake session that records each statement and gives *rows*."""

    def __init__(self, rows: list[Any] | None = None, *, first: Any = None) -> None:
        self.rows = rows or []
        self.first_row = first
        self.seen: list[tuple[str, dict]] = []

    async def execute(self, statement: Any, params: dict | None = None) -> Any:
        self.seen.append((str(statement), dict(params or {})))
        return SimpleNamespace(first=lambda: self.first_row,
                               fetchall=lambda: list(self.rows),
                               fetchone=lambda: self.first_row)


def test_claim_report_is_true_only_when_it_changed_the_row() -> None:
    db = _Db(first=SimpleNamespace(id="row-1"))
    assert asyncio.run(posts.claim_report(db, RUN, "post")) is True
    assert db.seen[0][1] == {"run": RUN, "node": "post"}
    assert asyncio.run(posts.claim_report(_Db(first=None), RUN, "post")) is False


def test_open_reports_passes_the_window_to_the_db_clock() -> None:
    db = _Db(rows=[_row()])
    rows = asyncio.run(posts.open_reports(db, grace=600, lookback=86400, limit=50))
    assert len(rows) == 1
    assert db.seen[0][1] == {"grace": 600.0, "lookback": 86400.0, "n": 50}


def test_posts_stays_the_one_writer_of_reported_at() -> None:
    writers = {p.relative_to(_GATEWAY).as_posix() for p in sorted(_GATEWAY.rglob("*.py"))
               if re.search(r"SET\s+reported_at", p.read_text(encoding="utf-8"))}
    assert writers == {"team_channels/posts.py"}


# ── CH-TEAM-3d: the stored text of a computed post (migration 795) ─────────


def _migration_795() -> str:
    """Migration 795, found by CONTENT, so a renumber at merge (R1) does not
    break this test."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if "COMMENT ON COLUMN team_channel_posts.digest_text" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def test_migration_795_adds_one_nullable_text_and_no_grant() -> None:
    """Expand only (R6): one nullable text with no default, so the ADD is a
    change of the catalog. It adds no grant and no policy, so the column
    takes the readers of its table. Mutants F12 and F13 go red here."""
    sql = " ".join(_migration_795().split())
    assert "BEGIN; SET LOCAL lock_timeout = '5s';" in sql
    assert ("ALTER TABLE team_channel_posts ADD COLUMN IF NOT EXISTS digest_text "
            "TEXT NULL;") in sql
    assert "COMMENT ON COLUMN team_channel_posts.digest_text" in sql
    assert sql.rstrip().endswith("COMMIT;")
    body = re.sub(r"--[^\n]*", "", _migration_795()).upper()
    for word in ("DROP ", "NOT NULL", "RENAME", "DEFAULT ", "GRANT ", "REVOKE ",
                 "POLICY", "UPDATE ", "ROW LEVEL SECURITY"):
        assert word not in body, word
    assert body.count("ALTER TABLE") == 1


def test_only_the_sweep_read_names_digest_text() -> None:
    """The text holds the task titles that the owner's scope reads. In
    ``posts.py`` only the INSERT of the claim and the read of the sweep give
    it a value or read it. The claim of the report, the finish and the
    clear of an old row (CH-TEAM-3e) only set it to NULL. In the gateway, only ``posts.py`` and ``channel_post.py``
    name it, so no route, export or node result reads it. Mutant F14 goes
    red here."""
    named = sorted(name for name, value in vars(posts).items()
                   if name.endswith("_SQL") and isinstance(value, str)
                   and "digest_text" in value)
    assert named == ["_CLAIM_REPORT_SQL", "_CLEAR_STALE_TEXT_SQL", "_FINISH_SQL",
                     "_INSERT_SQL", "_OPEN_REPORTS_SQL"]
    clear = " ".join(posts._CLEAR_STALE_TEXT_SQL.split())
    assert clear.count("digest_text") == 2
    assert "SET digest_text = NULL WHERE" in clear and "digest_text IS NOT NULL" in clear
    claim = " ".join(posts._CLAIM_REPORT_SQL.split())
    assert claim.count("digest_text") == 1 and "digest_text = NULL" in claim
    finish = " ".join(posts._FINISH_SQL.split())
    assert finish.count("digest_text") == 2
    assert ("digest_text = CASE WHEN :state = 'failed' THEN NULL ELSE digest_text END"
            in finish)
    files = {p.relative_to(_GATEWAY).as_posix() for p in sorted(_GATEWAY.rglob("*.py"))
             if "digest_text" in p.read_text(encoding="utf-8")}
    assert files == {"team_channels/posts.py", "routes/workflows/channel_post.py"}


def _facts(*, level: str = "act_and_report", text: str | None = "Standup\nAsha — done: 1",
           decision: str | None = None) -> posts.PostFacts:
    return posts.PostFacts(organization_id=ORG, channel_id=CHANNEL, workflow_id="wf-1",
                           run_id=RUN, node_id="post", reader=OWNER, decision_id=decision,
                           digest=_digest(), level=level, digest_text=text)


def test_kept_text_is_only_on_a_sending_row_at_act_and_report() -> None:
    facts = _facts()
    assert posts._kept_text(facts, posts.SENDING) == facts.digest_text
    for state in (posts.REFUSED, posts.SENT, posts.UNSURE, posts.FAILED):
        assert posts._kept_text(facts, state) is None, state
    assert posts._kept_text(_facts(level="ask_each_run", decision="d-1"), posts.SENDING) is None
    assert posts._kept_text(_facts(text=None), posts.SENDING) is None
    assert posts._kept_text(_facts(text=""), posts.SENDING) is None


def test_the_insert_of_a_literal_or_refused_row_keeps_no_text() -> None:
    """A literal post gives no text, and a ``refused`` row sent nothing, so
    each INSERT binds NULL. The ``sending`` row of a computed post binds
    the text."""
    db = _Db(first=SimpleNamespace(id="row-1"))
    asyncio.run(posts._insert(db, _facts(text=None), posts.SENDING, ""))
    asyncio.run(posts._insert(db, _facts(), posts.REFUSED, posts.PAUSED))
    asyncio.run(posts._insert(db, _facts(), posts.SENDING, ""))
    assert [params["digest_text"] for _sql, params in db.seen] == [
        None, None, "Standup\nAsha — done: 1"]
    assert all("digest_text" in sql for sql, _params in db.seen)


def test_open_reports_reads_the_stored_text() -> None:
    flat = " ".join(posts._OPEN_REPORTS_SQL.split())
    assert "post_digest, state, digest_text FROM team_channel_posts" in flat
    assert "digest_text" not in posts._RECENT_SQL


# ── The sweep: the org gate, the window, a fault ───────────────────────────


def _sweep(monkeypatch: pytest.MonkeyPatch, *, allowed: set[str],
           rows: dict[str, list[Any]], faults: set[str] | None = None,
           org_fault: set[str] | None = None,
           clear_fault: set[str] | None = None) -> dict[str, Any]:
    """``scheduler.scan_channel_reports`` with fake sessions. *rows* gives
    the open rows of each org. *faults* names the row ids whose report
    raises. *org_fault* names the orgs whose read raises. *clear_fault*
    names the orgs whose text clear (CH-TEAM-3e) raises."""
    seen: dict[str, Any] = {"events": [], "reads": [], "filed": [], "bumped": [],
                            "warned": [], "cleared": []}

    async def _orgs() -> list[str]:
        return [ORG, ORG_B]

    def _allowed(org: str) -> bool:
        seen["events"].append(("gate", org))
        return org in allowed

    @contextlib.asynccontextmanager
    async def _session(org: str) -> Any:
        seen["events"].append(("session", org))
        yield SimpleNamespace(org=org)

    async def _open(db: Any, **kw: Any) -> list[Any]:
        seen["reads"].append((db.org, kw))
        if db.org in (org_fault or set()):
            raise RuntimeError("the read failed")
        return list(rows.get(db.org, []))

    async def _clear(db: Any, **kw: Any) -> int:
        seen["events"].append(("clear", db.org))
        if db.org in (clear_fault or set()):
            raise RuntimeError("the clear failed")
        seen["cleared"].append((db.org, kw))
        return 1

    async def _report(db: Any, row: Any) -> bool:
        if row.id in (faults or set()):
            raise RuntimeError("the report failed")
        seen["filed"].append((db.org, row.id))
        return True

    async def _bump(org: str, owner: str) -> None:
        seen["bumped"].append((org, owner))

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            seen["warned"].append((event, kw))

        def info(self, *_a: Any, **_k: Any) -> None:
            return None

    monkeypatch.setattr(scheduler, "_organization_ids", _orgs)
    monkeypatch.setattr(channel_post, "org_allowed", _allowed)
    monkeypatch.setattr(scheduler, "_tenant_session", _session)
    monkeypatch.setattr(posts, "open_reports", _open)
    monkeypatch.setattr(posts, "clear_stale_texts", _clear)
    monkeypatch.setattr(channel_post, "report_open_post", _report)
    monkeypatch.setattr(park, "bump_owner_my_day", _bump)
    monkeypatch.setattr(scheduler, "_log", _Log())
    seen["filed_count"] = asyncio.run(scheduler.scan_channel_reports())
    return seen


def test_the_org_gate_comes_before_any_read(monkeypatch) -> None:
    """Mutant F3 (no gate) goes red here. An org that
    ``channel_post.org_allowed`` does not open gets no session and no read."""
    seen = _sweep(monkeypatch, allowed={ORG_B},
                  rows={ORG: [_row(org=ORG)], ORG_B: [_row(org=ORG_B, rid="row-b")]})
    assert ("session", ORG) not in seen["events"]
    assert [org for org, _ in seen["reads"]] == [ORG_B]
    assert seen["events"].index(("gate", ORG_B)) < seen["events"].index(("session", ORG_B))
    assert seen["filed"] == [(ORG_B, "row-b")] and seen["filed_count"] == 1


def test_the_sweep_passes_the_grace_and_the_lookback(monkeypatch) -> None:
    seen = _sweep(monkeypatch, allowed={ORG}, rows={})
    assert seen["reads"] == [(ORG, {"grace": 600.0, "lookback": 86400.0,
                                     "limit": scheduler.REPORTS_PER_PASS})]


def test_each_row_gets_its_own_session_and_a_bump_after_it(monkeypatch) -> None:
    seen = _sweep(monkeypatch, allowed={ORG},
                  rows={ORG: [_row(rid="row-1"), _row(rid="row-2")]})
    # One session reads, one session for each row, then one clears (3e).
    assert [e for e in seen["events"] if e[0] == "session"] == [("session", ORG)] * 4
    assert seen["filed"] == [(ORG, "row-1"), (ORG, "row-2")]
    assert seen["bumped"] == [(ORG, OWNER), (ORG, OWNER)]


def test_a_fault_of_one_row_does_not_stop_the_next(monkeypatch) -> None:
    seen = _sweep(monkeypatch, allowed={ORG},
                  rows={ORG: [_row(rid="row-1"), _row(rid="row-2")]}, faults={"row-1"})
    assert seen["filed"] == [(ORG, "row-2")] and seen["filed_count"] == 1
    assert seen["bumped"] == [(ORG, OWNER)]
    [(event, kw)] = seen["warned"]
    assert event == "workflows.channel_report_failed" and kw["post_id"] == "row-1"


def test_a_fault_of_one_org_does_not_stop_the_next_org(monkeypatch) -> None:
    seen = _sweep(monkeypatch, allowed={ORG, ORG_B}, org_fault={ORG},
                  rows={ORG_B: [_row(org=ORG_B, rid="row-b")]})
    assert seen["filed"] == [(ORG_B, "row-b")]
    assert [e for e, _ in seen["warned"]] == ["workflows.channel_reports_org_failed"]


def test_a_row_that_names_another_org_is_never_reported(monkeypatch) -> None:
    seen = _sweep(monkeypatch, allowed={ORG}, rows={ORG: [_row(org=ORG_B, rid="row-b")]})
    assert seen["filed"] == [] and seen["bumped"] == []


def test_the_scheduler_loop_runs_the_sweep_with_its_own_guard() -> None:
    """The tick calls the sweep after ``scan_channel_acts``, inside its own
    try, so a fault of the sweep never stops the loop."""
    tree = ast.parse((_GATEWAY / "routes" / "workflows" / "scheduler.py")
                     .read_text(encoding="utf-8"))
    loop = next(n for n in ast.walk(tree)
                if isinstance(n, ast.AsyncFunctionDef) and n.name == "_scheduler_loop")
    tries = [n for n in ast.walk(loop) if isinstance(n, ast.Try)]
    calls = [[c.func.id for c in ast.walk(t.body[0]) if isinstance(c, ast.Call)
              and isinstance(c.func, ast.Name)] for t in tries]
    assert ["scan_channel_acts"] in calls and ["scan_channel_reports"] in calls
    assert calls.index(["scan_channel_acts"]) < calls.index(["scan_channel_reports"])


# ── The report of one row: the claim, the words, the text ──────────────────


def _report_row(monkeypatch: pytest.MonkeyPatch, row: Any, *, claim: bool = True,
                serialized: dict | None = None, run: Any = "run",
                member: bool = True) -> dict[str, Any]:
    """``channel_post.report_open_post`` on a fake session. *member* is the
    answer of ``park._owner_in_org`` for the reader of the row."""
    seen: dict[str, Any] = {"events": [], "filed": []}

    async def _claim(db: Any, run_id: str, node_id: str) -> bool:
        seen["events"].append(("claim", run_id, node_id))
        return claim

    async def _member(db: Any, who: str, org: str) -> bool:
        seen["events"].append(("member", who, org))
        return member

    async def _channel(db: Any, channel_id: Any) -> Any:
        seen["events"].append(("channel", str(channel_id)))
        return SimpleNamespace(title="Shop floor")

    async def _graph(db: Any, run_row: Any) -> dict:
        seen["events"].append(("graph", str(run_row.id)))
        return serialized if serialized is not None else _serialized()

    async def _file(db: Any, **kw: Any) -> str:
        seen["events"].append(("file", kw["owner"]))
        seen["filed"].append(kw)
        return "task-1"

    from gateway.routes.workflows import runs

    monkeypatch.setattr(posts, "claim_report", _claim)
    monkeypatch.setattr(park, "_owner_in_org", _member)
    monkeypatch.setattr(store, "resolve_channel", _channel)
    monkeypatch.setattr(runs, "_pinned_graph", _graph)
    monkeypatch.setattr(park, "file_owner_report", _file)
    run_row = None if run is None else SimpleNamespace(id=RUN, workflow_id="wf-1", version=1)
    seen["done"] = asyncio.run(channel_post.report_open_post(_Db(first=run_row), row))
    return seen


def test_a_refused_claim_of_the_sweep_files_nothing(monkeypatch) -> None:
    """Mutant F2 (the sweep with no claim) goes red here."""
    seen = _report_row(monkeypatch, _row(), claim=False)
    assert seen["done"] is False and seen["filed"] == []
    assert seen["events"] == [("claim", RUN, "post")]


def test_a_reader_who_left_the_org_gets_no_report_and_the_row_closes(
    monkeypatch,
) -> None:
    """Mutant F7 (the sweep with no member check) goes red here. The claim
    comes first and stays, so the row closes. The member check reads the
    reader of the row in the org of the row. Nothing is filed, and the log
    names the run and never the email."""
    import structlog

    with structlog.testing.capture_logs() as logs:
        seen = _report_row(monkeypatch, _row(org=ORG.upper()), member=False)
    assert seen["done"] is False and seen["filed"] == []
    assert seen["events"] == [("claim", RUN, "post"), ("member", OWNER, ORG)]
    [gone] = [e for e in logs if e["event"] == "workflows.channel_post_report_reader_gone"]
    assert gone["run_id"] == RUN and OWNER not in str(gone)


def test_an_active_reader_is_checked_after_the_claim(monkeypatch) -> None:
    seen = _report_row(monkeypatch, _row())
    assert seen["events"][:2] == [("claim", RUN, "post"), ("member", OWNER, ORG)]
    assert len(seen["filed"]) == 1


@pytest.mark.parametrize(("state", "title", "words"), [
    (posts.SENT, 'Posted to "Shop floor": "', channel_post.REPORT_SENT_TEXT),
    (posts.UNSURE, 'May have posted to "Shop floor": "', channel_post.REPORT_UNSURE_TEXT),
    (posts.SENDING, 'May have posted to "Shop floor": "', channel_post.REPORT_UNSURE_TEXT),
])
def test_the_state_words_with_the_post_text(monkeypatch, state: str, title: str,
                                            words: str) -> None:
    """A ``sent`` row gets the sent words. An ``unsure`` row and a
    ``sending`` row older than the grace get the unsure words."""
    seen = _report_row(monkeypatch, _row(state))
    assert seen["done"] is True
    assert seen["events"][0] == ("claim", RUN, "post")
    [filed] = seen["filed"]
    assert filed["owner"] == OWNER and filed["title"].startswith(title)
    assert filed["description"].startswith(words) and TEXT in filed["description"]


@pytest.mark.parametrize("why", ["digest", "run", "step"])
def test_a_changed_digest_or_a_lost_run_gives_the_report_with_no_text(
    monkeypatch, why: str,
) -> None:
    """The workflow is gone, the step is gone, or the pinned post no longer
    gives the digest of the row. The report names the channel and the run,
    says that the post went, and holds no post text."""
    row = _row(posts.SENT, digest=_digest("Another text.") if why == "digest" else None)
    serialized = {"blocks": []} if why == "step" else None
    seen = _report_row(monkeypatch, row, serialized=serialized,
                       run=None if why == "run" else "run")
    [filed] = seen["filed"]
    assert filed["title"] == f'Posted to "Shop floor" in the run {RUN[:8]}'
    assert filed["description"].startswith(channel_post.REPORT_SENT_TEXT)
    assert f"Run: {RUN}" in filed["description"] and "Channel: Shop floor" in filed["description"]
    assert TEXT not in filed["description"]


def test_a_sending_row_with_no_text_gets_the_unsure_words(monkeypatch) -> None:
    seen = _report_row(monkeypatch, _row(posts.SENDING), run=None)
    [filed] = seen["filed"]
    assert filed["title"].startswith('May have posted to "Shop floor" in the run')
    assert filed["description"].startswith(channel_post.REPORT_UNSURE_TEXT)


def test_the_run_read_names_the_bound_org() -> None:
    flat = " ".join(channel_post._RUN_OF_ROW_SQL.split())
    assert "FROM workflow_runs WHERE id = CAST(:id AS uuid)" in flat
    assert f"AND organization_id = {store._BOUND_ORG}" in flat


# ── The report of the run takes the same claim ─────────────────────────────


def _run_report(monkeypatch: pytest.MonkeyPatch, *, claim: bool) -> dict[str, Any]:
    """``channel_post._report_sent`` on a fake session."""
    seen: dict[str, Any] = {"events": [], "dbs": set(), "bumped": []}

    @contextlib.asynccontextmanager
    async def _session(org: str) -> Any:
        seen["events"].append(("session", org))
        yield SimpleNamespace(name="one")

    async def _claim(db: Any, run_id: str, node_id: str) -> bool:
        seen["events"].append(("claim", run_id, node_id))
        seen["dbs"].add(id(db))
        return claim

    async def _channel(db: Any, _cid: Any) -> Any:
        seen["dbs"].add(id(db))
        return SimpleNamespace(title="Shop floor")

    async def _file(db: Any, **kw: Any) -> str:
        seen["events"].append(("file", kw["owner"]))
        seen["dbs"].add(id(db))
        return "task-1"

    async def _bump(_org: str, owner: str) -> None:
        seen["bumped"].append(owner)

    monkeypatch.setattr(channel_post, "_tenant_session", _session)
    monkeypatch.setattr(posts, "claim_report", _claim)
    monkeypatch.setattr(store, "resolve_channel", _channel)
    monkeypatch.setattr(park, "file_owner_report", _file)
    monkeypatch.setattr(park, "bump_owner_my_day", _bump)
    facts = SimpleNamespace(organization_id=ORG, workflow_id="wf-1", run_id=RUN,
                            node_id="post", reader=OWNER)
    post = channel_post.pinned_post(_serialized(), "post")
    asyncio.run(channel_post._report_sent(facts, post))
    return seen


def test_the_run_takes_the_claim_before_it_files(monkeypatch) -> None:
    """Mutant F1 (the run with no claim) goes red here. The claim and the
    report share ONE session, so a fault rolls back both."""
    seen = _run_report(monkeypatch, claim=True)
    assert seen["events"] == [("session", ORG), ("claim", RUN, "post"), ("file", OWNER)]
    assert len(seen["dbs"]) == 1
    assert seen["bumped"] == [OWNER]


def test_a_refused_claim_of_the_run_files_and_bumps_nothing(monkeypatch) -> None:
    seen = _run_report(monkeypatch, claim=False)
    assert seen["events"] == [("session", ORG), ("claim", RUN, "post")]
    assert seen["bumped"] == []


# ── CH-TEAM-3e: the text of a row older than the lookback (task 6450) ─────


def test_3e_the_clear_takes_the_complement_of_the_lookback() -> None:
    """The clear and the read of the sweep take the same bound, the clear
    with ``<=`` and the read with ``>``, so no row is in both. The clear
    names the bound org beside RLS, and it leaves ``updated_at`` as it is,
    so a cleared row never comes back into the window. Mutants F17 and F18
    go red here."""
    clear = " ".join(posts._CLEAR_STALE_TEXT_SQL.split())
    assert clear.startswith(
        "UPDATE team_channel_posts SET digest_text = NULL WHERE "
        f"organization_id = {posts._BOUND_ORG} AND digest_text IS NOT NULL ")
    assert "AND updated_at <= now() - make_interval(secs => :lookback) RETURNING id" in clear
    assert clear.count("updated_at") == 1, "the clear writes updated_at"
    assert clear.count("UPDATE ") == 1
    read = " ".join(posts._OPEN_REPORTS_SQL.split())
    assert "updated_at > now() - make_interval(secs => :lookback)" in read


def test_3e_clear_stale_texts_passes_the_lookback_and_counts_the_rows() -> None:
    db = _Db(rows=[SimpleNamespace(id="row-1"), SimpleNamespace(id="row-2")])
    assert asyncio.run(posts.clear_stale_texts(db, lookback=86400)) == 2
    [(sql, params)] = db.seen
    assert params == {"lookback": 86400.0}
    assert "SET digest_text = NULL" in sql


def test_3e_the_sweep_clears_each_open_org_after_its_reports(monkeypatch) -> None:
    """Each org that the gate opens gets one clear with the lookback of the
    sweep, after its reports, also when it has no open row. Mutant F19 goes
    red here."""
    seen = _sweep(monkeypatch, allowed={ORG, ORG_B}, rows={ORG: [_row(rid="row-1")]})
    assert seen["cleared"] == [(ORG, {"lookback": scheduler.REPORT_LOOKBACK}),
                               (ORG_B, {"lookback": scheduler.REPORT_LOOKBACK})]
    of_org = [e for e in seen["events"] if e[1] == ORG]
    assert of_org[-1] == ("clear", ORG) and of_org[-2] == ("session", ORG)
    assert seen["filed"] == [(ORG, "row-1")]


def test_3e_an_org_off_the_lists_gets_no_clear(monkeypatch) -> None:
    """The clear is dark too: an org that ``channel_post.org_allowed`` does
    not open gets no session and no clear."""
    seen = _sweep(monkeypatch, allowed={ORG_B}, rows={})
    assert seen["cleared"] == [(ORG_B, {"lookback": scheduler.REPORT_LOOKBACK})]
    assert ("session", ORG) not in seen["events"]


def test_3e_a_fault_of_the_clear_keeps_the_reports_and_the_next_org(monkeypatch) -> None:
    """A fault of the clear logs ``workflows.channel_text_clear_failed``.
    The reports of the org stay filed and counted, and the next org still
    gets its clear. Mutant F20 goes red here."""
    seen = _sweep(monkeypatch, allowed={ORG, ORG_B}, clear_fault={ORG},
                  rows={ORG: [_row(rid="row-1")]})
    assert seen["filed"] == [(ORG, "row-1")] and seen["filed_count"] == 1
    assert seen["bumped"] == [(ORG, OWNER)]
    [(event, kw)] = seen["warned"]
    assert event == "workflows.channel_text_clear_failed" and kw["organization_id"] == ORG
    assert seen["cleared"] == [(ORG_B, {"lookback": scheduler.REPORT_LOOKBACK})]


def test_3e_a_fault_of_the_read_still_clears_the_org(monkeypatch) -> None:
    """A read that raises each pass must not keep old texts with no end
    date. The org logs ``workflows.channel_reports_org_failed``, and its
    clear still runs, in its own session. Mutant F21 goes red here."""
    seen = _sweep(monkeypatch, allowed={ORG}, org_fault={ORG}, rows={})
    assert [e for e, _ in seen["warned"]] == ["workflows.channel_reports_org_failed"]
    assert seen["cleared"] == [(ORG, {"lookback": scheduler.REPORT_LOOKBACK})]
