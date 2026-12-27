"""A signed-in person in no organization gets ONE final answer (task 6025).

Production, 2026-12-10, 04:06 to 04:21 UTC. One person signed in with an
address that the identity provider knows and that has no member row. No tenant
binds for that person, so ``POST /agent/run/stream`` answered 503 ("try again
in a moment") 269 times, and ``PUT /auth/me/shell`` answered 503 276 times. A
503 says "this passes". This state does not pass.

The fence, on the REAL app and through the REAL auth dependency:

* 403 with the machine reason ``no_membership``, on the run doors, on the
  shell layout, and on each route that answers 503 for a caught
  ``TenantUnbound`` (``gateway.main._http_refusal``).
* A true outage keeps its 503: a directory that could not be read, and a
  database fault for a member who HAS an organization.
* ``GET /auth/me`` names the state, so the workbench shows its one screen, and
  it never names it for a failed read.

Each 403 case fails on the code before the fix, where the answer is 503.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("fastapi")

import acb_auth.access as access_mod
import acb_auth.deps as deps
from acb_auth import UserContext
from acb_auth.permissions import NO_ACCESS, build_access
from acb_auth.roles import UserRole
from acb_common.db import TenantUnbound
from fastapi.testclient import TestClient
from gateway import membership
from gateway.routes import agent
from gateway.routes.admin import me

_TOKEN = "t-6025-internal"
_STRANGER = "stranger@nowhere.example"
_ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_HEADERS = {"Authorization": f"Bearer {_TOKEN}", "X-User-Email": _STRANGER}

_RUN = {
    "agent": "orchestrator",
    "thread_id": "t-6025",
    "payload": {"mode": "chat", "message": "hello", "messages": []},
}
_MARK = {"chat_first_message_at": "2026-12-10T04:06:00Z"}

#: The run doors, the shell layout, and three routes that catch each fault.
#: Each one answered 503.
_DOORS = [
    ("POST", "/agent/run/stream", _RUN),
    ("POST", "/agent/run", _RUN),
    ("POST", "/agent/run/async", _RUN),
    ("GET", "/auth/me/shell", None),
    ("PUT", "/auth/me/shell", _MARK),
    ("GET", "/auth/me/zone", None),
    ("GET", "/settings/number-system", None),
    ("GET", "/shell/feed/prefs", None),
]


@pytest.fixture(autouse=True)
def _reset_identity_flag():
    """The ContextVar outlives one test inside a worker."""
    token = access_mod._identity_read_failed.set(False)
    fact = access_mod._identity_no_org.set(None)
    yield
    access_mod._identity_no_org.reset(fact)
    access_mod._identity_read_failed.reset(token)


@pytest.fixture
def identity(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What the directory answers. The default is "nobody matched"."""
    seen: dict[str, Any] = {"org": None, "failed": False, "access": NO_ACCESS}

    async def _identity(_email: str | None) -> tuple[str | None, str | None]:
        access_mod._identity_read_failed.set(seen["failed"])
        return ("u-1", seen["org"]) if seen["org"] else (None, None)

    async def _access(_email: str | None, **_kw: Any) -> Any:
        return seen["access"]

    monkeypatch.setattr(deps, "_get_internal_token", lambda: _TOKEN)
    monkeypatch.setattr(deps, "resolve_identity", _identity)
    monkeypatch.setattr(deps, "resolve_access", _access)
    monkeypatch.setattr(me, "_agent_names", lambda: [])

    async def _may_run(*_a: Any, **_k: Any) -> None:
        return None

    # The agent gate stands before the room in two of the doors. It answers
    # 403 too, so it must not answer for the room here.
    monkeypatch.setattr(agent, "assert_can_run_agent_in_session", _may_run)
    monkeypatch.setattr(agent, "_resolve_agent_for_run", lambda name, *_a, **_k: name)
    return seen


@pytest.fixture
def client(identity: dict[str, Any]) -> TestClient:
    from gateway.main import app

    return TestClient(app, raise_server_exceptions=False)


def _call(client: TestClient, method: str, path: str, body: Any) -> Any:
    return client.request(method, path, json=body, headers=_HEADERS)


_IDS = [f"{m} {p}" for m, p, _b in _DOORS]


class TestAPersonInNoOrganization:
    @pytest.mark.parametrize(("method", "path", "body"), _DOORS, ids=_IDS)
    def test_the_answer_is_final(self, client, method, path, body) -> None:
        r = _call(client, method, path, body)
        assert r.status_code == 403, r.text
        assert r.json()["code"] == "no_membership"
        # Nothing invites a retry.
        assert "retry-after" not in r.headers
        assert "x-refusal" not in r.headers
        assert "try again" not in r.text.lower()

    @pytest.mark.parametrize(("method", "path", "body"), _DOORS, ids=_IDS)
    def test_it_names_no_one(self, client, method, path, body) -> None:
        text = _call(client, method, path, body).text
        assert "@" not in text

    def test_it_never_binds_a_tenant(self, client, monkeypatch) -> None:
        bound: list[str] = []
        monkeypatch.setattr(deps, "bind_tenant", bound.append)
        _call(client, "POST", "/agent/run/stream", _RUN)
        assert bound == []


