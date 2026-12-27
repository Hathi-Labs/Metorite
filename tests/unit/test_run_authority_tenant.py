"""The label of a saved reply is read under the run's own tenant (task 6061a).

``chat_fold._run_authority`` reads the members of a shared room. With no tenant
bound, row level security hides each row, and the reply of a shared room gets no
label. So it binds the organization of the run, for that read only. Each call
site passes the organization that the server resolved. The call site of
``routes.agent._same_label_as_park`` is in ``test_resume_continuation.py``.

``acb_auth.access.resolve_session_access`` also warns when the cutover is on and
no tenant is bound. The R8 half is ``test_run_authority_tenant_r8.py``.

Mutations, each red here: drop the bind, drop the release, skip the bind when
another tenant is bound, and drop the organization from a call site.
"""
from __future__ import annotations

import asyncio
import contextlib
import types
from typing import Any

import acb_auth
import acb_auth.access as access_mod
import pytest
from acb_common.db import bind_tenant, current_tenant, release_tenant
from gateway import chat_deleted, chat_fold, run_trace
from gateway.routes import chat as chat_routes

ORG_A = "11111111-1111-4111-8111-111111111111"
ORG_B = "22222222-2222-4222-8222-222222222222"
ALICE, BOB = "alice@t6061.test", "bob@t6061.test"
LABEL = {"v": 2, "members": [ALICE, BOB], "caps": ["agents:run:orchestrator"], "denied": []}


class _Log:
    """Records the event name of each warning."""

    def __init__(self) -> None:
        self.warned: list[str] = []

    def warning(self, event: str, **_kw: Any) -> None:
        self.warned.append(event)

    info = debug = error = lambda self, *_a, **_k: None


@pytest.fixture
def log(monkeypatch) -> _Log:
    out = _Log()
    monkeypatch.setattr(chat_fold, "_log", out)
    monkeypatch.setattr(access_mod, "_log", out)
    return out


@pytest.fixture
def reads(monkeypatch, log) -> list[str | None]:
    """The tenant that each read of the room ran under."""
    seen: list[str | None] = []

    async def _fold(_sid: str, _actor: str) -> Any:
        seen.append(current_tenant())
        return (acb_auth.EffectiveAccess(role_granted=frozenset({"agents:run:orchestrator"})),
                [BOB, ALICE])

    monkeypatch.setattr(acb_auth, "resolve_session_access", _fold)
    return seen


def _label(bound: str | None, org: str | None) -> tuple[Any, str | None]:
    """The label with *bound* already bound, and the tenant after the call."""

    async def _go() -> tuple[Any, str | None]:
        token = bind_tenant(bound) if bound else None
        try:
            got = await chat_fold._run_authority("t-6061", ALICE, organization_id=org)
            return got, current_tenant()
        finally:
            release_tenant(token)

    return asyncio.run(_go())


@pytest.mark.parametrize(("bound", "org", "read_under", "warned"), [
    (None, ORG_A, ORG_A, []),
    (ORG_A, ORG_A, ORG_A, []),
    (ORG_A, None, ORG_A, []),
    (None, None, None, []),
    # The run's own tenant wins, and the log says so.
    (ORG_B, ORG_A, ORG_A, ["chat_fold.authority_other_tenant"]),
], ids=["unbound", "same", "bound-no-org", "nothing", "other-tenant"])
def test_the_label_read_runs_under_the_tenant_of_the_run(
    reads, log, bound, org, read_under, warned,
) -> None:
    assert _label(bound, org) == (LABEL, bound), "the binding did not come back"
    assert reads == [read_under]
    assert log.warned == warned


@pytest.mark.parametrize("bound", [None, ORG_B])
def test_an_error_releases_the_tenant(monkeypatch, log, bound) -> None:
    async def _boom(_sid: str, _actor: str) -> Any:
        assert current_tenant() == ORG_A
        raise RuntimeError("the database went away")

    monkeypatch.setattr(acb_auth, "resolve_session_access", _boom)
    assert _label(bound, ORG_A) == (None, bound)
    assert log.warned[-1] == "chat_fold.authority_failed"


