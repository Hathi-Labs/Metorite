"""One mail with a NUL byte never fails a download (task 5395, rung 0).

Found on production, 2026-12-06. A Process past emails run failed 3 times for
one mailbox: an older mail held ``\\x00`` in a text field, Postgres refused
it, and the insert error failed the whole download, so no rule ran.

The rules (R7):

* ``persist.strip_nul`` cleans each bound field of a mail at the ONE persist
  seam, for each provider, text and JSON alike.
* ``scheduler._upsert_isolated`` writes each mail in its own savepoint. A
  mail that the database refuses adds to ``skips`` and fails no batch.
* ``cleanup._provider_says_gone`` reads a provider 404 as "already gone".

Mutation M1: make ``strip_nul`` return its argument. The NUL tests fail.
Mutation M2: delete the ``begin()`` savepoint in ``_upsert_isolated``. The
batch test fails, because the aborted transaction refuses the next mail.

R8 (real Postgres, asyncpg)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_nul_byte_r8.py -v -rs
"""
from __future__ import annotations

from types import SimpleNamespace

from email_ingestion import persist, scheduler
from email_ingestion.persist import strip_nul
from gateway.routes.email.automation import cleanup
from sqlalchemy import text

from tests.unit.test_email_upsert_guard import (
    _DB_GATE,
    _Addr,
    _Att,
    _Msg,
    _pmid,
    _tenant_conn,
    private_db,  # noqa: F401 — the fixture
)

_NUL = "\x00"


def _stored(db, pmid: str):
    with db.engine.connect() as c:
        return c.execute(text(
            "SELECT subject, body_text, body_html, snippet, from_address, "
            "       to_addresses, categories "
            "FROM email_messages WHERE account_id = :a "
            "AND provider_message_id = :p"),
            {"a": db.account, "p": pmid}).one()


# ── the helper, DB-free ─────────────────────────────────────────────────────


def test_strip_nul_cleans_strings_lists_and_dicts():
    value = {"a" + _NUL: ["x" + _NUL + "y", ("p" + _NUL,)], "n": 3, "z": None}
    assert strip_nul(value) == {"a": ["xy", ("p",)], "n": 3, "z": None}


def test_strip_nul_returns_a_clean_string_as_it_is():
    clean = "hello"
    assert strip_nul(clean) is clean


def test_the_json_text_of_a_name_holds_no_escaped_nul():
    msg = _Msg(from_address=_Addr("Bad" + _NUL + "Name", "a@x.test"))
    params = persist._message_params("acct", msg)
    assert "\\u0000" not in params["from_addr"]
    assert _NUL not in params["subject"]


# ── the seam, on a real database ────────────────────────────────────────────


@_DB_GATE
class TestTheSeamStripsNul:
    async def test_a_nul_in_every_field_is_stored_without_it(self, private_db):  # noqa: F811
        pmid = _pmid()
        msg = _Msg(
            provider_message_id=pmid,
            subject="sub" + _NUL + "ject",
            body_text="bo" + _NUL + "dy",
            body_html="<p>ht" + _NUL + "ml</p>",
            snippet="sn" + _NUL + "ip",
            from_address=_Addr("Na" + _NUL + "me", "f@x.test"),
            to_addresses=[_Addr("T" + _NUL + "o", "t@x.test")],
            categories=["Cat" + _NUL + "egory"],
            attachments=[_Att()],
        )
        async with _tenant_conn(private_db) as conn:
            assert await persist.upsert_message(
                conn, private_db.account, msg) is True
        row = _stored(private_db, pmid)
        assert row.subject == "subject"
        assert row.body_text == "body"
        assert row.body_html == "<p>html</p>"
        assert row.snippet == "snip"
        assert row.from_address["name"] == "Name"
        assert row.to_addresses[0]["name"] == "To"
        assert row.categories == ["Category"]