class TestAnOutageKeepsIts503:
    @pytest.mark.parametrize(("method", "path", "body"), _DOORS, ids=_IDS)
    def test_the_directory_could_not_be_read(
        self, client, identity, method, path, body,
    ) -> None:
        identity["failed"] = True
        r = _call(client, method, path, body)
        assert r.status_code == 503, r.text
        assert r.json()["code"] == "identity_unavailable"
        assert r.headers.get("retry-after") == "2"

    def test_the_room_of_a_member_could_not_be_read(
        self, client, identity, monkeypatch,
    ) -> None:
        from gateway import rooms

        def _boom(*_a: Any) -> None:
            raise RuntimeError("pool")

        identity["org"] = _ORG
        monkeypatch.setattr(rooms, "_load_room", _boom)
        r = _call(client, "POST", "/agent/run/stream", _RUN)
        assert r.status_code == 503, r.text
        assert r.headers.get("x-refusal") == "room_check"

    @pytest.mark.parametrize(
        ("method", "body"), [("GET", None), ("PUT", _MARK)], ids=["GET", "PUT"],
    )
    def test_the_layout_of_a_member_could_not_be_read(
        self, client, identity, monkeypatch, method, body,
    ) -> None:
        @asynccontextmanager
        async def _boom(_org: Any = None):
            raise RuntimeError("pool")
            yield  # pragma: no cover

        identity["org"] = _ORG
        monkeypatch.setattr(me, "_tenant_session", _boom)
        r = _call(client, method, "/auth/me/shell", body)
        assert r.status_code == 503, r.text


#: The routes that catch each fault. The run doors take the organization as a
#: value, so a lost bind does not reach them.
_CAUGHT = [d for d in _DOORS if not d[1].startswith("/agent/")]


class TestAMemberIsNeverAStranger:
    """A bug of ours that forgets to bind the tenant of a REAL member.

    ``resolve_identity`` names their organization, and nothing binds it. The
    route sees the same ``TenantUnbound`` as for a person in no organization.
    Only the fact of the identity read tells the two apart.
    """

    @pytest.fixture
    def member(self, identity, monkeypatch) -> list[str]:
        import gateway.main as gw_main

        identity["org"] = _ORG
        identity["access"] = build_access(["feature:chat"], roles=["member"])
        monkeypatch.setattr(deps, "bind_tenant", lambda *_a: None)
        lost: list[str] = []
        monkeypatch.setattr(
            gw_main, "_log_lost_tenant", lambda r: lost.append(r.url.path))
        return lost

    @pytest.mark.parametrize(
        ("method", "path", "body"), _CAUGHT, ids=[f"{m} {p}" for m, p, _b in _CAUGHT])
    def test_it_is_our_503_and_one_line_in_the_log(
        self, client, member, method, path, body,
    ) -> None:
        r = _call(client, method, path, body)
        assert r.status_code == 503, r.text
        assert "no_membership" not in r.text
        assert "not a member" not in r.text
        assert member == [path]

    def test_the_workbench_keeps_their_app(self, client, member) -> None:
        body = client.get("/auth/me", headers=_HEADERS).json()
        assert body["no_membership"] is False

    @pytest.mark.parametrize(
        ("method", "path", "body"), _CAUGHT, ids=[f"{m} {p}" for m, p, _b in _CAUGHT])
    def test_a_person_with_none_logs_no_bug(
        self, client, monkeypatch, method, path, body,
    ) -> None:
        import gateway.main as gw_main

        lost: list[str] = []
        monkeypatch.setattr(
            gw_main, "_log_lost_tenant", lambda r: lost.append(r.url.path))
        assert _call(client, method, path, body).status_code == 403
        assert lost == []


