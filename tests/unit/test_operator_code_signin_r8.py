"""CODE: the sign-in of staff with a code by mail (OPC-PK-1b, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §9, §10 and §14.1. Each
test that the spec names has its name here.

⚠️ **R8.** The limits are counts under a lock, and the rule "the same statements
for each address" is about what the database gets. A fake proves neither.

No case sends a mail. ``mail`` takes the place of the sender. Two cases need a
true server, because ``TestClient`` waits for the background task. They start one
on 127.0.0.1.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_operator_code_signin_r8.py -v -rs
"""
from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("fastapi")
from customer_console import (
    operator_breakglass,
    operator_code,
    operator_passkey_config,
    operator_roles,
    operator_sessions,
    store,
)
from customer_console.audit import SECRET_FIELDS, write_audit
from customer_console.keys import ENV_SETUP, mint_key, names_another_scheme
from customer_console.operator_mail import MailSendFailed
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder, ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

SHARED = "test-operator-token"
KEY = {"Authorization": f"Bearer {SHARED}"}
FIRST = "first@staff.example"
FLOW = "flow-of-this-browser"
CODE = "/operators/signin/code"
VERIFY = "/operators/signin/code/verify"
NOT_ACCEPTED = (401, {"detail": "not accepted"})
NOT_VALID = (422, {"detail": "the request is not valid"})
BROKEN = (503, {"detail": "the sign-in does not work now"})

ON = {
    "OPERATOR_PASSKEY_SIGNIN": "on",
    "OPERATOR_ADMISSION_MODE": "registry",
    "OPERATOR_CONSOLE_ORIGIN": "https://operator.example.test",
    "OPERATOR_SIGNIN_BRAND_NAME": "Example",
    "OPERATOR_CODE_SECRET": "s" * 40,
    "OPERATOR_MAIL_TRANSPORT": "smtp",
    "OPERATOR_MAIL_FROM": "login@example.test",
    "OPERATOR_MAIL_SMTP_HOST": "localhost",
    "OPERATOR_MAIL_SMTP_PORT": "2525",
    "OPERATOR_BOOTSTRAP_EMAIL": FIRST,
}


# ── The database, the box and the mail ──────────────────────────────────────


@pytest.fixture(scope="module", autouse=True)
def _scratch_db():
    """A database of its own: the first admin needs an EMPTY staff list."""
    from customer_console.db import get_engine

    name = f"cc_code_{uuid.uuid4().hex[:12]}"
    admin = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = _URL.rsplit("/", 1)[0] + "/" + name
    engine = create_engine(scratch, future=True)
    with engine.begin() as conn:
        apply_ladder(conn)
    engine.dispose()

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
        for table in ("control_audit", "operator_signin_code", "operator_setup_ticket",
                      "operator_webauthn_challenge", "operator_session", "operator_passkey",
                      "operator_elevation"):
            conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("UPDATE operator SET added_by = NULL"))
        conn.execute(text("DELETE FROM operator"))
    yield e
    e.dispose()


def _turn(monkeypatch, word: str) -> None:
    monkeypatch.setenv("OPERATOR_PASSKEY_SIGNIN", word)


@pytest.fixture
def client(monkeypatch, _scratch_db):
    """The Console of a box with the setting ON."""
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.delenv("OPERATOR_ALLOW_EMAIL_OTP", raising=False)
    for name, value in ON.items():
        monkeypatch.setenv(name, value)
    from customer_console.main import app

    return TestClient(app, client=("127.0.0.1", 40000))


class _Mail(list):
    """Each mail that the Console sent: ``to``, ``subject`` and ``text``."""

    def code(self, to: str) -> str:
        """The code of the newest mail to *to*."""
        body = next(m.text for m in reversed(self) if m.to == to)
        [code] = re.findall(r"(?<!\d)\d{6}(?!\d)", body)
        return code


@pytest.fixture(autouse=True)
def mail(monkeypatch):
    box = _Mail()

    def send(config, *, to, subject, text):
        box.append(SimpleNamespace(config=config, to=to, subject=subject, text=text))

    monkeypatch.setattr(operator_passkey_config, "send_text_mail", send)
    return box


# ── The short words of the cases ────────────────────────────────────────────


def _add(eng, *, role: str = "viewer", status: str = "active", domain: str = "staff.example"):
    """A staff row through the store, as an admin makes one. Its window is open."""
    email = f"p-{uuid.uuid4().hex[:10]}@{domain}"
    with eng.begin() as conn:
        operator_id = store.operator_insert(conn, email=email, role=role)
        conn.execute(text("UPDATE operator SET status = :s WHERE id = CAST(:i AS UUID)"),
                     {"s": status, "i": operator_id})
    return SimpleNamespace(id=operator_id, email=email)


def _admin(eng):
    """An admin with a session, and the header of that session."""
    person = _add(eng, role="admin")
    issued = operator_sessions.issue(now=datetime.now(UTC))
    with eng.begin() as conn:
        store.operator_session_insert(
            conn, operator_id=person.id, prefix=issued.prefix, key_hash=issued.key_hash,
            expires_at=datetime.now(UTC) + timedelta(hours=1), auth_method="passkey")
    person.header = {"Authorization": f"Bearer {issued.token}"}
    return person


def _give_passkey(eng, person) -> str:
    """A live passkey of *person*, with no device behind it."""
    with eng.begin() as conn:
        made = store.operator_passkey_insert(
            conn, operator_id=person.id, credential_id=uuid.uuid4().bytes, public_key=b"k",
            sign_count=0, transports=[], aaguid=str(uuid.UUID(int=0)), backup_eligible=False,
            backup_state=False, label="a device")
    return str(made["id"])


def _stranger() -> str:
    return f"nobody-{uuid.uuid4().hex[:10]}@elsewhere.example"


def _ask(client, email: str, *, flow: str = FLOW, **kw):
    return client.post(CODE, json={"email": email, "flow": flow}, **kw)


def _try(client, email: str, code: str, *, flow: str | None = FLOW, **kw):
    return client.post(VERIFY, json={"email": email, "code": code, "flow": flow}, **kw)


def _said(response) -> tuple[int, dict]:
    return response.status_code, response.json()


def _raw(client, path: str, raw: str):
    """A body as it is. With no content type, FastAPI refuses EACH body."""
    return client.post(path, content=raw, headers={"Content-Type": "application/json"})


def _wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def _age(eng, **ago) -> None:
    """Move each code row and each window back in time. It stands in for a wait."""
    with eng.begin() as conn:
        conn.execute(text(
            "UPDATE operator_signin_code SET created_at = created_at - CAST(:a AS INTERVAL), "
            "expires_at = expires_at - CAST(:a AS INTERVAL), "
            "last_try_at = last_try_at - CAST(:a AS INTERVAL)"), {"a": timedelta(**ago)})
        conn.execute(text(
            "UPDATE operator SET setup_opened_at = setup_opened_at - CAST(:a AS INTERVAL), "
            "setup_open_until = setup_open_until - CAST(:a AS INTERVAL)"), {"a": timedelta(**ago)})


def _twenty_wrong_tries(client, eng, email: str, code: str = "") -> list[int]:
    """20 wrong tries on one send, in 4 groups with 11 minutes between them."""
    answers = []
    for group in range(4):
        if group:
            _age(eng, minutes=11)
        operator_code.reset()  # not the limit of the client address
        answers += [_try(client, email, code or "no-code").status_code for _ in range(5)]
    operator_code.reset()
    return answers


def _row(eng, email: str) -> dict | None:
    with eng.begin() as conn:
        row = conn.execute(text(
            "SELECT id, role, status, setup_opened_at, setup_open_until, "
            "setup_open_until - setup_opened_at AS length FROM operator WHERE email = :e"),
            {"e": email}).mappings().first()
    return dict(row) if row else None


def _codes(eng) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT * FROM operator_signin_code ORDER BY created_at, id")).mappings()]


def _tickets(eng) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT * FROM operator_setup_ticket ORDER BY created_at, id")).mappings()]


def _records(eng, action: str | None = None) -> list[dict]:
    with eng.begin() as conn:
        return [dict(r) for r in conn.execute(text(
            "SELECT action, actor, actor_kind, target_kind, target_id, detail "
            "FROM control_audit WHERE (CAST(:a AS TEXT) IS NULL OR action = :a) "
            "ORDER BY created_at, id"), {"a": action}).mappings()]


def _one(eng, sql: str, **params):
    with eng.begin() as conn:
        return conn.execute(text(sql), params).scalar()


def _all_kinds(eng) -> dict[str, str]:
    """One address of each kind that a person can be."""
    closed, has_passkey, both = _add(eng), _add(eng), _add(eng)
    with eng.begin() as conn:
        store.operator_window_close(conn, closed.id)
        store.operator_window_close(conn, has_passkey.id)
    _give_passkey(eng, has_passkey), _give_passkey(eng, both)
    return {
        "staff": _add(eng).email,
        "closed window": closed.email,
        "a passkey": has_passkey.email,
        "a passkey and an open window": both.email,  # a reactivation makes this one
        "suspended": _add(eng, status="suspended").email,
        "deactivated": _add(eng, status="deactivated").email,
        "stranger": _stranger(),
    }


# ── The first two steps, from end to end ────────────────────────────────────


def test_a_correct_code_gives_a_ticket_and_no_session(client, eng, mail) -> None:
    person = _add(eng)
    assert _said(_ask(client, person.email)) == (202, {"ok": True})
    assert [m.to for m in mail] == [person.email]

    answer = _try(client, person.email, mail.code(person.email))
    assert answer.status_code == 200
    body = answer.json()
    assert set(body) == {"setup_token", "expires_at"}
    assert body["setup_token"].startswith("cc_setup_")
    left = datetime.fromisoformat(body["expires_at"]) - datetime.now(UTC)
    assert timedelta(minutes=9) < left <= timedelta(minutes=10)

    [ticket] = _tickets(eng)
    assert str(ticket["operator_id"]) == person.id and ticket["consumed_at"] is None
    assert body["setup_token"].startswith(ticket["prefix"] + "_")
    assert ticket["key_hash"] not in body["setup_token"]
    assert _one(eng, "SELECT count(*) FROM operator_session") == 0
    assert _records(eng, "operator.signin") == []


