"""The alarm on the shared operator key, the limit on wrong keys, the record of
the bootstrap, and the lock-out script — OPC-ID-2, task 6969.

Spec: ``operator_signin_and_record.md`` §5.2, §5.4 and §7.1 done-whens 8 to 12
and 14.

⚠️ **R8.** The record goes on its own connection because the transaction of a
refused request rolls back. A fake has no transactions, so it would agree with
the broken version too.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_operator_breakglass.py -v -rs
"""
from __future__ import annotations

import io
import logging
import os
import pathlib
import threading
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("fastapi")
from customer_console import operator_breakglass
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
WRONG = {"Authorization": "Bearer wrong"}
USE = "operator.breakglass"
LIMITED = "operator.key_limited"


@pytest.fixture(scope="module", autouse=True)
def _scratch_db():
    """A database of its own: the bootstrap needs an EMPTY staff list, and a
    count of the use rows must not read the rows of another suite."""
    from customer_console.db import get_engine

    name = f"cc_breakglass_{uuid.uuid4().hex[:12]}"
    admin = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = _URL.rsplit("/", 1)[0] + "/" + name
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
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def eng(_scratch_db):
    e = create_engine(_scratch_db, future=True)
    with e.begin() as conn:
        conn.execute(text("DELETE FROM control_audit"))
        conn.execute(text("DELETE FROM operator_session"))
        conn.execute(text("UPDATE operator SET added_by = NULL"))
        conn.execute(text("DELETE FROM operator"))
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch, _scratch_db):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def clock(monkeypatch):
    """Move the minute without a sleep."""
    from customer_console import operator_breakglass

    at = [1000.0]
    monkeypatch.setattr(operator_breakglass, "_now", lambda: at[0])
    return at


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


KEY = _auth(SHARED)


def _rows(eng, action: str) -> list[dict]:
    with eng.begin() as conn:
        return [
            dict(r._mapping)
            for r in conn.execute(
                text("SELECT actor, action, organization_id, detail FROM control_audit "
                     "WHERE action = :a ORDER BY created_at, id"),
                {"a": action},
            )
        ]


def _uses(eng) -> list[tuple[str, str]]:
    rows = _rows(eng, USE)
    assert all(r["actor"] == "breakglass" for r in rows)
    return [(r["detail"]["method"], r["detail"]["path"]) for r in rows]


def _org(eng) -> str:
    slug = f"acme-{uuid.uuid4().hex[:8]}"
    with eng.begin() as conn:
        conn.execute(
            text("INSERT INTO organization (slug, name, status) VALUES (:s, 'Acme', 'active')"),
            {"s": slug},
        )
    return slug


def _person(eng, role: str = "viewer", status: str = "active") -> tuple[str, str]:
    """A named operator and a live session."""
    from customer_console import operator_sessions, store

    email = f"{role}-{uuid.uuid4().hex[:8]}@fracktal.in"
    now = datetime.now(UTC)
    issued = operator_sessions.issue(now=now)
    with eng.begin() as conn:
        op = conn.execute(
            text("INSERT INTO operator (email, role, status) VALUES (:e, :r, :s) RETURNING id"),
            {"e": email, "r": role, "s": status},
        ).scalar_one()
        store.operator_session_insert(
            conn, operator_id=str(op), prefix=issued.prefix,
            key_hash=issued.key_hash, expires_at=now + timedelta(hours=12),
        )
    return email, issued.token


# ── Done-when 8 and 9: one record of a use, and one a minute for a route ───


def test_a_read_a_write_and_a_refused_write_each_leave_one_use(client, eng):
    slug = _org(eng)
    assert client.get("/orgs", headers=KEY).status_code == 200
    assert client.post(
        "/credits/grant", headers=KEY,
        json={"org_slug": slug, "credits": "1", "reason": "manual"},
    ).status_code == 200
    refused = client.post(
        "/orgs/lifecycle", headers=KEY, json={"org_slug": "no-such-org", "target": "suspended"},
    )
    assert refused.status_code == 404, refused.text

    assert _uses(eng) == [
        ("GET", "/orgs"), ("POST", "/credits/grant"), ("POST", "/orgs/lifecycle"),
    ]
    # The rows of the acts themselves stay as they were.
    assert [r["actor"] for r in _rows(eng, "credits.grant")] == ["breakglass"]
    assert [r["actor"] for r in _rows(eng, "refused")] == ["breakglass"]


