"""CP-2a — the organization lifecycle, and what each state permits.

Spec: ``customer_console.md`` §4.1d · ``saas_operations_doctrine.md`` §2.1.

Two properties carry most of the weight:

  * **`suspended` locks features but keeps login working.** A suspended customer
    who cannot log in cannot pay you — cannot see the invoice, cannot update a
    card, cannot export. Locking them out converts a recoverable billing problem
    into a churned account.
  * **Nothing reaches `deleted` except through `cancelled`.** The export window
    cannot be skipped by any sequence of operator actions, because the graph has
    no edge that skips it.
"""
from __future__ import annotations

import logging
import os
import uuid

import pytest

pytest.importorskip("fastapi")
from customer_console import auth, lifecycle
from customer_console.auth import SHARED_TOKEN_ACTOR
from customer_console.keys import split_key
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}



# ── The state machine itself (pure — runs without a database) ───────────────

class TestTheStateMachine:
    def test_suspended_keeps_login_open_and_locks_everything_else(self):
        caps = lifecycle.capabilities_of("suspended")
        assert caps.can_sign_in is True      # they must be able to come and pay
        assert caps.can_use_ai is False
        assert caps.can_write_seats is False
        assert caps.data_retained is True

    def test_cancelled_still_signs_in_because_that_is_the_export_window(self):
        caps = lifecycle.capabilities_of("cancelled")
        assert caps.can_sign_in is True
        assert caps.data_retained is True

    def test_past_due_still_works_because_a_cut_off_customer_does_not_pay(self):
        caps = lifecycle.capabilities_of("past_due")
        assert (caps.can_sign_in, caps.can_use_ai, caps.can_write_seats) == \
            (True, True, True)

    def test_deleted_permits_nothing(self):
        caps = lifecycle.capabilities_of("deleted")
        assert not any((caps.can_sign_in, caps.can_use_ai,
                        caps.can_write_seats, caps.data_retained))

    def test_an_unknown_state_fails_CLOSED(self):
        # A hand-edited column, or a state added to the schema and not here,
        # must not read as "allowed".
        caps = lifecycle.capabilities_of("banana")
        assert not any((caps.can_sign_in, caps.can_use_ai, caps.data_retained))

    def test_deletion_is_reachable_ONLY_from_cancelled(self):
        """The export window cannot be skipped, by construction."""
        for state in lifecycle.STATES:
            if state == "cancelled":
                assert lifecycle.can_transition(state, "deleted") is True
            else:
                assert lifecycle.can_transition(state, "deleted") is False, state

    def test_suspension_is_recoverable(self):
        assert lifecycle.can_transition("suspended", "active") is True

    def test_a_cancelled_org_can_change_its_mind_inside_the_window(self):
        assert lifecycle.can_transition("cancelled", "active") is True

    def test_deleted_is_terminal(self):
        for target in lifecycle.STATES:
            assert lifecycle.can_transition("deleted", target) is False

    def test_an_off_graph_move_raises(self):
        with pytest.raises(lifecycle.TransitionRefused):
            lifecycle.assert_transition("past_due", "deleted")


# ── Over HTTP, against a real database ──────────────────────────────────────

pytestmark_db = pytest.mark.skipif(
    not _URL,
    reason=("CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
            "A skip here is not a pass; CI must set it."),
)


@pytest.fixture(scope="module", autouse=True)
def _schema():
    if not _URL:
        return
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    from customer_console.main import app
    return TestClient(app)


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def box(db):
    """The deployment this suite provisions onto, ensured per test.

    Per test rather than per module because
    ``test_nothing_infers_the_deployment_from_there_being_exactly_one``
    empties the table to build the world a sole-deployment heuristic would have
    guessed right in.
    """
    with db.begin() as c:
        ensure_deployment(c)
    return DEFAULT_DEPLOYMENT_LABEL


@pytest.fixture
def org(client, box):
    slug = f"lc-{uuid.uuid4().hex[:8]}"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": f"o@{slug}.com",
        "core_seats": 5, "deployment_label": box})
    assert r.status_code == 200, r.text
    return slug


def _move(client, slug, target, **kw):
    return client.post("/orgs/lifecycle", headers=OP,
                       json={"org_slug": slug, "target": target, "reason": "test", **kw})


def _provision(client, slug: str, label: str, **extra):
    """POST ``/orgs/provision`` for *slug* onto *label*, unasserted.

    Unasserted on purpose: half this section's subjects are refusals, and a
    helper that asserted 200 could only be used by the happy path.
    """
    body = {"slug": slug, "name": "N", "owner_email": f"o@{slug}.com",
            "deployment_label": label}
    body.update(extra)
    return client.post("/orgs/provision", headers=OP, json=body)


def _placement(db, slug: str) -> dict | None:
    """The placement row for *slug*, joined back through the organization."""
    with db.begin() as c:
        row = c.execute(
            text(
                "SELECT d.label AS label, p.database_target AS database_target,"
                "       p.moved_at AS moved_at "
                "  FROM organization o "
                "  JOIN org_placement p ON p.organization_id = o.id "
                "  JOIN deployment d ON d.id = p.deployment_id "
                " WHERE o.slug = :s"
            ),
            {"s": slug},
        ).mappings().first()
    return dict(row) if row else None


def _placement_rows(db, slug: str) -> int:
    with db.begin() as c:
        return c.execute(
            text(
                "SELECT count(*) FROM org_placement p "
                "  JOIN organization o ON o.id = p.organization_id "
                " WHERE o.slug = :s"
            ),
            {"s": slug},
        ).scalar_one()


def _orgs(db, slug: str) -> int:
    with db.begin() as c:
        return c.execute(
            text("SELECT count(*) FROM organization WHERE slug = :s"),
            {"s": slug},
        ).scalar_one()


def _members(db, slug: str) -> list[tuple[str, str]]:
    with db.begin() as c:
        return sorted(
            (r[0], r[1])
            for r in c.execute(
                text(
                    "SELECT i.email, m.role FROM org_membership m "
                    "  JOIN organization o ON o.id = m.organization_id "
                    "  JOIN user_identity i ON i.id = m.user_identity_id "
                    " WHERE o.slug = :s"
                ),
                {"s": slug},
            ).all()
        )


def _owner_emails(db, slug: str) -> list[str]:
    return sorted(e for e, role in _members(db, slug) if role == "owner")


