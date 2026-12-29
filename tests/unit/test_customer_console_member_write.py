"""CP-2f — the Console member-write door, and D50.3's first-resolve promotion.

Spec: ``project-docs/specs/customer_console.md`` CP-2f (done-whens 1-7, 9) ·
``subscription_console.md`` SC-2c · ``work_plan.md`` §3 **D49** ·
``user_management_contract.md`` R11 · D12 · D19.3 / D32.5.

The gap this suite exists to keep closed, stated once:

    Until 2026-08-24 ``POST /orgs/provision``'s **founder** INSERT was the ONLY
    membership writer in this service. So a colleague invited through the tenant
    plane never reached the registry, and three things followed: they were
    invisible to ``GET /me/members``, ``_seat_admin_target`` 404'd them so no
    seat could be assigned, and — the load-bearing one —
    ``store.deployment_visible_orgs`` returned nothing for them, so their
    sign-in resolved to **zero organizations** and the self-serve funnel offered
    to create them an organization OF THEIR OWN. **An invite, correctly
    performed, produced a second tenant.**

⚠️ **R8, and it is not decoration.** Every clause here reads or writes real SQL
whose behaviour a fake would simply agree with: an ``ON CONFLICT DO NOTHING``
whose ``RETURNING`` is empty on the conflict path (the whole create-only claim),
a guarded ``UPDATE … AND status = 'invited'`` (the whole un-suspension claim), a
CITEXT identity upsert, and a four-table placement∩membership join. So this suite
skips **loudly** without a server, and ``pr-check.yml``'s hand-list names it —
``test_this_suite_is_named_in_the_ci_skip_guard`` keeps that true from inside.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
    uv run pytest tests/unit/test_customer_console_member_write.py
"""
from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from customer_console import store
from customer_console.auth import MEMBER_ADMIN_CAPABILITY, SEAT_ADMIN_CAPABILITY
from customer_console.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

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

_ROOT = Path(__file__).resolve().parents[2]

TOKEN = "test-operator-token"
INTERNAL = "test-internal-token"
OP = {"Authorization": f"Bearer {TOKEN}"}

#: Where this suite's organizations are BORN. Named once rather than invented at
#: fifteen call sites — the resolve suite's `PARKING_LABEL` argument, applied to
#: a file whose subject is memberships rather than placement.
BOX_LABEL = "member-write-suite-box"


# ── Fixtures ─────────────────────────────────────────────────────────────────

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
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", INTERNAL)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _box(db):
    """This suite's deployment row — per TEST, because another suite empties it."""
    with db.begin() as c:
        ensure_deployment(c, label=BOX_LABEL)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _new_org(client, *, core_seats: int = 3, label: str = BOX_LABEL) -> dict:
    """Provision an org through the product and return ``{slug, owner}``."""
    slug = f"cp2f-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": owner,
        "core_seats": core_seats, "deployment_label": label,
    })
    assert r.status_code == 200, r.text
    return {"slug": slug, "owner": owner, "id": r.json()["organization_id"]}


def _deployment_id(db, label: str = BOX_LABEL) -> str:
    with db.begin() as c:
        return str(c.execute(
            text("SELECT id FROM deployment WHERE label = :l"), {"l": label},
        ).scalar_one())


def _key(db, *, deployment_id: str, capabilities: list[str] | None = None) -> str:
    with db.begin() as c:
        return mint_deployment_key(
            c, deployment_id=deployment_id, capabilities=capabilities,
        )


@pytest.fixture
def member_key(db):
    """A deployment key on THIS box carrying only ``member_admin``."""
    return _key(
        db,
        deployment_id=_deployment_id(db),
        capabilities=[MEMBER_ADMIN_CAPABILITY],
    )


def _add(client, key: str, **body) -> object:
    return client.post(
        "/registry/members",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
    )


def _status(db, *, org_id: str, email: str) -> str | None:
    with db.begin() as c:
        return c.execute(
            text(
                """
                SELECT m.status FROM org_membership m
                JOIN user_identity ui ON ui.id = m.user_identity_id
                WHERE m.organization_id = :o AND ui.email = :e
                """
            ),
            {"o": org_id, "e": email},
        ).scalar_one_or_none()


def _set_status(db, *, org_id: str, email: str, status: str) -> None:
    """Force a membership status directly — the PRECONDITION, never the subject.

    The Console ships no status-write door (CP-2f's named residual), so a
    ``suspended`` or ``removed`` member cannot be constructed through the
    product. This helper builds the world; every assertion below is still about
    what the PRODUCT does to it.
    """
    with db.begin() as c:
        c.execute(
            text(
                """
                UPDATE org_membership m SET status = :s
                  FROM user_identity ui
                 WHERE ui.id = m.user_identity_id
                   AND m.organization_id = :o AND ui.email = :e
                """
            ),
            {"s": status, "o": org_id, "e": email},
        )


def _joined_at(db, *, org_id: str, email: str):
    with db.begin() as c:
        return c.execute(
            text(
                """
                SELECT m.joined_at FROM org_membership m
                JOIN user_identity ui ON ui.id = m.user_identity_id
                WHERE m.organization_id = :o AND ui.email = :e
                """
            ),
            {"o": org_id, "e": email},
        ).scalar_one()


def _resolve(client, key: str, *, email: str):
    return client.post(
        "/registry/resolve",
        headers={"Authorization": f"Bearer {key}"},
        json={"email": email},
    )


# ── Done-when 1 — the capability gate ────────────────────────────────────────

class TestTheCapabilityGate:
    """The door is on the deployment-key scheme, behind ``member_admin``."""

    def test_a_resolve_only_key_is_refused_and_told_what_it_lacks(
        self, client, db
    ):
        # `{resolve}` is the COLUMN DEFAULT and the only set anything mints by
        # accident — so this is the shape a real deployment key has today, and
        # it is why the door ships dark by construction.
        org = _new_org(client)
        narrow = _key(db, deployment_id=_deployment_id(db))
        r = _add(client, narrow, member_email="new@x.example",
                 actor_email=org["owner"])
        # 403, not 401: the credential is valid, it simply may not do this.
        assert r.status_code == 403, r.text
        assert MEMBER_ADMIN_CAPABILITY in r.json()["detail"]

    def test_the_seat_admin_capability_does_not_open_this_door(self, client, db):
        # The whole argument for a FOURTH capability rather than reusing the
        # third: "may move seats" must not silently mean "may create members".
        # If this ever passes, the two doors have been conflated.
        org = _new_org(client)
        seatish = _key(
            db, deployment_id=_deployment_id(db),
            capabilities=[SEAT_ADMIN_CAPABILITY],
        )
        r = _add(client, seatish, member_email="new@x.example",
                 actor_email=org["owner"])
        assert r.status_code == 403, r.text
        assert MEMBER_ADMIN_CAPABILITY in r.json()["detail"]

    def test_a_member_admin_key_gets_in(self, client, member_key):
        org = _new_org(client)
        r = _add(client, member_key, member_email="new@x.example",
                 actor_email=org["owner"])
        assert r.status_code == 200, r.text


# ── Done-when 2 — the org is DERIVED, never named (R11) ──────────────────────

class TestTheOrgIsDerived:
    """The caller makes no tenant claim; the org is the ANSWER."""

    def test_naming_an_org_is_400_never_ignored(self, client, member_key):
        org = _new_org(client)
        r = _add(client, member_key, member_email="new@x.example",
                 actor_email=org["owner"], org_slug=org["slug"])
        # 400 rather than a 200 that silently ignored the field: an ignored
        # field is a caller who believes it named its tenant.
        assert r.status_code == 400, r.text
        assert "may not name an organization" in r.json()["detail"]

    def test_a_missing_actor_is_400(self, client, member_key):
        r = _add(client, member_key, member_email="new@x.example")
        assert r.status_code == 400, r.text
        assert "actor_email is required" in r.json()["detail"]

    def test_the_three_invisible_cases_are_ONE_byte_identical_403(
        self, client, db, member_key
    ):
        """A distinguishable negative IS a cross-org existence oracle."""
        # (a) an address the Console has never heard of.
        unknown = _add(client, member_key, member_email="x@y.example",
                       actor_email=f"nobody-{uuid.uuid4().hex[:6]}@z.example")
        # (b) a real owner of a real org placed on ANOTHER deployment.
        with db.begin() as c:
            ensure_deployment(c, label="cp2f-elsewhere")
        elsewhere = _new_org(client, label="cp2f-elsewhere")
        other_box = _add(client, member_key, member_email="x@y.example",
                         actor_email=elsewhere["owner"])
        # (c) an owner of an org on THIS box that has been deleted.
        dead = _new_org(client)
        for target in ("cancelled", "deleted"):
            assert client.post("/orgs/lifecycle", headers=OP, json={
                "org_slug": dead["slug"], "target": target, "reason": "test",
            }).status_code == 200
        deleted = _add(client, member_key, member_email="x@y.example",
                       actor_email=dead["owner"])

        for r in (unknown, other_box, deleted):
            assert r.status_code == 403, r.text
        assert unknown.json() == other_box.json() == deleted.json(), (
            "the three invisible cases must be BYTE-IDENTICAL — telling them "
            "apart tells a caller whether an org it does not serve exists"
        )

    def test_an_actor_in_two_orgs_on_this_box_is_409_not_a_guess(
        self, client, db, member_key
    ):
        a = _new_org(client)
        b = _new_org(client)
        shared = f"both-{uuid.uuid4().hex[:6]}@x.example"
        with db.begin() as c:
            identity = store.ensure_identity(c, email=shared)
            for org in (a, b):
                c.execute(
                    text(
                        "INSERT INTO org_membership (organization_id, "
                        "user_identity_id, role, status, joined_at) "
                        "VALUES (:o, :i, 'admin', 'active', now())"
                    ),
                    {"o": org["id"], "i": identity},
                )
        r = _add(client, member_key, member_email="new@x.example",
                 actor_email=shared)
        # Choosing among them is the chooser, a named non-goal — as at resolve.
        assert r.status_code == 409, r.text


