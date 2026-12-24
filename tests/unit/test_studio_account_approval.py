"""WS-STU I9b-2 — the approval of the org ACCOUNT, with no database.

Spec: ``project-docs/specs/ai_studio_rows/I9b-2.md``. The R8 twin is
``tests/unit/test_studio_account_approval_r8.py``, which runs the SQL.

a. One module runs SQL on ``studio_org_account_approvals``.
b. Each read of the approvals names the bound org and ONE version.
c. Four writers of ``integration_connections`` write a new ``consent_id``.
   The token refresh and each status writer keep it.
d. The one read of the connections reads the id and the consent id of a row,
   and never the blob.
e. The pure rule: an org need is met only by the org row whose id AND consent
   id equal the pin. Each other case says ``org_approval``. A bool True holds
   no pin. ``org_approval`` gives the pins only to an approved ORG install.
f. The migration holds FORCE RLS, the two keys that start with
   ``organization_id`` and cascade, and an expand-only ``consent_id``.
g. The route refuses a member with no ``studio:publish`` before any
   statement, and the store refuses each other value of the right.
h. The body names the ``consent_id`` that the admin read. A row with another
   ``consent_id`` now raises ``AccountChanged`` before any write, and the
   route answers 409 ``account_changed``. The console read and the store
   read carry the ``consent_id`` of a row.

**R7.** Mutations, run on 2026-12-04:

* H1. ``account_approvals._PINS_SQL``: drop the ``organization_id`` filter.
  ``test_each_read_of_the_approvals_names_the_bound_org_and_one_version`` goes
  red. The R8 twin stays green, because FORCE RLS still binds the read.
* H2. ``resolve._pinned_rows``: drop the ``consent_id`` test.
  ``test_the_pin_needs_the_id_and_the_consent_id`` goes red.
* H3. ``account_approvals.approve_account``: drop the test of the consent of
  the body. ``test_a_changed_consent_writes_nothing`` goes red.
"""

from __future__ import annotations

import ast
import asyncio
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from gateway.connections import store as connections_store
from gateway.connections.store import OrgAccount
from gateway.package_host import resolve
from gateway.studio import account_approvals, packages_store

ROOT = Path(__file__).resolve().parents[2]
TABLE = "studio_org_account_approvals"
ROW = OrgAccount(id="row-1", consent_id="consent-1", scopes=frozenset({"read", "write"}))
PIN = {"zoho": resolve.AccountPin("row-1", "consent-1")}
ORG_NEED = {"connections": [{"name": "zoho", "as": "org", "scopes": ["read"]}]}


