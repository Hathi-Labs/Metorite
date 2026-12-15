"""CP-2c slice 2 — ``POST /signup/provision``: the self-serve signup route.

Spec: ``project-docs/specs/customer_console.md`` §6 CP-2c (items 3-7,
done-when 2-5) · ``user_management_contract.md`` R11 · MT-1j slice 7 (the tenant
create-only guard the route relies on).

Three layers, each with its own reason for existing:

* **The outcome/shape layer (no database).** The four outcome codes
  (``SignupDisabled`` / ``ConsoleUnavailable`` / ``AlreadyMember`` /
  ``SlugTaken``) and the two 400 shape classes (a body that asserts a
  tenant/identity; a missing/invalid GST field) are branch logic over faked
  collaborators, so the route's mapping is pinned deterministically and every
  auth/tenancy clause is mutation-testable. Uses a ``TestClient`` mounted the
  way ``gateway/main.py`` mounts it, in ``test_signin_resolve_route.py``'s
  idiom.

* **The two-org tenant layer (R8, tenant ladder).** ``AlreadyMember`` names
  only the caller's OWN org; ``SlugTaken`` names nothing; the step-1 typed
  raises are the TOCTOU-safe backstop and write nothing. Driven through the
  route handler against a real replayed tenant ladder.

* **The Console layer (R8, Console ladder).** The client threads
  ``gstin``/``billing_state`` and NO ``deployment_label`` (the deployment-key
  arm shape, R11); those values LAND on the Console org row; both planes are
  idempotent on the slug.

⚠️ **R8 on BOTH ladders, 0 skips.** The tenant classes gate on
``TENANT_LADDER_DATABASE_URL`` and the Console classes on
``CUSTOMER_CONSOLE_DATABASE_URL`` — the exact strings ``pr-check.yml``'s
skip-guard greps for, so a disarmed gate fails the job rather than passing
green. A skip is not a pass.

Run::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:5443/acb_tenant
    export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
    uv run pytest tests/unit/test_signup_provision_route.py -q -rs
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")

import httpx
from acb_auth import get_current_user
from acb_auth.console_resolve import ConsoleProvisionUnavailable
from acb_auth.deps import require_authenticated
from acb_auth.roles import UserContext, UserRole
from acb_common.provisioning import (
    OwnerBelongsElsewhere,
    SlugOwnedByAnother,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes import signup as route
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder as apply_console_ladder,
)
from tests.unit._customer_console_ladder import (
    ensure_deployment,
    mint_deployment_key,
)
from tests.unit._projects_clone import clone_url, module_clone
from tests.unit._tenant_ladder import tenant_engine_scope

# A valid GSTIN and a structurally broken one (customer_console.md CP-2c item 4).
VALID_GSTIN = "27AAPFU0939F1ZV"
BAD_GSTIN = "not-a-gstin"
STATE = "KA"


def _person(email: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE)


ANON = UserContext(email=None, role=UserRole.EMPLOYEE)


_ROOT = Path(__file__).resolve().parents[2]


# ── The hand-list defends itself (no database; must always run) ──────────────

class TestThisSuiteIsRegistered:
    """This is a two-ladder R8 suite, so a run without a database SKIPS its
    DB-gated classes — and a suite absent from pr-check.yml's skip-guard would
    skip there silently and leave the job green. The §7 standing rule requires
    it in BOTH the workflow and the spec verify block, in the same PR."""

    def test_named_in_the_ci_skip_guard(self):
        assert "tests/unit/test_signup_provision_route.py" in r8_lists.must_run()

    def test_named_in_the_owning_spec_verify_block(self):
        spec = (_ROOT / "project-docs/specs/customer_console.md").read_text(
            encoding="utf-8")
        assert "tests/unit/test_signup_provision_route.py" in spec


# ── DB gates (the pr-check skip-guard greps for these exact substrings) ───────

_TENANT_URL = clone_url("signup_route")
_signup_route_clone = module_clone("signup_route")
_CONSOLE_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

_TENANT_GATE = pytest.mark.skipif(
    not _TENANT_URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it."
    ),
)
_CONSOLE_GATE = pytest.mark.skipif(
    not _CONSOLE_URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)


# ── Fakes for the outcome/shape layer ────────────────────────────────────────

def _areturn(value):
    async def _f(*_a, **_k):
        return value
    return _f


def _araise(exc):
    async def _f(*_a, **_k):
        raise exc
    return _f


def _forbid_console(monkeypatch):
    """Assert the Console step is NEVER reached (pre-flight short-circuited)."""
    async def _boom(*_a, **_k):
        raise AssertionError("the Console plane must not be reached here")
    monkeypatch.setattr(route, "provision_org_on_console", _boom)


class _CaptureConsole:
    """A fake Console client that records the arguments it was called with."""

    def __init__(self, result=None, exc=None):
        self.result = result if result is not None else {"organization_id": "x"}
        self.exc = exc
        self.calls: list[tuple] = []

    async def __call__(self, slug, name, owner_email, *, gstin=None,
                       billing_state=None, core_seats=None):
        self.calls.append(
            (slug, name, owner_email, gstin, billing_state, core_seats)
        )
        if self.exc is not None:
            raise self.exc
        return self.result


def _client(user: UserContext = None) -> TestClient:
    app = FastAPI(dependencies=[require_authenticated(public=())])
    app.include_router(route.router)
    app.dependency_overrides[get_current_user] = lambda: (
        user or _person("ada@customer.example")
    )
    return TestClient(app)


#: The three sign-up settings of a deployment (task 6341). Unset, each is
#: Metorite's rule: a cap of ten and one seat (D123.3), and a required state
#: (D33.4a). ``aroh_signup`` sets the values of ``deploy/gcp/env/app.env.template``.
_SIGNUP_RULE_ENVS = (
    "SIGNUP_MAX_TEAM_SIZE",
    "SIGNUP_DEFAULT_CORE_SEATS",
    "SIGNUP_STATE_OPTIONAL",
)


@pytest.fixture
def flag_on(monkeypatch):
    from acb_common.settings import get_settings

    monkeypatch.setenv("SELF_SERVE_SIGNUP_ENABLED", "true")
    for name in _SIGNUP_RULE_ENVS:
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def aroh_signup(flag_on, monkeypatch):
    """Aroh's sign-up settings (task 6341): 250, 25 and an optional state."""
    from acb_common.settings import get_settings

    monkeypatch.setenv("SIGNUP_MAX_TEAM_SIZE", "250")
    monkeypatch.setenv("SIGNUP_DEFAULT_CORE_SEATS", "25")
    monkeypatch.setenv("SIGNUP_STATE_OPTIONAL", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def flag_off(monkeypatch):
    from acb_common.settings import get_settings

    monkeypatch.delenv("SELF_SERVE_SIGNUP_ENABLED", raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _body(**extra):
    body = {"slug": "acme", "display_name": "Acme Inc",
            "registered_state": STATE}
    body.update(extra)
    return body


# ══ done-when 2 · every outcome code + both 400 shape classes ════════════════

@pytest.fixture
def _stub_mirror_writes(monkeypatch):
    """CP-2e's tenant-side mirror writes, stubbed for the fake/outcome layer.

    ``persist_org_billing_profile`` (step 1.5) and ``mark_console_mirrored``
    (step 2.5) are best-effort DB writes on the tenant ``organization`` row; in
    the branch-mapping tests below there is no database, so they are stubbed to
    keep those tests hermetic. Their REAL behaviour — the profile persists and
    the marker is stamped — is proved against real Postgres in the R8 classes of
    this suite (`TestTheTenantPlaneConverges`) and in the CP-2e reconciler suite
    (`test_signup_reconciler.py`)."""
    monkeypatch.setattr(route, "persist_org_billing_profile", _areturn(None))
    monkeypatch.setattr(route, "mark_console_mirrored", _areturn(None))
    _stub_the_undo(monkeypatch)


def _stub_the_undo(monkeypatch, *, before=None, after="org-id"):
    """Task 6336: the slug read before step 1, and the undo after a refusal.

    The slug reads *before* first and *after* next. It returns the list of
    slugs that the undo purged.
    """
    answers = iter([before, after])
    monkeypatch.setattr(route, "organization_id_for_slug", lambda _s: _areturn(next(answers))())
    purged: list[str] = []

    async def _purge(*, slug):
        purged.append(slug)
        return {"slug": slug}

    monkeypatch.setattr(route, "purge_tenant_organization", _purge)
    return purged


@pytest.mark.usefixtures("_stub_mirror_writes")
class TestTheOutcomeCodes:
    """The four 200 outcome refusals and the success shape.

    Fakes the tenant reads and the Console client so each branch is reached
    deterministically — the mapping is the subject, not the I/O.
    """

    def test_the_flag_off_answers_SignupDisabled_and_creates_nothing(
        self, flag_off, monkeypatch
    ):
        """Mutation: delete the flag check and this goes green on the admit path
        instead — the fail-closed gate is the whole point of the code."""
        _forbid_console(monkeypatch)
        # If the flag were (wrongly) ignored, these fakes would run; the
        # AssertionError console proves the route returned before step 2.
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))

        r = _client().post("/signup/provision", json=_body())

        assert r.status_code == 200
        assert r.json() == {"admit": False, "code": "SignupDisabled"}

    def test_already_a_member_answers_AlreadyMember_with_the_own_org_name(
        self, flag_on, monkeypatch
    ):
        _forbid_console(monkeypatch)
        monkeypatch.setattr(
            route, "membership_of", _areturn(("acme", "Acme Inc"))
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.status_code == 200
        assert r.json() == {
            "admit": False, "code": "AlreadyMember", "org_name": "Acme Inc",
        }

    def test_a_slug_owned_by_another_answers_SlugTaken_naming_nothing(
        self, flag_on, monkeypatch
    ):
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(
            route, "org_owner_of", _areturn("someone-else@x.example")
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.status_code == 200
        assert r.json() == {"admit": False, "code": "SlugTaken"}

    def test_a_transient_Console_failure_answers_ConsoleUnavailable(
        self, flag_on, monkeypatch
    ):
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionUnavailable("503")),
        )
        purged = _stub_the_undo(monkeypatch)

        r = _client().post("/signup/provision", json=_body())

        assert r.status_code == 200
        assert r.json() == {"admit": False, "code": "ConsoleUnavailable"}
        # Task 6336: a refused sign-up leaves no tenant org.
        assert purged == ["acme"]

    def test_a_Console_409_answers_SlugTaken_and_removes_the_tenant_org(
        self, flag_on, monkeypatch
    ):
        """Task 6336 (Fault 2): a Console org of another tenant holds the slug."""
        from acb_auth.console_resolve import ConsoleProvisionSlugTaken

        purged = _stub_the_undo(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionSlugTaken("HTTP 409")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {"admit": False, "code": "SlugTaken"}
        assert purged == ["acme"]

    def test_a_slug_that_had_a_tenant_org_before_is_never_removed(
        self, flag_on, monkeypatch
    ):
        purged = _stub_the_undo(monkeypatch, before="org-id")
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionUnavailable("503")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {"admit": False, "code": "ConsoleUnavailable"}
        assert purged == []

    def test_the_undo_skips_an_org_that_is_not_this_requests(
        self, flag_on, monkeypatch
    ):
        purged = _stub_the_undo(monkeypatch, after="another-org")
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionUnavailable("503")),
        )

        _client().post("/signup/provision", json=_body())

        assert purged == []

    def test_the_happy_path_admits(self, flag_on, monkeypatch):
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "cid", "slug": "acme"}),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.status_code == 200
        assert r.json() == {"admit": True, "code": None, "slug": "acme"}