# ── Task 7052 — an invitation that nobody accepted changes nothing ───────────

class TestAnUnacceptedInvitationIsNotASecondOrganization:
    """Task 7052. An invitation that nobody accepted changes no answer of a door."""

    @pytest.fixture(autouse=True)
    def the_default(self, monkeypatch):
        """The answers of today. Task 7079 has its own test with its flag."""
        monkeypatch.delenv(store.REMOVED_ROW_YIELDS_FLAG, raising=False)

    @pytest.fixture
    def invited_elsewhere(self, client, db, member_key):
        """``(a, b)``: B invited A's owner through the real door."""
        a, b = _new_org(client), _new_org(client)
        r = _add(client, member_key, member_email=a["owner"], actor_email=b["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"created": True, "status": "invited"}
        return a, b

    def _a_still_works(self, client, db, member_key, a, b) -> None:
        who = f"new-{uuid.uuid4().hex[:6]}@x.example"
        r = _add(client, member_key, member_email=who, actor_email=a["owner"])
        assert r.status_code == 200, r.text
        # The write landed in A, never in B.
        assert _status(db, org_id=a["id"], email=who) == "invited"
        assert _status(db, org_id=b["id"], email=who) is None

        r = _resolve(client, _key(db, deployment_id=_deployment_id(db)), email=a["owner"])
        assert r.status_code == 200, r.text
        assert [o["organization_id"] for o in r.json()["organizations"]] == [a["id"]]

    def test_an_invitation_changes_nothing_for_the_own_org(
        self, client, db, member_key, invited_elsewhere
    ):
        a, b = invited_elsewhere
        self._a_still_works(client, db, member_key, a, b)
        # The sign-in in A did not accept B's invitation for the person.
        assert _status(db, org_id=b["id"], email=a["owner"]) == "invited"

    @pytest.mark.parametrize("end", ["removed", "suspended"])
    def test_an_invitation_that_ended_unaccepted_changes_nothing_either(
        self, client, db, member_key, invited_elsewhere, end
    ):
        """B takes the invitation back. The row stays, with no `joined_at`."""
        a, b = invited_elsewhere
        if end == "removed":
            assert _remove(client, member_key, member_email=a["owner"],
                           actor_email=b["owner"]).status_code == 200
        else:
            _set_status(db, org_id=b["id"], email=a["owner"], status=end)
        assert _status(db, org_id=b["id"], email=a["owner"]) == end
        self._a_still_works(client, db, member_key, a, b)

    @pytest.mark.parametrize("state", ["active", "removed", "suspended"])
    def test_a_second_ACCEPTED_membership_is_still_409(
        self, client, db, member_key, invited_elsewhere, state
    ):
        """The Console never picks between two organizations a person joined."""
        a, b = invited_elsewhere
        with db.begin() as c:
            assert store.activate_invited_member(
                c, org_id=b["id"],
                identity_id=store.ensure_identity(c, email=a["owner"]))
        _set_status(db, org_id=b["id"], email=a["owner"], status=state)
        r = _add(client, member_key, member_email="n@x.example", actor_email=a["owner"])
        assert r.status_code == 409, r.text

    def test_two_invitations_and_no_membership_are_still_409(
        self, client, db, member_key
    ):
        a, b = _new_org(client), _new_org(client)
        who = f"twice-{uuid.uuid4().hex[:6]}@x.example"
        for org in (a, b):
            assert _add(client, member_key, member_email=who,
                        actor_email=org["owner"]).status_code == 200
        r = _add(client, member_key, member_email="n@x.example", actor_email=who)
        assert r.status_code == 409, r.text

    def test_an_invitation_that_ended_does_not_block_another_invitation(
        self, client, db, member_key
    ):
        """B invites A's new colleague and takes it back. The person can still
        make the first sign-in in A, and it does not touch B's row."""
        a, b = _new_org(client), _new_org(client)
        who = f"new-{uuid.uuid4().hex[:6]}@x.example"
        for org in (a, b):
            assert _add(client, member_key, member_email=who,
                        actor_email=org["owner"]).status_code == 200
        assert _remove(client, member_key, member_email=who,
                       actor_email=b["owner"]).status_code == 200
        r = _resolve(client, _key(db, deployment_id=_deployment_id(db)), email=who)
        assert [o["organization_id"] for o in r.json()["organizations"]] == [a["id"]]
        assert _status(db, org_id=a["id"], email=who) == "active"
        assert _status(db, org_id=b["id"], email=who) == "removed"

    def test_a_joined_person_whom_a_removed_still_has_two_rows(
        self, client, db, member_key, invited_elsewhere
    ):
        """The rule must not read a removal of a JOINED person as an ended invitation."""
        a, b = invited_elsewhere
        _set_status(db, org_id=a["id"], email=a["owner"], status="removed")
        r = _resolve(client, _key(db, deployment_id=_deployment_id(db)), email=a["owner"])
        assert {o["organization_id"] for o in r.json()["organizations"]} == {a["id"], b["id"]}
        assert _status(db, org_id=b["id"], email=a["owner"]) == "invited"

    @pytest.mark.parametrize(("flag", "named", "goes"), [
        ("1", "b", True),
        # The app names nobody, or the organization that the person left.
        ("1", None, False),
        ("1", "a", False),
        ("1", "no-such-org", False),
        ("", "b", False),
    ])
    def test_a_person_who_left_a_can_start_in_b(
        self, client, db, member_key, monkeypatch, flag, named, goes
    ):
        """Task 7079, through the real doors: join A, leave A, then B invites."""
        monkeypatch.setenv(store.REMOVED_ROW_YIELDS_FLAG, flag)
        a, b = _new_org(client), _new_org(client)
        box = _key(db, deployment_id=_deployment_id(db))
        who = f"moved-{uuid.uuid4().hex[:6]}@x.example"
        said = {"a": a["slug"], "b": b["slug"]}.get(named, named)

        def post(path: str, key: str, **body):
            headers = {"Authorization": f"Bearer {key}"}
            return client.post(path, headers=headers | ({"X-CC-Session-Org": said} if said else {}),
                               json=body)

        def orgs() -> set[str]:
            r = post("/registry/resolve", box, email=who)
            assert r.status_code == 200, r.text
            return {o["organization_id"] for o in r.json()["organizations"]}

        assert _add(client, member_key, member_email=who, actor_email=a["owner"]).status_code == 200
        assert orgs() == {a["id"]}  # the first sign-in joins A
        assert _remove(client, member_key, member_email=who,
                       actor_email=a["owner"]).status_code == 200
        assert _add(client, member_key, member_email=who, actor_email=b["owner"]).status_code == 200

        assert orgs() == ({b["id"]} if goes else {a["id"], b["id"]})
        assert _status(db, org_id=a["id"], email=who) == "removed"
        # 🔴 With no clear answer the sign-in writes nothing: no member and no seat.
        assert _status(db, org_id=b["id"], email=who) == ("active" if goes else "invited")
        with db.begin() as c:
            held = {org["id"]: store.live_seats_by_email(c, org_id=org["id"]).get(who, [])
                    for org in (a, b)}
        assert held == {a["id"]: [], b["id"]: ["core"] if goes else []}

        # A door for a member acts on B or refuses, and never acts on A.
        _set_status(db, org_id=b["id"], email=who, status="active")
        new = f"new-{uuid.uuid4().hex[:6]}@x.example"
        r = post("/registry/members", member_key, member_email=new, actor_email=who)
        assert r.status_code == (200 if goes else 409), r.text
        assert _status(db, org_id=a["id"], email=new) is None
        assert _status(db, org_id=b["id"], email=new) == ("invited" if goes else None)

        # B removes them too. No row is better now, so both rows count again.
        assert _remove(client, member_key, member_email=who,
                       actor_email=b["owner"]).status_code == 200
        assert orgs() == {a["id"], b["id"]}
        assert post("/registry/members", member_key, member_email=new,
                    actor_email=who).status_code == 409

    def test_a_person_who_comes_back_takes_a_seat_at_the_next_sign_in(
        self, client, db, member_key
    ):
        """Task 7084. Join, leave, come back, sign in."""
        a = _new_org(client)
        box = _key(db, deployment_id=_deployment_id(db))
        who = f"back-{uuid.uuid4().hex[:6]}@x.example"

        def after_sign_in() -> tuple[str | None, list]:
            assert _resolve(client, box, email=who).status_code == 200
            with db.begin() as c:
                seats = store.live_seats_by_email(c, org_id=a["id"]).get(who, [])
            return _status(db, org_id=a["id"], email=who), seats

        def told(**extra):
            r = _add(client, member_key, member_email=who, actor_email=a["owner"], **extra)
            assert r.status_code == 200, r.text
            return r.json()

        told()
        assert after_sign_in() == ("active", ["core"])
        assert _remove(client, member_key, member_email=who,
                       actor_email=a["owner"]).status_code == 200
        assert after_sign_in() == ("removed", [])

        assert told() == {"created": False, "status": "invited"}
        assert after_sign_in() == ("active", ["core"])
        # The app sends it again for a pause that ends. Nothing changes.
        assert told() == {"created": False, "status": "active"}

    def test_a_deleted_own_org_does_not_hide_the_invitation(
        self, client, db, member_key, invited_elsewhere
    ):
        """A is gone, so B's invitation is the one place left to sign in."""
        a, b = invited_elsewhere
        for target in ("cancelled", "deleted"):
            assert client.post("/orgs/lifecycle", headers=OP, json={
                "org_slug": a["slug"], "target": target, "reason": "test",
            }).status_code == 200
        r = _resolve(client, _key(db, deployment_id=_deployment_id(db)), email=a["owner"])
        assert r.status_code == 200, r.text
        assert [o["organization_id"] for o in r.json()["organizations"]] == [b["id"]]
        assert _status(db, org_id=b["id"], email=a["owner"]) == "active"


# ── Done-when 3 — the member is visible AND seatable ─────────────────────────

class TestTheInvitedMemberIsVisibleAndSeatable:
    """The end-to-end proof that the three consequences are closed."""

    def test_the_row_lands_invited_at_the_default_role(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"colleague-{uuid.uuid4().hex[:6]}@x.example"
        r = _add(client, member_key, member_email=who,
                 actor_email=org["owner"], display_name="Ada")
        assert r.status_code == 200, r.text
        assert r.json() == {"created": True, "status": "invited"}

        with db.begin() as c:
            rows = store.org_members(c, org_id=org["id"])
        entry = next(m for m in rows if m["email"].lower() == who)
        assert entry["status"] == "invited"
        # D12: the registry role is billing vocabulary and this door maps
        # nothing onto it. A `role` that is anything but the column default
        # means a cross-plane mapping was minted.
        assert entry["role"] == "member"

    def test_the_seat_door_no_longer_404s_them(self, client, db, member_key):
        """``_seat_admin_target`` used to refuse every invited colleague."""
        org = _new_org(client)
        who = f"seatme-{uuid.uuid4().hex[:6]}@x.example"
        seat_key = _key(
            db, deployment_id=_deployment_id(db),
            capabilities=[SEAT_ADMIN_CAPABILITY],
        )

        # BEFORE: the exact 404 that made an invited colleague unseatable.
        before = client.post("/registry/seats", headers={
            "Authorization": f"Bearer {seat_key}",
        }, json={"member_email": who, "plan_slug": "core",
                 "actor_email": org["owner"]})
        assert before.status_code in (400, 404), before.text

        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        # AFTER: the target resolves. `core` is refused for its own reason
        # (membership IS the Core seat), which is a DIFFERENT refusal — so the
        # discriminator is the seat door reaching its own rule at all.
        # `sales` is a SEEDED Center plan (002_seed_catalog.sql), so the FK on
        # `seat_grant.plan_slug` is satisfied by the product's own catalog
        # rather than by a row this test invented.
        with db.begin() as c:
            store.grant_seats(c, org_id=org["id"], plan_slug="sales",
                              quantity=2, reason="test")
        after = client.post("/registry/seats", headers={
            "Authorization": f"Bearer {seat_key}",
        }, json={"member_email": who, "plan_slug": "sales",
                 "actor_email": org["owner"]})
        assert after.status_code == 200, after.text
        assert after.json()["assigned"] is True

    def test_they_resolve_to_their_employer_not_to_console_empty(
        self, client, db, member_key
    ):
        """The load-bearing one: no `{"organizations": []}`, no signup funnel."""
        org = _new_org(client)
        who = f"joiner-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))

        before = _resolve(client, resolve_key, email=who)
        assert before.status_code == 200
        # This is the bug, reproduced: zero orgs is what the gateway turns into
        # `signup_eligible=True` and the browser into "create your own company".
        assert before.json() == {"organizations": []}

        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        after = _resolve(client, resolve_key, email=who)
        assert after.status_code == 200, after.text
        slugs = [o["slug"] for o in after.json()["organizations"]]
        assert slugs == [org["slug"]]


# ── Done-when 4 — no seat is burned ──────────────────────────────────────────

class TestTheInviteBurnsNoSeat:
    """A membership row is not a seat; D19.3's burn point is unmoved."""

    def test_assigned_is_unchanged_across_the_write(
        self, client, db, member_key
    ):
        org = _new_org(client, core_seats=3)

        def assigned() -> int:
            r = client.get(f"/billing/summary?org_slug={org['slug']}",
                           headers=OP)
            assert r.status_code == 200, r.text
            core = next(p for p in r.json()["seats"] if p["plan_slug"] == "core")
            return core["assigned"]

        before = assigned()
        for n in range(3):
            assert _add(
                client, member_key,
                member_email=f"n{n}-{uuid.uuid4().hex[:6]}@x.example",
                actor_email=org["owner"],
            ).status_code == 200
        # Three invites into a THREE-seat org. If a membership burned a seat the
        # org would now be full and the founder's own re-resolve would 409.
        assert assigned() == before

    def test_the_seat_arrives_only_at_first_resolve(
        self, client, db, member_key
    ):
        org = _new_org(client, core_seats=3)
        who = f"late-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        with db.begin() as c:
            identity = store.ensure_identity(c, email=who)
            assert not store.has_live_seat(
                c, org_id=org["id"], plan_slug="core", identity_id=identity,
            )

        r = _resolve(client, resolve_key, email=who)
        assert r.status_code == 200, r.text
        assert r.json()["organizations"][0]["seat"] == "allocated"


# ── Done-when 5 — the write is create-only ───────────────────────────────────

class TestTheWriteIsCreateOnly:
    """A conflict changes NOTHING, and the caller is told so."""

    def test_re_inviting_an_active_member_does_not_demote_them(
        self, client, db, member_key
    ):
        org = _new_org(client)
        # The founder is `owner`/`active` from provisioning — the strongest
        # possible thing to accidentally overwrite.
        r = _add(client, member_key, member_email=org["owner"],
                 actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"created": False, "status": "active"}
        assert _status(db, org_id=org["id"], email=org["owner"]) == "active"
        with db.begin() as c:
            roster = store.org_members(c, org_id=org["id"])
        owner_row = next(
            m for m in roster if m["email"].lower() == org["owner"]
        )
        assert owner_row["role"] == "owner", (
            "a re-invite must not touch the registry role either"
        )

    def test_re_inviting_a_removed_member_puts_them_back_to_invited(
        self, client, db, member_key
    ):
        """The rule CHANGED on purpose (review round 1, P1-a, 2026-10-15).

        This test used to assert the opposite: a re-invite left a ``removed``
        row ``removed``, because reinstating somebody was held to be a
        tenant-plane decision. But the tenant plane ALREADY reinstates on a
        re-invite: ``_PROVISION_MEMBER_SQL`` moves ``removed`` to ``invited``.
        A registry that does not follow says ``removed`` while the tenant says
        ``invited``, and the resolve then writes no seat for the person who
        signs in and works. That is a free seat, and a seat-cap bypass when it
        is repeated. So the invite door applies the tenant's rule now.

        ⚠️ Mutation-checked: restoring ``ON CONFLICT DO NOTHING`` makes this
        fail with the row still ``removed``.
        """
        org = _new_org(client)
        who = f"gone-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        _set_status(db, org_id=org["id"], email=who, status="removed")

        r = _add(client, member_key, member_email=who,
                 actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"created": False, "status": "invited"}
        assert _status(db, org_id=org["id"], email=who) == "invited"

    def test_re_inviting_a_suspended_member_does_not_un_suspend_them(
        self, client, db, member_key
    ):
        """The conflict arm rewrites ONE status, `removed`, and no other."""
        org = _new_org(client)
        who = f"susp-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        _set_status(db, org_id=org["id"], email=who, status="suspended")

        r = _add(client, member_key, member_email=who,
                 actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"created": False, "status": "suspended"}
        assert _status(db, org_id=org["id"], email=who) == "suspended"

    def test_a_reinstated_owner_keeps_the_registry_role_with_the_switch_off(
        self, client, db, member_key, monkeypatch
    ):
        """Task 7134 off, and unset is off: the return sets `status` only."""
        monkeypatch.delenv(store.RETURN_AS_MEMBER_FLAG, raising=False)
        org = _new_org(client)
        admin = f"adm-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=admin, role="admin")
        _set_status(db, org_id=org["id"], email=org["owner"],
                    status="removed")
        r = _add(client, member_key, member_email=org["owner"],
                 actor_email=admin)
        assert r.status_code == 200, r.text
        assert r.json() == {"created": False, "status": "invited"}
        assert _role(db, org_id=org["id"], email=org["owner"]) == "owner"

    @pytest.mark.parametrize("role", ["owner", "admin", "member"])
    def test_a_removed_person_comes_back_as_a_plain_member(
        self, client, db, member_key, monkeypatch, role
    ):
        """Task 7134 on: the return gives the role `member`, as a new invitation does.

        The seats door reads the role of the row, so it proves the answer after
        the first sign-in too. The audit row holds the old role.
        """
        monkeypatch.setenv(store.RETURN_AS_MEMBER_FLAG, "1")
        org = _new_org(client, core_seats=3)
        who = f"back-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=who, role=role)
        _set_status(db, org_id=org["id"], email=who, status="removed")
        r = _add(client, member_key, member_email=who, actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"created": False, "status": "invited"}
        assert _role(db, org_id=org["id"], email=who) == "member"
        [(_, record)] = _audit_rows(db, org_id=org["id"], action="member.add")
        assert record["status"] == "invited"
        assert record.get("old") == (None if role == "member" else {"role": role})
        assert record.get("new") == (None if role == "member" else {"role": "member"})

        with db.begin() as c:
            identity = store.ensure_identity(c, email=who)
            assert store.activate_invited_member(
                c, org_id=org["id"], identity_id=identity)
        assert _overview(client, db, actor=org["owner"]).status_code == 200
        assert _overview(client, db, actor=who).status_code == 403

    def test_an_invitation_waits_for_a_removal(
        self, client, db, member_key, monkeypatch
    ):
        """Task 7134: the invitation reads the row after an open write of it ends."""
        monkeypatch.setenv(store.RETURN_AS_MEMBER_FLAG, "1")
        org = _new_org(client)
        who = f"wait-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=who, role="admin")
        with db.begin() as c:
            identity = store.ensure_identity(c, email=who)
        with ThreadPoolExecutor(1) as pool:
            with db.begin() as c:
                store.remove_member(c, org_id=org["id"], identity_id=identity)
                waits = pool.submit(_add, client, member_key, member_email=who,
                                    actor_email=org["owner"])
                with pytest.raises(FutureTimeout):
                    waits.result(timeout=2)
            r = waits.result(timeout=20)
        assert r.json() == {"created": False, "status": "invited"}
        assert _role(db, org_id=org["id"], email=who) == "member"

    @pytest.mark.parametrize("status", ["active", "suspended", "invited"])
    def test_a_person_who_was_not_removed_keeps_the_role(
        self, client, db, member_key, monkeypatch, status
    ):
        monkeypatch.setenv(store.RETURN_AS_MEMBER_FLAG, "1")
        org = _new_org(client)
        who = f"keep-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=who, role="owner")
        _set_status(db, org_id=org["id"], email=who, status=status)
        r = _add(client, member_key, member_email=who, actor_email=org["owner"])
        assert r.json() == {"created": False, "status": status}
        assert _role(db, org_id=org["id"], email=who) == "owner"
        [(_, record)] = _audit_rows(db, org_id=org["id"], action="member.add")
        assert "old" not in record

    def test_the_identity_is_case_insensitive_and_not_duplicated(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"Case-{uuid.uuid4().hex[:6]}@X.Example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        again = _add(client, member_key, member_email=who.lower(),
                     actor_email=org["owner"])
        # `user_identity.email` is CITEXT (001:110) — one human, not two.
        assert again.json()["created"] is False
        with db.begin() as c:
            rows = [
                m for m in store.org_members(c, org_id=org["id"])
                if m["email"].lower() == who.lower()
            ]
        assert len(rows) == 1


# ── Done-when 6 — the actor gate ─────────────────────────────────────────────

class TestTheActorMustBeAnActiveMember:
    """``status='active'``, ANY role — and the role width is deliberate."""

    @pytest.mark.parametrize("status", ["invited", "suspended", "removed"])
    def test_a_non_active_actor_is_refused(
        self, client, db, member_key, status
    ):
        org = _new_org(client)
        _set_status(db, org_id=org["id"], email=org["owner"], status=status)
        r = _add(client, member_key, member_email="new@x.example",
                 actor_email=org["owner"])
        assert r.status_code == 403, r.text
        assert _status(db, org_id=org["id"], email="new@x.example") is None

    def test_a_plain_active_member_MAY_invite_and_the_reason_matters(
        self, client, db, member_key
    ):
        """A Console `member` is what the tenant's SECOND admin actually is.

        An `owner|admin` gate here would 403 their invites — best-effort, so
        nothing surfaces — and every colleague they invited would resolve
        `console-empty` into an org of their own. That is the exact funnel this
        ticket closes, so the role set is wider than the seat door's ON PURPOSE.
        """
        org = _new_org(client)
        plain = f"plain-{uuid.uuid4().hex[:6]}@x.example"
        with db.begin() as c:
            identity = store.ensure_identity(c, email=plain)
            c.execute(
                text(
                    "INSERT INTO org_membership (organization_id, "
                    "user_identity_id, role, status, joined_at) "
                    "VALUES (:o, :i, 'member', 'active', now())"
                ),
                {"o": org["id"], "i": identity},
            )
        r = _add(client, member_key,
                 member_email=f"theirs-{uuid.uuid4().hex[:6]}@x.example",
                 actor_email=plain)
        assert r.status_code == 200, r.text

    def test_a_suspended_organization_cannot_grow(self, client, member_key):
        org = _new_org(client)
        assert client.post("/orgs/lifecycle", headers=OP, json={
            "org_slug": org["slug"], "target": "suspended", "reason": "test",
        }).status_code == 200
        r = _add(client, member_key, member_email="new@x.example",
                 actor_email=org["owner"])
        assert r.status_code == 403, r.text
        assert "membership is locked" in r.json()["detail"]


# ── Done-when 7 — D50.3, the guarded promotion ───────────────────────────────

class TestFirstResolveActivatesTheInvited:
    def test_an_invited_member_becomes_active_and_joined_at_is_stamped(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"first-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _status(db, org_id=org["id"], email=who) == "invited"
        assert _joined_at(db, org_id=org["id"], email=who) is None

        assert _resolve(client, resolve_key, email=who).status_code == 200
        assert _status(db, org_id=org["id"], email=who) == "active"
        assert _joined_at(db, org_id=org["id"], email=who) is not None

    def test_a_second_resolve_does_not_re_stamp_joined_at(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"again-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _resolve(client, resolve_key, email=who).status_code == 200
        first = _joined_at(db, org_id=org["id"], email=who)
        assert _resolve(client, resolve_key, email=who).status_code == 200
        # `COALESCE(joined_at, now())` — a returning member keeps their first
        # join date, and the guard means the UPDATE does not even match.
        assert _joined_at(db, org_id=org["id"], email=who) == first


class TestThePromotionIsGuardedToInvited:
    """``AND status = 'invited'`` lives in the UPDATE's own ``WHERE``."""

    @pytest.mark.parametrize("status", ["suspended", "removed"])
    def test_resolve_never_promotes_anything_but_invited(
        self, client, db, member_key, status
    ):
        org = _new_org(client)
        who = f"guard-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        _set_status(db, org_id=org["id"], email=who, status=status)

        assert _resolve(client, resolve_key, email=who).status_code == 200
        # The mutation this is shown red with: dropping the `AND status =
        # 'invited'` predicate reactivates a removed member on their next
        # sign-in — the failure `colleague_onboarding.md` §6 predicted before
        # this existed.
        assert _status(db, org_id=org["id"], email=who) == status

    def test_a_suspended_ORGANIZATION_still_refuses_and_promotes_nobody(
        self, client, db, member_key
    ):
        """Org lifecycle and membership status are different axes."""
        org = _new_org(client)
        who = f"orgsusp-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert client.post("/orgs/lifecycle", headers=OP, json={
            "org_slug": org["slug"], "target": "cancelled", "reason": "test",
        }).status_code == 200
        assert client.post("/orgs/lifecycle", headers=OP, json={
            "org_slug": org["slug"], "target": "deleted", "reason": "test",
        }).status_code == 200

        r = _resolve(client, resolve_key, email=who)
        # `deleted` is the one state with can_sign_in=False, so the partition
        # above the promotion refuses first and nothing is written.
        assert r.status_code == 403, r.text
        assert _status(db, org_id=org["id"], email=who) == "invited"

    def test_the_operator_arm_activates_nobody(self, client, db, member_key):
        """A staff query about a named customer must not activate anybody."""
        org = _new_org(client)
        who = f"staff-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        r = client.post("/registry/resolve", headers=OP,
                        json={"org_slug": org["slug"], "email": who})
        assert r.status_code == 200, r.text
        assert _status(db, org_id=org["id"], email=who) == "invited"


# ── Done-when 9 — the R8 gate cannot silently disarm ─────────────────────────

def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    """A hand-list that nothing checks is a hand-list that goes stale.

    ``pr-check.yml``'s skip-guard names the R8 suites that must actually RUN;
    a suite missing from it still runs in the directory step and still SKIPS
    silently there when the database variable is absent, which is exactly the
    CP-3 disarmed-gate failure. This is the closest a hand-list gets to
    defending itself — the precedent is CP-9 clause 11's.
    """
    assert "tests/unit/test_customer_console_member_write.py" in r8_lists.must_run(), (
        "this suite is not in the `r8` key of tests/fences.json — without the "
        "entry it can skip in CI while the job reports green"
    )


def test_this_suite_is_named_in_the_spec_verification_block() -> None:
    """The spec's §7 is what a human runs; a suite absent from it is invisible."""
    spec = (
        _ROOT / "project-docs" / "specs" / "customer_console.md"
    ).read_text(encoding="utf-8")
    assert "tests/unit/test_customer_console_member_write.py" in spec, (
        "customer_console.md §7 does not name this suite — CP-2f's acceptance "
        "would then be verified by nobody following the spec"
    )


# ── Review round 1, finding 3 — the cap-vs-promotion interaction ─────────────

class TestTheCapRollsThePromotionBack:
    def test_a_cap_409_rolls_the_promotion_back(self, client, db, member_key):
        """A colleague refused a seat stays ``invited`` and no seat is burned.

        Measured in review round 1 (finding 3): ``activate_invited_member`` and
        ``_allocate_member_seat`` share one transaction, so the seat-cap
        ``HTTPException`` unwinds the promotion with it. The comment above the
        promotion used to claim the OPPOSITE order of events; this pins the
        real one so neither the comment nor the behaviour can drift silently.
        """
        org = _new_org(client, core_seats=1)
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        # The founder takes the only seat.
        assert _resolve(client, resolve_key, email=org["owner"]).status_code == 200

        who = f"capped-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _status(db, org_id=org["id"], email=who) == "invited"

        r = _resolve(client, resolve_key, email=who)
        assert r.status_code == 409, r.text
        # The rollback is the assertion: still invited, joined_at never stamped.
        assert _status(db, org_id=org["id"], email=who) == "invited"
        assert _joined_at(db, org_id=org["id"], email=who) is None


# ── Review round 1, finding 8 — the REAL client against the REAL route ───────

class TestTheGatewayClientSpeaksThisDoorsWire:
    def test_invite_member_on_console_lands_a_row_end_to_end(
        self, client, db, member_key, monkeypatch
    ):
        """`acb_auth.console_resolve.invite_member_on_console` → the real app.

        Both halves shipped with their own suites — the client against a
        ``MockTransport``, the door via ``TestClient`` — so a field-name drift
        between them would have stayed green on both sides and shown up only in
        production as a silently-logged refusal (finding 1's blindness). This
        drives the REAL client through ``httpx.ASGITransport`` into the REAL
        Console app, the ``test_org_provisioning.py`` precedent applied to the
        member door.
        """
        import asyncio

        import httpx
        from acb_auth import console_resolve as cr

        org = _new_org(client)
        who = f"wire-{uuid.uuid4().hex[:6]}@x.example"

        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.test")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", member_key)
        # `is_wired()` reads `get_settings()`, an `@lru_cache(maxsize=1)` built
        # by whichever test touched settings FIRST — under some orderings that
        # snapshot predates the two setenvs above and the client answers
        # "unwired". Bust it now, and again in the finally so the wired
        # snapshot cannot leak into a later test either (monkeypatch undoes
        # the env, not the cache).
        from acb_common import get_settings

        get_settings.cache_clear()

        from customer_console.main import app as console_app

        def asgi_client():
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=console_app),
                base_url="http://console.test",
                timeout=5.0,
            )

        monkeypatch.setattr(cr, "_new_http_client", asgi_client)

        try:
            status, body = asyncio.run(
                cr.invite_member_on_console(
                    actor_email=org["owner"], member_email=who,
                )
            )
        finally:
            get_settings.cache_clear()
        assert status == 200, body
        # The wire matched: the row is really there, with the door's semantics.
        assert _status(db, org_id=org["id"], email=who) == "invited"


