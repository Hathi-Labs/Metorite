"""Task 5248: the Outlook sync never stores an empty stub row.

The defect. Production held 213 rows in Microsoft mailboxes with no
``received_at``, the subject ``(no subject)``, no sender, no body and no
``internet_message_id``. Each id held ``/`` or ``+``, and a real row of the
same folder held the same id in the URL-safe alphabet. The list sorts
``received_at DESC``, so the stubs came first.

The writer. Every Microsoft row comes from ``OutlookProvider.list_messages``
through ``_parse_graph_message`` and ``persist.upsert_message``. The subject
``(no subject)`` is the default of ``raw.get("subject", "(no subject)")``.
The read selects ``subject``, so Graph sends the key even when it is empty.
So each stub came from a Graph item that held the id and no selected field.
``test_old_parse_made_the_stub_row`` shows that such an item gives exactly
the stub row. Why Graph sent the item is not proved here.

The rule (R7):
* ``outlook.partial_item_reason`` marks an item with an id in the EWS
  alphabet, or with no ``receivedDateTime`` and no ``internetMessageId``.
* ``persist.upsert_message`` inserts no marked item. It updates only the
  state fields that the item carries, on a row that is already stored.
* Migration 634 deletes the old stubs that have a twin, and keeps the rest.

Mutation: drop the ``update_only`` branch in ``upsert_message``, and the R8
tests ``test_a_stub_inserts_no_row`` and the list repro fail.

R8: a private database with the whole tenant ladder, on the server that
``TENANT_LADDER_DATABASE_URL`` names. It is dropped at the end.
"""
from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from email_ingestion.persist import upsert_message
from email_ingestion.providers import outlook
from email_ingestion.providers.outlook import OutlookProvider, partial_item_reason

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "infra" / "postgres" / "634_email_outlook_stub_rows_repair.sql"

_REST_ID = "AAMkAGI2-THIS_is-REST_id="
_EWS_ID = "AAMkAGI2/THIS+is/REST+id="  # translate(_EWS_ID, '/+', '-_') == _REST_ID

#: A real Graph draft, in the shape of the Graph "create message" answer. The
#: draft carries receivedDateTime (its creation time) and internetMessageId.
_GRAPH_DRAFT = {
    "id": "AAMkDraft-1_x=", "subject": "", "receivedDateTime": "2026-12-01T10:00:00Z",
    "internetMessageId": "<draft-1@example.prod.outlook.com>", "isRead": True,
    "from": None, "toRecipients": [], "bodyPreview": "", "isDraft": True,
}


def _provider() -> OutlookProvider:
    return OutlookProvider({"access_token": "x", "refresh_token": "y"})


# ── the rule, DB-free ───────────────────────────────────────────────────────


def test_translate_pair_is_the_production_shape():
    assert _EWS_ID.translate(str.maketrans("/+", "-_")) == _REST_ID


@pytest.mark.parametrize(("raw", "reason"), [
    ({"id": _EWS_ID}, "id_not_rest"),
    ({"id": _EWS_ID, "receivedDateTime": "2026-12-01T10:00:00Z"}, "id_not_rest"),
    ({"id": _REST_ID}, "no_date_no_message_id"),
    ({"id": _REST_ID, "isRead": True}, "no_date_no_message_id"),
    ({"id": _REST_ID, "receivedDateTime": "2026-12-01T10:00:00Z"}, None),
    ({"id": _REST_ID, "internetMessageId": "<a@b>"}, None),
    (_GRAPH_DRAFT, None),
])
def test_partial_item_reason(raw, reason):
    assert partial_item_reason(raw) == reason


def test_a_real_draft_is_not_marked():
    msg = _provider()._parse_graph_message(dict(_GRAPH_DRAFT))
    assert msg.update_only is False
    assert msg.received_at is not None


def test_a_draft_with_a_message_id_and_no_date_is_kept():
    raw = {k: v for k, v in _GRAPH_DRAFT.items() if k != "receivedDateTime"}
    assert _provider()._parse_graph_message(raw).update_only is False


def test_old_parse_made_the_stub_row():
    """A Graph item with only an id parses to the exact stub of production."""
    msg = _provider()._parse_graph_message({"id": _EWS_ID})
    assert (msg.subject, msg.received_at, msg.internet_message_id,
            msg.from_address, msg.body_text, msg.body_html, msg.snippet) == (
        "(no subject)", None, None, None, "", None, "")
    assert msg.update_only is True
    assert msg.known_state == {}


