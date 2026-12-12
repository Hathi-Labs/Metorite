"""R8 - the Integrations console read model, against a real Postgres (WS-54 IN-1).

Spec: ``project-docs/specs/integrations_console.md`` §3.2, §3.5, §4, §7.2 (IN-1)
and §9. The module under test is ``routes/integrations_connections.py``.

What this proves on a REAL Postgres, through the real router, as the
NON-privileged role of the phase-4 rehearsal (no superuser, no BYPASSRLS), with
two organizations that each hold all five sources (Zoho, a mailbox, a WhatsApp
number, an MCP server, a stored key):

- each organization lists its own five rows and none of the other's;
- a sentinel in a Zoho blob, an MCP header, a provider key and a mailbox
  credential reaches no response and no log line;
- a mailbox row has no message content;
- a disconnect of Zoho, MCP and a key works for the admin of the org, writes
  one audit event, and leaves the other org's rows alone;
- a mailbox or a WhatsApp number is 409, and another org's id is 404;
- the MCP test sends the STORED header, and a refused URL sends nothing.

Hermetic fakes agree with any SQL they are handed, so none of this is proved
without the database. ``tests/unit/test_integrations_connections.py`` holds the
rules that need no database.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_crm_connection import FakeZoho
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_servers_org_scope import graph_on_promoted  # noqa: F401

# Every test here needs the real database. Without this gate the suite ERRORS
# where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

ADMIN_A = "admin-a@in1-r8.test"
ADMIN_B = "admin-b@in1-r8.test"
PERMS = ["feature:integrations", "admin:members:read", "integrations:manage"]

S_ZOHO = "SENTINEL-ZOHO"
S_HEADER = "SENTINEL-HEADER"
S_ENV = "SENTINEL-ENVVAL"
S_KEY = "SENTINEL-KEYVAL"
S_MAIL_CRED = "SENTINEL-MAILCRED"
S_MAIL_BODY = "SENTINEL-MAILBODY"
S_MAIL_SUBJECT = "SENTINEL-MAILSUBJECT"
S_WA_CRED = "SENTINEL-WACRED"
ALL_SENTINELS = (
    S_ZOHO, S_HEADER, S_ENV, S_KEY, S_MAIL_CRED, S_MAIL_BODY, S_MAIL_SUBJECT, S_WA_CRED,
)


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed"
    )


def _user(email: str, org: str, perms: list[str] | None = None) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(PERMS if perms is None else perms),
        organization_id=org,
    )


class Seed:
    """The ids of what one org holds."""

    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.mcp = f"in1-mcp-{tag}-{uuid.uuid4().hex[:6]}"
        self.mailbox = f"box-{tag}@in1-r8.test"
        self.member = f"member-{tag}@in1-r8.test"
        self.zoho_id = ""
        self.mailbox_id = ""
        self.wa_id = ""


@pytest.fixture
def ns(graph_on_promoted, monkeypatch):  # noqa: F811 - a fixture
    """The promoted catalog, the key seam on the app role, cleaned after."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    settings = get_settings()
    for name, value in {
        "database_url": _app_dsn(graph_on_promoted),
        "crm_zoho_client_id": "1000.IN1CLIENT",
        "crm_zoho_client_secret": "in1-client-secret",
        "gateway_session_secret": "in1-session-secret-not-a-default-0123456789",
        "acb_master_key": "in1-master-key-for-the-blob",
    }.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setenv("WORKBENCH_PUBLIC_URL", "https://app.metorite.com")
    monkeypatch.setattr(key_store, "_store", None)

    from gateway.crm_sources.zoho import ZohoSource
    from gateway.routes.crm import connection as conn

    fake = FakeZoho()
    graph_on_promoted.zoho = fake
    monkeypatch.setattr(
        conn, "_source",
        lambda credential=None, transport=None: ZohoSource(
            conn.zoho_oauth_config(), credential, transport=fake.transport),
    )
    yield graph_on_promoted
    with graph_on_promoted.admin_engine.begin() as c:
        for org in (graph_on_promoted.org_a, graph_on_promoted.org_b):
            for table in ("integration_connections", "provider_keys", "mcp_servers"):
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})
            c.execute(text(
                "DELETE FROM email_messages WHERE organization_id = CAST(:o AS uuid)"),
                {"o": org})
            for table in ("email_accounts", "wa_accounts"):
                c.execute(text(
                    f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"),
                    {"o": org})


async def _seed(p: Any, org: str, tag: str, *, url: str = "https://mcp.example.com/sse") -> Seed:
    """One row in each of the five sources, each with a sentinel secret."""
    from acb_common.db import tenant_session
    from gateway.connections import store
    from gateway.crm_sources.base import SourceCredential

    s = Seed(tag)
    credential = SourceCredential(
        access_token=f"{S_ZOHO}-ACCESS-{tag}", refresh_token=f"{S_ZOHO}-REFRESH-{tag}",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        scopes=("ZohoCRM.modules.leads.READ",), provider_meta={"location": "in", "accounts_server": "https://accounts.zoho.in"},
    )
    async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
        row = await store.save_credential(
            db, org, "zoho", "crm", credential, connected_by=f"admin-{tag}@in1-r8.test",
            scopes=("ZohoCRM.modules.leads.READ",),
        )
    s.zoho_id = row.id
    with p.admin_engine.begin() as c:
        s.mailbox_id = str(c.execute(text(
            "INSERT INTO email_accounts (user_id, provider, email_address, "
            "credentials_encrypted, sync_status, sync_error, organization_id) "
            "VALUES (:u, 'microsoft', :m, :cred, 'error', "
            "'AADSTS70008 refresh token expired for ' || :m, CAST(:o AS uuid)) "
            "RETURNING id"),
            {"u": s.member, "m": s.mailbox, "cred": f"{S_MAIL_CRED}-{tag}", "o": org},
        ).scalar_one())
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "subject, body_text, from_address, to_addresses, organization_id) "
            "VALUES (CAST(:a AS uuid), :pm, 'inbox', :subj, :body, "
            "CAST('{\"email\": \"x@y.test\"}' AS jsonb), '[]'::jsonb, "
            "CAST(:o AS uuid))"),
            {"a": s.mailbox_id, "pm": f"pm-{uuid.uuid4().hex}",
             "subj": f"{S_MAIL_SUBJECT}-{tag}", "body": f"{S_MAIL_BODY}-{tag}", "o": org})
        s.wa_id = str(c.execute(text(
            "INSERT INTO wa_accounts (user_id, phone_number, phone_number_id, "
            "display_name, credentials_encrypted, provider, sync_status, "
            "organization_id) VALUES (:u, :ph, :pid, :dn, :cred, 'cloud_api', "
            "'live', CAST(:o AS uuid)) RETURNING id"),
            {"u": s.member, "ph": "+910000000001", "pid": uuid.uuid4().hex[:12],
             "dn": f"Shop {tag}", "cred": f"{S_WA_CRED}-{tag}", "o": org},
        ).scalar_one())
        c.execute(text(
            "INSERT INTO mcp_servers (name, label, transport, url, headers, "
            "env_vars, enabled, organization_id) VALUES (:name, :label, "
            "'http-sse', :url, CAST(:h AS jsonb), CAST(:e AS jsonb), true, :org)"),
            {"name": s.mcp, "label": f"Tools {tag}", "url": url, "org": org,
             "h": json.dumps({"Authorization": f"{S_HEADER}-{tag}"}),
             "e": json.dumps({"API_KEY": f"{S_ENV}-{tag}"})})
        c.execute(text(
            "INSERT INTO provider_keys (organization_id, provider, encrypted, "
            "credential_type, service) VALUES (CAST(:o AS uuid), 'apollo:api_key', "
            ":enc, 'integration', 'apollo')"),
            {"o": org, "enc": f"{S_KEY}-{tag}"})
    return s