def test_the_typed_address_is_one_address_in_each_spelling(client, eng, mail) -> None:
    """The mail goes to the address of the ROW, and never to the typed text."""
    person = _add(eng)
    assert _ask(client, f"  {person.email.upper()} ").status_code == 202
    assert [m.to for m in mail] == [person.email]
    assert _try(client, person.email.title(), mail.code(person.email)).status_code == 200


def test_the_mail_has_the_code_its_life_and_the_brand_and_no_link(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    [sent] = mail
    code = mail.code(person.email)
    assert code not in sent.subject and "Example" in sent.subject
    assert "Example" in sent.text and "10 minutes" in sent.text
    assert "If you did not ask for this, tell an admin." in sent.text
    assert "http" not in sent.text and "www" not in sent.text
    assert sent.config.smtp_port == 2525


def test_an_address_of_any_domain_gets_a_code(client, eng, mail) -> None:
    for domain in ("gmail.example", "other.example", "sub.third.example"):
        person = _add(eng, domain=domain)
        _ask(client, person.email)
        assert mail[-1].to == person.email


@pytest.mark.parametrize("body", [
    {}, {"flow": FLOW}, {"email": "", "flow": FLOW}, {"email": "no-sign", "flow": FLOW},
    {"email": "@b.example", "flow": FLOW}, {"email": "a@", "flow": FLOW},
    {"email": "a\x00@b.example", "flow": FLOW}, {"email": "\ud800@b.example", "flow": FLOW},
    {"email": "a@b.example\nBcc: c@d.example", "flow": FLOW}, {"email": "a" * 330 + "@b", "flow": FLOW},
])
def test_a_body_with_no_address_answers_422(client, eng, body) -> None:
    for path in (CODE, VERIFY):
        assert _said(_raw(client, path, json.dumps(body))) == NOT_VALID, path
    assert _codes(eng) == []


def test_a_body_with_an_address_passes_the_same_door(client, eng) -> None:
    """The other half of the case above: the 422 comes from the address."""
    good = json.dumps({"email": "a@b.example", "flow": FLOW, "code": "no-code"})
    assert _raw(client, CODE, good).status_code == 202
    assert _raw(client, VERIFY, good).status_code == 401


def test_a_422_repeats_no_field(client, eng) -> None:
    """One body, whatever is wrong. A lone surrogate in it answered 500 before,
    because the body of FastAPI repeats the input."""
    who = _add(eng).email
    bad: list[tuple[str, str]] = [
        (path, raw) for path in (CODE, VERIFY)
        for raw in ("[]", '"text"', "5", "null", "{", "", '{"email": 5, "flow": "f"}')]
    for field in ("email", "flow"):
        bad.append((CODE, json.dumps({"email": who, "flow": FLOW, field: "\ud800@b"})))
    whole = {"email": who, "flow": FLOW, "code": "1"}
    bad += [(VERIFY, json.dumps(whole | wrong)) for wrong in (
        {"email": "\ud800@b"}, {"email": ["x"]}, {"flow": ["x"]}, {"code": ["x"]}, {"code": 5})]
    for path, raw in bad:
        operator_code.reset()
        assert _said(_raw(client, path, raw)) == NOT_VALID, (path, raw)
    plain = client.post(CODE, content=json.dumps({"email": who, "flow": FLOW}))
    assert _said(plain) == NOT_VALID, "a body with no content type"
    assert _codes(eng) == []
    # On route 2 a wrong flow id or a wrong code is a refused try, also this one.
    for wrong in ({"flow": "\ud800"}, {"code": "\ud800"}):
        assert _said(_raw(client, VERIFY, json.dumps(whole | wrong))) == NOT_ACCEPTED
    _ask(client, who)
    assert _said(_raw(client, VERIFY, json.dumps(whole | {"code": "\ud800"}))) == NOT_ACCEPTED


def test_route_1_needs_a_flow_id(client, eng, mail) -> None:
    """A code with no flow id works for nobody, so no such mail leaves."""
    person = _add(eng)
    for body in ({"email": person.email}, {"email": person.email, "flow": ""}):
        assert client.post(CODE, json=body).status_code == 422
    assert mail == [] and _codes(eng) == []


@pytest.mark.parametrize("raw", [
    b"[" * 4000, b"5" * 4000 + b"0" * 2000, b'{"email": ' + b"5" * 6000 + b"}",
    b'{"email": "\xff@b.example"}', b"\xff\xfe",
], ids=["deep", "a long number", "a long number in a field", "not utf-8", "a byte order mark"])
def test_a_body_that_no_parser_takes_answers_the_same_422(client, eng, raw) -> None:
    """FastAPI answers 400 for these, with a text of its own."""
    for path in (CODE, VERIFY):
        assert _said(_raw(client, path, raw)) == NOT_VALID, path


@pytest.mark.parametrize("path", [CODE, VERIFY])
def test_a_body_has_a_small_limit(client, eng, path) -> None:
    """A stranger sends it, so the Console reads at most 4 KiB of it. The length
    that the caller says, and the bytes that come, both count."""
    from customer_console.main import SIGNIN_BODY_BYTES

    assert SIGNIN_BODY_BYTES == 4096
    status = 202 if path == CODE else 401
    good = json.dumps({"email": _stranger(), "flow": FLOW, "code": "1"})
    fits = good + " " * (SIGNIN_BODY_BYTES - len(good))
    assert _raw(client, path, fits).status_code == status
    assert _said(_raw(client, path, fits + " ")) == NOT_VALID
    head = {"Content-Type": "application/json"}
    lies = client.post(path, content=good, headers={**head, "Content-Length": "4097"})
    assert _said(lies) == NOT_VALID

    taken = 0

    def flood():
        nonlocal taken
        for _ in range(20_000):
            taken += 1024
            yield b" " * 1024

    with _server() as http:  # a true socket, because `TestClient` joins the parts
        try:
            answer = http.post(path, content=flood(), headers=head)  # no Content-Length
        except httpx.TransportError:
            pass  # the server closed the connection on the flood
        else:
            assert _said(answer) == NOT_VALID
        assert taken < 10_000_000
        parts = http.post(path, content=iter([good[:9].encode(), good[9:].encode()]), headers=head)
        assert parts.status_code == status


def test_the_largest_correct_body_fits_the_limit() -> None:
    from customer_console.main import SIGNIN_BODY_BYTES

    body = {"email": "\u0905" * 314 + "@b.com", "flow": "f" * 200, "code": "123456"}
    assert len(json.dumps(body)) <= SIGNIN_BODY_BYTES


# ── T1, T2 and T3: nobody learns who is staff ───────────────────────────────


def test_a_stranger_and_a_staff_address_get_the_same_answer(client, eng) -> None:
    """The status, the body and the headers, byte for byte, on both routes."""
    people = _all_kinds(eng)
    assert len({(r.status_code, r.content, tuple(r.headers.raw))
                for r in (_ask(client, email) for email in people.values())}) == 1
    operator_code.reset()
    answers = [_try(client, email, "no-code") for email in people.values()]
    assert {(r.status_code, r.content, tuple(r.headers.raw)) for r in answers} == {
        (401, b'{"detail":"not accepted"}', tuple(answers[0].headers.raw))}


@pytest.mark.parametrize("status", ["suspended", "deactivated"])
def test_an_inactive_person_and_a_stranger_get_no_mail(client, eng, mail, status) -> None:
    for email in (_add(eng, status=status).email, _stranger()):
        assert _ask(client, email).status_code == 202
    assert mail == []
    assert len(_codes(eng)) == 2


class _Recorder:
    """Each statement that the Console sends, up to the answer."""

    def __init__(self, monkeypatch) -> None:
        self.said: list[str] = []
        self.answered = True
        for name in ("after_ask", "after_check"):
            real = getattr(operator_code, name)

            def after(*args, _real=real):
                self.answered = True
                return _real(*args)

            monkeypatch.setattr(operator_code, name, after)

    def statement(self, _c, _cur, statement, _p, _ctx, _many) -> None:
        if not self.answered:
            self.said.append(statement)

    def end(self, _conn) -> None:
        if not self.answered:
            self.said.append("COMMIT")

    def of(self, call) -> tuple[str, ...]:
        self.said, self.answered = [], False
        operator_code.reset()
        call()
        assert self.answered, "the answer has no part after it"
        return tuple(self.said)


@pytest.fixture
def recorder(monkeypatch, client):
    from customer_console.db import get_engine

    engine, seen = get_engine(), _Recorder(monkeypatch)
    event.listen(engine, "before_cursor_execute", seen.statement)
    event.listen(engine, "commit", seen.end)
    yield seen
    event.remove(engine, "before_cursor_execute", seen.statement)
    event.remove(engine, "commit", seen.end)


def test_the_two_paths_run_the_same_statements(client, eng, recorder) -> None:
    """Route 1: a send that passes, and the fourth one, for each kind."""
    people = _all_kinds(eng)
    passed = {kind: recorder.of(lambda e=e: _ask(client, e)) for kind, e in people.items()}
    [once] = set(passed.values())
    assert len(once) == 8, once  # the lock, 3 reads, the count, 2 writes, the commit
    assert once[0].startswith("SELECT pg_advisory_xact_lock") and once[-1] == "COMMIT"
    for email in people.values():
        operator_code.reset()
        assert [_ask(client, email).status_code for _ in range(3)] == [202, 202, 429]
    [refused] = {recorder.of(lambda e=e: _ask(client, e)) for e in people.values()}
    assert refused == (*once[:5], "COMMIT")


def test_the_first_admin_gets_the_same_statements(client, eng, recorder, mail) -> None:
    """The bootstrap address on an EMPTY list, beside a stranger."""
    asks = {recorder.of(lambda e=e: _ask(client, e)) for e in (FIRST, _stranger())}
    assert len(asks) == 1 and [m.to for m in mail] == [FIRST]
    other = _stranger()
    _ask(client, other)
    tries = {recorder.of(lambda e=e: _try(client, e, "no-code")) for e in (FIRST, other)}
    assert len(tries) == 1


def test_the_two_check_paths_run_the_same_statements(client, eng, recorder) -> None:
    """Route 2, for each kind: a live code, a dead code, the 6th and the 20th try."""
    people = _all_kinds(eng)

    def each(minutes: int) -> tuple[str, ...]:
        _age(eng, minutes=minutes)
        [said] = {recorder.of(lambda e=e: _try(client, e, "no-code")) for e in people.values()}
        return said

    for email in people.values():
        operator_code.reset()
        _ask(client, email)
    live = each(0)
    dead = each(11)
    assert len(live) == len(dead) == 10 and live != dead
    for email in people.values():
        operator_code.reset()
        for _ in range(4):
            _try(client, email, "no-code")
    sixth = each(0)
    assert sixth != dead and sixth[:6] == dead[:6]
    for group in range(3):
        _age(eng, minutes=11)
        for email in people.values():
            operator_code.reset()
            for _ in range(5 if group < 2 else 3):
                _try(client, email, "no-code")
    # 1 + 5 + 5 + 5 + 3 is 19, so the next one is the twentieth.
    assert each(0) == dead
    assert _row(eng, people["staff"])["setup_open_until"] is None


def test_a_staff_record_is_written_after_the_answer(client, eng, monkeypatch) -> None:
    """The request writes no record of a staff address, for each of its cases."""
    held: list = []
    for name in ("after_ask", "after_check"):
        real = getattr(operator_code, name)
        monkeypatch.setattr(operator_code, name,
                            lambda *a, _real=real: held.append(lambda: _real(*a)))

    def after(answer, status: int) -> list[tuple[str, dict]]:
        assert answer.status_code == status
        before = _records(eng)
        held.pop()()
        assert not held
        return [(r["action"], r["detail"]) for r in _records(eng)[len(before):]]

    person = _add(eng)
    assert after(_ask(client, person.email), 202) == [("operator.code_sent", {})]
    refused = [("operator.signin_refused", {"why": "code"})]
    assert after(_try(client, person.email, "no-code"), 401) == refused
    _ask(client, person.email), _ask(client, person.email)
    held.clear()
    assert after(_ask(client, person.email), 429) == [("operator.code_limited", {"which": "send"})]


@contextlib.contextmanager
def _server():
    """The Console on a true socket. Its answer leaves before the background task."""
    import uvicorn
    from customer_console.main import app

    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=0, lifespan="off", log_level="error", log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 20
        while not server.started:
            assert time.monotonic() < until and thread.is_alive(), "the server did not start"
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as http:
            yield http
    finally:
        server.should_exit = True
        thread.join(20)


def test_a_slow_mail_server_does_not_slow_the_answer(client, eng, monkeypatch) -> None:
    """Each path answers in less than 500 ms, with a sender that waits 2 seconds.

    Three calls for each path, and the fastest one counts. So a busy machine does
    not fail it, and a mail in the path of the answer always does.
    """
    sent: list[str] = []

    def slow(_config, *, to, **_rest):
        time.sleep(2)
        sent.append(to)

    monkeypatch.setattr(operator_passkey_config, "send_text_mail", slow)
    staff = [_add(eng).email for _ in range(3)]
    with _server() as http:
        assert _ask(http, _stranger()).status_code == 202  # the first call opens the pool

        def fastest(emails: list[str]) -> float:
            took = []
            for email in emails:
                at = time.monotonic()
                assert _ask(http, email).status_code == 202
                took.append(time.monotonic() - at)
            return min(took)

        assert fastest(staff) < 0.5
        assert sent == [], "the mail was over before the answer"
        assert fastest([_stranger() for _ in range(3)]) < 0.5
        until = time.monotonic() + 20
        while len(_records(eng, "operator.code_sent")) < 3 and time.monotonic() < until:
            time.sleep(0.05)
    assert sorted(sent) == sorted(staff)
    assert len(_records(eng, "operator.code_sent")) == 3


def test_the_mail_send_holds_no_database_connection(client, eng, _scratch_db, monkeypatch) -> None:
    """A pool of ONE, and a sender that waits. A second call answers before the
    mail ends."""
    small = create_engine(_scratch_db, future=True, pool_size=1, max_overflow=0, pool_timeout=5)
    for module in (operator_code, operator_breakglass):
        monkeypatch.setattr(module, "get_engine", lambda: small)
    started, go_on = threading.Event(), threading.Event()

    def waits(_config, **_mail):
        started.set()
        assert go_on.wait(20)

    monkeypatch.setattr(operator_passkey_config, "send_text_mail", waits)
    person = _add(eng)
    try:
        with _server() as http:
            assert _ask(http, person.email).status_code == 202
            assert started.wait(20)
            assert small.pool.checkedout() == 0
            assert _ask(http, _stranger()).status_code == 202
            assert not go_on.is_set() and _records(eng) == []
            go_on.set()
    finally:
        go_on.set()
        small.dispose()
    assert [r["action"] for r in _records(eng)] == ["operator.code_sent"]


@pytest.mark.parametrize("correct", [True, False])
def test_the_answer_of_route_2_comes_before_its_record(
    client, eng, mail, monkeypatch, correct,
) -> None:
    """On a true socket. The part after the answer waits for this test, so an
    answer that needs it never comes."""
    began, go_on, over = threading.Event(), threading.Event(), threading.Event()
    real = operator_code.after_check

    def waits(*args) -> None:
        began.set()
        assert go_on.wait(10), "the answer waited for its record"
        real(*args)
        over.set()

    monkeypatch.setattr(operator_code, "after_check", waits)
    person = _add(eng)
    _ask(client, person.email)
    before = _records(eng)
    code = mail.code(person.email)
    with _server() as http:
        try:
            answer = _try(http, person.email, code if correct else _wrong(code))
            assert answer.status_code == (200 if correct else 401)
            assert began.wait(10) and not go_on.is_set()
            assert _records(eng) == before
        finally:
            go_on.set()
        assert over.wait(10)
    made = [(r["action"], r["detail"]) for r in _records(eng)[len(before):]]
    assert made == ([] if correct else [("operator.signin_refused", {"why": "code"})])


def test_slow_mails_do_not_stop_another_route(client, eng, monkeypatch, caplog) -> None:
    """More slow mails than the Console has threads. Each ask still answers, and
    so does each other route. A mail that waits too long is dropped, and a
    record says it."""
    monkeypatch.setattr(operator_code, "MAIL_WAIT_S", 0.2, raising=False)
    go_on, lock = threading.Event(), threading.Lock()
    at_one_time, most, sent = 0, 0, []

    def slow(_config, *, to, **_rest):
        nonlocal at_one_time, most
        with lock:
            at_one_time += 1
            most = max(most, at_one_time)
        assert go_on.wait(30)
        with lock:
            at_one_time -= 1
            sent.append(to)

    monkeypatch.setattr(operator_passkey_config, "send_text_mail", slow)
    staff = [_add(eng).email for _ in range(45)]
    try:
        with _server() as http:
            for n, email in enumerate(staff):
                answer = _ask(http, email, headers=_from(f"203.0.113.{n}"), timeout=5)
                assert _said(answer) == (202, {"ok": True})
            at = time.monotonic()
            assert http.get("/operators", headers=KEY, timeout=5).status_code == 200
            assert time.monotonic() - at < 1
            time.sleep(0.3)
            go_on.set()
            until = time.monotonic() + 20
            while len(_records(eng, "operator.code_send_failed")) < 41:
                assert time.monotonic() < until, _records(eng)[-3:]
                time.sleep(0.05)
    finally:
        go_on.set()
    assert most == len(sent) == operator_code.MAIL_SENDS == 4
    dropped = _records(eng, "operator.code_send_failed")
    assert {json.dumps(r["detail"], sort_keys=True) for r in dropped} == {
        '{"transport": "smtp", "why": "busy"}'}
    assert sorted([*sent, *(r["target_id"] for r in dropped)]) == sorted(staff)
    lines = [r.getMessage() for r in caplog.records if "send_failed" in r.getMessage()]
    assert lines == ["operator_mail.send_failed transport=smtp reason=busy"] * 41
    assert not [e for e in staff if e in caplog.text]


# ── The limits of one address: T3, T4, T5, T7 ───────────────────────────────


def test_the_fourth_send_answers_429_for_a_stranger_too(client, eng) -> None:
    answers = []
    for email in _all_kinds(eng).values():
        operator_code.reset()
        assert [_ask(client, email).status_code for _ in range(3)] == [202] * 3
        r = _ask(client, email)
        answers.append((r.status_code, r.content, tuple(r.headers.raw)))
    assert len(set(answers)) == 1 and answers[0][0] == 429
    _age(eng, minutes=61)
    operator_code.reset()
    assert _ask(client, _stranger()).status_code == 202


def test_the_fourth_send_sends_no_mail(client, eng, mail) -> None:
    person = _add(eng)
    codes = []
    for _ in range(3):
        _ask(client, person.email)
        codes.append(mail.code(person.email))
    assert _ask(client, person.email).status_code == 429
    assert len(mail) == 3 and len(_codes(eng)) == 3
    [limited] = _records(eng, "operator.code_limited")
    assert (limited["target_id"], limited["detail"]) == (person.email, {"which": "send"})
    # The refused send leaves the live code of the third one as it is.
    assert _try(client, person.email, codes[2]).status_code == 200
    _age(eng, minutes=61)
    assert _ask(client, person.email).status_code == 202


@pytest.mark.parametrize("which", ["send", "try"])
def test_one_address_makes_one_limit_record_in_a_minute(client, eng, monkeypatch, which) -> None:
    """Else a stranger who knows an address fills the log."""
    at = [500.0]
    monkeypatch.setattr(operator_breakglass, "_now", lambda: at[0])
    person, other = _add(eng), _add(eng)

    def hits(email: str, count: int) -> None:
        for _ in range(count):
            operator_code.reset()
            last = _ask(client, email) if which == "send" else _try(client, email, "no-code")
        assert last.status_code == 429

    def limited() -> list[str]:
        return [r["target_id"] for r in _records(eng, "operator.code_limited")]

    for email in (person.email, other.email):
        _ask(client, email)
        hits(email, 9)
    assert limited() == [person.email, other.email]
    at[0] += 59
    hits(person.email, 1)
    assert len(limited()) == 2
    at[0] += 1
    hits(person.email, 1)
    assert limited() == [person.email, other.email, person.email]


def test_a_new_send_ends_the_older_code(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email, flow="one")
    first = mail.code(person.email)
    _ask(client, person.email, flow="two")
    assert _said(_try(client, person.email, first, flow="one")) == NOT_ACCEPTED
    assert _try(client, person.email, mail.code(person.email), flow="two").status_code == 200


def test_a_code_lives_10_minutes(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    _age(eng, minutes=9)
    code = mail.code(person.email)
    _age(eng, seconds=70)
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED


def test_the_sixth_try_is_refused_with_the_correct_code(client, eng, mail) -> None:
    person, other = _add(eng), _stranger()
    for email in (person.email, other):
        _ask(client, email)
    code = mail.code(person.email)
    for email in (person.email, other):
        assert [_try(client, email, _wrong(code)).status_code for _ in range(5)] == [401] * 5
    sixth = [_try(client, email, code) for email in (person.email, other)]
    assert [r.status_code for r in sixth] == [429, 429]
    assert sixth[0].content == sixth[1].content and sixth[0].headers == sixth[1].headers
    # The code is useless now, also when the 10 minutes of the tries are over.
    with eng.begin() as conn:
        conn.execute(text("UPDATE operator_signin_code SET last_try_at = "
                          "last_try_at - INTERVAL '11 minutes'"))
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED
    assert [r["detail"] for r in _records(eng, "operator.code_limited")] == [{"which": "try"}]


def test_the_fifth_try_with_the_correct_code_is_accepted(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    assert [_try(client, person.email, _wrong(code)).status_code for _ in range(4)] == [401] * 4
    assert _try(client, person.email, code).status_code == 200


def _two_at_once(one, two):
    gate = threading.Barrier(2)

    def run(call):
        gate.wait(10)
        return call()

    with ThreadPoolExecutor(2) as pool:
        return [f.result(30) for f in [pool.submit(run, one), pool.submit(run, two)]]


def test_two_tries_at_the_same_time_count_as_two(client, eng) -> None:
    """The first one holds the lock, and the second one waits for its count.

    ``max_active`` of the lock proves the wait: the second call has no answer
    while the first transaction is open.
    """
    person = _add(eng)
    _ask(client, person.email)
    config = operator_passkey_config.signin_config()
    key = operator_code._address_hash(config, person.email)
    with eng.connect() as holder, ThreadPoolExecutor(2) as pool:
        held = holder.begin()
        store.operator_signin_lock(holder, key)
        calls = [pool.submit(_try, client, person.email, "no-code") for _ in range(2)]
        time.sleep(0.5)
        assert not any(c.done() for c in calls), "a try did not wait for the address lock"
        assert sum(r["tries"] for r in _codes(eng)) == 0
        held.commit()
        assert [c.result(30).status_code for c in calls] == [401, 401]
    assert sum(r["tries"] for r in _codes(eng)) == 2


def test_two_sends_at_the_same_time_count_as_two(client, eng, mail) -> None:
    person = _add(eng)
    for _ in range(2):
        _ask(client, person.email)
    answers = _two_at_once(lambda: _ask(client, person.email), lambda: _ask(client, person.email))
    assert sorted(r.status_code for r in answers) == [202, 429]
    assert len(mail) == 3 and sum(1 for r in _codes(eng) if r["consumed_at"] is None) == 1


def test_a_code_works_one_time(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    answers = _two_at_once(lambda: _try(client, person.email, code),
                           lambda: _try(client, person.email, code))
    assert sorted(r.status_code for r in answers) == [200, 401]
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED
    assert len(_tickets(eng)) == 1


def test_a_try_row_does_not_use_the_limit_of_sends(client, eng) -> None:
    person = _add(eng)
    _ask(client, person.email)
    _age(eng, minutes=11)
    for _ in range(3):
        _try(client, person.email, "no-code")
    assert [r["kind"] for r in _codes(eng)] == ["send", "try", "try", "try"]
    assert [_ask(client, person.email).status_code for _ in range(3)] == [202, 202, 429]


# ── T6, and what a table, a record and a log line hold ──────────────────────


def test_the_table_holds_no_code(client, eng, mail) -> None:
    person, other = _add(eng), _stranger()
    for email in (person.email, other):
        _ask(client, email)
    code = mail.code(person.email)
    token = _try(client, person.email, code).json()["setup_token"]
    rows = str(_codes(eng)) + str(_tickets(eng))
    for secret in (code, token, token.rsplit("_", 1)[1], FLOW, person.email, other):
        # A number of 6 digits can stand in a hash by chance, so look at words.
        assert not re.search(rf"(?<![0-9a-f]){re.escape(secret)}(?![0-9a-f])", rows)
    by_staff = {r["operator_id"] is not None: r for r in _codes(eng)}
    assert by_staff[False]["code_hash"] != by_staff[True]["code_hash"]
    salts = [r["salt"] for r in _codes(eng)]
    assert len(set(salts)) == 2 and all(len(bytes.fromhex(s)) == 16 for s in salts)


def test_the_stored_hash_is_an_hmac_with_the_secret(client, eng, mail, monkeypatch) -> None:
    """A reader of the table cannot try the million codes with no secret."""
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    monkeypatch.setenv("OPERATOR_CODE_SECRET", "t" * 40)
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED
    monkeypatch.setenv("OPERATOR_CODE_SECRET", ON["OPERATOR_CODE_SECRET"])
    assert _try(client, person.email, code).status_code == 200


def test_no_record_and_no_log_line_holds_a_code_or_a_ticket(client, eng, mail, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    person, other = _add(eng), _stranger()
    seen: list[str] = []
    for email in (person.email, other):
        _ask(client, email)
        _try(client, email, "no-code", flow="another")
        _try(client, email, "no-code")
    seen.append(mail.code(person.email))
    seen.append(_try(client, person.email, seen[0]).json()["setup_token"])
    records = _records(eng)
    assert {r["action"] for r in records} == {"operator.code_sent", "operator.signin_refused"}
    for row in records:
        assert (row["actor"], row["actor_kind"]) == ("system", "system")
        assert (row["target_kind"], row["target_id"]) == ("operator", person.email)
        assert not SECRET_FIELDS & set(row["detail"])
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("platform.")]
    said = "\n".join([*ours, json.dumps([r["detail"] for r in records])])
    assert not [s for s in [*seen, other, person.email, FLOW] if s in said]


@contextlib.contextmanager
def _broken(eng, table: str):
    with eng.begin() as conn:
        conn.execute(text(f"ALTER TABLE {table} RENAME TO {table}_away"))
    try:
        yield
    finally:
        with eng.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table}_away RENAME TO {table}"))


@pytest.mark.parametrize("table", ["operator", "operator_signin_code", "operator_passkey"])
def test_a_database_fault_logs_no_address(client, eng, caplog, table) -> None:
    """A line of SQLAlchemy holds each parameter. Ours holds the class only. On a
    true server, because the server writes the line of an error."""
    caplog.set_level(logging.DEBUG)
    kinds = _all_kinds(eng)
    with _broken(eng, table), _server() as http:
        answers = [
            _said(call) for email in kinds.values()
            for call in (_ask(http, email), _try(http, email, "no-code"))]
    assert answers == [BROKEN] * 14
    ours = [r.getMessage() for r in caplog.records if r.name == "platform.operator_signin"]
    assert ours == [f"operator.signin_fault UndefinedTable sqlstate=42P01 table={table}"] * 14
    assert not [e for e in kinds.values() if e in caplog.text]
    assert "parameters" not in caplog.text and "SELECT" not in caplog.text


def test_a_database_fault_after_the_answer_logs_no_address(client, eng, mail, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    person = _add(eng)
    with _broken(eng, "control_audit"), _broken(eng, "operator_setup_ticket"):
        assert _ask(client, person.email).status_code == 202
        assert _try(client, person.email, "no-code").status_code == 401
    assert len(mail) == 1
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("platform.")]
    gone = "UndefinedTable sqlstate=42P01 table="
    assert lines == [f"operator.record_failed operator.code_sent {gone}control_audit",
                     f"operator.signin_sweep_failed {gone}operator_setup_ticket",
                     f"operator.record_failed operator.signin_refused {gone}control_audit"]
    assert person.email not in caplog.text and "parameters" not in caplog.text


def test_a_stranger_writes_no_record_and_one_log_line(client, eng, caplog) -> None:
    caplog.set_level(logging.WARNING)
    other = _stranger()
    here = {"X-Operator-Client-IP": "203.0.113.7"}
    _add(eng)
    _ask(client, other, headers=here)
    _try(client, other, "no-code", headers=here)
    assert _records(eng) == []
    lines = [r.getMessage() for r in caplog.records if "operator." in r.getMessage()]
    # The counted address is in the line: §13.2 step 6 reads it at a flip.
    assert lines == ["operator.signin_refused step=code client=203.0.113.7",
                     "operator.signin_refused step=verify client=203.0.113.7"]


def test_the_word_of_each_refused_try(client, eng) -> None:
    people = _all_kinds(eng)
    del people["stranger"]
    for email in people.values():
        _ask(client, email)
        _try(client, email, "no-code")
    said = {r["target_id"]: r["detail"] for r in _records(eng, "operator.signin_refused")}
    assert {kind: said[email]["why"] for kind, email in people.items()} == {
        "staff": "code", "closed window": "window",
        "a passkey": "state", "a passkey and an open window": "state",
        "suspended": "inactive", "deactivated": "inactive"}


def test_a_failed_send_writes_a_record(client, eng, monkeypatch) -> None:
    """The person gets the same answer, and the code stays: with `timeout` the
    relay perhaps has the mail."""

    def fails(_config, **_mail):
        raise MailSendFailed("smtp", "timeout")

    monkeypatch.setattr(operator_passkey_config, "send_text_mail", fails)
    person = _add(eng)
    assert _said(_ask(client, person.email)) == (202, {"ok": True})
    [row] = _records(eng)
    assert (row["action"], row["target_id"]) == ("operator.code_send_failed", person.email)
    assert row["detail"] == {"transport": "smtp", "why": "timeout"}
    assert _codes(eng)[0]["consumed_at"] is None


def test_audit_refuses_a_code_and_a_ticket(eng) -> None:
    with eng.begin() as conn:
        for detail in ({"code": "1"}, {"ticket": "1"}, {"deep": [{"ticket": "1"}]}):
            with pytest.raises(ValueError, match="never holds the field"):
                write_audit(conn, None, "x", detail, actor=operator_breakglass.SYSTEM_ACTOR)
    assert _records(eng) == []


# ── T9, T36 and T37: the set-up window ──────────────────────────────────────


def test_a_code_after_the_window_is_refused(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    with eng.begin() as conn:
        conn.execute(text("UPDATE operator SET setup_open_until = clock_timestamp()"))
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED
    operator_code.reset()
    _ask(client, person.email)
    assert len(mail) == 1, "a mail left after the window"


def test_a_row_of_before_the_migration_is_closed(client, eng, mail) -> None:
    """The INSERT of the release before names no new column (R6)."""
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO operator (email, role, added_by) "
                          "VALUES ('old@staff.example', 'admin', NULL)"))
    _ask(client, "old@staff.example")
    assert mail == [] and _row(eng, "old@staff.example")["setup_opened_at"] is None


@pytest.mark.parametrize("word", ["on", "off"])
def test_a_new_row_opens_the_window(client, eng, monkeypatch, word) -> None:
    admin = _admin(eng)
    _turn(monkeypatch, word)
    assert client.post("/operators", headers=admin.header,
                       json={"email": "new@staff.example"}).status_code == 200
    row = _row(eng, "new@staff.example")
    assert row["length"] == timedelta(hours=operator_code.SETUP_WINDOW_HOURS) == timedelta(hours=72)


def test_a_repeat_add_opens_no_window(client, eng) -> None:
    admin, person = _admin(eng), _add(eng)
    with eng.begin() as conn:
        store.operator_window_close(conn, person.id)
    before = _row(eng, person.email)
    assert client.post("/operators", headers=admin.header,
                       json={"email": person.email}).status_code == 200
    assert _row(eng, person.email) == before and before["setup_open_until"] is None


@pytest.mark.parametrize("patch", [{"status": "active"}, {"role": "editor"},
                                   {"role": "editor", "status": "active"}])
def test_a_patch_with_no_status_change_opens_no_window(client, eng, mail, patch) -> None:
    admin, person = _admin(eng), _add(eng)
    _ask(client, person.email)
    opened = _row(eng, person.email)["setup_opened_at"]
    assert client.patch(f"/operators/{person.id}", headers=admin.header,
                        json=patch).status_code == 200
    assert _row(eng, person.email)["setup_opened_at"] == opened
    # It ends nothing either: the open code still works.
    assert _try(client, person.email, mail.code(person.email)).status_code == 200


@pytest.mark.parametrize("status", ["suspended", "deactivated"])
@pytest.mark.parametrize("word", ["on", "off"])
def test_a_suspended_person_loses_each_way_in(client, eng, mail, monkeypatch, status, word) -> None:
    """The window, the codes, the tickets and the sessions, in one act."""
    admin, person = _admin(eng), _admin(eng)
    _ask(client, person.email)
    assert _try(client, person.email, mail.code(person.email)).status_code == 200
    _ask(client, person.email)
    code = mail.code(person.email)
    _turn(monkeypatch, word)
    r = client.patch(f"/operators/{person.id}", headers=admin.header, json={"status": status})
    assert r.json() == {"id": person.id, "sessions_revoked": 1}
    _turn(monkeypatch, "on")
    assert _row(eng, person.email)["setup_open_until"] is None
    assert all(row["consumed_at"] for row in [*_codes(eng), *_tickets(eng)])
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED


def test_a_reactivation_opens_the_window(client, eng, mail) -> None:
    admin, person = _admin(eng), _add(eng)
    _ask(client, person.email)
    old = mail.code(person.email)
    for status in ("deactivated", "suspended"):
        client.patch(f"/operators/{person.id}", headers=admin.header, json={"status": status})
        assert _row(eng, person.email)["setup_open_until"] is None
    client.patch(f"/operators/{person.id}", headers=admin.header, json={"status": "active"})
    assert _row(eng, person.email)["length"] == timedelta(hours=72)
    assert _said(_try(client, person.email, old)) == NOT_ACCEPTED
    _ask(client, person.email)
    assert _try(client, person.email, mail.code(person.email)).status_code == 200


@pytest.mark.parametrize("secret", ["there", "gone", "back"])
def test_a_code_from_before_the_row_does_not_come_back(
    client, eng, mail, monkeypatch, secret,
) -> None:
    """The code of the bootstrap address from an EMPTY list has no person id. The
    row then comes by "off, add, on". A deactivation ends that code by its
    address. With no code secret on the box it cannot, and the window still does:
    a code opens only the window that it was sent in."""
    _ask(client, FIRST)
    code = mail.code(FIRST)
    assert _codes(eng)[0]["operator_id"] is None
    _turn(monkeypatch, "off")
    admin = _admin(eng)
    assert client.post("/operators", headers=admin.header,
                       json={"email": f" {FIRST.upper()} "}).status_code == 200
    url = f"/operators/{_row(eng, FIRST)['id']}"
    if secret != "there":
        monkeypatch.delenv("OPERATOR_CODE_SECRET")
    assert client.patch(url, headers=admin.header, json={"status": "suspended"}).status_code == 200
    assert (_codes(eng)[0]["consumed_at"] is None) == (secret != "there")
    if secret == "back":
        monkeypatch.setenv("OPERATOR_CODE_SECRET", ON["OPERATOR_CODE_SECRET"])
    assert client.patch(url, headers=admin.header, json={"status": "active"}).status_code == 200
    # The reactivation ends the codes of the address too, when it can.
    assert (_codes(eng)[0]["consumed_at"] is None) == (secret == "gone")
    monkeypatch.setenv("OPERATOR_CODE_SECRET", ON["OPERATOR_CODE_SECRET"])
    _turn(monkeypatch, "on")
    assert _row(eng, FIRST)["length"] == timedelta(hours=72)
    assert _said(_try(client, FIRST, code)) == NOT_ACCEPTED
    assert _tickets(eng) == []
    _ask(client, FIRST)
    assert _try(client, FIRST, mail.code(FIRST)).status_code == 200


def test_the_staff_row_has_one_form_of_lock(client, eng) -> None:
    """``FOR NO KEY UPDATE`` in the sign-in, as in the PATCH. It stops a writer of
    the row, and it does not stop a child row, such as a session."""
    person = _add(eng)
    with eng.connect() as holder, eng.connect() as other:
        held = holder.begin()
        assert store.operator_lock_by_email(holder, person.email) is not None
        with other.begin():
            other.execute(text("SET LOCAL lock_timeout = '300ms'"))
            store.operator_ticket_insert(
                other, operator_id=person.id, prefix="p", key_hash="h", life_s=1)
        with pytest.raises(Exception, match="LockNotAvailable"), other.begin():
            other.execute(text("SET LOCAL lock_timeout = '300ms'"))
            store.operator_by_id(other, person.id, for_update=True)
        held.rollback()


def test_a_try_that_races_a_deactivation_sees_it(client, eng, mail) -> None:
    """Two connections. The deactivation holds the staff row, and the try waits."""
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    with eng.connect() as conn, ThreadPoolExecutor(1) as pool:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        store.operator_set_status(conn, operator_id=person.id, status="deactivated")
        racing = pool.submit(_try, client, person.email, code)
        time.sleep(0.5)
        assert not racing.done(), "the try did not wait for the staff row"
        store.operator_window_close(conn, person.id)
        store.operator_signin_stop(conn, person.id)
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert _tickets(eng) == []


@pytest.mark.parametrize("opens", ["while it waits", "after it"])
def test_a_try_in_flight_gives_nothing_after_a_reactivation(client, eng, mail, opens) -> None:
    """The correct code comes while a deactivation holds the staff row, so route 2
    commits AFTER it. A reactivation then opens no old code and no ticket."""
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)

    def changes(conn, status: str) -> None:  # the calls of `patch_operator`, in its order
        address = operator_code.address_hash(person.email)
        store.operator_by_id(conn, person.id, for_update=True)
        store.operator_set_status(conn, operator_id=person.id, status=status)
        if status == "active":
            store.operator_window_open(conn, person.id)
        else:
            store.operator_window_close(conn, person.id)
        store.operator_signin_stop(conn, person.id, address_hash=address)

    with eng.connect() as conn, ThreadPoolExecutor(1) as pool:
        act = conn.begin()
        changes(conn, "deactivated")
        racing = pool.submit(_try, client, person.email, code)
        time.sleep(0.5)
        assert not racing.done(), "the try did not wait for the staff row"
        if opens == "while it waits":
            changes(conn, "active")
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
        if opens == "after it":
            with conn.begin():
                changes(conn, "active")
    assert _row(eng, person.email)["length"] == timedelta(hours=72)
    assert _said(_try(client, person.email, code)) == NOT_ACCEPTED
    assert _tickets(eng) == []


def test_a_ticket_of_a_try_that_commits_first_ends_too(client, eng) -> None:
    """The other order. Route 2 has the staff row, and the PATCH waits for it. The
    ticket is new to the PATCH, and a reactivation does not bring it back."""
    admin, person = _admin(eng), _add(eng)
    url = f"/operators/{person.id}"

    def patch(status: str) -> int:
        return client.patch(url, headers=admin.header, json={"status": status}).status_code

    with eng.connect() as conn, ThreadPoolExecutor(1) as pool:
        act = conn.begin()
        store.operator_lock_by_email(conn, person.email)
        waiting = pool.submit(patch, "suspended")
        time.sleep(0.5)
        assert not waiting.done(), "the PATCH did not wait for the staff row"
        store.operator_ticket_insert(
            conn, operator_id=person.id, prefix="cc_setup_x", key_hash="h", life_s=600)
        act.commit()
        assert waiting.result(30) == 200
    assert patch("active") == 200
    [ticket] = _tickets(eng)
    assert ticket["consumed_at"] is not None


def test_a_send_that_races_a_deactivation_leaves_no_live_code(client, eng, mail) -> None:
    person = _add(eng)
    with eng.connect() as conn, ThreadPoolExecutor(1) as pool:
        act = conn.begin()
        store.operator_by_id(conn, person.id, for_update=True)
        store.operator_set_status(conn, operator_id=person.id, status="deactivated")
        racing = pool.submit(_ask, client, person.email)
        time.sleep(0.5)
        assert not racing.done(), "the send did not wait for the staff row"
        store.operator_signin_stop(conn, person.id)
        act.commit()
        assert racing.result(30).status_code == 202
    assert mail == []


def test_the_total_limit_closes_the_window(client, eng, mail) -> None:
    """19 wrong tries leave the window open. The 20th closes it, with 401."""
    person = _add(eng)
    _ask(client, person.email)
    assert _twenty_wrong_tries(client, eng, person.email) == [401] * 20
    row = _row(eng, person.email)
    assert row["setup_open_until"] is None and row["status"] == "active"
    assert _records(eng, "operator.code_limited")[-1]["detail"] == {"which": "total"}
    _age(eng, minutes=61)
    _ask(client, person.email)
    assert len(mail) == 1, "a mail left after the total limit"


def test_19_wrong_tries_leave_the_window_open(client, eng, mail) -> None:
    person = _add(eng)
    _ask(client, person.email)
    for group in range(4):
        _age(eng, minutes=11)
        operator_code.reset()
        for _ in range(5 if group < 3 else 4):
            _try(client, person.email, "no-code")
    assert _row(eng, person.email)["setup_open_until"] is not None
    _age(eng, minutes=61)
    operator_code.reset()
    _ask(client, person.email)
    # The 20th try is the correct code, and a correct code is no wrong try.
    assert _try(client, person.email, mail.code(person.email)).status_code == 200
    assert _row(eng, person.email)["setup_open_until"] is not None


def test_the_total_limit_answers_the_same_for_a_stranger_a_staff_row_and_a_passkey_person(
    client, eng, mail,
) -> None:
    """Each kind of ``_all_kinds``. A person with a passkey is two of them."""
    people = _all_kinds(eng)
    after: dict[str, list] = {}
    for kind, email in people.items():
        operator_code.reset()
        _ask(client, email)
        assert _twenty_wrong_tries(client, eng, email) == [401] * 20, kind
        _age(eng, minutes=11)
        # The next send of a person whose window closed mails nobody.
        answers = [_try(client, email, "no-code") for _ in range(6)]
        after[kind] = [(r.status_code, r.content, tuple(r.headers.raw)) for r in answers]
    [each] = {tuple(a) for a in after.values()}
    # The total limit says 401. The rule of 5 in 10 minutes still says 429.
    assert [status for status, _, _ in each] == [401] * 5 + [429]
    assert each[0][1] == b'{"detail":"not accepted"}'


def test_a_new_row_starts_a_new_count(client, eng, mail) -> None:
    """The wrong tries of a stranger on an address, before the address is staff."""
    _add(eng)
    email = _stranger()
    _ask(client, email)
    assert _twenty_wrong_tries(client, eng, email) == [401] * 20
    _age(eng, minutes=61)
    with eng.begin() as conn:
        store.operator_insert(conn, email=email, role="viewer")
    _ask(client, email)
    assert _try(client, email, mail.code(email)).status_code == 200


# ── T38: the flow id ────────────────────────────────────────────────────────


@pytest.mark.parametrize("flow", ["another-browser", "", None])
def test_a_try_with_another_flow_does_not_spend_the_code(client, eng, mail, flow) -> None:
    person = _add(eng)
    _ask(client, person.email)
    code = mail.code(person.email)
    assert _said(_try(client, person.email, code, flow=flow)) == NOT_ACCEPTED
    [row] = _codes(eng)
    assert row["tries"] == 0 and row["consumed_at"] is None
    assert _try(client, person.email, code).status_code == 200


def test_tries_with_another_flow_do_not_use_the_limit_of_the_address(client, eng, mail) -> None:
    """Neither the 5 nor the 20, for a staff address and for a stranger."""
    person, other = _add(eng), _stranger()
    for email in (person.email, other):
        _ask(client, email)
        for _ in range(25):
            operator_code.reset()
            assert _said(_try(client, email, "no-code", flow="another")) == NOT_ACCEPTED
    assert [(r["kind"], r["tries"]) for r in _codes(eng)] == [("send", 0), ("send", 0)]
    # 25 refusals of a known person make one row in a minute, and not 25.
    assert len(_records(eng, "operator.signin_refused")) == 1
    assert _try(client, person.email, mail.code(person.email)).status_code == 200


# ── T17 and T41: the first admin ────────────────────────────────────────────


def test_only_the_bootstrap_address_starts_an_empty_list(client, eng, mail) -> None:
    other = _stranger()
    for email in (other, FIRST.upper()):
        assert _said(_ask(client, email)) == (202, {"ok": True})
    assert [m.to for m in mail] == [FIRST]
    code = mail.code(FIRST)
    assert _said(_try(client, other, code)) == NOT_ACCEPTED
    assert _one(eng, "SELECT count(*) FROM operator") == 0
    assert _try(client, FIRST, code).status_code == 200
    row = _row(eng, FIRST)
    assert (row["role"], row["status"], row["length"]) == ("admin", "active", timedelta(hours=72))
    [made] = _records(eng, "operator.bootstrap")
    assert (made["actor"], made["actor_kind"], made["target_id"]) == (FIRST, "staff", FIRST)
    assert made["detail"] == {"email": FIRST, "role": "admin"}
    assert [str(t["operator_id"]) for t in _tickets(eng)] == [str(row["id"])]


def test_the_bootstrap_needs_no_staff_directory_and_no_domain(client, eng, mail, monkeypatch) -> None:
    for name in ("OPERATOR_STAFF_DOMAINS", "OPERATOR_GOOGLE_HD", "OPERATOR_ENTRA_TENANT_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPERATOR_SIGNIN_PROVIDER", "nonsense")  # §5.1: not read
    _ask(client, FIRST)
    assert _try(client, FIRST, mail.code(FIRST)).status_code == 200


def test_with_no_bootstrap_address_nobody_starts(client, eng, mail, monkeypatch) -> None:
    monkeypatch.delenv("OPERATOR_BOOTSTRAP_EMAIL")
    assert _ask(client, FIRST).status_code == 202
    assert mail == []


@pytest.mark.parametrize("status", ["active", "suspended", "deactivated"])
def test_the_bootstrap_does_nothing_on_a_list_with_a_row(client, eng, mail, status) -> None:
    _ask(client, FIRST)
    code = mail.code(FIRST)
    _add(eng, status=status)
    assert _said(_try(client, FIRST, code)) == NOT_ACCEPTED
    _ask(client, FIRST)
    assert len(mail) == 1 and _row(eng, FIRST) is None


def test_two_bootstraps_at_the_same_time_make_one_row(client, eng, mail) -> None:
    """Two connections, and no staff-list lock: the address lock is enough,
    because only one address can start the list."""
    _ask(client, FIRST)
    code = mail.code(FIRST)
    config = operator_passkey_config.signin_config()
    with eng.connect() as holder, ThreadPoolExecutor(2) as pool:
        held = holder.begin()
        store.operator_signin_lock(holder, operator_code._address_hash(config, FIRST))
        racing = [pool.submit(_try, client, FIRST, code) for _ in range(2)]
        time.sleep(0.5)
        assert not any(r.done() for r in racing)
        held.commit()
        assert sorted(r.result(30).status_code for r in racing) == [200, 401]
    assert _one(eng, "SELECT count(*) FROM operator") == 1
    assert len(_records(eng, "operator.bootstrap")) == 1 and len(_tickets(eng)) == 1


def _waits_for_a_lock(eng, count: int = 1) -> None:
    """Until *count* calls wait for an advisory lock of this database."""
    until = time.monotonic() + 20
    while True:
        with eng.connect() as seen:
            waits = seen.execute(text(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted AND "
                "database = (SELECT oid FROM pg_database WHERE datname = current_database())"
            )).scalar_one()
        if waits >= count:
            return
        assert time.monotonic() < until, "no call waited for the lock"
        time.sleep(0.02)


def test_a_bootstrap_and_a_staff_write_do_not_both_make_the_first_row(client, eng, mail) -> None:
    """The staff write has the lock of the list, and it adds a person. The
    bootstrap read an empty list before, and it counts again after its wait.

    The write goes through the store: with the setting on, the route answers 409.
    It stands for a write of a process whose setting is still off."""
    _ask(client, FIRST)
    code = mail.code(FIRST)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        racing = pool.submit(_try, client, FIRST, code)
        _waits_for_a_lock(eng)
        store.operator_insert(conn, email="other@staff.example", role="admin")
        act.commit()
        assert _said(racing.result(30)) == NOT_ACCEPTED
    assert _one(eng, "SELECT string_agg(email, ',') FROM operator") == "other@staff.example"
    assert _records(eng, "operator.bootstrap") == [] and _tickets(eng) == []


@pytest.mark.parametrize("by", ["route", "rescue"])
def test_a_bootstrap_and_an_add_at_the_same_time(client, eng, mail, by) -> None:
    """Through both doors. In each order the bootstrap address has the first row:
    an add that comes first gets 409, and one that comes later adds a second."""
    from customer_console import operator_rescue

    _ask(client, FIRST)
    code = mail.code(FIRST)
    keyed = TestClient(client.app, headers=KEY)

    def add() -> int:
        if by == "route":
            return keyed.post("/operators", json={"email": "b@staff.example"}).status_code
        done = operator_rescue.main(
            ["add", "--email", "b@staff.example", "--role", "viewer", "--reason", "race"],
            client=keyed, ask=lambda _q: "b@staff.example", out=io.StringIO(), err=io.StringIO())
        return {0: 200, 2: 409}[done]

    with ThreadPoolExecutor(2) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        racing = pool.submit(_try, client, FIRST, code), pool.submit(add)
        _waits_for_a_lock(eng, 2)
        act.commit()
        signed, added = racing[0].result(30).status_code, racing[1].result(30)
    assert signed == 200 and added in (200, 409)
    first = _one(eng, "SELECT email FROM operator ORDER BY created_at LIMIT 1")
    assert first == FIRST and len(_records(eng, "operator.bootstrap")) == 1
    assert _one(eng, "SELECT count(*) FROM operator") == (2 if added == 200 else 1)


def test_a_sign_in_takes_no_staff_lock_on_a_list_with_a_row(client, eng, mail) -> None:
    """A staff write that hangs does not stop a sign-in."""
    person = _add(eng)
    with ThreadPoolExecutor(1) as pool, eng.connect() as conn:
        act = conn.begin()
        store.lock_staff_list(conn)
        for email in (person.email, FIRST, _stranger()):
            assert pool.submit(_ask, client, email).result(10).status_code == 202
        code = mail.code(person.email)
        assert pool.submit(_try, client, person.email, code).result(10).status_code == 200
        act.rollback()


def test_sign_ins_and_staff_writes_make_no_deadlock(client, eng, mail) -> None:
    """Four sign-ins and two staff writers on the same two people, for 4 seconds.
    Postgres ends a deadlock after 1 second, and the call then answers 503 or
    raises. So each answer here is one that a correct run can give."""
    admin, people = _admin(eng), [_add(eng) for _ in range(2)]
    until = time.monotonic() + 4
    seen: set[tuple[str, int]] = set()

    def signs(n: int) -> int:
        turns = 0
        while time.monotonic() < until:
            person = people[(n + turns) % 2]
            operator_code.reset()
            seen.add(("ask", _ask(client, person.email).status_code))
            code = next((mail.code(m.to) for m in reversed(mail) if m.to == person.email), "none")
            seen.add(("try", _try(client, person.email, code).status_code))
            turns += 1
        return turns

    def writes(n: int) -> int:
        turns = 0
        while time.monotonic() < until:
            status = ("suspended", "active")[turns % 2]
            url = f"/operators/{people[n].id}"
            answer = client.patch(url, headers=admin.header, json={"status": status})
            seen.add(("patch", answer.status_code))
            with eng.begin() as conn:  # so that the limits do not end the race
                conn.execute(text("UPDATE operator_signin_code SET created_at = created_at - "
                                  "INTERVAL '2 hours', last_try_at = NULL WHERE consumed_at "
                                  "IS NOT NULL"))
            turns += 1
        return turns

    with ThreadPoolExecutor(6) as pool:
        runs = [pool.submit(signs, n) for n in range(4)] + [pool.submit(writes, n) for n in range(2)]
        assert min(r.result(60) for r in runs) >= 3
    assert {("ask", 202), ("try", 401), ("patch", 200)} <= seen
    assert seen <= {("ask", 202), ("ask", 429), ("try", 200), ("try", 401), ("try", 429),
                    ("patch", 200)}


@pytest.mark.parametrize("word", ["on", "ON", "maybe"])
def test_the_shared_key_adds_nobody_to_an_empty_list(client, eng, monkeypatch, word) -> None:
    """``POST /operators`` and the ``add`` act of the rescue script. A wrong word
    is not `off`, so it stays shut too."""
    from customer_console import operator_rescue

    _turn(monkeypatch, word)
    r = client.post("/operators", headers=KEY, json={"email": FIRST, "role": "admin"})
    assert r.status_code == 409 and "OPERATOR_BOOTSTRAP_EMAIL" in r.json()["detail"]
    client.headers.update(KEY)
    out, err = io.StringIO(), io.StringIO()
    done = operator_rescue.main(
        ["add", "--email", FIRST, "--role", "admin", "--reason", "locked out"],
        client=client, ask=lambda _q: FIRST, out=out, err=err)
    assert done == 2 and "409" in err.getvalue() and out.getvalue() == ""
    assert _one(eng, "SELECT count(*) FROM operator") == 0


def test_the_shared_key_adds_a_person_to_a_list_with_a_row(client, eng) -> None:
    _add(eng)
    r = client.post("/operators", headers=KEY, json={"email": "b@staff.example"})
    assert r.status_code == 200


def test_the_bootstrap_address_has_a_total_limit_of_tries(client, eng, mail) -> None:
    """Also with the correct code, for 72 hours."""
    _ask(client, FIRST)
    assert _twenty_wrong_tries(client, eng, FIRST) == [401] * 20
    _age(eng, minutes=61)
    _ask(client, FIRST)
    assert _said(_try(client, FIRST, mail.code(FIRST))) == NOT_ACCEPTED
    assert _one(eng, "SELECT count(*) FROM operator") == 0
    _age(eng, hours=73)
    operator_code.reset()
    _ask(client, FIRST)
    assert _try(client, FIRST, mail.code(FIRST)).status_code == 200


def test_an_empty_list_recovers_by_off_add_on(client, eng, mail, monkeypatch) -> None:
    """Way 2 of §13.3, after a stranger held the total limit full."""
    _ask(client, FIRST)
    _twenty_wrong_tries(client, eng, FIRST)
    _turn(monkeypatch, "off")
    assert client.post("/operators", headers=KEY,
                       json={"email": FIRST, "role": "admin"}).status_code == 200
    _turn(monkeypatch, "on")
    _age(eng, minutes=61)
    _ask(client, FIRST)
    assert _try(client, FIRST, mail.code(FIRST)).status_code == 200


# ── T10 and T12: the other doors ────────────────────────────────────────────


def test_a_setup_ticket_opens_no_operator_route(client, eng, mail) -> None:
    """Each row of ``MATRIX``. The ticket is no wrong key of OPC-ID-2 either, or
    the sixth call would answer 429."""
    person = _add(eng, role="admin")
    _ask(client, person.email)
    token = _try(client, person.email, mail.code(person.email)).json()["setup_token"]
    assert names_another_scheme(token) and names_another_scheme("cc_setup_half")
    header = {"Authorization": f"Bearer {token}"}
    assert len(operator_roles.MATRIX) > 60
    for method, path in operator_roles.MATRIX:
        url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
        r = client.request(method, url, headers=header, json={})
        assert r.status_code == 401, f"{method} {path} -> {r.status_code} {r.text}"
    assert _records(eng, operator_breakglass.KEY_LIMITED) == []
    [ticket] = _tickets(eng)
    assert ticket["consumed_at"] is None


def test_a_ticket_is_no_session(client, eng) -> None:
    """The prefix alone does not decide: a session row with a ticket prefix does
    not open the door."""
    person, minted = _add(eng, role="admin"), mint_key(env=ENV_SETUP)
    with eng.begin() as conn:
        store.operator_session_insert(
            conn, operator_id=person.id, prefix=minted.prefix, key_hash=minted.key_hash,
            expires_at=datetime.now(UTC) + timedelta(hours=1))
    header = {"Authorization": f"Bearer {minted.token}"}
    assert client.get("/operators", headers=header).status_code == 401


def test_a_ticket_opens_no_other_door(client, eng, mail, monkeypatch) -> None:
    """The organization key, the Router and the internal door. Each one asks for a
    key first, so 401 comes before 422."""
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    person = _add(eng, role="admin")
    _ask(client, person.email)
    token = _try(client, person.email, mail.code(person.email)).json()["setup_token"]
    for method, path in (("GET", "/me"), ("GET", "/me/billing"),
                         ("POST", "/v1/chat/completions"), ("POST", "/v1/tiers/windows"),
                         ("POST", "/usage/record"), ("POST", "/registry/resolve")):
        r = client.request(method, path, json={}, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401, f"{method} {path} -> {r.status_code} {r.text}"


def test_the_code_is_random_and_the_compare_takes_one_time() -> None:
    """Of the source. A guess of the next code, and a time that shows how much of
    a hash is right, are both invisible to a test of the behaviour."""
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(operator_code))
    modules = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert "secrets" in modules and "random" not in modules
    made = [ast.unparse(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign)
            and ast.unparse(n.targets[0]) == "code"]
    assert len(made) == 1 and "secrets.randbelow(" in made[0]
    compares = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Compare)]
    assert not [c for c in compares if "hash" in c and "opened" not in c]
    good = [ast.unparse(n.value) for n in ast.walk(tree) if isinstance(n, ast.Assign)
            and ast.unparse(n.targets[0]) == "good"]
    assert len(good) == 1 and good[0].startswith("hmac.compare_digest(")


