"""FO-62a (task 4476): the allowed hosts of ``http.request``, on a real database.

Spec: ``project-docs/specs/workflows_app.md`` §16.6. Code:
``routes/workflows/http_hosts.py`` (the list and the check),
``tools.http_request`` and ``service._tool_runner``. The members, the roles and
the app role come from ``test_workflows_author_gate_r8.py``: the real router,
the real ``resolve_access`` and FORCE RLS.

No test calls a host. ``_NET`` answers each DNS question and holds each request
at the transport of the REAL ``httpx.AsyncClient``. So the host that a test
reads is the host that httpx would call.

Mutations that these tests catch (R7), each run on 2026-12-25:

* M1: ``_tool_runner`` passes no org, or the bound tenant wins.
* M2: a call with no org skips the check, so a direct ``execute_tool`` calls out.
* M3: ``check_call`` compares the end of the name, or the raw text.
* M4: a failed read allows the call.
* M5: the list check replaces ``_assert_public_host``.
* M6: ``follow_redirects`` is true.
* M7: an empty list allows each host.
* M8: the guard reads ``parsed.host`` (the Unicode form) for a listed org.
* M9: the PUT drops ``admin:settings:manage``, or the GET drops the admin gate.
* M10: a Host header goes through.
* M11: the PUT takes no lock.
* M12: the flag reader answers False.
* M13: the guard, and its DNS lookup, runs before the list check.
* M14: the 422 of the PUT echoes the raw text.

⚠️ A skip is not a pass. The gate is ``TENANT_LADDER_DATABASE_URL``.
"""
from __future__ import annotations

import asyncio
import json
import socket
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from gateway.routes.workflows import http_hosts, service, tools
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from gateway.routes.workflows.http_hosts import HostRefused, normalise_host
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_workflows_author_gate_r8 import (  # noqa: F401
    TAG,
    _app,
    _email,
    _resolver,
    _run,
    world,
)

pytestmark = _DB_GATE

PATH = "/workflows/settings/http-hosts"
FLAG = "workflow_http_allowlist_orgs"
PUBLIC, PRIVATE = "93.184.216.34", "10.0.0.7"
MIGRATION = next((Path(__file__).resolve().parents[2] / "infra/postgres").glob(
    "*_workflow_http_hosts.sql"))


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """DNS and the wire, with no network. ``private`` holds the names that
    resolve to a private address. ``open`` counts the open tenant sessions."""
    seen = SimpleNamespace(looked_up=[], called=[], private=set(), open=0, reply=(200, {}))

    def lookup(host: str, *_a: Any, **_k: Any) -> list[Any]:
        seen.looked_up.append(host)
        address = PRIVATE if host in seen.private else PUBLIC
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]

    async def send(_self: Any, request: httpx.Request) -> httpx.Response:
        assert seen.open == 0, "a database session is open during the outward call"
        seen.called.append(request.url.raw_host.decode())
        status, headers = seen.reply
        return httpx.Response(status, headers=headers, json={"ok": True}, request=request)

    real = http_hosts._tenant_session

    class _Counted:
        def __init__(self, *a: Any) -> None:
            self._cm = real(*a)

        async def __aenter__(self) -> Any:
            seen.open += 1
            return await self._cm.__aenter__()

        async def __aexit__(self, *exc: Any) -> Any:
            seen.open -= 1
            return await self._cm.__aexit__(*exc)

    monkeypatch.setattr(tools, "socket", SimpleNamespace(getaddrinfo=lookup))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", send)
    monkeypatch.setattr(http_hosts, "_tenant_session", _Counted)
    return seen


@pytest.fixture
def lists(world: Any) -> Iterator[Any]:  # noqa: F811
    """``lists(org, *hosts)`` stores the list of an org, as the superuser."""
    def store(org: str, *hosts: str) -> None:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM workflow_http_hosts WHERE organization_id = :o"),
                      {"o": org})
            for host in hosts:
                c.execute(text("INSERT INTO workflow_http_hosts (organization_id, host) "
                               "VALUES (:o, :h)"), {"o": org, "h": host})

    store(world.a)
    store(world.b)
    yield store
    store(world.a)
    store(world.b)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), FLAG, value, raising=False)