def test_known_state_holds_only_the_sent_fields():
    msg = _provider()._parse_graph_message(
        {"id": _REST_ID, "isRead": True, "flag": {"flagStatus": "notFlagged"}})
    assert msg.update_only is True
    assert msg.known_state == {"is_read": True, "is_flagged": False}


class _Resp:
    def __init__(self, body: dict[str, Any]) -> None:
        self._body = body

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict[str, Any]:
        return self._body


class _Client:
    def __init__(self, body: dict[str, Any]) -> None:
        self.body = body

    async def get(self, *_a: Any, **_k: Any) -> _Resp:
        return _Resp(self.body)


async def _listed(body: dict[str, Any]):
    p = _provider()

    async def _client():
        return _Client(body)

    p._get_client = _client  # type: ignore[method-assign]
    return await p.list_messages(folder="inbox")


async def test_list_logs_a_stub_with_no_mail_values(caplog):
    page = {"value": [{"id": _EWS_ID, "@odata.etag": "W/x"},
                      {"id": _REST_ID, "subject": "Secret plan",
                       "receivedDateTime": "2026-12-01T10:00:00Z",
                       "from": {"emailAddress": {"address": "boss@corp.test"}}}]}
    with caplog.at_level("WARNING", logger=outlook.__name__):
        msgs, _ = await _listed(page)
    assert [m.update_only for m in msgs] == [True, False]
    lines = [r.getMessage() for r in caplog.records
             if "email.outlook_partial_item" in r.getMessage()]
    assert len(lines) == 1
    assert "reason=id_not_rest" in lines[0] and "id_form=standard" in lines[0]
    assert "keys=@odata.etag,id" in lines[0]
    for secret in (_EWS_ID, "Secret", "boss@corp.test"):
        assert secret not in lines[0]


class _NoInsertDb:
    def __init__(self) -> None:
        self.sql: list[str] = []

    async def execute(self, stmt: Any, params: Any = None) -> Any:
        self.sql.append(str(stmt))
        return SimpleNamespace(first=lambda: None)


async def test_a_stub_with_no_state_runs_no_sql():
    db = _NoInsertDb()
    msg = _provider()._parse_graph_message({"id": _EWS_ID})
    assert await upsert_message(db, "acc", msg, reclaim=True) is False
    assert db.sql == []


async def test_a_stub_with_state_never_inserts():
    db = _NoInsertDb()
    msg = _provider()._parse_graph_message({"id": _REST_ID, "isRead": True})
    await upsert_message(db, "acc", msg, reclaim=True)
    assert db.sql and all("INSERT" not in s for s in db.sql)


def test_migration_carries_every_condition_and_the_bind():
    sql = _MIGRATION.read_text(encoding="utf-8")
    for term in ("a.provider = 'microsoft'", "m.received_at IS NULL",
                 "m.subject = '(no subject)'", "m.internet_message_id IS NULL",
                 "translate(m.provider_message_id, '/+', '-_')",
                 "t.folder = m.folder", "set_config('app.tenant_id'",
                 "RAISE NOTICE '634:"):
        assert term in sql, term



#: The links with no foreign key that 634 must respect (verifier P2).
_SOFT_LINKS = (
    ("email_contacts", "source_message_id"),
    ("email_thread_status", "last_message_id"),
    ("email_rule_patterns", "message_id"),
    ("calendar_entries", "mail_message_id"),
    ("email_send_log", "draft_id"),
)


def test_migration_names_every_soft_link():
    sql = _MIGRATION.read_text(encoding="utf-8")
    for tab, col in _SOFT_LINKS:
        assert f"('{tab}', '{col}')" in sql, (tab, col)
    assert "l.origin->>''email_id'' = m.id::text" in sql


def test_migration_does_not_claim_a_replay_on_each_deploy():
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "applies it ONCE" in sql
    assert "runs every\n--   migration again" not in sql


def _msg(**kw):
    return SimpleNamespace(update_only=False, received_at=None, **kw)


