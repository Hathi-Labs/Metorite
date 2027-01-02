"""MT-1k: a save names the organization that its page was opened for.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11 MT-1k, "The page names
its organization". The unit is ``acb_auth.page_org_check``. Each request here
goes through the REAL ``get_current_user`` and the REAL app gate
``require_authenticated``. Only the two database reads of the identity are
stand-ins.

Mutations. Each one turns the test in brackets red:

* the call in ``require_authenticated`` goes away (the matrix);
* ``check`` reads a GET too, or it drops the page mark (the matrix);
* ``check`` drops ``internal_bearer`` (``test_a_call_with_no_member...``);
* a missing value is refused (the matrix);
* ``_one_id`` drops the length or the count (``test_a_strange_value...``);
* ``log`` refuses, or ``off`` logs (the matrix, ``test_off_changes...``);
* the line keeps the run context (``test_the_line_holds_no_value...``);
* ``_due`` answers 1 at each call (``test_the_line_is_bounded``);
* a header value reaches ``bind_tenant`` (``test_a_header_by_hand...``);
* ``check`` drops its ``try`` (``test_a_fault_of_the_check...``);
* ``_names_another`` drops the ``try`` of the line
  (``test_a_fault_of_the_line...``);
* ``_note_fault`` drops a ``try``, or it logs ``str(exc)`` (both fault tests);
* a bad id of the session ends the whole comparison (the two
  ``test_a_bad_...`` tests).
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import socket
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("fastapi")

import structlog
from acb_auth import deps, page_org_check, require_authenticated
from acb_auth.agent_oauth import claim_scope_mode, org_mode
from acb_auth.permissions import build_access
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import current_tenant
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

INTERNAL = "page-org-internal-token"
EMAIL = "member@page-org.test"
ORG = "11111111-1111-4111-8111-111111111111"
MEMBER = "22222222-2222-4222-8222-222222222222"
OTHER_ORG = "33333333-3333-4333-8333-333333333333"
OTHER_MEMBER = "44444444-4444-4444-8444-444444444444"
PATH_ID = "55555555-5555-4555-8555-555555555555"
MARK, ORG_H, MEMBER_H = (
    page_org_check.MARK_HEADER, page_org_check.ORG_HEADER, page_org_check.MEMBER_HEADER)
SENTENCE = (
    "Your account changed since you opened this page, so nothing was saved. "
    "Copy your text, then load the page again."
)
WRITES = ("POST", "PUT", "PATCH", "DELETE")

#: Each strange value counts as missing.
STRANGE: dict[str, list[bytes]] = {
    "empty": [b""],
    "spaces": [b" " * 36],
    "a space at the end": [ORG.encode() + b" "],
    "a comma": [ORG[:35].encode() + b","],
    "two values in one": [f"{ORG}, {ORG}".encode()],
    "two values": [ORG.encode(), ORG.encode()],
    "not a UUID": [b"acme"],
    "a UUID with no dashes": [ORG.replace("-", "").encode()],
    "other bytes": [b"\xc3\xa9\xff" * 12],
    "control characters": [ORG[:34].encode() + b"\x00\x07"],
    "a very long value": [b"1" * 200_000],
}


@pytest.fixture
def ran() -> list[str]:
    """The route bodies that ran."""
    return []


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, ran: list[str]) -> TestClient:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", "page-org.test")
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.delenv("IDENTITY_CUTOVER", raising=False)

    async def access(email: str, legacy_role: Any = None, record_request: bool = False) -> Any:
        return build_access(["feature:chat"])

    async def identity(email: str) -> tuple[str, str]:
        return MEMBER, ORG

    monkeypatch.setattr(deps, "resolve_access", access)
    monkeypatch.setattr(deps, "resolve_identity", identity)
    monkeypatch.setattr(page_org_check, "_logged", {})

    app = FastAPI(dependencies=[require_authenticated(public=frozenset({"/open"}))])

    async def thing(user: UserContext = Depends(deps.get_current_user)) -> dict[str, Any]:
        ran.append("ran")
        return {"email": user.email, "member": user.user_id, "org": user.organization_id,
                "tenant": current_tenant(), "role": str(user.role)}

    app.add_api_route("/things/{thing_id}", thing, methods=["GET", *WRITES])
    app.add_api_route("/open", thing, methods=["POST"])
    app.add_api_route("/chat", thing, methods=["POST"],
                      dependencies=[deps.require_feature_router("chat")])
    return TestClient(app, raise_server_exceptions=False)


def _mode(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "page_org_check_modes", value, raising=False)


def _lines(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The lines of the check, each with the log context of its request."""
    lines: list[dict[str, Any]] = []

    def say(event: str, **kw: Any) -> None:
        lines.append({**structlog.contextvars.get_contextvars(), "event": event, **kw})

    monkeypatch.setattr(page_org_check, "_log", SimpleNamespace(info=say, warning=say))
    return lines


