"""WS-STU CONN-1 (task 7421): the hermetic half of a connection read.

Spec: ``project-docs/specs/ai_studio_rows/CONN-1.md``. The real-database twin is
``tests/unit/test_studio_connection_reads_r8.py``, which runs the door, the
registry and the approval on real rows. This file fences the pure parts: the
flag, ``refusal_for``, the test of a person, the pin of ``call_read_tool`` and
the words. It also runs the real SDK client on a mock transport with a pin, for
a redirect, a private address and an answer over the cap.

**The mutations (R7).**

* H1. ``_check_pin``: drop ``all(held)``. ``test_an_empty_id_never_matches`` goes red.
* H2. ``connection_read.is_person``: drop one term. Its case of
  ``test_only_a_person_at_a_screen_reads`` goes red.
* H3. ``refusal_for``: drop ``direct`` of the connection line.
  ``test_refusal_for_opens_a_direct_class_a_read_only`` goes red.
* H4. ``invoke._run_live_read``: map ``LIVE_NO_SERVER`` as ``LIVE_CHANGED``.
  ``test_only_a_changed_account_asks_an_admin`` goes red.
* H6. ``account_queue.waiting``: send both parts in one call.
  ``test_a_row_that_an_admin_can_approve_comes_first`` goes red.
* H5. ``invoke._run_connection_read``: drop ``out.fail`` from the first test.
  ``test_a_call_that_a_form_view_refused_reads_no_body`` goes red.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_auth import AgentScope
from acb_common import get_settings
from acb_common.no_person import no_person_scope
from acb_common.studio_flags import connection_reads_on, live_preview_on
from acb_common.studio_manifest import OutsideReads, outside_reads, parse_uses
from acb_common.tenant_redis import TenantRedis
from gateway import outbound_guard
from gateway.connections import mcp as mcp_registry
from gateway.connections import mcp_tools
from gateway.routes.studio import connection_read, invoke
from gateway.studio import account_queue

from tests.unit.test_studio_action_door import ANA, BEN, ORG
from tests.unit.test_studio_live_preview import (
    SECRET,
    _approve_tools,
    _guard_on,
    _mcp_handler,
    _rpc,
    _sdk_server,
    _tools,
)
from tests.unit.test_studio_mcp_tools import RawRedis

PIN = mcp_tools.ReadPin("11111111-1111-1111-1111-111111111111",
                        "22222222-2222-2222-2222-222222222222")
ROOT = Path(__file__).resolve().parents[2]
REF = parse_uses("mcp:erp.list_molds")
NOTES = (connection_read.NOT_DECLARED_NOTE, mcp_tools.LIVE_NO_GRANT, mcp_tools.LIVE_NO_SCOPE,
         mcp_tools.LIVE_TOOL_CHANGED, mcp_tools.LIVE_NO_TOOL, mcp_tools.LIVE_NOT_A,
         mcp_tools.LIVE_NEEDS_CARD, "a_note_of_later")


# ── The flag ───────────────────────────────────────────────────────────────


def test_the_flag_fails_closed_and_is_not_the_flag_of_the_preview(monkeypatch) -> None:
    settings = get_settings()
    assert type(settings).model_fields["studio_connection_reads_orgs"].default == ""
    monkeypatch.setattr(settings, "studio_live_preview_orgs", "*")
    monkeypatch.setattr(settings, "studio_connection_reads_orgs", "")
    assert live_preview_on(ORG) is True and connection_reads_on(ORG) is False
    monkeypatch.setattr(settings, "studio_connection_reads_orgs", ORG)
    assert connection_reads_on(ORG) is True and connection_reads_on("other") is False
    for nobody in (None, ""):
        assert connection_reads_on(nobody) is False
    monkeypatch.setattr(settings, "studio_connection_reads_orgs", "*")
    assert connection_reads_on(ORG) is True and connection_reads_on(None) is False


# ── The class and the person ───────────────────────────────────────────────


def test_refusal_for_opens_a_direct_class_a_read_only() -> None:
    assert REF is not None
    for viewer in (False, True):
        assert invoke.refusal_for(REF, "A", True, viewer=viewer, connection=True) is None
    closed = invoke.SOURCE_NOT_OPEN
    assert invoke.refusal_for(REF, "A", False, connection=True) == closed
    assert invoke.refusal_for(REF, "A", False, delegated=True, connection=True) == closed
    assert invoke.refusal_for(REF, "A", True, preview=True, connection=True) == closed
    assert invoke.refusal_for(REF, "A", True) == closed
    for cls in ("B", "C"):
        assert invoke.refusal_for(REF, cls, True, connection=True) == closed
    assert invoke.refusal_for(REF, "X", True, connection=True) == invoke.CLASS_X
    # The keyword opens nothing for another source.
    write = parse_uses("object:visit.create")
    assert write is not None
    assert invoke.refusal_for(write, "B", False, connection=True) == invoke.APPROVAL_REQUIRED


def _user(**over: Any) -> Any:
    return SimpleNamespace(**{"agent": None, "is_agent": False, "run_agent": None,
                              "sandbox": None, **over})


@pytest.mark.parametrize("over", [
    {"agent": AgentScope(connection_id="c")}, {"is_agent": True}, {"run_agent": "mira"},
    {"sandbox": object()}])
def test_only_a_person_at_a_screen_reads(over: dict[str, Any]) -> None:
    assert connection_read.is_person(_user(), True) is True
    assert connection_read.is_person(_user(), False) is False
    assert connection_read.is_person(_user(**over), True) is False


def test_a_run_with_no_person_present_reads_nothing() -> None:
    """A workflow and a scheduled run set the mark, also with a good proof."""
    with no_person_scope():
        assert connection_read.is_person(_user(), True) is False


# ── The pin ────────────────────────────────────────────────────────────────


def _row(connection_id: Any = PIN.connection_id, consent_id: Any = PIN.consent_id) -> Any:
    return SimpleNamespace(connection_id=connection_id, consent_id=consent_id)


def test_the_pin_matches_one_account_only() -> None:
    mcp_tools._check_pin(_row(), PIN)
    mcp_tools._check_pin(_row("other", "other"), None)      # the preview of a draft
    for row in (_row("other"), _row(consent_id="other"), SimpleNamespace()):
        with pytest.raises(mcp_tools.LiveRefused) as refused:
            mcp_tools._check_pin(row, PIN)
        assert refused.value.reason == mcp_tools.LIVE_CHANGED


@pytest.mark.parametrize(("row", "pin"), [
    (_row("", ""), mcp_tools.ReadPin("", "")),
    (_row(PIN.connection_id, ""), mcp_tools.ReadPin(PIN.connection_id, "")),
    (_row("", PIN.consent_id), mcp_tools.ReadPin("", PIN.consent_id)),
    (_row(None, None), mcp_tools.ReadPin("", ""))])
def test_an_empty_id_never_matches(row: Any, pin: Any) -> None:
    with pytest.raises(mcp_tools.LiveRefused):
        mcp_tools._check_pin(row, pin)


async def _pinned_read(monkeypatch, call: Any, *, meta: Any = None, stored: Any = None,
                       handler: Any = None, guard: bool = True, raw: RawRedis | None = None,
                       pin: mcp_tools.ReadPin = PIN) -> tuple[Any, list[str]]:
    """``call_read_tool`` with a pin, a fresh list and the REAL ``_sdk_call``."""
    raw = raw or RawRedis()
    server = _sdk_server()
    server.connection_id, server.consent_id = pin
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(raw))
    monkeypatch.setattr(mcp_tools, "_now", lambda: raw.now)

    async def _meta(_org: str, **_k: Any) -> list[Any]:
        return [meta or server]

    async def _stored(_org: str, **_k: Any) -> list[Any]:
        return [stored or server]

    monkeypatch.setattr(mcp_registry, "enabled_meta", _meta)
    monkeypatch.setattr(mcp_registry, "servers_for_org", _stored)
    _approve_tools(monkeypatch)
    raw.data[raw.tools_key(ORG, "github")] = json.dumps({
        "v": mcp_tools.CACHE_VERSION, "tools": _tools(), "truncated": False,
        "fetched_at": raw.now, "identity": mcp_tools._identity(server)})
    seen: list[str] = []
    if guard:
        _guard_on(monkeypatch, handler or _mcp_handler(seen, call))
    try:
        return await mcp_tools.call_read_tool(ORG, ANA, "github", "get_issue", {},
                                              may_use=lambda _p: True, pin=pin), seen
    except (mcp_tools.LiveRefused, mcp_tools.ListFailed) as exc:
        return exc, seen


def _fine(msg: dict[str, Any]) -> httpx.Response:
    return _rpc(msg, {"content": [{"type": "text", "text": "ok"}]})


async def test_the_approved_account_reads_through_the_real_client(monkeypatch) -> None:
    got, seen = await _pinned_read(monkeypatch, _fine)
    assert isinstance(got, mcp_tools.LiveRead), got
    assert got.result["content"] == [{"type": "text", "text": "ok"}]
    assert seen[-1] == "tools/call"


@pytest.mark.parametrize("which", ["meta", "stored"])
async def test_another_account_with_the_same_identity_gets_no_call(monkeypatch, which) -> None:
    """The two rows have one URL, one ``connected_by`` and one ``created_at``,
    so ``_identity`` sees no change. Only the pin does."""
    other = _sdk_server()
    other.connection_id, other.consent_id = PIN.connection_id, "33333333"
    got, seen = await _pinned_read(monkeypatch, _fine, **{which: other})
    assert isinstance(got, mcp_tools.LiveRefused) and got.reason == mcp_tools.LIVE_CHANGED
    assert seen == []


async def test_an_answer_of_one_account_never_serves_another(monkeypatch) -> None:
    """The second account has the same identity, so only the pin in the key
    keeps the kept answers apart (M6). The same account reads its own answer."""
    raw = RawRedis()
    first, seen = await _pinned_read(monkeypatch, _fine, raw=raw)
    assert isinstance(first, mcp_tools.LiveRead) and seen[-1] == "tools/call"
    again, seen = await _pinned_read(monkeypatch, _fine, raw=raw)
    assert isinstance(again, mcp_tools.LiveRead) and again.cached is True and seen == []
    other = mcp_tools.ReadPin("44444444", "55555555")
    fresh, seen = await _pinned_read(monkeypatch, _fine, raw=raw, pin=other)
    assert isinstance(fresh, mcp_tools.LiveRead) and fresh.cached is False
    assert seen[-1] == "tools/call"


# ── The network: a redirect, a private address, a huge answer ─────────────


async def test_a_redirect_sends_the_credential_nowhere(monkeypatch) -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"])
        return httpx.Response(307, headers={"location": "https://evil.example.net/mcp"})

    got, _ = await _pinned_read(monkeypatch, None, handler=handler)
    assert isinstance(got, mcp_tools.ListFailed), got
    assert hosts and set(hosts) == {"mcp.example.com"}


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"])
async def test_a_private_address_gets_no_request(monkeypatch, address: str) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(200)

    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: [address])
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(handler))
    got, _ = await _pinned_read(monkeypatch, None, guard=False)
    assert isinstance(got, mcp_tools.ListFailed) and got.reason == mcp_tools.REASON_REFUSED
    assert sent == []


async def test_an_answer_over_one_mebibyte_is_an_error_and_not_a_part(monkeypatch) -> None:
    assert mcp_tools.MAX_ANSWER_BYTES == 1024 * 1024

    def call(msg: dict[str, Any]) -> httpx.Response:
        return _rpc(msg, {"content": [{"type": "text", "text": "x" * (1024 * 1024 + 1)}]})

    got, _ = await _pinned_read(monkeypatch, call)
    assert isinstance(got, mcp_tools.ListFailed) and got.reason == mcp_tools.REASON_TOO_LARGE


# ── The approval list ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("ready", "gone", "shown", "more"), [
    (2, 3, (2, 3), False), (2, 30, (2, 18), True), (20, 0, (20, 0), False),
    (20, 1, (20, 0), True), (25, 5, (20, 0), True), (0, 2, (0, 2), False)])
async def test_a_row_that_an_admin_can_approve_comes_first(
        monkeypatch, ready: int, gone: int, shown: tuple[int, int], more: bool) -> None:
    """Follow-up of PR 5559. The rows with no connection are the OLDEST here, and they
    still leave the page to the rows that an admin can end."""
    def key(kind: str, i: int) -> tuple[str, int]:
        return f"{kind}{i:02}", 1

    need = {"new": account_queue.NEW, "gone": account_queue.NOT_CONNECTED}
    wanted = [*(key("gone", i) for i in range(gone)), *(key("new", i) for i in range(ready))]
    needs = {k: [account_queue.AccountNeed(provider="mcp:erp", label="erp",
                                           state=need[k[0].rstrip("0123456789")], accounts=())]
             for k in wanted}

    async def _none(*_a: Any, **_k: Any) -> list[Any]:
        return []

    async def _needs(*_a: Any, **_k: Any) -> Any:
        return needs

    async def _rows(_db: Any, versions: Any, *, can_publish: bool, limit: int = 20) -> Any:
        found = [SimpleNamespace(package_id=a, version=v) for a, v in sorted(versions)]
        return found[:limit], len(found) > limit

    monkeypatch.setattr(account_queue.resolve, "org_installs_with_needs", _none)
    monkeypatch.setattr(account_queue.packages_store, "approved_live_with_needs", _none)
    monkeypatch.setattr(account_queue, "needs_of", _needs)
    monkeypatch.setattr(account_queue.packages_store, "approved_versions", _rows)
    rows, cut = await account_queue.waiting(None, ORG, can_publish=True)
    kinds = [r.package_id.rstrip("0123456789") for r, _ in rows]
    assert kinds == ["new"] * shown[0] + ["gone"] * shown[1] and cut is more


# ── The words ──────────────────────────────────────────────────────────────


def test_each_sentence_is_plain_and_names_the_connection() -> None:
    said = [connection_read.closed_text(n, "erp", "list_molds") for n in NOTES]
    said += [connection_read.fault_text(r, "erp") for r in (
        mcp_tools.REASON_TOOL_ERROR, mcp_tools.REASON_REFUSED, mcp_tools.REASON_TOO_LARGE,
        mcp_tools.REASON_CACHE, mcp_tools.REASON_TIMEOUT, mcp_tools.REASON_UNREACHABLE)]
    said += [connection_read.account_text("mcp:erp", changed) for changed in (False, True)]
    said += [connection_read.busy_text("erp", n) for n in (1, 7)]
    for text in said:
        assert "erp" in text and text.endswith(".") and text.count(".") == 1, text
        assert len(text.split()) <= 25, text
        for word in ("mcp", "MCP", "http", "class", "server", "consent", "Metorite", "{"):
            assert word not in text, (word, text)
    # The frame of a code screen drops a sentence that this pattern matches.
    found = re.search(r'DEV_REASON_SOURCE =\s*"((?:[^"\\]|\\.)*)"', (
        ROOT / "workbench/control_plane/src/lib/studio/screenMemberWords.ts").read_text(
            encoding="utf-8"))
    assert found is not None
    dev = re.compile(json.loads(f'"{found.group(1)}"'), re.IGNORECASE)
    assert dev.search("this action") and [t for t in said if dev.search(t)] == []
    assert connection_read.busy_text("erp", 1).endswith("in 1 second.")
    assert "busy" in connection_read.busy_text("erp", 7)


async def test_no_answer_of_a_failed_read_holds_a_text_of_the_server(monkeypatch) -> None:
    """The three texts that a member sees come from a code and a server key."""
    for raised in (mcp_tools.ListFailed("unreachable"), mcp_tools.LiveLimited(9),
                   mcp_tools.LiveRefused(mcp_tools.LIVE_NO_SCOPE),
                   mcp_tools.LiveRefused(mcp_tools.LIVE_NO_SERVER)):
        raised.args = (f"{SECRET} https://secret-host/mcp",)

        async def _raise(*_a: Any, _exc: BaseException = raised, **_k: Any) -> Any:
            raise _exc

        monkeypatch.setattr(mcp_tools, "call_read_tool", _raise)
        out = invoke._Outcome(action="peek", uses="mcp:erp.list_molds")
        await invoke._run_live_read(ORG, BEN, REF, b"", out, lambda _p: True, PIN)
        with pytest.raises(invoke.HTTPException) as refused:
            invoke._answer(out)
        blob = json.dumps([refused.value.detail, invoke._audit_detail(out)])
        assert "SECRET" not in blob and "secret-host" not in blob
        assert "erp" in refused.value.detail["message"]
        assert refused.value.status_code in (403, 409, 429, 502, 503)


async def _refused(monkeypatch, reason: str, pin: Any) -> invoke._Outcome:
    async def _raise(*_a: Any, **_k: Any) -> Any:
        raise mcp_tools.LiveRefused(reason)

    monkeypatch.setattr(mcp_tools, "call_read_tool", _raise)
    out = invoke._Outcome(action="peek", uses="mcp:erp.list_molds")
    await invoke._run_live_read(ORG, BEN, REF, b"", out, lambda _p: True, pin)
    return out


async def test_only_a_changed_account_asks_an_admin(monkeypatch) -> None:
    """A server that does not answer changed nothing, so no sentence sends the
    member to an admin."""
    changed = await _refused(monkeypatch, mcp_tools.LIVE_CHANGED, PIN)
    assert changed.refusal == invoke.NEEDS_CONNECTION and changed.fail is None
    assert changed.unmet.text == connection_read.account_text("mcp:erp", True)
    away = await _refused(monkeypatch, mcp_tools.LIVE_NO_SERVER, PIN)
    assert away.refusal is None and away.unmet is None and away.fail is not None
    assert away.fail.error.status_code == 503
    said = away.fail.error.detail["message"]
    assert said == "The connection erp does not answer now, so try again later."
    assert "admin" not in said and "approve" not in said
    # A preview of a draft keeps the answer of I11a.
    draft = await _refused(monkeypatch, mcp_tools.LIVE_NO_SERVER, None)
    assert draft.refusal == invoke.SOURCE_NOT_OPEN and draft.fail is None


async def test_a_call_that_a_form_view_refused_reads_no_body(monkeypatch) -> None:
    """The first check left ``out.fail`` (E3-2a), and no ``out.refusal``."""
    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a refused call goes no further")

    for name in ("_read_body", "_check", "_run_live_read"):
        monkeypatch.setattr(invoke, name, _never)
    out = invoke._Outcome(action="peek", uses="mcp:erp.list_molds")
    out.fail = invoke._view_fail()
    user = SimpleNamespace(**vars(_user()), email=BEN, organization_id=ORG)
    await invoke._run_connection_read(None, user, "p", "peek", out, True)
    assert out.refusal is None and out.fail.error.status_code == 422


# ── The mark and the no-save rule ──────────────────────────────────────────


def test_the_mark_of_a_read_can_only_close() -> None:
    assert connection_read.asks_connection({"connection": "1"}) is True
    assert connection_read.asks_connection({"connection": ""}) is True
    assert connection_read.asks_connection({"connection": "0"}) is True
    assert connection_read.asks_connection({}) is False


def test_an_action_of_a_connection_is_an_outside_read() -> None:
    reads = outside_reads({"actions": [{"id": "a", "uses": "mcp:erp.list_molds"}]})
    assert reads == OutsideReads(connections=True) and bool(reads)
    assert (reads | OutsideReads(core=True)) == OutsideReads(core=True, connections=True)
    assert not outside_reads({"actions": [{"id": "a", "uses": "object:visit.list"}]})


def test_the_door_logs_nothing_of_a_connection_read() -> None:
    import inspect

    for func in (invoke._run_connection_read, invoke._held_connection_read,
                 invoke._account_unmet, invoke._owner_install):
        assert "_log" not in inspect.getsource(func)


def test_the_page_sends_the_mark_of_the_door() -> None:
    door = (ROOT / "workbench/control_plane/src/lib/studio/realDoor.ts").read_text(encoding="utf-8")
    assert f'CONNECTION_QUERY = "{"=".join(connection_read.MARKER)}"' in door