# ══════════════════════════════════════════════════════════════════════════════
# The member-REMOVE door, `POST /registry/members/remove` (owner request,
# 2026-10-15). R8 for the same reason as the add door: a `FOR UPDATE` read, a
# guarded seat UPDATE with RETURNING, a CITEXT identity read that must NOT mint,
# and an owner count. A fake would agree with all of it.
# ══════════════════════════════════════════════════════════════════════════════

def _remove(client, key: str | None, **body) -> object:
    """Drive the door. ``key=None`` is the operator arm."""
    headers = OP if key is None else {"Authorization": f"Bearer {key}"}
    return client.post("/registry/members/remove", headers=headers, json=body)


def _identity_count(db, email: str) -> int:
    with db.begin() as c:
        return int(c.execute(
            text("SELECT count(*) FROM user_identity WHERE email = :e"),
            {"e": email},
        ).scalar_one())


def _live_seats(db, *, org_id: str, email: str) -> list[str]:
    with db.begin() as c:
        return sorted(c.execute(
            text(
                """
                SELECT sa.plan_slug FROM seat_assignment sa
                JOIN user_identity ui ON ui.id = sa.user_identity_id
                WHERE sa.organization_id = :o AND ui.email = :e
                  AND sa.released_at IS NULL
                """
            ),
            {"o": org_id, "e": email},
        ).scalars().all())