def _headers(org: Any = None, member: Any = None, *, mark: Any = "1", bearer: bool = True,
             email: str | None = EMAIL, extra: tuple[tuple[str, str], ...] = (),
             ) -> list[tuple[bytes, bytes]]:
    """The headers of one call. A list gives one header line for each value."""
    out: list[tuple[bytes, bytes]] = [(k.encode(), v.encode()) for k, v in extra]
    if bearer:
        out.append((b"Authorization", f"Bearer {INTERNAL}".encode()))
    if email:
        out.append((b"X-User-Email", email.encode()))
    for name, value in ((MARK, mark), (ORG_H, org), (MEMBER_H, member)):
        for one in value if isinstance(value, list) else [] if value is None else [value]:
            out.append((name.encode(), one if isinstance(one, bytes) else one.encode()))
    return out


def _call(client: TestClient, headers: list[tuple[bytes, bytes]], method: str = "POST",
          path: str = f"/things/{PATH_ID}") -> Any:
    return client.request(method, path, headers=headers)


def _is_refusal(answer: Any) -> bool:
    if answer.status_code != 409:
        return False
    assert answer.json() == {"detail": {"code": "other_organization", "message": SENTENCE}}
    return True


# ── The matrix ──────────────────────────────────────────────────────────────

_ORGS = {"same": ORG, "same in capitals": ORG.upper(), "other": OTHER_ORG,
         "missing": None, "not a UUID": "acme", "two": [ORG, ORG]}
_MEMBERS = {"same": MEMBER, "other": OTHER_MEMBER, "missing": None}


@pytest.mark.parametrize("mode", ["off", "log", "refuse"])
@pytest.mark.parametrize("member", _MEMBERS)
@pytest.mark.parametrize("org", _ORGS)
def test_the_matrix(client, ran, monkeypatch, mode, org, member) -> None:
    """Each mode, each value, with and with no mark, for a read and a write."""
    _mode(monkeypatch, f"*={mode}")
    lines = _lines(monkeypatch)
    different = [n for n, v in (("organization", org), ("member", member)) if v == "other"]
    missing = [n for n, v in (("organization", org), ("member", member))
               if v in ("missing", "not a UUID", "two")]
    for mark, method in itertools.product(("1", None, "0", ["1", "1"]), ("GET", *WRITES)):
        lines.clear()
        ran.clear()
        page_org_check._logged.clear()
        answer = _call(client, _headers(_ORGS[org], _MEMBERS[member], mark=mark), method)
        looks = mark == "1" and method != "GET"
        refused = looks and mode == "refuse" and bool(different)
        assert _is_refusal(answer) is refused, (mark, method, answer.text)
        if not refused:
            assert answer.status_code == 200, answer.text
        assert ran == ([] if refused else ["ran"])
        expected = [] if not looks or mode == "off" or not (different or missing) else [
            ("different", different) if different else ("missing", missing)]
        assert [(x["outcome"], x["parts"]) for x in lines] == expected, (mark, method)


@pytest.mark.parametrize("header", ["organization", "member"])
@pytest.mark.parametrize("strange", STRANGE)
def test_a_strange_value_counts_as_missing(client, ran, monkeypatch, strange, header) -> None:
    """No error, no refusal, and the value is not in the line."""
    _mode(monkeypatch, "*=refuse")
    lines = _lines(monkeypatch)
    sent = {"org": ORG, "member": MEMBER, **{
        "org" if header == "organization" else "member": STRANGE[strange]}}
    answer = _call(client, _headers(**sent))
    assert answer.status_code == 200, answer.text
    assert ran == ["ran"]
    assert [(x["outcome"], x["parts"]) for x in lines] == [("missing", [header])]
    assert len(repr(lines)) < 400


