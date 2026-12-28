"""SGN-4c (task 6946): the parts of the join that need no database.

Spec: ``project-docs/specs/signin_and_joining.md`` §4.4. The rows are proved on a
real database in ``test_domain_join_r8.py``.
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest
from acb_auth import domain_join, get_current_user
from acb_auth.deps import require_authenticated
from acb_auth.landing import Landing, LandingCase
from acb_auth.roles import UserContext, UserRole
from acb_common.settings import get_settings
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes import signin, signin_join
from gateway.routes.admin._common import provision_member
from gateway.routes.signin_join import JoinWord, word_of
from pydantic import ValidationError

ANONYMOUS = UserContext(email=None, role=UserRole.EMPLOYEE)
PROVED = {"provider": "google", "email_verified": True}


@pytest.fixture(autouse=True)
def flags(monkeypatch):
    monkeypatch.setenv("SIGNIN_LANDING_ENABLED", "true")
    monkeypatch.setenv("DOMAIN_JOIN_ORGS", "*")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.parametrize("extra", [
    {"email": "a@b.example"}, {"domain": "b.example"}, {"role": "admin"}, {"status": "active"},
    {"organization_id": "x"}, {"company": ""}, {"company": "x" * 65}, {"landing": None}])
def test_the_body_takes_a_choice_and_nothing_else(extra) -> None:
    with pytest.raises(ValidationError):
        signin.JoinRequest(**{"company": "c", "landing": PROVED, **extra})


def test_the_proof_is_the_proof_of_the_landing_call() -> None:
    assert signin.JoinRequest.model_fields["landing"].annotation is signin.LandingClaims


@pytest.mark.parametrize("actor", ["agent", "sandbox", "run_agent", "nobody"])
async def test_only_a_person_joins(monkeypatch, actor) -> None:
    async def never(*_, **__):
        raise AssertionError("no landing for such a caller")

    monkeypatch.setattr(signin, "resolve_landing", never)
    who = UserContext(email=None if actor == "nobody" else "a@b.example", role=UserRole.EMPLOYEE,
                      **({} if actor == "nobody" else {actor: SimpleNamespace()}))
    with pytest.raises(HTTPException) as refused:
        await signin.join_company(signin.JoinRequest(company="c", landing=PROVED), who)
    assert refused.value.status_code == 403


def test_an_anonymous_caller_never_reaches_the_join(monkeypatch) -> None:
    """The route is mounted as ``gateway/main.py`` mounts it, and is not public."""
    app = FastAPI(dependencies=[require_authenticated(public=())])
    app.include_router(signin.router)
    app.dependency_overrides[get_current_user] = lambda: ANONYMOUS
    said = TestClient(app).post("/signin/join", json={"company": "c", "landing": PROVED})
    assert said.status_code == 401


@pytest.mark.parametrize(("case", "code", "raced", "word"), [
    ("open", None, False, JoinWord.OPEN), ("open", None, True, JoinWord.OPEN),
    ("unproved", "EmailUnverified", False, JoinWord.SIGN_IN_AGAIN),
    ("refused", "seat-waiting", False, JoinWord.SEAT_WAITING),
    ("refused", "ConsoleUnavailable", False, JoinWord.TRY_AGAIN),
    ("refused", "AccessDenied", False, JoinWord.ASK_ADMIN),
    ("refused", "WorkspaceChooserRequired", False, JoinWord.ASK_ADMIN),
    ("refused", "AccessDenied", True, JoinWord.TRY_AGAIN),
    ("paused", None, False, JoinWord.ASK_ADMIN), ("left", None, True, JoinWord.ASK_ADMIN),
    ("no-company", None, False, JoinWord.ASK_ADMIN), ("new-company", None, True, JoinWord.ASK_ADMIN)])
def test_no_answer_reads_as_a_yes_by_accident(case, code, raced, word) -> None:
    landing = Landing(LandingCase(case), admit=code is None, code=code)
    assert word_of(landing, raced=raced) is word


@pytest.mark.parametrize("wrong", [
    {"status": "active"}, {"roles": ["admin"]}, {"roles": ["member", "admin"]}, {"roles": []}])
async def test_a_join_can_only_write_an_invited_member(wrong) -> None:
    said = {"status": "invited", "roles": ["member"], **wrong}
    with pytest.raises(ValueError):
        await provision_member(None, "o", email="a@b.example", display_name="", admin=None,
                               joined_by="domain", **said)


@pytest.mark.parametrize(("address", "joins"), [
    (" Ada@Acme.Example ", "ada@acme.example"), ("ada+1@acme.example", "ada+1@acme.example"),
    ("+ada@acme.example", "+ada@acme.example"), ("ada", None), ("", None), (None, None),
    ("@acme.example", None), ("ada@acme.example.", None), ("ada@acme", None),
    ("a\u200bda@acme.example", None), ("a\u034fda@acme.example", None), ("\u0430da@acme.example", None),
    ("ada\n@acme.example", None), ("a da@acme.example", None), ("a@b@acme.example", None)])
def test_which_address_can_join(address, joins) -> None:
    assert domain_join.joinable_address(address) == joins


def test_the_rules_hold_no_writer_and_read_no_request() -> None:
    """The rules module writes nothing, and the press takes its org from the list."""
    rules = inspect.getsource(domain_join)
    for verb in ("INSERT", "UPDATE ", "DELETE"):
        assert verb not in rules
    assert "company" not in inspect.signature(signin_join._write).parameters
