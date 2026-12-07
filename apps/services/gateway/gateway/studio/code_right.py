"""The code right of AI Studio, and the code switch of the org (WS-STU J7a).

Spec: ``project-docs/specs/ai_studio_rows/J7.md`` (section J7a) and
``ai_studio.md`` §19.10 rules 4 and 5. Writing code is off by default. An
admin names the members who may write code, as a list of D12 grant subjects
(``group:<slug>`` or an email). One admin switch stops all code of the org.
The code right is a Studio setting, not a permission (D180.4, D180.5).

**The store.** The setting lives in the generic ``org_settings`` table under
the key :data:`SETTING_KEY`. This module is the ONE module that names the key
(fence: ``test_studio_code_right.py``). The value is::

    {"writers": [<subject>...], "paused_at": <ISO time or null>,
     "paused_by": <email or null>}

Task 5540 adds one optional key, ``"admins_removed": true``. Only an org on
``STUDIO_CODE_ADMINS_ORGS`` writes it, when an admin removes the row "Admins
(default)". A value without the key is a value of today, so the flag off
changes no stored byte.

Each function takes a session that the caller opened with
``tenant_session()``, and no function takes an org. Each statement names the
bound org beside RLS (fence: ``test_each_statement_names_the_bound_org``, and
``test_r8_each_statement_names_the_bound_org_without_rls``). No migration:
``org_settings`` is tenant-scoped since migration 234.

⚠️ **Never read this setting with ``load_org_setting``.** That function
returns the default on each fault. The default is closed for the list, but it
is OPEN for the switch: a fault would read as "not paused".

**The one gate** is :func:`code_refusal`. Its order is fixed:

1. The org switch. A paused org answers ``code_paused``, also for a listed
   member.
2. The member is an active member of the org with ``feature:studio``. The
   caller passes that answer as ``studio_held``, a REQUIRED argument. The
   caller asks ``studio/access.members_holding_studio`` BEFORE it opens its
   session, because that resolver opens its own session. So the gate never
   holds two pool connections. Each later caller (G8, G16, L1, B5) passes it
   (fence: ``test_each_caller_of_the_gate_passes_studio_held``).
3. The member's email, or a group of the member, is on the list. The groups
   come from ``routes/projects/core._MY_GROUPS_SQL`` at each call. This
   module imports that query and does not copy it, as ``routes/crm/access.py``
   does.
4. A fault never answers None. A fault answers ``code_off``.
5. Task 5540, dark behind ``STUDIO_CODE_ADMINS_ORGS``
   (``routes/studio/flags.code_admins_allowed``). For a listed org, an owner
   or an admin of the org (:data:`_ADMIN_SQL`) passes too, also with an empty
   list, unless an admin removed the default (``admins_removed``). The switch
   and the feature check of steps 1 and 2 still come first. With the org off
   the list, the gate is as before.

**The writers.** :func:`save_writers` writes the list, and :func:`pause_code`
and :func:`resume_code` write the switch. They are separate writes, so a
pause never races an edit of the list. Each write ensures the row, then locks
it (``FOR UPDATE``), then changes only its own half. A write answers the
stored ``updated_by`` and ``updated_at`` (``RETURNING``). :func:`save_writers`
takes an optional ``if_match``: the ``updated_at`` of the read that the client
edits. A token that is not the stored time raises :class:`CodeSettingStale`,
and nothing is written. The one caller of the
three writers is ``routes/studio/code_settings.py`` (fence:
``test_studio_code_right.py``). That route writes the audit line after the
commit.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal

from acb_auth.permissions import normalize_grant_subject
from acb_common import get_logger
from sqlalchemy import text

from gateway.routes.projects.core import _MY_GROUPS_SQL

_log = get_logger("gateway.studio.code_right")

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
SETTING_KEY = "studio_code"

#: The two refusals of the gate. Their sentences are in
#: ``acb_common.studio_limits.ERROR_CODES`` (STU-L6a), and a test holds the
#: two names there.
CODE_OFF: Literal["code_off"] = "code_off"
CODE_PAUSED: Literal["code_paused"] = "code_paused"

Refusal = Literal["code_off", "code_paused"]

#: At most this many subjects on the list.
MAX_WRITERS = 200

#: The org of the session, as the RLS policy reads it.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_BOUND_ORG_SQL = "SELECT NULLIF(current_setting('app.tenant_id', true), '') AS org"

_READ_SQL = (
    "SELECT value, updated_by, updated_at FROM org_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND key = :key"
)

#: A write first makes sure the row exists, so ``FOR UPDATE`` always has a
#: row to lock. Two first writes at once then wait on the one row.
_ENSURE_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO NOTHING"
)

_LOCK_SQL = _READ_SQL + " FOR UPDATE"

#: Task 5540. A row when *email* is an active owner or admin of the bound org.
#: It names the bound org beside RLS on the member and on the role.
_ADMIN_SQL = (
    "SELECT 1 FROM app_user u "
    "JOIN user_role ur ON ur.user_id = u.id "
    "JOIN org_role r ON r.id = ur.role_id "
    f"WHERE u.organization_id = {_BOUND_ORG} AND r.organization_id = {_BOUND_ORG} "
    "AND lower(u.email) = :email AND COALESCE(u.status, 'active') = 'active' "
    "AND r.slug IN ('owner', 'admin') LIMIT 1"
)

_UPDATE_SQL = (
    "UPDATE org_settings SET value = CAST(:value AS JSONB), updated_by = :by, "
    f"updated_at = now() WHERE organization_id = {_BOUND_ORG} AND key = :key "
    "RETURNING updated_by, updated_at"
)


class CodeSettingError(ValueError):
    """A write that the store refuses. The message names the reason."""


class CodeSettingCorrupt(RuntimeError):
    """The stored value does not have the shape of the setting."""


class CodeSettingStale(RuntimeError):
    """The ``If-Match`` time of a write is not the stored time. Another write
    came after the read of the client. :attr:`current` is the stored setting."""

    def __init__(self, current: CodeSetting) -> None:
        super().__init__("the setting changed since the client read it")
        self.current = current


@dataclass(frozen=True)
class CodeSetting:
    """The setting of one org. The default is an empty list, not paused.
    *admins_removed* is True when an admin removed the row "Admins (default)"
    (task 5540). It acts only for an org on ``STUDIO_CODE_ADMINS_ORGS``."""

    writers: tuple[str, ...] = ()
    paused_at: str | None = None
    paused_by: str | None = None
    updated_by: str | None = None
    updated_at: str | None = None
    admins_removed: bool = False

    @property
    def paused(self) -> bool:
        return self.paused_at is not None

    def doc(self) -> dict[str, Any]:
        """The stored value. The key ``admins_removed`` is there only when it
        is True, so a value of today keeps its bytes."""
        out: dict[str, Any] = {"writers": list(self.writers), "paused_at": self.paused_at,
                               "paused_by": self.paused_by}
        if self.admins_removed:
            out["admins_removed"] = True
        return out


def _subject(value: Any) -> str:
    """One subject, folded, or :class:`CodeSettingError`. ``org`` is refused:
    the code right names people, never the whole org."""
    if not isinstance(value, str):
        raise CodeSettingError("A writer is a group:<slug> or an email address.")
    try:
        folded = normalize_grant_subject(value)
    except ValueError as exc:
        raise CodeSettingError(str(exc)) from None
    if folded == "org":
        raise CodeSettingError(
            "The code right names a group:<slug> or an email address, never org.")
    return folded


def fold_subjects(subjects: Iterable[Any]) -> tuple[str, ...]:
    """The subjects folded (D12, R10), in order, with each twin removed.
    Raises :class:`CodeSettingError` for a bad subject, ``org`` or a list
    over :data:`MAX_WRITERS`."""
    out: list[str] = []
    for value in subjects:
        folded = _subject(value)
        if folded not in out:
            out.append(folded)
    if len(out) > MAX_WRITERS:
        raise CodeSettingError(f"The list holds at most {MAX_WRITERS} writers.")
    return tuple(out)


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _parse(row: Any) -> CodeSetting:
    """The setting of a stored row. No row is the default. A value of another
    shape raises :class:`CodeSettingCorrupt`, so a caller never reads it as
    "not paused" or as an empty list by mistake."""
    if row is None:
        return CodeSetting()
    raw = row.value
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise CodeSettingCorrupt("the stored value is not JSON") from None
    if not isinstance(raw, dict):
        raise CodeSettingCorrupt("the stored value is not an object")
    writers = raw.get("writers", [])
    paused_at = raw.get("paused_at")
    paused_by = raw.get("paused_by")
    if not isinstance(writers, list):
        raise CodeSettingCorrupt("writers is not a list")
    if paused_at is not None and (not isinstance(paused_at, str) or not paused_at):
        raise CodeSettingCorrupt("paused_at is not a time")
    if paused_by is not None and not isinstance(paused_by, str):
        raise CodeSettingCorrupt("paused_by is not text")
    admins_removed = raw.get("admins_removed", False)
    if not isinstance(admins_removed, bool):
        raise CodeSettingCorrupt("admins_removed is not true or false")
    try:
        folded = fold_subjects(writers)
    except CodeSettingError:
        raise CodeSettingCorrupt("a stored writer is not a subject") from None
    if list(folded) != writers:
        raise CodeSettingCorrupt("the stored writers are not folded")
    return CodeSetting(writers=folded, paused_at=paused_at, paused_by=paused_by,
                       updated_by=getattr(row, "updated_by", None) or None,
                       updated_at=_iso(getattr(row, "updated_at", None)),
                       admins_removed=admins_removed)


async def read_setting(db: Any) -> CodeSetting:
    """The setting of the bound org. Raises on a fault of the database and on
    a stored value of another shape (:class:`CodeSettingCorrupt`)."""
    row = (await db.execute(text(_READ_SQL), {"key": SETTING_KEY})).first()
    return _parse(row)


async def _locked(db: Any, by: str) -> CodeSetting:
    """Make sure the row exists, lock it, and return the setting."""
    await db.execute(text(_ENSURE_SQL), {
        "key": SETTING_KEY, "value": json.dumps(CodeSetting().doc()), "by": by})
    row = (await db.execute(text(_LOCK_SQL), {"key": SETTING_KEY})).first()
    if row is None:  # RLS hid the row that the ensure made: no bound org
        raise CodeSettingCorrupt("the setting row is not readable")
    return _parse(row)


async def _write(db: Any, old: CodeSetting, new: CodeSetting, by: str) -> CodeSetting:
    """Write *new* when it differs from *old*. Answers the setting with the
    stored ``updated_by`` and ``updated_at``."""
    if new.doc() == old.doc():
        return old
    row = (await db.execute(text(_UPDATE_SQL), {
        "key": SETTING_KEY, "value": json.dumps(new.doc()), "by": by})).first()
    if row is None:  # the locked row is gone: never answer a write that did not land
        raise CodeSettingCorrupt("the setting row is not writable")
    return replace(new, updated_by=row.updated_by or None, updated_at=_iso(row.updated_at))


def _by(by: str) -> str:
    who = str(by or "").strip().lower()
    if "@" not in who:
        raise CodeSettingError("The writer of the setting is an email address.")
    return who


def _same_time(stored: str | None, expected: datetime) -> bool:
    """True when the stored ``updated_at`` is the instant *expected*. The
    compare is of instants, never of strings."""
    if stored is None:
        return False
    try:
        return datetime.fromisoformat(stored) == expected
    except ValueError:
        return False


async def save_writers(db: Any, *, writers: Iterable[Any], by: str,
                       if_match: datetime | None = None,
                       admins_default: bool | None = None,
                       ) -> tuple[CodeSetting, CodeSetting]:
    """Replace the list. The switch stays as it is. Answers ``(old, new)``.
    When the list does not change, nothing is written and ``new`` is
    ``old``. *if_match* is the ``updated_at`` of the read that the client
    edits. When it is not the stored time, :class:`CodeSettingStale` raises
    and nothing is written. None skips the check. *admins_default* (task
    5540) keeps the row "Admins (default)" with True and removes it with
    False. None leaves it as it is. ⚠️ One caller:
    ``routes/studio/code_settings.py``, which sends it only for an org on
    ``STUDIO_CODE_ADMINS_ORGS``."""
    who = _by(by)
    folded = fold_subjects(writers)
    old = await _locked(db, who)
    if if_match is not None and not _same_time(old.updated_at, if_match):
        raise CodeSettingStale(old)
    removed = old.admins_removed if admins_default is None else not admins_default
    new = CodeSetting(writers=folded, paused_at=old.paused_at, paused_by=old.paused_by,
                      admins_removed=removed)
    return old, await _write(db, old, new, who)


async def pause_code(db: Any, *, by: str) -> tuple[CodeSetting, CodeSetting]:
    """Turn the switch on. The list stays as it is. A paused org stays paused
    with its first time and admin, and nothing is written. Answers
    ``(old, new)``. ⚠️ One caller: ``routes/studio/code_settings.py``."""
    who = _by(by)
    old = await _locked(db, who)
    if old.paused:
        return old, old
    new = CodeSetting(writers=old.writers, paused_at=datetime.now(UTC).isoformat(),
                      paused_by=who, admins_removed=old.admins_removed)
    return old, await _write(db, old, new, who)


async def resume_code(db: Any, *, by: str) -> tuple[CodeSetting, CodeSetting]:
    """Turn the switch off. The list stays as it is. Answers ``(old, new)``.
    ⚠️ One caller: ``routes/studio/code_settings.py``."""
    who = _by(by)
    old = await _locked(db, who)
    new = CodeSetting(writers=old.writers, admins_removed=old.admins_removed)
    return old, await _write(db, old, new, who)


async def _member_groups(db: Any, member: str) -> set[str]:
    """The ``group:<slug>`` subjects of *member*, through the Projects read
    model (D12). The query is imported, never copied."""
    rows = (await db.execute(text(_MY_GROUPS_SQL), {"email": member})).fetchall()
    return {str(r.subject).lower() for r in rows if getattr(r, "subject", None)}


def admins_default_on(setting: CodeSetting, org: Any) -> bool:
    """True when the owners and the admins of *org* write code by default
    (task 5540): the org is on ``STUDIO_CODE_ADMINS_ORGS`` and no admin
    removed the default. *org* is the org of the session, never request
    input (R5). The import is lazy: the package of the flags module imports
    the routes, and the routes import this module."""
    from gateway.routes.studio import flags

    return flags.code_admins_allowed(str(org or "") or None) and not setting.admins_removed


async def _is_org_admin(db: Any, member: str) -> bool:
    """True when *member* is an active owner or admin of the bound org."""
    row = (await db.execute(text(_ADMIN_SQL), {"email": member})).first()
    return row is not None


async def code_refusal(db: Any, member: Any, *, studio_held: bool | None
                       ) -> Refusal | None:
    """None when *member* may write code in the org bound to *db*, else the
    refusal: ``code_paused`` or ``code_off``. Never raises, and a fault never
    answers None.

    ⚠️ *studio_held* is REQUIRED. It is the answer of
    ``studio/access.members_holding_studio`` for *member*. Ask that resolver
    BEFORE you open *db*, because it opens its own ``tenant_session``. Then
    this call opens no second pool connection. Only ``True`` passes, so a
    None (a fault or an unknown member) reads as a no.
    """
    who = str(member or "").strip().lower()
    try:
        # A savepoint: a failed read must not poison the caller's transaction.
        async with db.begin_nested():
            setting = await read_setting(db)
            org = (await db.execute(text(_BOUND_ORG_SQL))).scalar()
    except Exception as exc:  # a fault, never a yes
        _log.warning("studio.code_right.read_failed", error=type(exc).__name__)
        return CODE_OFF
    # 1. The org switch comes first, also for a listed member.
    if setting.paused:
        return CODE_PAUSED
    admins = bool(org) and admins_default_on(setting, org)
    if "@" not in who or not org or not (setting.writers or admins):
        return CODE_OFF
    # 2. An active member with feature:studio, as the caller resolved it.
    if studio_held is not True:
        return CODE_OFF
    # 3. The email, or a group of the member, is on the list.
    if who in setting.writers:
        return None
    try:
        async with db.begin_nested():
            groups = await _member_groups(db, who) if setting.writers else set()
            if groups & set(setting.writers):
                return None
            # 5. Task 5540: an owner or an admin of the org, by default.
            if admins and await _is_org_admin(db, who):
                return None
    except Exception as exc:  # a fault, never a yes
        _log.warning("studio.code_right.groups_failed", error=type(exc).__name__)
        return CODE_OFF
    return CODE_OFF