def test_a_session_with_no_member_id_counts_as_missing(client, monkeypatch) -> None:
    async def identity(email: str) -> tuple[None, str]:
        return None, ORG

    monkeypatch.setattr(deps, "resolve_identity", identity)
    _mode(monkeypatch, "*=refuse")
    lines = _lines(monkeypatch)
    assert _call(client, _headers(ORG, MEMBER)).status_code == 200
    assert [(x["outcome"], x["parts"]) for x in lines] == [("missing", ["member"])]


# ── Off ─────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("value", ["", f"{ORG}=off", f"{OTHER_ORG}=refuse", "*=warn", "nonsense"])
def test_off_changes_no_answer_and_no_log(client, monkeypatch, value) -> None:
    """With the switch off, the answer and the log are the same with and with
    no headers: the status, the headers, the bytes and each log line."""
    _mode(monkeypatch, value)

    def seen(headers: list[tuple[bytes, bytes]]) -> tuple[Any, ...]:
        with structlog.testing.capture_logs() as logs:
            answer = _call(client, headers)
        return answer.status_code, sorted(answer.headers.items()), answer.content, logs

    plain = seen(_headers(mark=None))
    assert plain[0] == 200
    for org, member in ((None, None), (ORG, MEMBER), (OTHER_ORG, OTHER_MEMBER),
                        (STRANGE["other bytes"], STRANGE["a very long value"])):
        assert seen(_headers(org, member)) == plain


# ── A header chooses nothing ────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["off", "log", "refuse"])
@pytest.mark.parametrize("bearer", [True, False])
@pytest.mark.parametrize("email", [EMAIL, None])
def test_a_header_by_hand_changes_no_identity_and_no_tenant(
    client, monkeypatch, mode, bearer, email,
) -> None:
    """The mark, the organization and the member, alone and together. The
    answer names the caller, the organization and the bound tenant, and it is
    the answer of a call with none of them, or the refusal."""
    _mode(monkeypatch, f"*={mode}")
    plain = _call(client, _headers(mark=None, bearer=bearer, email=email))
    if bearer and email:
        body = plain.json()
        assert (body["org"], body["tenant"], body["member"]) == (ORG, ORG, MEMBER)
    for mark, org, member in itertools.product(
            ("1", "true", None), (OTHER_ORG, None), (OTHER_MEMBER, None)):
        answer = _call(client, _headers(org, member, mark=mark, bearer=bearer, email=email))
        may_refuse = mode == "refuse" and bearer and email and mark == "1" and (org or member)
        if may_refuse:
            assert _is_refusal(answer)
        else:
            assert (answer.status_code, answer.content) == (plain.status_code, plain.content)


def _write_of(org: str, member: str) -> Any:
    """A write of a page, for a direct call of ``check``."""
    named = {MARK: ["1"], ORG_H: [org], MEMBER_H: [member]}
    return SimpleNamespace(
        method="POST", headers=SimpleNamespace(getlist=lambda n: named.get(n, [])))


HOW: dict[str, Any] = {"internal_bearer": lambda _r: True, "template": lambda _r: "/things"}


@pytest.mark.parametrize("mode", ["off", "log", "refuse"])
def test_the_check_gives_no_value_back(monkeypatch, mode) -> None:
    """R5. ``check`` returns None. The bound tenant and the user are the same
    after it, for the same values and for other ones."""
    from acb_common.db import bind_tenant, release_tenant

    _mode(monkeypatch, f"*={mode}")
    _lines(monkeypatch)
    monkeypatch.setattr(page_org_check, "_logged", {})
    member = UserContext(email=EMAIL, role=UserRole.EMPLOYEE, user_id=MEMBER, organization_id=ORG)
    before = dataclasses.replace(member)
    token = bind_tenant(ORG)
    try:
        for org, one in ((ORG, MEMBER), (OTHER_ORG, OTHER_MEMBER)):
            try:
                assert page_org_check.check(_write_of(org, one), member, **HOW) is None  # type: ignore[func-returns-value]
            except HTTPException:
                assert (mode, org) == ("refuse", OTHER_ORG)
            assert current_tenant() == ORG
            assert member == before
    finally:
        release_tenant(token)


# ── The callers that are no page ────────────────────────────────────────────


@pytest.mark.parametrize("extra", [
    (), (("X-Run-Agent", "projects-assistant"), ("X-Run-Task", PATH_ID)),
])
@pytest.mark.parametrize("email", [EMAIL, None])
def test_a_call_with_no_member_and_a_run_answer_as_before(client, monkeypatch, email, extra) -> None:
    """The service principal, a run, and a run with no member."""
    if email and not extra:
        pytest.skip("that is the member, and the matrix holds it")
    _mode(monkeypatch, "*=refuse")
    lines = _lines(monkeypatch)
    plain = _call(client, _headers(mark=None, email=email, extra=extra))
    named = _call(client, _headers(OTHER_ORG, OTHER_MEMBER, email=email, extra=extra))
    assert (named.status_code, named.content) == (plain.status_code, plain.content)
    assert lines == []