def test_sixty_reads_of_a_route_in_a_minute_write_one_record(client, eng, clock):
    for i in range(60):
        clock[0] = 1000.0 + i * 0.9
        assert client.get("/operators", headers=KEY).status_code == 200
    assert _uses(eng) == [("GET", "/operators")]

    # Another route has its own minute.
    client.get("/activity/actions", headers=KEY)
    assert _uses(eng) == [("GET", "/operators"), ("GET", "/activity/actions")]

    # And the same route writes again when the minute is over.
    clock[0] = 1060.0
    client.get("/operators", headers=KEY)
    assert _uses(eng).count(("GET", "/operators")) == 2


def test_a_read_does_not_hide_a_write_of_the_same_path(client, eng, clock):
    client.get("/operators", headers=KEY)
    client.post("/operators", headers=KEY, json={"email": "a@fracktal.in", "role": "viewer"})
    assert _uses(eng) == [("GET", "/operators"), ("POST", "/operators")]


def test_two_ids_of_one_route_share_the_minute_and_no_id_is_kept(client, eng, clock):
    """The TEMPLATE is the route. A mark for each URL would have no bound."""
    for _ in range(2):
        client.patch(f"/operators/{uuid.uuid4()}", headers=KEY, json={"role": "viewer"})
    assert _uses(eng) == [("PATCH", "/operators/{operator_id}")]


def test_calls_at_the_same_moment_write_one_record(client, eng, clock):
    calls = [
        threading.Thread(target=client.get, args=("/operators",), kwargs={"headers": KEY})
        for _ in range(8)
    ]
    for c in calls:
        c.start()
    for c in calls:
        c.join(timeout=30)
    assert _uses(eng) == [("GET", "/operators")]


def test_a_named_session_writes_no_use(client, eng):
    _, token = _person(eng, "admin")
    assert client.get("/orgs", headers=_auth(token)).status_code == 200
    assert _uses(eng) == []


# ── A record never changes the answer ──────────────────────────────────────


def test_a_failed_record_still_answers_and_gives_the_minute_back(client, eng, monkeypatch):
    from customer_console import operator_breakglass

    real = operator_breakglass.get_engine

    def broken():
        raise RuntimeError("no database")

    monkeypatch.setattr(operator_breakglass, "get_engine", broken)
    assert client.get("/operators", headers=KEY).status_code == 200
    assert _uses(eng) == []

    # The next use, in the same minute, writes the row that the first one lost.
    monkeypatch.setattr(operator_breakglass, "get_engine", real)
    assert client.get("/operators", headers=KEY).status_code == 200
    assert _uses(eng) == [("GET", "/operators")]


def test_a_locked_table_does_not_hold_a_read(client, eng):
    """A migration can hold the table. The read waits half a second, no more."""
    with eng.connect() as holder:
        tx = holder.begin()
        holder.execute(text("LOCK TABLE control_audit IN ACCESS EXCLUSIVE MODE"))
        started = datetime.now(UTC)
        assert client.get("/operators", headers=KEY).status_code == 200
        took = datetime.now(UTC) - started
        tx.rollback()
    assert took < timedelta(seconds=10)
    assert _uses(eng) == []


def test_the_marks_have_a_bound(monkeypatch, clock):
    from customer_console import operator_breakglass as alarm

    monkeypatch.setattr(alarm, "MAX_MARKS", 3)
    for i in range(10):
        clock[0] += 1
        assert alarm._claim(f"m{i}") is not None
    assert len(alarm._marks) == 3
    assert alarm._claim("m9") is None, "the newest mark must survive the bound"


# ── Done-when 10: the limit on wrong keys ──────────────────────────────────


def test_the_sixth_wrong_key_answers_429_and_a_correct_key_passes(client, eng, clock):
    codes = [client.get("/orgs", headers=WRONG).status_code for _ in range(8)]
    assert codes == [401] * 5 + [429] * 3

    # 🔴 The lock-out case. A guess in a loop must not stop the emergency path.
    assert client.get("/orgs", headers=KEY).status_code == 200
    late = client.get("/orgs", headers=WRONG)
    assert late.status_code == 429
    assert late.headers["retry-after"] == "60"
    assert late.json() == {"detail": "Too many wrong keys. Wait one minute."}

    # One record for the whole minute, and it names no person.
    rows = _rows(eng, LIMITED)
    assert [(r["actor"], r["detail"]) for r in rows] == [
        ("system", {"method": "GET", "path": "/orgs"})
    ]