@pytest.mark.parametrize("source", ["supabase", "google"])
def test_the_token_route_admits_nobody_with_the_setting_on(client, eng, monkeypatch, source) -> None:
    """403 ``signin_moved``, with a token that the old route admits."""
    from customer_console import operator_signin

    person = _add(eng, role="admin")
    identity = operator_signin.VerifiedIdentity(
        subject="s", email=person.email, tid=None, method=None)
    monkeypatch.setattr(operator_signin, "verify_signin_token", lambda _t: identity)
    monkeypatch.setenv("OPERATOR_TOKEN_SOURCE", source)
    body = {"access_token": "a-token"}

    _turn(monkeypatch, "off")
    monkeypatch.setenv("OPERATOR_SIGNIN_PROVIDER", "google")
    assert client.post("/operators/session", json=body).status_code == 200
    before = _one(eng, "SELECT count(*) FROM operator_session")
    _turn(monkeypatch, "on")
    assert _said(client.post("/operators/session", json=body)) == (403, {"detail": "signin_moved"})
    assert _one(eng, "SELECT count(*) FROM operator_session") == before


# ── T34 and T42: the client address and the box ─────────────────────────────


@pytest.fixture
def clock(monkeypatch):
    at = [1000.0]
    monkeypatch.setattr(operator_code, "_now", lambda: at[0])
    return at