def _seat_rows(db, *, org_id: str, email: str) -> int:
    """Every seat row, released or not — a release deletes nothing."""
    with db.begin() as c:
        return int(c.execute(
            text(
                """
                SELECT count(*) FROM seat_assignment sa
                JOIN user_identity ui ON ui.id = sa.user_identity_id
                WHERE sa.organization_id = :o AND ui.email = :e
                """
            ),
            {"o": org_id, "e": email},
        ).scalar_one())


def _active_member(db, *, org_id: str, email: str, role: str = "member") -> None:
    with db.begin() as c:
        identity = store.ensure_identity(c, email=email)
        c.execute(
            text(
                "INSERT INTO org_membership (organization_id, "
                "user_identity_id, role, status, joined_at) "
                "VALUES (:o, :i, :r, 'active', now())"
            ),
            {"o": org_id, "i": identity, "r": role},
        )


class TestTheRemoveDoorGate:
    """The add door's capability, scheme and body rules, unchanged."""

    def test_a_resolve_only_key_is_refused_and_told_what_it_lacks(
        self, client, db
    ):
        org = _new_org(client)
        narrow = _key(db, deployment_id=_deployment_id(db))
        r = _remove(client, narrow, member_email="x@y.example",
                    actor_email=org["owner"])
        assert r.status_code == 403, r.text
        assert MEMBER_ADMIN_CAPABILITY in r.json()["detail"]

    def test_a_deployment_key_naming_an_org_is_400(self, client, member_key):
        org = _new_org(client)
        r = _remove(client, member_key, member_email="x@y.example",
                    actor_email=org["owner"], org_slug=org["slug"])
        assert r.status_code == 400, r.text

    def test_the_operator_must_name_the_org(self, client):
        r = _remove(client, None, member_email="x@y.example")
        assert r.status_code == 400, r.text
        assert "org_slug is required" in r.json()["detail"]

    def test_an_extra_body_field_is_422_never_ignored(self, client, member_key):
        org = _new_org(client)
        r = _remove(client, member_key, member_email="x@y.example",
                    actor_email=org["owner"], role="owner")
        assert r.status_code == 422, r.text