# ── The call sites ──────────────────────────────────────────────────────────


@pytest.fixture
def saved(monkeypatch, reads) -> list[Any]:
    """The label of each row that the fold writes. The stores are fakes."""
    import orchestrator.stream_relay as relay

    rows: list[Any] = []

    def _upsert(*_a: Any, authority: Any, **_k: Any) -> list[Any]:
        rows.append(authority)
        return []

    async def _replay(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return [{"type": "RUN_STARTED", "runId": "r-1"},
                {"type": "TEXT_MESSAGE_CONTENT", "delta": "The answer"}]

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    async def _yes(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(relay, "replay_events", _replay)
    monkeypatch.setattr(run_trace, "record_run_trace", _none)
    monkeypatch.setattr(chat_deleted, "run_chat_is_gone", _none)
    monkeypatch.setattr(chat_fold, "_run_holds_mail", _yes)
    monkeypatch.setattr(chat_fold, "_same_label_as_row", _yes)
    monkeypatch.setattr(chat_routes, "_ensure_session", lambda *_a, **_k: None)
    monkeypatch.setattr(chat_routes, "_upsert_messages", _upsert)
    return rows


def test_the_fold_of_a_run_passes_its_tenant(saved, reads) -> None:
    asyncio.run(chat_fold.persist_final_assistant_message(
        "t-6061", "m-1", user_id=ALICE, run_id="r-1", organization_id=ORG_A))
    assert (saved, reads) == ([LABEL], [ORG_A])


def test_the_fold_of_a_same_reply_run_passes_its_tenant(
    saved, reads, monkeypatch,
) -> None:
    monkeypatch.setattr(chat_fold, "same_reply_events",
                        lambda events, *_a, **_k: (events, "m-1"))
    asyncio.run(chat_fold.persist_final_assistant_message(
        "t-6061", "m-1", user_id=ALICE, run_id="r-1", organization_id=ORG_A,
        same_reply_fallback_id="m-2"))
    assert (saved, reads) == ([LABEL], [ORG_A]), "one read, for the check and the write"


def test_a_channel_reply_passes_its_tenant(saved, reads) -> None:
    assert asyncio.run(chat_fold.persist_channel_reply(
        "t-6061", "m-1", "The answer", user_id=ALICE, timestamp_ms=1,
        organization_id=ORG_A))
    assert (saved, reads) == ([LABEL], [ORG_A])


# ── The warning of an unbound read ──────────────────────────────────────────


@pytest.mark.parametrize(("cutover", "bound", "warned"), [
    (True, None, ["session_access_unbound"]),
    (True, ORG_A, []),
    (False, None, []),
], ids=["cutover-unbound", "cutover-bound", "no-cutover"])
def test_an_unbound_read_of_a_session_warns(
    monkeypatch, log, cutover, bound, warned,
) -> None:
    """The answer stays actor-only, so a solo run keeps its authority."""

    class _Session:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            return types.SimpleNamespace(fetchall=list)

    @contextlib.asynccontextmanager
    async def _session():
        yield _Session()

    own = access_mod.EffectiveAccess(is_active=True)

    async def _own(_email: str) -> Any:
        return own

    monkeypatch.setattr(access_mod, "identity_cutover_enabled", lambda: cutover)
    monkeypatch.setattr(access_mod, "_access_or_inactive", _own)
    monkeypatch.setattr(access_mod, "tenant_session", _session)
    monkeypatch.setattr(access_mod, "_get_session_factory", lambda: _session)

    async def _go() -> Any:
        token = bind_tenant(bound) if bound else None
        try:
            return await access_mod.resolve_session_access("t-6061", ALICE)
        finally:
            release_tenant(token)

    assert asyncio.run(_go()) == (own, [ALICE])
    assert log.warned == warned
