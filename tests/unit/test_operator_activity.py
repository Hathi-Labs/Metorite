"""The Activity surface — WS-31 **CP-12f**.

Spec: ``project-docs/specs/operator_identity_and_access.md`` §8.1 done-whens
25-26 · **D64.5**.

Run::

    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
    uv run pytest tests/unit/test_operator_activity.py
"""
from __future__ import annotations

import os
import pathlib
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHARED = "test-operator-token"
INTERNAL = "test-internal-token"


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def eng():
    e = create_engine(_URL, future=True)
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", INTERNAL)
    from customer_console.main import app
    return TestClient(app)


def _make(eng, role: str) -> tuple[str, str, str]:
    from customer_console import operator_sessions, store

    email = f"{role}-{uuid.uuid4().hex[:8]}@fracktal.in"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with eng.begin() as conn:
        row = conn.execute(
            text("INSERT INTO operator (email, role) VALUES (:e, :r) "
                 "RETURNING id"),
            {"e": email, "r": role},
        ).first()
        store.operator_session_insert(
            conn, operator_id=str(row[0]), prefix=issued.prefix,
            key_hash=issued.key_hash, expires_at=now + timedelta(hours=12),
        )
    return str(row[0]), email, issued.token


def _auth(t: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {t}"}


def _org(eng, slug: str | None = None) -> tuple[str, str]:
    slug = slug or f"acme-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        oid = conn.execute(
            text("INSERT INTO organization (slug, name) VALUES (:s, :n) "
                 "RETURNING id"),
            {"s": slug, "n": f"Org {slug}"},
        ).scalar()
    return str(oid), slug


def _audit(eng, *, org_id, actor, action, detail="{}", created_at=None):
    """Write one row directly. The route bodies are tested elsewhere."""
    with eng.begin() as conn:
        return str(conn.execute(
            text(
                "INSERT INTO control_audit "
                "(organization_id, actor, action, detail, created_at) "
                "VALUES (CAST(:o AS UUID), :a, :ac, CAST(:d AS jsonb), "
                "COALESCE(CAST(:t AS TIMESTAMPTZ), now())) RETURNING id"
            ),
            {"o": org_id, "a": actor, "ac": action, "d": detail,
             "t": created_at},
        ).scalar())


def _read(client, token, **params):
    return client.get("/activity", headers=_auth(token), params=params)


# ── Done-when 25: cross-org, and a viewer may read it ──────────────────────


def test_a_viewer_may_read_the_activity_trail(client, eng):
    """Done-when 25, second half.

    A record of who did what to our customers is worth nothing if seeing it
    needs a privilege. That is the same argument `GET /operators` makes.
    """
    _, _, viewer = _make(eng, "viewer")
    assert _read(client, viewer).status_code == 200


def test_the_read_spans_every_company(client, eng):
    """Done-when 25, first half. One read, two companies, both present."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    id_a, slug_a = _org(eng)
    id_b, slug_b = _org(eng)
    _audit(eng, org_id=id_a, actor="a@x.io", action=action)
    _audit(eng, org_id=id_b, actor="b@x.io", action=action)

    rows = _read(client, viewer, action=action).json()["activity"]
    assert {r["org_slug"] for r in rows} == {slug_a, slug_b}


def test_the_company_name_travels_with_the_row(client, eng):
    """A slug is an identifier. An operator reads a name."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, slug = _org(eng)
    _audit(eng, org_id=org_id, actor="a@x.io", action=action)
    row = _read(client, viewer, action=action).json()["activity"][0]
    assert row["org_slug"] == slug and row["org_name"] == f"Org {slug}"


# ── The LEFT JOIN, which is the easiest thing here to get silently wrong ───