@pytest.mark.parametrize("narrowed", ["agent", "sandbox"])
def test_an_agent_and_the_sandbox_pass(monkeypatch, narrowed) -> None:
    """They hold no internal bearer. The check also asks the caller itself."""
    _mode(monkeypatch, "*=refuse")
    lines = _lines(monkeypatch)
    member = UserContext(email=EMAIL, role=UserRole.EMPLOYEE, user_id=MEMBER, organization_id=ORG)
    named = {MARK: ["1"], ORG_H: [OTHER_ORG], MEMBER_H: [OTHER_MEMBER]}
    request: Any = SimpleNamespace(
        method="POST", headers=SimpleNamespace(getlist=lambda n: named.get(n, [])))
    how: dict[str, Any] = {"internal_bearer": lambda _r: True, "template": lambda _r: "/things"}
    with pytest.raises(HTTPException):
        page_org_check.check(request, member, **how)
    lines.clear()
    scope: Any = object()
    page_org_check.check(request, dataclasses.replace(member, **{narrowed: scope}), **how)
    page_org_check.check(request, member, **{**how, "internal_bearer": lambda _r: False})
    assert lines == []


@pytest.mark.parametrize("sent", [
    b"", b"Bearer ", b"Bearer other", INTERNAL.encode(), "Bearer é".encode(),
])
def test_the_bearer_is_the_whole_token(monkeypatch, sent) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", INTERNAL)

    def carries(value: bytes) -> bool:
        from starlette.requests import Request

        return deps._carries_internal_bearer(Request(
            {"type": "http", "headers": [(b"authorization", value)]}))

    assert carries(f"Bearer {INTERNAL}".encode()) is True
    assert carries(sent) is False
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "")
    assert carries(b"Bearer ") is False


# ── Once, and with no read ──────────────────────────────────────────────────


def test_it_runs_one_time_for_a_request_and_on_a_public_route(client, monkeypatch) -> None:
    """A route gate of its own resolves the user from the same request."""
    seen: list[str] = []
    real = page_org_check.check

    def counted(request: Any, user: Any, **kw: Any) -> None:
        seen.append(request.url.path)
        real(request, user, **kw)

    monkeypatch.setattr(page_org_check, "check", counted)
    _mode(monkeypatch, "*=refuse")
    assert _call(client, _headers(ORG, MEMBER), path="/chat").status_code == 200
    assert seen == ["/chat"]
    assert _is_refusal(_call(client, _headers(OTHER_ORG, MEMBER), path="/open"))
    assert seen == ["/chat", "/open"]


