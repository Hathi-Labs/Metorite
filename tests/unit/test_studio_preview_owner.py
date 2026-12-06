"""WS-STU I9c-1 — the owner's preview counts the org MCP row, with no database.

Spec: ``project-docs/specs/ai_studio_rows/I9c.md`` (decisions D1 to D8). Code:
``gateway/package_host/resolve.py`` (``need_reason``, ``first_unmet_need``,
``first_unmet_connection`` and the one builder ``preview_owner_names``) and
``gateway/routes/studio/invoke.py`` (``_needs_connection``, ``_check``,
``_held_live_read``, ``_live_unmet``, ``_run_live``). The R8 twin is
``tests/unit/test_studio_preview_owner_r8.py``.

a. The truth table of ``need_reason``. An ``org`` need counts an org row
   with an id only when its name is in ``preview_owner``, starts with
   ``mcp:``, and ``org_approved`` is False. No such row gives ``missing``.
   Else the scope test decides. Each other case keeps the I9b-2 pin rule.
   The ``member`` branch never reads ``preview_owner``.
b. ``preview_owner_names`` gives each ``mcp:`` need with ``as: org`` that the
   grant allows, and only while ``STUDIO_LIVE_PREVIEW_ORGS`` holds the org.
c. ``_needs_connection`` builds the set only for a preview with no install.
d. The structural fence: outside ``resolve.py``, only ``invoke.py`` names
   ``preview_owner=`` or ``preview_owner_names(``. In ``resolve.py`` only
   the three rule functions and the builder name them. Both fences went red
   when a comment that names the seam was added to
   ``routes/studio/connections.py``, and to ``resolve.resolve``.

**The mutations (R7), each ran by hand on 2026-12-06.**

* N1. ``_needs_connection``: drop ``install is None``.
  ``test_needs_connection_builds_the_set_only_for_a_draft_preview`` goes red
  (the case of a private install, whose ``org_approved`` is False).
* N2. ``preview_owner_names``: drop the grant test.
  ``test_the_builder_needs_the_grant`` goes red.
* N3. ``preview_owner_names``: drop the flag test.
  ``test_the_builder_needs_the_flag`` goes red.
* N4. ``need_reason``: drop the ``mcp:`` prefix test.
  ``test_a_name_that_is_not_mcp_keeps_the_pin_rule`` goes red.
* N4b. ``preview_owner_names``: drop the ``mcp:`` prefix test.
  ``test_the_builder_gives_each_mcp_org_need_with_the_grant`` goes red.
* N5. ``need_reason``: drop the ``org_approved is False`` test.
  ``test_an_install_keeps_the_pin_rule`` goes red.
* N6. ``_needs_connection``: drop the ``preview`` test.
  ``test_needs_connection_builds_the_set_only_for_a_draft_preview`` goes red.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from gateway.connections.store import OrgAccount
from gateway.package_host import resolve
from gateway.routes.studio import invoke

ROOT = Path(__file__).resolve().parents[2]
GH = "mcp:github"
GRANT = "integrations:use:mcp-github"
ORG = "11111111-1111-1111-1111-111111111111"


def _row(rid: str | None = "row-1", scopes: frozenset[str] = frozenset()) -> OrgAccount:
    return OrgAccount(id=rid or "", consent_id="consent-1", scopes=scopes)


def _met(*rows: OrgAccount, name: str = GH) -> resolve.Met:
    return resolve.Met(org={name: rows} if rows else {}, member=frozenset())


OWNER = frozenset({GH})


@pytest.fixture
def live_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "*")


# ── a. The truth table of need_reason ──────────────────────────────────────


def test_the_owner_counts_an_org_row_with_an_id() -> None:
    assert resolve.need_reason(GH, "org", (), _met(_row()), False, preview_owner=OWNER) is None


def test_no_row_and_a_row_with_no_id_give_missing() -> None:
    assert resolve.need_reason(GH, "org", (), _met(), False,
                               preview_owner=OWNER) == resolve.REASON_MISSING
    assert resolve.need_reason(GH, "org", (), _met(_row(None)), False,
                               preview_owner=OWNER) == resolve.REASON_MISSING
    plain = resolve.Met(org=frozenset({GH}), member=frozenset())
    assert resolve.need_reason(GH, "org", (), plain, False,
                               preview_owner=OWNER) == resolve.REASON_MISSING


def test_the_scope_test_still_decides() -> None:
    met = _met(_row(scopes=frozenset({"read"})))
    assert resolve.need_reason(GH, "org", ("read",), met, False, preview_owner=OWNER) is None
    assert resolve.need_reason(GH, "org", ("read", "write"), met, False,
                               preview_owner=OWNER) == resolve.REASON_RECONNECT
    assert resolve.need_reason(GH, "org", None, met, False,
                               preview_owner=OWNER) == resolve.REASON_RECONNECT


def test_a_name_not_in_the_set_keeps_org_approval() -> None:
    assert resolve.need_reason(GH, "org", (), _met(_row()), False) == resolve.REASON_ORG_APPROVAL
    assert resolve.need_reason(GH, "org", (), _met(_row()), False,
                               preview_owner=frozenset({"mcp:other"})) == (
        resolve.REASON_ORG_APPROVAL)


def test_a_name_that_is_not_mcp_keeps_the_pin_rule() -> None:
    met = _met(_row(), name="zoho")
    assert resolve.need_reason("zoho", "org", (), met, False,
                               preview_owner=frozenset({"zoho"})) == resolve.REASON_ORG_APPROVAL


def test_an_install_keeps_the_pin_rule() -> None:
    """``org_approved`` that is not the literal False (pins, an empty map, a
    bool True) keeps the I9b-2 rule, whatever ``preview_owner`` holds."""
    met = _met(_row())
    other_pin = {GH: resolve.AccountPin("row-2", "consent-2")}
    for approved in (other_pin, {}, True):
        assert resolve.need_reason(GH, "org", (), met, approved, preview_owner=OWNER) == (
            resolve.REASON_ORG_APPROVAL), approved
    good_pin = {GH: resolve.AccountPin("row-1", "consent-1")}
    assert resolve.need_reason(GH, "org", (), met, good_pin, preview_owner=OWNER) is None


def test_the_member_branch_never_reads_the_set() -> None:
    met = resolve.Met(org={GH: (_row(),)}, member=frozenset())
    assert resolve.need_reason(GH, "member", (), met, False,
                               preview_owner=OWNER) == resolve.REASON_MISSING


def test_the_two_wrappers_pass_the_set_on() -> None:
    manifest = {"connections": [GH]}
    met = _met(_row())
    assert resolve.first_unmet_need(manifest, met, False) == (GH, "org", "org_approval")
    assert resolve.first_unmet_need(manifest, met, False, preview_owner=OWNER) is None
    assert resolve.first_unmet_connection(manifest, met, False) == (GH, "org")
    assert resolve.first_unmet_connection(manifest, met, False, preview_owner=OWNER) is None


def test_the_default_is_the_empty_set() -> None:
    for fn in (resolve.need_reason, resolve.first_unmet_need, resolve.first_unmet_connection):
        import inspect

        param = inspect.signature(fn).parameters["preview_owner"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY
        assert param.default == frozenset()


# ── b. The one builder ─────────────────────────────────────────────────────


def _allow(*grants: str) -> Any:
    return lambda perm: perm in grants


def test_the_builder_gives_each_mcp_org_need_with_the_grant(live_on) -> None:
    manifest = {"connections": [GH, {"name": "mcp:jira", "as": "org"},
                                {"name": "mcp:notes", "as": "member"}, "zoho"]}
    got = resolve.preview_owner_names(ORG, manifest, _allow(GRANT, "integrations:use:mcp-jira",
                                                            "integrations:use:mcp-notes",
                                                            "integrations:use:zoho"))
    assert got == frozenset({GH, "mcp:jira"})
    # A check that allows each permission still gives no name that is not mcp.
    assert resolve.preview_owner_names(ORG, manifest, lambda _p: True) == frozenset(
        {GH, "mcp:jira"})


def test_the_builder_needs_the_grant(live_on) -> None:
    manifest = {"connections": [GH]}
    assert resolve.preview_owner_names(ORG, manifest, _allow()) == frozenset()
    assert resolve.preview_owner_names(ORG, manifest, _allow("integrations:use:mcp-jira")) == (
        frozenset())
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == OWNER


def test_the_builder_needs_the_flag(monkeypatch) -> None:
    manifest = {"connections": [GH]}
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "")
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == frozenset()
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", "22222222-2222-2222-2222-222222222222")
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == frozenset()
    assert resolve.preview_owner_names(None, manifest, _allow(GRANT)) == frozenset()
    monkeypatch.setattr(get_settings(), "studio_live_preview_orgs", ORG)
    assert resolve.preview_owner_names(ORG, manifest, _allow(GRANT)) == OWNER


def test_the_builder_fails_closed(live_on) -> None:
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, None) == frozenset()
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, "yes") == frozenset()

    def _boom(_perm: str) -> bool:
        raise RuntimeError("the check failed")

    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, _boom) == frozenset()
    for bad in (None, [], {"connections": "mcp:github"}, {"connections": [{"as": "org"}]}):
        assert resolve.preview_owner_names(ORG, bad, _allow(GRANT)) == frozenset()


def test_the_builder_uses_the_one_grant_seam(live_on, monkeypatch) -> None:
    from gateway.connections import mcp_tools

    seen: list[str] = []

    def _spy(may_use: Any, server: str) -> bool:
        seen.append(server)
        return True

    monkeypatch.setattr(mcp_tools, "member_may_use", _spy)
    assert resolve.preview_owner_names(ORG, {"connections": [GH]}, _allow()) == OWNER
    assert seen == ["github"]


# ── c. The door builds the set only for the owner's draft preview ─────────


MANIFEST = {"connections": [GH], "actions": [{"id": "issue_a", "uses": "mcp:github.get_issue"}]}


@pytest.fixture
def door(monkeypatch, live_on):
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*")

    async def _met_connections(_db: Any, *, viewer: str) -> Any:
        return _met(_row())

    async def _no_pins(_db: Any, *, scope_kind: Any, review_status: Any, **_k: Any) -> Any:
        # The real rule of an install with no approved account: the pins of
        # an approved ORG install are empty, and any other install is False.
        return resolve.org_approval(scope_kind, review_status, {})

    monkeypatch.setattr(invoke._resolve, "met_connections", _met_connections)
    monkeypatch.setattr(invoke._resolve, "install_org_approval", _no_pins)


def _needs(preview: bool, install: Any = None, may_use: Any = None) -> Any:
    return asyncio.run(invoke._needs_connection(
        object(), "ana@example.test", MANIFEST, "issue_a", preview, org=ORG, install=install,
        may_use=may_use))


def test_needs_connection_builds_the_set_only_for_a_draft_preview(door) -> None:
    from types import SimpleNamespace

    allow = _allow(GRANT)
    assert _needs(True, None, allow) is None
    assert _needs(False, None, allow) == invoke._Unmet(GH, "org", "org_approval")
    install = SimpleNamespace(scope_kind="org", review_status="approved", id="app-1", version=1)
    assert _needs(True, install, allow) == invoke._Unmet(GH, "org", "org_approval")
    # A private install (or a pending version) gives ``org_approved`` False,
    # so only the ``install is None`` test keeps the set out (N1).
    private = SimpleNamespace(scope_kind="private", review_status=None, id="app-2", version=1)
    assert _needs(True, private, allow) == invoke._Unmet(GH, "org", "org_approval")
    assert _needs(True, None, _allow()) == invoke._Unmet(GH, "org", "org_approval")
    assert _needs(True, None, None) == invoke._Unmet(GH, "org", "org_approval")


def test_live_unmet_reads_the_same_set(live_on) -> None:
    met = resolve.Met(org={GH: (_row(),)}, member=frozenset({GH}))
    assert invoke._live_unmet({"connections": [GH]}, met, org=ORG, may_use=_allow(GRANT)) is None
    assert invoke._live_unmet({"connections": [GH]}, met, org=ORG) == (GH, "org", "org_approval")
    member = {"connections": [{"name": GH, "as": "member"}]}
    assert invoke._live_unmet(member, met, org=ORG, may_use=_allow(GRANT)) == (
        GH, "member", "missing")
    by_scope = resolve.Met(org={GH: (_row(),)}, member={GH: (frozenset(),)})
    assert invoke._live_unmet(member, by_scope, org=ORG, may_use=_allow(GRANT)) == (
        GH, "member", "missing")


# ── d. The structural fence ────────────────────────────────────────────────


_NAMES = ("preview_owner=", "preview_owner_names(")
_RESOLVE = "apps/services/gateway/gateway/package_host/resolve.py"
_INVOKE = "apps/services/gateway/gateway/routes/studio/invoke.py"
#: The functions of ``resolve.py`` that may name the seam: the rule and the builder.
_RESOLVE_OWNERS = {"need_reason", "first_unmet_need", "first_unmet_connection",
                   "preview_owner_names"}
#: The functions of ``invoke.py`` that may name the seam (D4).
_INVOKE_OWNERS = {"_needs_connection", "_live_unmet"}


def _named_in(path: Path) -> bool:
    raw = path.read_text(encoding="utf-8")
    return any(n in raw for n in _NAMES)


def test_only_invoke_names_the_seam_outside_resolve() -> None:
    found = []
    for top in ("apps", "packages"):
        for path in (ROOT / top).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if "node_modules" in rel or "/.venv/" in rel or rel in (_RESOLVE, _INVOKE):
                continue
            if _named_in(path):
                found.append(rel)
    assert found == []


def _functions_naming(rel: str) -> set[str]:
    raw = (ROOT / rel).read_text(encoding="utf-8")
    lines = raw.splitlines()
    out: set[str] = set()
    for node in ast.walk(ast.parse(raw)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = "\n".join(lines[node.lineno - 1:node.end_lineno])
            if any(n in body for n in _NAMES):
                out.add(node.name)
    return out


def test_in_resolve_only_the_rule_and_the_builder_name_the_seam() -> None:
    assert _functions_naming(_RESOLVE) <= _RESOLVE_OWNERS
    # D8: the install readers never name it.
    for reader in ("resolve", "resolve_for", "needs_met", "connections_met",
                   "install_org_approval"):
        assert reader not in _functions_naming(_RESOLVE)


def test_in_invoke_only_the_draft_preview_names_the_seam() -> None:
    assert _functions_naming(_INVOKE) == _INVOKE_OWNERS
