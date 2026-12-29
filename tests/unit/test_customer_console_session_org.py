"""Task 7058: the Console compares its organization with the one of the box.

Spec: ``project-docs/specs/customer_console.md`` CP-2b, the notes of 2026-12-29.

Customer A removes a person. The removal does not reach the Console, because
that mirror is best effort. The Console still reads ``active`` in A. The person
works in B now, and each AI call and admin write of theirs lands in A.

R8: the case is a join over four tables, so it runs on a real Postgres.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
    uv run pytest tests/unit/test_customer_console_session_org.py
"""
from __future__ import annotations

import os
import uuid

import pytest

pytest.importorskip("fastapi")

from customer_console import auth
from customer_console.auth import SESSION_ORG_FLAG, session_org_refuses
from customer_console.main import app
from customer_console.store import REMOVED_ROW_YIELDS_FLAG
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
needs_db = pytest.mark.skipif(
    not _URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset. R8 requires a REAL Postgres.")

OP = {"Authorization": "Bearer test-operator-token"}
BOX = "session-org-suite-box"
STEP = {"request_id": "r-1", "kind": "code", "budget_s": 5}


@pytest.fixture(scope="module")
def db():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        ensure_deployment(conn, label=BOX)
    yield eng
    eng.dispose()


@pytest.fixture
def client(monkeypatch, db):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.delenv(SESSION_ORG_FLAG, raising=False)
    with db.begin() as conn:
        ensure_deployment(conn, label=BOX)
    return TestClient(app)


@pytest.fixture
def key(db):
    with db.begin() as conn:
        box = conn.execute(text("SELECT id FROM deployment WHERE label = :l"),
                           {"l": BOX}).scalar_one()
        return mint_deployment_key(
            conn, deployment_id=str(box),
            capabilities=["serve", "member_admin", "sandbox_meter"])


def _org(client) -> dict:
    slug = f"so-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": owner, "core_seats": 3,
        "deployment_label": BOX})
    assert r.status_code == 200, r.text
    return {"slug": slug, "owner": owner, "id": r.json()["organization_id"]}


@pytest.fixture
def two_planes(client, key):
    """``(a, b, person)``: *person* is active in A here, and works in B.

    The two planes hold different rows for this person.
    """
    a, b = _org(client), _org(client)
    person = a["owner"]
    r = client.post("/registry/members", headers={"Authorization": f"Bearer {key}"},
                    json={"member_email": person, "actor_email": b["owner"]})
    assert r.status_code == 200, r.text
    return a, b, person


def _ai(key, member, session_org=None):
    return auth.organization_from_key_or_deployment(
        request=None,  # type: ignore[arg-type]
        authorization=f"Bearer {key}", x_cc_member=member,
        x_cc_member_proven="1", x_cc_session_org=session_org)


def _add(client, key, actor, session_org=None):
    headers = {"Authorization": f"Bearer {key}"}
    if session_org is not None:
        headers["X-CC-Session-Org"] = session_org
    who = f"new-{uuid.uuid4().hex[:6]}@x.example"
    return who, client.post("/registry/members", headers=headers,
                            json={"member_email": who, "actor_email": actor})


def _is_in(db, org, email) -> bool:
    with db.begin() as conn:
        return conn.execute(text(
            "SELECT 1 FROM org_membership m JOIN user_identity u ON u.id = m.user_identity_id "
            "WHERE m.organization_id = CAST(:o AS UUID) AND u.email = :e"),
            {"o": org["id"], "e": email}).first() is not None


def _lines(caplog) -> list[dict]:
    """The values that a person reads in the journal, so from the TEXT.

    The service has no log formatter. A value in ``extra`` never reaches the box.
    """
    return [dict(pair.split("=", 1) for pair in text.split()[1:])
            for text in (r.getMessage() for r in caplog.records)
            if text.startswith("deployment_key.session_org_mismatch ")]


@needs_db
class TestThePersonHasARowThere:
    def test_with_no_header_the_console_decides_alone(self, client, key, two_planes):
        """An old box sends no header."""
        a, _, person = two_planes
        assert _ai(key, person).organization_id == a["id"]

    @pytest.mark.parametrize("flag", ["", "1"])
    def test_an_ai_call_is_refused(self, client, key, two_planes, monkeypatch, flag):
        a, b, person = two_planes
        monkeypatch.setenv(SESSION_ORG_FLAG, flag)
        with pytest.raises(HTTPException) as refusal:
            _ai(key, person, b["slug"])
        assert refusal.value.status_code == 409
        # The refusal names neither customer.
        for org in (a, b):
            assert org["slug"] not in refusal.value.detail and org["id"] not in refusal.value.detail

    def test_an_admin_write_is_refused_too(self, client, db, key, two_planes):
        a, b, person = two_planes
        who, r = _add(client, key, person, b["slug"])
        assert r.status_code == 409, r.text
        assert not _is_in(db, a, who) and not _is_in(db, b, who)

    def test_a_sandbox_step_is_refused_too(self, client, key, two_planes):
        _, b, person = two_planes
        r = client.post("/sandbox/steps/admit", json=STEP, headers={
            "Authorization": f"Bearer {key}", "X-CC-Member": person,
            "X-CC-Member-Proven": "1", "X-CC-Session-Org": b["slug"]})
        assert r.status_code == 409, r.text

    def test_the_log_names_no_person_and_repeats_no_header(self, client, key, two_planes, caplog):
        a, b, person = two_planes
        with caplog.at_level("WARNING"), pytest.raises(HTTPException):
            _ai(key, person, b["slug"])
        [line] = _lines(caplog)
        assert (line["door"], line["known"], line["refused"]) == ("ai", "true", "true")
        assert line["organization_id"] == a["id"]
        assert person not in caplog.text and b["slug"] not in caplog.text