async def _call(
    p: Any, user: Any, method: str, path: str, body: dict | None = None,
    *, router_module: Any = None,
) -> Any:
    """One request through the real router, as *user*.

    The override binds the tenant from the user, which is what
    ``_with_resolved_access`` does for a real request. The tenant never comes
    from the request. *router_module* names another router (CSY-7 calls the
    ``PATCH /integrations/mcp/{name}`` of ``gateway.routes.integrations``).
    """
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations_connections as default_mod

    mod = router_module or default_mod

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://in1.test",
            ) as client:
                return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _ids(res: Any) -> set[str]:
    assert res.status_code == 200, res.text
    return {r["id"] for r in res.json()["connections"]}


def _count(p: Any, sql: str, **params: Any) -> int:
    with p.admin_engine.connect() as c:
        return int(c.execute(text(sql), params).scalar_one())


# -- Two orgs, each its own ----------------------------------------------------


async def test_each_org_lists_only_its_five_rows(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    b = await _seed(ns, ns.org_b, "b")
    ids_a = _ids(await _call(ns, _user(ADMIN_A, ns.org_a), "GET", "/integrations/connections"))
    ids_b = _ids(await _call(ns, _user(ADMIN_B, ns.org_b), "GET", "/integrations/connections"))
    assert ids_a == {
        f"zoho:{a.zoho_id}", f"mailbox:{a.mailbox_id}", f"whatsapp:{a.wa_id}",
        f"mcp:{a.mcp}", "key:apollo",
    }
    assert ids_b == {
        f"zoho:{b.zoho_id}", f"mailbox:{b.mailbox_id}", f"whatsapp:{b.wa_id}",
        f"mcp:{b.mcp}", "key:apollo",
    }
    assert not any(i in ids_a for i in (f"mailbox:{b.mailbox_id}", f"mcp:{b.mcp}"))
    assert not any(i in ids_b for i in (f"mailbox:{a.mailbox_id}", f"mcp:{a.mcp}"))


async def test_the_rows_carry_the_contract_fields_and_sort(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "GET", "/integrations/connections")
    rows = res.json()["connections"]
    assert res.json()["unavailable"] == []
    keys = {"id", "kind", "provider", "label", "owning_app", "scope", "owner", "status",
            "last_sync_at", "last_error", "setup_href", "can_disconnect", "detail",
            # IN-8c (D98): the admin an OAuth MCP row acts as, and the offer.
            "acts_as", "can_connect",
            # INT-WALK-2: the last Test of an MCP row, null on every other row,
            # and the flag of the console, false on every other row.
            "last_test", "test_state",
            # WS-STU I9b-2: the id and the consent of an org row of the registry.
            "connection_id", "consent_id",
            # CSY-12: the health of an MCP row, null with MCP_SERVER_HEALTH_ORGS off.
            "health",
            # FLOW-1 (§3.11.3): the state of an api: row. None on each other row.
            "attention", "reasons", "missing",
            # LCJ-1b (task 5826): the first fresh poll of a paired link row.
            "link_first_poll_at",
            # LCJ-5 (task 5879): the state of a link row that needs an admin.
            "link_attention"}
    assert all(set(r) == keys for r in rows)
    assert all(r["health"] is None for r in rows)
    assert all(r["attention"] is None and r["reasons"] == [] for r in rows
               if not r["provider"].startswith("api:"))
    assert [(r["owning_app"], r["label"].lower()) for r in rows] == sorted(
        (r["owning_app"], r["label"].lower()) for r in rows)
    by_id = {r["id"]: r for r in rows}
    zoho = by_id[f"zoho:{a.zoho_id}"]
    assert (zoho["kind"], zoho["owning_app"], zoho["scope"], zoho["status"]) == (
        "oauth", "crm", "org", "connected")
    assert zoho["owner"] == "admin-a@in1-r8.test" and zoho["setup_href"] == "/crm"
    assert zoho["detail"] == {"location": "in", "scopes": "1"} and zoho["can_disconnect"]
    # WS-STU I9b-2: an org row of the registry carries its id and its consent.
    assert zoho["connection_id"] == str(a.zoho_id)
    assert len(str(uuid.UUID(zoho["consent_id"]))) == 36
    mail = by_id[f"mailbox:{a.mailbox_id}"]
    assert (mail["kind"], mail["provider"], mail["scope"], mail["owner"]) == (
        "mailbox", "outlook", "member", a.member)
    assert (mail["status"], mail["last_error"], mail["setup_href"]) == (
        "needs_reconnect", "auth_failed", "/email")
    assert mail["label"] == a.mailbox and not mail["can_disconnect"]
    assert mail["connection_id"] is None and mail["consent_id"] is None
    wa = by_id[f"whatsapp:{a.wa_id}"]
    # D241.18 (QW-4): the number is of another member, so the admin gets no
    # link. No row sends a member into the WhatsApp app.
    assert (wa["kind"], wa["status"], wa["label"], wa["owner"], wa["setup_href"]) == (
        "whatsapp", "connected", "Shop a", a.member, None)
    assert not wa["can_disconnect"]
    # The owner of the number gets the API keys view, which disconnects it. The
    # link names the WhatsApp tile, so the view opens it.
    mine = await _call(ns, _user(a.member, ns.org_a), "GET", "/integrations/connections")
    own = {r["id"]: r for r in mine.json()["connections"]}[f"whatsapp:{a.wa_id}"]
    assert own["setup_href"] == "/integrations?view=keys&service=whatsapp"
    mcp = by_id[f"mcp:{a.mcp}"]
    # H-300: a server moved from mcp_servers keeps its behaviour, so the
    # switch reads "false". MCP-C2: so does the read-only key.
    assert mcp["detail"] == {
        "name": a.mcp, "transport": "http-sse", "agent_scope": "*", "host": "mcp.example.com",
        "always_confirm": "false", "read_only_key": "false"}
    assert mcp["connection_id"] and uuid.UUID(mcp["consent_id"])     # I9b-2
    key = by_id["key:apollo"]
    assert (key["kind"], key["status"], key["scope"]) == ("api_key", "configured", "org")


# -- No credential, no message, no log -----------------------------------------


async def test_no_sentinel_reaches_a_response_or_a_log(ns, app_engine, monkeypatch) -> None:  # noqa: F811
    import structlog
    from gateway import outbound_guard

    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _seed(ns, ns.org_b, "b")
    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    net = _Net().install(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    bodies: list[str] = []
    with structlog.testing.capture_logs() as logs:
        bodies.append((await _call(ns, user, "GET", "/integrations/connections")).text)
        tested = await _call(ns, user, "POST", f"/integrations/mcp/{a.mcp}/test")
        bodies.append(tested.text)
        for conn_id in (f"mailbox:{a.mailbox_id}", f"whatsapp:{a.wa_id}"):
            bodies.append((await _call(
                ns, user, "POST", f"/integrations/connections/{conn_id}/disconnect")).text)
        for conn_id in (f"zoho:{a.zoho_id}", f"mcp:{a.mcp}", "key:apollo"):
            bodies.append((await _call(
                ns, user, "POST", f"/integrations/connections/{conn_id}/disconnect")).text)
    assert net.requests, "the test must have reached the fake transport"
    everything = "\n".join(bodies) + "\n" + repr(logs)
    for sentinel in ALL_SENTINELS:
        assert sentinel not in everything, f"{sentinel} leaked into a response or a log"
    assert S_MAIL_CRED.lower() not in everything.lower()
    # A provider's free text never reaches last_error.
    assert "AADSTS" not in everything


async def test_a_mailbox_row_has_no_message_content(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "GET", "/integrations/connections")
    mail = next(r for r in res.json()["connections"] if r["id"] == f"mailbox:{a.mailbox_id}")
    blob = json.dumps(mail)
    assert S_MAIL_SUBJECT not in blob and S_MAIL_BODY not in blob
    assert set(mail["detail"]) == {"provider"}


# -- Floors ----------------------------------------------------------------------


async def test_the_floors_hold_against_the_real_router(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    member = _user("plain@in1-r8.test", ns.org_a, ["feature:integrations"])
    reader = _user("reader@in1-r8.test", ns.org_a, ["feature:integrations", "admin:members:read"])
    assert (await _call(ns, member, "GET", "/integrations/connections")).status_code == 403
    for path in (f"/integrations/connections/zoho:{a.zoho_id}/disconnect",
                 f"/integrations/mcp/{a.mcp}/test"):
        assert (await _call(ns, member, "POST", path)).status_code == 403, path
        assert (await _call(ns, reader, "POST", path)).status_code == 403, path
    rows = (await _call(ns, reader, "GET", "/integrations/connections")).json()["connections"]
    assert rows and not any(r["can_disconnect"] for r in rows), (
        "a reader without integrations:manage must not be offered a disconnect")
    # Zoho, and the MCP server that the first read moved from mcp_servers (IN-4).
    assert _count(ns, "SELECT count(*) FROM integration_connections "
                      "WHERE organization_id = CAST(:o AS uuid) AND status = 'connected'",
                  o=ns.org_a) == 2


# -- Disconnect ------------------------------------------------------------------


@pytest.fixture
def audit(monkeypatch):
    events: list[Any] = []
    import acb_audit

    monkeypatch.setattr(acb_audit, "record", events.append)
    return events


async def test_zoho_disconnect_revokes_clears_the_blob_and_audits(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    b = await _seed(ns, ns.org_b, "b")
    ns.zoho.requests.clear()
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST",
                      f"/integrations/connections/zoho:{a.zoho_id}/disconnect")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "disconnected" and res.json()["can_disconnect"] is False
    revokes = [r for r in ns.zoho.requests if r.url.path.endswith("/token/revoke")]
    assert len(revokes) == 1 and f"{S_ZOHO}-REFRESH-a".encode() in revokes[0].content
    with ns.admin_engine.connect() as c:
        rows = {str(r[0]): (r[1], r[2]) for r in c.execute(text(
            "SELECT id, status, credentials_encrypted FROM integration_connections"))}
    assert rows[a.zoho_id] == ("disconnected", None)
    assert rows[b.zoho_id][0] == "connected" and rows[b.zoho_id][1], "org B must be untouched"
    (event,) = audit
    assert event.actor == f"user:{ADMIN_A}" and event.target == f"zoho:{a.zoho_id}"
    assert event.organization_id == ns.org_a and event.action == "integration.disconnect"
    assert event.payload["organization_id"] == ns.org_a


async def test_mcp_disconnect_removes_only_the_callers_row(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    b = await _seed(ns, ns.org_b, "b")
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST",
                      f"/integrations/connections/mcp:{a.mcp}/disconnect")
    assert (res.status_code, res.json()) == (200, {"removed": True})
    assert _count(ns, "SELECT count(*) FROM mcp_servers WHERE name = :n", n=a.mcp) == 0
    assert _count(ns, "SELECT count(*) FROM mcp_servers WHERE name = :n", n=b.mcp) == 1
    assert len(audit) == 1 and audit[0].target == f"mcp:{a.mcp}"


async def test_key_disconnect_removes_only_the_callers_service_keys(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, "a")
    await _seed(ns, ns.org_b, "b")
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST",
                      "/integrations/connections/key:apollo/disconnect")
    assert (res.status_code, res.json()) == (200, {"removed": True}), res.text
    sql = "SELECT count(*) FROM provider_keys WHERE organization_id = CAST(:o AS uuid)"
    assert _count(ns, sql, o=ns.org_a) == 0
    assert _count(ns, sql, o=ns.org_b) == 1
    assert len(audit) == 1 and audit[0].target == "key:apollo"
    again = await _call(ns, _user(ADMIN_A, ns.org_a), "POST",
                        "/integrations/connections/key:apollo/disconnect")
    assert again.status_code == 404 and len(audit) == 1


async def test_a_member_connection_is_409_and_nothing_changes(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    user = _user(ADMIN_A, ns.org_a)
    owner = _user(a.member, ns.org_a)
    # D241.18 (QW-4): only the owner of a number gets a link, to the API keys view.
    for caller, conn_id, href in (
        (user, f"mailbox:{a.mailbox_id}", "/email"),
        (user, f"whatsapp:{a.wa_id}", None),
        (owner, f"whatsapp:{a.wa_id}", "/integrations?view=keys&service=whatsapp"),
    ):
        res = await _call(ns, caller, "POST", f"/integrations/connections/{conn_id}/disconnect")
        assert res.status_code == 409, res.text
        assert res.json()["detail"] == {"code": "member_connection", "setup_href": href}
    assert _count(ns, "SELECT count(*) FROM wa_accounts WHERE id = CAST(:i AS uuid)",
                  i=a.wa_id) == 1
    assert _count(ns, "SELECT count(*) FROM email_accounts WHERE id = CAST(:i AS uuid)",
                  i=a.mailbox_id) == 1
    assert audit == []


async def test_an_unknown_id_or_another_orgs_id_is_404(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, "a")
    b = await _seed(ns, ns.org_b, "b")
    user = _user(ADMIN_A, ns.org_a)
    for conn_id in (
        f"zoho:{b.zoho_id}", f"mailbox:{b.mailbox_id}", f"whatsapp:{b.wa_id}",
        f"mcp:{b.mcp}", "mcp:no-such-server", f"zoho:{uuid.uuid4()}", "zoho:not-a-uuid",
        "nonsense", "key:no-such-service",
    ):
        res = await _call(ns, user, "POST", f"/integrations/connections/{conn_id}/disconnect")
        assert res.status_code == 404, (conn_id, res.status_code, res.text)
    assert _count(ns, "SELECT count(*) FROM mcp_servers WHERE name = :n", n=b.mcp) == 1
    assert _count(ns, "SELECT count(*) FROM integration_connections "
                      "WHERE status = 'connected'") == 2
    assert audit == []
    # A prefix that does not match the row's provider is 404 too.
    wrong = await _call(ns, user, "POST", "/integrations/connections/github:"
                        f"{(await _zoho_of(ns, ns.org_a))}/disconnect")
    assert wrong.status_code == 404


async def _zoho_of(p: Any, org: str) -> str:
    with p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT id FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": org}).scalar_one())


# -- The MCP test ------------------------------------------------------------------


class _Net:
    """Records each request that reaches a transport."""

    def __init__(self, status: int = 200) -> None:
        self.requests: list[httpx.Request] = []
        self.status = status

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _Net:
        real = httpx.AsyncClient

        def _handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return httpx.Response(self.status, stream=httpx.ByteStream(b"{}"))

        def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
            if kwargs.get("base_url") == "http://in1.test":
                return real(*args, **kwargs)  # the test's own client to the app
            kwargs.pop("transport", None)
            return real(*args, transport=httpx.MockTransport(_handle), **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", _client)
        return self


async def test_the_mcp_test_sends_the_stored_header(ns, app_engine, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard

    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    sent: list[httpx.Request] = []

    # Task 4625: the Test is an MCP handshake, so the fake speaks MCP.
    def _speaks_mcp(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if request.method != "POST":
            return httpx.Response(405)
        msg = json.loads(request.content)
        if "id" not in msg:
            return httpx.Response(202)
        result: dict = {"tools": [{"name": "one", "inputSchema": {"type": "object"}}]}
        if msg["method"] == "initialize":
            result = {"protocolVersion": msg["params"]["protocolVersion"],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "f", "version": "1"}}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})

    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp))
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{a.mcp}/test")
    assert (res.status_code, res.json()) == (200, {"ok": True, "tools": 1, "error": None})
    posts = [r for r in sent if r.method == "POST"]
    assert posts and all(r.headers["authorization"] == f"{S_HEADER}-a" for r in posts), (
        "the STORED header must be sent")
    assert S_HEADER not in res.text
    # Org B's server is not reachable by name from org A.
    b = await _seed(ns, ns.org_b, "b")
    before = len(sent)
    other = await _call(ns, _user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{b.mcp}/test")
    assert other.status_code == 404 and len(sent) == before


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://169.254.169.254/", "http://10.0.0.1/", "http://[::1]/",
])
async def test_the_mcp_test_refuses_a_guard_refused_url_and_sends_nothing(
    url, ns, app_engine, monkeypatch,  # noqa: F811
) -> None:
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a", url=url)
    net = _Net().install(monkeypatch)
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{a.mcp}/test")
    assert res.status_code == 200 and res.json()["ok"] is False
    assert res.json()["error"] == "url_refused" and res.json()["tools"] is None
    assert net.requests == []
    assert S_HEADER not in res.text


