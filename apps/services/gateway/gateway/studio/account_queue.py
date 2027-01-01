"""The org accounts that wait for an admin, for ``GET /studio/approvals`` (WS-STU CONN-2).

Spec: ``project-docs/specs/ai_studio_rows/CONN-2.md``. A Studio app reads
through an org account only after an admin approved that account for the
version (``studio/account_approvals.py``). A self-approved install, a new
version, a reconnect and an approve that stopped half-way each need that
approval, and none of them makes a ``pending`` version. So this module finds
them.

**It decides nothing.** The state of a need is the answer of
``resolve.need_reason``, the one rule of the door and of the sidebar. The
approval runs in ``account_approvals.approve_account``.

**It shows ids and a person, and no secret.** An account is the id of the row,
its ``consent_id``, the member who connected it and how it signs in. A URL, a
header, a scope list and a blob never leave (``connections/store.py``
``org_accounts`` reads none of them).

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session(org)``. *org* is the org of the session.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from gateway.connections import api as api_templates
from gateway.connections import store as connections_store
from gateway.connections.labels import API_PREFIX, provider_kind, provider_label
from gateway.package_host import resolve
from gateway.studio import account_approvals, packages_store

#: The states of one account need, for the screen.
APPROVED = "approved"
NEW = "new"
CHANGED = "changed"
NOT_CONNECTED = "not_connected"
FEWER_RIGHTS = "fewer_rights"
#: The states that an approval of an admin can end.
WAITING = frozenset({NEW, CHANGED})


@dataclass(frozen=True)
class AccountNeed:
    """One org connection that a version names, with its state now."""

    provider: str
    label: str
    state: str
    accounts: tuple[connections_store.OrgAccountFacts, ...]
    #: CONN-3b. ``api``, ``mcp`` or ``account`` (``labels.provider_kind``).
    kind: str = "account"
    #: CONN-3b. True for an API that the company added itself. Nobody of us
    #: reviewed its operations, and a GET can change data at some services.
    added_api: bool = False

    def out(self) -> dict[str, Any]:
        """The JSON of the screen."""
        return {"provider": self.provider, "label": self.label, "kind": self.kind,
                "added_api": self.added_api, "state": self.state,
                "accounts": [{"connection_id": a.id, "consent_id": a.consent_id,
                              "connected_by": a.connected_by, "sign_in": a.sign_in}
                             for a in self.accounts if a.consent_id]}


def _org_needs(manifest: Any) -> list[tuple[str, tuple[str, ...] | None]]:
    """The ``org`` connections of *manifest*, each name once, with its scopes."""
    items = manifest.get("connections") if isinstance(manifest, Mapping) else None
    out: dict[str, tuple[str, ...] | None] = {}
    for raw in items if isinstance(items, list) else []:
        item = resolve.connection_item(raw)
        if item is not None and item[1] != "member":
            out.setdefault(item[0], resolve.connection_scopes(raw))
    return list(out.items())


def _state(name: str, scopes: tuple[str, ...] | None, met: resolve.Met,
           pins: resolve.Pins) -> str:
    """The state of one need, from the one rule (``resolve.need_reason``)."""
    reason = resolve.need_reason(name, "org", scopes, met, pins)
    if reason is None:
        return APPROVED
    if reason != resolve.REASON_ORG_APPROVAL:
        return FEWER_RIGHTS
    if name not in met.org:
        return NOT_CONNECTED
    return CHANGED if name in pins else NEW


def _sign_in(name: str, facts: tuple[connections_store.OrgAccountFacts, ...],
             ) -> tuple[connections_store.OrgAccountFacts, ...]:
    """*facts* with the sign-in of an "Add API" connection (CONN-3). The row of one
    holds no mark of it, so the template says it: an API whose admin signs in on
    the page of the provider, such as Zoho Books, reads as the account of a person."""
    template = api_templates.TEMPLATES.get(name.removeprefix("api:"))
    if not name.startswith("api:") or template is None or template.sign_in.kind != "oauth_code":
        return facts
    return tuple(replace(f, sign_in="account") for f in facts)


def _added_api(name: str) -> bool:
    """CONN-3b. True for an "Add API" connection with no template of ours, so its
    operations come from the company (``api_org_templates``)."""
    return (name.startswith(API_PREFIX)
            and name.removeprefix(API_PREFIX) not in api_templates.TEMPLATES)


async def needs_of(db: Any, org: str, versions: Iterable[tuple[str, int, Any]],
                   ) -> dict[tuple[str, int], list[AccountNeed]]:
    """The org account needs of each ``(app_id, version, manifest)`` of
    *versions*. A version that names none is not in the answer, and a call with
    no such version sends no statement."""
    wanted = {(str(a), int(v)): needs for a, v, m in versions if (needs := _org_needs(m))}
    if not wanted:
        return {}
    pins = await account_approvals.pins_of_many(db, list(wanted))
    met = await resolve.met_connections(db, viewer="")
    names = {name for needs in wanted.values() for name, _scopes in needs}
    facts = await connections_store.org_accounts(db, org, names & set(met.org))
    return {key: [AccountNeed(provider=name, label=provider_label(name),
                              state=_state(name, scopes, met, pins.get(key, {})),
                              accounts=_sign_in(name, facts.get(name, ())),
                              kind=provider_kind(name), added_api=_added_api(name))
                  for name, scopes in needs]
            for key, needs in wanted.items()}


async def waiting(db: Any, org: str, *, can_publish: bool,
                  ) -> tuple[list[tuple[packages_store.PendingVersion, list[AccountNeed]]], bool]:
    """The approved versions whose account waits: a new account, a changed one,
    or one that is not connected now. One page. A row that an admin can approve
    comes first, so the rows with no connection never fill the page. Each part
    has the oldest publish first. The second value is True when more rows wait.

    They are the versions of the live ORG installs, and each live version that
    another member approved. The second part holds an app that nobody installed
    yet, so a version whose account approval failed does not leave the list.

    *can_publish* is the check of ``studio:publish`` that the route made. Any
    other value raises ``ApprovalRefused`` before a statement."""
    packages_store.check_publish_right(can_publish)
    installs = [i for i in await resolve.org_installs_with_needs(db)
                if i.version is not None
                and resolve.org_install_approved(i.scope_kind, i.review_status)]
    live = await packages_store.approved_live_with_needs(db, can_publish=can_publish)
    needs = await needs_of(db, org, [(i.app_id, int(i.version), i.manifest) for i in installs
                                     if i.version is not None] + live)
    first = [key for key, found in needs.items() if any(n.state in WAITING for n in found)]
    rest = [key for key, found in needs.items() if key not in set(first)
            and any(n.state == NOT_CONNECTED for n in found)]
    rows, more = await packages_store.approved_versions(db, first, can_publish=can_publish)
    if rest and not more:
        room = packages_store.MAX_PENDING_PAGE - len(rows)
        later, cut = await packages_store.approved_versions(
            db, rest, can_publish=can_publish, limit=max(room, 1))
        rows, more = [*rows, *later[:room]], cut or len(later) > room
    return [(r, needs[(r.package_id, r.version)]) for r in rows], more


__all__ = ["APPROVED", "CHANGED", "FEWER_RIGHTS", "NEW", "NOT_CONNECTED", "WAITING",
           "AccountNeed", "needs_of", "waiting"]