def test_the_limit_ends_after_a_minute(client, eng, clock):
    for _ in range(6):
        client.get("/orgs", headers=WRONG)
    clock[0] += 60
    assert client.get("/orgs", headers=WRONG).status_code == 401


def test_no_key_is_not_a_guess(client, eng, clock):
    for headers in ({}, {"Authorization": "Bearer "}, {"Authorization": "Basic x"}):
        for _ in range(7):
            assert client.get("/orgs", headers=headers).status_code == 401
    assert client.get("/orgs", headers=WRONG).status_code == 401
    assert _rows(eng, LIMITED) == []


def test_a_wrong_key_that_is_not_ascii_is_a_401_and_counts(client, eng, clock):
    """`compare_digest` raises on such a str: it was a 500, and it did not count."""
    odd = {"Authorization": "Bearer clé".encode("latin-1")}
    assert [client.get("/orgs", headers=odd).status_code for _ in range(6)] == [401] * 5 + [429]


def test_the_limit_does_not_touch_a_session_or_a_key_arm(client, eng, clock):
    """A dual-arm door sends only the OPERATOR arm to the limit.

    Its wrong operator key counts, or that door would be the way around the
    limit. A deployment key and an API key never meet the bucket.
    """
    for _ in range(6):
        last = client.post("/registry/resolve", headers=WRONG, json={"email": "a@b.co"})
    assert last.status_code == 429

    _, token = _person(eng)
    assert client.get("/operators", headers=_auth(token)).status_code == 200
    shaped = "_".join(["cc", "depl", "0" * 12, "s" * 20])
    for _ in range(7):
        r = client.post("/registry/resolve", headers=_auth(shaped), json={"email": "a@b.co"})
        assert (r.status_code, r.json()["detail"]) == (401, "Invalid API key")
    live = "_".join(["cc", "live", "0" * 12, "s" * 20])
    assert client.get("/billing/catalog", headers=_auth(live)).status_code == 401


def test_a_key_of_another_class_is_not_a_guess(client, eng, clock):
    """A box with a wrong setting sends its own key. That is no attack."""
    whole = "_".join(["cc", "live", "0" * 12, "s" * 20])
    half = "_".join(["cc", "depl", "0" * 12])
    code = "_".join(["cc", "disc", "0" * 12, "s" * 20])

    def go(token: str):
        return client.post("/registry/resolve", headers=_auth(token), json={"email": "a@b.co"})

    for token in (whole, half, code):
        for _ in range(8):
            r = go(token)
            assert (r.status_code, r.json()["detail"]) == (401, "Unauthorized"), token[:7]
    assert _rows(eng, LIMITED) == []

    # A real wrong key still has its five, and the sixth is the alarm.
    assert [go("wrong").status_code for _ in range(6)] == [401] * 5 + [429]
    assert len(_rows(eng, LIMITED)) == 1
    # The limit is shut now, and the other class still gets its own answer.
    assert go(whole).status_code == 401


# ── The lock of the state. The hook runs the second call INSIDE the first ──


@pytest.mark.parametrize("env", ["live", "depl", "disc"])
def test_a_guess_counts_when_the_shared_key_has_that_start(client, eng, clock, monkeypatch, env):
    """Task 7021. A person can set the shared key to any value."""
    def shaped(scheme: str, letter: str) -> dict[str, str]:
        return _auth("_".join(["cc", scheme, "0" * 12, letter * 20]))

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN",
                       shaped(env, "k")["Authorization"].removeprefix("Bearer "))
    codes = [client.get("/orgs", headers=shaped(env, "s")).status_code for _ in range(8)]
    assert codes == [401] * 5 + [429] * 3
    assert len(_rows(eng, LIMITED)) == 1
    assert client.get("/orgs", headers=shaped(env, "k")).status_code == 200
    # The key of a third class is still an error of a box, and no guess.
    other = "disc" if env != "disc" else "live"
    assert client.get("/orgs", headers=shaped(other, "s")).status_code == 401