# -- Key rows: one grouping, a reason for a lock, and the names -------------------


def _seed_key(p: Any, org: str, provider: str, service: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO provider_keys (organization_id, provider, encrypted, "
            "credential_type, service) VALUES (CAST(:o AS uuid), :p, :enc, "
            "'integration', :s)"),
            {"o": org, "p": provider, "enc": f"{S_KEY}-x", "s": service})


async def test_a_listed_removable_key_row_is_always_removable(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, "a")
    _seed_key(ns, ns.org_a, "apollo:extra", "somethingelse")  # service differs from prefix
    _seed_key(ns, ns.org_a, "legacyplain", "legacyplain")  # no colon
    user = _user(ADMIN_A, ns.org_a)
    rows = (await _call(ns, user, "GET", "/integrations/connections")).json()["connections"]
    keys = {r["id"]: r for r in rows if r["kind"] == "api_key"}
    assert keys["key:apollo"]["detail"]["keys"] == "2"
    assert keys["key:apollo"]["detail"]["key_names"] == "apollo:api_key, apollo:extra"
    assert S_KEY not in json.dumps(keys)
    assert keys["key:legacyplain"]["can_disconnect"] is False
    assert "key:somethingelse" not in keys
    for row_id, row in keys.items():
        if row["can_disconnect"]:
            res = await _call(ns, user, "POST", f"/integrations/connections/{row_id}/disconnect")
            assert res.status_code == 200, (row_id, res.text)