@pytest.mark.usefixtures("_stub_mirror_writes")
class TestStepOnesTypedRaisesAreTheBackstop:
    """The TOCTOU-safe backstop: a signup that raced its own pre-flight is
    mapped to the SAME codes, never a raw-prose parse.

    ⚠️ **The org_name-on-backstop clarification, ruled by the auditor and
    resolved here.** On ``OwnerBelongsElsewhere``, ``membership_of`` is re-read
    to populate ``org_name`` so the wire shape matches the 0a path; if the
    racing write landed elsewhere (re-read → None), ``org_name`` is OMITTED.
    """

    def test_OwnerBelongsElsewhere_maps_to_AlreadyMember_with_reread_name(
        self, flag_on, monkeypatch
    ):
        """Backstop re-read returns the org → ``org_name`` present.

        ``membership_of`` returns None at 0a (nothing pre-flighted) and the org
        on the backstop re-read — the racing write landed in the caller's own
        org between the two reads.

        Mutation: map ``OwnerBelongsElsewhere`` to ``SlugTaken`` and this goes
        red; drop the backstop re-read and ``org_name`` disappears.
        """
        _forbid_console(monkeypatch)
        calls = {"n": 0}

        async def _membership(_email):
            calls["n"] += 1
            return None if calls["n"] == 1 else ("acme", "Acme Inc")

        monkeypatch.setattr(route, "membership_of", _membership)
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(OwnerBelongsElsewhere("raced")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {
            "admit": False, "code": "AlreadyMember", "org_name": "Acme Inc",
        }

    def test_OwnerBelongsElsewhere_omits_org_name_when_reread_is_None(
        self, flag_on, monkeypatch
    ):
        """The racing write landed ELSEWHERE — re-read is None, so ``org_name``
        is omitted rather than invented."""
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(OwnerBelongsElsewhere("raced")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {"admit": False, "code": "AlreadyMember"}
        assert "org_name" not in r.json()

    def test_SlugOwnedByAnother_maps_to_SlugTaken(self, flag_on, monkeypatch):
        """Mutation: map ``SlugOwnedByAnother`` to ``ConsoleUnavailable`` and
        this goes red."""
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(SlugOwnedByAnother("raced")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {"admit": False, "code": "SlugTaken"}

    def test_any_other_raise_is_ConsoleUnavailable_never_a_false_SlugTaken(
        self, flag_on, monkeypatch
    ):
        """A raise that is NEITHER typed cause is a genuine error → the
        transient code, never a false ``SlugTaken``."""
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(RuntimeError("connection reset")),
        )

        r = _client().post("/signup/provision", json=_body())

        assert r.json() == {"admit": False, "code": "ConsoleUnavailable"}


@pytest.mark.usefixtures("_stub_mirror_writes")
class TestTheShapeClasses:
    """400 for shape violations — R11 body claims and the GST fields."""

    @pytest.mark.parametrize("key", ["email", "org", "deployment_label"])
    def test_a_body_that_asserts_a_tenant_or_identity_is_400(
        self, flag_on, monkeypatch, key
    ):
        """R11, refused on SHAPE before any value is read.

        Mutation: make the route trust ``raw['email']`` for the owner and this
        400 becomes a 200 — the identity would be taken from the body.
        """
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))

        r = _client().post("/signup/provision", json=_body(**{key: "x"}))

        assert r.status_code == 400
        assert r.json()["code"] == "InvalidBody"

    # ── Metorite's rule (D33.4a): the registered state is REQUIRED. ──

    def test_a_missing_registered_state_is_400_MissingState(self, flag_on):
        body = _body()
        del body["registered_state"]
        r = _client().post("/signup/provision", json=body)
        assert r.status_code == 400
        assert r.json()["code"] == "MissingState"

    def test_a_blank_registered_state_is_400_MissingState(self, flag_on):
        r = _client().post("/signup/provision", json=_body(registered_state=""))
        assert r.status_code == 400
        assert r.json()["code"] == "MissingState"

    def test_the_state_is_checked_before_the_GSTIN(self, flag_on):
        """Main's order: a bad GSTIN with no state is ``MissingState``."""
        body = _body(gstin=BAD_GSTIN)
        del body["registered_state"]
        r = _client().post("/signup/provision", json=body)
        assert r.status_code == 400
        assert r.json()["code"] == "MissingState"

    # ── Aroh's setting (task 6341): `SIGNUP_STATE_OPTIONAL=true`. Its form
    # asks only for the company name, so a body without a state provisions,
    # and the state reaches both planes as NULL.

    @pytest.mark.parametrize("state", [None, "", "   "])
    def test_aroh_a_missing_registered_state_provisions_with_NULL_state(
        self, aroh_signup, monkeypatch, _stub_mirror_writes, state
    ):
        capture = self._admits(monkeypatch)
        body = _body()
        if state is None:
            del body["registered_state"]
        else:
            body["registered_state"] = state
        r = _client().post("/signup/provision", json=body)
        assert r.status_code == 200
        assert r.json()["admit"] is True
        assert capture.calls[0][4] is None  # billing_state
        assert r.json().get("code") != "MissingState"

    def test_aroh_the_name_and_slug_alone_provision(
        self, aroh_signup, monkeypatch, _stub_mirror_writes
    ):
        """The one-question form's body: no state, no GSTIN, no team size."""
        from acb_common.settings import get_settings

        capture = self._admits(monkeypatch)
        r = _client().post(
            "/signup/provision", json={"slug": "acme", "display_name": "Acme Inc"}
        )
        assert r.json()["admit"] is True
        slug, name, _email, gstin, state, seats = capture.calls[0]
        assert (slug, name, gstin, state) == ("acme", "Acme Inc", None, None)
        assert seats == get_settings().signup_default_core_seats == 25

    def test_aroh_a_GSTIN_without_a_state_is_still_checked(self, aroh_signup):
        """Optional is not unchecked: a GSTIN that IS sent keeps its gate."""
        body = _body(gstin=BAD_GSTIN)
        del body["registered_state"]
        r = _client().post("/signup/provision", json=body)
        assert r.status_code == 400
        assert r.json()["code"] == "InvalidGstin"

    def test_a_structurally_invalid_gstin_is_400_InvalidGstin(self, flag_on):
        r = _client().post("/signup/provision", json=_body(gstin=BAD_GSTIN))
        assert r.status_code == 400
        assert r.json()["code"] == "InvalidGstin"

    def test_a_valid_gstin_passes_the_shape_check(self, flag_on, monkeypatch):
        """A well-formed GSTIN is NOT a 400 — it reaches the planes."""
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        capture = _CaptureConsole(result={"organization_id": "c", "slug": "acme"})
        monkeypatch.setattr(route, "provision_org_on_console", capture)

        r = _client().post("/signup/provision", json=_body(gstin=VALID_GSTIN))

        assert r.json()["admit"] is True
        assert capture.calls[0][3] == VALID_GSTIN  # gstin threaded through

    # ── The TEAM SIZE gate (2026-09-15) — the Core seats the new org is born
    # with. It exists because the answer used to be ONE, silently: this route
    # never sent `core_seats`, so the Console applied its own default. The
    # founder took that seat and the first colleague they invited was refused at
    # the cap with "ask your admin for an invite" — to the admin who had just
    # invited them.

    def _admits(self, monkeypatch):
        """Stub both planes and return the Console capture."""
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        capture = _CaptureConsole(
            result={"organization_id": "c", "slug": "acme"}
        )
        monkeypatch.setattr(route, "provision_org_on_console", capture)
        return capture

    def test_the_team_size_reaches_the_console_as_core_seats(
        self, flag_on, monkeypatch, _stub_mirror_writes
    ):
        """The whole point: the number the founder gave BUYS that many seats."""
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size=7))

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == 7

    def test_a_body_with_no_team_size_still_provisions_ONE(
        self, flag_on, monkeypatch, _stub_mirror_writes
    ):
        """The old wire shape keeps working, and keeps meaning what it meant.

        A caller that predates the field must not start failing, and must not
        silently start buying seats either. Metorite's default is ONE (D123.3).
        """
        from acb_common.settings import get_settings

        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body())

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == get_settings().signup_default_core_seats == 1

    def test_metorite_keeps_the_cap_of_ten(
        self, flag_on, monkeypatch, _stub_mirror_writes
    ):
        """D123.3: ten is accepted, and eleven is a 400 that names ten."""
        capture = self._admits(monkeypatch)
        assert _client().post(
            "/signup/provision", json=_body(team_size=10)
        ).json()["admit"] is True
        assert capture.calls[0][5] == 10

        r = _client().post("/signup/provision", json=_body(team_size=11))
        assert r.status_code == 400
        assert r.json()["code"] == "InvalidTeamSize"
        assert "between 1 and 10" in r.json()["detail"]

    def test_aroh_a_body_with_no_team_size_provisions_25(
        self, aroh_signup, monkeypatch, _stub_mirror_writes
    ):
        """Aroh's setting (task 6341): its form does not ask the team size, so
        a body without one gets ``SIGNUP_DEFAULT_CORE_SEATS=25``, never one.
        One seat left the first invited colleague refused at the cap."""
        from acb_common.settings import get_settings

        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body())

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == get_settings().signup_default_core_seats == 25

    def test_the_default_seats_follow_the_env(
        self, aroh_signup, monkeypatch, _stub_mirror_writes
    ):
        from acb_common.settings import get_settings

        monkeypatch.setenv("SIGNUP_DEFAULT_CORE_SEATS", "40")
        get_settings.cache_clear()
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body())

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == 40

    def test_aroh_has_no_cap_of_ten(
        self, aroh_signup, monkeypatch, _stub_mirror_writes
    ):
        """Aroh's setting (task 6341): `SIGNUP_MAX_TEAM_SIZE=250`."""
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size=40))

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == 40

    def test_a_digit_STRING_is_accepted(
        self, flag_on, monkeypatch, _stub_mirror_writes
    ):
        """An HTML number input round-trips its value as text through
        ``JSON.stringify`` whenever the form holds it in state as a string, so
        the wire shape must not depend on which of the two the caller sends."""
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size="7"))

        assert r.json()["admit"] is True
        assert capture.calls[0][5] == 7

    @pytest.mark.parametrize(
        "bad",
        [
            0, -1, 11, "11", 9999, "abc", "7.5", 7.5, [], {},
            # Main refused these on the digit count, and Metorite still
            # must (task 6341): the cap is the digits of the max of ten.
            "010", "001",
            # `isdigit()` admits these two and `int()` crashes on the first,
            # which let a shape violation escape as a 500 (review finding).
            "²",
            # An Arabic-Indic 3. `isdecimal()` admits it; a wire integer has
            # one spelling, so the rule is written out as ASCII.
            "٣",
        ],
    )
    def test_a_team_size_outside_the_range_is_400_InvalidTeamSize(
        self, flag_on, bad
    ):
        r = _client().post("/signup/provision", json=_body(team_size=bad))
        assert r.status_code == 400, bad
        assert r.json()["code"] == "InvalidTeamSize", bad

    @pytest.mark.parametrize(
        "bad", [0, 251, "251", 10001, "100000", "²", "0250", "0010", "0001"]
    )
    def test_aroh_a_team_size_over_250_is_400_InvalidTeamSize(
        self, aroh_signup, bad
    ):
        r = _client().post("/signup/provision", json=_body(team_size=bad))
        assert r.status_code == 400, bad
        assert r.json()["code"] == "InvalidTeamSize", bad

    @pytest.mark.parametrize("given,seats", [("010", 10), ("001", 1), ("250", 250)])
    def test_aroh_a_three_digit_string_is_parsed(
        self, aroh_signup, monkeypatch, _stub_mirror_writes, given, seats
    ):
        """Aroh's max is 250, so its digit cap is three (task 6341). "010" is
        ten there, and the same string is a 400 on Metorite."""
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size=given))

        assert r.json()["admit"] is True, given
        assert capture.calls[0][5] == seats

    @pytest.mark.parametrize("blank", ["", "   ", None])
    def test_a_blank_team_size_is_the_DEFAULT_not_a_refusal(
        self, flag_on, monkeypatch, _stub_mirror_writes, blank
    ):
        """All three say "I did not answer", so all three take the default.

        Treating `""` as absent and `"  "` as malformed was one rule with two
        answers (review finding).
        """
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size=blank))

        assert r.status_code == 200
        assert r.json()["admit"] is True
        from acb_common.settings import get_settings

        assert capture.calls[0][5] == get_settings().signup_default_core_seats == 1

    def test_a_JSON_true_is_refused_rather_than_read_as_ONE(self, flag_on):
        """``isinstance(True, int)`` is True in Python.

        Without the explicit bool arm, a JSON ``true`` would provision an
        organization with one seat and no complaint — a caller who sent
        nonsense and got a working org is a caller who never learns.
        """
        r = _client().post("/signup/provision", json=_body(team_size=True))
        assert r.status_code == 400
        assert r.json()["code"] == "InvalidTeamSize"

    def test_a_bad_team_size_touches_NEITHER_plane(self, flag_on, monkeypatch):
        """Refused on SHAPE, before step 0/1/2 — so a bad number can never
        leave a tenant organization behind for a signup that did not complete.
        """
        called: list[str] = []

        async def _never(*a, **k):
            called.append("provisioned")
            return "org-id"

        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(route, "provision_local_organization", _never)

        r = _client().post("/signup/provision", json=_body(team_size=0))

        assert r.status_code == 400
        assert called == []

    def test_metorite_keeps_its_defaults(self):
        """D123.3 and D33.4a are the field defaults: ten, one, and a required
        state. `SignUpForm.tsx` mirrors the ten. Reads the field defaults, so
        an env of the box does not change the answer."""
        from acb_common.settings import Settings

        fields = Settings.model_fields
        assert fields["signup_max_team_size"].default == 10
        assert fields["signup_default_core_seats"].default == 1
        assert fields["signup_state_optional"].default is False

    def test_the_ceiling_is_the_bound_of_both_settings(self):
        """The route's ceiling and the `le` of each setting are one number."""
        from acb_common.settings import Settings

        for name in ("signup_max_team_size", "signup_default_core_seats"):
            bounds = {
                type(m).__name__: m
                for m in Settings.model_fields[name].metadata
            }
            assert bounds["Ge"].ge == 1, name
            assert bounds["Le"].le == route.TEAM_SIZE_CEILING == 250, name

    def test_default_seats_above_the_max_fail_at_start(self):
        """25 seats with Metorite's cap of ten is a bad box, refused at start."""
        from acb_common.settings import Settings
        from pydantic import ValidationError

        with pytest.raises(ValidationError, match="SIGNUP_DEFAULT_CORE_SEATS"):
            Settings(signup_default_core_seats=25, signup_max_team_size=10)
        ok = Settings(signup_default_core_seats=25, signup_max_team_size=250)
        assert (ok.signup_default_core_seats, ok.signup_max_team_size) == (25, 250)

    @pytest.mark.parametrize("edge", [250, "250"])
    def test_aroh_the_bound_itself_is_accepted(
        self, aroh_signup, monkeypatch, _stub_mirror_writes, edge
    ):
        capture = self._admits(monkeypatch)

        r = _client().post("/signup/provision", json=_body(team_size=edge))

        assert r.status_code == 200
        assert capture.calls[0][5] == 250

    # ── The slug SHAPE gate (P2 repair) — a missing/blank/whitespace or
    # non-DNS-label-safe slug is a 400 shape refusal, never the transient
    # ``ConsoleUnavailable`` and never a 200 admit. The join key is refused at
    # the route before either plane is touched; the happy path is unchanged.

    def test_a_missing_slug_is_400_MissingSlug_not_ConsoleUnavailable(
        self, flag_on, monkeypatch
    ):
        """Red-first: with the blank-slug check removed, an absent slug reaches
        ``provision_local_organization("")`` — 179's generic ``P0001`` (stood in
        here by a bare raise) → the broad step-1 ``except`` → a FALSE
        ``ConsoleUnavailable``, a permanent shape error told to retry. The 400 is
        the mirror of ``MissingState``.

        Mutation: delete the blank-slug check and this returns
        ``ConsoleUnavailable`` (200), not the 400.
        """
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        # Stand-in for migration 179's generic P0001 on an empty slug.
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(RuntimeError("slug is required")),
        )
        body = _body()
        del body["slug"]

        r = _client().post("/signup/provision", json=body)

        assert r.status_code == 400
        assert r.json()["code"] == "MissingSlug"

    @pytest.mark.parametrize("blank", ["", "   ", "\t"])
    def test_a_blank_or_whitespace_slug_is_400_MissingSlug(
        self, flag_on, monkeypatch, blank
    ):
        """A whitespace-only slug is ``.strip()``-ed to empty and refused the
        same way as a missing one — the same red as the missing-slug case."""
        _forbid_console(monkeypatch)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization",
            _araise(RuntimeError("slug is required")),
        )

        r = _client().post("/signup/provision", json=_body(slug=blank))

        assert r.status_code == 400
        assert r.json()["code"] == "MissingSlug"

    @pytest.mark.parametrize("bad", ["a b", "UPPER", "-lead", "trail-"])
    def test_a_badly_formatted_slug_is_400_InvalidSlug_not_an_admit(
        self, flag_on, monkeypatch, bad
    ):
        """A non-DNS-label-safe slug is refused at the route BEFORE the join key
        reaches either plane. ``"a b"`` (internal space) is the review's noted
        unvalidated-join-key case; ``"UPPER"``/``"-lead"``/``"trail-"`` cover the
        charset, leading- and trailing-hyphen rules of the ``fullmatch`` regex.

        Red-first / mutation: with the format check removed these pass the
        pre-flight and 200-admit (writing e.g. a spaced slug into the cross-plane
        join key). Green: 400 ``InvalidSlug``.
        """
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "c", "slug": bad}),
        )

        r = _client().post("/signup/provision", json=_body(slug=bad))

        assert r.status_code == 400
        assert r.json()["code"] == "InvalidSlug"

    def test_a_valid_slug_passes_the_shape_check(self, flag_on, monkeypatch):
        """A well-formed slug is NOT a 400 — it reaches the planes and admits
        (the happy path is unchanged by the shape gate)."""
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "c", "slug": "acme-2"}),
        )

        r = _client().post("/signup/provision", json=_body(slug="acme-2"))

        assert r.status_code == 200
        assert r.json()["admit"] is True


