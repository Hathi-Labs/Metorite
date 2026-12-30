"""SGN-4b: the Console door for a join by domain, on a REAL Postgres (R8).

Spec: ``project-docs/specs/signin_and_joining.md`` §4.4 ·
``customer_console.md`` "The join by domain".

The door is the ONE door where a deployment key names an organization. The
bound is the placement, so each refusal here is a statement about real rows:
the ``ON CONFLICT`` arm, the CITEXT identity and the unique membership row.
A fake would agree with a door that re-admits a removed person.

The parts that need no database are in ``test_console_domain_join.py``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_console_domain_join_r8.py
"""
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

pytest.importorskip("fastapi")

from customer_console import main, store
from customer_console.auth import (
    DOMAIN_JOIN_CAPABILITY,
    MEMBER_ADMIN_CAPABILITY,
)
from customer_console.deployment_keys import KNOWN_CAPABILITIES
from customer_console.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}
BOX = "domain-join-suite-box"
OTHER_BOX = "domain-join-suite-other-box"
PATH = "/registry/members/domain-join"
UNKNOWN = {"detail": {"reason": "unknown_org"}}


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def boxes(db) -> dict[str, str]:
    with db.begin() as c:
        return {label: ensure_deployment(c, label=label) for label in (BOX, OTHER_BOX)}


@pytest.fixture
def client(monkeypatch, boxes):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    return TestClient(app)


@pytest.fixture
def key(db, boxes) -> str:
    """A key of THIS box that holds ``domain_join`` and nothing else."""
    return _key(db, boxes[BOX], [DOMAIN_JOIN_CAPABILITY])


def _key(db, deployment_id: str, capabilities: list[str]) -> str:
    with db.begin() as c:
        return mint_deployment_key(c, deployment_id=deployment_id, capabilities=capabilities)


def _org(client, *, box: str = BOX) -> dict[str, str]:
    slug = f"sgn4b-{uuid.uuid4().hex[:8]}"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": f"owner@{slug}.example",
        "core_seats": 3, "deployment_label": box,
    })
    assert r.status_code == 200, r.text
    return {"slug": slug, "id": r.json()["organization_id"], "owner": f"owner@{slug}.example"}


def _who(tag: str = "joiner") -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@x.example"


def _join(client, key: str, org_slug: str, email: str, **extra):
    return client.post(
        PATH,
        headers={"Authorization": f"Bearer {key}"},
        json={"org_slug": org_slug, "member_email": email, **extra},
    )


def _rows(db, org_id: str, email: str) -> list[tuple]:
    """Each membership row of one address in one org, as (status, role, seat_tier)."""
    with db.begin() as c:
        return [tuple(r) for r in c.execute(
            text(
                "SELECT m.status, m.role, m.seat_tier FROM org_membership m "
                "JOIN user_identity ui ON ui.id = m.user_identity_id "
                "WHERE m.organization_id = :o AND ui.email = :e"
            ),
            {"o": org_id, "e": email},
        )]


def _hold(db, org_id: str, email: str, status: str) -> None:
    """Build the world: this person already has a row with *status*."""
    with db.begin() as c:
        who = store.ensure_identity(c, email=email)
        c.execute(
            text(
                "INSERT INTO org_membership (organization_id, user_identity_id, status) "
                "VALUES (:o, :i, :s)"
            ),
            {"o": org_id, "i": who, "s": status},
        )


def _count(db, sql: str, **params) -> int:
    with db.begin() as c:
        return int(c.execute(text(sql), params).scalar_one())


def _identities(db, email: str) -> int:
    return _count(db, "SELECT count(*) FROM user_identity WHERE email = :e", e=email)


def _audits(db, org_id: str) -> list[tuple]:
    with db.begin() as c:
        return [tuple(r) for r in c.execute(
            text(
                "SELECT actor, actor_kind, action, target_kind, target_id, detail "
                "FROM control_audit "
                "WHERE organization_id = :o AND action LIKE 'member.%' ORDER BY created_at"
            ),
            {"o": org_id},
        )]