async def test_a_locked_key_is_409_with_a_reason_and_stays(ns, app_engine, monkeypatch) -> None:  # noqa: F811
    from gateway.routes import settings as settings_routes

    _assert_non_priv(app_engine)
    _seed_key(ns, ns.org_a, "github:token", "github")
    monkeypatch.setattr(settings_routes, "byok_writes_allowed", lambda: False)
    res = await _call(ns, _user(ADMIN_A, ns.org_a), "POST",
                      "/integrations/connections/key:github/disconnect")
    assert res.status_code == 409, res.text
    detail = res.json()["detail"]
    assert detail["code"] == "key_locked" and detail["message"].endswith(".")
    assert _count(ns, "SELECT count(*) FROM provider_keys WHERE provider = 'github:token'") == 1


# -- CSY-7: the description of an MCP server, edited in place --------------------


def _meta_description(p: Any, org: str, name: str) -> Any:
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT provider_meta FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).first()
    return None if row is None else (row[0] or {}).get("description")


async def _patch_mcp(p: Any, user: Any, name: str, body: dict) -> Any:
    from gateway.routes import integrations as integrations_routes

    return await _call(p, user, "PATCH", f"/integrations/mcp/{name}", body,
                       router_module=integrations_routes)


async def test_an_admin_edit_of_the_description_persists_in_provider_meta(ns, app_engine, audit) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    res = await _patch_mcp(ns, _user(ADMIN_A, ns.org_a), a.mcp,
                           {"description": "  Orders and invoices of the shop.  "})
    assert res.status_code == 200, res.text
    assert res.json()["description"] == "Orders and invoices of the shop."
    assert _meta_description(ns, ns.org_a, a.mcp) == "Orders and invoices of the shop."
    # The list shows it, and a body of the description alone leaves the switches.
    rows = (await _call(ns, _user(ADMIN_A, ns.org_a), "GET",
                        "/integrations/connections")).json()["connections"]
    (row,) = [r for r in rows if r["id"] == f"mcp:{a.mcp}"]
    assert row["detail"]["description"] == "Orders and invoices of the shop."
    assert [e.action for e in audit] == ["integration.mcp.description"]
    assert "Orders" not in json.dumps(audit[0].payload)