class TestTheRemoveDoorWrites:
    def test_an_invited_member_is_removed_by_the_deployment_arm(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"rm-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        r = _remove(client, member_key, member_email=who,
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"found": True, "previous_status": "invited",
                            "released": [],
                            "owner_transferred_to": None}
        assert _status(db, org_id=org["id"], email=who) == "removed"

    def test_every_live_seat_is_released_and_none_is_deleted(
        self, client, db, member_key
    ):
        """The Core seat from sign-in AND a paid seat: both go, rows stay.

        ⚠️ Mutation-checked: dropping the seat UPDATE from
        ``store.remove_member`` makes this fail with both seats still live.
        """
        org = _new_org(client, core_seats=3)
        who = f"seated-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _resolve(client, resolve_key, email=who).json()[
            "organizations"][0]["seat"] == "allocated"
        with db.begin() as c:
            store.grant_seats(c, org_id=org["id"], plan_slug="sales",
                              quantity=1, reason="test")
            store.try_assign_seat(
                c, org_id=org["id"], plan_slug="sales",
                identity_id=store.ensure_identity(c, email=who),
            )
        assert _live_seats(db, org_id=org["id"], email=who) == ["core", "sales"]

        r = _remove(client, member_key, member_email=who,
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"found": True, "previous_status": "active",
                            "released": ["core", "sales"],
                            "owner_transferred_to": None}
        assert _live_seats(db, org_id=org["id"], email=who) == []
        # Released, not deleted: who held which seat is the invoice's trail.
        assert _seat_rows(db, org_id=org["id"], email=who) == 2

    def test_the_operator_arm_removes_and_audits_as_staff(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"opr-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        r = _remove(client, None, member_email=who, org_slug=org["slug"])
        assert r.status_code == 200, r.text
        assert r.json()["found"] is True
        assert _status(db, org_id=org["id"], email=who) == "removed"
        with db.begin() as c:
            row = c.execute(
                text(
                    "SELECT actor, detail FROM control_audit "
                    "WHERE organization_id = :o AND action = 'member.remove'"
                ),
                {"o": org["id"]},
            ).one()
        # The staff identity, never a member address. This suite signs in
        # with the break-glass token, which `auth._stash` names so.
        assert row[0] == "breakglass"
        assert row[1] == {"email": who, "mode": "remove", "previous_status": "invited",
                          "released": [],
                          "owner_transferred_to": None}

    def test_a_suspended_organization_can_still_remove(
        self, client, db, member_key
    ):
        """Removing frees capacity and grows nothing, like a seat release."""
        org = _new_org(client)
        who = f"susp-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert client.post("/orgs/lifecycle", headers=OP, json={
            "org_slug": org["slug"], "target": "suspended", "reason": "test",
        }).status_code == 200

        r = _remove(client, member_key, member_email=who,
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert _status(db, org_id=org["id"], email=who) == "removed"

    def test_a_deleted_organization_is_refused_on_the_operator_arm(
        self, client, db
    ):
        org = _new_org(client)
        for target in ("cancelled", "deleted"):
            assert client.post("/orgs/lifecycle", headers=OP, json={
                "org_slug": org["slug"], "target": target, "reason": "test",
            }).status_code == 200
        r = _remove(client, None, member_email=org["owner"],
                    org_slug=org["slug"])
        assert r.status_code == 403, r.text
        assert "deleted" in r.json()["detail"]


class TestTheRemoveDoorIsIdempotentAndMintsNothing:
    def test_an_unknown_address_is_found_false_and_mints_no_identity(
        self, client, db, member_key
    ):
        """⚠️ Mutation-checked: swapping ``identity_id_for_email`` for
        ``ensure_identity`` makes this fail with one identity minted."""
        org = _new_org(client)
        who = f"never-{uuid.uuid4().hex[:6]}@x.example"
        r = _remove(client, member_key, member_email=who,
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"found": False, "owner_transferred_to": None}
        assert _identity_count(db, who) == 0

    def test_an_identity_with_no_membership_here_is_found_false(
        self, client, db, member_key
    ):
        """A person the Console knows from ANOTHER org is not this org's."""
        org = _new_org(client)
        other = _new_org(client)
        r = _remove(client, member_key, member_email=other["owner"],
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json() == {"found": False, "owner_transferred_to": None}
        assert _status(db, org_id=other["id"], email=other["owner"]) == "active"

    def test_a_second_remove_is_a_200_that_releases_nothing(
        self, client, db, member_key
    ):
        org = _new_org(client)
        who = f"twice-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _remove(client, member_key, member_email=who,
                       actor_email=org["owner"]).status_code == 200

        again = _remove(client, member_key, member_email=who,
                        actor_email=org["owner"])
        assert again.status_code == 200, again.text
        assert again.json() == {"found": True, "previous_status": "removed",
                                "released": [],
                                "owner_transferred_to": None}

    def test_the_address_is_matched_without_case(self, client, db, member_key):
        org = _new_org(client)
        who = f"cased-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        r = _remove(client, member_key, member_email=who.upper(),
                    actor_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json()["found"] is True
        assert _status(db, org_id=org["id"], email=who) == "removed"


class TestTheRemoveDoorRefusals:
    def test_an_actor_cannot_remove_themselves(self, client, db, member_key):
        """Seeded with a SECOND owner, so the refusal can only be the self
        guard. ⚠️ Mutation-checked: deleting the ``_same_address`` check
        makes this fail (the actor's own row reads ``removed``)."""
        org = _new_org(client)
        second = f"owner2-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=second, role="owner")

        r = _remove(client, member_key, member_email=second.upper(),
                    actor_email=second)
        assert r.status_code == 409, r.text
        assert "cannot remove yourself" in r.json()["detail"]
        assert _status(db, org_id=org["id"], email=second) == "active"

    def test_an_owner_may_go_while_another_active_owner_remains(
        self, client, db
    ):
        """Not the last owner, so nothing is handed on, and a named
        ``new_owner_email`` is IGNORED rather than refused."""
        org = _new_org(client)
        second = f"owner2-{uuid.uuid4().hex[:6]}@x.example"
        bystander = f"by-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=second, role="owner")
        _active_member(db, org_id=org["id"], email=bystander)
        r = _remove(client, None, member_email=org["owner"],
                    org_slug=org["slug"], new_owner_email=bystander)
        assert r.status_code == 200, r.text
        assert r.json()["owner_transferred_to"] is None
        assert _status(db, org_id=org["id"], email=org["owner"]) == "removed"
        assert _role(db, org_id=org["id"], email=bystander) == "member"


def _role(db, *, org_id: str, email: str) -> str | None:
    with db.begin() as c:
        return c.execute(
            text(
                """
                SELECT m.role FROM org_membership m
                JOIN user_identity ui ON ui.id = m.user_identity_id
                WHERE m.organization_id = :o AND ui.email = :e
                """
            ),
            {"o": org_id, "e": email},
        ).scalar_one_or_none()


def _overview(client, db, *, actor: str):
    seat_key = _key(db, deployment_id=_deployment_id(db),
                    capabilities=[SEAT_ADMIN_CAPABILITY])
    return client.post(
        "/registry/seats/overview",
        headers={"Authorization": f"Bearer {seat_key}"},
        json={"actor_email": actor},
    )


class TestTheLastOwnerIsHandedOn:
    """P1-b, the owner's decision of 2026-10-15: "Acting admin inherits".

    Only ``provision`` writes a registry role, so the founder is the only
    registry owner. Removing them used to be refused for good. Now the door
    makes one active member the owner, in the same transaction, and then
    removes the founder. The seat-admin doors gate on ``owner|admin``, so the
    last test of each case proves the heir can open them.
    """

    def test_deployment_arm_with_no_field_the_actor_inherits(
        self, client, db, member_key
    ):
        """⚠️ Mutation-checked: making ``_hand_on_ownership`` skip
        ``store.make_owner`` makes this fail (the heir stays ``member`` and
        the seat overview answers 403)."""
        org = _new_org(client)
        acting = f"acting-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=acting)

        r = _remove(client, member_key, member_email=org["owner"],
                    actor_email=acting)
        assert r.status_code == 200, r.text
        assert r.json()["owner_transferred_to"] == acting
        assert _role(db, org_id=org["id"], email=acting) == "owner"
        assert _status(db, org_id=org["id"], email=org["owner"]) == "removed"
        # The removed founder keeps the role on the removed row.
        assert _role(db, org_id=org["id"], email=org["owner"]) == "owner"
        assert _overview(client, db, actor=acting).status_code == 200

        with db.begin() as c:
            detail = c.execute(
                text(
                    "SELECT detail FROM control_audit WHERE organization_id = :o "
                    "AND action = 'member.remove'"
                ),
                {"o": org["id"]},
            ).scalar_one()
        assert detail["owner_transferred_to"] == acting

    def test_deployment_arm_with_the_field_the_named_member_inherits(
        self, client, db, member_key
    ):
        org = _new_org(client)
        acting = f"acting-{uuid.uuid4().hex[:6]}@x.example"
        heir = f"heir-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=acting)
        _active_member(db, org_id=org["id"], email=heir)

        r = _remove(client, member_key, member_email=org["owner"],
                    actor_email=acting, new_owner_email=heir)
        assert r.status_code == 200, r.text
        assert r.json()["owner_transferred_to"] == heir
        assert _role(db, org_id=org["id"], email=heir) == "owner"
        assert _role(db, org_id=org["id"], email=acting) == "member"
        assert _overview(client, db, actor=heir).status_code == 200

    def test_operator_arm_with_no_field_is_409_and_says_to_name_one(
        self, client, db
    ):
        org = _new_org(client)
        r = _remove(client, None, member_email=org["owner"],
                    org_slug=org["slug"])
        assert r.status_code == 409, r.text
        assert "new_owner_email" in r.json()["detail"]
        assert _status(db, org_id=org["id"], email=org["owner"]) == "active"

    @pytest.mark.parametrize("who", ["stranger", "invited", "target"])
    def test_operator_arm_refuses_a_heir_who_is_not_an_active_other_member(
        self, client, db, member_key, who
    ):
        """400 for an address with no membership here, for a member who is
        not ``active``, and for the target itself. Nothing is written."""
        org = _new_org(client)
        if who == "stranger":
            heir = f"stranger-{uuid.uuid4().hex[:6]}@x.example"
            other = _new_org(client)
            _active_member(db, org_id=other["id"], email=heir)
        elif who == "invited":
            heir = f"inv-{uuid.uuid4().hex[:6]}@x.example"
            assert _add(client, member_key, member_email=heir,
                        actor_email=org["owner"]).status_code == 200
        else:
            heir = org["owner"]

        r = _remove(client, None, member_email=org["owner"],
                    org_slug=org["slug"], new_owner_email=heir)
        assert r.status_code == 400, r.text
        assert "active member" in r.json()["detail"]
        assert _status(db, org_id=org["id"], email=org["owner"]) == "active"
        if who != "target":
            assert _role(db, org_id=org["id"], email=heir) in (None, "member")

    def test_operator_arm_happy_path_promotes_then_removes(
        self, client, db
    ):
        org = _new_org(client)
        heir = f"heir-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=heir)

        r = _remove(client, None, member_email=org["owner"],
                    org_slug=org["slug"], new_owner_email=heir.upper())
        assert r.status_code == 200, r.text
        assert r.json()["found"] is True
        assert r.json()["owner_transferred_to"] == heir.upper()
        assert _role(db, org_id=org["id"], email=heir) == "owner"
        assert _status(db, org_id=org["id"], email=org["owner"]) == "removed"
        assert _overview(client, db, actor=heir).status_code == 200

    def test_the_bootstrap_read_lists_the_org_once_with_the_heir(
        self, client, db, member_key
    ):
        """After a hand-on the org holds two ``role='owner'`` rows. The
        inbound bootstrap read must still list it ONCE, naming the active
        owner. ⚠️ Mutation-checked: dropping ``DISTINCT ON`` lists it twice."""
        org = _new_org(client)
        acting = f"acting-{uuid.uuid4().hex[:6]}@x.example"
        _active_member(db, org_id=org["id"], email=acting)
        assert _remove(client, member_key, member_email=org["owner"],
                       actor_email=acting).status_code == 200

        with db.begin() as c:
            rows = [
                r for r in store.deployment_placed_orgs(
                    c, deployment_id=_deployment_id(db))
                if r["slug"] == org["slug"]
            ]
        assert len(rows) == 1
        assert rows[0]["owner_email"].lower() == acting


class TestARemovedMemberBurnsNoSeatAtSignIn:
    """`deployment_visible_orgs` does not read the membership status (its
    recorded finding), so a removed person still reaches the seat branch of
    resolve. The branch now reads the status and writes no seat."""

    def test_a_removed_member_does_not_retake_a_seat(
        self, client, db, member_key
    ):
        """⚠️ Mutation-checked: deleting ``membership_inert`` from the
        ``seats_locked`` expression makes this fail with ``allocated``."""
        org = _new_org(client, core_seats=3)
        who = f"back-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        assert _resolve(client, resolve_key, email=who).status_code == 200
        assert _remove(client, member_key, member_email=who,
                       actor_email=org["owner"]).status_code == 200
        assert _live_seats(db, org_id=org["id"], email=who) == []

        r = _resolve(client, resolve_key, email=who)
        assert r.status_code == 200, r.text
        assert r.json()["organizations"][0]["seat"] == "not_allocated"
        assert _live_seats(db, org_id=org["id"], email=who) == []
        assert _status(db, org_id=org["id"], email=who) == "removed"

    def test_a_suspended_member_keeps_a_seat_but_gains_none(
        self, client, db, member_key
    ):
        org = _new_org(client, core_seats=3)
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        held = f"held-{uuid.uuid4().hex[:6]}@x.example"
        fresh = f"fresh-{uuid.uuid4().hex[:6]}@x.example"
        for who in (held, fresh):
            assert _add(client, member_key, member_email=who,
                        actor_email=org["owner"]).status_code == 200
        assert _resolve(client, resolve_key, email=held).status_code == 200
        _set_status(db, org_id=org["id"], email=held, status="suspended")
        _set_status(db, org_id=org["id"], email=fresh, status="suspended")

        assert _resolve(client, resolve_key, email=held).json()[
            "organizations"][0]["seat"] == "already_held"
        assert _resolve(client, resolve_key, email=fresh).json()[
            "organizations"][0]["seat"] == "not_allocated"
        assert _live_seats(db, org_id=org["id"], email=fresh) == []

    def test_an_active_member_is_still_seated(self, client, db, member_key):
        """The guard narrows nothing else: the invitee path is unchanged."""
        org = _new_org(client, core_seats=3)
        who = f"ok-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        r = _resolve(client, resolve_key, email=who)
        assert r.json()["organizations"][0]["seat"] == "allocated"


class TestRemoveThenReInviteIsBilledAgain:
    """The whole loop of review round 1, P1-a, end to end on a real database.

    Remove, re-invite, sign in: the person must hold a Core seat again. Before
    the fix the re-invite left the row ``removed``, the resolve wrote no seat,
    and the person worked unbilled.
    """

    def test_remove_reinvite_resolve_allocates_the_seat(
        self, client, db, member_key
    ):
        """⚠️ Mutation-checked: restoring ``ON CONFLICT DO NOTHING`` in
        ``store.add_invited_member`` makes this fail with ``not_allocated``."""
        org = _new_org(client, core_seats=3)
        who = f"loop-{uuid.uuid4().hex[:6]}@x.example"
        resolve_key = _key(db, deployment_id=_deployment_id(db))

        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200
        first = _resolve(client, resolve_key, email=who)
        assert first.json()["organizations"][0]["seat"] == "allocated"

        assert _remove(client, member_key, member_email=who,
                       actor_email=org["owner"]).json()["released"] == ["core"]

        again = _add(client, member_key, member_email=who,
                     actor_email=org["owner"])
        assert again.json() == {"created": False, "status": "invited"}

        back = _resolve(client, resolve_key, email=who)
        assert back.status_code == 200, back.text
        assert back.json()["organizations"][0]["seat"] == "allocated"
        assert _status(db, org_id=org["id"], email=who) == "active"
        assert _live_seats(db, org_id=org["id"], email=who) == ["core"]


class TestTheGatewayClientSpeaksTheRemoveWire:
    def test_remove_member_on_console_lands_end_to_end(
        self, client, db, member_key, monkeypatch
    ):
        """The REAL gateway client into the REAL Console app (finding 8's
        precedent), so a field-name drift between the two halves is red."""
        import asyncio

        import httpx
        from acb_auth import console_resolve as cr

        org = _new_org(client)
        who = f"wire-rm-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.test")
        monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", member_key)
        from acb_common import get_settings

        get_settings.cache_clear()

        from customer_console.main import app as console_app

        def asgi_client():
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=console_app),
                base_url="http://console.test",
                timeout=5.0,
            )

        monkeypatch.setattr(cr, "_new_http_client", asgi_client)
        try:
            status, body = asyncio.run(
                cr.remove_member_on_console(
                    actor_email=org["owner"], member_email=who,
                )
            )
        finally:
            get_settings.cache_clear()
        assert status == 200, body
        assert body["found"] is True
        assert _status(db, org_id=org["id"], email=who) == "removed"


