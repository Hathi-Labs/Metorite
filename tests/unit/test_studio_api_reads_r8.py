"""WS-STU CONN-3 (task 7440): a read of an "Add API" connection, on a real database (R8).

Spec: ``project-docs/specs/ai_studio_rows/CONN-3.md``. Code: ``routes/studio/invoke.py``
(``_run_api_read``), ``routes/api_connections.py`` (``read_for`` with a pin),
``connections/api_egress.py`` (``ready``) and ``connections/shared_token.py``. The
hermetic twin is ``tests/unit/test_studio_api_reads.py``.

It is the twin of ``test_studio_connection_reads_r8.py`` for an API. The real handlers,
the real store, the real credential helper and the real approval run as the
non-privileged app role, so FORCE RLS binds each statement. Only the wire and Redis
are fakes. ``STUDIO_CONNECTION_GATE_ORGS`` and ``STUDIO_LIVE_PREVIEW_ORGS`` are OFF.

**The mutations (R7).**

* A1. ``api_connections._resolve``: drop ``same_account``. The case "after the check" of a
  reconnect goes red, because the refusal comes later and spends a call of the budget.
* A2. ``api_egress.ready``: drop ``same_account`` from ``accept``. "inside the read" goes red.
* A3. ``api_egress.ready``: drop ``accept_locked``. "at the lock" goes red.
* A4. ``invoke._api_open``: drop ``api_reads_on``. ``test_r8_each_flag_closes_the_read`` goes red.
* A5. ``connection_read._API_ELSE``: show ``detail["message"]``.
  ``test_r8_no_word_and_no_secret_of_the_api_leaves`` goes red.
* A6. ``invoke._held_connection_read``: give no pin check (``pins = True``).
  ``test_r8_an_installed_app_reads_after_the_approval`` goes red.
* A7. ``studio_manifest.outside_reads``: count ``mcp`` only. The no-save test goes red.
* A8. ``invoke._connection_call``: drop ``_api_open``. ``test_r8_each_flag_closes_the_read``
  and ``test_r8_a_name_of_a_workflow_tool_closes_the_read`` go red.
* A9. ``packages_store.ever_reads``: give no connection names. The old version of the no-save
  test goes red.
* A10. ``studio_manifest.outside_reads``: count each ref with a ``connection``.
  ``test_r8_an_app_with_a_tool_of_a_workflow_still_saves`` goes red.

**CONN-3b (task 7475), the daily share of one app.**

* A11. ``api_connections._spend``: drop ``_spend_app``.
  ``test_r8_an_app_that_loops_leaves_the_reads_of_the_chat_and_of_other_apps`` goes red.
* A12. ``api_connections._spend``: count the app after the limiter. The same test goes red,
  because a refused loop then spends the minute of the member.
* A13. ``api_connections._spend_app``: put the member in the counter, or use the text of the
  id. ``test_r8_nothing_resets_the_share_of_an_app`` goes red.
* A14. ``api_connections._spend``: give no call back.
  ``test_r8_a_read_that_the_minute_refused_costs_the_app_nothing`` goes red.
* A21. ``api_connections._spend``: give the call back for a refusal of the day too.
  ``test_r8_a_loop_on_a_spent_day_stops_at_the_share_of_the_app`` goes red.
* A22. ``api_connections._spend_app``: drop the id of the connection row from the counter.
  ``test_r8_an_app_with_two_connections_has_a_share_for_each`` goes red.
* A15. ``account_queue._added_api``: answer False.
  ``test_r8_an_org_template_reads_as_a_list`` goes red.

**CONN-3b, the three gaps that the verifier of CONN-3 found.**

* A17. ``api_connections.app_reads``: list each class.
  ``test_r8_the_catalog_names_the_reads_for_the_right_member_only`` goes red.
* A18. ``api_connections._visible_op``: accept each class. The case "class, approved" of
  ``test_r8_an_operation_that_changed_gets_no_request`` goes red, because the sentence is
  then that of the second check in ``read_for``. Drop both, and a request goes.
* A19. ``invoke._held_connection_read``: drop ``_api_open``.
  ``test_r8_a_flag_that_goes_off_inside_the_call_closes_the_read`` goes red for the flag of
  the API. Drop ``connection_reads_on`` too, and it goes red for both flags.
* A20. ``viewer._open_reads``: open the save while ``API_CONNECTIONS_ORGS`` is off.
  ``test_r8_an_app_that_reads_an_api_saves_nothing_for_a_member`` goes red.

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import AgentScope
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_common.studio_manifest import outside_reads
from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import api_egress, mcp_tools, store
from gateway.connections.api import connect
from gateway.package_host import viewer
from gateway.routes import api_connections
from gateway.routes.studio import connection_read, invoke
from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit import test_studio_connection_reads_r8 as conn1
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_studio_account_approval_r8 import YAN
from tests.unit.test_studio_account_approval_r8 import world as _account_world  # noqa: F401
from tests.unit.test_studio_connection_reads_r8 import world as _conn_world  # noqa: F401
from tests.unit.test_studio_connections_whose_r8 import _approve_account, _run
from tests.unit.test_studio_connections_whose_r8 import world as _whose_world  # noqa: F401
from tests.unit.test_studio_package_approval_routes_r8 import (
    ADA,
    MEL,
    OWEN,
    TAG,
    ZED,
    _ask,
    _decide,
    _install_org,
    _user,
)
from tests.unit.test_studio_package_approval_routes_r8 import _call as _pkg_call
from tests.unit.test_studio_package_approval_routes_r8 import (  # noqa: F401
    world as _base_world,
)
from tests.unit.test_studio_preview_owner_r8 import live as _live_world  # noqa: F401

pytestmark = _DB_GATE

BOOKS = "api:zoho_books"
USES = "integration:zoho_books.list_invoices"
#: B1: the grant of the seam. Each connect writes ``grant = admin``.
ADMIN = ("integrations:use:*", "integrations:manage")
_PUBLISHER = ("feature:studio", "studio:publish", *ADMIN)
WORDS = "SECRET-WORDS-OF-THE-API https://secret-host.example.com"


def _wipe(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        for org in (w.a, w.b):
            c.execute(text("DELETE FROM integration_connections WHERE organization_id = "
                           "CAST(:o AS uuid) AND provider LIKE 'api:%'"), {"o": org})
            c.execute(text("DELETE FROM api_org_templates WHERE organization_id = "
                           "CAST(:o AS uuid)"), {"o": org})


@pytest.fixture
def world(_conn_world, monkeypatch):  # noqa: F811
    """The world of CONN-1, with the flags of the API on and a fake wire."""
    import acb_llm.key_store as key_store
    from gateway.routes import integrations_api_connect as connect_routes

    w = _conn_world
    monkeypatch.setattr(get_settings(), "acb_master_key", "conn3-r8-master-key-for-the-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    monkeypatch.setattr(connect_routes, "audit_integration_api", lambda *a, **k: None)
    f.flag(monkeypatch)
    f.discovery_flag(monkeypatch)
    w.redis = f.FakeRedis()
    f.use_redis(monkeypatch, w.redis)
    w.wire = f.use_wire(monkeypatch, f.Wire())
    _wipe(w)
    yield w
    _wipe(w)


async def _seed(org: str, *, by: str = ADA, scopes: tuple[str, ...] | None = None,
                **cred: Any) -> None:
    """One connected ``api:zoho_books`` row, by the writer of the connect flow. A second
    call is a reconnect: the id stays and the consent is new."""
    made = f.credential(**cred)
    if scopes is not None:
        made = replace(made, scopes=scopes)
    async with tenant_session(org) as db:
        await store.save_credential(db, org, BOOKS, "integrations", made, connected_by=by,
                                    scopes=made.scopes)


def _with_a_write(monkeypatch: Any) -> Any:
    """Serve Zoho Books with one class B operation more, and give that template. Each
    shipped template holds class A only, so a check of the class needs this one."""
    books = api_templates.TEMPLATES["zoho_books"]
    write = replace(books.op("list_invoices"), name="create_invoice", cls="B", method="POST")
    made = replace(books, operations=(*books.operations, write))
    monkeypatch.setattr(api_templates, "TEMPLATES", {**api_templates.TEMPLATES, "zoho_books": made})
    return made


def _manifest(mid: str, *, uses: str = USES, name: str = BOOKS, names: bool = True,
              purpose: str = "Read the invoices.",
              also: tuple[str, str] | None = None) -> dict[str, Any]:
    """*also* is a second connection and its read, for the action ``more``."""
    made = {
        "studio": 1, "id": mid, "name": "Invoice reader", "purpose": purpose,
        "connections": [{"name": name, "as": "org"}] if names else [],
        "objects": [conn1.CREATE],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    {"id": "add", "uses": "object:visit.create"},
                    {"id": "peek", "uses": uses}],
    }
    if also is not None:
        made["connections"].append({"name": also[0], "as": "org"})
        made["actions"].append({"id": "more", "uses": also[1]})
    return made


async def _published(org: str, who: str, **manifest: Any) -> tuple[str, str]:
    mid = f"conn{TAG}-api{next(conn1._COUNTER)}"
    made = await _pkg_call("create_package", org, who, _PUBLISHER,
                           payload=_manifest(mid, **manifest))
    assert made[0] == 200, made
    pid = str(made[1]["package"]["id"])
    done = await _pkg_call("publish", org, who, _PUBLISHER, package_id=pid, payload={})
    assert done[0] == 200, done
    return pid, mid


async def _installed(org: str, who: str, *, by: str = ADA, **manifest: Any) -> str:
    pid, _ = await _published(org, who, **manifest)
    assert (await _ask(org, pid, 1, who))[0] == 202
    assert (await _decide("approve", org, pid, 1, who=by))[0] == 200
    got = await _pkg_call("install_package", org, who, package_id=pid, payload={"scope": "org"})
    assert got[0] == 201, got
    return pid


async def _approved(w: Any, pid: str, v: int = 1, *, provider: str = BOOKS) -> None:
    got = await _approve_account(w, w.a, pid, v, provider=provider)
    assert got[0] == 200, got


async def _ready(w: Any) -> str:
    """An installed app of org A whose Zoho Books account Ada approved."""
    await _seed(w.a)
    pid = await _installed(w.a, OWEN)
    await _approved(w, pid)
    return pid


async def _door(org: str, who: str, pid: str, **kw: Any) -> tuple[int, Any]:
    return await conn1._door(org, who, pid, **{"grants": ADMIN, **kw})


def _unapproved(got: tuple[int, Any], changed: bool = False, provider: str = BOOKS) -> None:
    assert got == (409, {
        "code": "needs_connection", "provider": provider, "as": "org", "reason": "org_approval",
        "message": connection_read.account_text(provider, changed)})


def _closed(got: tuple[int, Any], note: str, op: str = "list_invoices",
            name: str = "zoho_books") -> None:
    assert got == (403, {"code": "connection_not_open",
                         "message": connection_read.closed_text(note, f"api:{name}", op)})


def _said(got: tuple[int, Any], status: int, code: str, label: str = "Zoho Books") -> None:
    assert (got[0], got[1]["code"]) == (status, code), got
    assert set(got[1]) == {"code", "message"} and label in got[1]["message"], got


# ── The read, end to end ───────────────────────────────────────────────────


def test_r8_an_installed_app_reads_after_the_approval(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        await _seed(w.a)
        pid = await _installed(w.a, OWEN)
        out: dict[str, Any] = {"before": await _door(w.a, ADA, pid),
                               "before_owner": await _door(w.a, OWEN, pid),
                               "sent": list(w.wire.sent)}
        await _approved(w, pid)
        out["ada"] = await _door(w.a, ADA, pid, body={"page": "2"})
        out["owner"] = await _door(w.a, OWEN, pid)
        out["audit"] = conn1._audit(w, pid)
        return out

    got = _run(w, go)
    _unapproved(got["before"])
    _unapproved(got["before_owner"])
    assert got["sent"] == []
    for who in ("ada", "owner"):
        status, answer = got[who]
        assert status == 200, got[who]
        assert set(answer) == {"result", "truncated", "live_from"}
        assert answer["truncated"] is False and answer["live_from"]["server"] == BOOKS
        table = answer["result"]["invoices"]
        assert len(table["rows"]) == 1 and "1000" in table["rows"][0], table
        assert len(table["columns"]) == len(table["rows"][0])
    first, second = w.wire.sent
    assert first.method == "GET" and first.host == "www.zohoapis.in" and "page=2" in first.url
    assert f.S_ACCESS in json.dumps(second.headers)
    ran = got["audit"][2]
    assert (ran["live"], ran["class"], ran["viewer"], ran["version"]) == ("called", "A", True, 1)
    blob = json.dumps([got["ada"], got["owner"], got["audit"]], default=str)
    assert not [s for s in (*f.SENTINELS, "zohoapis", "60001") if s in blob]


def test_r8_an_org_template_reads_as_a_list(world, monkeypatch) -> None:
    """An API that the company added from its document. Its answer is a JSON list, and its
    own title and label stay out of each sentence."""
    w = world
    w.wire.answer = lambda _s: outbound_guard.Answer(
        status_code=200, body=b'[{"id": 1, "title": "one"}]')
    acme = "integration:jsonplaceholder.list_posts"

    async def go() -> dict[str, Any]:
        made = await f.call_connect(f.user(email=ADA, org=w.a, perms=f.CONNECT_PERMS), f.connect_body(
            f.org_draft("key_header"), key=f.S_KEY))
        assert made.status_code == 200, made.text
        pid = await _installed(w.a, OWEN, uses=acme, name="api:jsonplaceholder")
        out = {"before": await _door(w.a, ADA, pid), "queue": await conn1._queue(w.a)}
        await _approved(w, pid, provider="api:jsonplaceholder")
        w.wire.sent.clear()
        out["read"] = await _door(w.a, ADA, pid, body={"limit": "1"})
        out["sent"] = list(w.wire.sent)
        f.discovery_flag(monkeypatch, w.b)
        out["dark"] = await _door(w.a, ADA, pid)
        f.discovery_flag(monkeypatch)
        # The plain host moved, and the sealed host did not.
        with w.p.admin_engine.begin() as c:
            assert c.execute(text(
                "UPDATE integration_connections SET provider_meta = provider_meta || "
                "CAST(:m AS jsonb) WHERE organization_id = CAST(:o AS uuid) "
                "AND provider = 'api:jsonplaceholder'"),
                {"o": w.a, "m": json.dumps({"api_domain": "https://evil.example.com"})},
            ).rowcount == 1
        out["host"] = await _door(w.a, ADA, pid)
        # A body that somebody changed in the table does not load.
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE api_org_templates SET body = jsonb_set(body, "
                           "'{operations,0,path}', '\"/users\"') "
                           "WHERE organization_id = CAST(:o AS uuid)"), {"o": w.a})
        out["body"] = await _door(w.a, ADA, pid)
        return out

    got = _run(w, go)
    _unapproved(got["before"], provider="api:jsonplaceholder")
    assert "jsonplaceholder" in got["before"][1]["message"]
    # CONN-3b: the approver reads the kind, and the mark of an API that nobody of us reviewed.
    (waits,) = [n for r in got["queue"]["account_approvals"] for n in r["accounts"]
                if n["provider"] == "api:jsonplaceholder"]
    assert (waits["label"], waits["kind"], waits["added_api"]) == ("jsonplaceholder", "api", True)
    assert "api:" not in got["before"][1]["message"]
    assert got["read"][0] == 200, got["read"]
    assert got["read"][1]["result"] == [{"id": 1, "title": "one"}]
    assert [s.url.split("?")[0].endswith("/posts") for s in got["sent"]] == [True]
    for key in ("dark", "body"):
        _closed(got[key], "not_allowed", "list_posts", "jsonplaceholder")
    _said(got["host"], 502, "api_not_usable", "jsonplaceholder")
    # One test read at the connect was cleared, and then one read went.
    assert len(w.wire.sent) == 1


# ── The flags ──────────────────────────────────────────────────────────────


def test_r8_each_flag_closes_the_read(world, monkeypatch) -> None:
    """A4. Off, the answer is that of main: the catalog holds no such action."""
    w = world
    settings = get_settings()

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {}
        for name in ("studio_connection_reads_orgs", "api_connections_orgs"):
            for value in ("", w.b):
                monkeypatch.setattr(settings, name, value)
                out[f"{name}={value}"] = [await _door(w.a, who, pid, query={})
                                          for who in (ADA, OWEN)]
                out[f"{name}={value} mark"] = [await _door(w.a, ADA, pid)]
            monkeypatch.setattr(settings, name, "*")
        out["on"] = [await _door(w.a, ADA, pid)]
        return out

    got = _run(w, go)
    assert got.pop("on")[0][0] == 200
    for case, answers in got.items():
        for status, detail in answers:
            # With the flag of CONN-1 on, the mark closes an action of another source.
            marked = case.startswith("api_connections") and case.endswith("mark")
            code = "source_not_open" if marked else "not_in_catalog"
            assert (status, detail["code"]) == (403, code), (case, detail)
            assert detail["message"] == invoke.REFUSALS[code]
    assert len(w.wire.sent) == 1


def test_r8_the_catalog_names_the_reads_for_the_right_member_only(world, monkeypatch) -> None:
    from gateway.routes.studio import actions

    w = world
    settings = get_settings()

    async def rows(org: str, who: str, grants: tuple[str, ...] = _PUBLISHER) -> dict[str, Any]:
        token = bind_tenant(org)
        try:
            got = await actions.list_actions(user=_user(org, who, grants), app=None,
                                             modules=False, names=None)
        finally:
            release_tenant(token)
        return {r["id"]: r for r in got["actions"] if r["source"] == "api"}

    template = _with_a_write(monkeypatch)

    async def go() -> dict[str, Any]:
        # The admin approved the write too, so only its class keeps it out.
        await _seed(w.a, template=template)
        out: dict[str, Any] = {"ada": await rows(w.a, ADA), "org_b": await rows(w.b, YAN),
                               "no_manage": await rows(w.a, MEL, ("feature:studio",
                                                                  "integrations:use:*"))}
        for name in ("studio_connection_reads_orgs", "api_connections_orgs"):
            monkeypatch.setattr(settings, name, "")
            out[name] = await rows(w.a, ADA)
            monkeypatch.setattr(settings, name, "*")
        monkeypatch.setattr(actions, "is_workflow_tool", lambda i: i == USES)
        out["clash"] = await rows(w.a, ADA)
        return out

    got = _run(w, go)
    row = got["ada"][USES]
    assert (row["class"], row["connection"], row["tool"]) == ("A", BOOKS, None)
    assert "page" in row["input_schema"]["properties"]
    assert {r["class"] for r in got["ada"].values()} == {"A"}
    # Each read of the template shows, and its write does not.
    assert {i.rsplit(".", 1)[1] for i in got["ada"]} == {
        op.name for op in template.operations} - {"create_invoice"}
    for dark in ("org_b", "no_manage", "studio_connection_reads_orgs", "api_connections_orgs"):
        assert got[dark] == {}, dark
    assert USES not in got["clash"] and got["clash"]
    assert w.wire.sent == []


def test_r8_a_name_of_a_workflow_tool_closes_the_read(world, monkeypatch) -> None:
    from gateway.routes.studio import actions

    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        monkeypatch.setattr(actions, "is_workflow_tool", lambda i: i == USES)
        return {"marked": await _door(w.a, ADA, pid), "plain": await _door(w.a, ADA, pid, query={})}

    got = _run(w, go)
    assert got["marked"][1]["code"] == "source_not_open"
    assert got["plain"][1]["code"] == "not_in_catalog"
    assert w.wire.sent == []


@pytest.mark.parametrize("name", ["api_connections_orgs", "studio_connection_reads_orgs"])
def test_r8_a_flag_that_goes_off_inside_the_call_closes_the_read(world, monkeypatch,
                                                                 name: str) -> None:
    """A19. The first check saw both flags on, and one goes off before the body is read.
    The second check asks again, so nothing goes and no limit counts."""
    w = world

    async def off(_w: Any) -> None:
        monkeypatch.setattr(get_settings(), name, "")

    async def go() -> tuple[int, Any]:
        pid = await _ready(w)
        _before(monkeypatch, invoke, "_read_body", off, w)
        return await _door(w.a, ADA, pid)

    got = _run(w, go)
    assert getattr(get_settings(), name) == "", "the flag went off inside the call"
    assert (got[0], got[1]["code"]) == (403, "source_not_open"), got
    assert w.wire.sent == [] and w.redis.data == {}


# ── Another org, the grant, the version and the install ────────────────────


def test_r8_org_b_with_the_same_name_reads_nothing_of_org_a(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        pid_a = await _ready(w)
        await _seed(w.b, by=YAN, access=f.S_ACCESS_B, refresh=f.S_REFRESH_B)
        pid_b = await _installed(w.b, ZED, by=YAN)
        with w.p.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT CAST(id AS text), CAST(consent_id AS text) FROM integration_connections "
                "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
                {"o": w.a, "p": BOOKS}).one()
        out: dict[str, Any] = {"b": await _door(w.b, YAN, pid_b),
                               "b_reads_a": await _door(w.b, YAN, pid_a)}
        out["approve"] = await _approve_account(w, w.b, pid_b, 1, provider=BOOKS, who=YAN,
                                                connection_id=row[0], consent_id=row[1])
        # The pin of org A, straight at the seam, as org B.
        with pytest.raises(invoke.HTTPException) as refused:
            await api_connections.read_for(
                f.user(email=YAN, org=w.b), "zoho_books",
                api_connections.chat_body("list_invoices", {}, False),
                pin=invoke.mcp_tools.ReadPin(row[0], row[1]))
        out["pin"] = refused.value.detail
        out["sent"] = list(w.wire.sent)
        assert (await _approve_account(w, w.b, pid_b, 1, provider=BOOKS, who=YAN))[0] == 200
        out["own"] = await _door(w.b, YAN, pid_b)
        return out

    got = _run(w, go)
    _unapproved(got["b"])
    assert got["b_reads_a"][0] == 404
    assert got["approve"][0] in (404, 422), got["approve"]
    assert got["pin"] == {"code": "account_changed"}
    assert got["sent"] == [] and got["own"][0] == 200
    (only,) = w.wire.sent
    assert f.S_ACCESS_B in json.dumps(only.headers)


def test_r8_a_viewer_without_the_grant_reads_nothing(world) -> None:
    """B1. The right to use the connection is not enough while its grant is ``admin``."""
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out = {name: await _door(w.a, who, pid, grants=grants) for name, who, grants in (
            ("none", MEL, ()), ("use", MEL, ("integrations:use:*",)),
            ("manage", MEL, ("integrations:manage",)),
            ("other", MEL, ("integrations:manage", "integrations:use:api-salesforce")),
            ("owner", OWEN, ("integrations:use:*",)))}
        out["audit"] = conn1._audit(w, pid)
        return out

    got = _run(w, go)
    audit = got.pop("audit")
    for answer in got.values():
        _closed(answer, "not_allowed")
    assert {a["live"] for a in audit} == {"not_allowed"}
    assert w.wire.sent == [] and w.redis.data == {}


@pytest.mark.parametrize("state", ["auto", "pending", "rejected"])
def test_r8_a_version_that_is_not_approved_reads_nothing(world, state: str) -> None:
    w = world

    async def go() -> list[Any]:
        pid = await _ready(w)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE app_versions SET review_status = :s "
                           "WHERE app_id = CAST(:p AS uuid)"), {"p": pid, "s": state})
        return [await _door(w.a, OWEN, pid), await _door(w.a, ADA, pid)]

    owner, ada = _run(w, go)
    assert owner[0] == 409 and ada[0] in (404, 409), (owner, ada)
    assert w.wire.sent == []


@pytest.mark.parametrize("scope", ["private", "group"])
def test_r8_an_install_that_is_not_of_the_org_reads_nothing(world, scope: str) -> None:
    w = world

    async def go() -> list[Any]:
        pid = await _ready(w)
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM package_install WHERE app_id = CAST(:p AS uuid) "
                           "AND scope_kind <> 'org'"), {"p": pid})
            assert c.execute(text(
                "UPDATE package_install SET scope_kind = :k, scope_subject = :s "
                "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'org'"),
                {"p": pid, "k": scope,
                 "s": OWEN if scope == "private" else "group:operations"}).rowcount == 1
        return [await _door(w.a, OWEN, pid), await _door(w.a, ADA, pid)]

    owner, ada = _run(w, go)
    _unapproved(owner)
    assert ada[0] in (404, 409), ada
    assert w.wire.sent == []


def test_r8_the_approval_of_version_1_opens_no_version_2(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        await _seed(w.a)
        pid, mid = await _published(w.a, OWEN)
        assert (await _ask(w.a, pid, 1))[0] == 202
        await _approved(w, pid)
        assert (await _install_org(w.a, pid))[0] == 201
        out: dict[str, Any] = {"v1": await _door(w.a, ADA, pid)}
        saved = await _pkg_call("save_draft", w.a, OWEN, _PUBLISHER, package_id=pid,
                                payload=_manifest(mid, purpose="Wider."))
        assert saved[0] == 200, saved
        assert (await _pkg_call("publish", w.a, OWEN, _PUBLISHER, package_id=pid,
                                payload={}))[0] == 200
        w.wire.sent.clear()
        out["owner_v2"] = await _door(w.a, OWEN, pid)
        assert (await _install_org(w.a, pid))[0] == 202
        assert (await _decide("approve", w.a, pid, 2))[0] == 200
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE package_install SET version = 2 "
                           "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'org'"), {"p": pid})
        out["ada_v2"] = await _door(w.a, ADA, pid)
        out["sent"] = list(w.wire.sent)
        await _approved(w, pid, 2)
        out["after"] = await _door(w.a, ADA, pid)
        return out

    got = _run(w, go)
    assert got["v1"][0] == 200 and got["after"][0] == 200, got
    _unapproved(got["owner_v2"])
    _unapproved(got["ada_v2"])
    assert got["sent"] == []


# ── No person at the screen ────────────────────────────────────────────────


def test_r8_a_caller_that_is_no_person_reads_nothing(world, monkeypatch) -> None:
    w = world

    async def may(member: str, org: str) -> bool:
        return (member, org) == (ADA, w.a)

    monkeypatch.setattr(invoke, "may_run_as", may)

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {
            "no proof": await _door(w.a, ADA, pid, signed=False),
            "ask": await _door(w.a, ADA, pid, signed=False, query={"ask": "1"}),
            "agent": await _door(w.a, ADA, pid,
                                 agent=AgentScope(connection_id="c", scopes=frozenset())),
            "run": await _door(w.a, ADA, pid, run_agent="mira"),
            "sandbox": await _door(w.a, ADA, pid, sandbox=object()),
            "unattended": await conn1._unattended(w, pid),
        }
        with w.p.admin_engine.begin() as c:
            install = c.execute(text(
                "UPDATE package_install SET run_as = :m, run_as_set_by = :o, "
                "run_as_set_at = now(), run_as_consented_at = now() "
                "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'org' "
                "RETURNING CAST(id AS text)"), {"m": ADA, "o": OWEN, "p": pid}).scalar_one()
        as_member = await invoke.run_as_read(
            organization_id=w.a, install_id=install, action="peek", body={},
            run_id="77777777-7777-4777-8777-777777777777")
        async with tenant_session(w.a) as db:
            planned = await invoke.plan_workflow_write(
                db, member=OWEN, package_id=pid, action="peek", data={}, record_id=None)
        return {"out": out, "run_as": as_member, "workflow": planned}

    got = _run(w, go)
    for who, (status, detail) in got["out"].items():
        assert (status, detail["code"]) == (403, "source_not_open"), (who, detail)
    assert got["run_as"]["ok"] is False and got["run_as"]["result"] is None, got["run_as"]
    assert got["workflow"] is None
    assert w.wire.sent == []


def test_r8_a_preview_and_a_manifest_with_no_name_read_nothing(world, monkeypatch) -> None:
    w = world
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "*")

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out = {"preview": await _door(w.a, OWEN, pid, query={"preview": "1"}),
               "viewer": await _door(w.a, ADA, pid, query={"preview": "1"})}
        out["no_name"] = await _door(w.a, OWEN, await _installed(w.a, OWEN, names=False))
        return out

    got = _run(w, go)
    for key in ("preview", "viewer"):
        assert got[key][0] == 403 and got[key][1]["code"] == "not_in_catalog", got[key]
    _closed(got["no_name"], connection_read.NOT_DECLARED_NOTE)
    assert w.wire.sent == []


# ── The connection changes ─────────────────────────────────────────────────


async def _disconnect(w: Any) -> None:
    async with tenant_session(w.a) as db:
        row = await store.get(db, w.a, BOOKS, "integrations")
        await store.disconnect(db, w.a, row.id)


async def _replace(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider = :p "
                       "AND organization_id = CAST(:o AS uuid)"), {"p": BOOKS, "o": w.a})
    await _reconnect(w)


async def _reconnect(w: Any) -> None:
    """Another account on the SAME row: the id stays, and the consent is new."""
    await _seed(w.a, by=MEL, access=f.S_ACCESS_B, refresh=f.S_REFRESH_B)


async def _park(w: Any) -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET status = 'needs_reconnect' "
                       "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
                  {"o": w.a, "p": BOOKS})


_CHANGES: dict[str, Callable[[Any], Any]] = {
    "disconnected": _disconnect, "replaced": _replace, "reconnected": _reconnect, "parked": _park}
_MOMENTS = ("before the call", "after the check", "inside the read", "at the lock")


def _before(monkeypatch: Any, module: Any, name: str, change: Any, w: Any) -> None:
    """Run *change* one time, just before the first call of ``module.name``."""
    real, done = getattr(module, name), []

    async def _late(*args: Any, **kwargs: Any) -> Any:
        if not done:
            done.append(1)
            await change(w)
        return await real(*args, **kwargs)

    monkeypatch.setattr(module, name, _late)


@pytest.mark.parametrize("change", sorted(_CHANGES))
@pytest.mark.parametrize("when", _MOMENTS)
def test_r8_a_connection_that_changed_gets_no_request(world, monkeypatch, change: str,
                                                      when: str) -> None:
    """A1 to A3. The approval names ONE account. A reconnect keeps the id of the row, so
    only the consent tells the two accounts apart, at each of the four moments."""
    w = world
    act = _CHANGES[change]

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        assert (await _door(w.a, ADA, pid))[0] == 200
        w.wire.sent.clear()
        w.redis.data.clear()
        if when == "before the call":
            await act(w)
        elif when == "after the check":
            _before(monkeypatch, invoke, "_run_api_read", act, w)
        elif when == "inside the read":
            _before(monkeypatch, api_connections, "_spend", act, w)
        else:
            _before(monkeypatch, store, "load_credential_locked", act, w)
        got = await _door(w.a, ADA, pid)
        return {"got": got, "again": await _door(w.a, ADA, pid), "sent": list(w.wire.sent),
                "spent": dict(w.redis.data)}

    got = _run(w, go)
    assert got["sent"] == []
    if when == "before the call":
        _unapproved(got["got"], changed=change in ("reconnected", "parked", "disconnected"))
        assert got["spent"] == {}
    elif change == "disconnected" and when == "after the check":
        _closed(got["got"], "not_allowed")
    elif change == "parked" and when in ("after the check", "inside the read"):
        _said(got["got"], 409, "api_needs_reconnect")
    else:
        _unapproved(got["got"], changed=True)
    if when == "after the check" and change != "parked":
        assert got["spent"] == {}, "a changed account spends no limit"
    # The next try stops at the check, and it makes no request either.
    assert got["again"][0] == 409 and got["again"][1]["code"] == "needs_connection"


def test_r8_a_second_read_after_a_reconnect_makes_no_request(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {"first": await _door(w.a, ADA, pid)}
        await _reconnect(w)
        out["asks"] = await _door(w.a, ADA, pid)
        out["sent"] = len(w.wire.sent)
        await _approved(w, pid)
        out["after"] = await _door(w.a, ADA, pid)
        out["live"] = [a.get("live") for a in conn1._audit(w, pid)]
        return out

    got = _run(w, go)
    assert got["first"][0] == got["after"][0] == 200 and got["sent"] == 1
    _unapproved(got["asks"], changed=True)
    assert got["live"] == ["called", "account_changed", "called"]
    assert f.S_ACCESS_B in json.dumps(w.wire.sent[1].headers)


def test_r8_a_refresh_of_the_token_keeps_the_approval(world, monkeypatch) -> None:
    """A refresh is the same consent, so the read goes on with the new token."""
    from datetime import UTC, datetime, timedelta

    w = world

    async def _fresh(credential: Any) -> Any:
        return replace(credential, access_token=f.S_ACCESS_B,
                       expires_at=datetime.now(UTC) + timedelta(hours=1))

    async def go() -> list[Any]:
        pid = await _ready(w)
        monkeypatch.setattr(api_egress, "refresher", lambda _t: _fresh)
        real = api_egress.auth.needs_refresh
        monkeypatch.setattr(api_egress.auth, "needs_refresh",
                            lambda c, now: c.access_token == f.S_ACCESS or real(c, now))
        return [await _door(w.a, ADA, pid) for _ in range(2)]

    assert [s for s, _ in _run(w, go)] == [200, 200]
    assert all(f.S_ACCESS_B in json.dumps(s.headers) for s in w.wire.sent)


# ── The operation changes ──────────────────────────────────────────────────


def _books(monkeypatch: Any, change: Callable[[Any], Any] | None) -> None:
    """Serve Zoho Books with ``list_invoices`` changed, or gone."""
    books = api_templates.TEMPLATES["zoho_books"]
    ops = tuple(op for op in (
        (None if change is None else change(op)) if op.name == "list_invoices" else op
        for op in books.operations) if op is not None)
    monkeypatch.setattr(api_templates, "TEMPLATES",
                        {**api_templates.TEMPLATES, "zoho_books": replace(books, operations=ops)})


@pytest.mark.parametrize(("case", "code"), [
    ("gone", "connection_not_open"), ("class", "api_operations_changed"),
    ("class, approved", "connection_not_open"), ("approval", "api_operations_changed")])
def test_r8_an_operation_that_changed_gets_no_request(world, monkeypatch, case: str,
                                                      code: str) -> None:
    """"class" stops at the approval of the operations, because a new write changes it. In
    "class, approved" the row holds the hashes of the new template, so only the class stops
    the read (A18)."""
    w = world

    def hashes(ops: str, writes: str) -> None:
        with w.p.admin_engine.begin() as c:
            assert c.execute(text(
                "UPDATE integration_connections SET provider_meta = provider_meta || "
                "CAST(:m AS jsonb) WHERE provider = :p AND organization_id = CAST(:o AS uuid)"),
                {"o": w.a, "p": BOOKS, "m": json.dumps({
                    connect.META_OPS_HASH: ops, connect.META_WRITE_OPS_HASH: writes})},
            ).rowcount == 1

    async def go() -> tuple[int, Any]:
        pid = await _ready(w)
        if case == "approval":
            hashes("0" * 64, "1" * 64)
            return await _door(w.a, ADA, pid)
        _books(monkeypatch, None if case == "gone" else lambda op: replace(
            op, cls="B", method="POST"))
        if case == "class, approved":
            now = api_templates.TEMPLATES["zoho_books"]
            hashes(connect.ops_hash(now), connect.write_ops_hash(now))
        return await _door(w.a, ADA, pid)

    got = _run(w, go)
    assert got[1]["code"] == code and got[0] in (403, 409), got
    if code == "connection_not_open":
        _closed(got, "operation_not_found")
    assert "Zoho Books" in got[1]["message"]
    assert w.wire.sent == []


def test_r8_a_new_path_of_a_read_does_not_close_it(world, monkeypatch) -> None:
    """B2, the limit of D-API-10, stated in the row. A template with scopes closes only for
    a change of a write. This test holds the limit, so a later change of it is seen."""
    w = world

    async def go() -> tuple[int, Any]:
        pid = await _ready(w)
        _books(monkeypatch, lambda op: replace(op, path=op.path + "/x"))
        return await _door(w.a, ADA, pid)

    assert _run(w, go)[0] == 200 and "/invoices/x" in w.wire.sent[0].url


# ── The network, the limits and the words ──────────────────────────────────


def test_r8_the_network_refuses_and_nothing_of_it_shows(world, monkeypatch) -> None:
    w = world
    hosts: list[str] = []

    def moved(request: httpx.Request) -> httpx.Response:
        hosts.append(request.headers["host"])
        return httpx.Response(302, headers={"location": "https://evil.example.net/x"})

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {}
        f.mock_wire(monkeypatch, moved)
        out["redirect"] = await _door(w.a, ADA, pid)
        books = api_templates.TEMPLATES["zoho_books"]
        cap = api_egress.raw_read_cap(next(o for o in books.operations if o.name == "list_invoices"))
        assert cap >= 1024 * 1024
        f.mock_wire(monkeypatch, lambda _r: f.streamed(b'"' + b"x" * (cap + 1024) + b'"'))
        out["large"] = await _door(w.a, ADA, pid)
        seen = f.mock_wire(monkeypatch, lambda _r: httpx.Response(200, json={}))
        for address in ("127.0.0.1", "10.0.0.5", "169.254.169.254", "::1"):
            monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p, a=address: [a])
            out[address] = await _door(w.a, ADA, pid)
        out["seen"] = len(seen)
        return out

    got = _run(w, go)
    assert got.pop("seen") == 0
    assert hosts == ["www.zohoapis.in"]
    _said(got.pop("redirect"), 502, "api_not_usable")
    _said(got.pop("large"), 502, "api_too_large")
    for answer in got.values():
        _said(answer, 502, "api_not_usable")


def test_r8_no_word_and_no_secret_of_the_api_leaves(world, capfd, caplog) -> None:
    """A5. The API fails with its own words, and with our credential in them."""
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {}
        for status in (400, 401, 403, 404, 500):
            w.wire.answer = lambda _s, s=status: outbound_guard.Answer(
                status_code=s, body=json.dumps({
                    "code": 57, "message": f"{WORDS} {f.S_ACCESS}"}).encode())
            out[str(status)] = await _door(w.a, ADA, pid)
        w.wire.answer = lambda _s: outbound_guard.Answer(status_code=200, body=b"<html>" + WORDS.encode())
        out["html"] = await _door(w.a, ADA, pid)
        w.wire.answer = lambda _s: httpx.ConnectError(f"{WORDS} {f.S_ACCESS}")
        out["down"] = await _door(w.a, ADA, pid)
        w.wire.answer = lambda _s: outbound_guard.Answer(
            status_code=429, body=WORDS.encode(), headers={"Retry-After": "7"})
        out["busy"] = await _door(w.a, ADA, pid)
        return {"out": out, "audit": conn1._audit(w, pid)}

    got = _run(w, go)
    busy, down = got["out"].pop("busy"), got["out"].pop("down")
    for answer in got["out"].values():
        _said(answer, 502, "api_failed")
    _said(down, 502, "api_no_answer")
    _said(busy, 429, "api_rate_limited")
    printed = capfd.readouterr()
    blob = json.dumps([got, busy, down], default=str) + printed.out + printed.err + caplog.text
    for secret in (*f.SENTINELS, "SECRET-WORDS", "secret-host"):
        assert secret not in blob, secret


def test_r8_the_limits_of_the_seam_hold(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {}
        ran = [await _door(w.a, ADA, pid) for _ in range(api_egress.API_MEMBER_CALLS_PER_MINUTE + 1)]
        out["ran"], out["busy"] = ran[:-1], ran[-1]
        w.redis.data.clear()
        await _door(w.a, ADA, pid)
        # The one daily counter of the connection, at its end.
        for key in [k for k in w.redis.data if f":{api_egress.BUDGET_NAMESPACE}:" in k]:
            w.redis.data[key] = 10**9
            out["counter"] = key
        before = len(w.wire.sent)
        out["day"] = await _door(w.a, ADA, pid)
        w.redis.down = True
        out["down"] = await _door(w.a, ADA, pid)
        out["sent"] = len(w.wire.sent) - before
        return out

    got = _run(w, go)
    assert {s for s, _ in got["ran"]} == {200}
    _said(got["busy"], 429, "api_rate_limited")
    assert "counter" in got, sorted(w.redis.data)
    _said(got["day"], 429, "api_daily_limit")
    assert "tomorrow" in got["day"][1]["message"]
    _said(got["down"], 503, "api_unavailable")
    assert got["sent"] == 0


# ── The daily share of one app (CONN-3b) ───────────────────────────────────


def _small_day(monkeypatch: Any) -> int:
    """Zoho Books with a day of 24 calls: 12 for a member, 18 for all, and the share of an app."""
    books = api_templates.TEMPLATES["zoho_books"]
    small = replace(books, limits=replace(books.limits, per_day=48))
    monkeypatch.setattr(api_templates, "TEMPLATES",
                        {**api_templates.TEMPLATES, "zoho_books": small})
    assert (api_egress.member_budget(small), api_egress.members_budget(small)) == (12, 18)
    return api_egress.app_budget(small)


def _spent(w: Any, org: str, namespace: str) -> dict[str, int]:
    """The daily counters of *namespace* of *org*, from the keys of the prefix wrapper."""
    return {k: int(v) for k, v in w.redis.data.items() if k.startswith(f"cc:{org}:{namespace}:")}


def _app_is_done(got: tuple[int, Any]) -> None:
    assert got == (429, {"code": "api_daily_limit", "message": (
        "This app used its part of Zoho Books for today, so try again tomorrow.")})


async def _chat(org: str, who: str) -> dict[str, Any]:
    return await api_connections.read_for(
        f.user(email=who, org=org), "zoho_books",
        api_connections.chat_body("list_invoices", {}, False))


def test_r8_an_app_that_loops_leaves_the_reads_of_the_chat_and_of_other_apps(
        world, monkeypatch) -> None:
    """A11 and A12. The loop spends its own share, and then it spends nothing that others use."""
    w = world
    cap = _small_day(monkeypatch)

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        other = await _installed(w.a, OWEN)
        await _approved(w, other)
        out: dict[str, Any] = {"ran": [await _door(w.a, ADA, pid) for _ in range(cap)]}
        held = dict(w.redis.data)
        # Far more tries than the 60 calls of a minute and the 24 calls of the day.
        out["loop"] = [await _door(w.a, ADA, pid) for _ in range(90)]
        out["moved"] = {k: v for k, v in w.redis.data.items() if held.get(k) != v}
        out["sent"] = len(w.wire.sent)
        out["other_app"] = await _door(w.a, ADA, other)
        out["chat"] = (await _chat(w.a, ADA))["status"]
        out["audit"] = conn1._audit(w, pid)[-1]
        return out

    got = _run(w, go)
    assert cap == 6 and {s for s, _ in got["ran"]} == {200}
    for answer in got["loop"]:
        _app_is_done(answer)
    assert got["moved"] == {} and got["sent"] == cap
    assert got["other_app"][0] == 200 and got["chat"] == 200
    assert got["audit"]["live"] == "app_budget"
    shares = _spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE)
    assert sorted(shares.values()) == [1, cap], shares
    assert not [k for k in w.redis.data if not k.startswith(f"cc:{w.a}:")]
    for key in shares:
        assert key in w.redis.ends, "the counter has no end"


def test_r8_nothing_resets_the_share_of_an_app(world, monkeypatch) -> None:
    """A13. One counter for the app and the connection row, whoever reads and however."""
    w = world
    cap = _small_day(monkeypatch)

    async def go() -> dict[str, Any]:
        await _seed(w.a)
        pid, mid = await _published(w.a, OWEN)
        assert (await _ask(w.a, pid, 1))[0] == 202
        await _approved(w, pid)
        assert (await _install_org(w.a, pid))[0] == 201
        out: dict[str, Any] = {}
        # Two members, and the id of the app in capital letters. Each call counts once.
        readers = [(ADA, pid), (OWEN, pid), (ADA, pid.upper()), (OWEN, pid.upper())]
        out["ran"] = []
        for i in range(cap + 4):
            who, spelled = readers[i % len(readers)]
            out["ran"].append(await _door(w.a, who, spelled))
        out["each"] = [await _door(w.a, who, spelled) for who, spelled in readers]
        # A new install of the same version.
        with w.p.admin_engine.begin() as c:
            # The org install, and the private one of the owner.
            assert c.execute(text("DELETE FROM package_install WHERE app_id = CAST(:p AS uuid)"),
                             {"p": pid}).rowcount >= 1
        assert (await _install_org(w.a, pid))[0] == 201
        out["reinstall"] = await _door(w.a, ADA, pid)
        # A new version, approved and installed.
        saved = await _pkg_call("save_draft", w.a, OWEN, _PUBLISHER, package_id=pid,
                                payload=_manifest(mid, purpose="Wider."))
        assert saved[0] == 200, saved
        assert (await _pkg_call("publish", w.a, OWEN, _PUBLISHER, package_id=pid,
                                payload={}))[0] == 200
        assert (await _install_org(w.a, pid))[0] == 202
        assert (await _decide("approve", w.a, pid, 2))[0] == 200
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE package_install SET version = 2 "
                           "WHERE app_id = CAST(:p AS uuid) AND scope_kind = 'org'"), {"p": pid})
        await _approved(w, pid, 2)
        out["version 2"] = await _door(w.a, ADA, pid)
        # Another account on the same connection.
        await _reconnect(w)
        await _approved(w, pid, 2)
        out["reconnect"] = await _door(w.a, ADA, pid)
        out["sent"] = len(w.wire.sent)
        return out

    got = _run(w, go)
    statuses = [s for s, _ in got["ran"]]
    # An id in capital letters reads as the same app, or the app is not found.
    assert set(statuses) <= {200, 404, 429} and statuses.count(200) <= cap, statuses
    assert got["each"][0][0] == got["each"][1][0] == 429, got["each"]
    assert all(s in (404, 429) for s, _ in got["each"]), got["each"]
    for case in ("reinstall", "version 2", "reconnect"):
        _app_is_done(got[case])
    shares = _spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE)
    assert list(shares.values()) == [cap] and got["sent"] == cap, shares


def test_r8_an_app_with_two_connections_has_a_share_for_each(world) -> None:
    """A22. The share on Zoho Books is spent, and the app still reads its other API. Both
    connections have a day of 500, so one counter for the two refuses the second read."""
    w = world
    acme = "api:jsonplaceholder"
    cap = api_egress.app_budget(api_templates.TEMPLATES["zoho_books"])

    def _answer(sent: Any) -> Any:
        if "zoho" in sent.host:
            return outbound_guard.Answer(status_code=200, body=f.books_page(1))
        return outbound_guard.Answer(status_code=200, body=b'[{"id": 1, "title": "one"}]')

    w.wire.answer = _answer

    async def go() -> dict[str, Any]:
        await _seed(w.a)
        made = await f.call_connect(f.user(email=ADA, org=w.a, perms=f.CONNECT_PERMS),
                                    f.connect_body(f.org_draft("key_header"), key=f.S_KEY))
        assert made.status_code == 200, made.text
        pid = await _installed(w.a, OWEN, also=(acme, "integration:jsonplaceholder.list_posts"))
        await _approved(w, pid)
        await _approved(w, pid, provider=acme)
        out: dict[str, Any] = {"first": await _door(w.a, ADA, pid)}
        # The loop on Zoho Books took the rest of the share.
        (books,) = _spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE)
        w.redis.data[books] = cap
        out["books"] = await _door(w.a, ADA, pid)
        out["acme"] = await _door(w.a, ADA, pid, action="more", body={"limit": "1"})
        out["shares"] = _spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE)
        out["books_after"] = await _door(w.a, ADA, pid)
        return out

    got = _run(w, go)
    assert cap == 125 and got["first"][0] == 200, got["first"]
    _app_is_done(got["books"])
    _app_is_done(got["books_after"])
    assert got["acme"][0] == 200, got["acme"]
    assert got["acme"][1]["result"] == [{"id": 1, "title": "one"}]
    assert sorted(got["shares"].values()) == [1, cap]


def _minute(w: Any) -> int:
    """All calls that the minute limiter of the API counted: each member, the org and each
    window, so a new minute inside the test changes nothing."""
    return sum(_spent(w, w.a, api_egress.API_NAMESPACE).values())


def test_r8_a_read_that_the_minute_refused_costs_the_app_nothing(world, monkeypatch) -> None:
    """A14. A call that the minute limiter refused is given back. The refusals take nothing
    of the next minute, so they need no count of their own."""
    w = world
    _small_day(monkeypatch)
    clock = [1_800_000_000.0]
    monkeypatch.setattr(mcp_tools, "_now", lambda: clock[0])

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {"ran": [await _door(w.a, ADA, pid)]}
        for key in _spent(w, w.a, api_egress.API_NAMESPACE):
            w.redis.data[key] = api_egress.API_MEMBER_CALLS_PER_MINUTE
        out["loop"] = [await _door(w.a, ADA, pid) for _ in range(20)]
        out["share"] = _spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE)
        clock[0] += mcp_tools.RATE_WINDOW_S
        out["ran"].append(await _door(w.a, ADA, pid))
        out["chat"] = (await _chat(w.a, ADA))["status"]
        return out

    got = _run(w, go)
    for answer in got["loop"]:
        _said(answer, 429, "api_rate_limited")
    assert list(got["share"].values()) == [1]
    assert [s for s, _ in got["ran"]] == [200, 200] and got["chat"] == 200


@pytest.mark.parametrize(("namespace", "spent"), [
    (api_egress.MEMBER_BUDGET_NAMESPACE, 12), (api_egress.BUDGET_NAMESPACE, 18)])
def test_r8_a_loop_on_a_spent_day_stops_at_the_share_of_the_app(
        world, monkeypatch, namespace: str, spent: int) -> None:
    """A21. The day of the member, or of all members, is spent before the app is at its share.
    Each refused call took one of the minute, so it costs the app one too. The loop then
    stops at the share, and the minute counter stops with it."""
    w = world
    cap = _small_day(monkeypatch)

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        assert (await _door(w.a, ADA, pid))[0] == 200
        for key in _spent(w, w.a, namespace):
            w.redis.data[key] = spent
        out: dict[str, Any] = {"day": [await _door(w.a, ADA, pid) for _ in range(cap - 1)],
                               "minute": _minute(w)}
        out["loop"] = [await _door(w.a, ADA, pid) for _ in range(90)]
        out["after"] = _minute(w)
        out["left"] = _spent(w, w.a, namespace)
        return out

    got = _run(w, go)
    for answer in got["day"]:
        _said(answer, 429, "api_daily_limit")
        assert "This app used" not in answer[1]["message"]
    for answer in got["loop"]:
        _app_is_done(answer)
    # The member counter and the org counter of the limiter each hold the calls of the share.
    assert got["minute"] == got["after"] == 2 * cap
    assert list(_spent(w, w.a, api_egress.APP_BUDGET_NAMESPACE).values()) == [cap]
    assert list(got["left"].values()) == [spent] and len(w.wire.sent) == 1


def test_r8_a_share_that_cannot_count_sends_nothing(world, monkeypatch) -> None:
    """Redis answers for each other counter, and not for the share of the app. The read fails
    closed with the answer of the other counters (``spend_day``)."""
    w = world
    real = f._Pipe.incr

    def _broken(self: Any, key: str, amount: int = 1) -> Any:
        if f":{api_egress.APP_BUDGET_NAMESPACE}:" in key:
            raise ConnectionError("redis is down")
        return real(self, key, amount)

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        monkeypatch.setattr(f._Pipe, "incr", _broken)
        return {"down": await _door(w.a, ADA, pid), "chat": (await _chat(w.a, ADA))["status"]}

    got = _run(w, go)
    _said(got["down"], 503, "api_unavailable")
    assert got["chat"] == 200 and len(w.wire.sent) == 1


def test_r8_a_missing_scope_and_bad_arguments_get_no_request(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out = {"unknown": await _door(w.a, ADA, pid, body={"organization_id": "60002"}),
               "host": await _door(w.a, ADA, pid, body={"url": "https://evil.example.com"}),
               "shape": await _door(w.a, ADA, pid, body={"page": {"x": 1}}),
               "total": await _door(w.a, ADA, pid, body={"total": True})}
        await _seed(w.a, scopes=("ZohoBooks.settings.READ",))
        await _approved(w, pid)
        out["scope"] = await _door(w.a, ADA, pid)
        return out

    got = _run(w, go)
    _said(got.pop("scope"), 409, "api_missing_scope")
    for case, answer in got.items():
        assert answer == (422, {"code": "bad_args", "message": invoke.BAD_ARGS_TEXT,
                                "field": None}), case
    assert w.wire.sent == []


# ── The mark, the form view and the no-save rule ───────────────────────────


def test_r8_the_mark_runs_no_write_and_a_form_view_reads_nothing(world, monkeypatch) -> None:
    w = world
    monkeypatch.setattr(get_settings(), "studio_press_orgs", "*")
    body = {"data": {"site": "Pune"}}

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out = {"add": await _door(w.a, OWEN, pid, action="add", body=body),
               "find": await _door(w.a, OWEN, pid, action="find"),
               "form": await _door(w.a, ADA, pid, view="new_visit")}
        with w.p.admin_engine.connect() as c:
            out["rows"] = c.execute(text(
                "SELECT count(*) FROM studio_records r JOIN studio_objects o ON o.id = r.object_id "
                "WHERE o.package_id = CAST(:p AS uuid)"), {"p": pid}).scalar_one()
        return out

    got = _run(w, go)
    assert got["add"][1]["code"] == got["find"][1]["code"] == "source_not_open"
    assert (got["form"][0], got["form"][1]["code"]) == (422, invoke.VIEW_MISMATCH)
    assert got["rows"] == 0 and w.wire.sent == [] and w.redis.data == {}


def test_r8_an_app_that_reads_an_api_saves_nothing_for_a_member(world, monkeypatch) -> None:
    """A7 and A20. The copy rule of CONN-1 counts the read of an API. With the flag of the
    API off, the app reads nothing more, and the save stays closed: a tab that is open can
    still hold rows of the time before."""
    w = world

    async def go() -> dict[str, Any]:
        pid = await _ready(w)
        out: dict[str, Any] = {}
        token = bind_tenant(w.a)
        try:
            for value, reads, api in (("on", "*", "*"), ("api off", "*", ""), ("off", "", "*")):
                monkeypatch.setattr(get_settings(), "studio_connection_reads_orgs", reads)
                monkeypatch.setattr(get_settings(), "api_connections_orgs", api)
                async with tenant_session(w.a) as db:
                    app = await viewer.installed_app(db, viewer=ADA, app_id=pid)
                    # A later version that reads nothing. The tab of the old one stays open.
                    later = viewer.InstalledApp(id=app.id, version=2, manifest={
                        **app.manifest, "actions": app.manifest["actions"][:2], "connections": []})
                    out[value] = ((await viewer.copy_rule(db, app)).closed,
                                  (await viewer.copy_rule(db, later)).closed)
        finally:
            release_tenant(token)
        return out

    assert outside_reads(_manifest("x")).connections is True
    assert _run(w, go) == {
        "on": (True, True), "api off": (True, True), "off": (False, False)}


def test_r8_an_app_with_a_tool_of_a_workflow_still_saves(world) -> None:
    """A10. The same id with no connection name is a tool. The flag closes no save of its app."""
    w = world

    async def go() -> bool:
        await _seed(w.a)
        pid, mid = await _published(w.a, OWEN, names=False)
        token = bind_tenant(w.a)
        try:
            async with tenant_session(w.a) as db:
                app = viewer.InstalledApp(id=pid, version=1, manifest=_manifest(mid, names=False))
                return (await viewer.copy_rule(db, app)).closed
        finally:
            release_tenant(token)

    assert _run(w, go) is False


# ── The approval screen ────────────────────────────────────────────────────


def test_r8_the_queue_and_needs_you_name_the_api(world) -> None:
    w = world

    async def go() -> dict[str, Any]:
        await _seed(w.a)
        pid = await _installed(w.a, OWEN)
        out: dict[str, Any] = {
            "pid": pid, "waits": await conn1._queue(w.a), "needs": await conn1._need_rows(w.a, ADA),
            "org_b": await conn1._queue(w.b, YAN),
            "own": await _approve_account(w, w.a, pid, 1, provider=BOOKS, who=OWEN)}
        await _approved(w, pid)
        out["done"] = await conn1._queue(w.a)
        await _reconnect(w)
        out["changed"] = await conn1._queue(w.a)
        return out

    got = _run(w, go)
    pid = got["pid"]

    def need(rows: dict[str, Any]) -> dict[str, Any]:
        row = conn1._row_of(rows["account_approvals"], pid)
        assert row is not None
        return row["accounts"][0]

    first = need(got["waits"])
    assert (first["provider"], first["label"], first["state"]) == (BOOKS, "Zoho Books", "new")
    assert (first["kind"], first["added_api"]) == ("api", False)
    (account,) = first["accounts"]
    assert (account["connected_by"], account["sign_in"]) == (ADA, "account")
    assert [r for r in got["needs"] if pid in r["id"] and "Zoho Books" in r["detail"]]
    assert pid not in json.dumps(got["org_b"], default=str)
    assert got["own"][0] == 403
    assert conn1._row_of(got["done"]["account_approvals"], pid) is None
    changed = need(got["changed"])
    assert changed["state"] == "changed" and changed["accounts"][0]["connected_by"] == MEL
    blob = json.dumps([got["waits"], got["changed"]], default=str)
    assert not [s for s in (*f.SENTINELS, "zohoapis", "60001") if s in blob]