@pytest.mark.usefixtures("_stub_mirror_writes")
class TestTheReservedLabels:
    """done-when 4a — a slug that names a PLATFORM hostname is 400 ``ReservedSlug``.

    WS-29 MT-1f owner ruling B7 (2026-08-24), and a **live-defect fix**: before
    this gate, ``_SLUG_RE`` admitted ``api``, ``app`` and ``www``, so a self-serve
    customer could register the slug naming this gateway's own hostname through a
    public form. The refusal is NOT gated by ``SUBDOMAIN_WORKSPACE_ENABLED`` —
    the hazard predates the wildcard and does not wait for it.

    Hermetic on purpose (the shape classes' layer): the subject is the mapping,
    and the fakes below would provision an organization if the gate were absent —
    which is exactly what makes the red-first version fail loudly rather than
    quietly.
    """

    @pytest.fixture
    def _would_provision(self, monkeypatch):
        """Fakes that ADMIT. With the reserved gate removed each case below
        200-admits and writes ``api``/``app``/``www`` into the cross-plane join
        key — the measured red-first state."""
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(
            route, "provision_local_organization", _areturn("org-id")
        )
        return monkeypatch

    @pytest.mark.parametrize("slug", sorted(route._RESERVED_SLUGS))
    def test_every_reserved_label_is_400_ReservedSlug(
        self, flag_on, _would_provision, slug
    ):
        # Parametrised over the SET, not a hand-picked few: a label added to the
        # frozenset without being wired cannot pass by being forgotten here.
        _forbid_console(_would_provision)

        r = _client().post("/signup/provision", json=_body(slug=slug))

        assert r.status_code == 400
        assert r.json()["code"] == "ReservedSlug"

    def test_the_live_defect_case_by_name(self, flag_on, _would_provision):
        """``api`` — the one that would collide with the gateway's own host."""
        _forbid_console(_would_provision)

        r = _client().post("/signup/provision", json=_body(slug="api"))

        assert r.status_code == 400
        assert r.json()["code"] == "ReservedSlug"

    def test_neither_plane_is_touched(self, flag_on, monkeypatch):
        """The refusal lands BEFORE step 0/1/2, so nothing is created anywhere —
        the same ordering property the other shape classes have."""
        reached: list[str] = []

        async def _tenant(*_a, **_k):
            reached.append("tenant")
            return "org-id"

        async def _console(*_a, **_k):
            reached.append("console")
            return {"organization_id": "c"}

        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(route, "provision_local_organization", _tenant)
        monkeypatch.setattr(route, "provision_org_on_console", _console)

        r = _client().post("/signup/provision", json=_body(slug="app"))

        assert r.status_code == 400
        assert reached == []

    def test_a_reserved_label_is_NOT_reported_as_malformed(
        self, flag_on, _would_provision
    ):
        """``ReservedSlug`` and ``InvalidSlug`` are two causes and two codes.

        A reserved label is perfectly well-formed; telling the customer to fix
        the charset sends them to correct a thing that is not wrong. The
        ordering (shape check FIRST, reserved check second) is what keeps the
        two apart, so this asserts the pair in both directions.
        """
        _forbid_console(_would_provision)
        c = _client()

        assert c.post(
            "/signup/provision", json=_body(slug="api")
        ).json()["code"] == "ReservedSlug"
        assert c.post(
            "/signup/provision", json=_body(slug="a b")
        ).json()["code"] == "InvalidSlug"

    def test_a_slug_merely_CONTAINING_a_reserved_label_is_fine(
        self, flag_on, _would_provision
    ):
        """The set is matched WHOLE, never as a substring — ``apixel`` and
        ``my-app`` are ordinary customer names and refusing them would be a
        namespace grab, not a safety property."""
        _would_provision.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "c", "slug": "apixel"}),
        )

        r = _client().post("/signup/provision", json=_body(slug="apixel"))

        assert r.status_code == 200
        assert r.json()["admit"] is True

    def test_the_refusal_names_no_organization(self, flag_on, _would_provision):
        """Unlike ``SlugTaken``, this refusal is about a STATIC platform rule —
        so it may be said out loud, and it must not acquire an org-shaped field
        on the way (`org_name` is `AlreadyMember`'s alone)."""
        _forbid_console(_would_provision)

        body = _client().post(
            "/signup/provision", json=_body(slug="console")
        ).json()

        assert set(body) == {"code", "detail"}
        assert "org" not in body