def _second_call(run, into: list):
    """A hook that starts *run* on a thread, one time, and lets it try.

    With the lock the thread waits, so the join ends at its limit. Without the
    lock the thread finishes there, on the state that the first call read. A
    slow machine can only make the thread later, which never fails the test.
    """
    threads: list[threading.Thread] = []

    def hook() -> None:
        if not threads:
            threads.append(threading.Thread(target=lambda: into.append(run())))
            threads[0].start()
            threads[0].join(timeout=1)

    return hook, threads


def test_two_calls_at_the_last_free_place_do_not_both_take_it(monkeypatch, clock):
    from customer_console import operator_breakglass as alarm

    request = SimpleNamespace(method="GET", scope={})
    monkeypatch.setattr(alarm, "_record", lambda *a, **k: None)
    codes: list[int] = []
    hook, threads = _second_call(lambda: alarm.refuse_wrong_key(request).status_code, codes)

    class Slow(deque):
        def append(self, at):
            hook()
            super().append(at)

    monkeypatch.setattr(alarm, "_wrong", Slow([clock[0]] * 4, maxlen=5))
    first = alarm.refuse_wrong_key(request).status_code
    threads[0].join(timeout=30)
    assert (first, codes) == (401, [429])


def test_two_calls_in_one_minute_do_not_both_take_the_mark(monkeypatch, clock):
    from customer_console import operator_breakglass as alarm

    claims: list[float | None] = []
    hook, threads = _second_call(lambda: alarm._claim("m"), claims)

    class Slow(dict):
        def __setitem__(self, mark, at):
            hook()
            super().__setitem__(mark, at)

    monkeypatch.setattr(alarm, "_marks", Slow())
    first = alarm._claim("m")
    threads[0].join(timeout=30)
    assert (first, claims) == (clock[0], [None])


# ── Done-when 11: the message holds the facts ──────────────────────────────


def test_the_message_holds_the_method_and_the_route(client, eng, caplog):
    person = str(uuid.uuid4())
    with caplog.at_level(logging.WARNING, logger="platform.auth"):
        client.patch(f"/operators/{person}?x=secret-in-url", headers=KEY, json={"role": "viewer"})
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith(USE)]
    assert said == ["operator.breakglass PATCH /operators/{operator_id}"]


def test_no_line_holds_a_key(client, eng, caplog, clock):
    guess = "g" * 24
    with caplog.at_level(logging.DEBUG, logger="platform.auth"):
        for _ in range(6):
            client.get("/orgs", headers=_auth(guess))
        client.get("/orgs", headers=KEY)
    said = caplog.text + str([r.__dict__ for r in caplog.records if r.name == "platform.auth"])
    assert "operator.key_limited GET /orgs" in said
    assert guess not in said and SHARED not in said


# ── Done-when 12: the bootstrap leaves a record ────────────────────────────

TENANT = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def sign_in(client, monkeypatch):
    """Sign in as an address that the directory names. No network."""
    from customer_console import operator_signin

    monkeypatch.setenv("OPERATOR_ENTRA_TENANT_ID", TENANT)
    monkeypatch.setenv("OPERATOR_STAFF_DOMAINS", "fracktal.in")

    def go(email: str):
        monkeypatch.setattr(
            operator_signin, "verify_signin_token",
            lambda _t: operator_signin.VerifiedIdentity(
                email=email, tid=TENANT, subject=f"sub-{email}", method="oauth"
            ),
        )
        return client.post("/operators/session", json={"access_token": "t"})

    return go


def test_the_bootstrap_writes_one_record(sign_in, eng, monkeypatch):
    monkeypatch.setenv("OPERATOR_BOOTSTRAP_EMAIL", "first@fracktal.in")
    assert sign_in("first@fracktal.in").status_code == 200
    rows = _rows(eng, "operator.bootstrap")
    assert [(r["actor"], r["detail"]) for r in rows] == [
        ("first@fracktal.in", {"email": "first@fracktal.in", "role": "admin"})
    ]
    # The second sign-in is an ordinary one.
    assert sign_in("first@fracktal.in").status_code == 200
    assert len(_rows(eng, "operator.bootstrap")) == 1