def test_a_row_with_no_company_is_still_returned(client, eng):
    """⚠️ An INNER JOIN would compile and hide every `operator.*` row.

    Adding a colleague names no company, so `organization_id` is NULL. Those
    are precisely the rows an investigation into operator behaviour needs.
    """
    _, _, viewer = _make(eng, "viewer")
    action = f"operator.probe.{uuid.uuid4().hex[:8]}"
    _audit(eng, org_id=None, actor="admin@x.io", action=action)

    rows = _read(client, viewer, action=action).json()["activity"]
    assert len(rows) == 1
    assert rows[0]["org_slug"] is None and rows[0]["org_name"] is None


def test_history_survives_the_company_being_purged(client, eng):
    """Done-when 19's other half, read from this surface.

    `organization_id` is `ON DELETE SET NULL`, so purging a customer must
    leave the record of what we did to them readable.
    """
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, _ = _org(eng)
    _audit(eng, org_id=org_id, actor="a@x.io", action=action)

    with eng.begin() as conn:
        conn.execute(text("DELETE FROM organization WHERE id = CAST(:o AS UUID)"),
                     {"o": org_id})

    rows = _read(client, viewer, action=action).json()["activity"]
    assert len(rows) == 1, "purging the customer deleted the evidence"
    assert rows[0]["org_slug"] is None


# ── The filters ────────────────────────────────────────────────────────────


def test_each_filter_narrows_and_they_combine(client, eng):
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    other = f"probe.{uuid.uuid4().hex[:8]}"
    id_a, slug_a = _org(eng)
    id_b, _ = _org(eng)
    _audit(eng, org_id=id_a, actor="ann@x.io", action=action)
    _audit(eng, org_id=id_b, actor="bob@x.io", action=action)
    _audit(eng, org_id=id_a, actor="ann@x.io", action=other)

    by_actor = _read(client, viewer, actor="ann@x.io", action=action).json()
    assert len(by_actor["activity"]) == 1

    by_org = _read(client, viewer, org_slug=slug_a).json()["activity"]
    assert {r["action"] for r in by_org} == {action, other}

    both = _read(client, viewer, org_slug=slug_a, action=action).json()
    assert len(both["activity"]) == 1


def test_an_unknown_filter_value_is_an_empty_page_not_a_404(client, eng):
    """⚠️ A 404 here would be an oracle.

    CP-12c spent a whole slice making a refusal say nothing about which
    companies exist. A `404` for an unknown slug would hand that back.
    """
    _, _, viewer = _make(eng, "viewer")
    r = _read(client, viewer, org_slug=f"no-such-{uuid.uuid4().hex[:8]}")
    assert r.status_code == 200
    assert r.json()["activity"] == [] and r.json()["next_cursor"] is None


def test_the_action_list_offers_only_actions_that_occurred(client, eng):
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    _audit(eng, org_id=None, actor="a@x.io", action=action)
    body = client.get("/activity/actions", headers=_auth(viewer)).json()
    assert action in body["actions"]
    assert f"probe.{uuid.uuid4().hex[:8]}" not in body["actions"]


# ── Done-when 26: the keyset is EXACT ──────────────────────────────────────


def _drain(client, token, *, limit, **params):
    """Page to the end. Returns the ids in the order they were served."""
    seen, cursor, pages = [], None, 0
    while True:
        body = _read(client, token, limit=limit, cursor=cursor,
                     **params).json()
        seen.extend(r["id"] for r in body["activity"])
        cursor = body["next_cursor"]
        pages += 1
        if cursor is None:
            return seen, pages
        assert pages < 50, "the cursor never terminated"


