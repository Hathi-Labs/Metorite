"""The clean start of a customer, on a real Postgres (OPC-8, migration 052).

Spec: ``project-docs/specs/operator_console_money.md`` §3a.

The act writes commercial state and credits, so each test asks for the case
where it goes wrong: a lot that holds credits the balance does not have, a
second run that gives credits again, a customer who paid and loses the plan, a
charge that lands between the read and the write.
"""

from __future__ import annotations

import os
import threading
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not _URL, reason="R8 requires a REAL Postgres; set CUSTOMER_CONSOLE_DATABASE_URL"
)

TOKEN = "op-token-for-tests"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
IST = ZoneInfo("Asia/Kolkata")
D = Decimal


ORDER = (
    "INSERT INTO payment_order (organization_id, status, provider, gross_paise, "
    "taxable_paise, gst_paise, total_paise, expires_at) "
    "VALUES (CAST(:o AS uuid), :st, 'razorpay', 100, 100, 18, 118, now()) RETURNING id"
)


def today() -> date:
    return datetime.now(IST).date()


@pytest.fixture(scope="module")
def db():
    from sqlalchemy import create_engine

    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    yield eng
    eng.dispose()


@pytest.fixture()
def client(db, monkeypatch):
    from customer_console.main import app
    from fastapi.testclient import TestClient

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("OPERATOR_CLEAN_START", "on")
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def make(db):
    """Make a customer in a state, and take it away after the test."""
    from sqlalchemy import text

    made: list[str] = []

    def _make(
        status: str = "trial",
        *,
        subscription: str | None = "same",
        provider: str | None = None,
        period: bool = False,
        lots: list[tuple[str, str]] = (),
        charge: str | None = None,
    ) -> dict[str, str]:
        from customer_console import store

        slug = f"clean-{uuid.uuid4().hex[:10]}"
        with db.begin() as c:
            org = c.execute(
                text(
                    "INSERT INTO organization (slug, name, status) "
                    "VALUES (:s, :s, :st) RETURNING id::text"
                ),
                {"s": slug, "st": status},
            ).scalar_one()
            made.append(org)
            sub = status if subscription == "same" else subscription
            if sub and sub != "deleted":
                c.execute(
                    text(
                        "INSERT INTO org_subscription (organization_id, status, trial_ends_at, "
                        "provider, provider_customer_id, current_period_start, current_period_end) "
                        "VALUES (CAST(:o AS uuid), :st, now() - interval '3 days', :p, :p, "
                        "CASE WHEN :per THEN current_date - 5 END, "
                        "CASE WHEN :per THEN current_date + 25 END)"
                    ),
                    {"o": org, "st": sub, "p": provider, "per": period},
                )
            for reason, n in lots:
                store.add_credit(c, org_id=org, delta=D(n), reason=reason, ref=uuid.uuid4().hex)
        o = {"id": org, "slug": slug}
        if charge:
            use(db, o, charge)
        return o

    yield _make
    with db.begin() as c:
        for org in made:
            for t in (
                "credit_draw", "credit_ledger", "credit_lot", "usage_event", "control_audit",
                "payment_order", "seat_grant",
            ):
                c.execute(
                    text(f"DELETE FROM {t} WHERE organization_id = CAST(:o AS uuid)"), {"o": org}
                )
            c.execute(text("DELETE FROM organization WHERE id = CAST(:o AS uuid)"), {"o": org})


def use(
    db, org, credits: str, *, ago: timedelta = timedelta(0), cost: str = "0.5",
    who: str = "a@example.test",
) -> str:
    """One served AI call, and its charge, ``ago`` in the past."""
    from customer_console import store
    from sqlalchemy import text

    ref = uuid.uuid4().hex
    with db.begin() as c:
        store.record_usage(
            c, org_id=org["id"], request_id=ref, billed_credits=D(credits),
            user_email=who, agent="chat", module_slug="chat",
            provider_cost_usd=D(cost), member_proven=True,
        )
        for table, key in (("usage_event", "request_id"), ("credit_ledger", "ref")):
            c.execute(
                text(f"UPDATE {table} SET created_at = now() - :ago WHERE {key} = :r"),
                {"ago": ago, "r": ref},
            )
        c.execute(
            text(
                "UPDATE credit_draw SET created_at = now() - :ago "
                "WHERE organization_id = CAST(:o AS uuid) AND created_at = now()"
            ),
            {"ago": ago, "o": org["id"]},
        )
    return ref