def _lifecycle(client, slug: str, *targets: str) -> None:
    for target in targets:
        r = client.post("/orgs/lifecycle", headers=OP, json={
            "org_slug": slug, "target": target, "reason": "a test"})
        assert r.status_code == 200, r.text


# ── The key ──────────────────────────────────────────────────────────────────


class TestTheKey:
    def test_a_member_admin_key_is_403(self, client, db, boxes):
        org, who = _org(client), _who()
        r = _join(client, _key(db, boxes[BOX], [MEMBER_ADMIN_CAPABILITY]), org["slug"], who)
        assert r.status_code == 403, r.text
        assert DOMAIN_JOIN_CAPABILITY in r.json()["detail"]
        assert _identities(db, who) == 0

    def test_every_other_capability_together_is_403(self, client, db, boxes):
        others = sorted(KNOWN_CAPABILITIES - {DOMAIN_JOIN_CAPABILITY})
        r = _join(client, _key(db, boxes[BOX], others), _org(client)["slug"], _who())
        assert r.status_code == 403, r.text

    def test_a_key_minted_with_no_named_set_is_403(self, client, db, boxes):
        """The column default does not hold the capability."""
        with db.begin() as c:
            plain = mint_deployment_key(c, deployment_id=boxes[BOX])
        assert _join(client, plain, _org(client)["slug"], _who()).status_code == 403

    def test_the_join_key_opens_no_other_member_door(self, client, key):
        org = _org(client)
        r = client.post(
            "/registry/members",
            headers={"Authorization": f"Bearer {key}"},
            json={"member_email": _who(), "actor_email": org["owner"]},
        )
        assert r.status_code == 403, r.text

    def test_the_operator_is_403_and_writes_nothing(self, client, db):
        org, who = _org(client), _who()
        r = client.post(PATH, headers=OP, json={"org_slug": org["slug"], "member_email": who})
        assert r.status_code == 403, r.text
        assert _identities(db, who) == 0

    @pytest.mark.parametrize("role", ["viewer", "editor", "admin"])
    def test_a_signed_in_operator_reads_the_sentence_and_gains_nothing(
        self, client, db, role
    ):
        from tests.unit.test_customer_console_member_write import _staff_session

        org, who = _org(client), _who()
        token, _staff = _staff_session(db, role=role)
        r = _join(client, token, org["slug"], who)
        assert r.status_code == 403, r.text
        assert "an operator does not join for a person" in r.json()["detail"]
        assert _identities(db, who) == 0

    def test_no_credential_is_401(self, client):
        r = client.post(PATH, json={"org_slug": "x", "member_email": _who()})
        assert r.status_code == 401, r.text


# ── The org is on the box of the key ─────────────────────────────────────────