def test_a_refused_stranger_leaves_no_bootstrap_record(sign_in, eng, monkeypatch):
    """The insert runs for a colleague who is not the named address, and the
    403 takes it back. A record that stayed would name an admin nobody made."""
    monkeypatch.setenv("OPERATOR_BOOTSTRAP_EMAIL", "first@fracktal.in")
    assert sign_in("other@fracktal.in").status_code == 403
    assert _rows(eng, "operator.bootstrap") == []


def test_no_bootstrap_address_means_no_record(sign_in, eng, monkeypatch):
    monkeypatch.delenv("OPERATOR_BOOTSTRAP_EMAIL", raising=False)
    assert sign_in("first@fracktal.in").status_code == 403
    assert _rows(eng, "operator.bootstrap") == []


# ── The feed, and the count of the red line ────────────────────────────────


def test_the_feed_hides_the_uses_until_the_filter_names_them(client, eng):
    client.post("/operators", headers=KEY, json={"email": "a@fracktal.in", "role": "viewer"})
    _, token = _person(eng)
    read = lambda **q: client.get("/activity", headers=_auth(token), params=q).json()  # noqa: E731

    # The act of the shared key stays in the feed. Only its use row goes.
    assert [r["action"] for r in read()["activity"]] == ["operator.add"]
    assert [r["action"] for r in read(actor="breakglass")["activity"]] == ["operator.add"]
    assert [r["action"] for r in read(action=USE)["activity"]] == [USE]
    assert USE in client.get("/activity/actions", headers=_auth(token)).json()["actions"]


def test_the_count_reads_the_uses_of_seven_days_and_only_them(client, eng):
    _, token = _person(eng)
    count = lambda **q: client.get(  # noqa: E731
        "/activity", headers=_auth(token), params=q).json()["breakglass_uses_7d"]
    assert count() == 0

    with eng.begin() as conn:
        for action, age in ((USE, 1), (USE, 6), (USE, 8), ("credits.grant", 1), (LIMITED, 1)):
            conn.execute(
                text("INSERT INTO control_audit (actor, action, detail, created_at) VALUES "
                     "('breakglass', :a, '{}', now() - make_interval(days => :d))"),
                {"a": action, "d": age},
            )
    assert count() == 2
    # It answers for the box, whatever the filter of the page says.
    assert count(action="operator.add") == 2
    # The page of one customer ignores the count, so the read skips it.
    assert count(org_slug="acme") is None
    # A later page does not count again.
    page = client.get("/activity", headers=_auth(token), params={"limit": 1}).json()
    assert page["next_cursor"]
    assert count(cursor=page["next_cursor"]) is None


# ── Done-when 14: the lock-out script ──────────────────────────────────────


@pytest.fixture
def rescue(client):
    """Run the script through the app. `typed` is what the person types."""
    from customer_console import operator_rescue

    client.headers.update(KEY)

    def run(*argv: str, typed: str, reason: str = "Google is down") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = operator_rescue.main(
            [*argv, "--reason", reason],
            client=client, ask=lambda _q: typed, out=out, err=err,
        )
        return code, out.getvalue(), err.getvalue()

    return run


def _state(eng, email: str) -> tuple[str, str] | None:
    with eng.begin() as conn:
        row = conn.execute(
            text("SELECT role, status FROM operator WHERE email = :e"), {"e": email}
        ).first()
    return (row[0], row[1]) if row else None


def _act(eng, action: str) -> dict:
    """The one row of the act, by the shared key."""
    rows = _rows(eng, action)
    assert len(rows) == 1 and rows[0]["actor"] == "breakglass", rows
    return rows[0]["detail"]


def test_the_script_adds_an_operator(rescue, eng):
    code, out, err = rescue("add", "--email", "New@Fracktal.in", "--role", "admin",
                            typed="new@fracktal.in")
    assert code == 0, err
    assert _state(eng, "new@fracktal.in") == ("admin", "active")
    assert _act(eng, "operator.add") == {"email": "new@fracktal.in", "role": "admin"}
    # The route keeps no reason, so the person must carry it to the task.
    assert "Google is down" in out and SHARED not in out


def test_the_script_promotes_an_operator(rescue, eng):
    email, _ = _person(eng, "viewer")
    code, _, err = rescue("promote", "--email", email, "--role", "admin", typed=email)
    assert code == 0, err
    assert _state(eng, email) == ("admin", "active")
    detail = _act(eng, "operator.update")
    assert (detail["role"], detail["reason"]) == ("admin", "Google is down")