def body(orgs, **over):
    return {
        "org_slugs": [o if isinstance(o, str) else o["slug"] for o in orgs],
        "run": "test-run-1",
        "trial_ends_on": (today() + timedelta(days=30)).isoformat(),
        "counts_from": today().isoformat(),
        "reason": "clean start",
        "dry_run": False,
        **over,
    }


def run(client, *orgs, **over):
    r = client.post("/orgs/clean-start", headers=AUTH, json=body(orgs, **over))
    assert r.status_code == 200, r.text
    return r.json()["rows"]


def books(db, org) -> dict:
    """The credits of a customer from each side of the books."""
    from sqlalchemy import text

    with db.begin() as c:
        one = lambda q: c.execute(text(q), {"o": org["id"]}).scalar_one()  # noqa: E731
        w = "WHERE organization_id = CAST(:o AS uuid)"
        return {
            "balance": D(one(f"SELECT COALESCE(SUM(delta), 0) FROM credit_ledger {w}")),
            "left": D(one(
                "SELECT COALESCE(SUM(credits - credits_used - credits_retired), 0) "
                f"FROM credit_lot {w}"
            )),
            "used": D(one(f"SELECT COALESCE(SUM(credits_used), 0) FROM credit_lot {w}")),
            "drawn": D(one(
                f"SELECT COALESCE(SUM(credits), 0) FROM credit_draw {w} AND lot_id IS NOT NULL"
            )),
            "charged": D(one(f"SELECT COALESCE(SUM(billed_credits), 0) FROM usage_event {w}")),
            "all_draws": D(one(f"SELECT COALESCE(SUM(credits), 0) FROM credit_draw {w}")),
            "ledger_rows": one(f"SELECT count(*) FROM credit_ledger {w}"),
            "usage_rows": one(f"SELECT count(*) FROM usage_event {w}"),
            "acts": one(f"SELECT count(*) FROM control_audit {w} AND action = 'org.clean_start'"),
        }


def agree(b: dict) -> None:
    assert b["left"] == b["balance"], b
    assert b["used"] == b["drawn"], b
    assert b["charged"] == b["all_draws"], b


def org_row(client, org) -> dict:
    rows = client.get("/orgs", headers=AUTH).json()["organizations"]
    return next(r for r in rows if r["slug"] == org["slug"])


CASES = {
    "trial": {"status": "trial", "lots": [("grant", "500")]},
    "below zero": {"status": "active", "lots": [("grant", "100")], "charge": "400"},
    "above the target": {
        "status": "active", "lots": [("manual", "9000"), ("grant", "50")], "charge": "120",
    },
    "at the target": {"status": "trial", "lots": [("manual", "5000")]},
    "active with no period": {"status": "active", "lots": [("grant", "10")]},
    "active with a bank period": {
        "status": "active", "provider": "manual", "period": True, "lots": [("manual", "700")],
    },
    "past due": {"status": "past_due", "provider": "manual", "period": True},
    "no subscription row": {"status": "active", "subscription": None},
    "no credits": {"status": "trial"},
}