class TestRemovalsOfOneOrgAreSerialised:
    """Review P2: the owner counts are read under a per-org lock.

    Without it, two removals at once both read the counts before either
    writes, and the org can end with no active registry owner. These tests
    are deterministic: one connection HOLDS the lock, and the other side is
    shown to wait for it.
    """

    def test_the_lock_blocks_a_second_holder_of_the_same_org_only(
        self, client, db
    ):
        org = _new_org(client)
        other = _new_org(client)
        holder = db.connect()
        tx = holder.begin()
        try:
            store.lock_org_owners(holder, org_id=org["id"])
            with db.connect() as second:
                with second.begin():
                    second.execute(text("SET LOCAL lock_timeout = '200ms'"))
                    # A different org takes its own lock at once.
                    store.lock_org_owners(second, org_id=other["id"])
                with pytest.raises(Exception) as exc, second.begin():
                    second.execute(text("SET LOCAL lock_timeout = '200ms'"))
                    store.lock_org_owners(second, org_id=org["id"])
                assert "lock timeout" in str(exc.value).lower()
        finally:
            tx.rollback()
            holder.close()

    def test_the_door_waits_for_the_lock_before_it_reads_the_owners(
        self, client, db, member_key
    ):
        """The door takes the lock itself. While another transaction holds
        it, the request does not finish. When it is released, the request
        finishes with a 200.

        ⚠️ Mutation-checked: deleting the ``store.lock_org_owners`` call from
        the door makes this fail, because the request finishes at once.
        """
        import threading

        org = _new_org(client)
        who = f"wait-{uuid.uuid4().hex[:6]}@x.example"
        assert _add(client, member_key, member_email=who,
                    actor_email=org["owner"]).status_code == 200

        holder = db.connect()
        tx = holder.begin()
        store.lock_org_owners(holder, org_id=org["id"])
        result: dict = {}

        def _call() -> None:
            result["r"] = _remove(client, member_key, member_email=who,
                                  actor_email=org["owner"])

        worker = threading.Thread(target=_call)
        worker.start()
        try:
            worker.join(1.0)
            assert worker.is_alive(), (
                "the remove door finished while another transaction held the "
                "org's owner lock, so it does not take the lock"
            )
            assert _status(db, org_id=org["id"], email=who) == "invited"
        finally:
            tx.rollback()
            holder.close()
        worker.join(15.0)
        assert not worker.is_alive()
        assert result["r"].status_code == 200, result["r"].text
        assert _status(db, org_id=org["id"], email=who) == "removed"