def _from(address: str) -> dict[str, str]:
    return {"X-Operator-Client-IP": address}


def _known_flow(client, eng) -> str:
    """An address with a send, so that route 2 has something to count."""
    email = _stranger()
    _ask(client, email)
    operator_code.reset()
    return email


def test_one_client_address_meets_its_own_limit(client, eng, clock) -> None:
    """The 11th call of one address stops. Another address goes on."""
    here, there = _from("203.0.113.7"), _from("203.0.113.8")
    answers = [_ask(client, _stranger(), headers=here) for _ in range(12)]
    assert [r.status_code for r in answers] == [202] * 10 + [429] * 2
    assert answers[-1].headers["retry-after"] == "60"
    assert _ask(client, _stranger(), headers=there).status_code == 202
    clock[0] += 60
    assert _ask(client, _stranger(), headers=here).status_code == 202


def test_route_2_has_a_client_limit(client, eng, clock) -> None:
    """20 calls in a minute, also for a try that counts in no limit of the address."""
    here = _from("203.0.113.7")
    codes = [_try(client, _stranger(), "no-code", headers=here).status_code for _ in range(21)]
    assert codes == [401] * 20 + [429]
    assert _ask(client, _stranger(), headers=here).status_code == 202, "one count for each route"


def test_the_box_limit_is_a_backstop(client, eng, clock, monkeypatch) -> None:
    """One address that floods spends its own limit, and never the box limit."""
    assert operator_code.BOX_CALLS == {
        "code": 300, "verify": 600, "options": 1200, "passkey": 1200}
    assert operator_code.CLIENT_CALLS == {
        "code": 10, "verify": 20, "options": 20, "passkey": 20}
    for step, limit in operator_code.BOX_CALLS.items():
        for _ in range(limit * 2):
            operator_code.call_allowed(step, "one flood")
        assert operator_code.call_allowed(step, "a person")
        used = operator_code.CLIENT_CALLS[step] + 1
        passed = sum(operator_code.call_allowed(step, f"address {n}") for n in range(limit * 2))
        assert passed == limit - used
        assert len(operator_code._calls[step]) == limit, "the memory has an end"
    for call in (lambda: _ask(client, _stranger(), headers=_from("203.0.113.9")),
                 lambda: _try(client, _stranger(), "x", headers=_from("203.0.113.9"))):
        assert call().status_code == 429
    clock[0] += 60
    assert _ask(client, _stranger(), headers=_from("203.0.113.9")).status_code == 202