class TestTheAct:
    @pytest.mark.parametrize("case", CASES)
    def test_each_state_ends_as_a_trial_with_5000_and_books_that_agree(
        self, db, client, make, case
    ):
        org = make(**CASES[case])
        was = books(db, org)
        [row] = run(client, org)
        assert row["outcome"] == "changed", row
        now = books(db, org)
        assert now["balance"] == D(5000)
        agree(now)
        # One adjustment at most, and no old row is gone.
        assert now["ledger_rows"] - was["ledger_rows"] == (0 if case == "at the target" else 1)
        assert now["usage_rows"] == was["usage_rows"]
        assert (now["charged"], now["all_draws"]) == (was["charged"], was["all_draws"])

        seen = org_row(client, org)
        assert (seen["status"], seen["subscription_status"]) == ("trial", "trial")
        assert seen["provider"] is None and seen["current_period_end"] is None
        assert seen["mrr_paise"] == 0
        ends = datetime.fromisoformat(seen["trial_ends_at"]).astimezone(IST)
        assert ends.date() == today() + timedelta(days=30)
        assert (ends + timedelta(seconds=1)).time().isoformat() == "00:00:00"
        starts = datetime.fromisoformat(seen["counts_from"]).astimezone(IST)
        assert (starts.date(), starts.time().isoformat()) == (today(), "00:00:00")

    def test_the_new_credits_are_free_and_a_later_charge_earns_nothing(self, db, client, make):
        from customer_console import store

        org = make("active", lots=[("manual", "9000")])
        run(client, org)
        use(db, org, "40")
        with db.begin() as c:
            r = store.draws_by_org(c, days=30, older=False)["rows"][org["slug"]]
        assert (r["free_credits"], r["paid_credits"], r["unpriced_paid_credits"]) == (40, 0, 0)
        agree(books(db, org))
        assert books(db, org)["balance"] == D(4960)

    def test_the_money_row_is_an_adjustment_and_never_a_payment(self, db, client, make):
        from sqlalchemy import text

        org = make("active", provider="manual", period=True)
        with db.begin() as c:
            c.execute(
                text(
                    "UPDATE org_subscription SET provider_subscription_id = 'sub_1' "
                    "WHERE organization_id = CAST(:o AS uuid)"
                ),
                {"o": org["id"]},
            )
        run(client, org)
        with db.begin() as c:
            row = c.execute(
                text(
                    "SELECT g.reason, g.delta, l.source, l.price_paid_inr FROM credit_ledger g "
                    "JOIN credit_lot l ON l.id = g.lot_id "
                    "WHERE g.organization_id = CAST(:o AS uuid)"
                ),
                {"o": org["id"]},
            ).one()
            sub = c.execute(
                text(
                    "SELECT provider, provider_customer_id, provider_subscription_id, "
                    "current_period_start, current_period_end FROM org_subscription "
                    "WHERE organization_id = CAST(:o AS uuid)"
                ),
                {"o": org["id"]},
            ).one()
        assert tuple(row) == ("adjustment", D(5000), "grant", None)
        assert tuple(sub) == (None,) * 5

    def test_an_open_hold_does_not_grow_the_balance(self, db, client, make):
        from customer_console import store

        org = make("trial", lots=[("grant", "500")])
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id="h-1", credits=D(60))
        [row] = run(client, org)
        assert (row["before"]["balance"], row["after"]["balance"]) == ("500.0000", "5000.0000")
        with db.begin() as c:
            store.record_usage(c, org_id=org["id"], request_id="h-1", billed_credits=D(20))
        assert books(db, org)["balance"] == D(4980)
        agree(books(db, org))

    def test_a_charge_that_is_open_when_the_act_starts_is_counted(self, db, client, make):
        """The act waits for the charge, and then reads the balance after it."""
        from customer_console import store

        org = make("trial", lots=[("grant", "500")])
        out: list = []
        conn = db.connect()
        tx = conn.begin()
        store.record_usage(conn, org_id=org["id"], request_id="slow", billed_credits=D(70))
        t = threading.Thread(target=lambda: out.extend(run(client, org)))
        t.start()
        t.join(1.5)
        assert t.is_alive(), "the act did not wait for the open charge"
        tx.commit()
        conn.close()
        t.join(20)
        assert out[0]["outcome"] == "changed"
        assert out[0]["before"]["balance"] == "430.0000"
        assert books(db, org)["balance"] == D(5000)
        agree(books(db, org))

    def test_a_capture_that_is_open_ends_first_and_keeps_its_plan(self, db, client, make):
        """Without the order lock, this is a deadlock: each side holds what the
        other one needs. With it, the act waits, and then it sees the payment."""
        from customer_console import store
        from sqlalchemy import text

        org = make("trial", lots=[("grant", "500")])
        with db.begin() as c:
            order = c.execute(text(ORDER), {"o": org["id"], "st": "created"}).scalar_one()
        out: list = []
        conn = db.connect()
        tx = conn.begin()
        # The steps of `payments.fulfil`, in its order.
        store.order_for_update(conn, order_id=str(order))
        conn.execute(
            text(
                "UPDATE org_subscription SET status = 'active', provider = 'razorpay' "
                "WHERE organization_id = CAST(:o AS uuid)"
            ),
            {"o": org["id"]},
        )
        t = threading.Thread(target=lambda: out.extend(run(client, org)))
        t.start()
        t.join(1.5)
        assert t.is_alive(), "the act did not wait for the open capture"
        plan = conn.execute(text("SELECT slug FROM plan_catalog ORDER BY sort_order LIMIT 1"))
        conn.execute(
            text(
                "INSERT INTO seat_grant (organization_id, plan_slug, quantity_purchased, reason) "
                "VALUES (CAST(:o AS uuid), :p, 1, 'manual')"
            ),
            {"o": org["id"], "p": plan.scalar_one()},
        )
        conn.execute(
            text("UPDATE payment_order SET status = 'captured' WHERE id = :i"), {"i": order}
        )
        tx.commit()
        conn.close()
        t.join(20)
        assert (out[0]["outcome"], out[0]["why"]) == ("skipped", "paid_online")

    def test_a_chosen_balance_of_zero_opens_no_lot(self, db, client, make):
        org = make("trial", lots=[("grant", "500")])
        run(client, org, credits="0")
        assert (books(db, org)["balance"], books(db, org)["left"]) == (0, 0)

    def test_the_seats_stay(self, db, client, make):
        from sqlalchemy import text

        org = make("active")
        with db.begin() as c:
            c.execute(
                text(
                    "INSERT INTO seat_grant (organization_id, plan_slug, quantity_purchased, "
                    "reason) SELECT CAST(:o AS uuid), slug, 7, 'manual' FROM plan_catalog "
                    "WHERE active ORDER BY sort_order LIMIT 1"
                ),
                {"o": org["id"]},
            )
        assert org_row(client, org)["mrr_paise"] > 0
        run(client, org)
        seen = org_row(client, org)
        assert [s["purchased"] for s in seen["seats"]] == [7]
        assert seen["mrr_paise"] == 0