def _go(world: Any, coro_fn: Any) -> Any:  # noqa: F811
    async def go() -> Any:
        async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
            return await coro_fn()

    return asyncio.run(go())


def _step(world: Any, org: str | None, url: str, **args: Any) -> Any:  # noqa: F811
    """One ``http.request`` step of a run of *org*, through ``_tool_runner``.
    Answers the output, or the text of the refusal."""
    async def go() -> Any:
        run = service._tool_runner("", org)
        try:
            return await run("http.request", {"method": "GET", "url": url, **args}, "workflow:x")
        except NodeExecutionError as exc:
            return str(exc)

    return _go(world, go)


def _hosts(world: Any, org: str) -> list[tuple[str, str | None]]:  # noqa: F811
    with world.p.admin_engine.connect() as c:
        return [(h, b) for h, b in c.execute(text(
            "SELECT host, added_by FROM workflow_http_hosts "
            "WHERE organization_id = :o ORDER BY host COLLATE \"C\""), {"o": org})]


# ── The check of a run ────────────────────────────────────────────────────


def test_a_listed_org_calls_only_a_host_on_its_list(world, lists, net, monkeypatch) -> None:  # noqa: F811
    _flag(monkeypatch, f"{uuid.uuid4()}, {world.a.upper()}")
    lists(world.a, "api.example.com")
    out = _step(world, world.a, "https://api.example.com/v1?token=SECRET")
    assert (out["status"], out["ok"], net.called) == (200, True, ["api.example.com"])
    refused = _step(world, world.a, "https://user:pw@other.example.com/p?token=SECRET")
    assert "'other.example.com' is not on the list" in refused and "admin can add" in refused
    assert not any(s in refused for s in ("SECRET", "pw", "/p", "https:"))
    assert net.called == net.looked_up == ["api.example.com"]


@pytest.mark.parametrize("flag", ["{a}", "*"])
def test_an_empty_list_refuses_each_host(world, lists, net, monkeypatch, flag: str) -> None:  # noqa: F811
    _flag(monkeypatch, flag.format(a=world.a))
    lists(world.b, "api.example.com")  # the list of another org opens nothing
    assert "not on the list" in _step(world, world.a, "https://api.example.com/")
    assert net.called == net.looked_up == []


def test_an_org_off_the_flag_calls_any_public_host(world, lists, net, monkeypatch) -> None:  # noqa: F811
    """Today's behaviour: no read of the list, and the guard still refuses."""
    async def no_check(*_a: Any) -> None:
        raise AssertionError("the check ran for an org off the flag")

    monkeypatch.setattr(http_hosts, "check_call", no_check)
    net.private.add("inside.example.com")
    for flag in ("", " , ", world.b):
        _flag(monkeypatch, flag)
        assert _step(world, world.a, "https://any.example.com/", headers={"Host": "x"})["ok"]
        assert "non-public" in _step(world, world.a, "https://inside.example.com/")
    assert net.called == ["any.example.com"] * 3


@pytest.mark.parametrize("org", [None, ""])
def test_a_call_with_no_org_is_refused_when_the_flag_lists_any_org(
    world, lists, net, monkeypatch, org: str | None,  # noqa: F811
) -> None:
    lists(world.a, "api.example.com")

    async def direct() -> Any:
        """The registry door, with a bound tenant. It does not read the tenant."""
        token = bind_tenant(world.a)
        try:
            return await tools.execute_tool(
                "http.request", {"method": "GET", "url": "https://api.example.com/"}, "x")
        except NodeExecutionError as exc:
            return str(exc)
        finally:
            release_tenant(token)

    for flag in (world.a, world.b, "*"):
        _flag(monkeypatch, flag)
        assert "no organization" in _step(world, org, "https://api.example.com/")
        assert "no organization" in _go(world, direct)
    assert net.called == net.looked_up == []
    _flag(monkeypatch, "")
    assert _step(world, org, "https://api.example.com/")["ok"] and _go(world, direct)["ok"]


