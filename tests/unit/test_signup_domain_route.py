"""SGN-5 (task 6618): the founder's mail domain at sign-up, with no database.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.1 and §7. The claim on a
real database is ``test_signup_domain_r8.py``. This file holds the rules that
need none: the three flags, the offer, the body, and what a failed claim does to
the answer of a sign-up.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from acb_auth import get_current_user
from acb_auth.console_resolve import ConsoleProvisionUnavailable
from acb_auth.deps import require_authenticated
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.env_guard import is_platform_env
from acb_common.provisioning import AlreadyProvisioned
from acb_common.settings import Settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes import signup as route
from gateway.routes import signup_domain as claim

ROOT = Path(__file__).resolve().parents[2]
FLAG = "SIGNUP_DOMAIN_CLAIM_ENABLED"
READY = {"SELF_SERVE_SIGNUP_ENABLED": "true", FLAG: "true",
         "SIGNIN_LANDING_ENABLED": "true", "DOMAIN_JOIN_ORGS": "*"}
FOUNDER = "Priya@AcmeLabs.com"


@pytest.fixture
def flags(monkeypatch):
    def put(**over: str) -> None:
        for name, value in {**READY, **over}.items():
            monkeypatch.setenv(name, value)
        get_settings.cache_clear()
    put()
    yield put
    get_settings.cache_clear()


class World:
    """A sign-up with each plane faked. It records the claims and the creates."""

    def __init__(self) -> None:
        self.email: str | None = FOUNDER
        self.creates: list[bool] = []
        self.claims: list[tuple[str, str]] = []
        self.bound: list[str] = []
        self.audit: list[tuple] = []
        self.taken = False
        self.console: Exception | None = None
        self.claim_error: Exception | None = None

    def http(self) -> TestClient:
        app = FastAPI(dependencies=[require_authenticated(public=())])
        app.include_router(route.router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email=self.email, role=UserRole.EMPLOYEE)
        return TestClient(app)

    def post(self, **extra: object):
        return self.http().post("/signup/provision", json={
            "slug": "acme-labs", "display_name": "Acme Labs", "registered_state": "KA", **extra})

    def offer(self) -> object:
        return self.http().get("/signup/domain-offer").json()


@pytest.fixture
def world(flags, monkeypatch) -> World:
    w = World()

    async def none(*_a, **_k):
        return None

    async def create(_slug, _name, *, owner_email, create_only=False):
        w.creates.append(create_only)
        if create_only and w.taken:
            raise AlreadyProvisioned("taken")
        return "org-new"

    async def console(*_a, **_k):
        if w.console:
            raise w.console

    class Session:
        def __init__(self, org: str) -> None:
            w.bound.append(org)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_a):
            return False

    async def open_company(_db, org, email):
        if w.claim_error:
            raise w.claim_error
        w.claims.append((org, email))
        return ["acmelabs.com"]

    for name in ("membership_of", "org_owner_of", "organization_id_for_slug",
                 "persist_org_billing_profile", "mark_console_mirrored"):
        monkeypatch.setattr(route, name, none)
    monkeypatch.setattr(route, "provision_local_organization", create)
    monkeypatch.setattr(route, "provision_org_on_console", console)
    monkeypatch.setattr(claim, "tenant_session", Session)
    monkeypatch.setattr(claim, "open_company_to_domain", open_company)
    monkeypatch.setattr(claim, "record_admin_change", lambda *a, **k: w.audit.append((a, k)))
    return w


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_is_off_by_default_and_no_box_has_it_on() -> None:
    assert Settings.model_fields[FLAG.lower()].default == ""
    assert is_platform_env(FLAG), "a tenant route must never write it"
    for path in (ROOT / ".env.example", *(ROOT / "deploy").rglob("*")):
        if path.is_file():
            body = path.read_text(encoding="utf-8", errors="ignore")
            assert not re.search(rf"^{FLAG}=(?!false$)", body, re.M), path
    assert f"\n{FLAG}=false\n" in (ROOT / ".env.example").read_text(encoding="utf-8")


#: Each of these leaves the join that the line promises not live.
NOT_READY = [
    {FLAG: ""}, {FLAG: "false"}, {FLAG: "1"}, {FLAG: "TRUE"},
    {"SIGNIN_LANDING_ENABLED": ""}, {"SIGNIN_LANDING_ENABLED": "false"},
    {"DOMAIN_JOIN_ORGS": ""},
    # A list of ids never holds a company that does not exist yet.
    {"DOMAIN_JOIN_ORGS": "11111111-1111-1111-1111-111111111111"},
]


@pytest.mark.parametrize("off", NOT_READY)
def test_a_flag_that_is_off_shows_no_line_and_claims_nothing(world, flags, off) -> None:
    flags(**off)
    assert world.offer() == {"domain": None}
    # A choice in the body is ignored. The company is made as before SGN-5.
    r = world.post(domain_join=True)
    assert r.json() == {"admit": True, "code": None, "slug": "acme-labs"}
    assert world.creates == [False], "with the line off, step 1 is the call of before"
    assert world.claims == [] == world.audit


# ── The offer ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("email", "domain"), [
    ("priya@acmelabs.com", "acmelabs.com"),
    (FOUNDER, "acmelabs.com"),
    ("priya@eu.acmelabs.com", "eu.acmelabs.com"),
    ("priya@gmail.com", None),
    ("priya@GMAIL.com.", None),
    ("priya@mailinator.com", None),
    ("priya", None),
])
def test_the_offer_names_the_domain_of_the_session_or_nothing(world, email, domain) -> None:
    world.email = email
    assert world.offer() == {"domain": domain}


def test_nobody_reads_an_offer_with_no_session(world) -> None:
    world.email = None
    assert world.http().get("/signup/domain-offer").status_code == 401


# ── The choice ──────────────────────────────────────────────────────────────


def test_a_yes_claims_the_domain_of_the_session_for_the_new_company(world) -> None:
    assert world.post(domain_join=True).json()["admit"] is True
    assert world.creates == [True], "the create proves that the company is new"
    assert world.bound == ["org-new"]
    assert world.claims == [("org-new", FOUNDER)]
    [(args, kwargs)] = world.audit
    assert args == (FOUNDER, "org.domain_join_on", "org:acme-labs")
    assert kwargs == {"organization_id": "org-new", "domain": "acmelabs.com", "via": "signup"}


@pytest.mark.parametrize("choice", [False, None, "true", 1, "acmelabs.com", ["acmelabs.com"],
                                    {"domain": "rival.com"}])
def test_only_the_boolean_true_is_a_yes(world, choice) -> None:
    assert world.post(domain_join=choice).json()["admit"] is True
    assert world.claims == []


def test_a_form_that_showed_no_line_made_no_choice(world) -> None:
    assert world.post().json()["admit"] is True
    assert world.claims == []


@pytest.mark.parametrize("off", [{}, {FLAG: "false"}])
def test_a_body_that_names_a_domain_is_refused_before_any_write(world, flags, off) -> None:
    flags(**off)
    r = world.post(domain_join=True, domain="rival.com")
    assert (r.status_code, r.json()["code"]) == (400, "InvalidBody")
    assert world.creates == [] == world.claims


# ── A claim never undoes, blocks or outlives a sign-up ──────────────────────


def test_a_company_that_existed_gets_no_claim(world) -> None:
    """Two requests of one founder: the slower one meets the slug at the create."""
    world.taken = True
    assert world.post(domain_join=True).json()["admit"] is True
    assert world.creates == [True, False]
    assert world.claims == []


def test_a_yes_that_cannot_count_leaves_a_line(world, monkeypatch) -> None:
    """The read of the slug fails closed, so the founder's yes makes no claim."""
    lines = []
    monkeypatch.setattr(route._log, "info", lambda event, **k: lines.append(event))

    async def taken(slug: str) -> bool:
        return True

    monkeypatch.setattr(route, "_slug_has_a_tenant_org", taken)
    assert world.post(domain_join=True).json()["admit"] is True
    assert world.claims == []
    assert "signup.domain_claim_skipped" in lines
    lines.clear()
    assert world.post(domain_join=False).json()["admit"] is True
    assert "signup.domain_claim_skipped" not in lines, "a no is no news"


