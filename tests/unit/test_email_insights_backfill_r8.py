"""Task 5644 PR (b) — ``scripts/backfill_email_insights.py``.

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.6 and §13.9.2,
D-EM-76 and ``work_plan.md`` D261.

R7 fences named here:

* ``email-insights-backfill-estimate`` (R8): ``--estimate`` counts the rows,
  the skips and the candidates of a mailbox, history included, through the
  ONE skip text of the job. It calls no model and prints no mail text.
* ``email-insights-backfill-cap`` (R8): ``--max-calls`` holds over the whole
  run, across mailboxes and batches.
* ``email-insights-backfill-gate``: a run with the flag off refuses with
  exit 2 and calls nothing. A run with no ``--max-calls`` refuses too.
* ``email-insights-backfill-text-wait`` (R8, WS-MIQ MIQ-9h): the mail with no
  text yet is reported, the script ends, and its last line says to run again.
* ``email-insights-backfill-history`` (R8): the run reads history mail that
  the throttle of the hook leaves out.

**R8.** The real SQL against the phase-4-promoted two-org catalog, as the role
``acb_app_h3rls``. The model and the screen are the fakes of
``test_email_insights_job.py``.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_insights_backfill_r8.py -v -rs
"""
from __future__ import annotations

import importlib.util
import sys
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from email_ingestion import llm_cap
from gateway.routes.email import core as email_core
from sqlalchemy import text

from tests.unit.test_email_insights_job import (  # noqa: F401
    _DB_GATE,
    _INVOICE,
    Model,
    _as_app,
    _box,
    _choose,
    _facts,
    _message,
    _purge,
    _row,
    app_engine,
    promoted,
    ready,
)

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backfill_email_insights.py"