async def test_org_b_cannot_change_the_description_of_org_a(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _seed(ns, ns.org_b, "b")
    await _patch_mcp(ns, _user(ADMIN_A, ns.org_a), a.mcp, {"description": "Mine."})
    res = await _patch_mcp(ns, _user(ADMIN_B, ns.org_b), a.mcp, {"description": "Stolen."})
    assert res.status_code == 404, res.text
    assert _meta_description(ns, ns.org_a, a.mcp) == "Mine."
    assert _meta_description(ns, ns.org_b, a.mcp) is None


async def test_a_member_without_manage_gets_403_and_nothing_changes(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _patch_mcp(ns, _user(ADMIN_A, ns.org_a), a.mcp, {"description": "Before."})
    reader = _user("reader-a@in1-r8.test", ns.org_a, ["feature:integrations", "admin:members:read"])
    res = await _patch_mcp(ns, reader, a.mcp, {"description": "After."})
    assert res.status_code == 403, res.text
    assert _meta_description(ns, ns.org_a, a.mcp) == "Before."


# -- CSY-8: the use counts of an MCP server, for the panel -------------------------


@pytest.fixture
def use_redis(monkeypatch):
    """A fake Redis under the tenant wrapper. The database half is real."""
    from acb_common import mcp_use
    from acb_common.tenant_redis import TenantRedis

    from tests.unit.test_mcp_use_counter import FakeRedis

    fake = FakeRedis()
    monkeypatch.setattr(mcp_use, "_client", lambda: TenantRedis(fake))
    return fake


async def _use(p: Any, user: Any, name: str) -> Any:
    from gateway.routes import integrations as integrations_routes

    return await _call(p, user, "GET", f"/integrations/mcp/{name}/use",
                       router_module=integrations_routes)


async def test_an_admin_reads_the_seven_days_of_a_server_of_the_org(ns, app_engine, use_redis) -> None:  # noqa: F811
    from acb_common import mcp_use

    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await mcp_use.count_call(ns.org_a, a.mcp)
    await mcp_use.count_call(ns.org_a, a.mcp)
    await mcp_use.count_left_out(ns.org_a, a.mcp, "mail")
    res = await _use(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["available"] is True and len(body["days"]) == 7
    assert body["calls_7d"] == 2 and body["left_out_7d"]["mail"] == 1
    assert body["days"][-1]["calls"] == 2 and body["last_call_at"]


async def test_org_b_gets_404_for_a_server_of_org_a_and_reads_no_count(ns, app_engine, use_redis) -> None:  # noqa: F811
    from acb_common import mcp_use

    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _seed(ns, ns.org_b, "b")
    await mcp_use.count_call(ns.org_a, a.mcp)
    res = await _use(ns, _user(ADMIN_B, ns.org_b), a.mcp)
    assert res.status_code == 404, res.text
    assert not [k for op, k in use_redis.log if op == "mget" and ns.org_b in k], "no read for a 404"


async def test_the_use_read_is_403_without_manage_on_the_real_database(ns, app_engine, use_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    reader = _user("reader-a@in1-r8.test", ns.org_a, ["feature:integrations", "admin:members:read"])
    res = await _use(ns, reader, a.mcp)
    assert res.status_code == 403, res.text
    assert use_redis.log == []


async def test_a_redis_fault_gives_zeros_and_not_available_with_200(ns, app_engine, use_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    use_redis.fail.add("mget")
    res = await _use(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    assert res.json()["available"] is False and res.json()["calls_7d"] == 0


# -- CSY-9: what the chat reads about an MCP server, for the panel ------------------


async def _brief(p: Any, user: Any, name: str) -> Any:
    from gateway.routes import integrations as integrations_routes

    return await _call(p, user, "GET", f"/integrations/mcp/{name}/brief",
                       router_module=integrations_routes)


@pytest.fixture
def tools_redis(monkeypatch):
    """A fake Redis under the tenant wrapper, for the tool-list cache of ``mcp_tools``."""
    from acb_common.tenant_redis import TenantRedis
    from gateway.connections import mcp_tools

    from tests.unit.test_mcp_use_counter import FakeRedis

    fake = FakeRedis()
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(fake))
    return fake


async def _cache_tools(p: Any, fake: Any, org: str, name: str, tools: list[dict]) -> None:
    """Put a ``tools/list`` of the server of NOW in the cache, as a refresh does."""
    from acb_common.tenant_redis import TenantRedis, organization_scope
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_tools

    async with tenant_engine_scope(_app_dsn(p)):
        (server,) = [s for s in await mcp_registry.list_servers(org) if s.name == name]
    value = json.dumps({"v": mcp_tools.CACHE_VERSION, "tools": tools, "truncated": False,
                        "fetched_at": mcp_tools._now(), "identity": mcp_tools._identity(server)})
    with organization_scope(org):
        await TenantRedis(fake).set(mcp_tools._key("tools", name), value)
    fake.log.clear()


async def test_the_brief_is_the_chat_builder_with_the_cached_tool_names(ns, app_engine, tools_redis) -> None:  # noqa: F811
    from acb_skills import server_brief

    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _patch_mcp(ns, _user(ADMIN_A, ns.org_a), a.mcp, {"description": "Orders of the shop."})
    await _cache_tools(ns, tools_redis, ns.org_a, a.mcp, [
        {"name": "search_orders", "annotations": {"readOnlyHint": True}},
        {"name": "delete_order", "annotations": {"destructiveHint": True}},
        {"name": "update_order", "annotations": {"destructiveHint": False}},
    ])
    res = await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["brief"] == server_brief.server_brief(
        "Tools a", a.mcp, "Orders of the shop.", ["search_orders", "delete_order", "update_order"])
    assert body["in_chat"] is True and body["tools_listed"] is True
    assert body["instructions_shown"] is False
    assert body["destructive_tools"] == ["delete_order"]
    assert S_HEADER not in res.text and "mcp.example.com" not in res.text


async def test_the_brief_of_a_server_with_no_cached_list_has_no_tool_line(ns, app_engine, tools_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    res = await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["tools_listed"] is False and body["destructive_tools"] == []
    assert body["brief"].startswith(f"- Tools a ({a.mcp})") and "Tools (named" not in body["brief"]


async def test_org_b_gets_404_for_the_brief_of_a_server_of_org_a(ns, app_engine, tools_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    await _seed(ns, ns.org_b, "b")
    await _cache_tools(ns, tools_redis, ns.org_a, a.mcp, [{"name": "delete_order",
                                                           "annotations": {"destructiveHint": True}}])
    res = await _brief(ns, _user(ADMIN_B, ns.org_b), a.mcp)
    assert res.status_code == 404, res.text
    assert "delete_order" not in res.text
    assert tools_redis.log == [], "no cache read for a 404"


async def test_the_brief_read_is_403_without_manage(ns, app_engine, tools_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    reader = _user("reader-a@in1-r8.test", ns.org_a, ["feature:integrations", "admin:members:read"])
    res = await _brief(ns, reader, a.mcp)
    assert res.status_code == 403, res.text
    assert tools_redis.log == []


async def test_a_cache_fault_gives_the_brief_with_no_tools_and_200(ns, app_engine, tools_redis) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = await _seed(ns, ns.org_a, "a")
    tools_redis.fail.add("mget")
    res = await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    assert res.json()["tools_listed"] is False and res.json()["brief"]


def _model_body() -> dict:
    return {
        "v": 1,
        "code": {"entities": [{"key": "Sales", "label": "Sales vouchers", "records": 12}]},
        "ai": {},
        "admin": {"instructions": [{"text": "Revenue is billed, not draft."}]},
    }


async def _approve_model(p: Any, org: str, name: str, *, untrusted: bool = False) -> dict:
    """Save and approve a model of the MCP row *name*, through the one seam."""
    from acb_common.db import tenant_session
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import semantic_model as sm

    body = _model_body()
    async with tenant_engine_scope(_app_dsn(p)):
        (server,) = [s for s in await mcp_registry.list_servers(org) if s.name == name]
        async with tenant_session(org) as db:
            version = await sm.save_draft(db, server.connection_id, body, "0123456789abcdef" * 4,
                                          untrusted)
        async with tenant_session(org) as db:
            await sm.approve(db, server.connection_id, version, "admin")
    return body


async def test_the_brief_holds_the_approved_model_summary_as_the_chat_does(ns, app_engine, tools_redis, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings
    from acb_skills import server_brief

    _assert_non_priv(app_engine)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    a = await _seed(ns, ns.org_a, "a")
    await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)  # moves the old row into the registry
    body = await _approve_model(ns, ns.org_a, a.mcp)
    res = await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["model_shown"] is True
    assert out["brief"] == server_brief.server_brief("Tools a", a.mcp, "", [], None, body)
    assert "Revenue is billed, not draft." in out["brief"] and "Sales vouchers" in out["brief"]
    # Org B sees none of it.
    await _seed(ns, ns.org_b, "b")
    assert (await _brief(ns, _user(ADMIN_B, ns.org_b), a.mcp)).status_code == 404


async def test_the_brief_holds_no_model_summary_with_the_model_flag_off(ns, app_engine, tools_redis, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    _assert_non_priv(app_engine)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    a = await _seed(ns, ns.org_a, "a")
    await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    await _approve_model(ns, ns.org_a, a.mcp)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    out = (await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)).json()
    assert out["model_shown"] is False and "Revenue" not in out["brief"]


async def test_the_brief_holds_no_summary_of_a_model_of_untrusted_origin(ns, app_engine, tools_redis, monkeypatch) -> None:  # noqa: F811
    """The chat leaves out a model of untrusted origin (``_mcp_models``), so the panel does too."""
    from acb_common import get_settings

    _assert_non_priv(app_engine)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    a = await _seed(ns, ns.org_a, "a")
    await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    await _approve_model(ns, ns.org_a, a.mcp, untrusted=True)
    res = await _brief(ns, _user(ADMIN_A, ns.org_a), a.mcp)
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["model_shown"] is False
    assert "Revenue" not in out["brief"] and "Sales vouchers" not in out["brief"]