def _migration() -> str:
    found = [p for p in (ROOT / "infra" / "postgres").glob("*.sql")
             if f"CREATE TABLE IF NOT EXISTS {TABLE}" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


# ── a, b. The store ───────────────────────────────────────────────────────


def test_one_module_runs_sql_on_the_table() -> None:
    skip = {"node_modules", ".venv", "__pycache__", ".next", "dist", "build"}
    hits = []
    for base in ("apps", "packages"):
        for here, dirs, files in os.walk(ROOT / base):
            dirs[:] = [d for d in dirs if d not in skip]
            hits += [(Path(here) / f).relative_to(ROOT).as_posix() for f in files
                     if f.endswith(".py")
                     and TABLE in (Path(here) / f).read_text(encoding="utf-8")]
    hits.sort()
    assert hits == ["apps/services/gateway/gateway/studio/account_approvals.py"], hits


def test_each_read_of_the_approvals_names_the_bound_org_and_one_version() -> None:
    bound = "organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
    assert bound in account_approvals._PINS_SQL
    assert "AND version = :v" in account_approvals._PINS_SQL
    assert "AND app_id = CAST(:app AS uuid)" in account_approvals._PINS_SQL
    assert bound in account_approvals._PINS_MANY_SQL
    assert "w.version = a.version" in account_approvals._PINS_MANY_SQL
    assert bound in account_approvals._UPSERT_SQL
    # The writer never names the org: the DEFAULT reads the bound tenant.
    assert "organization_id," not in account_approvals._UPSERT_SQL.split("VALUES")[0]


def test_a_bad_app_id_reads_nothing() -> None:
    class Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            raise AssertionError("no statement")

    assert asyncio.run(account_approvals.pins_of(Db(), app_id="not-a-uuid", version=1)) == {}
    assert asyncio.run(account_approvals.pins_of_many(Db(), [("x", 1)])) == {}


# ── c, d. The consent id of a connection ──────────────────────────────────


_REGENERATE = "consent_id = gen_random_uuid()"


def test_four_writers_write_a_new_consent_id_and_a_refresh_keeps_it() -> None:
    # CE-10i-1 (task 5910): ``_SAVE_BY_ID_SQL`` is the SET of ``_UPSERT_SQL``, by id.
    writers = ("_UPSERT_SQL", "_UPSERT_NO_SECRET_SQL", "_HEADERS_REPLACE", "_ATTACH_OAUTH_SQL",
               "_SAVE_BY_ID_SQL")
    for name in writers:
        assert _REGENERATE in getattr(connections_store, name), name
    keeps = ("_UPDATE_TOKENS_SQL", "_SET_STATUS_SQL", "_NEEDS_RECONNECT_SQL", "_NEEDS_RESET_SQL",
             "_UPDATE_OAUTH_PUBLIC_SQL", "_MERGE_META_SQL", "_MERGE_META_BY_KEY_SQL",
             "_DISCONNECT_SQL", "_DISCONNECT_OTHER_SQL", "_FORGET_ACCOUNT_SQL")
    for name in keeps:
        # A RETURNING of ``_PUBLIC_COLUMNS`` names the column. No keeper sets it.
        assert "consent_id =" not in getattr(connections_store, name), name
    tree = ast.parse(Path(connections_store.__file__).read_text(encoding="utf-8"))
    named = sorted(t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                   for t in n.targets if isinstance(t, ast.Name)
                   and _REGENERATE in ast.unparse(n.value))
    assert named == sorted(writers), named


def test_the_met_read_reads_the_id_and_the_consent_id_and_no_blob() -> None:
    sql = connections_store._MET_SQL
    assert "CAST(id AS text)" in sql and "CAST(consent_id AS text)" in sql
    assert "credentials" not in sql
    account = connections_store._ORG_ACCOUNT_SQL
    assert "credentials" not in account and "FOR KEY SHARE" in account
    assert "scope_kind = 'org'" in account and "status = 'connected'" in account
    assert "organization_id = CAST(:org AS uuid)" in account


# ── e. The pure rule ──────────────────────────────────────────────────────


def _reason(met: resolve.Met, approval: Any) -> Any:
    found = resolve.first_unmet_need(ORG_NEED, met, approval)
    return None if found is None else found[2]


def test_the_pin_needs_the_id_and_the_consent_id() -> None:
    met = resolve.Met(org={"zoho": (ROW,)})
    assert _reason(met, PIN) is None
    assert _reason(met, {"zoho": resolve.AccountPin("row-2", "consent-1")}) == "org_approval"
    assert _reason(met, {"zoho": resolve.AccountPin("row-1", "consent-2")}) == "org_approval"
    assert _reason(met, {"github": resolve.AccountPin("row-1", "consent-1")}) == "org_approval"
    no_consent = OrgAccount(id="row-1", consent_id=None, scopes=frozenset({"read"}))
    assert _reason(resolve.Met(org={"zoho": (no_consent,)}),
                   {"zoho": resolve.AccountPin("row-1", "None")}) == "org_approval"


def test_a_bool_or_an_empty_approval_holds_no_pin() -> None:
    met = resolve.Met(org={"zoho": (ROW,)})
    for approval in (True, False, {}, None):
        assert _reason(met, approval) == "org_approval", approval


def test_a_second_org_row_never_meets_the_pin_of_the_first() -> None:
    other = OrgAccount(id="row-2", consent_id="consent-2", scopes=frozenset({"read"}))
    assert _reason(resolve.Met(org={"zoho": (other,)}), PIN) == "org_approval"
    assert _reason(resolve.Met(org={"zoho": (other, ROW)}), PIN) is None


def test_the_pinned_row_holds_the_scopes() -> None:
    fewer = OrgAccount(id="row-1", consent_id="consent-1", scopes=frozenset({"write"}))
    assert _reason(resolve.Met(org={"zoho": (fewer,)}), PIN) == "reconnect"
    # A second row with the scopes does not help: only the approved row counts.
    wide = OrgAccount(id="row-2", consent_id="consent-2", scopes=frozenset({"read"}))
    assert _reason(resolve.Met(org={"zoho": (fewer, wide)}), PIN) == "reconnect"


def test_a_member_need_reads_no_pin() -> None:
    need = {"connections": [{"name": "zoho", "as": "member"}]}
    met = resolve.Met(member=frozenset({"zoho"}))
    assert resolve.first_unmet_need(need, met, False) is None
    assert resolve.first_unmet_need(need, resolve.Met(org={"zoho": (ROW,)}), PIN) == (
        "zoho", "member", "missing")


@pytest.mark.parametrize(("kind", "review", "want"), [
    ("org", "approved", PIN), ("org", "pending", False), ("org", "auto", False),
    ("org", None, False), ("group", "approved", False), ("private", "approved", False)])
def test_org_approval_gives_the_pins_only_to_an_approved_org_install(
        kind: str, review: Any, want: Any) -> None:
    assert resolve.org_approval(kind, review, PIN) == want
    assert resolve.org_approval("org", "approved", None) == {}


def test_the_resolve_reads_the_pins_of_the_install() -> None:
    row = resolve.InstallRow(id="i", app_id="a", scope_kind="org", scope_subject="org",
                             created_at=datetime(2026, 12, 1, tzinfo=UTC), manifest={
                                 "id": "m", "connections": ["zoho"]},
                             version=1, review_status="approved")
    claims = [resolve.ClaimRow(install_id="i", point="jobs", key="k", payload={})]
    met = resolve.Met(org={"zoho": (ROW,)})

    def setup(pins: Any) -> bool:
        out = resolve.resolve({}, [row], claims, lambda _f: True, met, "ben@x.test", pins)
        return bool(out["jobs"][0]["needs_setup"])

    assert setup({"i": PIN}) is False
    assert setup({"other": PIN}) is True
    assert setup(None) is True


# ── f. The migration ──────────────────────────────────────────────────────


def test_the_migration_holds_the_keys_the_rls_and_an_expand_only_column() -> None:
    sql = _migration()
    flat = re.sub(r"\s+", " ", sql)
    assert "SET LOCAL lock_timeout" in sql
    assert "ADD COLUMN IF NOT EXISTS consent_id UUID;" in flat
    assert "ALTER COLUMN consent_id SET DEFAULT gen_random_uuid()" in flat
    assert flat.index("ADD COLUMN IF NOT EXISTS consent_id UUID;") < flat.index(
        "SET DEFAULT gen_random_uuid()") < flat.index("UPDATE integration_connections")
    assert ("FOREIGN KEY (organization_id, app_id, version) REFERENCES app_versions "
            "(organization_id, app_id, version) ON DELETE CASCADE") in flat
    assert ("FOREIGN KEY (organization_id, connection_id) REFERENCES integration_connections "
            "(organization_id, id) ON DELETE CASCADE") in flat
    assert "PRIMARY KEY (organization_id, app_id, version, provider)" in flat
    assert "ON app_versions (organization_id, app_id, version)" in flat
    assert f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY" in flat
    assert "NULLIF(current_setting('app.tenant_id', true), '')::uuid" in flat
    assert "REFERENCES organization (id) ON DELETE CASCADE DEFAULT" in flat


def test_the_generated_phases_carry_the_table() -> None:
    gen = ROOT / "infra" / "postgres" / "generated"
    assert f"ALTER TABLE {TABLE}\n    ADD COLUMN IF NOT EXISTS organization_id" in (
        gen / "01_add_columns.sql").read_text(encoding="utf-8")
    # The policy phase, found by its number. This test reads text, and builds no schema.
    (policies,) = sorted(gen.glob("04_*.sql"))
    assert f"ALTER TABLE {TABLE} FORCE  ROW LEVEL SECURITY" in policies.read_text(
        encoding="utf-8")


# ── g. The right ──────────────────────────────────────────────────────────


class _NoDb:
    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("no statement before the right")


@pytest.mark.parametrize("can", [False, None, 1, "yes"])
def test_the_store_refuses_each_value_of_the_right_but_true(can: Any) -> None:
    with pytest.raises(packages_store.ApprovalRefused):
        asyncio.run(account_approvals.approve_account(
            _NoDb(), "ada@x.test", "11111111-2222-3333-4444-555555555555", 1,
            org="11111111-2222-3333-4444-555555555555", provider="zoho",
            connection_id="11111111-2222-3333-4444-555555555555",
            consent_id="11111111-2222-3333-4444-555555555555", can_publish=can))


_U = "11111111-2222-3333-4444-555555555555"


@pytest.mark.parametrize(("provider", "connection_id", "consent_id"), [
    ("", _U, _U), (3, _U, _U), ("x" * 61, _U, _U), (" zoho", _U, _U),
    ("zoho", "not-a-uuid", _U), ("zoho", None, _U), ("zoho", 7, _U),
    # I9b-2 review: the consent that the admin read is required.
    ("zoho", _U, None), ("zoho", _U, ""), ("zoho", _U, "not-a-uuid"), ("zoho", _U, 7)])
def test_a_bad_body_is_refused_before_any_statement(provider: Any, connection_id: Any,
                                                    consent_id: Any) -> None:
    with pytest.raises(packages_store.PackageStoreError):
        asyncio.run(account_approvals.approve_account(
            _NoDb(), "ada@x.test", _U, 1, org=_U, provider=provider,
            connection_id=connection_id, consent_id=consent_id, can_publish=True))


def _review() -> Any:
    return packages_store.AccountReview(
        package_id=_U, version=1, approver="ada@x.test", requested_by=None,
        row=packages_store._ReviewRow(version=1, published_by="owen@x.test",
                                      review_status="approved", owner_email="owen@x.test"))


@pytest.mark.parametrize(("now", "raises"), [
    ("22222222-2222-3333-4444-555555555555", True), (_U, False)])
def test_a_changed_consent_writes_nothing(monkeypatch, now: str, raises: bool) -> None:
    """The admin read consent *_U*. A connect since then wrote *now*. The
    store raises ``AccountChanged`` after the locked reads, before the review
    record and the upsert."""
    writes: list[str] = []

    async def _review_for(*_a: Any, **_k: Any) -> Any:
        return _review()

    async def _account(*_a: Any, **_k: Any) -> OrgAccount:
        return OrgAccount(id=_U, consent_id=now, scopes=frozenset({"read"}))

    async def _record(*_a: Any, **_k: Any) -> str:
        writes.append("review")
        return "approved"

    class Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            writes.append("upsert")

            class R:
                def first(self) -> None:
                    return None
            return R()

    monkeypatch.setattr(packages_store, "review_for_account", _review_for)
    monkeypatch.setattr(connections_store, "org_account", _account)
    monkeypatch.setattr(packages_store, "record_account_review", _record)
    call = account_approvals.approve_account(
        Db(), "ada@x.test", _U, 1, org=_U, provider="zoho", connection_id=_U,
        consent_id=_U, can_publish=True)
    if raises:
        with pytest.raises(account_approvals.AccountChanged) as exc:
            asyncio.run(call)
        assert str(exc.value) == account_approvals.ACCOUNT_CHANGED
        assert not isinstance(exc.value, packages_store.PackageStoreError)
        assert writes == []
    else:
        out = asyncio.run(call)
        assert out is not None and out.consent_id == _U
        assert writes == ["review", "upsert"]


def test_the_console_and_the_store_read_the_consent_of_a_row() -> None:
    from gateway.routes import integrations_connections

    assert "consent_id" in connections_store._PUBLIC_COLUMNS
    assert "credentials" not in connections_store._PUBLIC_COLUMNS
    fields = integrations_connections.Row.model_fields
    assert fields["connection_id"].annotation == str | None
    assert fields["consent_id"].annotation == str | None


def test_the_route_passes_the_share_verb_to_the_store() -> None:
    from gateway.routes.studio import packages

    src = ast.parse(Path(packages.__file__).read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(src) if isinstance(n, ast.AsyncFunctionDef)
              and n.name == "approve_account_approval")
    body = ast.unparse(fn)
    assert "user.has_permission(SHARE_RIGHT)" in body
    assert "can_publish=can" in body and "account_approvals.approve_account(" in body
    assert "_review_errors()" in body and "_store_errors()" in body
    # I9b-2 review: the consent of the body, and the 409 of a changed account.
    assert "consent_id=body.get('consent_id')" in body
    assert "except account_approvals.AccountChanged" in body
    assert "status_code=409" in body and "ACCOUNT_CHANGED" in body
    assert packages.ACCOUNT_CHANGED == "account_changed"
    assert "'consent_id': found.consent_id" in body