def test_a_call_with_no_client_header_shares_one_group(client, eng, clock) -> None:
    kinds = [{}, _from(""), _from("not-an-address"), _from("fe80::1%a"), _from("1.2.3.4, 5.6.7.8")]
    codes = [_ask(client, _stranger(), headers=kinds[n % len(kinds)]).status_code
             for n in range(11)]
    assert codes == [202] * 10 + [429]
    two = [("X-Operator-Client-IP", "203.0.113.7"), ("X-Operator-Client-IP", "203.0.113.8")]
    assert _ask(client, _stranger(), headers=two).status_code == 429
    assert _ask(client, _stranger(), headers=_from("203.0.113.7")).status_code == 202


def test_the_client_header_counts_only_from_a_loopback_peer(client, eng, clock) -> None:
    """From each other peer the header is the word of a stranger."""
    for peer in ("192.0.2.10", "10.0.0.5", "testclient"):
        operator_code.reset()
        far = TestClient(client.app, client=(peer, 40000))
        codes = [_ask(far, _stranger(), headers=_from(f"203.0.113.{n}")).status_code
                 for n in range(11)]
        assert codes == [202] * 10 + [429], peer
    near = TestClient(client.app, client=("::1", 40000))
    assert _ask(near, _stranger(), headers=_from("203.0.113.7")).status_code == 202