@pytest.mark.usefixtures("_stub_mirror_writes")
class TestThePosture:
    def test_an_anonymous_caller_never_reaches_the_handler(self, flag_on):
        r = _client(ANON).post("/signup/provision", json=_body())
        assert r.status_code == 401

    def test_the_owner_is_the_session_email_never_the_body(
        self, flag_on, monkeypatch
    ):
        """R11: the owner threaded to the tenant plane is the SESSION email.

        Mutation: source the owner from ``raw['email']`` (were it not refused at
        400) and this assertion goes red.
        """
        seen = {}

        async def _provision(slug, display_name=None, *, owner_email=None):
            seen["owner"] = owner_email
            return "org-id"

        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))
        monkeypatch.setattr(route, "provision_local_organization", _provision)
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "c", "slug": "acme"}),
        )

        _client(_person("owner@self.example")).post(
            "/signup/provision", json=_body()
        )

        assert seen["owner"] == "owner@self.example"


# ══ The Console-provision CLIENT — shape of the outbound request (no DB) ══════

class TestTheConsoleProvisionClient:
    """``console_resolve.provision_org_on_console`` — the ONE Console client.

    Driven with an ``httpx.MockTransport`` so the request it BUILDS is the
    subject: the deployment-key arm (no ``deployment_label``), the GST fields
    threaded, the bearer, and the transient-failure classification.
    """

    @pytest.fixture
    def wired(self, monkeypatch):
        from acb_common.settings import get_settings

        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "https://console.invalid")
        monkeypatch.setenv(
            "CUSTOMER_CONSOLE_DEPLOYMENT_KEY", "cc_depl_fixture_secret"
        )
        get_settings.cache_clear()
        yield
        get_settings.cache_clear()

    def _mock(self, monkeypatch, handler):
        def _new_client():
            return httpx.AsyncClient(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(
            "acb_auth.console_resolve._new_http_client", _new_client
        )

    async def test_it_posts_the_deployment_key_arm_with_no_deployment_label(
        self, wired, monkeypatch
    ):
        from acb_auth.console_resolve import provision_org_on_console

        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("authorization")
            import json as _json
            seen["body"] = _json.loads(request.content)
            return httpx.Response(200, json={"organization_id": "c", "slug": "s"})

        self._mock(monkeypatch, handler)

        out = await provision_org_on_console(
            "acme", "Acme Inc", "o@acme.example",
            gstin=VALID_GSTIN, billing_state=STATE,
        )

        assert out == {"organization_id": "c", "slug": "s"}
        assert seen["url"].endswith("/orgs/provision")
        assert seen["auth"] == "Bearer cc_depl_fixture_secret"
        assert seen["body"] == {
            "slug": "acme", "name": "Acme Inc", "owner_email": "o@acme.example",
            "gstin": VALID_GSTIN, "billing_state": STATE,
        }
        # R11 — the key IS the deployment, so the body never names one.
        assert "deployment_label" not in seen["body"]

    async def test_a_5xx_becomes_ConsoleProvisionUnavailable(
        self, wired, monkeypatch
    ):
        from acb_auth.console_resolve import provision_org_on_console

        self._mock(monkeypatch, lambda req: httpx.Response(503))
        with pytest.raises(ConsoleProvisionUnavailable):
            await provision_org_on_console("s", "N", "o@x.example")

    async def test_a_409_becomes_ConsoleProvisionSlugTaken(
        self, wired, monkeypatch
    ):
        """Task 6336: another org holds the slug. Permanent, never transient."""
        from acb_auth.console_resolve import (
            ConsoleProvisionRefused,
            ConsoleProvisionSlugTaken,
            provision_org_on_console,
        )

        self._mock(monkeypatch, lambda req: httpx.Response(409, json={"detail": "slug unavailable"}))
        with pytest.raises(ConsoleProvisionSlugTaken) as caught:
            await provision_org_on_console("s", "N", "o@x.example")
        assert isinstance(caught.value, ConsoleProvisionRefused)

    async def test_a_network_error_becomes_ConsoleProvisionUnavailable(
        self, wired, monkeypatch
    ):
        from acb_auth.console_resolve import provision_org_on_console

        def handler(_req):
            raise httpx.ConnectError("refused")
        self._mock(monkeypatch, handler)
        with pytest.raises(ConsoleProvisionUnavailable):
            await provision_org_on_console("s", "N", "o@x.example")

    async def test_an_unwired_box_raises_without_a_hop(self, monkeypatch):
        """No URL/key ⇒ ``ConsoleProvisionUnavailable`` with no HTTP call."""
        from acb_auth.console_resolve import provision_org_on_console
        from acb_common.settings import get_settings

        monkeypatch.delenv("CUSTOMER_CONSOLE_URL", raising=False)
        monkeypatch.delenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", raising=False)
        get_settings.cache_clear()

        def _boom():
            raise AssertionError("no client should be built when unwired")
        monkeypatch.setattr(
            "acb_auth.console_resolve._new_http_client", _boom
        )
        try:
            with pytest.raises(ConsoleProvisionUnavailable):
                await provision_org_on_console("s", "N", "o@x.example")
        finally:
            get_settings.cache_clear()


# ══ done-when 3 · the two-org classification on the TENANT plane (R8) ═════════

@pytest.fixture(scope="module")
def tenant_db():
    if not _TENANT_URL:
        yield None
        return
    eng = create_engine(_TENANT_URL, future=True)
    yield eng
    eng.dispose()


def _owner_emails(conn, slug: str) -> set[str]:
    return {
        row[0]
        for row in conn.execute(
            text(
                "SELECT u.email FROM user_role ur "
                "  JOIN org_role r ON r.id = ur.role_id AND r.slug = 'owner' "
                "  JOIN app_user u ON u.id = ur.user_id "
                "  JOIN organization o ON o.id = r.organization_id "
                " WHERE o.slug = :s"
            ),
            {"s": slug},
        )
    }


def _app_user_count(conn, email: str) -> int:
    return conn.execute(
        text("SELECT count(*) FROM app_user WHERE lower(email) = :e"),
        {"e": email.lower()},
    ).scalar_one()


def _people_count(conn, email: str) -> int:
    """The founder's directory row (migration 206's trigger on ``app_user``)."""
    return conn.execute(
        text("SELECT count(*) FROM people WHERE lower(email) = :e"),
        {"e": email.lower()},
    ).scalar_one()


def _org_count(conn, slug: str) -> int:
    return conn.execute(
        text("SELECT count(*) FROM organization WHERE slug = :s"),
        {"s": slug},
    ).scalar_one()


class _Req:
    """The one thing ``provision_signup`` reads off the request: ``json()``."""

    def __init__(self, body: dict):
        self._body = body

    async def json(self):
        return self._body


@_TENANT_GATE
class TestTheTwoOrgClassification:
    """done-when 3: ``AlreadyMember`` names only the caller's OWN org;
    ``SlugTaken`` names nothing; neither leaks third-party existence.

    Driven through the route handler against the real tenant ladder — the
    reads (``membership_of`` / ``org_owner_of``) run against the schema the
    ladder produces, which no fake can answer for.
    """

    async def test_own_membership_is_AlreadyMember_and_a_stranger_gets_SlugTaken(
        self, tenant_db, flag_on, monkeypatch
    ):
        # The Console must NEVER be reached — both refusals classify on the
        # tenant plane before any write.
        async def _boom(*_a, **_k):
            raise AssertionError("Console reached on a pre-flight refusal")
        monkeypatch.setattr(route, "provision_org_on_console", _boom)

        slug = f"cp2c3-{uuid.uuid4().hex[:8]}"
        alice = f"alice-{uuid.uuid4().hex[:8]}@a.example"
        carol = f"carol-{uuid.uuid4().hex[:8]}@c.example"

        async with tenant_engine_scope(_TENANT_URL):
            from acb_common.provisioning import provision_local_organization

            await provision_local_organization(slug, "Acme Inc", alice)

            # A — alice is already a member: names her OWN org, nothing else.
            own = await route.provision_signup(
                _Req({"slug": slug, "display_name": "Whatever",
                      "registered_state": STATE}),
                _person(alice),
            )
            # C — a stranger requests alice's slug: SlugTaken, naming nothing.
            stranger = await route.provision_signup(
                _Req({"slug": slug, "display_name": "Mine",
                      "registered_state": STATE}),
                _person(carol),
            )

        assert own == {
            "admit": False, "code": "AlreadyMember", "org_name": "Acme Inc",
        }
        assert stranger == {"admit": False, "code": "SlugTaken"}

        with tenant_db.connect() as c:
            # Nothing was written for the stranger — the pre-flight caught it.
            assert _owner_emails(c, slug) == {alice}
            assert _app_user_count(c, carol) == 0


@_TENANT_GATE
class TestTheStepOneBackstopWritesNothing:
    """done-when 5(b): a PERMANENT refusal leaves nothing on the tenant plane.

    Forces slice 7's typed raise on step 1 by monkeypatching the pre-flight
    read to ``None`` — the deterministic stand-in for the TOCTOU race the
    backstop exists for — and asserts the refused act wrote nothing.
    Parametrised over BOTH directions.
    """

    async def test_slug_owned_by_another_refuses_and_writes_nothing(
        self, tenant_db, flag_on, monkeypatch
    ):
        async def _boom(*_a, **_k):
            raise AssertionError("Console reached on a permanent refusal")
        monkeypatch.setattr(route, "provision_org_on_console", _boom)
        # Pre-flight MISSES (race); step 1's real guard is the backstop.
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))

        slug = f"cp2c5a-{uuid.uuid4().hex[:8]}"
        alice = f"alice-{uuid.uuid4().hex[:8]}@a.example"
        carol = f"carol-{uuid.uuid4().hex[:8]}@c.example"

        async with tenant_engine_scope(_TENANT_URL):
            from acb_common.provisioning import provision_local_organization

            await provision_local_organization(slug, "Acme Inc", alice)
            out = await route.provision_signup(
                _Req({"slug": slug, "display_name": "Mine",
                      "registered_state": STATE}),
                _person(carol),
            )

        assert out == {"admit": False, "code": "SlugTaken"}
        with tenant_db.connect() as c:
            assert _owner_emails(c, slug) == {alice}   # unchanged
            assert _app_user_count(c, carol) == 0      # no new tenant owner

    async def test_email_elsewhere_refuses_and_the_new_org_is_rolled_back(
        self, tenant_db, flag_on, monkeypatch
    ):
        async def _boom(*_a, **_k):
            raise AssertionError("Console reached on a permanent refusal")
        monkeypatch.setattr(route, "provision_org_on_console", _boom)
        monkeypatch.setattr(route, "membership_of", _areturn(None))
        monkeypatch.setattr(route, "org_owner_of", _areturn(None))

        home = f"cp2c5b-home-{uuid.uuid4().hex[:8]}"
        newco = f"cp2c5b-new-{uuid.uuid4().hex[:8]}"
        bob = f"bob-{uuid.uuid4().hex[:8]}@b.example"

        async with tenant_engine_scope(_TENANT_URL):
            from acb_common.provisioning import provision_local_organization

            await provision_local_organization(home, "Bob Home", bob)
            out = await route.provision_signup(
                _Req({"slug": newco, "display_name": "New Co",
                      "registered_state": STATE}),
                _person(bob),
            )

        assert out["code"] == "AlreadyMember"
        with tenant_db.connect() as c:
            assert _org_count(c, newco) == 0           # rolled back
            assert _owner_emails(c, home) == {bob}     # still only his home