def test_only_the_org_of_the_run_picks_the_list(world, lists, net, monkeypatch) -> None:  # noqa: F811
    """Not an argument, not the body or a header, and not the bound tenant."""
    _flag(monkeypatch, "*")
    lists(world.b, "b.example.com")
    url = "https://b.example.com/"
    for key, value in (("organization_id", world.b), ("allowed_hosts", ["b.example.com"])):
        assert f"'{key}' is not an argument" in _step(world, world.a, url, **{key: value})
    token = bind_tenant(world.b)
    try:
        out = _step(world, world.a, url, method="POST", body={"organization_id": world.b},
                    headers={"X-Organization-Id": world.b})
        assert "not on the list" in out and net.called == net.looked_up == []
        assert _step(world, world.b, url)["ok"]
    finally:
        release_tenant(token)


def test_a_listed_host_with_a_private_address_still_fails(world, lists, net, monkeypatch) -> None:  # noqa: F811
    """The guard stays, and it asks for the name on the wire: Python DNS reads
    "faß.de" as "fass.de", and httpx calls "xn--fa-hia.de"."""
    _flag(monkeypatch, world.a)
    lists(world.a, "in.example.com", "xn--fa-hia.de")
    net.private |= {"in.example.com", "xn--fa-hia.de"}
    for url in ("https://in.example.com/", "https://faß.de/"):
        assert "non-public" in _step(world, world.a, url)
    assert net.looked_up == ["in.example.com", "xn--fa-hia.de"] and net.called == []


@pytest.mark.parametrize("url,called", [
    ("https://example.com/", "example.com"),
    ("https://EXAMPLE.com./", "example.com."),
    ("http://example.com:8443/x", "example.com"),
    ("https://evil.com@example.com/", "example.com"),
    ("https://example.com#@evil.com/", "example.com"),
    ("https://bücher.example/", "xn--bcher-kva.example"),
    ("https://BÜCHER.example/", "xn--bcher-kva.example"),
    ("https://xn--bcher-kva.example/", "xn--bcher-kva.example"),
    ("https://evil-example.com/", None),
    ("https://sub.example.com/", None),
    ("https://com/", None),
    ("https://example.com.evil.com/", None),
    ("https://example.com@evil.com/", None),
    ("https://example.com\\@evil.com/", None),
    ("https://evil.com\\.example.com/", None),
    ("https://example.com%2f.evil.com/", None),
    ("https://ex%61mple.com/", None),
    ("https://example.com../", None),
    ("https://buecher.example/", None),
    ("https://\u0435xample.com/", None),  # a Cyrillic first letter
    ("https://93.184.216.34/", None),
    ("https://[2606:2800:220:1::1]/", None),
    ("https:///x", None),
])
def test_the_host_that_is_checked_is_the_host_that_is_called(
    world, lists, net, monkeypatch, url: str, called: str | None,  # noqa: F811
) -> None:
    _flag(monkeypatch, world.a)
    lists(world.a, "example.com", "xn--bcher-kva.example")
    out = _step(world, world.a, url)
    if called is None:
        assert "not on the list" in out and net.called == net.looked_up == [], out
    else:
        assert out["ok"] and net.called == net.looked_up == [called]


def test_a_failed_read_refuses(world, lists, net, monkeypatch) -> None:  # noqa: F811
    _flag(monkeypatch, world.a)
    lists(world.a, "api.example.com")
    with world.p.admin_engine.begin() as c:
        c.execute(text("ALTER TABLE workflow_http_hosts RENAME TO workflow_http_hosts_gone"))
    try:
        out = _step(world, world.a, "https://api.example.com/?token=SECRET")
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("ALTER TABLE workflow_http_hosts_gone RENAME TO workflow_http_hosts"))
    assert "could not be read" in out and "SECRET" not in out and net.called == net.looked_up == []