def test_an_ipv6_client_counts_by_its_64(client, eng, clock) -> None:
    codes = [_ask(client, _stranger(), headers=_from(f"2001:db8:1:2::{n:x}")).status_code
             for n in range(1, 12)]
    assert codes == [202] * 10 + [429]
    assert _ask(client, _stranger(), headers=_from("2001:db8:1:3::1")).status_code == 202


# ── The rows, the migration and the routes ──────────────────────────────────


def test_a_request_removes_old_rows(client, eng, clock) -> None:
    """At most one time in 10 minutes, and a locked row stays for the next one."""
    person = _add(eng)

    def rows(age: str) -> None:
        with eng.begin() as conn:
            for days, hours in ((8, 25), (6, 23)):
                conn.execute(text(
                    "INSERT INTO operator_signin_code (kind, address_hash, salt, code_hash, "
                    "flow_hash, expires_at, created_at) VALUES ('send', :a, 's', 'h', 'f', now(), "
                    "now() - make_interval(days => :d))"), {"a": age, "d": days})
                conn.execute(text(
                    "INSERT INTO operator_setup_ticket (operator_id, prefix, key_hash, expires_at, "
                    "created_at) VALUES (CAST(:o AS UUID), :p, 'h', now(), "
                    "now() - make_interval(hours => :h))"),
                    {"o": person.id, "p": f"{age}{hours}", "h": hours})

    def left() -> tuple[int, int]:
        return (_one(eng, "SELECT count(*) FROM operator_signin_code WHERE salt = 's'"),
                len(_tickets(eng)))

    rows("one")
    _ask(client, _stranger())
    assert left() == (1, 1)
    rows("two")
    clock[0] += 599
    _ask(client, _stranger())
    assert left() == (3, 3), "a second removal came inside 10 minutes"
    clock[0] += 1
    with eng.connect() as other:
        held = other.begin()
        other.execute(text("SELECT 1 FROM operator_signin_code FOR UPDATE"))
        _ask(client, _stranger())  # it does not wait for the lock
        held.rollback()
    assert left() == (3, 2)