def _live_seat_emails(db, slug: str) -> list[str]:
    with db.begin() as c:
        return sorted(
            r[0]
            for r in c.execute(
                text(
                    "SELECT i.email FROM seat_assignment a "
                    "  JOIN organization o ON o.id = a.organization_id "
                    "  JOIN user_identity i ON i.id = a.user_identity_id "
                    " WHERE o.slug = :s AND a.released_at IS NULL"
                ),
                {"s": slug},
            ).all()
        )


def _provision_audit(db, slug: str) -> list[tuple[str, str]]:
    """Every ``org.provision`` audit row for *slug*, as ``(actor, detail)``."""
    with db.begin() as c:
        return [
            (r[0], r[1])
            for r in c.execute(
                text(
                    "SELECT a.actor, a.detail::text FROM control_audit a "
                    "  JOIN organization o ON o.id = a.organization_id "
                    " WHERE o.slug = :s AND a.action = 'org.provision' "
                    " ORDER BY a.created_at, a.detail::text"
                ),
                {"s": slug},
            ).all()
        ]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _provision_as(client, token: str, *, slug: str, **extra):
    """POST ``/orgs/provision`` under an ARBITRARY credential, unasserted.

    The sibling of :func:`_provision`, which is the operator's, and
    deliberately not merged with it (WS-31 CP-2c slice 1). The operator body
    always carries a ``deployment_label`` and the deployment-key body must
    never carry one — a single helper with an optional label would turn the
    one difference between the two arms into a keyword argument nobody reads,
    and the arm a call exercises would stop being legible at the call site.
    """
    body = {"slug": slug, "name": "N", "owner_email": f"o@{slug}.com"}
    body.update(extra)
    return client.post("/orgs/provision", headers=_bearer(token), json=body)


@pytestmark_db
class TestProvisioningLeavesACompleteAccount:
    def test_a_new_org_starts_in_trial_with_a_subscription(self, client, org, db):
        # Without a subscription row every billing surface has to invent a
        # default, which is how two surfaces come to disagree about trial state.
        with db.begin() as c:
            row = c.execute(text(
                "SELECT o.status, s.status, s.trial_ends_at IS NOT NULL "
                "FROM organization o JOIN org_subscription s "
                "ON s.organization_id = o.id WHERE o.slug = :g"), {"g": org}).first()
        assert row == ("trial", "trial", True)

    def test_provisioning_records_a_resumable_run(self, client, org, db):
        with db.begin() as c:
            row = c.execute(text(
                "SELECT status, steps_done FROM provisioning_run "
                "WHERE idempotency_key = :k"), {"k": f"provision:{org}"}).first()
        assert row[0] == "complete"
        assert "subscription" in row[1]
        # Slice 4's step is recorded for symmetry with the existing array.
        # NOTHING reads steps_done today (review-measured: one INSERT, two test
        # assertions, no production reader) — the resume path is CP-2a's owed
        # step-kill clause, and this assertion only pins the array's shape.
        assert "placement" in row[1]

    def test_re_provisioning_does_not_create_a_second_run_or_org(
        self, client, org, db, box
    ):
        assert _provision(client, org, box).status_code == 200
        with db.begin() as c:
            runs = c.execute(text(
                "SELECT count(*) FROM provisioning_run WHERE idempotency_key = :k"),
                {"k": f"provision:{org}"}).scalar_one()
            orgs = c.execute(text(
                "SELECT count(*) FROM organization WHERE slug = :g"),
                {"g": org}).scalar_one()
        assert (runs, orgs) == (1, 1)