class TestWhoIsLeftAlone:
    @pytest.mark.parametrize("status", ["cancelled", "deleted"])
    def test_a_closed_customer_never_changes(self, db, client, make, status):
        org = make(status, lots=[("grant", "10")])
        [row] = run(client, org, include_suspended=True, include_paid=True)
        assert (row["outcome"], row["why"]) == ("skipped", "closed")
        assert books(db, org)["balance"] == D(10)
        assert org_row(client, org)["status"] == status

    def test_a_suspended_customer_needs_its_own_tick(self, client, make):
        org = make("suspended")
        [row] = run(client, org)
        assert (row["outcome"], row["why"]) == ("skipped", "suspended")
        assert org_row(client, org)["status"] == "suspended"
        [row] = run(client, org, include_suspended=True)
        assert row["outcome"] == "changed"
        assert org_row(client, org)["status"] == "trial"

    def test_an_online_payment_needs_its_own_tick(self, db, client, make):
        """The order counts alone: the subscription can have lost its provider."""
        from sqlalchemy import text

        by_sub = make("active", provider="razorpay", period=True)
        by_order = make("active")
        with db.begin() as c:
            c.execute(text(ORDER), {"o": by_order["id"], "st": "captured"})
        for row in run(client, by_sub, by_order):
            assert (row["outcome"], row["why"]) == ("skipped", "paid_online")
        assert org_row(client, by_sub)["status"] == "active"
        assert [r["outcome"] for r in run(client, by_sub, by_order, include_paid=True)] == [
            "changed", "changed",
        ]