@_TENANT_GATE
class TestTheFounderResolvesFresh:
    """OB-0b (owner report 2026-11-01, ``specs/onboarding.md`` §2 row 2).

    The route's own auth check resolves the person BEFORE step 1, when they
    have no ``app_user`` row, and ``resolve_access`` caches that refusal for
    60 s. The founder's first ``/auth/me`` after the redirect then read the
    stale refusal: no features, not an admin, and My Day said "Nothing is
    enabled for your account yet".

    Mutation, seen to fail first: delete the ``invalidate_access(email)`` call
    in ``provision_signup``, and ``after.is_active`` is False.
    """

    async def test_the_owner_resolves_with_access_within_the_cache_ttl(
        self, tenant_db, flag_on, monkeypatch
    ):
        from acb_auth.access import invalidate, resolve_access

        monkeypatch.setattr(
            route, "provision_org_on_console",
            _areturn({"organization_id": "cid", "slug": "x"}),
        )
        slug = f"ob0b-{uuid.uuid4().hex[:8]}"
        dana = f"dana-{uuid.uuid4().hex[:8]}@d.example"
        invalidate(dana)

        async with tenant_engine_scope(_TENANT_URL):
            # What `get_current_user` does for the signup request itself.
            before = await resolve_access(dana)
            out = await route.provision_signup(
                _Req({"slug": slug, "display_name": "Dana Co",
                      "registered_state": STATE}),
                _person(dana),
            )
            # The founder's next `/auth/me`, well inside the 60 s TTL.
            after = await resolve_access(dana)

        assert before.is_active is False
        assert out["admit"] is True
        assert after.is_active is True
        assert "owner" in after.roles
        assert after.has("feature:projects")