@_DB_GATE
class TestOneBadMailNeverFailsTheBatch:
    async def test_good_mails_around_a_nul_mail_are_all_stored(self, private_db):  # noqa: F811
        ids = [_pmid() for _ in range(3)]
        batch = [
            _Msg(provider_message_id=ids[0], subject="first"),
            _Msg(provider_message_id=ids[1], subject="mid" + _NUL + "dle",
                 body_text="b" + _NUL),
            _Msg(provider_message_id=ids[2], subject="last"),
        ]
        skips: list[str] = []
        async with _tenant_conn(private_db) as conn:
            _, _, changed = await scheduler._write_messages(
                conn, private_db.account, batch,
                floor=_epoch(), skips=skips)
        assert changed == 3
        assert skips == []
        assert [_stored(private_db, i).subject for i in ids] == [
            "first", "middle", "last"]

    async def test_a_mail_that_the_database_still_refuses_is_skipped(
        self, private_db, monkeypatch,  # noqa: F811
    ):
        """With the strip off, the NUL reaches Postgres. The savepoint rolls
        back that mail only, and the mails after it are written."""
        ids = [_pmid() for _ in range(3)]
        batch = [
            _Msg(provider_message_id=ids[0], subject="first"),
            _Msg(provider_message_id=ids[1], subject="bad" + _NUL),
            _Msg(provider_message_id=ids[2], subject="last"),
        ]
        monkeypatch.setattr(persist, "strip_nul", lambda v: v)
        skips: list[str] = []
        async with _tenant_conn(private_db) as conn:
            _, _, changed = await scheduler._write_messages(
                conn, private_db.account, batch,
                floor=_epoch(), skips=skips)
        assert changed == 2
        assert skips == [scheduler.WRITE_REFUSED]
        assert _stored(private_db, ids[0]).subject == "first"
        assert _stored(private_db, ids[2]).subject == "last"
        with private_db.engine.connect() as c:
            gone = c.execute(text(
                "SELECT count(*) FROM email_messages WHERE account_id = :a "
                "AND provider_message_id = :p"),
                {"a": private_db.account, "p": ids[1]}).scalar()
        assert gone == 0


def _epoch():
    from datetime import UTC, datetime
    return datetime(2000, 1, 1, tzinfo=UTC)


# ── the result and the 404, DB-free ─────────────────────────────────────────


def test_the_cycle_result_counts_the_skipped_mails():
    catch_up = scheduler._CatchUp(False, None, False)
    done = scheduler._cycle_result(5, None, None, catch_up, skipped=2)
    assert done["mails_skipped"] == 2
    assert "error" not in done
    assert "mails_skipped" not in scheduler._cycle_result(5, None, None, catch_up)


def test_download_failure_ignores_the_skipped_count():
    assert scheduler.download_failure(
        {"synced": 5, "mails_skipped": 2}) is None


def test_a_provider_404_is_gone_and_other_errors_are_not():
    def exc(code):
        return SimpleNamespace(response=SimpleNamespace(status_code=code))
    assert cleanup._provider_says_gone(exc(404)) is True
    assert cleanup._provider_says_gone(exc(500)) is False
    assert cleanup._provider_says_gone(RuntimeError("404 text only")) is False


def test_a_refused_row_class_is_not_a_connection_fault():
    class _Orig(Exception):
        sqlstate = "22021"
    err = scheduler.DBAPIError("stmt", {}, _Orig())
    assert scheduler._is_row_error(err) is True
    _Orig.sqlstate = "08006"
    assert scheduler._is_row_error(scheduler.DBAPIError("s", {}, _Orig())) is False


async def test_the_body_backfill_binds_no_nul():
    """The second body writer (review of task 5395, P1): ``write_bodies``."""
    from email_ingestion import body_backfill

    bound: list[dict] = []

    class _Db:
        async def execute(self, stmt, params=None):
            bound.append(params)

    fetched = [body_backfill.FetchedBody(
        id="1", body_text="a" + _NUL, body_html="<p>" + _NUL + "</p>",
        snippet="s" + _NUL, has_attachments=None)]
    await body_backfill.write_bodies(_Db(), "acct", fetched)
    assert bound[0]["bt"] == "a"
    assert bound[0]["bh"] == "<p></p>"
    assert bound[0]["sn"] == "s"