@pytestmark_db
class TestProvisioningPlacesTheOrganization:
    """WS-29 MT-1j slice 4a — the Console-side half that was missing.

    Spec: ``saas_multitenancy.md`` §11 MT-1j slice 4 (done-when 4a) · D46.6.

    Until 2026-08-19 nothing in the tree wrote ``org_placement`` and
    ``store.deployment_visible_orgs`` inner-joins it, so an organization
    created through this route could **never** be resolved by any deployment
    key — CP-2b's resolve arm returned nothing for it forever, failing closed
    in a way that reads as "the Console is down". The end of that chain is
    fenced one suite over
    (``test_customer_console_resolve.py::TestProvisioningIsWhatPlacesAnOrg``);
    what is fenced here is the write itself and its two refusals.

    R8 throughout: every subject below is a conflict target, an inner join, a
    NULLable column or a unique index — the class of thing a hermetic fake
    agrees with whatever it is handed.
    """

    def test_provisioning_places_the_org_on_the_named_deployment(
        self, client, org, db, box
    ):
        """Exactly one row, on the deployment the operator named, target NULL."""
        assert _placement_rows(db, org) == 1

        row = _placement(db, org)
        assert row is not None, "provisioning wrote no org_placement row"
        assert row["label"] == box
        # `database_target` is left NULL by slice 4 — stated, not forgotten. Day
        # one every row resolves to the same target and the INDIRECTION is the
        # point; a value arrives when a real need names one.
        assert row["database_target"] is None

    def test_re_provisioning_the_same_label_leaves_the_row_untouched(
        self, client, org, db, box
    ):
        """Idempotent on the SLUG, and ``moved_at`` is the evidence.

        ``ON CONFLICT (organization_id) DO NOTHING`` — not ``DO UPDATE``. A
        re-run that refreshed ``moved_at`` would make "when was this customer
        moved" answer "whenever the signup form was last retried", which is the
        one question that column exists to answer.
        """
        before = _placement(db, org)

        assert _provision(client, org, box).status_code == 200

        after = _placement(db, org)
        assert _placement_rows(db, org) == 1
        assert after == before

    def test_re_provisioning_a_different_label_is_refused_and_moves_nothing(
        self, client, org, db
    ):
        """409 — provisioning never MOVES a placement (D46.6 item 4).

        A move is a separate operator act with its own semantics, owned by a
        future placement ticket. The refusal is what makes that true: with
        ``DO NOTHING`` alone the second call would answer 200 while the
        organization stayed exactly where it was, and the operator would
        believe they had moved a customer.
        """
        before = _placement(db, org)
        with db.begin() as c:
            ensure_deployment(c, label="second-box")

        r = _provision(client, org, "second-box")

        assert r.status_code == 409, r.text
        assert _placement(db, org) == before
        assert _placement_rows(db, org) == 1

    def test_an_unknown_deployment_label_is_404_naming_the_label(
        self, client, db
    ):
        """The operator idiom ``_org_id`` already ships (``main.py:449-455``).

        This credential is cross-org by design, so naming what it asked about
        is not an existence oracle — ``customer_console.md`` CP-9 clause 7 is
        the authority and calls this "the contrast, not the precedent". Ruled
        at the 2026-08-19 re-audit, which found the earlier "collapsed refusal"
        wording untestable and contradicting that clause.

        And the refusal is TOTAL: the organization is not half-created on the
        way to it.
        """
        slug = f"ghost-{uuid.uuid4().hex[:8]}"

        r = _provision(client, slug, "no-such-box")

        assert r.status_code == 404, r.text
        assert "no-such-box" in r.json()["detail"]
        with db.begin() as c:
            assert c.execute(
                text("SELECT count(*) FROM organization WHERE slug = :s"),
                {"s": slug},
            ).scalar_one() == 0

    def test_nothing_infers_the_deployment_from_there_being_exactly_one(
        self, client, db
    ):
        """Adjudication item 3 — the world a heuristic would have GOT RIGHT.

        ``count(deployment) = 1`` is forbidden **by name**: it would be a
        fourth copy of the sole-organization guess this same ticket retires
        (``key_store.py:114-139`` · ``model_config.py:40-48`` ·
        ``acb_common/placement.py:46-50``), and it silently mis-places every
        organization the day a second box exists. Asserting either refusal
        against a database holding several deployments would prove nothing —
        the heuristic refuses there too. So the table is emptied and exactly
        one row is left, which is the only state in which a guess is
        indistinguishable from a rule.

        **Two clauses, because "no arm may infer" has two arms**, and the
        second was found missing by mutation: substituting a
        ``count(*) = 1`` fallback for the 404 left every other fence in this
        file green, because they all run against a database with many
        deployments.

        ⚠️ **Clause (a) AMENDED 2026-08-19 by WS-31 CP-2c slice 1 (D46.6 item
        1, ruled in `customer_console.md` in writing — not by an implementer
        in silence).** It pinned **422**, i.e. *pydantic refuses before the
        handler runs, so there is no code path in which a count could be
        consulted*. A two-arm route cannot keep that: the deployment-key arm
        has to **refuse** a presented label, which a required field makes
        unexpressible, so ``deployment_label`` became ``str | None`` on the
        ``ResolveRequest.org_slug`` precedent and the refusal moved into the
        handler as a **400**.

        That is a strictly weaker starting point and the clause is written to
        say so: the handler now *does* run with no label, so what is asserted
        is that it refuses **there** rather than reaching for the sole
        deployment. The mutation is unchanged and still the proof — plant a
        ``count(*) = 1`` fallback and this test must go red.

        ⚠️ The wipe is safe because every suite that provisions ensures its
        deployment row **per test** (``_box`` here and in the four sibling
        suites), and because these files run serially. It is the reason those
        fixtures are function-scoped.
        """
        with db.begin() as c:
            c.execute(text("DELETE FROM deployment_key"))
            c.execute(text("DELETE FROM org_placement"))
            # Migration 038: the app twin of `org_placement` names a box too.
            # The Aroh suite rebuilds its box and its rows per test.
            c.execute(text("DELETE FROM org_app"))
            c.execute(text("DELETE FROM sandbox_step"))
            c.execute(text("DELETE FROM deployment"))
            ensure_deployment(c, label="sole-box")
            assert c.execute(
                text("SELECT count(*) FROM deployment")
            ).scalar_one() == 1

        # (a) The field is missing, and since slice 1 of CP-2c the HANDLER is
        # what refuses it — 400, naming the field. The count is reachable from
        # here in a way it was not when pydantic refused first, which is
        # exactly why this clause is the one the mutation is aimed at.
        missing = f"nolabel-{uuid.uuid4().hex[:8]}"
        r = client.post("/orgs/provision", headers=OP, json={
            "slug": missing, "name": "N", "owner_email": f"o@{missing}.com"})
        assert r.status_code == 400, r.text
        assert "deployment_label" in r.text

        # (b) The field names a box that does not exist. Still 404 — the sole
        # deployment is NOT a fallback, and the organization is not placed on
        # it behind the operator's back.
        unknown = f"unknown-{uuid.uuid4().hex[:8]}"
        r = _provision(client, unknown, "not-the-sole-box")
        assert r.status_code == 404, r.text

        with db.begin() as c:
            assert c.execute(
                text("SELECT count(*) FROM organization WHERE slug IN "
                     "(:a, :b)"),
                {"a": missing, "b": unknown},
            ).scalar_one() == 0
            assert c.execute(
                text("SELECT count(*) FROM org_placement")
            ).scalar_one() == 0


def _rows(db) -> dict[str, list[str]]:
    """Every row of every Console table, as text. A count agrees with an
    update in place, so "writes nothing" compares the rows themselves."""
    out: dict[str, list[str]] = {}
    with db.connect() as c:
        tables = c.execute(text(
            "SELECT quote_ident(tablename) FROM pg_tables "
            "WHERE schemaname = 'public' ORDER BY 1")).scalars().all()
        for table in tables:
            out[table] = list(c.execute(
                text(f"SELECT t::text FROM {table} t ORDER BY 1")).scalars())
    return out


def _only_the_repeats(db, before: dict[str, list[str]], *, staff: int) -> None:
    """Nothing moved since *before*, but for *staff* records that say so.

    A repeat by a staff person writes its record with ``changed: false`` (task
    7024). A repeat by a box writes none: its signup form is public.
    """
    was, now = dict(before), _rows(db)
    new = set(now.pop("control_audit")) - set(was.pop("control_audit"))
    assert now == was
    assert len(new) == staff
    for row in new:
        assert "org.provision" in row and '""changed"": false' in row, row


def _grants(db, slug: str) -> list[tuple[str, int, str, str]]:
    """Each seat grant of *slug*: plan, quantity, reason and the whole row as
    text. ``seat_grant`` is append-only, so two equal lists mean no write."""
    with db.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT g.plan_slug, g.quantity_purchased, g.reason, g::text "
            "  FROM seat_grant g JOIN organization o ON o.id = g.organization_id "
            " WHERE o.slug = :s ORDER BY g::text"), {"s": slug})]


def _org_sql(db, sql: str, slug: str) -> None:
    """Run *sql* with ``:org`` bound to the id of *slug*."""
    with db.begin() as c:
        c.execute(text(sql.replace(
            ":org", "(SELECT id FROM organization WHERE slug = :s)")), {"s": slug})


