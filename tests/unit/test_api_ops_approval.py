"""API-10c (task 5219): the approval of the ops, and the scopes of a row.

Spec: ``project-docs/specs/api_connections.md`` §2.2, §2.10 and decision
D-API-10. Two rules, each in ONE function of ``connections/api/connect.py``:

* **The re-approval rule** (``connect.ops_approved``). A template is scoped
  when each op maps to a consented scope (Zoho Books only). For a scoped
  template, a new or changed class A op needs no new approval. A change of a
  class B or C op does (``write_ops_hash``). Salesforce and each org template
  keep the strict ``ops_hash``. The five call and status sites call it, and
  no other code compares ``ops_hash``.
* **The missing scope** (``connect.scope_missing``, ``missing_scopes``). A
  row whose stored scopes lack the scope of an op reads ``needs_reconnect``
  in the status route and in the connection list. Only the ops of the
  missing scopes refuse, with 409 ``needs_reconnect`` and no request.

Mutation table. Each row was made by hand on 2026-12-05, and the named test
failed.

| # | Mutation | Test that fails |
|---|---|---|
| A1 | ``ops_verdict`` skips the write hash (soft for each scoped row) | ``test_a_new_write_op_asks_the_admin_again`` |
| A2 | ``_scope_table`` drops the check of the Zoho client | ``test_salesforce_and_an_org_template_keep_the_strict_hash`` |
| A3 | ``_resolve`` compares ``ops_hash`` again | ``test_the_five_sites_use_the_one_rule`` |
| A4 | ``provider_meta`` drops the write hash | ``test_the_connect_stores_the_write_hash`` |
| A5 | ``ready`` skips ``connect.scope_missing`` | ``test_a_call_of_a_missing_scope_is_needs_reconnect_and_sends_nothing`` |
| A6 | ``_status`` ignores ``missing_scopes`` | ``test_a_row_of_the_first_consent_reads_needs_reconnect_and_keeps_its_invoices`` |
| A7 | ``_registry_row`` ignores ``missing_scopes`` | ``test_the_connection_list_says_needs_reconnect_for_a_missing_scope`` |
| A8 | ``_finish`` saves the constant and not ``credential.scopes`` | ``test_the_row_keeps_the_scopes_of_its_own_consent`` |
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from gateway.connections import api_egress, api_org_read, store
from gateway.connections.api import connect
from gateway.connections.api.salesforce import SALESFORCE
from gateway.connections.api.template import Operation, SignIn
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.routes import integrations_connections

from tests.unit import _api_call_fakes as f
from tests.unit.test_api_connect_zoho_books import (  # noqa: F401 - the fixture
    ORG_A,
    World,
    _call,
    _callback,
    _start,
    _user,
    world,
)

SETTINGS = "ZohoBooks.settings.READ"
INVOICES = "ZohoBooks.invoices.READ"
CONTACTS = "ZohoBooks.contacts.READ"

#: The scopes of the first consents, before API-10b (task 5217).
TWO_SCOPES: tuple[str, ...] = (SETTINGS, INVOICES)

READ = "/connections/api/zoho_books/read"
GATEWAY = Path(__file__).resolve().parents[2] / "apps" / "services" / "gateway" / "gateway"

#: A class B op. A write needs ``always_confirm`` (§2.1).
CREATE_INVOICE = Operation(
    name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
    title="Make an invoice.", always_confirm=True)


def _first_ops() -> Any:
    """The op set of API-1, before ``list_contacts`` (API-10a)."""
    return dataclasses.replace(ZOHO_BOOKS, operations=tuple(
        op for op in ZOHO_BOOKS.operations if op.name in ("list_invoices", "get_invoice")))


def _meta(template: Any, **extra: str | None) -> dict[str, str]:
    meta = connect.provider_meta(template, {}, organization_id="60001")
    for key, value in extra.items():
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
    return meta


# ── The re-approval rule ────────────────────────────────────────────────────


def test_the_same_ops_are_approved() -> None:
    assert connect.ops_verdict(ZOHO_BOOKS, _meta(ZOHO_BOOKS)) == connect.OPS_SAME
    assert connect.ops_approved(ZOHO_BOOKS, _meta(ZOHO_BOOKS))


def test_zoho_books_is_scoped() -> None:
    assert connect.scoped(ZOHO_BOOKS)


def test_a_new_read_op_needs_no_new_approval() -> None:
    """A row of the API-1 op set runs the reads of today with no reconnect."""
    meta = _meta(_first_ops())
    assert meta[connect.META_OPS_HASH] != connect.ops_hash(ZOHO_BOOKS)
    assert connect.ops_verdict(ZOHO_BOOKS, meta) == connect.OPS_SOFT
    assert connect.ops_approved(ZOHO_BOOKS, meta)


def test_a_row_with_no_write_hash_is_approved_while_there_is_no_write() -> None:
    """Each row of the first connects stores no write hash."""
    meta = _meta(_first_ops(), **{connect.META_WRITE_OPS_HASH: None})
    assert connect.META_WRITE_OPS_HASH not in meta
    assert connect.ops_approved(ZOHO_BOOKS, meta)
    with_write = f.with_op(ZOHO_BOOKS, CREATE_INVOICE)
    assert connect.ops_verdict(with_write, meta) == connect.OPS_CHANGED


def test_a_new_write_op_asks_the_admin_again() -> None:
    meta = _meta(ZOHO_BOOKS)
    with_write = f.with_op(ZOHO_BOOKS, CREATE_INVOICE)
    assert connect.scoped(with_write)
    assert connect.ops_verdict(with_write, meta) == connect.OPS_CHANGED
    assert not connect.ops_approved(with_write, meta)
    # A changed write is a change too.
    changed = f.with_op(ZOHO_BOOKS, dataclasses.replace(CREATE_INVOICE, path="/books/v3/contacts"))
    assert not connect.ops_approved(changed, _meta(with_write))
    # A removed write is a change too.
    assert not connect.ops_approved(ZOHO_BOOKS, _meta(with_write))


def test_a_row_with_no_ops_hash_is_not_approved() -> None:
    assert not connect.ops_approved(ZOHO_BOOKS, _meta(ZOHO_BOOKS, **{connect.META_OPS_HASH: None}))
    assert not connect.ops_approved(ZOHO_BOOKS, {})


def test_an_op_with_no_scope_makes_the_template_strict() -> None:
    """An op whose module has no scope: the soft rule does not apply."""
    odd = f.with_op(ZOHO_BOOKS, Operation(
        name="list_widgets", method="GET", path="/books/v3/widgets", cls="A",
        title="List the widgets."))
    assert not connect.scoped(odd)
    assert not connect.ops_approved(odd, _meta(ZOHO_BOOKS))


def test_salesforce_and_an_org_template_keep_the_strict_hash() -> None:
    assert not connect.scoped(SALESFORCE)
    meta = {connect.META_OPS_HASH: "sha256:old",
            connect.META_WRITE_OPS_HASH: connect.write_ops_hash(SALESFORCE)}
    assert connect.ops_verdict(SALESFORCE, meta) == connect.OPS_CHANGED
    assert connect.ops_approved(SALESFORCE, {connect.META_OPS_HASH: connect.ops_hash(SALESFORCE)})
    org = f.org_template()
    assert not connect.scoped(org)
    meta = {connect.META_OPS_HASH: "sha256:old",
            connect.META_WRITE_OPS_HASH: connect.write_ops_hash(org)}
    assert not connect.ops_approved(org, meta)
    # An org template that takes the id of Books names no client, so it is
    # never scoped.
    named = dataclasses.replace(org, id=connect.ZOHO_BOOKS_ID)
    assert not connect.scoped(named)
    # The Books ops with no Zoho client: not scoped, so the strict hash holds.
    no_client = dataclasses.replace(ZOHO_BOOKS, sign_in=SignIn(kind="none"))
    assert not connect.scoped(no_client)
    assert not connect.ops_approved(no_client, _meta(_first_ops()))


def test_a_soft_change_logs_one_line_with_no_value(monkeypatch: pytest.MonkeyPatch) -> None:
    lines: list[tuple[str, dict[str, Any]]] = []

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            lines.append((event, kw))

    monkeypatch.setattr(connect, "_log", _Log())
    monkeypatch.setattr(connect, "_soft_seen", set())
    meta = _meta(_first_ops())
    for _ in range(3):
        assert connect.ops_approved(ZOHO_BOOKS, meta)
    assert connect.ops_approved(ZOHO_BOOKS, _meta(ZOHO_BOOKS))  # same: no line
    assert lines == [("api.ops_soft_change", {"template": "zoho_books"})]


def test_the_connect_stores_the_write_hash() -> None:
    meta = connect.provider_meta(ZOHO_BOOKS, {}, organization_id="60001")
    assert meta[connect.META_WRITE_OPS_HASH] == connect.write_ops_hash(ZOHO_BOOKS)
    assert connect.META_WRITE_OPS_HASH in connect.PUBLIC_META_KEYS
    assert connect.write_ops_hash(ZOHO_BOOKS) == connect.write_ops_hash(_first_ops())


#: The five sites of the rule (API-10c brief (a)).
_SITES = {
    "routes/api_connections.py": 1,
    "connections/api_org_read.py": 1,
    "routes/integrations_api_connect.py": 2,
}


def test_the_five_sites_use_the_one_rule() -> None:
    """Each site calls ``connect.ops_approved``. No gateway file compares the
    stored ``ops_hash`` of a row by hand."""
    for rel, count in _SITES.items():
        text = (GATEWAY / rel).read_text(encoding="utf-8")
        assert text.count("connect.ops_approved(") == count, rel
    # The call route and the chat list read the rule through the one helper of
    # the routes, which the connection list and the self view share (task 4278).
    routes = (GATEWAY / "routes/api_connections.py").read_text(encoding="utf-8")
    assert len(re.findall(r"(?<![.\w])ops_approved\(row, template\)", routes)) == 2
    by_hand = re.compile(r"META_OPS_HASH\)?\s*[!=]=|[!=]=\s*connect\.ops_hash\(")
    hits = [str(p.relative_to(GATEWAY)) for p in GATEWAY.rglob("*.py")
            if by_hand.search(p.read_text(encoding="utf-8"))]
    assert hits == []


# ── The scopes of a row ─────────────────────────────────────────────────────


def test_each_op_has_a_scope_of_the_consent() -> None:
    for op in ZOHO_BOOKS.operations:
        assert connect.op_scope(ZOHO_BOOKS, op) in connect.ZOHO_BOOKS_SCOPES, op.name
        assert not connect.scope_missing(ZOHO_BOOKS, op, connect.ZOHO_BOOKS_SCOPES), op.name
    assert connect.path_scope(connect.ORGANIZATIONS_PATH) == SETTINGS


#: The ops before the sales reads of API-10c-2 (task 5219).
_BEFORE_SALES = ("list_invoices", "get_invoice", "list_contacts", "list_items", "get_item",
                 "list_locations")


def test_the_sales_reads_need_no_reconnect_for_a_row_of_the_full_consent() -> None:
    """API-10c-2: a row that consented to the 15 scopes before the sales ops
    runs each new op. The verdict is soft, and no scope is missing."""
    before = dataclasses.replace(ZOHO_BOOKS, operations=tuple(
        op for op in ZOHO_BOOKS.operations if op.name in _BEFORE_SALES))
    meta = _meta(before)
    assert len(ZOHO_BOOKS.operations) > len(before.operations)
    assert connect.ops_verdict(ZOHO_BOOKS, meta) == connect.OPS_SOFT
    assert connect.ops_approved(ZOHO_BOOKS, meta)
    assert connect.missing_scopes(ZOHO_BOOKS, connect.ZOHO_BOOKS_SCOPES) == ()
    new = [op for op in ZOHO_BOOKS.operations if op.name not in _BEFORE_SALES]
    assert new and all(op.cls == "A" for op in new)
    for op in new:
        assert not connect.scope_missing(ZOHO_BOOKS, op, connect.ZOHO_BOOKS_SCOPES), op.name


def test_a_path_that_only_starts_with_a_module_name_has_no_scope() -> None:
    assert connect.path_scope("/books/v3/invoicesx") is None
    assert connect.path_scope("/books/v2/invoices") is None
    assert connect.path_scope("/books/v3/invoices/123") == INVOICES


def test_an_op_with_no_scope_is_refused_in_a_scoped_template() -> None:
    """A gap in the map fails closed, even for a row with each consented scope."""
    stray = dataclasses.replace(
        ZOHO_BOOKS.operations[0], name="stray_read", path="/books/v3/unmapped"
    )
    assert connect.scope_missing(ZOHO_BOOKS, stray, connect.ZOHO_BOOKS_SCOPES) is True


def test_missing_scopes_names_contacts_for_a_two_scope_row() -> None:
    assert CONTACTS in connect.missing_scopes(ZOHO_BOOKS, TWO_SCOPES)
    assert connect.missing_scopes(ZOHO_BOOKS, connect.ZOHO_BOOKS_SCOPES) == ()
    assert connect.missing_scopes(SALESFORCE, ()) == ()


def test_scope_missing_is_per_op() -> None:
    by_name = {op.name: op for op in ZOHO_BOOKS.operations}
    assert connect.scope_missing(ZOHO_BOOKS, by_name["list_contacts"], TWO_SCOPES)
    assert not connect.scope_missing(ZOHO_BOOKS, by_name["list_invoices"], TWO_SCOPES)
    for op in SALESFORCE.operations:
        assert not connect.scope_missing(SALESFORCE, op, ())


async def test_the_row_keeps_the_scopes_of_its_own_consent(
    world: World, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
) -> None:
    """The save writes the scopes of the credential that the consent made,
    never the constant of the running code."""
    from gateway.routes.crm import connection as crm_connection

    real = crm_connection._source

    def _source(*a: Any, **k: Any) -> Any:
        src = real(*a, **k)
        finish = src.finish_consent

        async def _finish(*, params: Any, scopes: Any) -> Any:
            return await finish(params=params, scopes=TWO_SCOPES)

        src.finish_consent = _finish
        return src

    monkeypatch.setattr(crm_connection, "_source", _source)
    assert (await _callback(await _start())).status_code == 302
    (saved,) = world.registry.saves
    assert tuple(saved["scopes"]) == TWO_SCOPES


async def test_a_row_of_the_first_consent_reads_needs_reconnect_and_keeps_its_invoices(
    world: World,  # noqa: F811
) -> None:
    """The rows in production: two scopes, the API-1 op hash and no write
    hash. The status says "Connect again". No op set change is reported."""
    assert (await _callback(await _start())).status_code == 302
    full = (await _call(_user(), "GET", "/integrations/api/zoho_books")).json()
    assert full["connected"] is True and full["status"] == "connected"
    row = world.registry.rows[ORG_A]
    row["scopes"] = list(TWO_SCOPES)
    row["credential"] = dataclasses.replace(row["credential"], provider_meta=_meta(
        _first_ops(), **{connect.META_WRITE_OPS_HASH: None}))
    status = (await _call(_user(), "GET", "/integrations/api/zoho_books")).json()
    assert status["status"] == store.STATUS_NEEDS_RECONNECT
    assert status["connected"] is False and status["card"] is None
    assert status["scopes"] == list(TWO_SCOPES)
    assert status["operations_changed"] is False


async def test_a_call_of_a_missing_scope_is_needs_reconnect_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gateway.connections import shared_token

    rows, wire, _ = f.hermetic(monkeypatch)
    meta = {k: v for k, v in f.credential().provider_meta.items()
            if k != connect.META_WRITE_OPS_HASH}
    meta[connect.META_OPS_HASH] = connect.ops_hash(_first_ops())
    rows.put(f.ORG_A, dataclasses.replace(f.credential(), scopes=TWO_SCOPES, provider_meta=meta))

    async def _never(*a: Any, **k: Any) -> Any:
        pytest.fail("a missing scope stops the call before the credential is read")

    real_fresh = shared_token.fresh_credential
    monkeypatch.setattr(shared_token, "fresh_credential", _never)
    r = await f.call(f.user(), "POST", READ, body=f.read("list_contacts"))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "needs_reconnect"}
    assert wire.sent == []

    # The op of a held scope still runs.
    monkeypatch.setattr(shared_token, "fresh_credential", real_fresh)
    r = await f.call(f.user(), "POST", READ, body=f.read("list_invoices"))
    assert r.status_code == 200, r.text
    assert len(wire.sent) == 1


async def test_the_org_read_refuses_a_missing_scope_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """The background read goes through the same ``api_egress.ready``."""
    rows, wire, _ = f.hermetic(monkeypatch)
    rows.put(f.ORG_A, dataclasses.replace(f.credential(), scopes=TWO_SCOPES))

    async def _tenant(db: Any) -> str:
        return f.ORG_A

    async def _no_spend(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(api_org_read, "_session_org", _tenant)
    monkeypatch.setattr(api_org_read, "_spend", _no_spend)
    with pytest.raises(api_egress.Refused) as caught:
        await api_org_read.org_read(object(), f.ORG_A, "zoho_books", "list_contacts", {})
    assert (caught.value.status, caught.value.code) == (409, "needs_reconnect")
    assert wire.sent == []


def _conn(provider: str, scopes: tuple[str, ...], status: str = "connected") -> store.Connection:
    return store.Connection(
        id="0b0e8c1e-0000-4000-8000-0000000052a1", organization_id=ORG_A,
        provider=provider, owning_app="integrations", scope_kind="org",
        member_email=None, status=status, provider_meta={}, scopes=scopes,
        connected_by="admin@api2.test", last_sync_at=None, last_error=None,
        created_at=None, updated_at=None,
    )


@pytest.mark.parametrize(("provider", "scopes", "status", "shown"), [
    ("api:zoho_books", TWO_SCOPES, "connected", "needs_reconnect"),
    ("api:zoho_books", connect.ZOHO_BOOKS_SCOPES, "connected", "connected"),
    ("api:zoho_books", TWO_SCOPES, "disconnected", "disconnected"),
    ("api:salesforce", (), "connected", "connected"),
    ("api:acme_org_template", (), "connected", "connected"),
    ("zoho", (), "connected", "connected"),
])
def test_the_connection_list_says_needs_reconnect_for_a_missing_scope(
    provider: str, scopes: tuple[str, ...], status: str, shown: str,
) -> None:
    row = integrations_connections._registry_row(_conn(provider, scopes, status), _user())
    assert row.status == shown