class TestTheRun:
    def test_a_dry_run_writes_nothing_and_says_what_the_real_run_does(self, db, client, make):
        org = make("active", provider="manual", period=True, lots=[("manual", "50")], charge="80")
        was, row_was = books(db, org), org_row(client, org)
        [plan] = run(client, org, dry_run=True)
        assert plan["outcome"] == "would_change"
        assert (books(db, org), org_row(client, org)) == (was, row_was)
        [real] = run(client, org)
        assert plan["before"] == real["before"]
        times = {"trial_ends_at", "counts_from"}
        for k, v in plan["after"].items():
            if k in times:
                assert datetime.fromisoformat(v) == datetime.fromisoformat(real["after"][k])
            else:
                assert v == real["after"][k], k

    def test_dry_run_is_the_default(self, db, client, make):
        org = make("active")
        b = body([org])
        del b["dry_run"]
        assert client.post("/orgs/clean-start", headers=AUTH, json=b).json()["dry_run"] is True
        assert org_row(client, org)["status"] == "active"

    def test_a_second_run_changes_nothing_also_after_use(self, db, client, make):
        org = make("active", lots=[("grant", "10")])
        run(client, org)
        use(db, org, "300")
        was, row_was = books(db, org), org_row(client, org)
        later = (today() + timedelta(days=90)).isoformat()
        [row] = run(client, org, trial_ends_on=later)
        assert row["outcome"] == "already_done"
        assert (books(db, org), org_row(client, org)) == (was, row_was)
        assert was["acts"] == 1

    def test_one_failure_stops_that_customer_only(self, db, client, make, monkeypatch):
        from customer_console import store

        a, bad, z = make("active"), make("active", lots=[("grant", "10")]), make("active")
        real = store.restart_credits

        def broken(conn, *, org_id, **kw):
            real(conn, org_id=org_id, **kw)
            if org_id == bad["id"]:
                raise RuntimeError("the database went away")

        monkeypatch.setattr(store, "restart_credits", broken)
        rows = run(client, a, bad, "no-such-customer", z)
        assert [(r["outcome"], r["why"]) for r in rows] == [
            ("changed", None), ("failed", "error"), ("skipped", "not_found"), ("changed", None),
        ]
        # The whole customer rolled back, also the state that was written first.
        assert org_row(client, bad)["status"] == "active"
        assert books(db, bad)["balance"] == D(10)
        assert books(db, bad)["acts"] == 0

    def test_a_customer_outside_the_list_never_changes(self, db, client, make):
        named, other = make("active"), make("active", lots=[("grant", "10")])
        run(client, named)
        assert org_row(client, other)["status"] == "active"
        assert books(db, other)["balance"] == D(10)

    def test_the_record_names_the_reason_and_both_sides(self, db, client, make):
        from sqlalchemy import text

        org = make("active", provider="manual", period=True, lots=[("grant", "10")])
        run(client, org)
        with db.begin() as c:
            r = c.execute(
                text(
                    "SELECT detail, actor_kind, target_kind FROM control_audit "
                    "WHERE organization_id = CAST(:o AS uuid) AND action = 'org.clean_start'"
                ),
                {"o": org["id"]},
            ).one()
        assert r.detail["reason"] == "clean start" and r.detail["run"] == "test-run-1"
        assert (r.detail["old"]["status"], r.detail["new"]["status"]) == ("active", "trial")
        assert (r.detail["old"]["balance"], r.detail["new"]["balance"]) == (10, 5000)
        assert r.detail["old"]["provider"] == "manual"
        assert r.target_kind == "org" and r.actor_kind

    @pytest.mark.parametrize(
        ("over", "code"),
        [
            ({"reason": "  "}, 400),
            ({"counts_from": "2020-01-01"}, 400),
            ({"trial_ends_on": "2020-01-01"}, 400),
            ({"trial_ends_on": "9999-12-31"}, 400),
            ({"trial_ends_on": (today() + timedelta(days=732)).isoformat()}, 400),
            ({"credits": "-1"}, 422),
            ({"org_slugs": []}, 422),
            ({"run": ""}, 422),
        ],
    )
    def test_a_bad_request_changes_nothing(self, client, make, over, code):
        org = make("active")
        r = client.post("/orgs/clean-start", headers=AUTH, json=body([org], **over))
        assert r.status_code == code, r.text
        assert org_row(client, org)["status"] == "active"

    def test_the_switch_is_off_by_default(self, client, make, monkeypatch):
        org = make("active")
        monkeypatch.delenv("OPERATOR_CLEAN_START")
        r = client.post("/orgs/clean-start", headers=AUTH, json=body([org]))
        assert (r.status_code, r.json()["detail"]) == (404, "clean_start_off")
        assert org_row(client, org)["status"] == "active"

    def test_the_list_tells_the_page_that_the_act_is_served(self, client, monkeypatch):
        """The page opens by this field alone. It once stayed false for ever."""
        assert client.get("/orgs", headers=AUTH).json()["clean_start"] is True
        monkeypatch.delenv("OPERATOR_CLEAN_START")
        assert client.get("/orgs", headers=AUTH).json()["clean_start"] is False

    def test_only_an_elevated_admin_may_send_it(self):
        from customer_console.operator_roles import ADMIN, MATRIX

        rule = MATRIX[("POST", "/orgs/clean-start")]
        assert (rule.min_role, rule.elevated) == (ADMIN, True)

    def test_the_lifecycle_door_still_refuses_active_to_trial(self, client, make):
        org = make("active")
        r = client.post(
            "/orgs/lifecycle", headers=AUTH,
            json={"org_slug": org["slug"], "target": "trial", "reason": "no"},
        )
        assert r.status_code == 409