@needs_db
class TestAnOrganizationWhereThePersonHasNoRow:
    """One organization can have two slugs."""

    def test_with_the_flag_off_it_only_logs(self, client, db, key, caplog):
        a, b = _org(client), _org(client)
        with caplog.at_level("WARNING"):
            assert _ai(key, a["owner"], b["slug"]).organization_id == a["id"]
            who, r = _add(client, key, a["owner"], "no-such-org")
        assert r.status_code == 200 and _is_in(db, a, who)
        assert [(x["door"], x["known"], x["refused"]) for x in _lines(caplog)] == [
            ("ai", "false", "false"), ("member", "false", "false")]

    def test_a_row_on_another_box_is_not_told_to_this_box(self, db, key, two_planes, caplog):
        """A 409 here would say to this box that the person is a member there."""
        a, b, person = two_planes
        with db.begin() as conn:
            other = ensure_deployment(conn, label=f"{BOX}-other")
            moved = conn.execute(text(
                "UPDATE org_placement SET deployment_id = :d WHERE organization_id = :o"),
                {"d": other, "o": b["id"]})
            assert moved.rowcount == 1
        with caplog.at_level("WARNING"):
            assert _ai(key, person, b["slug"]).organization_id == a["id"]
        assert [x["known"] for x in _lines(caplog)] == ["false"]

    def test_with_the_flag_on_it_is_409(self, client, db, key, monkeypatch):
        a, b = _org(client), _org(client)
        monkeypatch.setenv(SESSION_ORG_FLAG, "1")
        with pytest.raises(HTTPException) as refusal:
            _ai(key, a["owner"], b["slug"])
        assert refusal.value.status_code == 409
        who, r = _add(client, key, a["owner"], b["slug"])
        assert r.status_code == 409 and not _is_in(db, a, who)


@needs_db
class TestAPersonWhoLeft:
    """Task 7079. *person* left A here, and B has them."""

    @pytest.fixture
    def left(self, db, two_planes, monkeypatch):
        monkeypatch.setenv(REMOVED_ROW_YIELDS_FLAG, "1")
        a, b, person = two_planes
        with db.begin() as conn:
            for org, status in ((a, "removed"), (b, "active")):
                conn.execute(text(
                    "UPDATE org_membership m SET status = :s, joined_at = now() "
                    "FROM user_identity u WHERE u.id = m.user_identity_id "
                    "AND u.email = :e AND m.organization_id = CAST(:o AS UUID)"),
                    {"s": status, "e": person, "o": org["id"]})
        return a, b, person

    def test_an_ai_call_goes_to_the_organization_of_the_session(self, key, left):
        _, b, person = left
        assert _ai(key, person, b["slug"]).organization_id == b["id"]

    @pytest.mark.parametrize("named", [None, "a", "no-such-org"])
    def test_an_ai_call_is_refused_when_the_session_does_not_say_so(self, key, left, named):
        a, _, person = left
        with pytest.raises(HTTPException) as refusal:
            _ai(key, person, a["slug"] if named == "a" else named)
        assert refusal.value.status_code == 409

    def test_the_flag_off_changes_nothing(self, key, left, monkeypatch):
        _, b, person = left
        monkeypatch.delenv(REMOVED_ROW_YIELDS_FLAG)
        with pytest.raises(HTTPException) as refusal:
            _ai(key, person, b["slug"])
        assert refusal.value.status_code == 409


@needs_db
class TestTheHeaderNeverSelects:
    """R11. It can stop a call, and it can choose nothing."""

    @pytest.mark.parametrize("flag", ["", "1"])
    def test_the_same_organization_passes(self, client, key, monkeypatch, caplog, flag):
        monkeypatch.setenv(SESSION_ORG_FLAG, flag)
        a = _org(client)
        for said in (None, "", "  ", a["slug"], f" {a['slug'].upper()} "):
            assert _ai(key, a["owner"], said).organization_id == a["id"]
        assert not _lines(caplog)

    @pytest.mark.parametrize("flag", ["", "1"])
    def test_it_does_not_choose_between_two_organizations(
        self, client, db, key, two_planes, monkeypatch, flag
    ):
        a, b, person = two_planes
        monkeypatch.setenv(SESSION_ORG_FLAG, flag)
        with db.begin() as conn:
            conn.execute(text(
                "UPDATE org_membership m SET status = 'active', joined_at = now() "
                "FROM user_identity u WHERE u.id = m.user_identity_id "
                "AND u.email = :e AND m.organization_id = CAST(:o AS UUID)"),
                {"e": person, "o": b["id"]})
        for said in (a["slug"], b["slug"]):
            with pytest.raises(HTTPException) as refusal:
                _ai(key, person, said)
            assert "more than one" in refusal.value.detail

    @pytest.mark.parametrize("flag", ["", "1"])
    def test_a_stranger_gets_the_same_403_with_it(self, client, key, monkeypatch, flag):
        monkeypatch.setenv(SESSION_ORG_FLAG, flag)
        b = _org(client)
        with pytest.raises(HTTPException) as refusal:
            _ai(key, f"ghost-{uuid.uuid4().hex}@x.example", b["slug"])
        assert refusal.value.status_code == 403
        assert refusal.value.detail == "no organization for this member"


def test_the_flag_is_off_by_default():
    assert not session_org_refuses({})
    assert not session_org_refuses({SESSION_ORG_FLAG: "0"})
    assert session_org_refuses({SESSION_ORG_FLAG: "1"})


def test_the_database_suite_is_in_the_must_run_list():
    assert "tests/unit/test_customer_console_session_org.py" in r8_lists.must_run()