def test_one_removal_has_a_bound(client, eng, clock, monkeypatch) -> None:
    """The first one after a long time does not delete all of it at one time. The
    bound is more than the box limit can make between two removals."""
    monkeypatch.setattr(operator_code, "_SWEEP_ROWS", 3, raising=False)
    person = _add(eng)
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO operator_signin_code (kind, address_hash, salt, code_hash, flow_hash, "
            "expires_at, created_at) SELECT 'send', 'a', 's', n::text, 'f', now(), "
            "now() - make_interval(days => 10 + n) FROM generate_series(1, 5) n"))
        conn.execute(text(
            "INSERT INTO operator_setup_ticket (operator_id, prefix, key_hash, expires_at, "
            "created_at) SELECT CAST(:o AS UUID), n::text, 'h', now(), "
            "now() - make_interval(days => 10 + n) FROM generate_series(1, 5) n"),
            {"o": person.id})
    _ask(client, _stranger())
    # The oldest go first.
    assert sorted(r["code_hash"] for r in _codes(eng) if r["salt"] == "s") == ["1", "2"]
    assert sorted(r["prefix"] for r in _tickets(eng)) == ["1", "2"]
    clock[0] += 600
    _ask(client, _stranger())
    assert _tickets(eng) == []
    monkeypatch.undo()
    box, minutes = operator_code.BOX_CALLS, operator_code._SWEEP_EVERY_S / 60
    assert (box["code"] + box["verify"]) * minutes <= operator_code._SWEEP_ROWS
    minutes = operator_code._CHALLENGE_SWEEP_EVERY_S / 60
    assert box["options"] * minutes <= operator_code._SWEEP_ROWS