def test_paging_returns_every_row_exactly_once(client, eng):
    """Done-when 26. Newest first, no duplicate, no gap."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, _ = _org(eng)
    base = datetime.now(UTC)
    written = [
        _audit(eng, org_id=org_id, actor="a@x.io", action=action,
               created_at=base - timedelta(seconds=i))
        for i in range(7)
    ]

    served, pages = _drain(client, viewer, limit=2, action=action)
    assert pages > 1, "the test did not actually paginate"
    assert served == written, "order, duplicate or gap"
    assert len(set(served)) == len(served)


def test_the_id_tiebreak_holds_when_timestamps_are_identical(client, eng):
    """⚠️ The reason the cursor is `(created_at, id)` and not `created_at`.

    One request can write several audit rows, and `now()` gives them all the
    SAME transaction-start stamp. A cursor on the timestamp alone would either
    repeat the whole tied group on the next page or skip past it.
    """
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, _ = _org(eng)
    stamp = datetime.now(UTC)
    written = {
        _audit(eng, org_id=org_id, actor="a@x.io", action=action,
               created_at=stamp)
        for _ in range(6)
    }

    served, pages = _drain(client, viewer, limit=2, action=action)
    assert pages > 1
    assert len(served) == len(set(served)) == 6, "a tie duplicated or dropped"
    assert set(served) == written


def test_a_short_page_ends_the_scroll(client, eng):
    """A cursor on a short page costs every client one empty round-trip."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    _audit(eng, org_id=None, actor="a@x.io", action=action)
    assert _read(client, viewer, limit=50,
                 action=action).json()["next_cursor"] is None