def test_the_door_takes_the_lock_before_the_owner_counts() -> None:
    """The source half: the lock call comes before the first count read in
    the door's own body. A lock taken after the counts protects nothing."""
    import inspect

    from customer_console import main

    src = inspect.getsource(main.remove_member_admin)
    assert "store.lock_org_owners(" in src
    assert src.index("store.lock_org_owners(") < src.index(
        "store.active_owner_count("
    )
    assert src.index("store.lock_org_owners(") < src.index(
        "store.membership_status("
    )


# ══════════════════════════════════════════════════════════════════════════════
# Task 6438 — the operator MAKE-OWNER door, ``POST /registry/members/make-owner``.
# R8 for the same reason as the remove door: an advisory lock, a guarded UPDATE
# whose row count is the idempotency claim, and a CITEXT read that must not
# mint. A fake would agree with all of it.
# ══════════════════════════════════════════════════════════════════════════════

def _make_owner(client, headers: dict | None = None, **body) -> object:
    return client.post("/registry/members/make-owner",
                       headers=OP if headers is None else headers, json=body)


def _audit_rows(db, *, org_id: str, action: str) -> list[tuple[str, dict]]:
    with db.begin() as c:
        return [
            (str(r[0]), r[1])
            for r in c.execute(
                text("SELECT actor, detail FROM control_audit "
                     "WHERE organization_id = :o AND action = :a ORDER BY created_at"),
                {"o": org_id, "a": action},
            )
        ]