def test_a_redirect_and_a_host_header_reach_no_other_host(world, lists, net, monkeypatch) -> None:  # noqa: F811
    _flag(monkeypatch, world.a)
    lists(world.a, "api.example.com", "next.example.com")
    net.reply = (302, {"location": "https://next.example.com/"})
    assert _step(world, world.a, "https://api.example.com/")["status"] == 302
    assert net.called == ["api.example.com"]
    for name in ("Host", "hOST", "host "):
        assert "no Host header" in _step(world, world.a, "https://api.example.com/",
                                         headers={name: "other.example.com"})
    assert net.called == net.looked_up == ["api.example.com"]


def test_a_real_run_of_a_workflow_stops_at_a_host_off_the_list(
    world, lists, net, monkeypatch,  # noqa: F811
) -> None:
    """The whole path: the Test route, the engine, the tool node, the check."""
    _flag(monkeypatch, world.a)
    lists(world.a, "api.example.com")

    def graph(url: str) -> dict[str, Any]:
        def node(nid: str, kind: str, config: dict[str, Any]) -> dict[str, Any]:
            return {"id": nid, "type": kind, "position": {"x": 0, "y": 0},
                    "data": {"label": nid, "config": config}}
        return {"nodes": [node("start", "trigger", {}),
                          node("send", "tool", {"action": "http.request",
                                                "args": {"method": "GET", "url": url}})],
                "edges": [{"id": "e", "source": "start", "target": "send"}]}

    async def fn(call: Any) -> list[dict[str, Any]]:
        runs = []
        # The host comes from the payload, and so does an org that must do nothing.
        url = "https://{{trigger.host}}/v1"
        made = await call("member", "POST", "/workflows",
                          {"name": f"hosts {TAG}"})
        saved = await call("member", "PUT", f"/workflows/{made.json()['id']}",
                           {"graph": graph(url)})
        assert (made.status_code, saved.status_code) == (201, 200), saved.text
        for host in ("api.example.com", "evil.example.com"):
            res = await call("member", "POST", f"/workflows/{made.json()['id']}/run",
                             {"draft": True, "payload": {
                                 "host": host, "organization_id": world.b}})
            assert res.status_code in (200, 202), res.text
            async with asyncio.timeout(30):
                while True:
                    run = (await call("member", "GET",
                                      f"/workflows/runs/{res.json()['run_id']}")).json()
                    if run["status"] != "running":
                        break
                    await asyncio.sleep(0.05)
            runs.append(run)
        return runs

    good, bad = _run(world, fn)
    assert (good["status"], good["error"]) == ("succeeded", None)
    assert bad["status"] == "failed" and "'evil.example.com' is not on the list" in json.dumps(
        bad, ensure_ascii=False)
    assert net.called == net.looked_up == ["api.example.com"]


# ── The routes ────────────────────────────────────────────────────────────


def _admin(world: Any, key: str, permission: str) -> None:  # noqa: F811
    """Give the member of *key* one admin right."""
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO user_permission_override (user_id, permission, effect, reason, set_by, "
            "organization_id) SELECT id, :p, 'allow', 'FO-62', 'x@y.test', "
            "organization_id FROM app_user WHERE email = :e"),
            {"e": _email(key), "p": permission})