@pytestmark_db
class TestACreateWritesOnceOrRefuses:
    """SGN-8 (task 6621, ``signin_and_joining.md`` §4.6): the Console half.

    It is NOT dark. Both products get it at the release, on both arms.
    """

    @pytest.fixture
    def arm(self, request, client, db, box):
        """``press(slug, **body)`` on one arm. The deployment key is on *box*,
        so the two arms act on the same organization."""
        if request.param == "operator":
            return lambda slug, **kw: _provision(client, slug, box, **kw)
        with db.begin() as c:
            token = mint_deployment_key(
                c, deployment_id=ensure_deployment(c),
                capabilities=[auth.PROVISION_CAPABILITY])
        return lambda slug, **kw: _provision_as(client, token, slug=slug, **kw)

    both = pytest.mark.parametrize("arm", ["operator", "deployment"], indirect=True)

    @both
    def test_a_repeat_changes_nothing_and_says_so(self, arm, db, request):
        slug = f"once-{uuid.uuid4().hex[:8]}"
        first = arm(slug)
        assert first.status_code == 200, first.text
        assert first.json()["created"] is True
        before = _rows(db)

        again = arm(slug, name="Another Name", core_seats=9)

        assert again.status_code == 200, again.text
        assert again.json() == {
            "organization_id": first.json()["organization_id"],
            "slug": slug, "created": False}
        staff = request.node.callspec.params["arm"] == "operator"
        _only_the_repeats(db, before, staff=int(staff))

    @both
    @pytest.mark.parametrize("state", ["cancelled", "deleted"])
    def test_a_customer_that_left_is_refused_and_nothing_is_written(self, arm, db, state):
        slug = f"gone-{uuid.uuid4().hex[:8]}"
        assert arm(slug).status_code == 200
        _org_sql(db, f"UPDATE organization SET status = '{state}' WHERE id = :org", slug)
        # The row that a resume would write again.
        _org_sql(db, "DELETE FROM org_subscription WHERE organization_id = :org", slug)
        before = _rows(db)
        r = arm(slug)
        assert r.status_code == 409, r.text
        after = _rows(db)
        # A refused staff act leaves its one `refused` row (CP-12c). A box
        # that is refused leaves none.
        new = set(after.pop("control_audit")) - set(before.pop("control_audit"))
        assert after == before
        if len(new) == 1:
            assert f"'{state}'" in r.json()["detail"]
        else:
            assert new == set()
            assert r.json() == {"detail": "slug unavailable"}

    @both
    def test_a_new_company_starts_with_five_seats_and_the_owner_takes_one(self, arm, db):
        """SGN-6 (task 6619, ``signin_and_joining.md`` §4.5)."""
        slug = f"five-{uuid.uuid4().hex[:8]}"
        assert arm(slug).json()["created"] is True
        assert [(p, q, r) for p, q, r, _row in _grants(db, slug)] == [
            ("core", 5, "provision")]
        assert _live_seat_emails(db, slug) == [f"o@{slug}.com"]

    @both
    @pytest.mark.parametrize("half_made", [
        None, "seat_assignment", "org_subscription", "org_placement",
        "org_membership", "provisioning_run"])
    @pytest.mark.parametrize(("seats", "extra"), [
        (1, []), (25, []), (1, [("pro", 2)]), (25, [("core", -20)])])
    def test_a_company_that_exists_keeps_every_grant(
        self, arm, db, seats, extra, half_made
    ):
        """SGN-6: the 5 is for a NEW company only. A create with no
        ``core_seats`` on a company that exists writes no grant, when it is
        complete and when a row of it is missing."""
        slug = f"keep-{uuid.uuid4().hex[:8]}"
        assert arm(slug, core_seats=seats).status_code == 200
        for plan, quantity in extra:
            _org_sql(db, "INSERT INTO seat_grant (organization_id, plan_slug, "
                         f"quantity_purchased, reason) VALUES (:org, '{plan}', {quantity}, 'test')",
                     slug)
        if half_made is not None:
            _org_sql(db, "DELETE FROM seat_assignment WHERE organization_id = :org", slug)
            if half_made != "seat_assignment":
                _org_sql(db, f"DELETE FROM {half_made} WHERE organization_id = :org", slug)
            else:
                # A complete org is not resumed, so the run row goes too.
                _org_sql(db, "DELETE FROM provisioning_run WHERE organization_id = :org", slug)
        before = _grants(db, slug)
        assert len(before) == 1 + len(extra)

        r = arm(slug)

        assert r.status_code == 200, r.text
        assert r.json()["created"] is False
        assert _grants(db, slug) == before
        assert _live_seat_emails(db, slug) == [f"o@{slug}.com"]

    @both
    def test_a_company_whose_core_seats_all_moved_gets_no_new_ones(self, arm, db):
        """SGN-6: the Core grants sum to ZERO after a move to another tier. The
        rows exist, so a resumed create must not read zero as "never granted"."""
        slug = f"moved-{uuid.uuid4().hex[:8]}"
        assert arm(slug, core_seats=25).status_code == 200
        for plan, quantity in (("core", -25), ("pro", 25)):
            _org_sql(db, "INSERT INTO seat_grant (organization_id, plan_slug, "
                         f"quantity_purchased, reason) VALUES (:org, '{plan}', {quantity}, 'test')",
                     slug)
        _org_sql(db, "UPDATE seat_assignment SET plan_slug = 'pro' WHERE organization_id = :org",
                 slug)
        _org_sql(db, "DELETE FROM provisioning_run WHERE organization_id = :org", slug)
        before = _grants(db, slug)
        assert len(before) == 3

        r = arm(slug)

        assert r.status_code == 200, r.text
        assert _grants(db, slug) == before
        assert _live_seat_emails(db, slug) == [f"o@{slug}.com"]

    def test_a_second_address_never_becomes_a_co_owner(self, client, org, db, box):
        """Before SGN-8 the operator arm wrote a second owner in silence."""
        before = _members(db, org)
        other = f"second@{org}.com"
        r = _provision(client, org, box, owner_email=other)
        assert r.status_code == 409, r.text
        assert "already has an owner" in r.json()["detail"]
        # The refusal is kept in the audit trail, and it holds no typed address.
        assert other not in r.text
        assert _members(db, org) == before

    def test_each_of_two_owners_may_repeat_on_the_operator_arm(self, client, org, db, box):
        """"Make owner" (task 6438) gives an org a second owner. It is not a
        conflict, and the match ignores case (CITEXT)."""
        with db.begin() as c:
            c.execute(text(
                "WITH i AS (INSERT INTO user_identity (email) VALUES (:e) RETURNING id) "
                "INSERT INTO org_membership (organization_id, user_identity_id, role, status) "
                "SELECT o.id, i.id, 'owner', 'active' FROM organization o, i WHERE o.slug = :s"),
                {"e": f"co@{org}.com", "s": org})
        before = _rows(db)
        for who in (f"o@{org}.com", f"CO@{org}.com"):
            r = _provision(client, org, box, owner_email=who)
            assert r.status_code == 200, r.text
            assert r.json()["created"] is False
        _only_the_repeats(db, before, staff=2)

    @both
    @pytest.mark.parametrize("missing", [
        "org_placement", "org_membership", "seat_grant", "org_subscription", "provisioning_run"])
    def test_a_half_made_org_is_completed(self, arm, db, missing, request):
        slug = f"half-{uuid.uuid4().hex[:8]}"
        assert arm(slug).status_code == 200
        _org_sql(db, "DELETE FROM seat_assignment WHERE organization_id = :org", slug)
        _org_sql(db, f"DELETE FROM {missing} WHERE organization_id = :org", slug)
        r = arm(slug)
        assert r.status_code == 200, r.text
        assert r.json()["created"] is False
        assert _placement_rows(db, slug) == 1
        assert _owner_emails(db, slug) == [f"o@{slug}.com"]
        assert _live_seat_emails(db, slug) == [f"o@{slug}.com"]
        before = _rows(db)
        assert arm(slug).status_code == 200
        # A repeat that moves a row means that the resume left the org incomplete.
        staff = request.node.callspec.params["arm"] == "operator"
        _only_the_repeats(db, before, staff=int(staff))

    @both
    def test_a_full_pool_refuses_the_owner_as_the_seat_doors_do(self, arm, db, request):
        """The owner seat passes ``decide_assignment``. The one seat is taken
        by another person, so the owner cannot take a second one."""
        slug = f"full-{uuid.uuid4().hex[:8]}"
        assert arm(slug, core_seats=1).status_code == 200
        with db.begin() as c:
            taker = c.execute(text(
                "INSERT INTO user_identity (email) VALUES (:e) RETURNING id"),
                {"e": f"taker@{slug}.com"}).scalar_one()
            c.execute(text(
                "UPDATE seat_assignment SET user_identity_id = :i WHERE organization_id = "
                "(SELECT id FROM organization WHERE slug = :s)"), {"i": taker, "s": slug})
        _org_sql(db, "DELETE FROM provisioning_run WHERE organization_id = :org", slug)
        r = arm(slug)
        assert r.status_code == 409, r.text
        assert _live_seat_emails(db, slug) == [f"taker@{slug}.com"]
        with db.begin() as c:
            assert c.execute(text(
                "SELECT count(*) FROM provisioning_run WHERE idempotency_key = :k"),
                {"k": f"provision:{slug}"}).scalar_one() == 0, "a refusal left a write"
        if request.node.callspec.params["arm"] == "operator":
            detail = r.json()["detail"]
            assert detail["reason"] == "seat_cap_exceeded"
            assert (detail["buy_more"]["purchased"], detail["buy_more"]["assigned"]) == (1, 1)
        else:
            assert r.json() == {"detail": "slug unavailable"}

    @pytest.mark.parametrize(("held", "seat"), [
        ("removed", []), ("suspended", []), ("active", ["o"])])
    def test_a_removed_or_suspended_owner_gets_no_seat(self, client, org, db, box, held, seat):
        _org_sql(db, "DELETE FROM seat_assignment WHERE organization_id = :org", org)
        _org_sql(db, "DELETE FROM provisioning_run WHERE organization_id = :org", org)
        _org_sql(db, f"UPDATE org_membership SET status = '{held}' WHERE organization_id = :org",
                 org)
        assert _provision(client, org, box).status_code == 200
        assert [e.split("@")[0] for e in _live_seat_emails(db, org)] == seat

    def test_a_suspended_org_is_resumed_with_no_seat_write(self, client, org, db, box):
        """``suspended`` may be provisioned and may not write seats."""
        _org_sql(db, "DELETE FROM seat_assignment WHERE organization_id = :org", org)
        _org_sql(db, "DELETE FROM provisioning_run WHERE organization_id = :org", org)
        _org_sql(db, "UPDATE organization SET status = 'suspended' WHERE id = :org", org)
        assert _provision(client, org, box).status_code == 200
        assert _live_seat_emails(db, org) == []

    def test_a_complete_org_with_no_live_key_gets_the_key_and_nothing_else(
        self, client, org, db, box
    ):
        _org_sql(db, "UPDATE llm_api_key SET revoked_at = now() WHERE organization_id = :org", org)
        before = _rows(db)
        r = _provision(client, org, box)
        assert r.json()["created"] is False
        prefix = r.json()["key"]["prefix"]
        after = _rows(db)
        changed = {t: set(after[t]) - set(before[t]) for t in after if after[t] != before[t]}
        assert set(changed) == {"llm_api_key", "control_audit"}
        assert all(len(rows) == 1 and prefix in next(iter(rows)) for rows in changed.values())
        assert "key.issue" in next(iter(changed["control_audit"]))