def test_a_refused_stub_moves_no_count_and_no_mark():
    from email_ingestion import scheduler

    old = datetime(2026, 1, 1, tzinfo=UTC)
    new = datetime(2026, 6, 1, tzinfo=UTC)
    real = _msg()
    real.received_at = new
    stub = _msg()
    stub.update_only = True
    stub.received_at = old  # an EWS-form id can carry a date
    assert scheduler._storable([real, stub]) == [real]
    assert scheduler._oldest_received([real, stub]) == new
    assert scheduler._oldest_received([stub]) is None


def test_the_sync_paths_count_through_storable():
    """The cycle count, the import count and mark, and the backfill count
    leave a refused stub out."""
    src = (_ROOT / "apps/services/email_ingestion/email_ingestion/scheduler.py"
           ).read_text(encoding="utf-8")
    assert "imported + len(_storable(sync_result.messages))" in src
    assert "count += len(_storable(kept))" in src
    assert 'tally["written"] += len(_storable(kept))' in src
    folders = (_ROOT / "apps/services/gateway/gateway/routes/email/transport/folders.py"
               ).read_text(encoding="utf-8")
    assert ('if (not getattr(msg, "update_only", False)\n'
            '                            and refusal_class(msg) is None):\n'
            '                        synced += 1') in folders


# ── R8: a real database ─────────────────────────────────────────────────────

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (_SNAPSHOT if _SNAPSHOT is not None
        else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()
_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason="TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres "
           "with pgvector. A skip here is not a pass.")