def _staff_session(db, *, role: str) -> tuple[str, str]:
    """One operator with one live session. Returns ``(token, email)``."""
    from datetime import UTC, datetime, timedelta

    from customer_console import operator_sessions

    email = f"op-{uuid.uuid4().hex[:8]}@fracktal.in"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with db.begin() as c:
        operator_id = str(c.execute(
            text("INSERT INTO operator (email, role, status) "
                 "VALUES (:e, :r, 'active') RETURNING id"),
            {"e": email, "r": role},
        ).scalar_one())
        store.operator_session_insert(
            c, operator_id=operator_id, prefix=issued.prefix,
            key_hash=issued.key_hash, expires_at=now + timedelta(hours=1),
        )
    return issued.token, email


class TestTheMakeOwnerDoor:
    def test_an_active_member_becomes_owner_and_the_founder_stays(self, client, db):
        org = _new_org(client)
        who = f"colleague@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who, role="admin")

        r = _make_owner(client, org_slug=org["slug"], member_email=who)

        assert r.status_code == 200, r.text
        assert r.json()["changed"] is True
        assert r.json()["role"] == "owner"
        assert _role(db, org_id=org["id"], email=who) == "owner"
        # Additive: the owner the org had is still an active owner.
        assert _role(db, org_id=org["id"], email=org["owner"]) == "owner"
        assert _status(db, org_id=org["id"], email=org["owner"]) == "active"
        rows = _audit_rows(db, org_id=org["id"], action="member.make_owner")
        assert len(rows) == 1
        assert rows[0][1]["email"] == who

    def test_an_invited_member_may_become_owner_and_stays_invited(
        self, client, db
    ):
        org = _new_org(client)
        who = f"invitee@{org['slug']}.example"
        added = client.post("/registry/members", headers=OP,
                            json={"org_slug": org["slug"], "member_email": who})
        assert added.status_code == 200, added.text

        r = _make_owner(client, org_slug=org["slug"], member_email=who)

        assert r.status_code == 200, r.text
        assert r.json()["status"] == "invited"
        assert _role(db, org_id=org["id"], email=who) == "owner"
        assert _status(db, org_id=org["id"], email=who) == "invited"

    def test_a_repeat_is_a_no_change_with_no_second_audit_row(self, client, db):
        org = _new_org(client)
        who = f"twice@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)

        first = _make_owner(client, org_slug=org["slug"], member_email=who)
        second = _make_owner(client, org_slug=org["slug"], member_email=who)

        assert first.json()["changed"] is True
        assert second.status_code == 200, second.text
        assert second.json()["changed"] is False
        assert len(_audit_rows(db, org_id=org["id"], action="member.make_owner")) == 1

    def test_the_founder_is_already_owner_so_nothing_is_written(self, client, db):
        org = _new_org(client)
        r = _make_owner(client, org_slug=org["slug"], member_email=org["owner"])
        assert r.status_code == 200, r.text
        assert r.json()["changed"] is False
        assert _role(db, org_id=org["id"], email=org["owner"]) == "owner"
        assert _audit_rows(db, org_id=org["id"], action="member.make_owner") == []

    def test_a_non_member_is_409_and_no_identity_is_minted(self, client, db):
        org = _new_org(client)
        stranger = f"stranger-{uuid.uuid4().hex[:6]}@nowhere.example"
        r = _make_owner(client, org_slug=org["slug"], member_email=stranger)
        assert r.status_code == 409, r.text
        assert _identity_count(db, stranger) == 0

    def test_a_member_of_another_org_is_409(self, client, db):
        mine = _new_org(client)
        other = _new_org(client)
        r = _make_owner(client, org_slug=mine["slug"], member_email=other["owner"])
        assert r.status_code == 409, r.text
        assert _role(db, org_id=mine["id"], email=other["owner"]) is None

    @pytest.mark.parametrize("held", ["removed", "suspended"])
    def test_a_removed_or_suspended_member_is_409(self, client, db, held):
        org = _new_org(client)
        who = f"held@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        _set_status(db, org_id=org["id"], email=who, status=held)

        r = _make_owner(client, org_slug=org["slug"], member_email=who)

        assert r.status_code == 409, r.text
        assert _role(db, org_id=org["id"], email=who) == "member"

    def test_an_unknown_org_is_404(self, client):
        r = _make_owner(client, org_slug=f"nope-{uuid.uuid4().hex[:6]}",
                        member_email="a@b.example")
        assert r.status_code == 404, r.text

    def test_no_operator_credential_is_refused(self, client, db):
        org = _new_org(client)
        who = f"noauth@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        r = _make_owner(client, headers={}, org_slug=org["slug"], member_email=who)
        assert r.status_code == 401, r.text
        assert _role(db, org_id=org["id"], email=who) == "member"

    def test_a_deployment_key_is_refused(self, client, db, member_key):
        org = _new_org(client)
        who = f"boxkey@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        r = _make_owner(client, headers={"Authorization": f"Bearer {member_key}"},
                        org_slug=org["slug"], member_email=who)
        assert r.status_code == 401, r.text
        assert _role(db, org_id=org["id"], email=who) == "member"

    def test_a_role_in_the_body_is_422(self, client, db):
        org = _new_org(client)
        r = _make_owner(client, org_slug=org["slug"], member_email=org["owner"],
                        role="member")
        assert r.status_code == 422, r.text

    def test_an_editor_session_writes_and_the_audit_row_names_them(
        self, client, db
    ):
        org = _new_org(client)
        who = f"bysession@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        token, staff = _staff_session(db, role="editor")

        r = _make_owner(client, headers={"Authorization": f"Bearer {token}"},
                        org_slug=org["slug"], member_email=who)

        assert r.status_code == 200, r.text
        rows = _audit_rows(db, org_id=org["id"], action="member.make_owner")
        assert [a for a, _ in rows] == [staff]

    def test_a_viewer_session_is_403(self, client, db):
        org = _new_org(client)
        who = f"viewer@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        token, _ = _staff_session(db, role="viewer")

        r = _make_owner(client, headers={"Authorization": f"Bearer {token}"},
                        org_slug=org["slug"], member_email=who)

        assert r.status_code == 403, r.text
        assert _role(db, org_id=org["id"], email=who) == "member"

    def test_the_door_waits_for_the_owner_lock(self, client, db):
        import threading

        org = _new_org(client)
        who = f"locked@{org['slug']}.example"
        _active_member(db, org_id=org["id"], email=who)
        holder = db.connect()
        tx = holder.begin()
        store.lock_org_owners(holder, org_id=org["id"])
        result: dict = {}

        def _call() -> None:
            result["r"] = _make_owner(client, org_slug=org["slug"], member_email=who)

        worker = threading.Thread(target=_call)
        worker.start()
        try:
            worker.join(1.0)
            assert worker.is_alive(), "the make-owner door does not take the owner lock"
            assert _role(db, org_id=org["id"], email=who) == "member"
        finally:
            tx.rollback()
            holder.close()
        worker.join(15.0)
        assert not worker.is_alive()
        assert result["r"].status_code == 200, result["r"].text
        assert _role(db, org_id=org["id"], email=who) == "owner"