def test_an_admin_replaces_the_list_and_another_org_reads_none_of_it(
    world, lists, monkeypatch,  # noqa: F811
) -> None:
    lines: list[Any] = []
    monkeypatch.setattr(http_hosts, "record_admin_change",
                        lambda *a, **k: lines.append((a, k)))
    lists(world.b, "b.example.com")

    async def fn(call: Any) -> list[Any]:
        first = await call("owner", "PUT", PATH, {"hosts": [
            "API.example.com.", "api.example.com", "bücher.example"]})
        await call("owner", "PUT", PATH, {"hosts": ["api.example.com", "new.example.com"]})
        return [first, await call("owner", "GET", PATH)]

    first, read = _run(world, fn)
    assert first.status_code == 200, first.text
    assert [h["host"] for h in first.json()["hosts"]] == [
        "api.example.com", "xn--bcher-kva.example"]
    got = read.json()
    assert [h["host"] for h in got["hosts"]] == ["api.example.com", "new.example.com"]
    # A host that stays keeps who added it, and when.
    assert got["hosts"][0] == first.json()["hosts"][0]
    assert got["hosts"][0]["added_by"] == _email("owner") and got["max_hosts"] == 200
    assert _hosts(world, world.b) == [("b.example.com", None)]
    assert [(a[0], a[1], k["added"], k["removed"]) for a, k in lines] == [
        (_email("owner"), "workflow_http_hosts.set",
         ["api.example.com", "xn--bcher-kva.example"], []),
        (_email("owner"), "workflow_http_hosts.set",
         ["new.example.com"], ["xn--bcher-kva.example"])]


def test_only_an_admin_reads_and_only_a_settings_admin_writes(world, lists) -> None:  # noqa: F811
    lists(world.a, "api.example.com")
    _admin(world, "studio_denied", "admin:members:read")
    _admin(world, "member", "admin:settings:manage")  # the PUT needs both rights
    body = {"hosts": ["evil.example.com"]}

    async def fn(call: Any) -> dict[str, tuple[int, int]]:
        return {key: ((await call(key, "GET", PATH)).status_code,
                      (await call(key, "PUT", PATH, body)).status_code)
                for key in ("member", "guest_workflows", "workflows_denied", "b_member",
                            "studio_denied")}

    try:
        got = _run(world, fn)
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM user_permission_override WHERE reason = 'FO-62'"))
    assert got == {"member": (403, 403), "guest_workflows": (403, 403),
                   "workflows_denied": (403, 403), "b_member": (403, 403),
                   "studio_denied": (200, 403)}
    assert _hosts(world, world.a) == [("api.example.com", None)]


def test_a_bad_list_changes_nothing(world, lists) -> None:  # noqa: F811
    lists(world.a, "api.example.com")
    bodies = [{"hosts": ["ok.example.com", "10.0.0.1"]}, {"hosts": "ok.example.com"}, {},
              {"hosts": [f"h{i}.example.com" for i in range(201)]},
              {"hosts": [], "organization_id": world.b}]

    async def fn(call: Any) -> list[int]:
        return [(await call("owner", "PUT", PATH, b)).status_code for b in bodies]

    assert _run(world, fn) == [422] * len(bodies)
    assert _hosts(world, world.a) == [("api.example.com", None)]


def test_a_text_with_no_utf8_form_gets_a_422_and_not_a_500(world, lists) -> None:  # noqa: F811
    async def fn(call: Any) -> httpx.Response:
        app = _app({"owner": await call.resolve("owner")})
        token = bind_tenant(world.a)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://workflows.test") as client:
                return await client.put(PATH, content=b'{"hosts": ["\\ud800.com"]}', headers={
                    "x-test-as": "owner", "content-type": "application/json"})
        finally:
            release_tenant(token)

    res = _run(world, fn)
    assert res.status_code == 422 and "'\\\\ud800.com' cannot be on the list" in res.text


def test_two_saves_at_once_leave_one_of_the_two_lists(world, lists) -> None:  # noqa: F811
    one, two = [f"a{i}.example.com" for i in range(20)], [f"b{i}.example.com" for i in range(20)]

    async def fn(call: Any) -> list[int]:
        call_a = call("owner", "PUT", PATH, {"hosts": one})
        call_b = call("owner", "PUT", PATH, {"hosts": two})
        return [r.status_code for r in await asyncio.gather(call_a, call_b)]

    assert _run(world, fn) == [200, 200]
    assert [h for h, _ in _hosts(world, world.a)] in (sorted(one), sorted(two))