@pytestmark_db
class TestTheDeploymentKeyProvisionArm:
    """WS-31 CP-2c slice 1 — the SECOND arm of ``POST /orgs/provision``.

    Spec: ``customer_console.md`` §6 CP-2c done-when 6 (*"a `{resolve}`-only
    deployment key calling provision is refused and the refusal is logged; a
    `{resolve, provision}` key provisions"*) and done-when 8's Console half ·
    D46.6 item 1 as amended · ``user_management_contract.md`` R11.

    **The shape, stated once.** One endpoint, two schemes, and the *credential*
    decides which — the same dispatcher ``POST /registry/resolve`` already
    takes, gated on a different capability. The operator names the box out loud
    because that credential is cross-org and carries no deployment identity of
    its own; a deployment key **is** the deployment identity, so this arm
    carries no ``deployment_label`` at all and presenting one is **400, never
    ignored** — the identical rule the resolve arm applies to ``org_slug``, for
    the identical reason: a caller that *has* an identity must not be allowed
    to assert a different one, and an ignored field is a caller who believes it
    worked.

    **Every placement-write semantic below is INHERITED from WS-29 MT-1j slice
    4, not re-decided here** — ``ON CONFLICT (organization_id) DO NOTHING``,
    provisioning never moves, 409 on a different target, ``database_target``
    NULL. What this class adds is the proof that they hold when the deployment
    is derived from the credential rather than read from the body, which is a
    different code path to the same writes.

    ⚠️ **No migration, and none may be minted** (done-when 6, verbatim):
    ``deployment_key.capabilities`` is ``TEXT[]`` with no CHECK
    (``006_deployment_key.sql:56``), so the wide set is insertable today and
    the enforcement is entirely ``deployment_or_operator(capability)``, already
    generic. Minting a wide key **into a scratch database from a fixture** is
    agent-safe; issuing or widening a REAL one is OWNER-GATE (§8 gate 7) and
    there is deliberately no HTTP route that does it.

    R8 throughout: capability sets are a Postgres ``TEXT[]``, the placement
    write is an ``ON CONFLICT`` upsert and the resolve loop is a four-table
    join — the class of thing a hermetic fake agrees with whatever it is
    handed.
    """

    @pytest.fixture
    def keyed_box(self, db):
        """One deployment, and BOTH keys for it — narrow and wide.

        Both minted on the *same* deployment on purpose: it makes the only
        difference between the two credentials the capability set, so a test
        that passes with one and fails with the other cannot be explained by
        placement.
        """
        label = f"cp2c-{uuid.uuid4().hex[:8]}"
        with db.begin() as c:
            deployment = ensure_deployment(c, label=label)
            narrow = mint_deployment_key(
                c, deployment_id=deployment,
                capabilities=[auth.RESOLVE_CAPABILITY],
            )
            wide = mint_deployment_key(
                c, deployment_id=deployment,
                capabilities=[auth.RESOLVE_CAPABILITY,
                              auth.PROVISION_CAPABILITY],
            )
        return {"label": label, "deployment_id": deployment,
                "narrow": narrow, "wide": wide}

    def test_a_resolve_only_key_may_not_provision_and_the_refusal_is_logged(
        self, client, db, keyed_box, caplog
    ):
        """Done-when 6's first half — **both** halves of it.

        403 rather than 401: the credential is valid and the caller is told
        what it lacks rather than sent to re-authenticate in a loop (the shape
        ``deployment_or_operator`` already applies to ``resolve``).

        **And the refusal is LOGGED**, which the clause names separately and a
        silent 403 does not satisfy. This credential is the one an operator
        would widen by hand into a live box (§8 gate 7), so *"a key tried to do
        something it was not issued for"* is the signal that a widening was
        forgotten or that a leaked key is being probed — and it was
        unobservable before slice 1: the raise carried no log line at all.
        What is logged is the **capability and the key prefix, never the
        secret**, which the last assertion here pins rather than trusts.
        """
        slug = f"narrow-{uuid.uuid4().hex[:8]}"

        with caplog.at_level(logging.WARNING, logger="platform.auth"):
            r = _provision_as(client, keyed_box["narrow"], slug=slug)

        assert r.status_code == 403, r.text
        assert auth.PROVISION_CAPABILITY in r.json()["detail"]

        refusals = [
            rec for rec in caplog.records
            if rec.getMessage() == "deployment_key.capability_refused"
        ]
        assert len(refusals) == 1, [rec.getMessage() for rec in caplog.records]
        assert refusals[0].capability == auth.PROVISION_CAPABILITY
        parsed = split_key(keyed_box["narrow"])
        assert parsed is not None
        assert refusals[0].key_prefix == parsed[0]
        # The SECRET half never reaches a log line. Asserted on the whole
        # captured text, not on the one record, because a second log site
        # added later would be caught here too.
        assert parsed[1] not in caplog.text

        # Refused means refused: nothing was written on the way out.
        assert _orgs(db, slug) == 0

    def test_a_wide_key_provisions_onto_the_deployment_the_key_names(
        self, client, db, keyed_box
    ):
        """Done-when 6's second half, and the loop it exists to close.

        The org is created, placed on the KEY's own deployment, and then
        **resolved by that same key** — which is the whole point of the arm:
        a box that provisions a customer must be able to sign them in
        afterwards, and the inner join in ``store.deployment_visible_orgs``
        makes that true only if the placement landed on the right deployment.
        Asserting the placement row alone would pass on a write that put the
        org on some other box.
        """
        slug = f"wide-{uuid.uuid4().hex[:8]}"

        r = _provision_as(client, keyed_box["wide"], slug=slug)

        assert r.status_code == 200, r.text
        assert r.json()["slug"] == slug
        row = _placement(db, slug)
        assert row is not None, "the deployment arm wrote no org_placement row"
        assert row["label"] == keyed_box["label"]
        # `database_target` is left NULL — inherited from slice 4 unchanged.
        assert row["database_target"] is None
        assert _placement_rows(db, slug) == 1

        answer = client.post(
            "/registry/resolve", headers=_bearer(keyed_box["wide"]),
            json={"email": f"o@{slug}.com"},
        )
        assert answer.status_code == 200, answer.text
        assert [o["slug"] for o in answer.json()["organizations"]] == [slug]

    def test_a_deployment_key_may_not_name_a_deployment_label(
        self, client, db, keyed_box
    ):
        """400, never ignored — R11, the same rule as the resolve arm's ``org_slug``.

        Refused on **shape, before the value is looked at**, which is why
        naming its OWN box and naming a box that does not exist are the same
        refusal byte for byte. Were the value consulted first, the status code
        would answer *"does this deployment exist"* for every label an
        attacker cares to try — the existence oracle clause 5 removes from the
        resolve arm, re-entering by a different door.
        """
        mine = f"named-{uuid.uuid4().hex[:8]}"
        r = _provision_as(client, keyed_box["wide"], slug=mine,
                          deployment_label=keyed_box["label"])

        assert r.status_code == 400, r.text
        assert _orgs(db, mine) == 0

        ghost = f"ghost-{uuid.uuid4().hex[:8]}"
        other = _provision_as(client, keyed_box["wide"], slug=ghost,
                              deployment_label="no-such-box-anywhere")

        assert (other.status_code, other.json()) == (400, r.json())
        assert _orgs(db, ghost) == 0

    def test_the_deployment_arm_never_moves_a_placement(
        self, client, db, keyed_box, box
    ):
        """409, inherited from slice 4 — and inherited through a NEW code path.

        The org is born on the operator's box and a wide key for a *different*
        deployment tries to provision the same slug. With ``DO NOTHING`` alone
        that call would answer 200 while the organization stayed exactly where
        it was, and the caller — here a box, not a human who might notice —
        would believe it had taken over a customer.
        """
        slug = f"stay-{uuid.uuid4().hex[:8]}"
        assert _provision(client, slug, box).status_code == 200
        before = _placement(db, slug)

        r = _provision_as(client, keyed_box["wide"], slug=slug)

        assert r.status_code == 409, r.text
        assert _placement(db, slug) == before
        assert _placement_rows(db, slug) == 1

    def test_a_wide_key_cannot_join_an_org_owned_by_someone_else(
        self, client, db, keyed_box
    ):
        """P0 — the deployment-key arm CREATES an org, it never JOINS one.

        The org is born through the OPERATOR arm on the KEY's OWN box, owned by
        X, so the placement 409 cannot fire (it is placed exactly where the key
        would place it). The only thing then standing between a ``provision``
        key and co-ownership of a stranger's organization is the ownership
        guard. In slice 2 that slug is user-supplied from an UNAUTHENTICATED
        signup form, so R11 puts the refusal at the CONSOLE door: a key posting
        a DIFFERENT ``owner_email`` for an already-owned slug is refused and
        writes **nothing** — no membership, no seat, no placement change, and no
        audit row that would make a hijack indistinguishable from a real create.

        Red-first before the ownership guard: the arm inherited slice 4's
        idempotent-on-slug re-provision wholesale and answered **200**, writing
        Y an ``owner``/``active`` membership and a Core seat in X's org.
        """
        slug = f"owned-{uuid.uuid4().hex[:8]}"
        x = f"real-owner-{uuid.uuid4().hex[:8]}@x.com"
        y = f"mallory-{uuid.uuid4().hex[:8]}@evil.example"
        assert _provision(client, slug, keyed_box["label"],
                          owner_email=x).status_code == 200
        before_members = _members(db, slug)
        before_audit = _provision_audit(db, slug)

        r = _provision_as(client, keyed_box["wide"], slug=slug, owner_email=y)

        assert r.status_code == 409, r.text
        # X is still the sole owner; Y joined nothing and holds no seat.
        assert _owner_emails(db, slug) == [x]
        assert _members(db, slug) == before_members
        assert y not in _live_seat_emails(db, slug)
        # The refused attempt wrote no audit row — a hijack must never read as a
        # create in the trail, which is why the guard refuses BEFORE the write.
        assert _provision_audit(db, slug) == before_audit
        # ⚠️ CP-12e renamed the SHARED token's audit actor from `operator` to
        # `breakglass` (operator_identity_and_access.md §6.4): that credential
        # bypasses the whole role matrix, and calling it `operator` made a
        # bypass look routine. Asserted through the CONSTANT so the next rename
        # does not break this suite, and so the test states the CONCEPT.
        assert all(actor == SHARED_TOKEN_ACTOR
                   for actor, _ in _provision_audit(db, slug))

    def test_a_wide_key_may_re_affirm_the_same_owner_idempotently(
        self, client, db, keyed_box
    ):
        """The CP-2c cross-plane retry the natural-key doctrine needs.

        Same slug, same ``owner_email``, under the key arm: a no-op **200**,
        never a second membership and never a second owner. This is the case
        the ownership guard must let THROUGH — refusing it would break the retry
        a signup form makes when the first response was lost across the plane.
        """
        slug = f"reaffirm-{uuid.uuid4().hex[:8]}"
        x = f"owner-{uuid.uuid4().hex[:8]}@x.com"
        assert _provision(client, slug, keyed_box["label"],
                          owner_email=x).status_code == 200
        before = _members(db, slug)

        r = _provision_as(client, keyed_box["wide"], slug=slug, owner_email=x)

        assert r.status_code == 200, r.text
        assert _members(db, slug) == before
        assert _owner_emails(db, slug) == [x]
        assert _orgs(db, slug) == 1

    def test_a_wide_key_completes_an_org_left_ownerless_by_a_crash(
        self, client, db, keyed_box
    ):
        """The crash-after-org-before-membership resume case.

        Provisioning is multi-step and WILL fail halfway; an ``organization``
        row with no owner membership yet is the shape a crash between
        ``ensure_organization`` and the membership insert leaves behind. That
        org must be COMPLETABLE by the same owner_email, not frozen out — the
        guard keys on "already owned by someone ELSE", so no owner is not a
        conflict, and the same key that started the run may finish it.
        """
        slug = f"resume-{uuid.uuid4().hex[:8]}"
        x = f"owner-{uuid.uuid4().hex[:8]}@x.com"
        # Simulate the crash: the organization exists, and nothing else does —
        # no membership, no placement, no seats.
        with db.begin() as c:
            c.execute(
                text("INSERT INTO organization (slug, name) VALUES (:s, :n)"),
                {"s": slug, "n": "Half-Provisioned"},
            )
        assert _owner_emails(db, slug) == []

        r = _provision_as(client, keyed_box["wide"], slug=slug, owner_email=x)

        assert r.status_code == 200, r.text
        assert _owner_emails(db, slug) == [x]
        row = _placement(db, slug)
        assert row is not None and row["label"] == keyed_box["label"]
        assert _orgs(db, slug) == 1

    def test_the_slug_unavailable_refusal_reveals_nothing_distinguishing(
        self, client, db, keyed_box, box
    ):
        """P1 — the key arm's "slug unavailable" is ONE shape for three causes.

        A per-box ``provision`` key posting an arbitrary slug must not be able
        to tell "taken on my box, owned by someone else" from "taken on another
        box" from "free" beyond the bare fact *slug-taken: yes/no*. The old
        409-vs-200 split was an existence oracle over the GLOBAL slug namespace,
        contradicting ``customer_console.md`` §5's *"never the existence of an
        organization this deployment does not serve"*: both refusals collapse to
        one body that names no placement, no owner, no deployment id and no
        label.

        Agent-proposed default (D16/D17 class) — recorded for owner ratification
        in the slice-1 build box. The residual (slug availability stays
        observable at any signup-provision door, because global-unique-slug is a
        hard constraint a form must report) is flagged there, not closed here.

        Red-first: before the collapse, case (1) answered **200** (a silent
        hijack) and case (2) answered **409 naming the deployment** — different
        bytes for two causes, which is the oracle.
        """
        # (1) slug taken on THIS box, owned by someone else.
        owned = f"owned-{uuid.uuid4().hex[:8]}"
        assert _provision(client, owned, keyed_box["label"],
                          owner_email=f"x-{owned}@x.com").status_code == 200
        here = _provision_as(client, keyed_box["wide"], slug=owned,
                             owner_email="attacker@evil.example")
        # (2) slug taken on a DIFFERENT box.
        elsewhere = f"elsewhere-{uuid.uuid4().hex[:8]}"
        assert _provision(client, elsewhere, box,
                          owner_email=f"x-{elsewhere}@x.com").status_code == 200
        there = _provision_as(client, keyed_box["wide"], slug=elsewhere,
                              owner_email="attacker@evil.example")

        assert here.status_code == there.status_code == 409, (here.text,
                                                              there.text)
        # Byte-identical refusal — the two causes are indistinguishable.
        assert here.json() == there.json()
        # And it names nothing an oracle could read back.
        body = here.text
        assert keyed_box["label"] not in body
        assert box not in body
        assert keyed_box["deployment_id"] not in body
        assert "owner" not in body.lower()
        assert "placed" not in body.lower()
        assert "deployment" not in body.lower()

    def test_re_provisioning_on_the_same_key_leaves_the_row_untouched(
        self, client, db, keyed_box
    ):
        """Idempotent on the SLUG under this arm too, ``moved_at`` the evidence.

        A retrying signup form resends the natural key, and a re-run that
        refreshed ``moved_at`` would make *"when was this customer moved"*
        answer *"whenever the form was last retried"*.
        """
        slug = f"again-{uuid.uuid4().hex[:8]}"
        assert _provision_as(client, keyed_box["wide"],
                             slug=slug).status_code == 200
        before = _placement(db, slug)

        assert _provision_as(client, keyed_box["wide"],
                             slug=slug).status_code == 200

        assert _placement(db, slug) == before
        assert _placement_rows(db, slug) == 1
        assert _orgs(db, slug) == 1

    def test_the_deployment_arms_write_is_audited_as_a_deployment_act(
        self, client, db, keyed_box, box
    ):
        """``control_audit.actor`` tells the two arms apart.

        ``_audit``'s own docstring is the authority: ``actor`` exists because
        *"an audit trail that called those acts 'operator' would misattribute
        the one class of write we most need to tell apart later"*. A box
        provisioning a self-serve customer is exactly such a class — it is the
        one provisioning act with no human in it — so it must not be recorded
        as staff having done it.

        Agent-proposed default (D16/D17 class), recorded in the build box.
        """
        by_key = f"audit-key-{uuid.uuid4().hex[:8]}"
        by_operator = f"audit-op-{uuid.uuid4().hex[:8]}"
        assert _provision_as(client, keyed_box["wide"],
                             slug=by_key).status_code == 200
        assert _provision(client, by_operator, box).status_code == 200

        with db.begin() as c:
            actors = dict(c.execute(
                text(
                    "SELECT o.slug, a.actor FROM control_audit a "
                    "  JOIN organization o ON o.id = a.organization_id "
                    " WHERE a.action = 'org.provision' AND o.slug IN (:k, :o)"
                ),
                {"k": by_key, "o": by_operator},
            ).all())

        assert actors == {by_key: "deployment",
                          by_operator: SHARED_TOKEN_ACTOR}

    def test_the_wide_key_is_still_not_an_operator_token(
        self, client, keyed_box, org
    ):
        """A second capability widens the KEY, never the SCHEME.

        The credential that may now create an organization must still be
        unable to read a balance, grant a credit or open ``/me`` — capabilities
        are enumerated per door, and the failure mode this guards is a
        dispatcher that started treating "holds two capabilities" as "is
        trusted".
        """
        wide = _bearer(keyed_box["wide"])

        assert client.get(f"/billing/summary?org_slug={org}",
                          headers=wide).status_code == 401
        assert client.get("/me", headers=wide).status_code == 401
        assert client.post("/credits/grant", headers=wide, json={
            "org_slug": org, "credits": "1"}).status_code == 401