def test_the_script_reactivates_an_operator(rescue, eng):
    email, _ = _person(eng, "admin", status="deactivated")
    code, _, err = rescue("reactivate", "--email", email, typed=email)
    assert code == 0, err
    assert _state(eng, email) == ("admin", "active")
    detail = _act(eng, "operator.update")
    assert (detail["status"], detail["reason"]) == ("active", "Google is down")


def test_the_script_suspends_a_customer(rescue, eng):
    slug = _org(eng)
    code, _, err = rescue("suspend", "--org", slug, typed=slug)
    assert code == 0, err
    assert _act(eng, "org.lifecycle") == {
        "from": "active", "to": "suspended", "reason": "Google is down",
        "old": {"status": "active"}, "new": {"status": "suspended"}}


def test_the_script_revokes_a_key(rescue, client, eng):
    slug = _org(eng)
    made = client.post("/keys", headers=KEY, json={"org_slug": slug, "label": "t"}).json()
    prefix = made["prefix"]
    code, _, err = rescue("revoke-key", "--org", slug, "--prefix", prefix, typed=prefix)
    assert code == 0, err
    assert _act(eng, "key.revoke") == {
        "prefix": prefix, "revoked": True, "label": "t", "reason": "Google is down"}


def test_the_script_does_not_call_a_no_op_done(rescue, client, eng):
    """Each of these answers 200 on the route, and changes nothing."""
    email, _ = _person(eng, "admin", status="deactivated")
    code, _, err = rescue("add", "--email", email, "--role", "admin", typed=email)
    assert (code, _state(eng, email)) == (2, ("admin", "deactivated"))
    assert "reactivate" in err

    slug = _org(eng)
    gone = "cc_live_" + "0" * 12
    code, _, err = rescue("revoke-key", "--org", slug, "--prefix", gone, typed=gone)
    assert code == 2 and "no live key" in err


@pytest.mark.parametrize("fault", ["500", "timeout", "a page", "a list", "no list", "a bad row", "a bad type"])
@pytest.mark.parametrize("command", ["add", "promote", "reactivate"])
def test_an_accepted_write_with_no_read_back_is_not_refused(
    rescue, client, eng, monkeypatch, command, fault
):
    if command == "add":
        email, more = "new@fracktal.in", ("--role", "admin")
    elif command == "promote":
        email, more = _person(eng, "viewer")[0], ("--role", "admin")
    else:
        email, more = _person(eng, "admin", status="deactivated")[0], ()

    real, wrote = client.request, []

    def request(method, path, **kw):
        if method == "GET" and wrote:
            if fault == "timeout":
                raise httpx.ReadTimeout("slow")
            if fault != "500":  # a 200 that the Console did not write (task 7021)
                return httpx.Response(200, text={
                    "a page": "<html>wait</html>", "a list": "[]", "no list": "{}",
                    "a bad row": '{"operators": [{}]}',
                    "a bad type": '{"operators": [{"id": "1", "email": 5, "role": "admin",'
                                  ' "status": "active"}]}'}[fault])
            return httpx.Response(500, text="boom")
        answer = real(method, path, **kw)
        if method != "GET":
            wrote.append(answer.status_code)
        return answer

    monkeypatch.setattr(client, "request", request)
    code, out, err = rescue(command, "--email", email, *more, typed=email)
    assert (code, wrote) == (3, [200])
    assert err.startswith("The write was accepted, and the read-back failed")
    assert "refused:" not in err and "done:" not in out
    # The line for the task is there, with the address and the reason.
    assert f"{command}: {email}" in out and "Google is down" in out
    assert _state(eng, email) == ("admin", "active")


def test_a_read_that_nobody_can_read_before_the_write_is_refused(rescue, client, eng, monkeypatch):
    """Task 7021. No write was sent, so the script says "refused" and exits 2."""
    email, _ = _person(eng, "viewer")
    real, sent = client.request, []

    def request(method, path, **kw):
        sent.append(method)
        if method == "GET":
            return httpx.Response(200, text="<html>wait</html>")
        return real(method, path, **kw)

    monkeypatch.setattr(client, "request", request)
    code, out, err = rescue("promote", "--email", email, "--role", "admin", typed=email)
    assert code == 2 and err.startswith("refused:") and "accepted" not in out
    assert "PATCH" not in sent and _state(eng, email) == ("viewer", "active")


