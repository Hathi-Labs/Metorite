"""One shape for each record: the kind of the actor and the target — OPC-ID-3,
task 6971.

Spec: ``operator_signin_and_record.md`` §4.1 and §7.1 done-whens 15 to 21.

⚠️ **R8.** The purge rule turns on how SQL compares a NULL, and the record of a
refusal turns on a transaction that rolls back. A fake agrees with the broken
version of both. The fences that read the source are in
``test_operator_record_source.py``, so this file is no scanner (CIV-3d).

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_operator_record.py -v -rs
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest

pytest.importorskip("fastapi")
from customer_console.audit import Actor, without_addresses, write_audit
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    ladder,
    mint_deployment_key,
)
from tests.unit._linear_time import assert_linear

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

needs_db = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_MIGRATION = "control_audit_target.sql"
SHARED = "test-operator-token"
KEY = {"Authorization": f"Bearer {SHARED}"}


def _new_database():
    """A database of its own. Returns its name, its URL and the admin engine."""
    name = f"cc_record_{uuid.uuid4().hex[:12]}"
    admin = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    return name, _URL.rsplit("/", 1)[0] + "/" + name, admin


def _drop_database(admin, name: str) -> None:
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture(scope="module")
def _scratch_db():
    from customer_console.db import get_engine

    name, scratch, admin = _new_database()
    eng = create_engine(scratch, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()

    os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = scratch
    get_engine.cache_clear()
    try:
        yield scratch
    finally:
        get_engine().dispose()
        os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = _URL
        get_engine.cache_clear()
        _drop_database(admin, name)


@pytest.fixture
def eng(_scratch_db):
    e = create_engine(_scratch_db, future=True)
    with e.begin() as conn:
        conn.execute(text("DELETE FROM control_audit"))
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch, _scratch_db):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    from customer_console.main import app

    return TestClient(app)


def _rows(eng, where: str = "TRUE", **params) -> list[dict]:
    with eng.begin() as conn:
        return [
            dict(r._mapping)
            for r in conn.execute(
                text("SELECT id, organization_id, actor, actor_kind, action, target_kind, "
                     f"target_id, detail FROM control_audit WHERE {where} "
                     "ORDER BY created_at, id"),
                params,
            )
        ]


def _org(eng, status: str = "active") -> tuple[str, str]:
    slug = f"acme-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        org_id = conn.execute(
            text("INSERT INTO organization (slug, name, status) "
                 "VALUES (:s, 'Acme', :st) RETURNING id"),
            {"s": slug, "st": status},
        ).scalar_one()
    return slug, str(org_id)


def _person(eng, role: str) -> tuple[str, dict[str, str]]:
    """A named operator, and the header of a live session."""
    from customer_console import operator_sessions, store

    email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with eng.begin() as conn:
        op = conn.execute(
            text("INSERT INTO operator (email, role, status) "
                 "VALUES (:e, :r, 'active') RETURNING id"),
            {"e": email, "r": role},
        ).scalar_one()
        store.operator_session_insert(
            conn, operator_id=str(op), prefix=issued.prefix,
            key_hash=issued.key_hash, expires_at=now + timedelta(hours=12),
        )
    return email, {"Authorization": f"Bearer {issued.token}"}


def _seed(eng, org_id: str | None, actor: str, kind: str | None, *, action: str = "seed",
          target_kind: str | None = None, target_id: str | None = None,
          detail: dict | None = None) -> str:
    """One row by raw SQL, as the code of any release could have left it."""
    with eng.begin() as conn:
        return str(conn.execute(
            text("INSERT INTO control_audit (organization_id, actor, actor_kind, action, "
                 "target_kind, target_id, detail) "
                 "VALUES (:o, :a, :k, :act, :tk, :ti, CAST(:d AS jsonb)) RETURNING id"),
            {"o": org_id, "a": actor, "k": kind, "act": action, "tk": target_kind,
             "ti": target_id, "d": json.dumps(detail or {})},
        ).scalar_one())


# ── Done-when 15: three columns and one index, and the old code runs ───────


@needs_db
def test_the_migration_applies_over_old_rows_and_the_old_insert_still_works():
    name, scratch, admin = _new_database()
    eng = create_engine(scratch, future=True)
    old_insert = text(
        "INSERT INTO control_audit (organization_id, actor, action, detail) "
        "VALUES (NULL, 'someone', :a, CAST('{}' AS jsonb))"
    )
    files = ladder()
    [mine] = [p for p in files if p.endswith(_MIGRATION)]
    try:
        with eng.begin() as conn:
            for path in files[: files.index(mine)]:
                conn.exec_driver_sql(pathlib.Path(path).read_text(encoding="utf-8"))
            conn.execute(old_insert, {"a": "before"})
        for _ in range(2):  # the applier has no ledger, so each deploy replays it
            with eng.begin() as conn:
                conn.exec_driver_sql(pathlib.Path(mine).read_text(encoding="utf-8"))
        with eng.begin() as conn:
            conn.execute(old_insert, {"a": "after"})
            rows = conn.execute(text(
                "SELECT action, actor_kind, target_kind, target_id FROM control_audit"
            )).all()
            columns = conn.execute(text(
                "SELECT column_name, is_nullable, column_default "
                "FROM information_schema.columns WHERE table_name = 'control_audit' "
                "AND column_name IN ('actor_kind', 'target_kind', 'target_id')"
            )).all()
            index = conn.execute(text(
                "SELECT indexdef FROM pg_indexes WHERE indexname = 'control_audit_target_idx'"
            )).scalar_one()
    finally:
        eng.dispose()
        _drop_database(admin, name)

    assert sorted(tuple(r) for r in rows) == [
        ("after", None, None, None), ("before", None, None, None),
    ]
    assert sorted(tuple(c) for c in columns) == [
        ("actor_kind", "YES", None), ("target_id", "YES", None), ("target_kind", "YES", None),
    ]
    assert "(target_kind, target_id, created_at DESC)" in index


# ── Done-when 16: an operator act names its target ─────────────────────────


class _NoWrite:
    def execute(self, *_a, **_k):
        raise AssertionError("the writer reached the database")


@pytest.mark.parametrize("kind", ["staff", "breakglass"])
@pytest.mark.parametrize("target_kind", [None, ""])
def test_an_operator_act_with_no_target_is_refused(kind, target_kind):
    with pytest.raises(ValueError, match="target_kind"):
        write_audit(_NoWrite(), None, "x", {}, actor=Actor("a", kind), target_kind=target_kind)


@needs_db
@pytest.mark.parametrize("kind", ["member", "deployment", "system"])
def test_another_kind_may_omit_the_target(eng, kind):
    with eng.begin() as conn:
        write_audit(conn, None, "x", {}, actor=Actor("a", kind))
    [row] = _rows(eng)
    assert (row["actor_kind"], row["target_kind"], row["target_id"]) == (kind, None, None)


@needs_db
def test_a_very_long_target_still_writes(eng):
    """A btree refuses an entry over about 2,700 bytes. Random text, because
    Postgres compresses a repeated character below the limit."""
    long = "".join(chr(0x4E00 + b) for b in os.urandom(4000))
    with eng.begin() as conn:
        write_audit(conn, None, "x", {}, actor=Actor("a", "staff"),
                    target_kind="model", target_id=long)
    [row] = _rows(eng)
    assert row["target_id"] == long[:512]


# ── Done-when 17: only the credential makes the kind ───────────────────────


@needs_db
def test_a_caller_cannot_send_a_kind(client, eng):
    slug, _ = _org(eng)
    forged = {**KEY, "actor_kind": "staff", "X-Actor-Kind": "staff"}
    body = {"org_slug": slug, "credits": "1", "reason": "manual"}
    plain = client.post("/credits/grant", headers=forged, json=body)
    assert plain.status_code == 200, plain.text
    sent = client.post("/credits/grant", headers=forged, json={**body, "actor_kind": "staff"})
    grants = _rows(eng, "action = 'credits.grant'")
    assert len(grants) == 1 + (sent.status_code == 200)
    assert {(r["actor"], r["actor_kind"]) for r in _rows(eng)} == {("breakglass", "breakglass")}


@needs_db
def test_a_session_is_staff_and_its_record_names_the_target(client, eng):
    slug, org_id = _org(eng)
    email, session = _person(eng, "admin")
    r = client.post("/orgs/lifecycle", headers=session,
                    json={"org_slug": slug, "target": "suspended", "reason": "test"})
    assert r.status_code == 200, r.text
    [row] = _rows(eng, "action = 'org.lifecycle'")
    assert (row["actor"], row["actor_kind"]) == (email, "staff")
    assert (row["target_kind"], row["target_id"]) == ("org", org_id)


@needs_db
def test_a_member_with_the_address_of_a_staff_person_stays_a_member(client, eng):
    """The box vouches for the member. No staff session proved this act."""
    from customer_console.auth import MEMBER_ADMIN_CAPABILITY

    staff_email, _ = _person(eng, "admin")
    slug = f"twin-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        box = ensure_deployment(conn, label="record-suite-box")
        key = mint_deployment_key(conn, deployment_id=box,
                                  capabilities=[MEMBER_ADMIN_CAPABILITY])
    made = client.post("/orgs/provision", headers=KEY, json={
        "slug": slug, "name": "Twin", "owner_email": staff_email, "core_seats": 1,
        "deployment_label": "record-suite-box"})
    assert made.status_code == 200, made.text
    r = client.post("/registry/orgs/rename", headers={"Authorization": f"Bearer {key}"},
                    json={"actor_email": staff_email, "name": "New"})
    assert r.status_code == 200, r.text
    [row] = _rows(eng, "action = 'org.rename'")
    assert (row["actor"], row["actor_kind"]) == (staff_email, "member")


# ── Done-whens 18 and 19: what a purge keeps, and what it takes ────────────


def _purge(client, headers, slug: str) -> dict:
    r = client.post("/orgs/purge", headers=headers, json={"org_slug": slug, "confirm": slug})
    assert r.status_code == 200, r.text
    return r.json()


@needs_db
def test_a_purge_keeps_our_staff_and_removes_each_other_actor(client, eng):
    slug, org_id = _org(eng, status="deleted")
    _, other_org = _org(eng)
    email, session = _person(eng, "admin")
    ids = {
        "staff": _seed(eng, org_id, email, "staff"),
        "member": _seed(eng, org_id, "m@example.com", "member"),
        "twin": _seed(eng, org_id, email, "member"),
        "nameless member": _seed(eng, org_id, "Priya", "member"),
        "old": _seed(eng, org_id, "old@example.com", None),
        "old word": _seed(eng, org_id, "operator", None),
        "breakglass": _seed(eng, org_id, "breakglass", "breakglass"),
        "system": _seed(eng, org_id, "system", "system"),
        "other org": _seed(eng, other_org, "m@example.com", "member"),
    }
    receipt = _purge(client, session, slug)

    actor = {r["id"]: r["actor"] for r in _rows(eng)}
    after = {name: actor[uuid.UUID(i)] for name, i in ids.items()}
    assert after == {
        "staff": email,
        "member": "[purged]",
        "twin": "[purged]",
        "nameless member": "[purged]",
        "old": "[purged]",
        "old word": "operator",
        "breakglass": "breakglass",
        "system": "system",
        "other org": "m@example.com",
    }
    assert receipt["scrubbed"]["control_audit.actor"] == 4
    [own] = _rows(eng, "action = 'org.purge'")
    assert (own["actor"], own["actor_kind"]) == (email, "staff")


@needs_db
def test_a_purge_leaves_no_member_address(client, eng):
    slug, org_id = _org(eng, status="deleted")
    email, session = _person(eng, "admin")
    who = "leak-me@example.com"
    deep = {
        "email": who, "plan": "core", "note": f"asked by {who}", "count": 2, "gone": None,
        "people": [who, "keep", {"by": who, "role": "owner"}],
        "seats": {who: "core", "n": 1},
    }
    seat = _seed(eng, org_id, email, "staff", target_kind="member", target_id=who,
                 detail={"email": who, "plan": "core"})
    cut = _seed(eng, org_id, email, "staff", target_kind="member", target_id="x" * 512)
    nested = _seed(eng, org_id, email, "staff", target_kind="org", target_id=org_id,
                   detail={"old": deep, "new": [deep], "reason": "kept"})
    bare = _seed(eng, org_id, email, "staff", target_kind="org", target_id=org_id,
                 detail={"old": who, "new": "active"})
    heir = _seed(eng, org_id, email, "staff",
                 detail={"owner_transferred_to": who, "released": 1})
    _purge(client, session, slug)

    rows = {str(r["id"]): r for r in _rows(eng, "organization_id = :o", o=org_id)}
    assert who not in json.dumps([
        [r["actor"], r["target_id"], r["detail"]] for r in rows.values()])
    assert rows[seat]["target_id"] is None and rows[seat]["detail"] == {"plan": "core"}
    assert rows[cut]["target_id"] is None
    assert rows[nested]["target_id"] == org_id
    clean = {"plan": "core", "note": "asked by [address]", "count": 2, "gone": None,
             "people": ["[address]", "keep", {"by": "[address]", "role": "owner"}],
             "seats": {"n": 1}}
    assert rows[nested]["detail"] == {"old": clean, "new": [clean], "reason": "kept"}
    assert rows[bare]["detail"] == {"old": "[address]", "new": "active"}
    assert rows[heir]["detail"] == {"released": 1}
    assert all(r["actor"] == email for r in rows.values())


@needs_db
def test_a_purge_keeps_a_model_name_and_cleans_the_typed_words(client, eng):
    slug, org_id = _org(eng, status="deleted")
    _, other_org = _org(eng)
    email, session = _person(eng, "admin")
    who = "leak-me@example.com"
    model = {"old": "vertex/claude@2024", "new": {"vertex/claude@2024": 1, "app": "hello"}}
    typed = {"reason": f"Refund for {who}, as agreed.", "note": who, "why": f"<{who}> asked",
             "from": "active"}
    kept = _seed(eng, org_id, email, "staff", target_kind="org", target_id=org_id, detail=model)
    cleaned = _seed(eng, org_id, email, "staff", target_kind="org", target_id=org_id,
                    detail=typed)
    other = _seed(eng, other_org, email, "staff", target_kind="org", target_id=other_org,
                  detail=typed)
    receipt = _purge(client, session, slug)

    detail = {str(r["id"]): r["detail"] for r in _rows(eng)}
    assert detail[kept] == model
    assert detail[cleaned] == {"reason": "Refund for [address], as agreed.",
                               "note": "[address]", "why": "<[address]> asked",
                               "from": "active"}
    assert detail[other] == typed
    assert receipt["scrubbed"]["control_audit.detail"] == 1


#: Each form that the plain string `member_email` accepts and that has no
#: ordinary domain. The purge of `main` dropped them all.
ODD_ADDRESSES = [
    "priya@corp", "a@localhost", "a@10.0.0.1", "a@[10.0.0.1]", "a'@example.com",
    "a{b}@example.com", "priya\uFF20example\uFF0Ecom", "priya@example\uFF0Ecom", "priya\uFF20corp",
]


@needs_db
@pytest.mark.parametrize("who", ODD_ADDRESSES)
def test_a_purge_removes_an_address_of_each_shape(client, eng, who):
    slug, org_id = _org(eng, status="deleted")
    email, session = _person(eng, "admin")
    row_id = _seed(eng, org_id, email, "staff", target_kind="org", target_id=org_id, detail={
        "old": who, "new": {"by": [who], who: 1}, "reason": f"Refund for {who} today"})
    _purge(client, session, slug)

    [row] = _rows(eng, "id = :i", i=row_id)
    said = json.dumps(row["detail"], ensure_ascii=False)
    assert "@" not in said and "\uFF20" not in said and "10.0" not in said
    assert row["detail"]["old"].startswith("[address]")
    assert row["detail"]["new"].keys() == {"by"}
    assert row["detail"]["reason"].startswith("Refund for [address]")
    assert row["detail"]["reason"].endswith(" today")


@needs_db
@pytest.mark.parametrize("action", ["key.issue", "discount.issue"])
def test_a_purge_cleans_the_label_of_a_key_and_of_a_code(client, eng, action):
    slug, org_id = _org(eng, status="deleted")
    email, session = _person(eng, "admin")
    row_id = _seed(eng, org_id, email, "staff", action=action, target_kind="org",
                   target_id=org_id,
                   detail={"prefix": "abc", "label": "Laptop of priya@corp (old)"})
    _purge(client, session, slug)
    [row] = _rows(eng, "id = :i", i=row_id)
    assert row["detail"] == {"prefix": "abc", "label": "Laptop of [address] (old)"}


@pytest.mark.parametrize(("given", "want"), [
    ("ask a.b+c@mail.example.co.in.", "ask [address]."),
    ("{'email': 'o'brien@example.com'}", "{'email': '[address]'}"),
    ("a@example.com/b@example.com", "[address]/[address]"),
    ('"john smith"@example.com left', "[address] left"),
    ('<"john a/b smith"@corp>', "<[address]>"),
    ("प्रिया@उदाहरण.भारत है", "[address] है"),
    ("/operators/a@example.com", "/operators/[address]"),
    ("/operators/leak@example.com/role", "/operators/[address]/role"),
    ("/operators/leak@2024/role", "/operators/[address]/role"),
    ("(priya@corp), then", "([address]), then"),
    # The whole token goes, also when it joins two addresses or a field name.
    ("actor=a@example.com;b@example.com", "[address]"),
    ("a@example.com.b@example.com", "[address]"),
    ("x" * 300_000 + "@", "[address]"),
    ("hello@1.0.0 @ noon", "[address] @ noon"),
    # The one exception, and the shapes beside it that go.
    ("vertex/claude@2024", "vertex/claude@2024"),
    ("use 'vertex/claude@2024', please", "use 'vertex/claude@2024', please"),
    ("for/priya@corp", "for/[address]"),
    ("for/priya@163.com", "for/[address]"),
    ("for/a@10.0.0.1", "for/[address]"),
])
def test_the_token_of_an_address_goes(given, want):
    assert without_addresses(given) == want


@pytest.mark.parametrize("who", ODD_ADDRESSES)
def test_each_odd_shape_goes_and_the_sentence_stays(who):
    said = without_addresses(f"ask {who} today")
    assert re.fullmatch(r"ask \[address\]\]? today", said), said


@pytest.mark.parametrize("unit", ["a@", "a@a@a@", "a", " ", '"', '"a', '" "@', "a/", "a/a@1.", "\uFF20"])
def test_a_long_text_takes_linear_time(unit):
    """A refusal can quote a very long input, inside a request.

    The fence compares equal amounts of work and reads no wall-clock budget:
    ``tests/unit/_linear_time.py`` says why."""
    def setup(size: int):
        text_ = (unit * size)[:size]
        return lambda: without_addresses(text_)

    assert_linear(setup, 800_000)


# ── Done-when 20: a refused role check has a name ──────────────────────────


@needs_db
def test_an_editor_at_an_admin_route_leaves_one_refused_record(client, eng):
    slug, _ = _org(eng)
    email, session = _person(eng, "editor")
    r = client.post("/orgs/lifecycle", headers=session,
                    json={"org_slug": slug, "target": "suspended", "reason": "test"})
    assert r.status_code == 403
    [row] = _rows(eng)
    assert (row["action"], row["actor"], row["actor_kind"]) == ("refused", email, "staff")
    assert (row["target_kind"], row["target_id"]) == ("route", "POST /orgs/lifecycle")
    assert row["detail"]["status"] == 403


@needs_db
def test_the_refused_target_is_the_template_and_never_the_url(client, eng):
    email, session = _person(eng, "editor")
    r = client.patch(f"/operators/{uuid.uuid4()}", headers=session, json={"role": "admin"})
    assert r.status_code == 403
    [row] = _rows(eng)
    assert row["actor"] == email
    assert row["target_id"] == "PATCH /operators/{operator_id}"


@needs_db
@pytest.mark.parametrize("pad", [0, 460])
def test_a_refusal_that_quotes_a_member_keeps_no_address(client, eng, pad):
    """The row names no organization, so no purge could take the address out.
    The pad puts the address across the cut at 500 characters."""
    slug, _ = _org(eng)
    email, session = _person(eng, "editor")
    who = f"{'x' * pad}not-a-member@example.com"
    r = client.post("/registry/members/make-owner", headers=session,
                    json={"org_slug": slug, "member_email": who})
    assert r.status_code == 409, r.text
    assert who in r.json()["detail"], "the answer to the caller must not change"
    [row] = _rows(eng)
    assert (row["action"], row["actor"], row["organization_id"]) == ("refused", email, None)
    assert "@" not in json.dumps([row["target_id"], row["detail"]])
    assert row["detail"]["why"] == (
        f"[address] is not an active or invited member of {slug}; nothing was changed")


@needs_db
@pytest.mark.parametrize("who", ODD_ADDRESSES)
def test_a_refusal_keeps_no_address_of_any_shape(client, eng, who):
    """In `why`, which quotes the body, and in `path`, which quotes the URL."""
    slug, _ = _org(eng)
    _, session = _person(eng, "editor")
    r = client.post("/registry/members/make-owner", headers=session,
                    json={"org_slug": slug, "member_email": who})
    assert r.status_code == 409, r.text
    r = client.patch(f"/operators/{quote(who, safe='')}", headers=session,
                     json={"role": "admin"})
    assert r.status_code == 403, r.text
    why, path = (row["detail"] for row in _rows(eng, "action = 'refused'"))
    assert why["why"].startswith("[address]")
    assert why["why"].endswith(f" is not an active or invited member of {slug}; "
                               "nothing was changed")
    assert path["path"].startswith("/operators/[address]")
    said = json.dumps([why, path], ensure_ascii=False)
    assert "@" not in said and "\uFF20" not in said and "10.0" not in said


@needs_db
def test_a_refusal_that_quotes_an_operator_keeps_no_address(client, eng):
    known, _ = _person(eng, "viewer")
    _, session = _person(eng, "admin")
    r = client.post("/operators", headers=session, json={"email": known, "role": "editor"})
    rows = _rows(eng, "action = 'refused'")
    assert r.status_code == 409, r.text
    [row] = rows
    assert row["detail"]["why"].startswith("[address] already exists as 'viewer'")
    assert "@" not in json.dumps(row["detail"])


@needs_db
def test_a_refused_read_and_a_stranger_leave_no_record(client, eng):
    _, session = _person(eng, "viewer")
    assert client.get("/billing/summary?org_slug=no-such-org",
                      headers=session).status_code == 404
    dead = {"Authorization": "Bearer cc_sess_" + "a" * 12 + "_" + "b" * 43}
    assert client.post("/orgs/lifecycle", headers=dead,
                       json={"org_slug": "x", "target": "suspended"}).status_code == 401
    assert _rows(eng) == []


# ── Done-when 21: one writer ───────────────────────────────────────────────


@needs_db
def test_a_release_record_goes_through_the_writer(eng):
    from customer_console import app_releases

    with eng.begin() as conn:
        app_releases._audit(conn, app_releases.ACTION_STAGED,
                            {"source_id": 7, "slug": "hello", "version": "1.0.0"})
        app_releases._audit(conn, app_releases.ACTION_CAPPED, {"source_id": 7})
    rows = _rows(eng)
    assert {(r["actor"], r["actor_kind"], r["target_kind"]) for r in rows} == {
        ("system:app-release-sync", "system", "app_release")}
    assert {r["action"]: r["target_id"] for r in rows} == {
        app_releases.ACTION_STAGED: "hello@1.0.0", app_releases.ACTION_CAPPED: "7"}


def test_this_suite_is_on_the_must_run_list():
    assert "tests/unit/test_operator_record.py" in r8_lists.must_run()