class TestThePlacementIsTheBound:
    def test_unknown_and_elsewhere_are_one_answer(self, client, db, key):
        elsewhere, who = _org(client, box=OTHER_BOX), _who()
        other = _join(client, key, elsewhere["slug"], who)
        nobody = _join(client, key, f"no-such-{uuid.uuid4().hex[:8]}", who)
        assert other.status_code == nobody.status_code == 404
        assert other.content == nobody.content
        assert other.json() == UNKNOWN
        assert _rows(db, elsewhere["id"], who) == []
        assert _identities(db, who) == 0

    def test_unknown_and_elsewhere_run_the_same_statements(self, client, key):
        """The same path, so neither the time nor a lock tells them apart."""
        elsewhere = _org(client, box=OTHER_BOX)
        seen: list[str] = []

        def _note(_conn, _cur, statement, _params, _ctx, _many):
            seen.append(statement)

        engine = main.get_engine()
        event.listen(engine, "before_cursor_execute", _note)
        try:
            _join(client, key, elsewhere["slug"], _who())
            other = list(seen)
            seen.clear()
            _join(client, key, f"no-such-{uuid.uuid4().hex[:8]}", _who())
        finally:
            event.remove(engine, "before_cursor_execute", _note)
        assert any("org_placement" in s for s in other)
        assert seen == other

    def test_a_suspended_org_elsewhere_is_not_told_apart(self, client, key):
        """The placement is asked BEFORE the lifecycle, or the 403 is an oracle."""
        elsewhere = _org(client, box=OTHER_BOX)
        _lifecycle(client, elsewhere["slug"], "suspended")
        r = _join(client, key, elsewhere["slug"], _who())
        assert (r.status_code, r.json()) == (404, UNKNOWN)

    def test_a_removed_person_elsewhere_is_not_told_apart(self, client, db, key):
        elsewhere, who = _org(client, box=OTHER_BOX), _who()
        _hold(db, elsewhere["id"], who, "removed")
        r = _join(client, key, elsewhere["slug"], who)
        assert (r.status_code, r.json()) == (404, UNKNOWN)

    def test_the_current_placement_decides_not_the_first(self, client, db, boxes, key):
        org = _org(client)
        assert _join(client, key, org["slug"], _who()).status_code == 200
        with db.begin() as c:
            c.execute(
                text("UPDATE org_placement SET deployment_id = :d WHERE organization_id = :o"),
                {"d": boxes[OTHER_BOX], "o": org["id"]},
            )
        r = _join(client, key, org["slug"], _who())
        assert (r.status_code, r.json()) == (404, UNKNOWN)

    def test_an_org_with_no_placement_is_unknown(self, client, db, key):
        org = _org(client)
        with db.begin() as c:
            c.execute(
                text("DELETE FROM org_placement WHERE organization_id = :o"), {"o": org["id"]}
            )
        r = _join(client, key, org["slug"], _who())
        assert (r.status_code, r.json()) == (404, UNKNOWN)

    @pytest.mark.parametrize(
        "path", [("suspended",), ("cancelled",), ("cancelled", "deleted")]
    )
    def test_a_locked_org_is_403_and_does_not_grow(self, client, db, key, path):
        org, who = _org(client), _who()
        _lifecycle(client, org["slug"], *path)
        r = _join(client, key, org["slug"], who)
        assert r.status_code == 403, r.text
        assert r.json() == {"detail": {"reason": "org_locked"}}
        assert _rows(db, org["id"], who) == []
        assert _identities(db, who) == 0


# ── What the door writes ─────────────────────────────────────────────────────