def test_the_bound_holds_in_a_plan_that_repeats_a_subquery(eng) -> None:
    """``id IN (SELECT ... LIMIT n FOR UPDATE SKIP LOCKED)`` can run one time for
    each outer row. The second run skips the rows that went, so more than *n* rows
    go. Here the planner has no other join left, and the oldest row comes first."""
    person = _add(eng)
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO operator_signin_code (kind, address_hash, salt, code_hash, flow_hash, "
            "expires_at, created_at) SELECT 'send', 'a', 's', n::text, 'f', now(), "
            "now() - make_interval(days => 20 - n) FROM generate_series(1, 5) n"))
        conn.execute(text(
            "INSERT INTO operator_setup_ticket (operator_id, prefix, key_hash, expires_at, "
            "created_at) SELECT CAST(:o AS UUID), n::text, 'h', now(), "
            "now() - make_interval(days => 20 - n) FROM generate_series(1, 5) n"),
            {"o": person.id})
    with eng.begin() as conn:
        for way in ("hashjoin", "mergejoin", "material", "hashagg", "sort"):
            conn.execute(text(f"SET LOCAL enable_{way} = off"))
        store.operator_signin_sweep(conn, code_days=7, ticket_hours=24, rows=3)
    assert sorted(r["code_hash"] for r in _codes(eng)) == ["4", "5"]
    assert sorted(r["prefix"] for r in _tickets(eng)) == ["4", "5"]


def test_the_migration_runs_two_times_and_the_old_statements_still_work(_scratch_db, eng) -> None:
    """R6. The statements of the release before name no new column."""
    [path] = [p for p in ladder() if p.endswith("_operator_code_signin.sql")]
    with eng.begin() as conn:
        with open(path, encoding="utf-8") as f:
            sql = f.read()
        for _ in range(2):
            conn.exec_driver_sql(sql)
        made = conn.execute(text(
            "INSERT INTO operator (email, role, added_by) VALUES ('o@x.example', 'viewer', NULL) "
            "ON CONFLICT (email) DO NOTHING RETURNING id")).scalar()
        conn.execute(text("UPDATE operator SET status = 'suspended', updated_at = now()"))
        assert store.operator_by_id(conn, str(made))["status"] == "suspended"
        with pytest.raises(Exception, match="operator_signin_code_kind_check"), conn.begin_nested():
            conn.execute(text(
                "INSERT INTO operator_signin_code (kind, address_hash, salt, code_hash, flow_hash, "
                "expires_at) VALUES ('other', 'a', 's', 'h', 'f', now())"))


def test_the_new_routes_stand_before_the_path_parameter(client) -> None:
    order = [r.path for r in client.app.routes if getattr(r, "path", "").startswith("/operators")]
    assert order.index(CODE) < order.index(VERIFY) < order.index("/operators/{operator_id}")


def test_ci_runs_this_suite() -> None:
    assert "tests/unit/test_operator_code_signin_r8.py" in r8_lists.must_run()