def test_it_opens_no_database_and_no_redis(client, monkeypatch) -> None:
    """Each door fails on use: the two engines, and each new socket."""
    import acb_common.db as async_db
    import acb_graph.db as sync_db

    def used(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the check opened a connection")

    for module, name in ((async_db, "get_engine"), (async_db, "get_session_factory"),
                         (sync_db, "_session_factory"), (sync_db, "get_engine")):
        monkeypatch.setattr(module, name, used)
    monkeypatch.setattr(socket.socket, "connect", used)
    _mode(monkeypatch, "*=refuse")
    assert _call(client, _headers(ORG, MEMBER)).status_code == 200
    assert _call(client, _headers()).status_code == 200
    assert _is_refusal(_call(client, _headers(OTHER_ORG, OTHER_MEMBER)))


# ── The line ────────────────────────────────────────────────────────────────


def test_the_line_holds_no_value_of_the_request(client, monkeypatch) -> None:
    """The template and no path. No id, no address, and no header value. The
    log context of the request is back after the line."""
    _mode(monkeypatch, "*=log")
    lines = _lines(monkeypatch)
    assert _call(client, _headers(OTHER_ORG, "strange-value"), "PATCH").status_code == 200
    assert lines == [{
        "event": "auth.page_org_check", "outcome": "different", "parts": ["organization"],
        "mode": "log", "method": "PATCH", "route": "/things/{thing_id}", "caller": "member",
        "count": 1}]
    said = json.dumps(lines)
    for value in (EMAIL, ORG, MEMBER, OTHER_ORG, PATH_ID, "strange-value", INTERNAL):
        assert value not in said

    with structlog.contextvars.bound_contextvars(user=EMAIL, member_verified=True):
        page_org_check._logged.clear()
        page_org_check._note("missing", ("member",), mode="log", method="POST",
                             route="/x", caller="member")
        assert structlog.contextvars.get_contextvars()["user"] == EMAIL
    assert "user" not in lines[-1] and "member_verified" not in lines[-1]


def test_the_line_is_bounded(client, monkeypatch) -> None:
    """One line for each kind of event in the window. The next one counts."""
    _mode(monkeypatch, "*=log")
    lines = _lines(monkeypatch)
    for _ in range(5):
        _call(client, _headers(OTHER_ORG, MEMBER))
    _call(client, _headers(OTHER_ORG, MEMBER), "PUT")
    assert [(x["method"], x["count"]) for x in lines] == [("POST", 1), ("PUT", 1)]
    monkeypatch.setattr(page_org_check, "_LOG_WINDOW_S", 0.0)
    _call(client, _headers(OTHER_ORG, MEMBER))
    assert (lines[-1]["method"], lines[-1]["count"]) == ("POST", 5)


# ── A fault of the check ────────────────────────────────────────────────────


def _broken(*_a: Any, **_k: Any) -> Any:
    raise RuntimeError(f"a text with {EMAIL} and {OTHER_ORG}")


#: The fault -> the module and the name that break, the class name and the route.
FAULTS: dict[str, tuple[Any, str, str, str]] = {
    "the settings": (page_org_check, "get_settings", "RuntimeError", "/things/{thing_id}"),
    "the parser": (page_org_check, "org_mode", "RuntimeError", "/things/{thing_id}"),
    "the bearer": (deps, "_carries_internal_bearer", "RuntimeError", "/things/{thing_id}"),
    "a header": (page_org_check, "_one_id", "RuntimeError", "/things/{thing_id}"),
    "the template": (page_org_check, "check", "RuntimeError", "unknown"),
}


@pytest.mark.parametrize("fault", FAULTS)
def test_a_fault_of_the_check_gives_no_server_error(client, ran, monkeypatch, fault) -> None:
    """In ``refuse``, with a different value: the answer of a call with no page
    header, and one bounded line with no text of the error."""
    _mode(monkeypatch, "*=refuse")
    plain = _call(client, _headers(mark=None))
    lines = _lines(monkeypatch)
    module, name, error, route = FAULTS[fault]
    real = page_org_check.check

    def no_template(request: Any, user: Any, **how: Any) -> None:
        # The gate reads the template for itself too, so only the check's own
        # function breaks here.
        real(request, user, **{**how, "template": _broken})

    monkeypatch.setattr(module, name, no_template if fault == "the template" else _broken)
    ran.clear()
    for _ in range(3):
        answer = _call(client, _headers(OTHER_ORG, OTHER_MEMBER))
        assert (answer.status_code, answer.content) == (plain.status_code, plain.content)
    assert ran == ["ran"] * 3
    assert lines == [{"event": "auth.page_org_check_failed", "error": error, "route": route}]


@pytest.mark.parametrize("own", [12345, "acme", ["x"]])
def test_a_bad_member_id_keeps_the_comparison_of_the_organization(client, monkeypatch, own) -> None:
    """The member counts as missing. The organization still decides."""
    async def identity(email: str) -> tuple[Any, str]:
        return own, ORG

    monkeypatch.setattr(deps, "resolve_identity", identity)
    _mode(monkeypatch, "*=refuse")
    lines = _lines(monkeypatch)
    plain = _call(client, _headers(mark=None))
    answer = _call(client, _headers(ORG, OTHER_MEMBER))
    assert (answer.status_code, answer.content) == (plain.status_code, plain.content)
    assert [(x["event"], x.get("error")) for x in lines] == [
        ("auth.page_org_check_failed", "TypeError"), ("auth.page_org_check", None)]
    assert (lines[1]["outcome"], lines[1]["parts"]) == ("missing", ["member"])
    assert _is_refusal(_call(client, _headers(OTHER_ORG, MEMBER)))


@pytest.mark.parametrize("own", [12345, "acme", ["x"]])
def test_a_bad_organization_id_keeps_the_comparison_of_the_member(monkeypatch, own) -> None:
    """A direct call. Such an organization reads as ``off`` in ``mode_for``, so
    the mode is a stand-in, and only the comparison is under test."""
    assert page_org_check.mode_for(own) == "off"
    monkeypatch.setattr(page_org_check, "mode_for", lambda _org: "refuse")
    monkeypatch.setattr(page_org_check, "_logged", {})
    lines = _lines(monkeypatch)
    user: Any = SimpleNamespace(agent=None, sandbox=None, organization_id=own, user_id=MEMBER)
    page_org_check.check(_write_of(ORG, MEMBER), user, **HOW)
    assert [(x["event"], x.get("error"), x.get("parts")) for x in lines] == [
        ("auth.page_org_check_failed", "TypeError", None),
        ("auth.page_org_check", None, ["organization"])]
    with pytest.raises(HTTPException) as refused:
        page_org_check.check(_write_of(ORG, OTHER_MEMBER), user, **HOW)
    assert refused.value.status_code == 409


def test_an_organization_that_cannot_be_read_gives_no_server_error(monkeypatch) -> None:
    class Unreadable:
        agent = sandbox = None
        user_id = MEMBER

        @property
        def organization_id(self) -> str:
            return _broken()

    _mode(monkeypatch, "*=refuse")
    monkeypatch.setattr(page_org_check, "_logged", {})
    lines = _lines(monkeypatch)
    named = {MARK: ["1"], ORG_H: [OTHER_ORG]}
    request: Any = SimpleNamespace(
        method="POST", headers=SimpleNamespace(getlist=lambda n: named.get(n, [])))
    user: Any = Unreadable()
    page_org_check.check(request, user, internal_bearer=lambda _r: True,
                         template=lambda _r: None)
    assert lines == [{"event": "auth.page_org_check_failed", "error": "RuntimeError",
                      "route": "unknown"}]


@pytest.mark.parametrize("broken", ["the logger", "the window", "the log context"])
def test_a_fault_of_the_line_changes_no_answer(client, monkeypatch, broken) -> None:
    """The line and the line of the fault both fail. A different value still
    gets 409."""
    _mode(monkeypatch, "*=refuse")
    if broken == "the logger":
        monkeypatch.setattr(page_org_check, "_log",
                            SimpleNamespace(info=_broken, warning=_broken))
    else:
        name = "_due" if broken == "the window" else "clear_run_context"
        monkeypatch.setattr(page_org_check, name, _broken)
    assert _is_refusal(_call(client, _headers(OTHER_ORG, MEMBER)))
    assert _call(client, _headers()).status_code == 200


# ── The switch ──────────────────────────────────────────────────────────────


def test_the_switch_is_one_mode_for_each_organization(monkeypatch) -> None:
    """An exact id wins over ``*``. Each other value reads as ``off``."""
    _mode(monkeypatch, "")
    assert page_org_check.mode_for(ORG) == "off"
    _mode(monkeypatch, f" *=log , {ORG.upper()}=Refuse ")
    assert page_org_check.mode_for(ORG) == "refuse"
    assert page_org_check.mode_for(OTHER_ORG) == "log"
    for nobody in (None, "", "acme"):
        assert page_org_check.mode_for(nobody) == "off"
    _mode(monkeypatch, f"*=refuse,{ORG}=off")
    assert page_org_check.mode_for(ORG) == "off"


def test_the_two_mode_flags_share_one_parser(monkeypatch) -> None:
    """Each flag takes its own modes only. ``warn`` is no mode of this one."""
    both = f"{ORG}=warn,{OTHER_ORG}=log,*=refuse"
    assert org_mode(both, ORG, ("off", "warn", "refuse")) == "warn"
    assert org_mode(both, OTHER_ORG, ("off", "warn", "refuse")) == "refuse"
    _mode(monkeypatch, both)
    monkeypatch.setattr(get_settings(), "agent_claim_scope_modes", both, raising=False)
    assert (claim_scope_mode(ORG), claim_scope_mode(OTHER_ORG)) == ("warn", "refuse")
    assert page_org_check.mode_for(ORG) == "refuse"
    assert page_org_check.mode_for(OTHER_ORG) == "log"


def test_the_switch_is_owner_only_and_ships_off() -> None:
    from acb_common import env_guard
    from acb_common.flag_registry import FlagRegistry

    assert "PAGE_ORG_CHECK_MODES" in set(env_guard.PLATFORM_ENV_NAMES)
    assert FlagRegistry.model_fields["page_org_check_modes"].default == ""
