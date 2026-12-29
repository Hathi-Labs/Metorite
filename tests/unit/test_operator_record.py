"""One shape for each record: the kind of the actor and the target (OPC-ID-3,
task 6971), and the old and the new value of each act (OPC-ID-4a, task 6972, for
money, and OPC-ID-4b, task 7024, for people, keys and customers).

Spec: ``operator_signin_and_record.md`` §4.1, §4.2 and §7.1 done-whens 15 to 26.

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
import threading
import time as clock
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from urllib.parse import quote

import pytest

pytest.importorskip("fastapi")
from customer_console import feed, key_check, store
from customer_console import main as console
from customer_console.audit import (
    SECRET_FIELDS,
    Actor,
    changes,
    without_addresses,
    write_audit,
)
from customer_console.auth import StaffIdentity
from customer_console.keys import (
    ENV_DEPLOYMENT,
    ENV_DISCOUNT,
    ENV_SESSION,
    ENV_TICKET,
    hash_secret,
    mint_key,
    split_key,
    without_keys,
)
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
    # Done-when 24, over each row that each case of this suite wrote.
    for row in _rows(e):
        assert not (SECRET_FIELDS & _field_names(row["detail"])), row
    e.dispose()


def _field_names(value) -> set[str]:
    """Each field name in *value*, at any depth."""
    if isinstance(value, list):
        return set().union(*map(_field_names, value))
    if isinstance(value, dict):
        return set(value).union(*map(_field_names, value.values()))
    return set()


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
    from customer_console import operator_sessions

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


# ── Done-whens 22 to 24 (OPC-ID-4): the old and the new value of a money act ──


def test_the_two_sides_hold_the_changed_fields_as_json():
    made = changes(
        {"a": Decimal("2.50"), "b": time(16, 30), "same": Decimal("1.0"), "n": None},
        {"a": Decimal("3"), "b": None, "same": Decimal("1.000"), "n": None},
    )
    assert json.loads(json.dumps(made)) == {
        "old": {"a": 2.5, "b": "16:30:00"}, "new": {"a": 3, "b": None}}
    assert changes(None, {"a": 1, "n": None}) == {"old": {"a": None}, "new": {"a": 1}}
    assert changes({"a": 1, "at": 1}, {"a": 1, "at": 2}, beside="at") == {
        "old": {}, "new": {}, "changed": False}


@pytest.mark.parametrize("field", ["key", "key_hash", "secret", "secret_enc", "token"])
def test_the_two_sides_refuse_a_secret_field_at_any_depth(field):
    for row in ({field: "x"}, {"a": {"b": [{field: "x"}]}}):
        for old, new in ((row, {}), ({}, row), (row, row)):
            with pytest.raises(ValueError, match="never holds"):
                changes(old, new)
    assert changes({}, {"key_prefix": "p", "token_changed": True})["new"]


def _post(client, path: str, body: dict | None = None) -> dict:
    r = client.post(path, headers=KEY, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _sides(eng, action: str) -> list[tuple]:
    """(old, new, changed) of each record of *action*, the oldest first."""
    return [(r["detail"]["old"], r["detail"]["new"], r["detail"].get("changed"))
            for r in _rows(eng, "action = :a", a=action)]


NO_CHANGE = ({}, {}, False)


def _tier(eng) -> str:
    slug = f"tier-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO tier_catalog (slug, label) VALUES (:t, :t)"), {"t": slug})
    return slug


def _model(eng, *, verb: str | None = "acompletion", streams: bool = False) -> str:
    """A model name, with a chat capability unless *verb* is None."""
    model = f"openai/m-{uuid.uuid4().hex[:8]}"
    if verb:
        with eng.begin() as conn:
            conn.execute(text("INSERT INTO model_capability (model, task, invocation, streams) "
                              "VALUES (:m, 'chat', :v, :s)"),
                         {"m": model, "v": verb, "s": streams})
    return model


def _dates(eng, table: str, where: str = "TRUE", **params) -> list[datetime]:
    with eng.begin() as conn:
        return list(conn.execute(text(
            f"SELECT effective_from FROM {table} WHERE {where} ORDER BY effective_from"
        ), params).scalars())


def _without_dates(sides: list[tuple], dates: list[datetime]) -> list[tuple]:
    """*sides* with no ``effective_from``, once that field was proved."""
    was = None
    changed = [s for s in sides if s != NO_CHANGE]
    assert len(changed) == len(dates)
    for (old, new, _), at in zip(changed, dates, strict=True):
        assert old.pop("effective_from") == was
        was = new.pop("effective_from")
        assert datetime.fromisoformat(was) == at
    return sides


@needs_db
def test_a_tier_price_records_the_old_and_the_new_price(client, eng):
    tier = _tier(eng)
    body = {"tier": tier, "task": "chat", "unit": "tokens", "pricing_mode": "priced",
            "input_per_1m": "10.5", "output_per_1m": "20"}
    _post(client, "/catalog/tier-rates", body)
    _post(client, "/catalog/tier-rates", {**body, "input_per_1m": "12.25"})
    # The same price again. The column rounds the seventh place away.
    _post(client, "/catalog/tier-rates", {**body, "input_per_1m": "12.2500001"})

    dates = _dates(eng, "tier_rate_card", "tier = :t", t=tier)
    assert len(dates) == 3
    first, second, same = _without_dates(_sides(eng, "catalog.tier_rate"), dates[:2])
    assert set(first[0].values()) == {None}
    assert first[1] == {
        "unit": "tokens", "pricing_mode": "priced", "credits_per_unit": 0,
        "input_credits_per_1m": 10.5, "output_credits_per_1m": 20,
        "cached_input_credits_per_1m": 0}
    assert second == ({"input_credits_per_1m": 10.5}, {"input_credits_per_1m": 12.25}, None)
    assert same == NO_CHANGE
    row = _rows(eng)[1]
    assert {k: row["detail"][k] for k in ("tier", "task", "unit", "pricing_mode")} == {
        "tier": tier, "task": "chat", "unit": "tokens", "pricing_mode": "priced"}


@needs_db
def test_the_old_price_is_the_one_in_force_at_the_date_of_the_new_one(client, eng):
    """A price dated between two others replaces the earlier one, not the last."""
    tier = _tier(eng)
    start = datetime.now(UTC) + timedelta(days=30)
    for multiplier, days in (("2", 0), ("4", 20), ("3", 10)):
        _post(client, "/catalog/tier-margins", {
            "tier": tier, "margin_multiplier": multiplier,
            "effective_from": (start + timedelta(days=days)).isoformat()})
    old, new, _ = _sides(eng, "catalog.tier_margin")[-1]
    assert (old["margin_multiplier"], new["margin_multiplier"]) == (2, 3)
    assert datetime.fromisoformat(old["effective_from"]) == start
    assert datetime.fromisoformat(new["effective_from"]) == start + timedelta(days=10)


@needs_db
def test_a_profit_goal_records_the_old_and_the_new_goal(client, eng):
    tier = _tier(eng)
    for floor in ("0.4", "0.45", "0.45"):
        _post(client, "/catalog/tier-margins",
              {"tier": tier, "margin_multiplier": "2.5", "margin_floor": floor})
    sides = _without_dates(_sides(eng, "catalog.tier_margin"),
                           _dates(eng, "tier_margin", "tier = :t", t=tier)[:2])
    assert sides == [
        ({"margin_multiplier": None, "margin_floor": None},
         {"margin_multiplier": 2.5, "margin_floor": 0.4}, None),
        ({"margin_floor": 0.4}, {"margin_floor": 0.45}, None),
        NO_CHANGE,
    ]


def _no_credit_price(eng) -> None:
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM credit_price"))


@needs_db
def test_the_credit_price_records_the_old_and_the_new_price(client, eng):
    _no_credit_price(eng)
    for price in ("1.5", "1.75", "1.75"):
        _post(client, "/catalog/credit-price", {"inr_per_credit": price, "usd_to_inr": "88"})
    sides = _without_dates(_sides(eng, "catalog.credit_price"), _dates(eng, "credit_price")[:2])
    assert sides == [
        ({"inr_per_credit": None, "usd_to_inr": None},
         {"inr_per_credit": 1.5, "usd_to_inr": 88}, None),
        ({"inr_per_credit": 1.5}, {"inr_per_credit": 1.75}, None),
        NO_CHANGE,
    ]


@needs_db
def test_a_vendor_price_records_each_changed_column(client, eng):
    body = {"model": _model(eng, verb=None), "label": "M", "vendor_input_per_1m_usd": "0.5",
            "offpeak_start_utc": "16:30", "offpeak_end_utc": "00:30"}
    _post(client, "/catalog/profiles", body)
    # The column holds 4 places, so 0.50001 is the same price.
    _post(client, "/catalog/profiles", {**body, "vendor_input_per_1m_usd": "0.50001"})
    _post(client, "/catalog/profiles", {
        **body, "vendor_input_per_1m_usd": "0.75", "vendor_per_image_usd": "0.0000000060",
        "offpeak_start_utc": "17:00", "reads_images": True})
    first, same, last = _sides(eng, "catalog.profile")
    assert first[1] == {
        "label": "M", "vendor_input_per_1m_usd": 0.5, "offpeak_start_utc": "16:30:00",
        "offpeak_end_utc": "00:30:00", "description": "", "reads_images": False,
        "thinks_first": False}
    assert same == NO_CHANGE
    assert last == (
        {"vendor_input_per_1m_usd": 0.5, "vendor_per_image_usd": None,
         "offpeak_start_utc": "16:30:00", "reads_images": False},
        {"vendor_input_per_1m_usd": 0.75, "vendor_per_image_usd": 6e-9,
         "offpeak_start_utc": "17:00:00", "reads_images": True}, None)


@needs_db
def test_the_profile_record_reads_each_column_that_a_save_writes(eng):
    """A new column of ``model_profile`` must enter the record too."""
    with eng.begin() as conn:
        columns = set(conn.execute(text(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'model_profile'")).scalars())
        read = set(conn.execute(console._PROFILE_ROW, {"model": "none"}).keys())
    assert read == columns - {"model", "updated_at"}


@needs_db
def test_a_capability_records_the_old_verb_and_the_old_stream(client, eng):
    model = _model(eng, verb="old_verb")
    body = {"model": model, "task": "chat", "invocation": "acompletion", "streams": True}
    _post(client, "/catalog/capabilities", body)
    _post(client, "/catalog/capabilities", body)
    assert _sides(eng, "catalog.capability") == [
        ({"invocation": "old_verb", "streams": False},
         {"invocation": "acompletion", "streams": True}, None),
        NO_CHANGE,
    ]


@needs_db
def test_a_binding_records_the_old_chain(client, eng):
    tier, one, two = _tier(eng), _model(eng), _model(eng)
    for chain in ([one], [two, one], [two, one]):
        _post(client, "/catalog/bindings", {"tier": tier, "task": "chat", "models": chain})
    assert _sides(eng, "catalog.binding") == [
        ({"chain": []}, {"chain": [one]}, None),
        ({"chain": [one]}, {"chain": [two, one]}, None),
        NO_CHANGE,
    ]


@needs_db
def test_an_undo_to_no_chain_records_the_old_chain(client, eng):
    """The tombstone of an Undo has its own ``_audit`` call."""
    tier, one = _tier(eng), _model(eng)
    with eng.begin() as conn:
        at = conn.execute(text(
            "INSERT INTO tier_binding (tier, task, model, rank) "
            "VALUES (:t, 'chat', :m, 1) RETURNING effective_from"), {"t": tier, "m": one}
        ).scalar_one().isoformat()
    _seed(eng, None, "x", "staff", action="catalog.binding", target_kind="tier", target_id=tier,
          detail={"via": "adopt", "tier": tier, "task": "chat", "effective_from": at})
    _post(client, "/catalog/adopt/undo",
          {"chains": [{"tier": tier, "task": "chat", "effective_from": at}]})
    [row] = _rows(eng, "detail->>'via' = 'undo'")
    assert (row["detail"]["old"], row["detail"]["new"]) == ({"chain": [one]}, {"chain": []})
    assert (row["detail"]["was"], row["detail"]["chain"]) == ([one], [])


def _feed_row(model: str, price: str | None) -> feed.FeedRow:
    fields = dict.fromkeys(feed.FeedRow._fields) | {
        "model": model, "provider": "v", "mode": "chat", "reads_images": False,
        "thinks_first": False, "input_per_1m": None if price is None else Decimal(price)}
    return feed.FeedRow(**fields)


@needs_db
def test_a_feed_sync_records_the_prices_that_moved_and_counts_the_rest(client, eng, monkeypatch):
    vendor = f"v{uuid.uuid4().hex[:6]}"
    moved, still = f"{vendor}/z-moved", f"{vendor}/z-still"

    def sync(rows):
        monkeypatch.setattr(feed, "fetch_feed", lambda: ({}, "github"))
        monkeypatch.setattr(feed, "parse_feed", lambda _raw: rows)
        out = _post(client, "/catalog/feed/sync")
        assert set(out) == {"source", "models_seen", "rows_upserted"}
        return _rows(eng, "action = 'catalog.feed_sync'")[-1]["detail"]

    sync([_feed_row(moved, "1"), _feed_row(still, "2")])
    # The column rounds the seventh place away, so `still` did not move.
    second = sync([_feed_row(moved, "1.5"), _feed_row(still, "2.0000001")])
    assert second["old"] == {moved: {"vendor_input_per_1m_usd": 1}}
    assert second["new"] == {moved: {"vendor_input_per_1m_usd": 1.5}}
    assert (second["more_changed"], second["models_seen"], second["source"]) == (0, 2, "github")

    same = sync([_feed_row(moved, "1.5"), _feed_row(still, None)][:1])
    assert (same["old"], same["new"], same["changed"], same["more_changed"]) == (*NO_CHANGE, 0)

    # 60 new models sort before `z-moved`. The price that moved is still named.
    many = sync([_feed_row(f"{vendor}/a{i:02}", "3") for i in range(60)] + [_feed_row(moved, "9")])
    assert len(many["new"]) == len(many["old"]) == feed.RECORDED_MODELS == 50
    assert many["more_changed"] == 11
    assert many["old"][moved] == {"vendor_input_per_1m_usd": 1.5}


@needs_db
def test_a_grant_records_both_balances_and_the_reference(client, eng):
    slug, _ = _org(eng)
    for credits, ref in (("100.50", " NEFT-1 "), ("-0.00005", None), ("0", None)):
        _post(client, "/credits/grant",
              {"org_slug": slug, "credits": credits, "reason": "adjustment", "ref": ref})
    # The ledger column holds 4 places, so the second row takes 0.0001.
    assert _sides(eng, "credits.grant") == [
        ({"balance": 0}, {"balance": 100.5}, None),
        ({"balance": 100.5}, {"balance": 100.4999}, None),
        NO_CHANGE,
    ]
    details = [r["detail"] for r in _rows(eng, "action = 'credits.grant'")]
    assert [d["reference"] for d in details] == ["NEFT-1", None, None]
    assert {d["reason"] for d in details} == {"adjustment"}
    assert details[0]["delta"] == "100.50"


@needs_db
def test_an_activation_records_the_old_term_and_the_old_seats(client, eng):
    slug, org_id = _org(eng)
    with eng.begin() as conn:
        plan = conn.execute(text(
            "SELECT slug FROM plan_catalog WHERE active ORDER BY slug LIMIT 1")).scalar_one()
        conn.execute(text("INSERT INTO org_subscription (organization_id, status) "
                          "VALUES (:o, 'trial')"), {"o": org_id})
        conn.execute(text("INSERT INTO seat_grant (organization_id, plan_slug, "
                          "quantity_purchased) VALUES (:o, :p, 2)"), {"o": org_id, "p": plan})
    out = _post(client, "/billing/subscriptions/activate", {
        "org_slug": slug, "plan_slug": plan, "seats": 5, "reference": "NEFT-2",
        "note": " Paid by priya@example.com "})
    [row] = _rows(eng, "action = 'subscription.activate_manual'")
    detail = row["detail"]
    assert detail["old"] == {"status": "trial", "provider": None, "current_period_start": None,
                             "current_period_end": None, "quantity_purchased": 2,
                             "seats_by_plan": {plan: 2}}
    term = out["subscription"]
    assert detail["new"] == {
        "status": "active", "provider": "manual", "quantity_purchased": 7,
        "seats_by_plan": {plan: 7},
        "current_period_start": term["current_period_start"],
        "current_period_end": term["current_period_end"]}
    assert (detail["reason"], detail["note"], detail["reference"], detail["seats"]) == (
        "manual", "Paid by priya@example.com", "NEFT-2", 5)


@needs_db
def test_an_activation_of_another_plan_names_the_old_plan(client, eng):
    slug, org_id = _org(eng)
    with eng.begin() as conn:
        old, new = (conn.execute(text(
            "SELECT slug FROM plan_catalog WHERE active = :a ORDER BY slug LIMIT 1"),
            {"a": active}).scalar_one() for active in (False, True))
        for seats in (6, -1):  # a reduction is a negative grant
            conn.execute(text("INSERT INTO seat_grant (organization_id, plan_slug, "
                              "quantity_purchased) VALUES (:o, :p, :q)"),
                         {"o": org_id, "p": old, "q": seats})
    _post(client, "/billing/subscriptions/activate",
          {"org_slug": slug, "plan_slug": new, "seats": 3, "reference": "NEFT-4"})
    [(was, now, _)] = _sides(eng, "subscription.activate_manual")
    assert (was["seats_by_plan"], now["seats_by_plan"]) == ({old: 5}, {old: 5, new: 3})
    assert (was["quantity_purchased"], now["quantity_purchased"]) == (0, 3)


@needs_db
def test_a_purge_cleans_the_reference_and_the_note(client, eng):
    slug, org_id = _org(eng, status="deleted")
    _seed(eng, org_id, "breakglass", "breakglass", target_kind="org", target_id=org_id,
          detail={"reference": "NEFT-3 priya@example.com", "note": "for priya@example.com",
                  "old": {"balance": 1.5}, "new": {"balance": 2}})
    _purge(client, KEY, slug)
    [row] = _rows(eng, "action = 'seed'")
    assert row["detail"] == {"reference": "NEFT-3 [address]", "note": "for [address]",
                             "old": {"balance": 1.5}, "new": {"balance": 2}}


@needs_db
def test_a_token_in_an_api_base_never_enters_a_record(client, eng, monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", "example-" * 5)
    monkeypatch.setattr(key_check, "check",
                        lambda *_a: key_check.KeyResult(ok=True, status=200, said="", live=None))
    planted = "abc123" * 6
    url = f"https://api.example.com/v1?token={planted}"
    for base in (url, None):
        _post(client, "/providers/credentials",
              {"provider": "sarvam.ai", "secret": "s" * 24, "label": "L", "api_base": base})
        if base:
            _post(client, "/catalog/health/fix-key", {"provider": "sarvam.ai"})
    rows = _rows(eng, "action LIKE 'provider.credential.%'")
    assert [(r["action"].rsplit(".", 1)[1], r["detail"]["api_base"]) for r in rows] == [
        ("install", "https://api.example.com/v1?token=***"),
        ("move", "https://api.example.com/v1?token=***"),
        ("install", None),
    ]
    assert planted not in json.dumps([r["detail"] for r in rows])
    with eng.begin() as conn:  # the call still goes to the real address
        assert url in conn.execute(text("SELECT api_base FROM provider_credential")).scalars().all()


# ── Two writers on one target: no record holds a wrong old value ───────────


def _race_tier_rate(tier: str, value: int):
    return console.set_tier_rate, console.TierRateRequest(
        tier=tier, task="chat", unit="tokens", pricing_mode="priced", input_per_1m=value)


def _race_margin(tier: str, value: int):
    return console.set_tier_margin, console.TierMarginRequest(tier=tier, margin_multiplier=value)


def _race_credit_price(_tier: str, value: int):
    return console.set_credit_price, console.CreditPriceRequest(
        inr_per_credit=value, usd_to_inr=80)


def _race_profile(tier: str, value: int):
    return console.set_model_profile, console.ProfileRequest(
        model=f"openai/{tier}", vendor_input_per_1m_usd=value)


#: A hang guard, no budget: it fails a race that would never end.
HANG_S = 30


def _race(eng, monkeypatch, first_act: Callable[[], object], late_act: Callable[[], object],
          *, hold: tuple[object, str] = (console, "_audit")) -> None:
    """Run two writers on one target. The order is by events, on no clock.

    ``late`` opens its transaction first, so its ``now()`` is the older one.
    Then ``first`` writes, and after the call *hold* it keeps its transaction
    open until ``late`` waits on the lock. With no lock, ``late`` reads the old
    value too early, and its record is wrong.
    """
    late_began, first_wrote = threading.Event(), threading.Event()
    me = threading.local()
    held = getattr(*hold)

    def in_order(lock):
        def take(conn, *args, **kwargs):
            if me.name == "late" and not late_began.is_set():
                # The wait on the lock itself has a deadline too.
                conn.execute(text(f"SET LOCAL lock_timeout = '{HANG_S}s'"))
                conn.execute(text("SELECT now()"))
                late_began.set()
                assert first_wrote.wait(HANG_S), "the first writer never wrote"
            return lock(conn, *args, **kwargs)
        return take

    def write_and_hold(*args, **kwargs):
        out = held(*args, **kwargs)
        if me.name == "first":
            first_wrote.set()
            deadline = clock.monotonic() + HANG_S
            while not late.done() and not _a_writer_waits(eng):
                if clock.monotonic() > deadline:
                    pytest.fail("the late writer neither ended nor waited on a lock")
        return out

    def run_late():
        me.name = "late"
        try:
            late_act()
        finally:  # a failure must not leave the other writer in a wait
            late_began.set()

    def run_first():
        me.name = "first"
        try:
            assert late_began.wait(HANG_S), "the late writer never reached its lock"
            first_act()
        finally:
            first_wrote.set()

    monkeypatch.setattr(console, "_lock_target", in_order(console._lock_target))
    monkeypatch.setattr(store, "lock_org_activation", in_order(store.lock_org_activation))
    monkeypatch.setattr(*hold, write_and_hold)
    with ThreadPoolExecutor(2) as pool:
        late = pool.submit(run_late)
        first = pool.submit(run_first)
        _, hung = wait([late, first], timeout=3 * HANG_S)
        assert not hung, "a writer of the race never ended"
        first.result()
        late.result()


STAFF = StaffIdentity("breakglass")


@needs_db
@pytest.mark.parametrize(("act", "action", "field"), [
    (_race_tier_rate, "catalog.tier_rate", "input_credits_per_1m"),
    (_race_margin, "catalog.tier_margin", "margin_multiplier"),
    (_race_credit_price, "catalog.credit_price", "inr_per_credit"),
    (_race_profile, "catalog.profile", "vendor_input_per_1m_usd"),
])
def test_two_writers_on_one_target_each_record_the_true_old_value(
    eng, monkeypatch, act, action, field
):
    _no_credit_price(eng)
    tier = _tier(eng)

    def write(value: int) -> None:
        route, req = act(tier, value)
        route(req, STAFF)

    write(1)
    _race(eng, monkeypatch, lambda: write(2), lambda: write(3))
    pairs = {(old[field], new[field]) for old, new, _ in _sides(eng, action)}
    assert pairs == {(None, 1), (1, 2), (2, 3)}
    if act is not _race_profile:
        at = {new[field]: datetime.fromisoformat(new["effective_from"])
              for _, new, _ in _sides(eng, action)}
        assert at[1] < at[2] < at[3], "the later write must be the price in force"


@needs_db
def test_two_grants_at_once_each_record_the_true_balances(eng, monkeypatch):
    slug, _ = _org(eng)

    def grant(credits: int) -> None:
        console.grant_credits(console.CreditGrantRequest(
            org_slug=slug, credits=credits, reason="manual"), STAFF)

    _race(eng, monkeypatch, lambda: grant(10), lambda: grant(20))
    assert sorted(_sides(eng, "credits.grant"), key=str) == [
        ({"balance": 0}, {"balance": 10}, None), ({"balance": 10}, {"balance": 30}, None)]


@needs_db
def test_a_grant_beside_an_activation_records_the_true_balance(eng, monkeypatch):
    slug, _ = _org(eng)
    with eng.begin() as conn:
        plan = conn.execute(text(
            "SELECT slug FROM plan_catalog WHERE active ORDER BY slug LIMIT 1")).scalar_one()
    _race(
        eng, monkeypatch,
        lambda: console.activate_subscription_manual(console.ManualActivationRequest(
            org_slug=slug, plan_slug=plan, seats=1, credits=10, reference="NEFT-5"), STAFF),
        lambda: console.grant_credits(console.CreditGrantRequest(
            org_slug=slug, credits=20, reason="manual"), STAFF),
    )
    assert _sides(eng, "credits.grant") == [({"balance": 10}, {"balance": 30}, None)]


@needs_db
def test_two_first_declares_at_once_record_one_first(eng, monkeypatch):
    """No row exists, so ``FOR UPDATE`` alone locks nothing."""
    model = _model(eng, verb=None)

    def declare(streams: bool) -> None:
        console.declare_capability(console.CapabilityRequest(
            model=model, task="chat", invocation="acompletion", streams=streams), STAFF)

    _race(eng, monkeypatch, lambda: declare(False), lambda: declare(True))
    assert {(old.get("invocation"), old["streams"], new["streams"])
            for old, new, _ in _sides(eng, "catalog.capability")} == {
        (None, None, False), (None, False, True)}


@needs_db
@pytest.mark.parametrize("first_is_scheduled", [False, True])
def test_a_feed_sync_beside_another_records_only_its_own_change(
    eng, monkeypatch, first_is_scheduled
):
    model = f"v{uuid.uuid4().hex[:6]}/m"
    price = threading.local()
    monkeypatch.setattr(feed, "fetch_feed", lambda: ({}, "github"))
    monkeypatch.setattr(feed, "parse_feed", lambda _raw: [_feed_row(model, price.now)])

    def sync(value: str, scheduled: bool = False) -> None:
        price.now = value
        console._feed_sync_once() if scheduled else console.sync_vendor_feed(STAFF)

    sync("1")
    _race(eng, monkeypatch, lambda: sync("2", first_is_scheduled), lambda: sync("2"),
          hold=(feed, "sync") if first_is_scheduled else (console, "_audit"))
    sides = _sides(eng, "catalog.feed_sync")
    # The late sync wrote the price that was there, so it changed nothing.
    assert sides.count(NO_CHANGE) == 1
    assert len(sides) == (2 if first_is_scheduled else 3)


@needs_db
def test_the_scheduled_feed_sync_takes_the_lock_of_the_button(eng, monkeypatch):
    """``late`` is the scheduled one here. With no lock it ends first, and the
    button then finds no change to record."""
    model = f"v{uuid.uuid4().hex[:6]}/m"
    monkeypatch.setattr(feed, "fetch_feed", lambda: ({}, "github"))
    monkeypatch.setattr(feed, "parse_feed", lambda _raw: [_feed_row(model, "2")])
    _race(eng, monkeypatch, lambda: console.sync_vendor_feed(STAFF), console._feed_sync_once)
    [(old, new, _)] = _sides(eng, "catalog.feed_sync")
    field = "vendor_input_per_1m_usd"
    assert (old, new) == ({model: {field: None}}, {model: {field: 2}})


def _a_writer_waits(eng) -> bool:
    with eng.begin() as conn:
        return conn.execute(text(
            "SELECT EXISTS (SELECT 1 FROM pg_stat_activity "
            "WHERE datname = current_database() AND wait_event_type = 'Lock')")).scalar_one()


# ── OPC-ID-4b (task 7024): people, keys and customers ──────────────────────

BOX = "record-suite-box"


def _customer(client, eng, **body) -> tuple[str, str, str]:
    """An organization that the create door made: its slug, its id, its owner."""
    slug = f"cust-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    with eng.begin() as conn:
        ensure_deployment(conn, label=BOX)
    out = _post(client, "/orgs/provision", {
        "slug": slug, "name": "Kite", "owner_email": owner, "deployment_label": BOX, **body})
    return slug, out["organization_id"], owner


def _box_key(eng, *capabilities: str) -> dict[str, str]:
    with eng.begin() as conn:
        token = mint_deployment_key(conn, deployment_id=ensure_deployment(conn, label=BOX),
                                    capabilities=list(capabilities))
    return {"Authorization": f"Bearer {token}"}


def _member(eng, org_id: str, *, role: str = "member", status: str = "active",
            tier: str | None = None) -> str:
    email = f"m-{uuid.uuid4().hex[:8]}@example.com"
    with eng.begin() as conn:
        who = store.ensure_identity(conn, email=email)
        conn.execute(text(
            "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
            "VALUES (:o, :i, :r, :s)"), {"o": org_id, "i": who, "r": role, "s": status})
        if tier:
            store.grant_seats(conn, org_id=org_id, plan_slug=tier, quantity=2, reason="test")
            assert store.try_assign_seat(
                conn, org_id=org_id, plan_slug=tier, identity_id=who, source="core")
    return email


def _details(eng, action: str) -> list[dict]:
    return [r["detail"] for r in _rows(eng, "action = :a", a=action)]


@needs_db
def test_a_create_records_the_name_and_the_seats_and_a_repeat_says_no_change(client, eng):
    slug, org_id, owner = _customer(client, eng, core_seats=7)
    again = _post(client, "/orgs/provision", {
        "slug": slug, "name": "Another", "owner_email": owner, "core_seats": 99,
        "deployment_label": BOX})
    assert again["created"] is False
    first, second = _details(eng, "org.provision")
    assert (first["slug"], first["owner_email"]) == (slug, owner)
    assert (first["name"], first["seats"]) == ("Kite", 7) and "changed" not in first
    # The repeat sent another name and another count. It changed neither.
    assert second == {**first, "changed": False}
    assert {r["target_id"] for r in _rows(eng, "action = 'org.provision'")} == {org_id}


@needs_db
def test_a_repeat_by_a_box_writes_no_record(client, eng):
    """Anybody can send the signup form of a box again and again."""
    from customer_console.auth import PROVISION_CAPABILITY

    box = _box_key(eng, PROVISION_CAPABILITY)
    slug = f"self-{uuid.uuid4().hex[:8]}"
    body = {"slug": slug, "name": "Kite", "owner_email": f"o@{slug}.example"}
    for created in (True, False):
        r = client.post("/orgs/provision", headers=box, json=body)
        assert (r.status_code, r.json()["created"]) == (200, created), r.text
    [only] = _details(eng, "org.provision")
    assert (only["name"], only["seats"]) == ("Kite", 5) and "changed" not in only


@needs_db
def test_a_seat_release_that_frees_nothing_says_no_change(client, eng):
    """The three doors that free a seat."""
    from customer_console.auth import SEAT_ADMIN_CAPABILITY

    slug, org_id, owner = _customer(client, eng)
    email = _member(eng, org_id, tier="pro")
    for _ in range(2):
        _post(client, "/billing/seats/release",
              {"org_slug": slug, "email": email, "plan_slug": "pro"})
    r = client.post("/registry/seats/release", headers=_box_key(eng, SEAT_ADMIN_CAPABILITY),
                    json={"actor_email": owner, "member_email": email, "plan_slug": "pro"})
    assert r.status_code == 200, r.text
    assert [(d["released"], d.get("changed")) for d in _details(eng, "seat.release")] == [
        (True, None), (False, False), (False, False)]


@needs_db
def test_an_app_seat_release_that_frees_nothing_says_no_change(client, eng):
    from customer_console.auth import SEAT_ADMIN_CAPABILITY

    slug, org_id, owner = _customer(client, eng)
    with eng.begin() as conn:
        box = ensure_deployment(conn, label="record-suite-aroh")
        store.set_deployment_app(conn, deployment_id=box, app="aroh")
        token = mint_deployment_key(conn, deployment_id=box,
                                    capabilities=[SEAT_ADMIN_CAPABILITY])
    _post(client, "/orgs/apps",
          {"org_slug": slug, "app": "aroh", "enabled": True, "seats": 1, "reason": "test"})
    with eng.begin() as conn:
        who = store.ensure_identity(conn, email=owner)
        assert store.try_assign_seat(
            conn, org_id=org_id, plan_slug="aroh", identity_id=who, source="app")
    for _ in range(2):
        r = client.post("/registry/seats/release", headers={"Authorization": f"Bearer {token}"},
                        json={"actor_email": owner, "member_email": owner, "plan_slug": "aroh"})
        assert r.status_code == 200, r.text
    assert [(d["released"], d.get("changed")) for d in _details(eng, "seat.release")] == [
        (True, None), (False, False)]


TIER = "/registry/seats/tier"


def _paid_until_later(eng, org_id: str) -> None:
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO org_subscription (organization_id, current_period_end) "
            "VALUES (:o, (now() AT TIME ZONE 'UTC')::date + 20) "
            "ON CONFLICT (organization_id) DO UPDATE "
            "SET current_period_end = EXCLUDED.current_period_end"), {"o": org_id})


def _sweep(eng, org_id: str) -> list[str]:
    with eng.begin() as conn:
        conn.execute(text("UPDATE seat_tier_change SET effective_at = now() - interval '1 minute' "
                          "WHERE organization_id = :o"), {"o": org_id})
    return [what for org, what in console._sweep_tier_changes_once() if org == org_id]


@needs_db
def test_the_apply_of_a_tier_change_names_who_asked(client, eng):
    """Done-when 26. The newest ask counts, whatever the case of the address."""
    slug, org_id, _ = _customer(client, eng)
    email = _member(eng, org_id, tier="pro")
    _paid_until_later(eng, org_id)
    first, one = _person(eng, "admin")
    second, two = _person(eng, "admin")
    body = {"org_slug": slug, "member_email": email, "seat_tier": "core"}
    assert client.post(TIER, headers=one, json=body).status_code == 200
    r = client.post(f"{TIER}/cancel", headers=one, json={"org_slug": slug, "member_email": email})
    assert r.json() == {"cancelled": True}
    r = client.post(TIER, headers=two, json={**body, "member_email": email.upper()})
    assert r.status_code == 200, r.text
    assert [r["actor"] for r in _rows(eng, "action = 'seat.tier_schedule'")] == [first, second]

    assert _sweep(eng, org_id) == ["applied"]
    [row] = _rows(eng, "action = 'seat.tier_change'")
    assert (row["actor"], row["actor_kind"]) == ("system", "system")
    assert row["detail"] == {"email": email, "from": "pro", "to": "core", "asked_by": second}


@needs_db
def test_the_asker_is_never_the_one_of_another_organization(eng):
    _, mine = _org(eng)
    _, other = _org(eng)
    move = {"email": "a@example.com", "from": "pro", "to": "core"}
    _seed(eng, other, "wrong@example.com", "member", action="seat.tier_schedule", detail=move)
    _seed(eng, mine, "up@example.com", "member", action="seat.tier_schedule",
          detail={**move, "to": "max"})
    with eng.begin() as conn:
        assert store.tier_change_asker(
            conn, org_id=mine, email="a@example.com", from_tier="pro", to_tier="core") is None


@needs_db
def test_a_cancelled_tier_change_records_the_present_tier(client, eng):
    slug, org_id, _ = _customer(client, eng)
    email = _member(eng, org_id, tier="pro")
    _paid_until_later(eng, org_id)
    _post(client, TIER, {"org_slug": slug, "member_email": email, "seat_tier": "core"})
    _post(client, f"{TIER}/cancel", {"org_slug": slug, "member_email": email})
    assert _details(eng, "seat.tier_cancel") == [{
        "email": email, "to": "core", "present": "pro",
        "old": {"waiting_tier": "core"}, "new": {"waiting_tier": None}}]


@needs_db
def test_make_owner_records_the_old_role(client, eng):
    slug, org_id, _ = _customer(client, eng)
    email = _member(eng, org_id, role="admin")
    for _ in range(2):
        _post(client, "/registry/members/make-owner", {"org_slug": slug, "member_email": email})
    # The second call changed nothing, and that door writes no row for it.
    assert _sides(eng, "member.make_owner") == [({"role": "admin"}, {"role": "owner"}, None)]


@needs_db
@pytest.mark.parametrize(("sent", "kept"), [
    ({}, "remove"), ({"mode": "remove"}, "remove"), ({"mode": "purge"}, "purge")])
def test_a_member_remove_and_a_member_delete_look_different(client, eng, sent, kept):
    slug, org_id, _ = _customer(client, eng)
    email = _member(eng, org_id)
    _post(client, "/registry/members/remove", {"org_slug": slug, "member_email": email, **sent})
    [detail] = _details(eng, "member.remove")
    assert (detail["mode"], detail["previous_status"]) == (kept, "active")


@needs_db
def test_a_box_that_names_no_mode_records_none(client, eng):
    """The gateway sends the same body for a remove and for a delete."""
    from customer_console.auth import MEMBER_ADMIN_CAPABILITY

    _, org_id, owner = _customer(client, eng)
    r = client.post("/registry/members/remove", headers=_box_key(eng, MEMBER_ADMIN_CAPABILITY),
                    json={"actor_email": owner, "member_email": _member(eng, org_id)})
    assert r.status_code == 200, r.text
    assert [d["mode"] for d in _details(eng, "member.remove")] == [None]


MOVES = [("active", "suspended"), ("suspended", "active"), ("active", "cancelled"),
         ("cancelled", "deleted")]


@needs_db
@pytest.mark.parametrize(("status", "target"), MOVES)
def test_a_lifecycle_move_needs_a_reason_and_records_both_states(client, eng, status, target):
    """Done-when 25."""
    slug, _ = _org(eng, status=status)
    move = {"org_slug": slug, "target": target}
    for blank in ({}, {"reason": None}, {"reason": ""}, {"reason": " \n "}):
        r = client.post("/orgs/lifecycle", headers=KEY, json={**move, **blank})
        assert r.status_code == 400 and "reason" in r.json()["detail"], r.text
    # A move that the state forbids answers first, so the 409 stays as it was.
    r = client.post("/orgs/lifecycle", headers=KEY, json={"org_slug": slug, "target": status})
    assert r.status_code == 409, r.text
    with eng.begin() as conn:
        assert conn.execute(text("SELECT status FROM organization WHERE slug = :s"),
                            {"s": slug}).scalar_one() == status
    assert _details(eng, "org.lifecycle") == []

    _post(client, "/orgs/lifecycle", {**move, "reason": "  They asked.  "})
    [detail] = _details(eng, "org.lifecycle")
    assert (detail["from"], detail["to"], detail["reason"]) == (status, target, "They asked.")
    assert (detail["old"]["status"], detail["new"]["status"]) == (status, target)


def _behind(eng, first_write: str, late_act: Callable[[], object], **params) -> None:
    """Run *late_act* while the transaction of *first_write* is still open. It
    commits only when the late act waits on the row."""
    with ThreadPoolExecutor(1) as pool:
        with eng.begin() as conn:
            conn.execute(text(first_write), params)
            late = pool.submit(late_act)
            deadline = clock.monotonic() + HANG_S
            while not late.done() and not _a_writer_waits(eng):
                assert clock.monotonic() < deadline, "the late act never waited on the row"
        late.result(timeout=HANG_S)


@needs_db
def test_two_lifecycle_moves_at_once_each_record_the_true_old_state(eng):
    """The late move waits on the row, so it reads the state that the first left."""
    slug, _ = _org(eng)
    _behind(
        eng, "UPDATE organization SET status = 'suspended' WHERE slug = :s",
        lambda: console.set_lifecycle(console.LifecycleRequest(
            org_slug=slug, target="cancelled", reason="x"), STAFF),
        s=slug)
    [(old, new, _)] = _sides(eng, "org.lifecycle")
    assert (old["status"], new["status"]) == ("suspended", "cancelled")


@needs_db
@pytest.mark.parametrize(("sent", "kept"), [
    ({}, None), ({"reason": "  "}, None),
    ({"reason": " Asked by priya@example.com, in May. "}, "Asked by [address], in May.")])
def test_a_purge_records_the_reason_with_no_address(client, eng, sent, kept):
    """The row lands after the scrub, and nobody purges the same org twice."""
    slug, _ = _org(eng, status="deleted")
    _post(client, "/orgs/purge", {"org_slug": slug, "confirm": slug, **sent})
    assert [d["reason"] for d in _details(eng, "org.purge")] == [kept]


@needs_db
def test_a_purge_takes_the_asker_and_the_maker(client, eng):
    slug, org_id = _org(eng, status="deleted")
    kept = _seed(eng, org_id, "system", "system", action="seat.tier_change", detail={
        "from": "pro", "to": "core", "asked_by": "priya@example.com"})
    made = _seed(eng, org_id, "breakglass", "breakglass", action="key.issue", detail={
        "prefix": "p", "created_by": "priya@corp"})
    _purge(client, KEY, slug)
    detail = {str(r["id"]): r["detail"] for r in _rows(eng)}
    assert detail[kept] == {"from": "pro", "to": "core"}
    assert detail[made] == {"prefix": "p"}


def _no_part_of(token: str, eng) -> None:
    """No record holds the key, its secret half or the hash of it."""
    _, secret = split_key(token)
    said = json.dumps([[r["target_id"], r["detail"]] for r in _rows(eng)])
    for part in (token, secret, hash_secret(secret)):
        assert part not in said


@needs_db
def test_a_key_names_its_maker(client, eng):
    slug, org_id = _org(eng)
    email, session = _person(eng, "admin")
    r = client.post("/keys", headers=session, json={"org_slug": slug, "label": "Laptop"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert _details(eng, "key.issue") == [
        {"prefix": out["prefix"], "label": "Laptop", "created_by": email}]
    with eng.begin() as conn:
        assert conn.execute(text("SELECT created_by FROM llm_api_key WHERE organization_id = :o"),
                            {"o": org_id}).scalar_one() == email
    _no_part_of(out["token"], eng)


@needs_db
def test_the_key_of_a_new_customer_names_its_maker(client, eng):
    email, session = _person(eng, "admin")
    slug = f"cust-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        ensure_deployment(conn, label=BOX)
    r = client.post("/orgs/provision", headers=session, json={
        "slug": slug, "name": "Kite", "owner_email": f"o@{slug}.example",
        "deployment_label": BOX})
    assert r.status_code == 200, r.text
    key = r.json()["key"]
    assert _details(eng, "key.issue") == [{
        "prefix": key["prefix"], "label": "provisioned", "source": "provision",
        "created_by": email}]
    with eng.begin() as conn:
        assert conn.execute(text("SELECT created_by FROM llm_api_key WHERE prefix = :p"),
                            {"p": key["prefix"]}).scalar_one() == email
    _no_part_of(key["token"], eng)


@needs_db
def test_a_key_revoke_records_the_label_and_the_reason(client, eng):
    slug, _ = _org(eng)
    key = _post(client, "/keys", {"org_slug": slug, "label": "Laptop"})
    body = {"org_slug": slug, "prefix": key["prefix"]}
    _post(client, "/keys/revoke", {**body, "reason": " Lost laptop "})
    _post(client, "/keys/revoke", body)
    assert _details(eng, "key.revoke") == [
        {"prefix": key["prefix"], "revoked": True, "label": "Laptop", "reason": "Lost laptop"},
        {"prefix": key["prefix"], "revoked": False, "label": None, "reason": None}]
    _no_part_of(key["token"], eng)


#: What a person can paste in place of the prefix. The last three hold no
#: secret, and they are no exact prefix.
NOT_A_PREFIX: dict[str, Callable[[str, str, str], str]] = {
    "whole key": lambda t, p, s: t,
    "space before": lambda t, p, s: f" {t}",
    "line end after": lambda t, p, s: f"{t}\n",
    "quote before": lambda t, p, s: f'"{t}',
    "quotes around": lambda t, p, s: f"'{t}'",
    "upper case": lambda t, p, s: t.upper(),
    "bearer": lambda t, p, s: f"Bearer {t}",
    "no cc_": lambda t, p, s: t.removeprefix("cc_"),
    "secret half": lambda t, p, s: s,
    "secret behind the prefix": lambda t, p, s: f"{p} {s}",
    "hash": lambda t, p, s: hash_secret(s),
    "prefix with a space": lambda t, p, s: f"{p} ",
    "prefix with a line end": lambda t, p, s: f"{p}\n",
    "prefix in upper case": lambda t, p, s: p.upper(),
}


@needs_db
@pytest.mark.parametrize("form", NOT_A_PREFIX)
def test_a_revoke_takes_an_exact_prefix_and_records_nothing_else(client, eng, caplog, form):
    slug, _ = _org(eng)
    key = _post(client, "/keys", {"org_slug": slug, "label": "Laptop"})
    prefix, secret = split_key(key["token"])
    typed = NOT_A_PREFIX[form](key["token"], prefix, secret)
    caplog.clear()
    r = client.post("/keys/revoke", headers=KEY, json={"org_slug": slug, "prefix": typed})
    assert r.status_code == 400, r.text
    assert _rows(eng, "action = 'key.revoke'") == []
    # The use of the shared key leaves its own row, with the route only.
    for said in (r.text, caplog.text, json.dumps(_rows(eng), default=str)):
        assert secret.lower() not in said.lower()
    _no_part_of(key["token"], eng)
    # The key still works, and the exact prefix still revokes it.
    assert _post(client, "/keys/revoke", {"org_slug": slug, "prefix": prefix}) == {"revoked": True}


@pytest.mark.parametrize("env", ["live", ENV_DEPLOYMENT, ENV_DISCOUNT, ENV_SESSION, ENV_TICKET])
def test_a_reason_loses_each_key_of_ours(env):
    for _ in range(50):  # a secret is random, and it can start or end with a sign
        key = mint_key(env=env)
        secret = split_key(key.token)[1]
        for said, kept in {
            f"Leaked {key.token} in chat.": "Leaked [key] in chat.",
            f"'{key.token}'": "'[key]'",
            f"was {key.token.upper()} today": "was [key] today",
            f"Bearer {key.token}": "Bearer [key]",
            f"cut {key.token[:-20]}, sorry": "cut [key], sorry",
            f"no start {key.token[3:]}": "no start [key]",
            f"half {secret}, only": "half [key], only",
        }.items():
            assert without_keys(said) == kept


@pytest.mark.parametrize("words", [
    "They asked.", "Key cc_live_0a1b2c3d4e5f leaked", str(uuid.UUID(int=7)), "a1" * 32,
    "a-very-long-name-of-a-customer-with-many-words-in-it", "Ticket ABC-123 at example.com/a/B"])
def test_a_reason_keeps_each_other_word(words):
    assert without_keys(words) == words


@needs_db
def test_no_route_records_a_key_that_a_reason_holds(client, eng):
    """Each act of this slice that takes a reason."""
    slug, _ = _org(eng)
    key = _post(client, "/keys", {"org_slug": slug, "label": "Laptop"})
    secret = split_key(key["token"])[1]
    email, _ = _person(eng, "viewer")
    with eng.begin() as conn:
        op = conn.execute(text("SELECT id FROM operator WHERE email = :e"),
                          {"e": email}).scalar_one()
    reason = {"reason": f"Found {key['token']} and {secret}"}
    _post(client, "/keys/revoke", {"org_slug": slug, "prefix": key["prefix"], **reason})
    _post(client, "/providers/credentials/revoke", {"provider": "groq", **reason})
    r = client.patch(f"/operators/{op}", headers=KEY, json={"role": "editor", **reason})
    assert r.status_code == 200, r.text
    _post(client, "/orgs/lifecycle", {"org_slug": slug, "target": "cancelled", **reason})
    _post(client, "/orgs/lifecycle", {"org_slug": slug, "target": "deleted", **reason})
    _no_part_of(key["token"], eng)
    _post(client, "/orgs/purge", {"org_slug": slug, "confirm": slug, **reason})
    _no_part_of(key["token"], eng)
    kept = [r["detail"]["reason"] for r in _rows(eng) if r["detail"].get("reason")]
    assert kept == ["Found [key] and [key]"] * 6


#: A staff write of each kind that names a customer. The customer comes in here
#: as a whole key, so each one answers 404 with the typed text in the sentence.
WRITES_WITH_A_SLUG: dict[str, dict] = {
    "/keys/revoke": {"prefix": "cc_live_0a1b2c3d4e5f"},
    "/keys": {"label": "Laptop"},
    "/orgs/lifecycle": {"target": "suspended", "reason": "They asked"},
    "/billing/seats/count": {"plan_slug": "core", "seats": 1, "reason": "They asked"},
    "/orgs/forms/takedown": {"form_id": "f1", "reason": "They asked", "step": "asked"},
}


@needs_db
@pytest.mark.parametrize("path", WRITES_WITH_A_SLUG)
@pytest.mark.parametrize("pad", [0, 430])
def test_a_key_typed_as_the_customer_reaches_no_record(client, eng, path, pad):
    """Task 7040. The pad puts the key across the cut at 500 characters."""
    slug, _ = _org(eng)
    token = _post(client, "/keys", {"org_slug": slug, "label": "Laptop"})["token"]
    secret = split_key(token)[1]
    for typed, kept in {token: "[key]", f"Bearer {token}": "Bearer [key]",
                        secret: "[key]"}.items():
        typed, kept = f"{'x ' * (pad // 2)}{typed}", f"{'x ' * (pad // 2)}{kept}"
        r = client.post(path, headers=KEY, json={**WRITES_WITH_A_SLUG[path], "org_slug": typed})
        assert r.status_code == 404, r.text
        assert typed in r.json()["detail"], "the answer to the caller must not change"
        assert _rows(eng, "action = 'refused'")[-1]["detail"]["why"] == (
            f"no organization {kept!r}")
    _no_part_of(token, eng)


@needs_db
def test_a_key_in_the_url_of_a_refused_write_reaches_no_record(client, eng):
    _, session = _person(eng, "editor")
    token = mint_key().token
    r = client.patch(f"/operators/{token}", headers=session, json={"role": "admin"})
    assert r.status_code == 403, r.text
    [row] = _rows(eng, "action = 'refused'")
    assert row["detail"]["path"] == "/operators/[key]"
    _no_part_of(token, eng)


@needs_db
def test_no_older_door_keeps_a_key_that_a_reason_holds(client, eng):
    """Elevate, form takedown, seat count and the app door: the record, and the
    table beside it that keeps the same words."""
    slug, org_id = _org(eng)
    token = mint_key().token
    secret = split_key(token)[1]
    reason = f"Found {token} and {secret}"
    _, session = _person(eng, "admin")
    r = client.post("/operators/elevate", headers=session,
                    json={"reason": f"{reason} of priya@example.com", "reference": f"ref:{token}"})
    assert r.status_code == 200, r.text
    _post(client, "/orgs/forms/takedown", {
        "org_slug": slug, "form_id": token, "form": f"Form {secret}", "reason": reason,
        "step": "asked"})
    _post(client, "/billing/seats/count", {
        "org_slug": slug, "plan_slug": "core", "seats": 2, "reason": reason})
    _no_part_of(token, eng)
    [window] = _details(eng, "operator.elevate")
    # No purge reaches a row with no organization, so the address goes too.
    assert (window["reason"], window["reference"]) == (
        "Found [key] and [key] of [address]", "ref:[key]")
    [form] = _rows(eng, "action = 'org.form_close_asked'")
    assert form["target_id"] == "[key]"
    assert form["detail"] == {
        "form_id": "[key]", "form": "Form [key]", "reason": "Found [key] and [key]"}
    assert [d["reason"] for d in _details(eng, "seat.count")] == ["Found [key] and [key]"]
    with eng.begin() as conn:
        beside = [
            *conn.execute(text("SELECT reason FROM operator_elevation")).scalars(),
            *conn.execute(text("SELECT reference FROM operator_elevation")).scalars(),
            *conn.execute(text("SELECT reason FROM seat_grant WHERE organization_id = :o"),
                          {"o": org_id}).scalars()]
    assert "[key]" in json.dumps(beside)
    assert secret not in json.dumps(beside)


# A character whose escape in JSON ends in ``cc``, the start of a key.
@needs_db
@pytest.mark.parametrize("sign", ["\u00cc", "\u4ecc", "\U0001f4cc"])
def test_a_sign_before_the_shape_of_a_key_does_not_lose_the_record(client, eng, sign):
    slug, _ = _org(eng)
    typed = f"{sign}_live_0a1b2c3d4e5f_x"
    r = client.post("/orgs/lifecycle", headers=KEY,
                    json={"org_slug": typed, "target": "suspended", "reason": "x"})
    assert r.status_code == 404, r.text
    [row] = _rows(eng, "action = 'refused'")
    assert row["detail"]["why"] == f"no organization {typed!r}"
    _post(client, "/billing/seats/count", {
        "org_slug": slug, "plan_slug": "core", "seats": 2, "reason": typed})
    assert [d["reason"] for d in _details(eng, "seat.count")] == [typed]


@needs_db
@pytest.mark.parametrize(("path", "body"), [
    ("connect", {"secret": "x" * 30}), ("adopt", {"models": [{"id": "m"}]})])
def test_a_refusal_that_cuts_the_typed_text_keeps_no_part_of_a_secret(client, eng, path, body):
    secret = split_key(mint_key().token)[1]
    r = client.post(f"/catalog/providers/{secret}/{path}", headers=KEY, json=body)
    assert r.status_code == 400, r.text
    said = json.dumps([r["detail"] for r in _rows(eng)])
    assert secret[:20] not in said and "Metorite has no provider '[key]'" in said


@needs_db
def test_a_refusal_of_a_model_or_a_criterion_keeps_no_part_of_a_secret(client, eng):
    """Two more doors that cut the typed text."""
    secret = split_key(mint_key().token)[1]
    for path, body, want in (
        ("/catalog/providers/deepseek/adopt", {"models": [{"id": secret}]}, "'[key]' is not in"),
        ("/catalog/decide/try", {"state": "s", "questions": {"q": {
            "type": "choice", "instructions": "i", "criteria": {secret: "x" * 4001}}}},
         "criterion '[key]' takes at most"),
    ):
        r = client.post(path, headers=KEY, json=body)
        assert r.status_code == 400, r.text
        assert want in _rows(eng, "action = 'refused'")[-1]["detail"]["why"]
    assert secret[:20] not in json.dumps([r["detail"] for r in _rows(eng)])


@needs_db
def test_the_secret_half_in_a_label_a_note_or_a_reference_reaches_no_record(client, eng):
    slug, _ = _org(eng)
    token = mint_key().token
    secret = split_key(token)[1]
    said = f"was {secret} once"
    with eng.begin() as conn:
        plan = conn.execute(text(
            "SELECT slug FROM plan_catalog WHERE active ORDER BY slug LIMIT 1")).scalar_one()
    _post(client, "/orgs/forms/takedown", {
        "org_slug": slug, "form_id": secret, "reason": "They asked", "step": "asked"})
    made = _post(client, "/keys", {"org_slug": slug, "label": said})
    # The key row keeps the label as typed, and the revoke reads it back.
    _post(client, "/keys/revoke", {"org_slug": slug, "prefix": made["prefix"]})
    _post(client, "/credits/grant", {
        "org_slug": slug, "credits": "1", "reason": "adjustment", "ref": said})
    _post(client, "/billing/subscriptions/activate", {
        "org_slug": slug, "plan_slug": plan, "seats": 1, "reference": said, "note": said})
    _no_part_of(token, eng)
    kept = "was [key] once"
    assert [d["label"] for a in ("key.issue", "key.revoke") for d in _details(eng, a)] == [
        kept, kept]
    assert [d["reference"] for d in _details(eng, "credits.grant")] == [kept]
    [paid] = _details(eng, "subscription.activate_manual")
    assert (paid["reference"], paid["note"]) == (kept, kept)


@needs_db
def test_the_writer_removes_a_whole_key_from_each_field(eng):
    """A field that no person types loses a whole key only, because a long model
    name can look like the secret half alone."""
    token = mint_key().token
    model = "Meta-Llama-4-Maverick-17B-128E-Instruct-FP8-Turbo"
    prefix, secret = split_key(token)
    with eng.begin() as conn:
        write_audit(
            conn, None, "seed",
            {"label": f"a\n{token}\n\"b\"", "deep": [{"x": token}], "model": model,
             "prefix": prefix},
            actor=Actor("system", "system"), target_id=f"{'x' * 480}{token}")
        write_audit(conn, None, "seed2", {}, actor=Actor("system", "system"), target_id=model)
        write_audit(
            conn, None, "seed3",
            {"name": secret, "previous_name": secret, "description": secret,
             "reason": {"words": [secret]}, token: 1},
            # The cut at 512 leaves 22 characters of the key.
            actor=Actor("system", "system"), target_id=f"{'x' * 490}{token}")
    # One transaction gives both rows one time, so read each by its name.
    [first], [second] = _rows(eng, "action = 'seed'"), _rows(eng, "action = 'seed2'")
    assert first["detail"] == {
        "label": 'a\n[key]\n"b"', "deep": [{"x": "[key]"}], "model": model, "prefix": prefix}
    assert first["target_id"] == f"{'x' * 480}[key]"
    assert second["target_id"] == model
    [third] = _rows(eng, "action = 'seed3'")
    assert third["detail"] == {
        "name": "[key]", "previous_name": "[key]", "description": "[key]",
        "reason": {"words": ["[key]"]}, "[key]": 1}
    assert third["target_id"] == f"{'x' * 490}[key]"
    _no_part_of(token, eng)


@needs_db
def test_a_vendor_key_records_the_old_label_and_never_the_key(client, eng, monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", "example-" * 5)
    monkeypatch.setattr(key_check, "check",
                        lambda *_a: key_check.KeyResult(ok=True, status=200, said="", live=None))
    slug, _ = _org(eng)
    planted = ["one-" * 6, "two-" * 6, "six-" * 6]
    for secret, label in zip(planted, ("May", "June", "June"), strict=True):
        _post(client, "/providers/credentials",
              {"provider": "groq", "secret": secret, "label": label, "org_slug": slug})
    first, second, third = _sides(eng, "provider.credential.install")
    assert (first[0]["label"], first[1]["label"]) == (None, "May")
    assert (second[0]["label"], second[1]["label"]) == ("May", "June")
    # A new key under the same label is a change, and only the row tells it.
    assert third[0].keys() == third[1].keys() == {"credential_id"} and third[2] is None

    body = {"provider": "groq", "org_slug": slug}
    _post(client, "/providers/credentials/revoke", {**body, "reason": " Leaked "})
    _post(client, "/providers/credentials/revoke", body)
    assert _details(eng, "provider.credential.revoke") == [
        {"provider": "groq", "revoked": 1, "label": "June", "reason": "Leaked"},
        {"provider": "groq", "revoked": 0, "label": None, "reason": None}]
    said = json.dumps([r["detail"] for r in _rows(eng)])
    with eng.begin() as conn:
        sealed = conn.execute(text("SELECT secret_enc::text FROM provider_credential")).scalars()
        assert not [s for s in [*planted, *sealed] if s in said]


@needs_db
def test_the_reason_for_a_shared_vendor_key_holds_no_address(client, eng):
    """That row names no organization, so no purge ever reads it."""
    _post(client, "/providers/credentials/revoke",
          {"provider": "groq", "reason": "priya@example.com left"})
    assert [d["reason"] for d in _details(eng, "provider.credential.revoke")] == ["[address] left"]


@needs_db
def test_an_operator_change_records_the_old_role_and_the_old_state(client, eng):
    email, _ = _person(eng, "viewer")
    with eng.begin() as conn:
        op = conn.execute(text("SELECT id FROM operator WHERE email = :e"),
                          {"e": email}).scalar_one()
    for body in ({"role": "editor", "reason": " For priya@example.com "}, {"role": "editor"},
                 {"status": "deactivated"}):
        r = client.patch(f"/operators/{op}", headers=KEY, json=body)
        assert r.status_code == 200, r.text
    assert _sides(eng, "operator.update") == [
        ({"role": "viewer"}, {"role": "editor"}, None), NO_CHANGE,
        ({"status": "active"}, {"status": "deactivated"}, None)]
    assert [d["reason"] for d in _details(eng, "operator.update")] == [
        "For [address]", None, None]


@needs_db
def test_two_operator_changes_at_once_each_record_the_true_old_role(eng):
    """Without the row lock, the late change reads the role before the first ends."""
    email, _ = _person(eng, "viewer")
    with eng.begin() as conn:
        op = str(conn.execute(text("SELECT id FROM operator WHERE email = :e"),
                              {"e": email}).scalar_one())
    _behind(
        eng, "UPDATE operator SET role = 'editor' WHERE email = :e",
        lambda: console.patch_operator(op, console.OperatorPatchRequest(role="admin"), STAFF),
        e=email)
    assert _sides(eng, "operator.update") == [({"role": "editor"}, {"role": "admin"}, None)]


@needs_db
@pytest.mark.parametrize(("path", "body"), [
    ("/orgs/lifecycle", {"target": "suspended"}), ("/orgs/purge", {"confirm": "x"}),
    ("/keys/revoke", {"prefix": "p"}), ("/providers/credentials/revoke", {"provider": "groq"})])
def test_a_reason_has_a_limit(client, eng, path, body):
    slug, _ = _org(eng)
    r = client.post(path, headers=KEY, json={"org_slug": slug, **body, "reason": "x" * 501})
    assert r.status_code == 422, r.text


@needs_db
def test_the_deployment_key_tool_records_each_write_and_no_token(eng):
    from io import StringIO

    from customer_console import deployment_keys

    def run(*argv: str) -> str:
        out = StringIO()
        assert deployment_keys.main(list(argv), out=out, err=StringIO(), engine=eng) == 0
        return out.getvalue().strip()

    one, two = (f"box-{uuid.uuid4().hex[:8]}" for _ in range(2))
    planted = "abc123" * 6
    register = ("register", "--deployment-label", one,
                "--base-url", f"https://box.example/?token={planted}")
    assert (run(*register), run(*register)) == ("created", "present")
    token = run("mint", "--deployment-label", two, "--base-url", "https://two.example",
                "--capabilities", "resolve", "--label", "Two", "--created-by", "Asha")
    prefix = "_".join(token.split("_")[:3])  # the secret can hold an underscore too
    run("grant", "--prefix", prefix, "--capabilities", "serve,resolve")

    rows = _rows(eng)
    assert {(r["actor"], r["actor_kind"], r["organization_id"]) for r in rows} == {
        ("system:deployment-keys", "system", None)}
    # The second `register` found the box, so it wrote nothing.
    assert [(r["action"], r["target_kind"]) for r in rows if r["detail"].get("label") == one] == [
        ("deployment.register", "deployment")]
    by_action = {r["action"]: r for r in rows if r["detail"].get("label") != one}
    assert len(rows) == 4 and by_action.keys() == {
        "deployment.register", "deployment_key.mint", "deployment_key.grant"}
    mint = by_action["deployment_key.mint"]
    assert (mint["target_kind"], mint["target_id"]) == ("deployment_key", prefix)
    assert mint["detail"] == {
        "prefix": prefix, "label": "Two", "deployment": two, "app": None,
        "deployment_id": by_action["deployment.register"]["target_id"],
        "capabilities": ["resolve"], "created_by": "Asha"}
    grant = by_action["deployment_key.grant"]
    assert (grant["target_kind"], grant["target_id"]) == ("deployment_key", prefix)
    assert (grant["detail"]["old"], grant["detail"]["new"]) == (
        {"capabilities": ["resolve"]}, {"capabilities": ["resolve", "serve"]})
    _no_part_of(token, eng)
    assert planted not in json.dumps([r["detail"] for r in rows])


def test_this_suite_is_on_the_must_run_list():
    assert "tests/unit/test_operator_record.py" in r8_lists.must_run()