@pytest.fixture(scope="module")
def private_db():
    """A copy of the H3 template: the whole ladder and the four tenancy
    phases, so `organization_id` and FORCE RLS are there as on production.
    The template build calls `owner_parity`, and the copy gets `mark_scratch`.
    The copy is dropped at the end."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    name = f"{admin_url.database}_stub5248_{uuid.uuid4().hex[:8]}"
    _clone_promoted_database(admin_url, name)
    eng = create_engine(admin_url.set(database=name), future=True)
    try:
        yield SimpleNamespace(engine=eng)
    finally:
        eng.dispose()
        maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with maint.connect() as c:
            c.execute(text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        maint.dispose()


def _tenant(db, provider: str = "microsoft") -> SimpleNamespace:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        org = str(conn.execute(text(
            "INSERT INTO organization (slug, display_name) VALUES (:s, :s) "
            "RETURNING id"), {"s": f"stub-{uuid.uuid4().hex[:10]}"}).scalar())
        aid = str(uuid.uuid4())
        conn.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            " credentials_encrypted, organization_id) "
            "VALUES (:id, 'me@stub.test', :p, :e, 'x', :org)"),
            {"id": aid, "org": org, "p": provider,
             "e": f"{uuid.uuid4().hex[:8]}@stub.test"})
    return SimpleNamespace(org=org, account=aid)


def _add_row(db, t, pmid: str, *, folder: str = "inbox", received: bool = True,
             subject: str = "Hello", sender: str = "a@b.test", body: str = "x",
             imid: str | None = "<m@x>", to: str | None = None) -> str:
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                     {"o": t.org})
        return str(conn.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            " folder, from_address, to_addresses, subject, body_text, snippet, "
            " internet_message_id, received_at, organization_id) "
            "VALUES (:a, :p, :f, jsonb_build_object('name', '', 'email', CAST(:s AS text)), "
            " CASE WHEN CAST(:to AS text) IS NULL THEN '[]'::jsonb ELSE "
            " jsonb_build_array(jsonb_build_object('name', '', 'email', CAST(:to AS text))) END, "
            " :subj, :b, :b, :imid, "
            " CASE WHEN CAST(:r AS boolean) THEN now() END, :o) RETURNING id"),
            {"a": t.account, "p": pmid, "f": folder, "s": sender, "subj": subject,
             "b": body, "imid": imid, "r": received, "o": t.org, "to": to}).scalar())


def _stub(db, t, pmid: str, folder: str = "inbox") -> str:
    return _add_row(db, t, pmid, folder=folder, received=False,
                    subject="(no subject)", sender="", body="", imid=None)


def _ids(db, t) -> set[str]:
    from sqlalchemy import text

    with db.engine.connect() as c:
        return {r[0] for r in c.execute(text(
            "SELECT provider_message_id || '@' || folder FROM email_messages "
            "WHERE account_id = :a"), {"a": t.account})}


def _run_migration(db, role: str | None = None) -> None:
    """Run 634 on a raw psycopg connection, as *role* when one is given."""
    raw = db.engine.raw_connection()
    try:
        cur = raw.cursor()
        if role:
            cur.execute(f'SET ROLE "{role}"')
        cur.execute(_MIGRATION.read_text(encoding="utf-8"))
        raw.commit()
        cur.execute("RESET ROLE")
        raw.commit()
    finally:
        raw.close()


def _drop_role(db, role: str) -> None:
    """Drop the role that a test made (task 5457). A role is a row of the
    cluster, not of the private database, so the drop of the database does
    not take it, and the instance keeps it. The grants go first: Postgres
    refuses to drop a role that holds a privilege."""
    from sqlalchemy import text

    with db.engine.begin() as conn:
        conn.execute(text(f'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM "{role}"'))
        conn.execute(text(f'REVOKE SELECT ON pg_catalog.pg_constraint FROM "{role}"'))
        conn.execute(text(f'DROP ROLE IF EXISTS "{role}"'))


def _pid() -> str:
    h = uuid.uuid4().hex[:10]
    return f"AAMk{h}-a_b="


def _ews(pid: str) -> str:
    return pid.translate(str.maketrans("-_", "/+"))


@_DB_GATE
class TestRepairMigration:
    def test_deletes_only_a_twinned_unlinked_stub(self, private_db):
        from sqlalchemy import text

        db = private_db
        t = _tenant(db)
        twin, lone, linked, other_folder = _pid(), _pid(), _pid(), _pid()
        _add_row(db, t, twin)
        _stub(db, t, _ews(twin))                      # deleted
        _stub(db, t, _ews(lone))                      # no twin: stays
        _add_row(db, t, linked)
        linked_stub = _stub(db, t, _ews(linked))      # a link: stays
        _add_row(db, t, other_folder, folder="sent")
        _stub(db, t, _ews(other_folder))              # twin in another folder: stays
        draft = _pid()
        # DIG-7a (task 5258): one To recipient, so the CHECK of migration 678
        # keeps the row. 634 does not read recipients, so the REST id still
        # tests its condition 7.
        _add_row(db, t, draft, folder="drafts", received=False,
                 subject="(no subject)", sender="", body="", imid=None,
                 to="bob@stub.test")  # REST id: stays
        with db.engine.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                         {"o": t.org})
            conn.execute(text(
                "INSERT INTO email_attachments (message_id, filename, mime_type, "
                " size_bytes, provider_attachment_id, organization_id) "
                "VALUES (:m, 'f', 'x/y', 1, 'att', :o)"),
                {"m": linked_stub, "o": t.org})
        g = _tenant(db, provider="gmail")
        gpid = _pid()
        _add_row(db, g, gpid)
        _stub(db, g, _ews(gpid))                      # not Microsoft: stays
        before, gbefore = _ids(db, t), _ids(db, g)

        _run_migration(db)

        assert _ids(db, t) == before - {f"{_ews(twin)}@inbox"}
        assert _ids(db, g) == gbefore
        assert f"{twin}@inbox" in _ids(db, t)

        again = _ids(db, t)
        _run_migration(db)
        assert _ids(db, t) == again

    def test_runs_bound_for_a_role_that_rls_binds(self, private_db):
        """A role with no BYPASSRLS sees rows only through the tenant bind,
        as the owner does on Cloud SQL."""
        from sqlalchemy import text

        db = private_db
        t = _tenant(db)
        twin = _pid()
        _add_row(db, t, twin)
        _stub(db, t, _ews(twin))
        role = f"stub_rls_{uuid.uuid4().hex[:6]}"
        with db.engine.begin() as conn:
            conn.execute(text(f'CREATE ROLE "{role}" NOSUPERUSER NOBYPASSRLS'))
            conn.execute(text(f'GRANT SELECT, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"'))
            conn.execute(text(f'GRANT SELECT ON pg_catalog.pg_constraint TO "{role}"'))
        try:
            # Task 5457. A login that is not a superuser (Cloud SQL's
            # `postgres`) may SET ROLE only to a role it is a member of.
            # The role is committed, so `member_of`, not `member_in_tx`.
            # On CI (a superuser) it grants nothing.
            from tests.unit.r8_roles import member_of

            with member_of(db.engine, role):
                _run_migration(db, role=role)
        finally:
            _drop_role(db, role)
        assert f"{_ews(twin)}@inbox" not in _ids(db, t)
        assert f"{twin}@inbox" in _ids(db, t)


#: Fixed values for the columns with a CHECK, by table. Every other NOT NULL
#: column with no default gets a plain value of its type (`_insert_min`).
_LINK_FIXED: dict[str, dict[str, Any]] = {
    "calendar_entries": {"owner_email": "me@stub.test", "kind": "invite",
                         "source": "email", "title": "Invite",
                         "status": "confirmed", "ical_uid": "uid-5248@x"},
    "email_send_log": {"sent_by": "me@stub.test", "channel": "web"},
    "email_thread_status": {"thread_id": "t-5248", "status": "FYI"},
    "email_rule_patterns": {"pattern_type": "FROM", "value": "a@b.test"},
    "email_contacts": {"email": "a@b.test"},
    "pm_tasks": {"title": "From mail", "created_by": "me@stub.test",
                 "source": "email"},
}

_FILL = {"uuid": "gen_random_uuid()", "text": "'x'", "character varying": "'x'",
         "integer": "1", "bigint": "1", "smallint": "1", "boolean": "false",
         "jsonb": "'{}'::jsonb", "json": "'{}'::json", "date": "current_date",
         "timestamp with time zone": "now()",
         "timestamp without time zone": "now()", "ARRAY": "'{}'"}


#: The columns that a parent row takes from its child, when it has them.
_SCOPE = ("organization_id", "account_id")

#: Fixed values for a parent row with a CHECK (`_insert_min`). A root
#: project must own its statuses (`pm_projects_root_owns_statuses`, 197),
#: and a status has a category from a fixed set (164).
_PARENT_FIXED: dict[str, dict[str, Any]] = {
    "pm_projects": {"owns_statuses": True},
    "pm_task_statuses": {"category": "todo"},
}


def _insert_min(conn, table: str, given: dict[str, Any], *,
                returning: str | None = None, depth: int = 0) -> Any:
    """Insert one row in *table* with *given*, and a plain value for each
    other NOT NULL column with no default. ``triggers_off`` skips the
    triggers of *table*: the test needs only the link.

    A NOT NULL foreign key gets a real parent row, made the same way (task
    5457). ``triggers_off`` skips the foreign key checks only on a superuser.
    Cloud SQL's ``postgres`` is not one, and a random uuid there fails the
    check (``email_rule_patterns.rule_id``, ``pm_tasks.project_id``). The
    parent takes the child's ``organization_id`` and ``account_id``.

    Returns the value of *returning* in the new row, when it is given."""
    from sqlalchemy import text

    if depth > 3:
        raise RuntimeError(f"_insert_min: the foreign keys of {table} go too deep")
    cols = conn.execute(text(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'public' AND table_name = :t "
        "AND is_nullable = 'NO' AND column_default IS NULL "
        "AND is_generated = 'NEVER'"), {"t": table}).fetchall()
    fks = {r[0]: (r[1], r[2]) for r in conn.execute(text(
        "SELECT a.attname, c.confrelid::regclass::text, pa.attname "
        "FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
        "JOIN pg_attribute pa ON pa.attrelid = c.confrelid AND pa.attnum = c.confkey[1] "
        "WHERE c.contype = 'f' AND c.conrelid = CAST(:t AS regclass) "
        "AND cardinality(c.conkey) = 1"), {"t": table})}
    given = dict(given)
    for col, _typ in cols:
        if col in given or col not in fks:
            continue
        parent, pcol = fks[col]
        pnames = {r[0] for r in conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :t"), {"t": parent})}
        seed = dict(_PARENT_FIXED.get(parent, {}))
        seed.update({k: given[k] for k in _SCOPE if k in given and k in pnames})
        given[col] = _insert_min(conn, parent, seed, returning=pcol, depth=depth + 1)
    names, values, params = [], [], {}
    for i, (col, val) in enumerate(given.items()):
        names.append(col)
        values.append(f":g{i}")
        params[f"g{i}"] = val
    for col, typ in cols:
        if col not in given:
            names.append(col)
            values.append(_FILL.get(typ, "'x'"))
    from tests.unit._tenant_ladder import triggers_off

    tail = f" RETURNING {returning}" if returning else ""
    with triggers_off(conn, table):
        row = conn.execute(text(
            f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join(values)}){tail}"),
            params)
        return row.scalar_one() if returning else None


@_DB_GATE
@pytest.mark.parametrize("link", [*_SOFT_LINKS, ("pm_tasks", "origin")])
def test_a_soft_link_keeps_its_stub(private_db, link):
    """Verifier P2: a link with no foreign key keeps the stub. An unlinked
    stub of the same tenant goes, so the file did run."""
    import json

    from sqlalchemy import text

    db = private_db
    t = _tenant(db)
    linked, free = _pid(), _pid()
    _add_row(db, t, linked)
    stub_id = _stub(db, t, _ews(linked))
    _add_row(db, t, free)
    _stub(db, t, _ews(free))
    table, col = link
    given = dict(_LINK_FIXED.get(table, {}))
    if table == "pm_tasks":
        given[col] = json.dumps({"kind": "email", "email_id": stub_id})
    else:
        given[col] = stub_id
    with db.engine.begin() as conn:
        names = {r[0] for r in conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = :t"), {"t": table})}
        if "organization_id" in names:
            given["organization_id"] = t.org
        if "account_id" in names:
            given["account_id"] = t.account
        if table == "calendar_entries":
            given.update(starts_at=datetime(2026, 12, 1, 9, tzinfo=UTC),
                         ends_at=datetime(2026, 12, 1, 10, tzinfo=UTC))
        if table == "pm_tasks":
            given = {k: v for k, v in given.items() if k != col}
            _insert_min(conn, table, given)
            from tests.unit._tenant_ladder import triggers_off

            # The UPDATE skips the triggers of pm_tasks. Its project row is
            # real (``_insert_min``), so the foreign key check passes.
            with triggers_off(conn, table):
                conn.execute(text(
                    "UPDATE pm_tasks SET origin = CAST(:o AS jsonb) "
                    "WHERE organization_id = CAST(:org AS uuid)"),
                    {"o": json.dumps({"kind": "email", "email_id": stub_id}),
                     "org": t.org})
        else:
            _insert_min(conn, table, given)

    _run_migration(db)

    ids = _ids(db, t)
    assert f"{_ews(linked)}@inbox" in ids
    assert f"{_ews(free)}@inbox" not in ids


@_DB_GATE
class TestTheWriterOnARealDatabase:
    async def _upsert(self, db, t, msg) -> bool:
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        aeng = create_async_engine(db.engine.url.set(drivername="postgresql+asyncpg"))
        try:
            async with aeng.connect() as conn, conn.begin():
                await conn.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                                   {"o": t.org})
                return await upsert_message(conn, t.account, msg, reclaim=True)
        finally:
            await aeng.dispose()

    async def test_a_stub_inserts_no_row(self, private_db):
        """The repro of the defect: the list item with only an id."""
        t = _tenant(private_db)
        msg = _provider()._parse_graph_message({"id": _ews(_pid())})
        msg.folder = "inbox"
        assert await self._upsert(private_db, t, msg) is False
        assert _ids(private_db, t) == set()

    async def test_a_stub_updates_the_read_state_of_a_stored_row(self, private_db):
        from sqlalchemy import text

        t = _tenant(private_db)
        pid = _pid()
        _add_row(private_db, t, pid)
        msg = _provider()._parse_graph_message({"id": pid, "isRead": True})
        assert await self._upsert(private_db, t, msg) is True
        with private_db.engine.connect() as c:
            row = c.execute(text(
                "SELECT is_read, subject, received_at FROM email_messages "
                "WHERE account_id = :a"), {"a": t.account}).one()
        assert row.is_read is True
        assert row.subject == "Hello" and row.received_at is not None
        assert await self._upsert(private_db, t, msg) is False

    async def test_a_real_draft_still_inserts(self, private_db):
        t = _tenant(private_db)
        msg = _provider()._parse_graph_message(dict(_GRAPH_DRAFT))
        msg.folder = "drafts"
        assert await self._upsert(private_db, t, msg) is True
        assert _ids(private_db, t) == {f"{_GRAPH_DRAFT['id']}@drafts"}