class TestTheCost:
    """The reads run on each Console, also with the switch off."""

    def test_the_start_date_is_a_join_and_never_a_query_for_each_row(self):
        from customer_console import store

        assert "SELECT" not in store._since_start("u").upper()

    def test_a_charge_still_finds_its_lots_by_the_partial_index(self, db, make):
        from customer_console import store
        from sqlalchemy import event, text

        org = make("trial", lots=[("grant", "5")])
        seen: list = []
        with db.begin() as c:
            keep = lambda conn, cur, sql, params, ctx, many: seen.append((sql, params))  # noqa: E731
            event.listen(c, "before_cursor_execute", keep)
            store.open_lots(c, org_id=org["id"])
            event.remove(c, "before_cursor_execute", keep)
            c.execute(text("SET LOCAL enable_seqscan = off"))
            sql, params = next(x for x in seen if "credit_lot" in x[0])
            plan = "\n".join(r[0] for r in c.exec_driver_sql("EXPLAIN " + sql, params))
        assert "credit_lot_draw_idx" in plan, plan


class TestTheStartDate:
    """The operator reads count from the start date. ``older=true`` shows it all."""

    @pytest.fixture()
    def started(self, db, client, make):
        org = make("active", lots=[("manual", "900")])
        use(db, org, "100", ago=timedelta(days=4), cost="2")
        run(client, org)
        use(db, org, "7", cost="1", who="b@example.test")
        return org

    @pytest.fixture()
    def fleet_row(self, client, monkeypatch):
        """The row of ONE customer from the fleet route.

        The route sends the 100 customers with the most credits used. A shared
        test database holds more, and a customer after the act has none.
        """
        from customer_console import store

        real = store.usage_by_org

        def _row(slug: str, q: str = "") -> dict:
            with monkeypatch.context() as m:
                m.setattr(store, "usage_by_org", lambda c, **k: real(c, **{**k, "slug": slug}))
                r = client.get(f"/admin/usage/orgs?days=30{q}", headers=AUTH)
            (row,) = r.json()["rows"]
            assert row["slug"] == slug
            return row

        return _row

    def test_the_fleet_read(self, fleet_row, started):
        def row(q=""):
            return fleet_row(started["slug"], q)

        new, old = row(), row("&older=true")
        assert (D(new["credits"]), D(old["credits"])) == (7, 107)
        assert (D(new["costUsd"]), D(old["costUsd"])) == (1, 3)
        assert (D(new["unpricedPaidCredits"]), D(old["unpricedPaidCredits"])) == (0, 100)
        assert D(new["freeCredits"]) == 7
        # The burn and "last seen" drive alerts, so they read everything.
        assert D(new["creditsLast7Days"]) == D(old["creditsLast7Days"]) == 107

    def test_a_customer_that_used_ai_this_week_is_not_silent_after_the_act(
        self, db, client, make, fleet_row
    ):
        org = make("active", lots=[("grant", "900")])
        use(db, org, "100", ago=timedelta(days=2))
        was = fleet_row(org["slug"])
        run(client, org)
        now = fleet_row(org["slug"])
        assert was["lastSeen"] and now["lastSeen"] == was["lastSeen"]
        assert (was["silent"], now["silent"]) == (False, False)
        assert (now["calls"], D(now["credits"]), D(now["costUsd"])) == (0, 0, 0)

    def test_the_full_list_keeps_a_customer_after_the_act(self, db, client, make):
        """The page of 100 can leave out a customer with no use. The read may not."""
        from customer_console import store

        org = make("active", lots=[("grant", "900")])
        use(db, org, "100", ago=timedelta(days=2))
        run(client, org)
        with db.begin() as c:
            full = store.usage_by_org(c, limit=store.usage_by_org(c)["total"], older=False)
        (row,) = [r for r in full["rows"] if r["slug"] == org["slug"]]
        assert (row["calls"], row["credits"]) == (0, 0)
        assert full["shown"] == full["total"]

    def test_no_count_of_the_fleet_read_holds_an_older_row(self, db, client, make):
        """One old row for each count, so a count that loses the cut shows here."""
        from customer_console import store
        from sqlalchemy import text

        org = make("active", lots=[("grant", "900")])
        for change in (
            "refusal_reason = 'insufficient_credits'",
            "metering_fault = 'usage_unreadable', prompt_tokens = 70",
            "metering_fault = 'client_left'",
            "prompt_tokens = 9",
        ):
            ref = use(db, org, "1", ago=timedelta(days=2))
            with db.begin() as c:
                c.execute(
                    text(f"UPDATE usage_event SET {change} WHERE request_id = :r"), {"r": ref}
                )
        run(client, org)
        with db.begin() as c:
            new, old = (
                store.usage_by_org(c, slug=org["slug"], older=o)["rows"][0] for o in (False, True)
            )
        same = {"slug", "name", "last_seen"}
        assert {k: new[k] for k in same} == {k: old[k] for k in same}
        counts = set(new) - same
        assert {k for k in counts if new[k] != 0} == set()
        assert {k for k in counts if old[k] == 0} == set()

    def test_the_unbilled_total_counts_from_the_start(self, db, client, make):
        from customer_console import store
        from sqlalchemy import text

        org = make("active", lots=[("grant", "900")])
        ref = use(db, org, "0", ago=timedelta(days=2))
        with db.begin() as c:
            c.execute(
                text(
                    "UPDATE usage_event SET metering_fault = 'usage_unreadable' "
                    "WHERE request_id = :r"
                ),
                {"r": ref},
            )
        total = lambda older: self._unbilled(db, store, older)  # noqa: E731
        was = total(False)
        run(client, org)
        assert (total(False), total(True)) == (was - 1, was)

    @staticmethod
    def _unbilled(db, store, older):
        with db.begin() as c:
            return store.unbilled_fleet_total(c, days=30, older=older)["calls"]

    def test_the_daily_and_the_breakdown_reads(self, client, started):
        def daily(q=""):
            r = client.get(f"/admin/usage/daily?org_slug={started['slug']}{q}", headers=AUTH)
            return sum(D(d["credits"]) for d in r.json()["days"])

        def apps(q=""):
            r = client.get(f"/admin/usage/breakdown?org_slug={started['slug']}{q}", headers=AUTH)
            return sum(D(a["credits"]) for a in r.json()["apps"])

        assert (daily(), daily("&older=true")) == (7, 107)
        assert (apps(), apps("&older=true")) == (7, 107)

    def test_the_customers_own_reads_keep_every_row(self, db, started):
        from customer_console import store

        with db.begin() as c:
            days = store.usage_daily(c, org_id=started["id"])
        assert sum(d["credits"] for d in days) == 107

    def test_the_people_read(self, client, started, monkeypatch):
        monkeypatch.setenv("OPERATOR_USAGE", "on")

        def people(q=""):
            r = client.get(f"/admin/usage/people?org_slug={started['slug']}{q}", headers=AUTH)
            assert r.status_code == 200, r.text
            return r.json()

        new, old = people(), people("&older=true")
        assert new["countsFrom"] == today().isoformat() and old["countsFrom"] is None
        # One person before the start, and another one after it.
        assert (new["people7"], new["people30"]) == (1, 1)
        assert (old["people7"], old["people30"]) == (2, 2)
        # A day before the start is absent, and never 0.
        assert [d["day"] for d in new["days"]] == [today().isoformat()]
        assert len(old["days"]) == 30
        calls = lambda v: sum(m["calls"] for m in v["modules"])  # noqa: E731
        assert (calls(new), calls(old)) == (1, 2)
        y = (today() - timedelta(days=1)).isoformat()
        before = people(f"&from={y}&to={y}")
        assert before["people"] is None and before["days"] == []

    def test_people_of_a_customer_that_starts_tomorrow_are_not_known(
        self, db, client, make, monkeypatch
    ):
        monkeypatch.setenv("OPERATOR_USAGE", "on")
        org = make("active", lots=[("grant", "900")], charge="5")
        run(client, org, counts_from=(today() + timedelta(days=1)).isoformat())
        r = client.get(f"/admin/usage/people?org_slug={org['slug']}", headers=AUTH).json()
        assert (r["people"], r["people7"], r["people30"]) == (None, None, None)

    def test_the_database_refuses_a_time_inside_a_day(self, db, make):
        from sqlalchemy import text
        from sqlalchemy.exc import IntegrityError

        org = make("trial")
        with pytest.raises(IntegrityError), db.begin() as c:
            c.execute(
                text(
                    "UPDATE organization SET counts_from = '2026-12-29 10:00+05:30' "
                    "WHERE id = CAST(:o AS uuid)"
                ),
                {"o": org["id"]},
            )