@pytest.mark.parametrize("command", ["add", "promote", "reactivate", "suspend", "revoke-key"])
def test_a_write_with_an_answer_that_nobody_can_read_is_not_refused(
    rescue, client, eng, monkeypatch, command
):
    """Task 7021. A proxy can answer 200 with a page after the write landed."""
    slug = _org(eng)
    if command == "add":
        argv, typed = ("--email", "new@fracktal.in", "--role", "admin"), "new@fracktal.in"
    elif command in ("promote", "reactivate"):
        status = "active" if command == "promote" else "deactivated"
        typed = _person(eng, "viewer", status=status)[0]
        argv = ("--email", typed, *(("--role", "admin") if command == "promote" else ()))
    elif command == "suspend":
        argv, typed = ("--org", slug), slug
    else:
        made = client.post("/keys", headers=KEY, json={"org_slug": slug, "label": "t"}).json()
        typed = made["prefix"]
        argv = ("--org", slug, "--prefix", typed)
    real = client.request

    def request(method, path, **kw):
        answer = real(method, path, **kw)
        return answer if method == "GET" else httpx.Response(200, text="<html>wait</html>")

    monkeypatch.setattr(client, "request", request)
    code, out, err = rescue(command, *argv, typed=typed)
    assert code == 3 and "refused:" not in err and "done:" not in out
    target = f"the customer {slug}" if "--org" in argv else typed
    assert f"{command}: {target}, accepted and not read back. Reason: Google is down" in out


def test_the_script_refuses_before_any_write(rescue, eng):
    admin, _ = _person(eng, "admin")
    slug = _org(eng)
    whole = "_".join(["cc", "live", "0" * 12, "s" * 20])
    for argv, typed in (
        (("add", "--email", "a@b.co", "--role", "admin"), "a@b.c"),
        (("suspend", "--org", slug), ""),
        (("promote", "--email", admin, "--role", "editor"), admin),
        (("promote", "--email", "nobody@b.co", "--role", "admin"), "nobody@b.co"),
        (("revoke-key", "--org", slug, "--prefix", whole), whole),
    ):
        code, _, err = rescue(*argv, typed=typed)
        assert code == 2 and err.startswith("refused:"), argv
        assert "s" * 20 not in err
    for action in ("operator.add", "operator.update", "org.lifecycle", "key.revoke"):
        assert _rows(eng, action) == []


@pytest.mark.parametrize("shape", [
    "{key}", " {key}", "{key} ", "'{key}'", "Bearer {key}", "{secret}", "{upper}", "{no_cc}",
    " {prefix}", "{prefix}\n"])
def test_the_script_takes_an_exact_prefix_and_repeats_nothing_else(rescue, eng, shape):
    slug = _org(eng)
    prefix, secret = "_".join(["cc", "live", "0a" * 6]), "Ab-_" * 10 + "Cd9"
    key = f"{prefix}_{secret}"
    typed = shape.format(key=key, secret=secret, prefix=prefix, upper=key.upper(), no_cc=key[3:])
    code, out, err = rescue("revoke-key", "--org", slug, "--prefix", typed, typed=typed.strip())
    assert code == 2 and "not a key prefix" in err
    assert secret.lower() not in (out + err).lower() and prefix not in out + err
    assert _rows(eng, "key.revoke") == []


def test_the_script_prints_no_key_that_a_person_typed(rescue, eng):
    """Task 7040. A person copies these lines to the task."""
    key = f"cc_live_{'0a' * 6}_{'Ab-_' * 10}Cd9"
    slug = _org(eng)
    code, out, err = rescue("suspend", "--org", slug, typed=slug, reason=f"Found {key} in chat")
    assert code == 0, err
    assert f"suspend: {slug} went from active to suspended. Reason: Found [key] in chat" in out
    # The Console quotes the customer back in its 404.
    code, said, err = rescue("suspend", "--org", key, typed=key, reason="x")
    assert code == 2 and "no organization '[key]'" in err
    assert "Ab-_Ab-_" not in out + said + err