class TestTheOneHandler:
    """``gateway.main._http_refusal``, alone."""

    @pytest.fixture
    def app(self) -> Any:
        from fastapi import FastAPI, HTTPException
        from gateway.main import StarletteHTTPException, _http_refusal, _tenant_unbound

        app = FastAPI()
        app.add_exception_handler(StarletteHTTPException, _http_refusal)
        app.add_exception_handler(TenantUnbound, _tenant_unbound)

        @app.get("/caught")
        async def caught(status: int = 503, plain: bool = False) -> None:
            try:
                raise RuntimeError("pool") if plain else TenantUnbound("no tenant bound")
            except RuntimeError as exc:
                raise HTTPException(status, "unavailable") from exc

        return TestClient(app, raise_server_exceptions=False)

    def test_a_caught_fault_is_the_final_403(self, app) -> None:
        access_mod._identity_no_org.set(_STRANGER)
        r = app.get("/caught", headers=_HEADERS)
        assert (r.status_code, r.json()["code"]) == (403, "no_membership")

    @pytest.mark.parametrize(
        "query",
        ["plain=true", "status=404"],
        ids=["another fault", "a 404"],
    )
    def test_every_other_answer_is_unchanged(self, app, query) -> None:
        access_mod._identity_no_org.set(_STRANGER)
        r = app.get(f"/caught?{query}", headers=_HEADERS)
        assert r.status_code == (404 if "404" in query else 503)
        assert r.json() == {"detail": "unavailable"}

    def test_without_the_fact_it_stays_the_503_of_the_route(self, app) -> None:
        r = app.get("/caught", headers=_HEADERS)
        assert (r.status_code, r.json()) == (503, {"detail": "unavailable"})

    def test_a_service_call_is_unchanged(self, app) -> None:
        r = app.get("/caught")
        assert (r.status_code, r.json()) == (503, {"detail": "unavailable"})


class TestWhoAmI:
    """``GET /auth/me``. The workbench replaces the whole app on
    ``no_membership``, so it must be a fact and never a failed read."""

    def test_it_says_so_for_a_person_in_no_organization(self, client) -> None:
        r = client.get("/auth/me", headers=_HEADERS)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["no_membership"] is True
        assert body["authenticated"] is True
        assert body["organization"] == {}

    def test_an_unread_directory_is_503_and_not_that_answer(
        self, client, identity,
    ) -> None:
        identity["failed"] = True
        r = client.get("/auth/me", headers=_HEADERS)
        assert r.status_code == 503, r.text
        assert "no_membership" not in r.text

    def test_a_bug_that_drops_the_organization_never_locks_a_member_out(
        self, client, identity, monkeypatch,
    ) -> None:
        """The directory names an organization, and a bug of ours loses it on
        the way to the ``UserContext``. The app stays, and the log says so."""
        from types import SimpleNamespace

        real = UserContext.with_access
        monkeypatch.setattr(
            UserContext, "with_access",
            lambda self, access, **kw: real(
                self, access, **{**kw, "organization_id": None}),
        )
        lost: list[str] = []
        quiet = lambda *_a, **_k: None  # noqa: E731
        monkeypatch.setattr(me, "_log", SimpleNamespace(
            error=lambda event, **kw: lost.append(
                f"{event} {kw['extra']['tenant_path']}"),
            warning=quiet, info=quiet,
        ))
        identity["org"] = _ORG
        identity["access"] = build_access(["feature:chat"], roles=["member"])
        r = client.get("/auth/me", headers=_HEADERS)
        assert r.status_code == 200, r.text
        assert r.json()["no_membership"] is False
        assert lost == ["tenant.lost_for_a_member /auth/me"]

    def test_a_membership_with_no_account_is_that_answer_too(
        self, client, identity, monkeypatch,
    ) -> None:
        """The directory names an organization that holds no account row for
        this person (a shadow orphan, ``access.resolve_identity``)."""

        @asynccontextmanager
        async def _session(_org: Any = None):
            yield object()

        async def _refuse(*_a: Any) -> str:
            from fastapi import HTTPException

            raise HTTPException(403, "Your account is not attached to an organization.")

        identity["org"] = _ORG
        monkeypatch.setattr(me, "_tenant_session", _session)
        monkeypatch.setattr(me, "get_org_id", _refuse)
        body = client.get("/auth/me", headers=_HEADERS).json()
        assert body["no_membership"] is True

    def test_a_member_whose_organization_could_not_be_read_is_still_a_member(
        self, client, identity, monkeypatch,
    ) -> None:
        @asynccontextmanager
        async def _boom(_org: Any = None):
            raise RuntimeError("pool")
            yield  # pragma: no cover

        identity["org"] = _ORG
        identity["access"] = build_access([], roles=["member"])
        monkeypatch.setattr(me, "_tenant_session", _boom)
        body = client.get("/auth/me", headers=_HEADERS).json()
        assert body["organization"] == {}
        assert body["no_membership"] is False


