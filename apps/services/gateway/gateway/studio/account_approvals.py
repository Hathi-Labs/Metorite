"""The one store of the approved org ACCOUNT of a Studio version (WS-STU I9b-2).

Spec: ``project-docs/specs/ai_studio_rows/I9b-2.md``. Migration: the file that
adds ``studio_org_account_approvals`` (620 at build). The callers are
``gateway.package_host.resolve`` (the reads, through ``account_pins``,
``install_org_approval`` and ``read_install_pins``) and
``gateway.routes.studio.packages`` (``POST
/studio/packages/{id}/versions/{n}/approval/account``).
``tests/unit/test_studio_account_approval_r8.py`` runs this SQL on a real
Postgres.

**One module names the table.** This is the one module that runs SQL on
``studio_org_account_approvals``. Fence:
``test_studio_account_approval.py::test_one_module_runs_sql_on_the_table``.

**What a row pins.** One row for each org, app, version and provider: the id
of the org row of the connections store that an admin approved, and the
``consent_id`` of that row at the approval. ``resolve.need_reason`` meets an
``org`` need only when a connected org row of now has both values. Each
connect of a row writes a new ``consent_id`` (``connections/store.py``), so a
connect of another account, or of the same account again, asks again. A new
version has no row, so a widened version asks again too. Both foreign keys
cascade, so a deleted org row and a deleted package take their rows.

**The approval.** :func:`approve_account` runs in ONE transaction: the lock
and the rules of the version (``packages_store.review_for_account``), the
read of the org row under ``FOR KEY SHARE`` (``connections/store.org_account``),
the review move or the keep with its ONE audit row
(``packages_store.record_account_review``), then the upsert.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session(org)``, so RLS binds each statement. An INSERT writes no
``organization_id``: the column DEFAULT reads the bound tenant, and each
statement filters on ``_BOUND_ORG`` too. The org of the connection read is
the org of the session, never request input.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

from gateway.connections import store as connections_store
from gateway.package_host.resolve import AccountPin
from gateway.studio import packages_store

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The longest provider name: ``mcp:`` and 50 characters, as the CHECK holds.
MAX_PROVIDER_CHARS = 60

#: The approved accounts of ONE version of the bound org.
_PINS_SQL = (
    "SELECT provider, CAST(connection_id AS text), CAST(consent_id AS text) "
    "FROM studio_org_account_approvals "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:app AS uuid) "
    "AND version = :v"
)

#: The approved accounts of many versions of the bound org, in ONE read.
_PINS_MANY_SQL = (
    "SELECT CAST(a.app_id AS text), a.version, a.provider, CAST(a.connection_id AS text), "
    "CAST(a.consent_id AS text) FROM studio_org_account_approvals AS a "
    "JOIN unnest(CAST(:apps AS uuid[]), CAST(:versions AS int[])) AS w(app_id, version) "
    "ON w.app_id = a.app_id AND w.version = a.version "
    f"WHERE a.organization_id = {_BOUND_ORG}"
)

#: The write of one approval. A second approval of the same version and
#: provider replaces the account, the scopes, the member and the time.
_UPSERT_SQL = (
    "INSERT INTO studio_org_account_approvals (app_id, version, provider, connection_id, "
    "consent_id, approved_scopes, approved_by) VALUES (CAST(:app AS uuid), :v, :provider, "
    "CAST(:connection AS uuid), CAST(:consent AS uuid), CAST(:scopes AS text[]), :by) "
    "ON CONFLICT (organization_id, app_id, version, provider) DO UPDATE SET "
    "connection_id = EXCLUDED.connection_id, consent_id = EXCLUDED.consent_id, "
    "approved_scopes = EXCLUDED.approved_scopes, approved_by = EXCLUDED.approved_by, "
    "approved_at = now() "
    f"WHERE studio_org_account_approvals.organization_id = {_BOUND_ORG} "
    "RETURNING approved_at"
)

#: The refusal of an approval whose org row has a new consent now: a connect
#: ran between the read of the admin and the approval. Nothing was written.
ACCOUNT_CHANGED = ("This account was connected again after you read it, so nothing was "
                   "approved. Read the connections again, then approve the account you see.")

#: The refusal of a body that names no connected org row of the provider.
NO_SUCH_ACCOUNT = ("Your organization has no connected org account of this provider with "
                   "this id, so nothing was approved. Read the connections again, then send "
                   "the id of a connected org account.")


class AccountNotConnected(packages_store.PackageStoreError):
    """The body names no ``connected`` org row of the provider in the bound
    org. Nothing was written. The route answers 422."""


class AccountChanged(Exception):
    """The ``consent_id`` of the body is not the ``consent_id`` of the org
    row now, under the lock. A connect ran after the admin read the row.
    Nothing was written. The route answers 409. It is not a
    ``PackageStoreError``, so the 422 of the store never takes it."""


@dataclass(frozen=True)
class AccountApproval:
    """The answer of one approval of an org account (WS-STU I9b-2). It names
    the org row by its id only, never its blob or its consent id."""

    package_id: str
    version: int
    review_status: str
    provider: str
    connection_id: str
    consent_id: str
    approved_scopes: tuple[str, ...]
    approved_by: str
    approved_at: datetime | None


def _pin(row: Any) -> AccountPin:
    return AccountPin(connection_id=str(row[0]), consent_id=str(row[1]))


async def pins_of(db: Any, *, app_id: str, version: int) -> dict[str, AccountPin]:
    """The approved account of each provider of ONE version of the bound org.
    A provider with no row is not in the map. An app id that is not a UUID
    gives an empty map before any statement."""
    try:
        app = str(uuid.UUID(str(app_id)))
    except (ValueError, TypeError, AttributeError):
        return {}
    rows = (await db.execute(text(_PINS_SQL), {"app": app, "v": int(version)})).all()
    return {str(r[0]): _pin(r[1:]) for r in rows}


async def pins_of_many(db: Any, versions: Iterable[tuple[str, int]],
                       ) -> dict[tuple[str, int], dict[str, AccountPin]]:
    """The approved accounts of each ``(app_id, version)`` of *versions*, in
    ONE read of the bound org. A version with no row is not in the map. A
    pair whose app id is not a UUID is dropped."""
    apps: list[str] = []
    numbers: list[int] = []
    for app_id, version in versions:
        try:
            apps.append(str(uuid.UUID(str(app_id))))
        except (ValueError, TypeError, AttributeError):
            continue
        numbers.append(int(version))
    if not apps:
        return {}
    rows = (await db.execute(text(_PINS_MANY_SQL), {"apps": apps, "versions": numbers})).all()
    out: dict[tuple[str, int], dict[str, AccountPin]] = {}
    for r in rows:
        out.setdefault((str(r[0]), int(r[1])), {})[str(r[2])] = _pin(r[3:])
    return out


def check_provider(provider: object) -> str:
    """The provider of a body: a text of 1 to :data:`MAX_PROVIDER_CHARS`
    characters, kept as it is. Each other value raises
    :class:`~gateway.studio.packages_store.PackageStoreError`."""
    if not isinstance(provider, str) or not 1 <= len(provider) <= MAX_PROVIDER_CHARS \
            or provider != provider.strip():
        raise packages_store.PackageStoreError(
            f"provider is the name of a connection: a text of 1 to {MAX_PROVIDER_CHARS} "
            "characters.")
    return provider


def _uuid_or_none(raw: object) -> str | None:
    if isinstance(raw, str):
        try:
            return str(uuid.UUID(raw))
        except ValueError:
            return None
    return None


def check_connection_id(connection_id: object) -> str:
    """The connection id of a body: a UUID, as text. Each other value raises
    :class:`~gateway.studio.packages_store.PackageStoreError`."""
    found = _uuid_or_none(connection_id)
    if found is None:
        raise packages_store.PackageStoreError(
            "connection_id is the id of a connected org account: a UUID.")
    return found


def check_consent_id(consent_id: object) -> str:
    """The consent id of a body: the ``consent_id`` of the org row that the
    admin read, a UUID, as text. It is required. Each other value raises
    :class:`~gateway.studio.packages_store.PackageStoreError`."""
    found = _uuid_or_none(consent_id)
    if found is None:
        raise packages_store.PackageStoreError(
            "consent_id is the consent id of the org account that you read: a UUID.")
    return found


async def approve_account(db: Any, approver: str, package_id: str, version: int, *,
                          org: str, provider: object, connection_id: object,
                          consent_id: object, can_publish: bool,
                          code_approval: bool = False, files_sha256: str | None = None,
                          code_screens: bool = False) -> AccountApproval | None:
    """Approve the org account *connection_id* of *provider* for *version*
    (WS-STU I9b-2), in the transaction of *db*.

    *can_publish* is the check of ``studio:publish`` that the route made for
    *approver*. *org* is the org of the session, the org that *db* binds.
    *consent_id* is the consent id of the org row that the admin read. The
    steps:

    1. ``packages_store.review_for_account``: the right, the version row
       ``FOR UPDATE OF v``, the refusal of the publisher and the owner, and
       the state (``pending`` or ``approved``). None when the bound org holds
       no such version. STU-CF-1a: a version that only its owner approved
       needs *files_sha256*, the stored hash of its files, as an approve.
    2. ``connections/store.org_account``: the ``connected`` org row of the
       provider with this id, under ``FOR KEY SHARE``. No row raises
       :class:`AccountNotConnected`. A ``consent_id`` that is not the one of
       the body raises :class:`AccountChanged`, before any write. So a
       connect of another account between the read and the approval never
       gets approved.
    3. ``packages_store.record_account_review``: a ``pending`` version moves
       to ``approved``, an ``approved`` one keeps its state, and ONE audit row
       names the account.
    4. The upsert of the row, with the ``consent_id`` and the scopes of the
       org row now.

    A failed step raises, and ``tenant_session`` rolls the whole call back."""
    if can_publish is not True:
        # The right comes first, before the body, as in ``approve_version``.
        raise packages_store.ApprovalRefused(packages_store.NO_PUBLISH_RIGHT)
    p = check_provider(provider)
    cid = check_connection_id(connection_id)
    expected = check_consent_id(consent_id)
    review = await packages_store.review_for_account(
        db, approver, package_id, version, can_publish=can_publish,
        code_approval=code_approval, files_sha256=files_sha256, code_screens=code_screens)
    if review is None:
        return None
    account = await connections_store.org_account(db, org, cid, p)
    if account is None or account.consent_id is None:
        raise AccountNotConnected(NO_SUCH_ACCOUNT)
    if account.consent_id != expected:
        raise AccountChanged(ACCOUNT_CHANGED)
    scopes = sorted(account.scopes)
    state = await packages_store.record_account_review(
        db, review, {"provider": p, "connection_id": account.id, "scopes": scopes})
    row = (await db.execute(text(_UPSERT_SQL), {
        "app": review.package_id, "v": review.version, "provider": p,
        "connection": account.id, "consent": account.consent_id, "scopes": scopes,
        "by": review.approver})).first()
    return AccountApproval(
        package_id=review.package_id, version=review.version, review_status=state,
        provider=p, connection_id=account.id, consent_id=account.consent_id,
        approved_scopes=tuple(scopes),
        approved_by=review.approver, approved_at=None if row is None else row[0])


__all__ = ["ACCOUNT_CHANGED", "MAX_PROVIDER_CHARS", "NO_SUCH_ACCOUNT", "AccountApproval",
           "AccountChanged", "AccountNotConnected", "approve_account", "check_connection_id",
           "check_consent_id", "check_provider", "pins_of", "pins_of_many"]