@_TENANT_GATE
class TestTheTenantPlaneConverges:
    """done-when 5(a), tenant half, as task 6336 changed it.

    A refused step 2 leaves NO tenant org (Fault 2): a tenant org that the
    Console did not confirm can share its slug with a Console org of another
    tenant. The founder resubmits, and both planes are idempotent on the slug.
    """

    async def _signup(self, slug: str, email: str) -> dict:
        return await route.provision_signup(
            _Req({"slug": slug, "display_name": "Carol Co",
                  "registered_state": STATE}),
            _person(email),
        )

    async def test_a_transient_console_failure_leaves_no_tenant_org_and_converges(
        self, tenant_db, flag_on, monkeypatch
    ):
        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionUnavailable("503")),
        )
        slug = f"cp2c5conv-{uuid.uuid4().hex[:8]}"
        carol = f"carol-{uuid.uuid4().hex[:8]}@c.example"

        async with tenant_engine_scope(_TENANT_URL):
            out = await self._signup(slug, carol)
            assert out == {"admit": False, "code": "ConsoleUnavailable"}
            with tenant_db.connect() as c:
                assert _org_count(c, slug) == 0
                assert _app_user_count(c, carol) == 0
                assert _people_count(c, carol) == 0

            # Resubmit with the Console back: one org, one owner.
            monkeypatch.setattr(
                route, "provision_org_on_console",
                _areturn({"organization_id": "cid", "slug": slug}),
            )
            again = await self._signup(slug, carol)

        assert again["admit"] is True
        with tenant_db.connect() as c:
            assert _org_count(c, slug) == 1
            assert _owner_emails(c, slug) == {carol}
            # The directory row exists after a success, so the zero below
            # (and in the 409 case) is a removal, not a row never written.
            assert _people_count(c, carol) == 1

    async def test_a_console_409_answers_SlugTaken_and_leaves_no_tenant_org(
        self, tenant_db, flag_on, monkeypatch
    ):
        """The slug is a Console org of another tenant (task 6336, Fault 2)."""
        from acb_auth.console_resolve import ConsoleProvisionSlugTaken

        monkeypatch.setattr(
            route, "provision_org_on_console",
            _araise(ConsoleProvisionSlugTaken("HTTP 409")),
        )
        slug = f"cp2c5taken-{uuid.uuid4().hex[:8]}"
        erin = f"erin-{uuid.uuid4().hex[:8]}@e.example"

        async with tenant_engine_scope(_TENANT_URL):
            out = await self._signup(slug, erin)

        assert out == {"admit": False, "code": "SlugTaken"}
        with tenant_db.connect() as c:
            assert _org_count(c, slug) == 0
            assert _app_user_count(c, erin) == 0
            assert _people_count(c, erin) == 0