# ── The normaliser ────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw,host", [
    ("example.com", "example.com"), ("EXAMPLE.com.", "example.com"),
    ("bücher.example", "xn--bcher-kva.example"), ("XN--BCHER-KVA.example", "xn--bcher-kva.example"),
    ("faß.de", "xn--fa-hia.de"), ("例え。jp", "xn--r8jz45g.jp"), ("3com.com", "3com.com"),
    ("1.2.3.4.example.com", "1.2.3.4.example.com"),
])
def test_a_stored_host_is_the_name_that_httpx_calls(raw: str, host: str) -> None:
    assert normalise_host(raw) == host == normalise_host(host)
    assert httpx.URL(f"https://{host}/").raw_host.decode() == host


@pytest.mark.parametrize("raw", [
    "", ".", " ", "a b.com", " example.com", "example.com\n", "exam\tple.com", "example.com\u00a0",
    "example.com:443", "https://example.com", "example.com/x", "example.com?x", "example.com#x",
    "me@example.com", "*.example.com", "example.com\\x", "ex%61mple.com", "example.com..",
    ".example.com", "a..b", "-a.com", "a-.com", "a_b.com", "a" * 64 + ".com",
    ".".join(["a" * 60] * 5), "10.0.0.1", "1.2.3.4.", "127.1", "0x7f.1", "0x7f000001",
    "2130706433", "example.0x1", "example.123", "999.1.1.1", "::1", "[::1]",
    "\uff11\uff12\uff17.0.0.1", "example.com\u200b", "\uff25xample.com", "\ud800.com",
])
def test_the_list_takes_no_other_text(raw: str) -> None:
    with pytest.raises(HostRefused):
        normalise_host(raw)


# ── The table ─────────────────────────────────────────────────────────────


def test_the_app_role_cannot_reach_the_list_of_another_org(world, lists) -> None:  # noqa: F811
    lists(world.a, "a.example.com")
    lists(world.b, "b.example.com")

    async def fn() -> tuple[list[str], int, str]:
        from acb_common.db import tenant_session
        async with tenant_session(world.a) as db:
            seen = [r.host for r in (await db.execute(text(
                "SELECT host FROM workflow_http_hosts"))).fetchall()]
            gone = (await db.execute(text(
                "DELETE FROM workflow_http_hosts WHERE host = 'b.example.com'"))).rowcount
        try:
            async with tenant_session(world.a) as db:
                await db.execute(text(
                    "INSERT INTO workflow_http_hosts (organization_id, host) "
                    "VALUES (CAST(:o AS uuid), 'x.example.com')"), {"o": world.b})
        except DBAPIError as exc:
            return seen, gone, str(exc.orig)
        return seen, gone, ""

    seen, gone, refusal = _go(world, fn)
    assert (seen, gone) == (["a.example.com"], 0) and "row-level security" in refusal
    assert _hosts(world, world.b) == [("b.example.com", None)]


def test_the_migration_runs_twice_and_the_table_refuses_a_bad_host(world, lists) -> None:  # noqa: F811
    lists(world.a, "a.example.com")
    with world.p.admin_engine.connect() as c:
        c.connection.dbapi_connection.autocommit = True
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(MIGRATION.read_text(encoding="utf-8"))
    assert _hosts(world, world.a) == [("a.example.com", None)]
    for bad in ("Example.com", "", "a" * 254):
        with pytest.raises(DBAPIError):
            lists(world.a, bad)


def test_the_migration_file_forces_row_security() -> None:
    """On the file, because the fixture applies the generated policies again."""
    sql = " ".join(MIGRATION.read_text(encoding="utf-8").split())
    for part in ("ENABLE ROW LEVEL SECURITY", "FORCE ROW LEVEL SECURITY"):
        assert f"ALTER TABLE workflow_http_hosts {part};" in sql


def test_this_file_is_on_the_list_that_must_run() -> None:
    assert "tests/unit/test_workflows_http_allow_list_r8.py" in r8_lists.must_run()