def test_the_filter_survives_the_cursor(client, eng):
    """⚠️ A filter dropped on page 2 leaks every other company's rows."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, slug = _org(eng)
    other_id, _ = _org(eng)
    for i in range(4):
        _audit(eng, org_id=org_id, actor="a@x.io", action=action,
               created_at=datetime.now(UTC) - timedelta(seconds=i))
    _audit(eng, org_id=other_id, actor="a@x.io", action=action)

    served, _ = _drain(client, viewer, limit=2, action=action, org_slug=slug)
    assert len(served) == 4, "the org filter was lost after page 1"


# ── The cursor is opaque, and a bad one is the CALLER's error ──────────────


@pytest.mark.parametrize("bad", [
    "not-base64!!",
    "YWJj",                                    # decodes, but has no separator
    "MjAyNi0wMS0wMXxub3QtYS11dWlk",            # valid date, id is not a UUID
    "fGFiYw",                                  # empty timestamp half
])
def test_a_malformed_cursor_is_400_and_never_500(client, eng, bad):
    """⚠️ And never a silent restart from the top.

    Falling back to page 1 turns a hand-edited URL into an infinite scroll,
    which presents as a hung console rather than as an error.
    """
    _, _, viewer = _make(eng, "viewer")
    assert _read(client, viewer, cursor=bad).status_code == 400


def test_the_cursor_does_not_publish_the_ordering_key(client, eng):
    """Opaque so the ordering stays changeable. H-7 may yet force a change."""
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    for _ in range(2):
        _audit(eng, org_id=None, actor="a@x.io", action=action)
    cursor = _read(client, viewer, limit=1,
                   action=action).json()["next_cursor"]
    assert cursor and "|" not in cursor and ":" not in cursor


def test_the_limit_is_clamped_rather_than_refused(client, eng):
    from customer_console import operator_activity

    _, _, viewer = _make(eng, "viewer")
    assert _read(client, viewer, limit=10_000).status_code == 200
    assert operator_activity.clamp_limit(10_000) == \
        operator_activity.MAX_LIMIT
    # Zero would be an empty page WITH a cursor, which never terminates.
    for silly in (0, -1, None):
        assert operator_activity.clamp_limit(silly) == \
            operator_activity.DEFAULT_LIMIT


# ── H-7, reproduced rather than asserted ───────────────────────────────────


def test_a_late_commit_can_be_missed_by_a_scroll(client, eng):
    """⚠️ **H-7 on this surface, measured — and why it is payable here.**

    `now()` is the TRANSACTION-START timestamp. A transaction that opens early
    and commits late stamps a time EARLIER than a row already committed by a
    newer transaction. When that stamp lands inside a window the reader has
    already scrolled past, the row is never served to THAT scroll.

    This test reproduces the miss AND the recovery. The recovery is the whole
    argument: migration 168's delta feed persists its cursor and advances it
    forever, so a row stamped behind the high-water mark is lost permanently.
    This cursor is discarded when the reader stops, and a fresh read starts at
    the newest row — so the loss is bounded to one scroll.

    **If this test ever fails because the row is now served, that is good news
    and the ordering has been fixed. Read `CURSOR_IS_EPHEMERAL` and delete the
    caveat rather than the test.**
    """
    _, _, viewer = _make(eng, "viewer")
    action = f"probe.{uuid.uuid4().hex[:8]}"
    org_id, _ = _org(eng)

    _audit(eng, org_id=org_id, actor="a@x.io", action=action)   # old-2
    time.sleep(0.02)
    _audit(eng, org_id=org_id, actor="a@x.io", action=action)   # old-1
    time.sleep(0.02)

    slow = eng.connect()
    slow.execute(text("BEGIN"))
    slow.execute(text("SELECT now()"))          # pins the transaction stamp
    late = str(slow.execute(
        text("INSERT INTO control_audit (organization_id, actor, action) "
             "VALUES (CAST(:o AS UUID), 'slow@x.io', :a) RETURNING id"),
        {"o": org_id, "a": action},
    ).scalar())
    time.sleep(0.02)
    _audit(eng, org_id=org_id, actor="a@x.io", action=action)   # new-1

    # Three rows are VISIBLE, so a page of three ends BELOW the in-flight
    # stamp. That is the shape that produces the miss.
    served, _ = _drain(client, viewer, limit=3, action=action)
    assert len(served) == 3, "the scroll setup did not reproduce"

    slow.execute(text("COMMIT"))
    slow.close()

    with eng.begin() as conn:
        order = [str(r[0]) for r in conn.execute(
            text("SELECT id FROM control_audit WHERE action = :a "
                 "ORDER BY created_at"), {"a": action})]
    assert order.index(late) < len(order) - 1, (
        "the backwards stamp did not occur, so this test proved nothing"
    )

    assert late not in served, (
        "the scroll served the late row — if the ordering was fixed, see the "
        "docstring"
    )

    fresh = _read(client, viewer, limit=50, action=action).json()["activity"]
    assert late in [r["id"] for r in fresh], (
        "⚠️ the late row is missing from a FRESH read too — the loss is no "
        "longer bounded to one scroll, and H-7 now bites this surface as "
        "hard as it bites migration 168"
    )


def test_the_cursor_is_declared_ephemeral_in_the_module(client):
    """R7 — the rule names its fence, and the fence is this constant.

    A durable feed of `control_audit` needs a different ordering guarantee.
    Flipping this to False without answering H-7 is the mistake to catch.
    """
    from customer_console import operator_activity

    assert operator_activity.CURSOR_IS_EPHEMERAL is True


# ── What the trail must never disclose ─────────────────────────────────────


def test_no_activity_row_carries_a_usable_credential(client, eng):
    """⚠️ The fence for a future call site that audits a token by mistake.

    `key.issue` and `discount.issue` record the PREFIX only, deliberately. This
    surface shows `detail` to a VIEWER, so a call site that ever passed the
    minted token instead would publish a working credential to everybody.
    """
    import json as _json

    from customer_console.keys import split_key

    _, _, viewer = _make(eng, "viewer")
    rows = _read(client, viewer, limit=200).json()["activity"]
    assert rows, "no audit rows exist, so this fence proved nothing"

    for row in rows:
        for value in _json.loads(_json.dumps(row["detail"])).values():
            if not isinstance(value, str):
                continue
            parsed = split_key(value)
            assert parsed is None or not parsed[1], (
                f"{row['action']} audited a full key: {value[:16]}..."
            )


def test_the_trail_carries_no_tenant_content(client, eng):
    """D64.5 — the commercial record only.

    `control_audit` holds OUR acts against a tenant. It is not a window into
    the tenant's own data, and this surface must not become one.
    """
    with eng.begin() as conn:
        columns = {
            r[0] for r in conn.execute(text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'control_audit'"))
        }
    # OPC-ID-3 (task 6971) added the kind of the actor and the target of the act.
    assert columns == {"id", "organization_id", "actor", "actor_kind", "action",
                       "target_kind", "target_id", "detail", "created_at"}, (
        "control_audit grew a column — check it is still commercial record"
    )


# ── OPC-ID-5: the stamp "Changed by", and the filters by target and date ──
# Spec: `operator_signin_and_record.md` §7.1 done-whens 27, 28 and 30.


def _act(eng, target, action, *, actor="priya@x.io", detail=None, org_id=None,
         ago_min=0, kind="staff"):
    """One recorded act on a target, by the real writer, *ago_min* minutes ago."""
    from customer_console.audit import Actor, write_audit

    with eng.begin() as conn:
        write_audit(conn, org_id, action, detail or {}, actor=Actor(actor, kind),
                    target_kind=target[0], target_id=target[1])
        conn.execute(
            text("UPDATE control_audit SET created_at = now() - make_interval(mins => :m) "
                 "WHERE target_kind = :k AND target_id = :i AND created_at = now()"),
            {"m": ago_min, "k": target[0], "i": target[1]},
        )


def _last(client, token, *targets):
    return client.get("/activity/last", headers=_auth(token),
                      params=[("target", f"{k}:{i}") for k, i in targets])


def _id() -> str:
    return f"probe-{uuid.uuid4().hex[:8]}"


def test_the_stamp_is_the_newest_change_of_each_target(client, eng):
    """Done-when 27, and a `viewer` reads it (done-when 30)."""
    _, _, viewer = _make(eng, "viewer")
    # The name of a model can hold a colon. Only the first one divides.
    rate, model, none = ("tier_rate", f"{_id()}/chat"), ("model", f"v/{_id()}:free"), ("tier", _id())
    _act(eng, rate, "catalog.tier_rate", actor="old@x.io", ago_min=60)
    _act(eng, rate, "catalog.tier_rate", actor="new@x.io", ago_min=5)
    _act(eng, model, "catalog.profile", actor="shared", kind="breakglass")

    r = _last(client, viewer, rate, model, none)
    assert r.status_code == 200, r.text
    got = {(x["target_kind"], x["target_id"]): x for x in r.json()["last"]}
    assert got.keys() == {rate, model}, "a target with no record gives no row"
    assert got[rate]["actor"] == "new@x.io" and got[rate]["action"] == "catalog.tier_rate"
    assert got[model]["actor_kind"] == "breakglass"
    age = datetime.now(UTC) - datetime.fromisoformat(got[rate]["created_at"])
    assert timedelta(minutes=4) < age < timedelta(minutes=7)
    assert "detail" not in got[rate]


@pytest.mark.parametrize(("kind", "real", "action", "detail"), [
    ("tier", "catalog.binding", "refused", {}),
    ("tier", "catalog.binding", "catalog.chat_try", {}),
    ("tier", "catalog.binding", "catalog.binding", {"old": {}, "new": {}, "changed": False}),
    ("tier", "catalog.binding", "catalog.decide_try", {}),
    ("operator", "operator.update", "operator.signin", {}),
    ("org", "org.lifecycle", "org.form_close_asked", {}),
    ("org", "org.lifecycle", "org.provision", {"changed": False}),
    ("org", "org.lifecycle", "org.rename", {"name": "Kite", "previous_name": "Kite"}),
    ("org_key", "key.issue", "key.revoke", {"revoked": False}),
    ("provider_key", "provider.credential.install", "provider.credential.revoke", {"revoked": 0}),
    # A real act of another kind of thing, on this kind.
    ("tier", "catalog.binding", "org.lifecycle", {}),
])
def test_an_act_that_changed_nothing_sets_no_stamp(client, eng, kind, real, action, detail):
    """Done-when 28."""
    _, _, viewer = _make(eng, "viewer")
    target = (kind, _id())
    _act(eng, target, action, actor="tried@x.io", detail=detail)
    assert _last(client, viewer, target).json()["last"] == []
    _act(eng, target, real, actor="did@x.io", ago_min=30)
    [row] = _last(client, viewer, target).json()["last"]
    assert row["actor"] == "did@x.io", f"{action} hid the person who made the change"


def test_a_real_revoke_and_a_real_rename_do_set_it(client, eng):
    _, _, viewer = _make(eng, "viewer")
    key, vendor, org = ("org_key", _id()), ("provider_key", _id()), ("org", _id())
    _act(eng, key, "key.revoke", detail={"revoked": True})
    _act(eng, vendor, "provider.credential.revoke", detail={"revoked": 1})
    _act(eng, org, "org.rename", detail={"name": "Kite", "previous_name": "Kit"})
    assert len(_last(client, viewer, key, vendor, org).json()["last"]) == 3


def test_the_own_key_of_a_customer_is_no_change_of_our_vendor_key(client, eng):
    _, _, viewer = _make(eng, "viewer")
    org_id, _ = _org(eng)
    vendor = ("provider_key", _id())
    _act(eng, vendor, "provider.credential.install", actor="ours@x.io", ago_min=60)
    _act(eng, vendor, "provider.credential.install", actor="theirs@x.io", org_id=org_id)
    [row] = _last(client, viewer, vendor).json()["last"]
    assert row["actor"] == "ours@x.io"


def test_a_real_route_sets_the_stamp(client, eng):
    """The route itself, so a rename of an act or of a target fails here."""
    _, _, viewer = _make(eng, "viewer")
    _, slug = _org(eng)
    r = client.post("/keys", headers=_auth(SHARED), json={"org_slug": slug, "label": "a"})
    assert r.status_code == 200, r.text
    [row] = _last(client, viewer, ("org_key", r.json()["prefix"])).json()["last"]
    assert row["action"] == "key.issue" and row["actor_kind"] == "breakglass"


def test_a_second_add_of_the_same_person_sets_no_stamp(client, eng):
    _, _, viewer = _make(eng, "viewer")
    body = {"email": f"{_id()}@x.io".lower(), "role": "viewer"}
    target = ("operator", body["email"])
    assert client.post("/operators", headers=_auth(SHARED), json=body).status_code == 200
    [first] = _last(client, viewer, target).json()["last"]
    assert client.post("/operators", headers=_auth(SHARED), json=body).status_code == 200
    assert _last(client, viewer, target).json()["last"] == [first]


def test_the_target_filter_on_a_page_shows_the_uses_of_the_shared_key(client, eng):
    from customer_console import operator_activity

    _, _, viewer = _make(eng, "viewer")
    page = ("route", _id())
    _act(eng, page, operator_activity.BREAKGLASS_USE)
    got = client.get("/activity", headers=_auth(viewer),
                     params={"target_kind": "route", "target_id": page[1]}).json()["activity"]
    assert [r["action"] for r in got] == [operator_activity.BREAKGLASS_USE]


def test_the_org_list_gives_the_target_of_a_customer(client, eng):
    """The page of a customer asks for its stamp by this id, and not by slug."""
    _, _, viewer = _make(eng, "viewer")
    org_id, slug = _org(eng)
    _act(eng, ("org", org_id), "org.rename", org_id=org_id,
         detail={"name": "New", "previous_name": "Old"})
    listed = client.get("/orgs", headers=_auth(viewer)).json()["organizations"]
    assert [o["id"] for o in listed if o["slug"] == slug] == [org_id]
    [row] = _last(client, viewer, ("org", org_id)).json()["last"]
    assert row["action"] == "org.rename"


def test_a_row_of_the_log_names_its_target(client, eng):
    _, _, viewer = _make(eng, "viewer")
    target = ("tier", _id())
    _act(eng, target, "catalog.binding")
    [row] = _read(client, viewer, target_kind="tier", target_id=target[1]).json()["activity"]
    assert (row["target_kind"], row["target_id"]) == target


@pytest.mark.parametrize("bad", ["tier", "tier:", "tier: ", "member:a@x.io", "nope:1", ":x", ""])
def test_a_bad_target_is_400(client, eng, bad):
    _, _, viewer = _make(eng, "viewer")
    r = client.get("/activity/last", headers=_auth(viewer), params={"target": bad})
    assert r.status_code == 400, r.text


def test_a_hundred_targets_pass_and_one_more_is_refused(client, eng):
    """Never cut: a target with no answer would read as "no record"."""
    _, _, viewer = _make(eng, "viewer")
    many = [("tier", f"t{n}") for n in range(101)]
    assert _last(client, viewer, *many[:100], many[0]).status_code == 200
    assert _last(client, viewer, *many).status_code == 400
    assert _last(client, viewer).json() == {"last": []}


def test_the_target_and_date_filters_narrow_and_combine(client, eng):
    _, _, viewer = _make(eng, "viewer")
    one, two = ("tier", _id()), ("tier", _id())
    _act(eng, one, "catalog.binding", ago_min=600)
    _act(eng, one, "catalog.unbind", ago_min=10)
    _act(eng, two, "catalog.binding", ago_min=10)

    def acts(**params):
        r = _read(client, viewer, target_kind="tier", **params)
        assert r.status_code == 200, r.text
        return [x["action"] for x in r.json()["activity"]]

    hour = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    assert acts(target_id=one[1]) == ["catalog.unbind", "catalog.binding"]
    assert acts(target_id=one[1], since=hour) == ["catalog.unbind"]
    assert acts(target_id=one[1], until=hour) == ["catalog.binding"]
    assert acts(target_id=one[1], since=hour, until=hour) == []
    assert len(acts(limit=200)) >= 3, "the kind alone is a filter too"


def test_the_window_includes_its_start_and_not_its_end(client, eng):
    _, _, viewer = _make(eng, "viewer")
    action, at = f"probe.{uuid.uuid4().hex[:8]}", "2026-12-20T00:00:00+05:30"
    _audit(eng, org_id=None, actor="a@x.io", action=action, created_at=at)
    assert len(_read(client, viewer, action=action, since=at).json()["activity"]) == 1
    assert _read(client, viewer, action=action, until=at).json()["activity"] == []


def test_a_filter_that_the_server_would_have_to_guess_is_refused(client, eng):
    _, _, viewer = _make(eng, "viewer")
    assert _read(client, viewer, target_id="x").status_code == 400
    assert _read(client, viewer, since="2026-12-20T00:00:00").status_code == 422


# ── The role gate ──────────────────────────────────────────────────────────


def test_both_activity_routes_are_named_in_the_matrix(client):
    """The matrix fails CLOSED, so an unnamed route is refused in CI, not
    discovered in production. This states the expected rows out loud."""
    from customer_console import operator_roles
    from customer_console.operators import VIEWER

    for route in ("/activity", "/activity/actions", "/activity/last"):
        rule = operator_roles.rule_for("GET", route)
        assert rule is not None and rule.min_role == VIEWER
        assert rule.elevated is False


def test_an_unauthenticated_caller_reads_nothing(client):
    assert client.get("/activity").status_code == 401


# ── The R8 gate cannot silently disarm ─────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_activity.py" in r8_lists.must_run()


def test_this_suite_is_named_in_the_spec_verification_block() -> None:
    spec = (
        _ROOT / "project-docs" / "specs" / "operator_identity_and_access.md"
    ).read_text(encoding="utf-8")
    assert "tests/unit/test_operator_activity.py" in spec