# ══ The Console ladder — GST landing + Console-plane idempotence (R8) ═════════

@pytest.fixture(scope="module")
def console_db():
    if not _CONSOLE_URL:
        yield None
        return
    eng = create_engine(_CONSOLE_URL, future=True)
    with eng.begin() as conn:
        apply_console_ladder(conn)
    yield eng
    eng.dispose()


@pytest.fixture
def console_client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "op-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def wide_key(console_db):
    """A ``{resolve, provision}`` deployment key on a fresh box (fixture-only)."""
    from customer_console import auth

    label = f"cp2c-{uuid.uuid4().hex[:8]}"
    with console_db.begin() as c:
        dep = ensure_deployment(c, label=label)
        token = mint_deployment_key(
            c, deployment_id=dep,
            capabilities=[auth.RESOLVE_CAPABILITY, auth.PROVISION_CAPABILITY],
        )
    return {"label": label, "deployment_id": dep, "token": token}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _console_org(console_db, slug: str) -> dict | None:
    with console_db.begin() as c:
        row = c.execute(
            text("SELECT gstin, billing_state FROM organization "
                 " WHERE slug = :s"),
            {"s": slug},
        ).mappings().first()
    return dict(row) if row else None


def _console_owner_emails(console_db, slug: str) -> list[str]:
    with console_db.begin() as c:
        return sorted(
            r[0]
            for r in c.execute(
                text(
                    "SELECT i.email FROM org_membership m "
                    "  JOIN organization o ON o.id = m.organization_id "
                    "  JOIN user_identity i ON i.id = m.user_identity_id "
                    " WHERE o.slug = :s AND m.role = 'owner'"
                ),
                {"s": slug},
            )
        )