class TestTheState:
    """SGN-2 (task 6615): ``membership_state`` says WHY no company opens, so a
    paused or removed person never reads "Create my company". The database half
    is ``test_signin_landing_r8.py``."""

    @pytest.fixture
    def row(self, identity, monkeypatch) -> dict[str, Any]:
        """What the person row says, and how often anyone asked."""
        from acb_auth.access import PersonReadFailed, PersonRow

        seen: dict[str, Any] = {"status": None, "failed": False, "asked": 0,
                                "on": True, "name": "Acme Labs"}

        async def _read(_email: str) -> Any:
            seen["asked"] += 1
            if seen["failed"]:
                raise PersonReadFailed("pool")
            return PersonRow(_ORG, seen["status"]) if seen["status"] else None

        class _Db:
            async def execute(self, *_a: Any) -> Any:
                if seen["name"] is None:
                    raise RuntimeError("pool")
                return self

            def scalar_one_or_none(self) -> str:
                return seen["name"]

        @asynccontextmanager
        async def _session(org: Any = None):
            if org is None:
                raise RuntimeError("the reads of a member are not under test")
            assert org == _ORG
            yield _Db()

        monkeypatch.setattr(me, "read_person_row", _read)
        monkeypatch.setattr(me, "landing_is_on", lambda: seen["on"])
        monkeypatch.setattr(me, "_tenant_session", _session)
        return seen

    @staticmethod
    def _me(client) -> tuple[Any, ...]:
        r = client.get("/auth/me", headers=_HEADERS)
        assert r.status_code == 200, r.text
        b = r.json()
        return b["no_membership"], b["membership_state"], b["membership_company"]

    @pytest.mark.parametrize("status", ["invited", "suspended", "removed"])
    def test_each_state_of_a_person_with_no_company(self, client, row, status) -> None:
        row["status"] = status
        assert self._me(client) == (True, status, "Acme Labs")

    @pytest.mark.parametrize("status", ["invited", "suspended", "removed"])
    def test_each_state_with_the_identity_cutover_off(
        self, client, identity, row, status,
    ) -> None:
        """That identity leg names the company of a paused person too, so
        ``no_membership`` is false and the state alone carries the news."""
        identity["org"] = _ORG
        row["status"] = status
        assert self._me(client) == (False, status, "Acme Labs")

    def test_a_stranger_is_none_and_reads_no_company(self, client, row) -> None:
        assert self._me(client) == (True, "none", None)

    def test_an_active_member_is_never_asked_about(self, client, identity, row) -> None:
        identity["org"] = _ORG
        identity["access"] = build_access(["feature:chat"], roles=["member"])
        row["status"] = "suspended"
        assert self._me(client) == (False, None, None)
        assert row["asked"] == 0

    def test_a_row_that_reads_active_is_not_a_closed_company(
        self, client, identity, row,
    ) -> None:
        """An access read that degraded says "not active" for a live member."""
        identity["org"] = _ORG
        row["status"] = "active"
        assert self._me(client) == (False, None, None)

    def test_with_the_flag_off_nothing_is_read(self, client, row) -> None:
        row.update(on=False, status="suspended")
        assert self._me(client) == (True, None, None)
        assert row["asked"] == 0

    def test_a_lost_name_keeps_the_state(self, client, row) -> None:
        row.update(status="removed", name=None)
        assert self._me(client) == (True, "removed", None)

    def test_an_unread_row_is_503_and_never_a_stranger(self, client, row) -> None:
        row["failed"] = True
        r = client.get("/auth/me", headers=_HEADERS)
        assert r.status_code == 503, r.text
        assert r.headers.get("retry-after") == "2"
        assert "no_membership" not in r.text

    def test_an_unread_row_never_takes_the_app_of_a_member(
        self, client, identity, row,
    ) -> None:
        identity["org"] = _ORG
        row["failed"] = True
        assert self._me(client) == (False, None, None)


class TestTheFact:
    """``acb_auth.identity_has_no_org``, one person in one request."""

    @pytest.mark.parametrize(
        ("org", "failed", "fact"),
        [(None, False, True), (_ORG, False, False), (None, True, False)],
        ids=["none found", "a member", "not read"],
    )
    def test_it_is_a_read_that_worked_and_found_none(self, org, failed, fact) -> None:
        access_mod._identity_read_failed.set(failed)
        access_mod.note_identity(" Stranger@Nowhere.example ", org)
        assert access_mod.identity_has_no_org(_STRANGER) is fact
        assert access_mod.identity_has_no_org("other@nowhere.example") is False
        assert access_mod.identity_has_no_org(None) is False


class TestLacksMembership:
    @pytest.mark.parametrize(
        ("email", "org", "lacks"),
        [
            (_STRANGER, None, True),
            (_STRANGER, _ORG, False),
            ("system:internal", None, False),
            (None, None, False),
        ],
        ids=["a stranger", "a member", "a service", "nobody"],
    )
    def test_it_names_a_person_only(self, email, org, lacks) -> None:
        user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org)
        assert membership.lacks_membership(user) is lacks
        if lacks:
            with pytest.raises(TenantUnbound):
                membership.refuse_no_membership(user)
        else:
            membership.refuse_no_membership(user)