def _load():
    spec = importlib.util.spec_from_file_location("backfill_email_insights", _SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["backfill_email_insights"] = mod
    spec.loader.exec_module(mod)
    return mod


bf = _load()


def _only(*aids: str):
    """The mailboxes of the test, and none of another test."""
    async def _ids(_org: str) -> list[str]:
        return list(aids)
    return _ids


class TestTheGate:
    """``email-insights-backfill-gate``."""

    def test_a_run_needs_max_calls(self, capsys):
        assert bf.main(["--org", str(uuid.uuid4())]) == 2
        assert "--max-calls" in capsys.readouterr().out

    def test_a_run_with_the_flag_off_refuses(self, monkeypatch, capsys):
        monkeypatch.setattr(get_settings(), "email_insights", False, raising=False)

        async def _never(*_a, **_k):
            raise AssertionError("the run started")
        monkeypatch.setattr(bf, "_run", _never)
        assert bf.main(["--org", str(uuid.uuid4()), "--max-calls", "5"]) == 2
        assert "Refused" in capsys.readouterr().out

    def test_the_cost_follows_the_cost_model(self):
        got = bf._cost(1000, 400)
        assert got["screen_calls"] == 1000
        assert got["extraction_calls"] == round(1000 * bf.PASS_RATE + 400 * bf.PASS_RATE)
        # The body of a mail with a late file is not read again (MIQ-9i).
        assert bf._cost(1000, 400, 400)["extraction_calls"] == round(1000 * bf.PASS_RATE)


@_DB_GATE
class TestTheEstimate:
    """``email-insights-backfill-estimate``."""

    async def test_it_counts_and_prints_no_mail_text(
        self, promoted, app_engine, monkeypatch, capsys,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        box = _box(p, p.org_a, tag, history=True)
        model = Model(monkeypatch)
        _message(p.admin_engine, org=p.org_a, aid=box.aid)
        _message(p.admin_engine, org=p.org_a, aid=box.aid, age=timedelta(days=200))
        _message(p.admin_engine, org=p.org_a, aid=box.aid, folder="sent")
        try:
            async with _as_app(p, p.org_a):
                total = await bf._estimate([p.org_a])
            out = capsys.readouterr().out
            assert model.screens == [] and model.calls == []
            # The promoted org may hold rows of other tests, so count >=.
            assert total["rows"] >= 3 and total["skipped"] >= 1
            assert total["candidates"] >= 2
            assert "INV-204" not in out and "Your invoice" not in out
            assert "billing@acme.test" not in out
        finally:
            _purge(p.admin_engine, tag)


@_DB_GATE
class TestTheMailWithNoText:
    """``email-insights-backfill-text-wait`` (WS-MIQ MIQ-9h, task 6692)."""

    async def test_it_is_reported_and_the_script_ends(
        self, promoted, app_engine, ready, monkeypatch, capsys,  # noqa: F811
    ):
        import asyncio

        p, tag = promoted, uuid.uuid4().hex[:8]
        model = Model(monkeypatch)
        box, off = _box(p, p.org_b, tag), _box(p, p.org_b, tag)
        _choose(p.admin_engine, org=p.org_b, aid=off.aid, on=False)
        for aid in (box.aid, off.aid):
            _message(p.admin_engine, org=p.org_b, aid=aid, body="", age=timedelta(days=9))
        # Mail whose text did not come in 14 days has its own number.
        old = [_message(p.admin_engine, org=p.org_b, aid=a, body="", age=timedelta(days=30))
               for a in (box.aid, box.aid, off.aid)]
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET synced_at = now() - interval '15 days' "
                           "WHERE id = ANY(CAST(:ids AS uuid[]))"), {"ids": old})
        # A skipped mail with no text never gets a read, so it does not wait.
        _message(p.admin_engine, org=p.org_b, aid=box.aid, body="", folder="sent")
        ready_mail = _message(p.admin_engine, org=p.org_b, aid=box.aid, age=timedelta(days=9))
        monkeypatch.setattr(bf, "_account_ids", _only(box.aid, off.aid))
        monkeypatch.setattr(bf, "_ready", lambda _org: True)
        again = ("mail(s) wait for their text, and nothing read them. "
                 "Run this script again when the sync has fetched the text.")
        lost = ("mail(s) have no text and no file to read after 14 days, "
                "so Insights could not read them.")

        try:
            async with _as_app(p, p.org_b):
                got = await bf._estimate([p.org_b])
                assert (got["rows"], got["waiting_text"], got["no_text"], got["candidates"],
                        got["skipped"]) == (7, 2, 3, 1, 1)
                # The part of the mailbox with Insights off, which no run reads.
                assert {k: v for k, v in got.items() if k.startswith("off_")} == {
                    "off_mailboxes": 1, "off_waiting_text": 1, "off_no_text": 1,
                    "off_candidates": 0}
                assert model.screens == []
                capsys.readouterr()
                async with asyncio.timeout(60):
                    total = await bf._run([p.org_b], batch=10, pause_s=0, max_calls=50)
            assert total["read"] == total["facts"] == 1
            assert (total["waiting_text"], total["no_text"]) == (1, 2)
            assert [str(f["message_id"]) for f in _facts(p.admin_engine, box.aid)] == [ready_mail]
        finally:
            _purge(p.admin_engine, tag)
        for args in (["--estimate"], ["--max-calls", "5"]):
            for waiting in (0, 3):
                async def _total(*_a, n=waiting):
                    return {"rows": 9, "waiting_text": n, "no_text": n}
                monkeypatch.setattr(bf, "_estimate", _total)
                monkeypatch.setattr(bf, "_run", _total)
                capsys.readouterr()
                assert await asyncio.to_thread(bf.main, ["--org", p.org_b, *args]) == 0
                lines = capsys.readouterr().out.splitlines()
                assert lines[0] == f"total: rows=9 waiting_text={waiting} no_text={waiting}"
                assert lines[1:] == ([f"3 {lost}", f"3 {again}"] if waiting else [])

    async def test_the_estimate_counts_the_late_files(
        self, promoted, app_engine, ready, monkeypatch,  # noqa: F811
    ):
        """MIQ-9i: a mail that the job read, whose file came after that. The
        estimate counts it, and the run reads it and ends."""
        from tests.unit.test_email_insights_job import TestTheFiles, att_mod

        p, tag = promoted, uuid.uuid4().hex[:8]
        model = Model(monkeypatch)
        box = _box(p, p.org_b, tag)
        mid = _message(p.admin_engine, org=p.org_b, aid=box.aid, body="See attached.",
                       age=timedelta(days=9))
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET insights_at = now() - interval '1 day' "
                           "WHERE id = CAST(:m AS uuid)"), {"m": mid})
        fid = TestTheFiles()._file(p.admin_engine, org=p.org_b, mid=mid)

        async def _bytes(db, row, **_kw):
            return SimpleNamespace(row=row, content=_INVOICE.encode(), stopped=None)
        monkeypatch.setattr(att_mod, "_bytes_of_row", _bytes)
        monkeypatch.setattr(bf, "_account_ids", _only(box.aid))
        try:
            async with _as_app(p, p.org_b):
                got = await bf._estimate([p.org_b])
                assert (got["rows"], got["candidates"], got["files"], got["late"],
                        got["screen_calls"]) == (1, 1, 1, 1, 1)
                assert model.screens == []
                total = await bf._run([p.org_b], batch=10, pause_s=0, max_calls=2)
                assert (await bf._estimate([p.org_b]))["rows"] == 0
            assert (total["read"], total["calls"], total["facts"]) == (1, 2, 1)
            [fact] = _facts(p.admin_engine, box.aid)
            assert str(fact["attachment_id"]) == fid
        finally:
            _purge(p.admin_engine, tag)

    async def test_an_estimate_asks_for_no_run_that_reads_nothing(
        self, promoted, app_engine, ready, monkeypatch, capsys,  # noqa: F811
    ):
        """Each mailbox has Insights off. The estimate counts the mail, for the
        choice of the owner, and it never says to run the script again."""
        import asyncio

        p, tag = promoted, uuid.uuid4().hex[:8]
        off = _box(p, p.org_b, tag)
        _choose(p.admin_engine, org=p.org_b, aid=off.aid, on=False)
        _message(p.admin_engine, org=p.org_b, aid=off.aid, body="", age=timedelta(days=9))
        _message(p.admin_engine, org=p.org_b, aid=off.aid, age=timedelta(days=9))
        monkeypatch.setattr(bf, "_account_ids", _only(off.aid))
        try:
            async with _as_app(p, p.org_b):
                got = await bf._estimate([p.org_b])
        finally:
            _purge(p.admin_engine, tag)
        assert (got["waiting_text"], got["candidates"]) == (1, 1)

        async def _total(*_a):
            return got
        monkeypatch.setattr(bf, "_estimate", _total)
        capsys.readouterr()
        assert await asyncio.to_thread(bf.main, ["--org", p.org_b, "--estimate"]) == 0
        lines = capsys.readouterr().out.splitlines()
        assert lines[1:] == ["Of these, 1 mailbox(es) have Insights off, with 1 "
                             "candidate(s). No run reads them."]

    async def test_a_run_at_its_cap_counts_no_mailbox_that_is_off(
        self, promoted, app_engine, ready, monkeypatch,  # noqa: F811
    ):
        """The first mailbox uses the calls, so the run opens no other. The
        mailbox with Insights off adds nothing, because no later run reads it."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        Model(monkeypatch)
        first, on, off = (_box(p, p.org_b, tag) for _ in range(3))
        _choose(p.admin_engine, org=p.org_b, aid=off.aid, on=False)
        _message(p.admin_engine, org=p.org_b, aid=first.aid, age=timedelta(days=9))
        for box in (on, off):
            _message(p.admin_engine, org=p.org_b, aid=box.aid, body="", age=timedelta(days=9))
        monkeypatch.setattr(bf, "_account_ids", _only(first.aid, on.aid, off.aid))
        opened: list[str] = []
        real = bf._run_mailbox

        async def _spy(acct, **kw):
            opened.append(acct)
            return await real(acct, **kw)
        monkeypatch.setattr(bf, "_run_mailbox", _spy)
        try:
            async with _as_app(p, p.org_b):
                total = await bf._run([p.org_b], batch=10, pause_s=0, max_calls=2)
        finally:
            _purge(p.admin_engine, tag)
        assert (opened, total["calls"], total["waiting_text"]) == ([first.aid], 2, 1)


@_DB_GATE
class TestTheRun:
    """``email-insights-backfill-cap`` and ``-history``."""

    async def test_the_cap_holds_over_mailboxes_and_history_is_read(
        self, promoted, app_engine, ready, monkeypatch,  # noqa: F811
    ):
        p, tag = promoted, uuid.uuid4().hex[:8]
        # Over half of the daily calls: the hook would read no backlog.
        async def _busy(_aid):
            return 60
        monkeypatch.setattr(llm_cap, "calls_today", _busy)
        model = Model(monkeypatch)
        one = _box(p, p.org_b, tag, history=True)
        two = _box(p, p.org_b, tag, history=True)
        old = _message(p.admin_engine, org=p.org_b, aid=one.aid, age=timedelta(days=200))
        for _ in range(3):
            _message(p.admin_engine, org=p.org_b, aid=two.aid, age=timedelta(days=100))
        try:
            async with _as_app(p, p.org_b):
                total = await bf._run([p.org_b], batch=10, pause_s=0, max_calls=6)
            assert total["calls"] <= 6
            assert len(model.screens) + len(model.calls) == total["calls"]
            # The history mail of the first mailbox gave its fact.
            assert [str(f["message_id"]) for f in _facts(p.admin_engine, one.aid)] == [old]
            assert _row(p.admin_engine, old).insights_at is not None
            assert total["capped"] >= 1
        finally:
            _purge(p.admin_engine, tag)

    async def test_a_busy_row_is_read_once_in_a_run(
        self, promoted, app_engine, ready, monkeypatch,  # noqa: F811
    ):
        """Review of d15ff221b9: a row that a batch found busy is not read
        again 1 s later in the same run, so it costs no second screen call."""
        p, tag = promoted, uuid.uuid4().hex[:8]
        model = Model(monkeypatch)

        from acb_auth.console_resolve import ConsoleRouterUnavailable

        async def _down(model_name, messages, *, max_tokens, feature=None, **_kw):
            model.calls.append(messages)
            # The shape of a 5xx on the Router path in production. A bare
            # RuntimeError is a permanent error now, and it adds a try.
            raise ConsoleRouterUnavailable("HTTP 502")
        monkeypatch.setattr(email_core, "_llm_json", _down)
        box = _box(p, p.org_b, tag)
        mid = _message(p.admin_engine, org=p.org_b, aid=box.aid, age=timedelta(days=5))
        try:
            async with _as_app(p, p.org_b):
                total = await bf._run([p.org_b], batch=10, pause_s=0, max_calls=50)
            assert [s["message_id"] for s in model.screens].count(mid) == 1
            assert total["busy"] >= 1
            row = _row(p.admin_engine, mid)
            assert (row.insights_at, row.insights_tries) == (None, 0)
        finally:
            _purge(p.admin_engine, tag)