def test_the_script_needs_the_key_from_the_environment(monkeypatch, capsys):
    from customer_console import operator_rescue

    argv = ["suspend", "--org", "acme", "--reason", "x"]
    err = io.StringIO()
    monkeypatch.delenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", raising=False)
    assert operator_rescue.main(argv, ask=lambda _q: "acme", err=err) == 2
    assert "is not set" in err.getvalue()

    # The key goes to this box or over TLS, and nowhere in clear.
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "http://console.example")
    err = io.StringIO()
    assert operator_rescue.main(argv, ask=lambda _q: "acme", err=err) == 2
    assert "must be https" in err.getvalue() and SHARED not in err.getvalue()

    # And there is no argument for it.
    with pytest.raises(SystemExit):
        operator_rescue.main([*argv, "--token", "x"])
    capsys.readouterr()


# ── The words of a fault in the log ────────────────────────────────────────


class _Diag:
    def __init__(self, table=None, constraint=None, message=None):
        self.table_name, self.constraint_name, self.message_primary = table, constraint, message


def _fault(name: str, state: str | None = None, text: str = "", **diag):
    orig = type(name, (Exception,), {"sqlstate": state, "diag": _Diag(**diag)})(text)
    return type("DBAPIError", (Exception,), {"orig": orig})("SQL and a@staff.example")


@pytest.mark.parametrize(("fault", "words"), [
    (_fault("UndefinedTable", "42P01", message='relation "control_audit" does not exist'),
     "UndefinedTable sqlstate=42P01 table=control_audit"),
    (_fault("InsufficientPrivilege", "42501", message="permission denied for table control_audit"),
     "InsufficientPrivilege sqlstate=42501 table=control_audit"),
    (_fault("UniqueViolation", "23505", table="operator", constraint="operator_email_key",
            message='duplicate key: Key (email)=(a@staff.example) already exists'),
     "UniqueViolation sqlstate=23505 table=operator constraint=operator_email_key"),
    # A text of another shape gives no name, also when it holds an address.
    (_fault("UndefinedTable", "42P01", message='relation "a@staff.example" does not exist'),
     "UndefinedTable sqlstate=42P01"),
    (_fault("InvalidText", "22P02", message='bad value: relation "word" does not exist'),
     "InvalidText sqlstate=22P02"),
    (_fault("OperationalError", text='connection to "10.0.0.1" failed: Connection refused'),
     "OperationalError connection=refused"),
    (_fault("OperationalError", text='password authentication failed for user "cc"'),
     "OperationalError connection=auth"),
    (_fault("ConnectionTimeout", text="connection timeout expired"),
     "ConnectionTimeout connection=timeout"),
    (_fault("OperationalError", text="another text"), "OperationalError"),
    (ValueError("a@staff.example refused"), "ValueError"),
])
def test_the_words_of_a_fault_hold_names_and_no_value(fault, words) -> None:
    assert operator_breakglass.fault_words(fault) == words


def test_the_words_of_a_true_connection_fault() -> None:
    """The texts of the driver, and not of this test. No server is on port 1."""
    from sqlalchemy.engine import make_url

    closed = make_url(_URL).set(host="127.0.0.1", port=1)
    wrong = make_url(_URL).set(password="not-the-password", username="nobody_here")
    for url, word in ((closed, "refused"), (wrong, "auth")):
        engine = create_engine(url)
        with pytest.raises(Exception) as hit:
            engine.connect()
        assert operator_breakglass.fault_words(hit.value) == f"OperationalError connection={word}"


def test_a_failed_record_names_the_table_and_no_person(client, eng, caplog) -> None:
    """Not dark: the records of the shared key use this line too."""
    with eng.begin() as conn:
        conn.execute(text("ALTER TABLE control_audit RENAME TO control_audit_away"))
    try:
        assert client.get("/operators", headers=KEY).status_code == 200
    finally:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE control_audit_away RENAME TO control_audit"))
    [line] = [r.getMessage() for r in caplog.records if "record_failed" in r.getMessage()]
    assert line == ("operator.record_failed operator.breakglass UndefinedTable sqlstate=42P01 "
                    "table=control_audit")
    assert "@" not in caplog.text and "INSERT" not in caplog.text


# ── The R8 gate cannot silently disarm ─────────────────────────────────────


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_operator_breakglass.py" in r8_lists.must_run()
    assert (_ROOT / "docs" / "operator_break_glass.md").is_file()