class TestTheWrite:
    def test_a_join_is_invited_with_the_default_role_and_no_seat(self, client, db, key):
        org, who = _org(client), _who()
        seats = "SELECT count(*) FROM seat_assignment WHERE organization_id = :o"
        before = _count(db, seats, o=org["id"])
        r = _join(client, key, org["slug"], who)
        assert r.status_code == 200, r.text
        assert r.json() == {"outcome": "added", "status": "invited"}
        assert _rows(db, org["id"], who) == [("invited", "member", None)]
        assert _count(db, seats, o=org["id"]) == before

    @pytest.mark.parametrize("field", ["role", "status", "actor", "actor_email", "seat_tier"])
    def test_an_extra_field_is_422_and_writes_nothing(self, client, db, key, field):
        org, who = _org(client), _who()
        r = _join(client, key, org["slug"], who, **{field: "owner"})
        assert r.status_code == 422, r.text
        assert _identities(db, who) == 0

    @pytest.mark.parametrize("bad", ["", "nobody", " a@x.example", "a@x.example ", "a@b@c"])
    def test_a_text_that_is_not_one_address_is_422(self, client, key, bad):
        assert _join(client, key, _org(client)["slug"], bad).status_code == 422

    @pytest.mark.parametrize("code", [
        0x00, 0x07, 0x7F, 0x85, 0x09, 0x0A, 0xA0, 0x3000,  # control and white space
        0xAD, 0x200B, 0x200D, 0x200E, 0x202E, 0x2060, 0xFEFF,  # zero width and format
        0x034F, 0x3164, 0xFE0F,  # ignored on the screen, but not of the format class
    ])
    def test_an_unseen_character_is_422_and_writes_nothing(self, client, db, key, code):
        """A NUL was a 500. The others make a second person who looks like the first."""
        org, unseen = _org(client), chr(code)
        everybody = "SELECT count(*) FROM org_membership WHERE organization_id = :o"
        before = _count(db, everybody, o=org["id"])
        local, domain = _who().split("@")
        for bad in (f"{local}{unseen}@{domain}", f"{local}@{domain}{unseen}"):
            r = _join(client, key, org["slug"], bad)
            assert r.status_code == 422, r.text
        assert _join(client, key, org["slug"] + unseen, _who()).status_code == 422
        assert _count(db, everybody, o=org["id"]) == before

    def test_an_address_in_another_script_still_joins(self, client, key):
        assert _join(client, key, _org(client)["slug"], f"जया.é{_who()}").status_code == 200

    @pytest.mark.parametrize("held", ["invited", "active"])
    def test_a_member_already_is_a_success_that_writes_nothing(self, client, db, key, held):
        org, who = _org(client), _who()
        _hold(db, org["id"], who, held)
        versions = text(
            "SELECT m.xmin::text, ui.xmin::text FROM org_membership m "
            "JOIN user_identity ui ON ui.id = m.user_identity_id "
            "WHERE m.organization_id = :o AND ui.email = :e"
        )
        with db.begin() as c:
            before = c.execute(versions, {"o": org["id"], "e": who}).one()
        r = _join(client, key, org["slug"], who.upper())
        assert r.status_code == 200, r.text
        assert r.json() == {"outcome": "already", "status": held}
        with db.begin() as c:
            assert c.execute(versions, {"o": org["id"], "e": who}).one() == before
        assert _audits(db, org["id"]) == []

    @pytest.mark.parametrize("held", ["removed", "suspended"])
    def test_a_removed_or_suspended_person_stays_out(self, client, db, key, held):
        """🔴 The invite door moves ``removed`` back to ``invited``. This must not."""
        org, who = _org(client), _who()
        _hold(db, org["id"], who, held)
        for _ in range(2):
            r = _join(client, key, org["slug"], who.upper())
            assert r.status_code == 409, r.text
            assert r.json() == {"detail": {"reason": f"member_{held}"}}
        assert [row[0] for row in _rows(db, org["id"], who)] == [held]
        assert _audits(db, org["id"]) == []

    @pytest.mark.parametrize("held", ["removed", "suspended"])
    def test_the_write_itself_never_reinstates(self, client, db, held):
        """The guard of a remove that commits between the read and the write."""
        org, who = _org(client), _who()
        _hold(db, org["id"], who, held)
        with db.begin() as c:
            identity = store.identity_id_for_email(c, email=who)
            assert store.add_invited_member(
                c, org_id=org["id"], identity_id=identity, reinstate=False
            ) == (False, held)
        assert [row[0] for row in _rows(db, org["id"], who)] == [held]

    def test_a_remove_between_the_read_and_the_write_is_refused(
        self, client, db, key, monkeypatch
    ):
        """The door reads "no row". Then the person is added and removed."""
        org, who = _org(client), _who()
        real = store.ensure_identity

        def _late(conn, *, email, display_name=None):
            monkeypatch.setattr(store, "ensure_identity", real)
            _hold(db, org["id"], who, "removed")
            return real(conn, email=email, display_name=display_name)

        monkeypatch.setattr(store, "ensure_identity", _late)
        r = _join(client, key, org["slug"], who)
        assert (r.status_code, r.json()) == (409, {"detail": {"reason": "member_removed"}})
        assert [row[0] for row in _rows(db, org["id"], who)] == ["removed"]

    def test_parallel_presses_make_one_row(self, client, db, key):
        org, who, n = _org(client), _who(), 6
        gate = Barrier(n)

        def _press(_):
            gate.wait(timeout=30)
            return _join(client, key, org["slug"], who)

        with ThreadPoolExecutor(n) as pool:
            answers = list(pool.map(_press, range(n)))
        assert [a.status_code for a in answers] == [200] * n
        assert sorted(a.json()["outcome"] for a in answers) == ["added"] + ["already"] * (n - 1)
        assert len(_rows(db, org["id"], who)) == 1
        assert len(_audits(db, org["id"])) == 1