def test_a_failed_claim_still_admits_and_leaves_an_error_line(world, monkeypatch) -> None:
    lines = []
    monkeypatch.setattr(claim._log, "error", lambda event, **k: lines.append((event, k)))
    world.claim_error = RuntimeError("the database is down")
    assert world.post(domain_join=True).json() == {"admit": True, "code": None, "slug": "acme-labs"}
    assert world.audit == [], "no audit row says that a join is on"
    [(event, facts)] = lines
    assert event == "signup.domain_claim_failed"
    assert facts["org"] == "org-new"


def test_a_sign_up_that_the_console_refuses_claims_nothing(world) -> None:
    world.console = ConsoleProvisionUnavailable("503")
    assert world.post(domain_join=True).json() == {"admit": False, "code": "ConsoleUnavailable"}
    assert world.creates == [True]
    assert world.claims == []


# ── The operator never claims ───────────────────────────────────────────────


def test_no_operator_door_claims_a_domain() -> None:
    """An operator types the owner's address, and nobody proved it. A claim holds
    the proof ``founder_address``, so an operator cannot write an honest one."""
    callers = set()
    for path in (ROOT / "apps").rglob("*.py"):
        if "open_company_to_domain" in path.read_text(encoding="utf-8"):
            callers.add(path.name)
    assert callers == {"domain_join.py", "signup_domain.py"}
    for name in ("routes/operator.py", "routes/signup.py"):
        src = (ROOT / "apps/services/gateway/gateway" / name).read_text(encoding="utf-8")
        assert not re.search(r"provision_local_organization\([^)]*domain=", src), name