@_CONSOLE_GATE
class TestGstLandsOnTheConsoleOrgRow:
    """done-when 4, Console half: the GST fields the client sends LAND on the
    Console org row (R8, the deployment-key arm on the real ladder)."""

    def test_gstin_and_billing_state_land_on_the_org_row(
        self, console_client, console_db, wide_key
    ):
        slug = f"gst-{uuid.uuid4().hex[:8]}"
        r = console_client.post(
            "/orgs/provision", headers=_bearer(wide_key["token"]),
            json={"slug": slug, "name": "GST Co",
                  "owner_email": f"o@{slug}.example",
                  "gstin": VALID_GSTIN, "billing_state": STATE},
        )
        assert r.status_code == 200, r.text
        assert _console_org(console_db, slug) == {
            "gstin": VALID_GSTIN, "billing_state": STATE,
        }


@_CONSOLE_GATE
class TestTheConsolePlaneConverges:
    """done-when 5(a), Console half: the deployment-key arm is idempotent on
    the slug — a resubmit converges to one org / one owner."""

    def test_reprovisioning_the_same_slug_converges_to_one_org_one_owner(
        self, console_client, console_db, wide_key
    ):
        slug = f"conv-{uuid.uuid4().hex[:8]}"
        owner = f"o@{slug}.example"
        body = {"slug": slug, "name": "Conv Co", "owner_email": owner}

        first = console_client.post(
            "/orgs/provision", headers=_bearer(wide_key["token"]), json=body)
        second = console_client.post(
            "/orgs/provision", headers=_bearer(wide_key["token"]), json=body)

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        with console_db.begin() as c:
            assert c.execute(
                text("SELECT count(*) FROM organization WHERE slug = :s"),
                {"s": slug},
            ).scalar_one() == 1
        assert _console_owner_emails(console_db, slug) == [owner]