# ── A plus tag is not a second person ────────────────────────────────────────


class TestAPlusTagDoesNotGetRoundARemoval:
    @pytest.mark.parametrize("status", ["removed", "suspended"])
    @pytest.mark.parametrize("held, joins", [
        ("{n}@x.example", "{n}+1@x.example"),
        ("{n}+1@x.example", "{n}@x.example"),
        ("{n}+1@x.example", "{n}+2@x.example"),
        ("{n}+1@x.example", "{n}+@x.example"),
        ("{n}@x.example", "{n}+1+2@x.example"),
        ("{n}+Tag@X.example", "{N}@x.Example"),
        ("{N}@X.EXAMPLE", "{n}+a@x.example"),
    ])
    def test_the_same_mailbox_is_refused(self, client, db, key, held, joins, status):
        org, n = _org(client), f"ada{uuid.uuid4().hex[:8]}"
        held, joins = (t.format(n=n, N=n.upper()) for t in (held, joins))
        _hold(db, org["id"], held, status)
        r = _join(client, key, org["slug"], joins)
        assert (r.status_code, r.json()) == (409, {"detail": {"reason": f"member_{status}"}})
        assert _rows(db, org["id"], joins) == []
        assert _identities(db, joins) == 0

    @pytest.mark.parametrize("held, joins", [
        ("{n}@x.example", "{n}x+1@x.example"),  # another person
        ("{n}@x.example", "{n}+1@y.example"),  # another domain
        ("+{n}@x.example", "+other{n}@x.example"),  # nothing before the plus
        ("+{n}@x.example", "@x.example"),
    ])
    def test_another_mailbox_is_not_refused(self, client, db, key, held, joins):
        org, n = _org(client), f"ada{uuid.uuid4().hex[:8]}"
        _hold(db, org["id"], held.format(n=n), "removed")
        joins = joins.format(n=n)
        if joins.startswith("@"):
            joins = f"{n}{joins}"
        r = _join(client, key, org["slug"], joins)
        assert (r.status_code, r.json()["outcome"]) == (200, "added")

    def test_a_removal_in_another_org_does_not_block(self, client, db, key):
        org, other, who = _org(client), _org(client), _who()
        _hold(db, other["id"], who, "removed")
        r = _join(client, key, org["slug"], who.replace("@", "+1@"))
        assert (r.status_code, r.json()["outcome"]) == (200, "added")

    @pytest.mark.parametrize("status", ["invited", "active"])
    def test_the_exact_row_of_the_joiner_wins(self, client, db, key, status):
        org, who = _org(client), _who()
        _hold(db, org["id"], who, "removed")
        tagged = who.replace("@", "+1@")
        _hold(db, org["id"], tagged, status)
        r = _join(client, key, org["slug"], tagged)
        assert (r.status_code, r.json()) == (200, {"outcome": "already", "status": status})

    @pytest.mark.parametrize("status", ["invited", "active"])
    def test_a_member_with_the_same_mailbox_does_not_block(self, client, db, key, status):
        org, who = _org(client), _who()
        _hold(db, org["id"], who, status)
        r = _join(client, key, org["slug"], who.replace("@", "+1@"))
        assert (r.status_code, r.json()["outcome"]) == (200, "added")