@pytestmark_db
class TestLifecycleOverHttp:
    def test_a_suspended_org_can_still_sign_in(self, client, org):
        _move(client, org, "suspended")

        r = client.post("/registry/resolve", headers=OP,
                        json={"org_slug": org, "email": "staff@x.com"})
        assert r.status_code == 200

    def test_a_suspended_org_cannot_be_given_seats(self, client, org):
        _move(client, org, "suspended")

        r = client.post("/billing/seats", headers=OP, json={
            "org_slug": org, "email": "staff@x.com", "plan_slug": "sales"})
        assert r.status_code == 403
        assert "suspended" in r.json()["detail"]

    def test_a_deleted_org_cannot_sign_in(self, client, org):
        _move(client, org, "cancelled")
        _move(client, org, "deleted")

        r = client.post("/registry/resolve", headers=OP,
                        json={"org_slug": org, "email": "staff@x.com"})
        assert r.status_code == 403

    def test_cancelling_opens_a_dated_export_window(self, client, org, db):
        _move(client, org, "cancelled", export_window_days=45)

        with db.begin() as c:
            until = c.execute(text(
                "SELECT export_until FROM organization WHERE slug = :g"),
                {"g": org}).scalar_one()
        assert until is not None

    def test_an_off_graph_transition_is_409_not_a_silent_write(self, client, org, db):
        # THE property: no operator action can destroy data without the window.
        r = _move(client, org, "deleted")

        assert r.status_code == 409
        assert "export window" in r.json()["detail"]
        with db.begin() as c:
            still = c.execute(text(
                "SELECT status FROM organization WHERE slug = :g"),
                {"g": org}).scalar_one()
        assert still == "trial"

    def test_a_transition_reports_the_new_capabilities(self, client, org):
        body = _move(client, org, "suspended").json()
        assert body["can_sign_in"] is True
        assert body["can_use_ai"] is False
        assert body["data_retained"] is True

    def test_every_transition_lands_an_audit_row(self, client, org, db):
        _move(client, org, "active", reason="paid")

        with db.begin() as c:
            n = c.execute(text(
                "SELECT count(*) FROM control_audit a JOIN organization o "
                "ON o.id = a.organization_id "
                "WHERE o.slug = :g AND a.action = 'org.lifecycle'"),
                {"g": org}).scalar_one()
        assert n == 1

    def test_the_subscription_follows_the_organization(self, client, org, db):
        _move(client, org, "active")

        with db.begin() as c:
            sub = c.execute(text(
                "SELECT s.status FROM org_subscription s JOIN organization o "
                "ON o.id = s.organization_id WHERE o.slug = :g"),
                {"g": org}).scalar_one()
        assert sub == "active"