# ── The record ───────────────────────────────────────────────────────────────


class TestTheAudit:
    def test_the_row_names_the_kind_and_the_joiner(self, client, db, key, boxes):
        org, who = _org(client), _who()
        assert _join(client, key, org["slug"], who).status_code == 200
        assert _audits(db, org["id"]) == [(who, "member", "member.domain_join", "member", who, {
            "kind": "domain_join", "email": who, "status": "invited",
            "deployment_id": boxes[BOX],
        })]

    def test_the_row_and_the_member_are_one_transaction(self, client, db, key):
        org, who = _org(client), _who()
        assert _join(client, key, org["slug"], who).status_code == 200
        assert _count(
            db,
            "SELECT count(*) FROM control_audit a "
            "JOIN org_membership m ON m.organization_id = a.organization_id "
            "JOIN user_identity ui ON ui.id = m.user_identity_id AND ui.email = a.actor "
            "WHERE a.organization_id = :o AND a.action = 'member.domain_join' "
            "AND a.xmin = m.xmin",
            o=org["id"],
        ) == 1

    def test_a_failed_audit_undoes_the_join(self, client, db, key, monkeypatch):
        """One transaction: no member without a record."""
        org, who = _org(client), _who()

        def _broken(*_a, **_k):
            raise RuntimeError("no audit")

        monkeypatch.setattr(main, "_audit", _broken)
        with pytest.raises(RuntimeError, match="no audit"):
            _join(client, key, org["slug"], who)
        assert _rows(db, org["id"], who) == []
        assert _identities(db, who) == 0


# ── The gateway client against the real door ─────────────────────────────────


class TestTheRealClientSpeaksThisWire:
    @pytest.fixture
    def press(self, client, key, monkeypatch):
        import httpx
        from acb_auth import console_resolve as cr
        from acb_common import get_settings

        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.test")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", key)
        monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
        monkeypatch.setattr(cr, "_new_http_client", lambda: httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://console.test", timeout=30.0,
        ))
        # The settings are cached, so clear them now and again after the test.
        get_settings.cache_clear()

        def _press(slug: str, email: str, org_id: str | None = None):
            return asyncio.run(cr.join_by_domain_on_console(
                organization_id=org_id or str(uuid.uuid4()),
                organization_slug=slug, member_email=email,
            ))

        yield _press
        get_settings.cache_clear()

    def test_each_outcome_comes_back_typed(self, client, db, press):
        org, who, gone = _org(client), _who(), _who("gone")
        first, again = press(org["slug"], who), press(org["slug"], who)
        assert (first.outcome, first.status) == ("added", "invited")
        assert (again.outcome, again.status) == ("already", "invited")
        for held in ("removed", "suspended"):
            person = _who(held)
            _hold(db, org["id"], person, held)
            out = press(org["slug"], person)
            assert (out.outcome, out.reason) == ("refused", f"member_{held}")
        out = press(f"no-such-{uuid.uuid4().hex[:8]}", gone)
        assert (out.outcome, out.reason) == ("unavailable", "unknown_org")
        _lifecycle(client, org["slug"], "suspended")
        out = press(org["slug"], gone)
        assert (out.outcome, out.reason) == ("refused", "org_locked")

    def test_an_aliased_org_is_joined_by_its_console_slug(
        self, client, db, press, monkeypatch
    ):
        """🔴 On Aroh the tenant slug is ``default`` and the Console slug is not."""
        org, who, tenant = _org(client), _who(), str(uuid.uuid4())
        monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{org['slug']}={tenant}")
        out = press("default", who, org_id=tenant)
        assert (out.outcome, out.status) == ("added", "invited")
        assert [row[0] for row in _rows(db, org["id"], who)] == ["invited"]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """Without the entry, this suite can skip in CI while the job is green."""
    assert "tests/unit/test_console_domain_join_r8.py" in r8_lists.must_run()
