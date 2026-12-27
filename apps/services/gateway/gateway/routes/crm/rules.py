"""CRM · the business rules of an org (WS-53 CRM-Q33 part 3, ``crm_platform.md`` §18.15).

    GET    /crm/rules                  the org's rules and the caller's own
    POST   /crm/rules                  {"body", "scope"} adds one (settings)
    PATCH  /crm/rules/{id}             {"body"} changes one
    DELETE /crm/rules/{id}             removes one
    POST   /crm/rules/propose          {"body", "scope", "module", "field"} a
                                       rule from the chat,
                                       held for the member's confirm. It saves
                                       NOTHING.
    POST   /crm/rules/pending/{id}     {"choice": "save" | "skip"} the confirm,
                                       where id is ``rule:<token>``

A business rule is a short free-text statement of how the org reads its own
data: "All amounts net of GST", or "IP is our real earning. Rent and EB are
pass-through." The owner's words, 2026-10-18: "Store their answers as
preferences."

**The store.** The table ``crm_business_rules`` (migration 283), tenant-scoped
with FORCE row level security. A rule is no part of the mapping plan: a
member who is not an admin writes one, and the plan is the admin's versioned
store with one lock (§18.15, the decision). Only this module writes it.

**Who.** A CRM admin (``admin:access:manage``) writes, changes and removes an
org rule. Each member with CRM access writes, changes and removes a rule for
themselves only, and never reads the rule of another member. The org comes
from the session and the member from ``UserContext`` (R5, R11).

**From the chat, never by itself.** ``crm_propose_rule`` posts the member's
words to ``/crm/rules/propose``. The route checks them and holds them in
tenant Redis for 24 hours, keyed by the org, the member and a token that the
server makes. Nothing is saved until the member confirms: on the web a card,
whose pick passes the card gate of ``crm_answer_question``, and on WhatsApp a
"YES" that the gateway matches (``routes/crm/text_asks.py``). The confirm
reads the words from the server's own hold, never from the request.

**Where a rule goes.** The org-facts seam reads it as subject
``rule:<slug>`` (``routes/crm/facts.py``), so it reaches the CRM facts block
of a chat run. The org's rules reach the mapping prompts too
(``crm_sync/map_pipeline.py``), and a rule that asks for amounts net of GST
steers the recommendation of an amount question (``crm_sync/questions.
steered``).

**A rule that names a field** (CRM-Q34-8, task 3702, §18.17.3). For an org on
``CRM_RULE_FIELDS_ORGS``, a proposal may name ONE field (``module`` and
``field``, both or neither). :func:`_about_field` finds the real entity and
key before anything is held, and the hold carries them to the confirm. The
columns are ``about_entity`` and ``about_field``. :func:`rules_for_fields` is
the one reader of the field list, the total and the refusal of a field. Off
the list, each answer is the one of before, to the byte.

⚠️ Dark: an org outside ``CRM_ANSWER_FIRST_ORGS``
(``flags.answer_first_allowed``) gets 404 ``rules_off`` from each route.

**Change history** (WS-CRM CRM-M1, ``crm_conversational.md`` §8).
:func:`add_rule` and :func:`change_rule_in` log one row each through
``change_log.log_change``, in the transaction of the write. An org rule is
at the ``team`` level of the ladder. A member's own rule is at the ``own``
level, and its row is private to that member. The confirm of a held rule
logs ``via`` ``chat`` or ``whatsapp``. The Undo of a new rule removes it, and
the Undo of a change writes the old words, each through the helper of the
route and its owner checks. ``DELETE /crm/rules/{id}`` logs in PR 2. A write
of the settings routes that the CRM assistant sent logs ``via`` ``chat``
(``change_log.via_of``, P-3f, task 3956), and each other one logs ``ui``.

Fences: ``tests/unit/test_crm_rule_fields.py``,
``tests/unit/test_crm_rule_fields_r8.py``,
``tests/unit/test_crm_answer_first.py``,
``tests/unit/test_crm_answer_first_r8.py`` and
``tests/unit/test_crm_change_history.py``.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from gateway.routes.crm import change_log
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change, quoted
from gateway.routes.crm.core import _tenant_session, router
from gateway.routes.crm.field_rules import _organization, _require_mirror
from gateway.routes.crm.fields import ENTITY_BY_SLUG, MODULE_PREFIX, FieldRule
from gateway.routes.crm.flags import (
    answer_first_allowed,
    crm_mirror_allowed,
    require_crm_mirror,
    rule_fields_allowed,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

_log = get_logger("crm.rules")

#: The code of the 404 that an org outside ``CRM_ANSWER_FIRST_ORGS`` gets.
RULES_OFF = "rules_off"

#: The longest rule, and the most rules of one owner (the org, or a member).
BODY_MAX = 300
RULES_MAX = 30

#: The words of a scope on the wire, and in the table.
SCOPE_ORG = "org"
SCOPE_ME = "me"
_TABLE_SCOPE = {SCOPE_ORG: "org", SCOPE_ME: "member"}

#: Where a member confirmed a rule.
ORIGIN_SETTINGS = "settings"
ORIGIN_CHAT = "chat"
ORIGIN_WHATSAPP = "whatsapp"

#: The tenant Redis namespace of a rule that waits for the member's confirm,
#: and how long it waits.
PENDING_NAMESPACE = "crm_rule_pending"
PENDING_TTL_S = 24 * 3600

#: The keys of the two options of a confirm.
SAVE = "save"
SKIP = "skip"
#: What the card shows for each key. The gateway checks a late pick against it.
OPTION_LABELS: dict[str, str] = {SAVE: "Save the rule", SKIP: "Do not save"}

#: The shape of a token of a held rule, and of its id on a card.
TOKEN_RE = re.compile(r"^[0-9a-f]{16}$")
RULE_ID_PREFIX = "rule:"

_GUARDS = [Depends(require_crm_mirror)]

_COLUMNS = ("id::text AS id, scope, member_email, slug, body, origin, created_by, "
            "updated_by, updated_at, about_entity, about_field")

#: THE predicate of who reads a rule: the org's rules and the caller's own.
#: The org is in it, and row level security is under it.
_READS_SQL = (
    "WHERE organization_id = CAST(:org AS uuid) "
    "AND (scope = 'org' OR (scope = 'member' AND member_email = :me)) "
)
#: Org rules first.
_ORDER_SQL = "ORDER BY (scope = 'member'), created_at, id"
_LIST_SQL = f"SELECT {_COLUMNS} FROM crm_business_rules {_READS_SQL}{_ORDER_SQL}"
#: CRM-Q34-8: the same rules, about the fields of one entity only.
_FIELDS_SQL = (
    f"SELECT scope, body, about_field FROM crm_business_rules {_READS_SQL}"
    "AND about_entity = :entity AND about_field = ANY(CAST(:keys AS text[])) "
    f"{_ORDER_SQL}"
)
_ORG_SQL = (
    "SELECT body FROM crm_business_rules WHERE organization_id = CAST(:org AS uuid) "
    "AND scope = 'org' ORDER BY created_at, id"
)
_ONE_SQL = (
    f"SELECT {_COLUMNS} FROM crm_business_rules "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_SLUGS_SQL = (
    "SELECT slug FROM crm_business_rules WHERE organization_id = CAST(:org AS uuid) "
    "AND scope = :scope AND COALESCE(member_email, '') = :member"
)
_INSERT_SQL = (
    "INSERT INTO crm_business_rules (organization_id, scope, member_email, slug, body, "
    "origin, created_by, updated_by, about_entity, about_field) "
    "VALUES (CAST(:org AS uuid), :scope, :member, :slug, :body, :origin, :by, :by, "
    f":about_entity, :about_field) RETURNING {_COLUMNS}"
)
_UPDATE_SQL = (
    "UPDATE crm_business_rules SET body = :body, updated_by = :by, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    f"RETURNING {_COLUMNS}"
)
_DELETE_SQL = (
    "DELETE FROM crm_business_rules WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid) RETURNING id"
)


def rules_off() -> HTTPException:
    return HTTPException(status_code=404, detail={
        "code": RULES_OFF, "message": "Business rules are off for this organization.",
    })


def _refuse(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


# ── Pure rules ──────────────────────────────────────────────────────────────

#: A character that a rule never holds: a control character or a mark that
#: hides text. A rule reaches a prompt, so it stays plain text.
_HIDDEN = re.compile(r"[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁠-⁤]")


#: The classes of a character that no card shows: control, format, private
#: use and unassigned. New words of a rule hold none of them (task 6483).
_UNSEEN = frozenset({"Cc", "Cf", "Co", "Cn"})


#: Each quote that a label on the confirm card drops: the straight ones, the
#: curly and low ones, the angle ones and the backtick.
_NO_QUOTES = dict.fromkeys(map(ord, "\"'`\u00ab\u00bb\u2018\u2019\u201a\u201b\u201c\u201d"
                                   "\u201e\u201f\u2039\u203a\uff02\uff07"))


def clean_body(raw: Any, *, stored: bool = False) -> str | None:
    """The words of a rule, or None when they are no rule: a string of 1 to
    :data:`BODY_MAX` characters after the spaces fold, with no control
    character and no mark that hides text.

    New words also hold no character of :data:`_UNSEEN` (task 6483):
    ``member_said`` drops such a character before it compares, so a model
    could add it to the words of the member. Words that are *stored* already
    keep the older check, so the catalogue (``crm_sync.catalogue``) and an
    Undo do not lose a text that holds a soft hyphen."""
    if not isinstance(raw, str):
        return None
    text_ = unicodedata.normalize("NFC", raw)
    spaced = text_.replace("\n", " ").replace("\t", " ")
    if _HIDDEN.search(spaced) or (
            not stored and any(unicodedata.category(c) in _UNSEEN and not c.isspace()
                               for c in spaced)):
        return None
    folded = " ".join(text_.split())
    return folded if 0 < len(folded) <= BODY_MAX else None


def _label(raw: Any) -> str:
    """A field or module label for the confirm card (CRM-Q34-8), as plain
    text: no control character, no mark that hides or turns text, and no
    quote. So a label of the source cannot make the card read as another
    rule. The class ``Cf`` holds each mark of :data:`_HIDDEN` and the
    direction isolates too."""
    kept = "".join(" " if c.isspace() else c for c in str(raw)
                   if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf"))
    return " ".join(kept.translate(_NO_QUOTES).split())


def slug_of(body: str, taken: set[str] | frozenset[str] = frozenset()) -> str:
    """The short id of a rule: its first words in lower case, joined by
    ``-``, at most 40 characters, cut between two words. A slug that the
    owner holds already takes ``-2``, ``-3`` and on."""
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", body).lower())
    joined = "-".join(words)
    base = joined[:40]
    if len(joined) > 40 and joined[40] != "-" and "-" in base:
        base = base.rsplit("-", 1)[0]
    base = base.strip("-") or "rule"
    slug, n = base, 2
    while slug in taken:
        slug = f"{base[:40]}-{n}"
        n += 1
    return slug


def member_of(user: Any) -> str:
    """The email key of the caller, from ``UserContext`` only (R5, R11)."""
    email = (getattr(user, "email", None) or "").strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=403, detail="Forbidden: no member for this call.")
    return email


def is_admin(user: Any) -> bool:
    return bool(user.has_permission(ADMIN_PERMISSION))


def _check_scope(user: Any, scope: str) -> None:
    """403 ``rule_admin_only`` when a member who is not an admin names the org."""
    if scope == SCOPE_ORG and not is_admin(user):
        raise _refuse(403, "rule_admin_only",
                      "Only a CRM admin sets a rule for everyone. You can save it for "
                      "yourself.")


# ── The wire ────────────────────────────────────────────────────────────────


class RuleModel(BaseModel):
    id: str
    #: ``org`` (for everyone) or ``me`` (for the caller only).
    scope: str
    slug: str
    body: str
    #: The caller may change and remove it.
    editable: bool
    #: Who changed it last, by display name, never an email ("A member"
    #: when the directory names nobody), and when.
    by: str
    at: str
    origin: str


class RulesOut(BaseModel):
    rules: list[RuleModel]
    #: The caller is a CRM admin, so the screen offers an org rule.
    can_admin: bool


class RuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=2000)
    scope: Literal["org", "me"] = SCOPE_ME


#: The longest entity and the longest key of the field of a rule. The CHECK of
#: the migration holds the same number.
ABOUT_MAX = 200


class RuleToHold(RuleIn):
    """The body of ``POST /crm/rules/propose``. CRM-Q34-8: *module* and *field*
    name the one field of the rule, by key or by label, both or neither."""

    module: str | None = Field(default=None, max_length=ABOUT_MAX)
    field: str | None = Field(default=None, max_length=ABOUT_MAX)


class RulePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=2000)


class ProposeOut(BaseModel):
    """A rule held for the member's confirm. It is no rule yet."""

    id: str
    token: str
    scope: str
    body: str
    #: The question of the confirm, why it asks, and its two options.
    question: str
    why: str
    options: list[dict[str, str]]


class PendingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: Literal["save", "skip"]


class PendingOut(BaseModel):
    #: ``saved`` or ``skipped``.
    result: str
    line: str
    rule: RuleModel | None = None


def _scope_word(row: Any) -> str:
    return SCOPE_ORG if str(row.scope) == "org" else SCOPE_ME


def _model(row: Any, user: Any, names: dict[str, str]) -> RuleModel:
    scope = _scope_word(row)
    who = str(row.updated_by or "").strip().lower()
    return RuleModel(
        id=str(row.id), scope=scope, slug=str(row.slug), body=str(row.body),
        editable=is_admin(user) if scope == SCOPE_ORG else True,
        by=names.get(who) or "A member", at=row.updated_at.isoformat()
        if row.updated_at is not None else "", origin=str(row.origin),
    )


async def _names(db: Any, rows: list[Any]) -> dict[str, str]:
    from gateway.routes.people.core import names_of

    return await names_of(db, {str(r.updated_by or "") for r in rows})


# ── The reads that other modules use ────────────────────────────────────────


@dataclass(frozen=True)
class RuleRow:
    """One rule as a reader of another module sees it: no email."""

    scope: str
    slug: str
    body: str


async def rules_for(db: Any, org: str, member: str | None) -> list[RuleRow]:
    """The org's rules and the rules of *member*, in the caller's tenant
    session. Empty outside ``CRM_ANSWER_FIRST_ORGS``. A member never reads
    the rule of another member."""
    if not answer_first_allowed(org):
        return []
    # With no member, "" matches no rule of a member: each one holds an email.
    rows = (await db.execute(text(_LIST_SQL), {
        "org": org, "me": (member or "").strip().lower()})).fetchall()
    return [RuleRow(scope=_scope_word(r), slug=str(r.slug), body=str(r.body)) for r in rows]


async def org_rule_texts(db: Any, org: str) -> list[str]:
    """The words of the org's rules (never a member's), for the mapping
    prompts. Empty outside ``CRM_ANSWER_FIRST_ORGS``."""
    if not answer_first_allowed(org):
        return []
    return [str(r.body) for r in (await db.execute(text(_ORG_SQL), {"org": org})).fetchall()]


def rules_reader(user: Any) -> tuple[str, str] | None:
    """The org and the member of a call that reads the rules of a field
    (CRM-Q34-8), or None: no caller, an org off ``CRM_RULE_FIELDS_ORGS``, and
    a script of the sandbox door, which gets no rule. Both come from
    ``UserContext`` (R5)."""
    if user is None or getattr(user, "sandbox", None) is not None:
        return None
    org = str(getattr(user, "organization_id", None) or "")
    if not rule_fields_allowed(org):
        return None
    return org, (getattr(user, "email", None) or "").strip().lower()


async def rules_for_fields(db: Any, org: str, member: str | None, entity: str,
                           keys: Collection[str]) -> list[FieldRule]:
    """The rules about the fields *keys* of *entity* that *member* reads, org
    rules first: THE reader of the field list, the total and the refusal of a
    field (CRM-Q34-8). It runs in the caller's tenant session, with the
    predicate of :func:`rules_for`, so nobody reads the rule of another
    member. Empty outside ``CRM_RULE_FIELDS_ORGS``. *entity* is a core slug or
    ``module:<ApiName>``. A rule whose field is gone matches no key here."""
    wanted = sorted({str(k) for k in keys if k})
    if not wanted or not rule_fields_allowed(org):
        return []
    rows = (await db.execute(text(_FIELDS_SQL), {
        "org": org, "me": (member or "").strip().lower(), "entity": entity,
        "keys": wanted})).fetchall()
    return [FieldRule(field=str(r.about_field), scope=_scope_word(r), body=str(r.body))
            for r in rows]


async def field_rules_beside(user: Any, entity: str, keys: Collection[str],
                             ) -> list[FieldRule]:
    """:func:`rules_for_fields` in a session of its own, for an answer that is
    ready already: a total or a refusal. A fault is logged and gives no rule,
    because a rule never costs the member the answer."""
    who = rules_reader(user)
    if who is None or not keys:
        return []
    try:
        async with _tenant_session() as db:
            return await rules_for_fields(db, *who, entity, keys)
    except Exception as exc:
        _log.warning("crm.rules.fields_read_failed", error_type=type(exc).__name__)
        return []


# ── The writer ──────────────────────────────────────────────────────────────


async def add_rule(db: Any, org: str, user: Any, body: str, scope: str, origin: str,
                   *, via: str | None = None,
                   about: tuple[str, str] | None = None) -> Any:
    """THE writer of a new rule, in the caller's transaction: the settings
    route and the confirm of a held rule both call it. The caller checked
    the words (:func:`clean_body`) and the scope (:func:`_check_scope`).
    *via* is the server's own reading (``change_log.via_of``). With none, the
    origin decides it, as before. *about* is the entity and the key of the one
    field of the rule, from the server's own hold (CRM-Q34-8)."""
    member = member_of(user)
    table_scope = _TABLE_SCOPE[scope]
    owner = "" if scope == SCOPE_ORG else member
    taken = {str(r.slug) for r in (await db.execute(text(_SLUGS_SQL), {
        "org": org, "scope": table_scope, "member": owner})).fetchall()}
    if len(taken) >= RULES_MAX:
        raise _refuse(409, "too_many_rules",
                      f"A list holds at most {RULES_MAX} rules. Remove one first.")
    try:
        row = (await db.execute(text(_INSERT_SQL), {
            "org": org, "scope": table_scope, "member": owner or None,
            "slug": slug_of(body, taken), "body": body, "origin": origin, "by": member,
            "about_entity": about[0] if about else None,
            "about_field": about[1] if about else None,
        })).first()
    except IntegrityError as exc:
        raise _refuse(409, "rule_moved", "The rules changed. Try again.") from exc
    await log_change(db, user, Change(
        area="rule", action=change_log.CREATE,
        summary=f"Added the business rule {quoted(body)}",
        ladder=_ladder(scope), entity_id=str(row.id),
        after={"scope": scope, "slug": str(row.slug), "body": body, **_about_of(row)},
        private_to=None if scope == SCOPE_ORG else member,
    ), via=via or _VIA_OF_ORIGIN.get(origin, change_log.VIA_UI))
    return row


def _about_of(row: Any) -> dict[str, str]:
    """The field of a rule for the Change history (CRM-Q34-8). Empty for a rule
    that names none, so its history row is the one of before."""
    entity, key = getattr(row, "about_entity", None), getattr(row, "about_field", None)
    return {"about_entity": str(entity), "about_field": str(key)} if entity and key else {}


#: Where a member confirmed a rule → through what it came, in the Change history.
_VIA_OF_ORIGIN: dict[str, str] = {
    ORIGIN_SETTINGS: change_log.VIA_UI,
    ORIGIN_CHAT: change_log.VIA_CHAT,
    ORIGIN_WHATSAPP: change_log.VIA_WHATSAPP,
}


def _ladder(scope: str) -> str:
    """An org rule is a team change, and a member's own rule is their own
    space (D164)."""
    return change_log.TEAM if scope == SCOPE_ORG else change_log.OWN


async def change_rule_in(
    db: Any, org: str, user: Any, rule_id: str, body: str,
    *, undoes: str | None = None, via: str = change_log.VIA_UI,
) -> Any:
    """The write of ``PATCH /crm/rules/{id}``, in the caller's transaction.
    Returns the row. The route and the Undo of a change both call it, with
    the owner checks of :func:`_owned`. It logs one row when the words
    change (CRM-M1)."""
    old = await _owned(db, org, user, rule_id)
    row = (await db.execute(text(_UPDATE_SQL), {
        "org": org, "id": rule_id, "body": body, "by": member_of(user)})).first()
    if str(old.body) != body:
        scope = _scope_word(old)
        await log_change(db, user, Change(
            area="rule", action=change_log.CHANGE,
            summary=f"Changed the business rule {quoted(old.body)}",
            ladder=_ladder(scope), entity_id=str(old.id),
            before={"body": str(old.body)}, after={"body": body},
            private_to=None if scope == SCOPE_ORG else str(old.member_email or ""),
        ), via=via, undoes=undoes)
    return row


async def remove_rule_in(db: Any, org: str, user: Any, rule_id: str) -> Any:
    """The write of ``DELETE /crm/rules/{id}``. Returns the rule that went.
    The Undo of a new rule calls it too."""
    row = await _owned(db, org, user, rule_id)
    await db.execute(text(_DELETE_SQL), {"org": org, "id": rule_id})
    return row


async def _owned(db: Any, org: str, user: Any, rule_id: str) -> Any:
    """The rule *rule_id* that the caller may change, or 404 / 403. A rule
    of another member reads as absent, so its words never leak."""
    try:
        uuid.UUID(str(rule_id))
    except ValueError as exc:
        raise _refuse(404, "no_rule", "There is no such rule.") from exc
    row = (await db.execute(text(_ONE_SQL), {"org": org, "id": rule_id})).first()
    if row is None or (str(row.scope) == "member"
                       and str(row.member_email or "") != member_of(user)):
        raise _refuse(404, "no_rule", "There is no such rule.")
    if str(row.scope) == "org" and not is_admin(user):
        raise _refuse(403, "rule_admin_only", "Only a CRM admin changes a rule for everyone.")
    return row


def _org_or_off(user: Any) -> str:
    org = _organization(user)
    if not answer_first_allowed(org):
        raise rules_off()
    return org


async def _via(request: Request | None) -> str:
    """``chat`` when the CRM assistant sent this write, else ``ui``
    (``change_log.via_of``, P-3f, task 3956). FastAPI always passes the
    request. A direct call of the route function has none and logs ``ui``."""
    return await change_log.via_of(request) if request is not None else change_log.VIA_UI


def _body_or_422(raw: Any, *, stored: bool = False) -> str:
    body = clean_body(raw, stored=stored)
    if body is None:
        raise _refuse(422, "bad_rule",
                      f"A rule is plain text of 1 to {BODY_MAX} characters, "
                      "with no hidden mark.")
    return body


# ── The routes ──────────────────────────────────────────────────────────────


@router.get("/rules", response_model=RulesOut, dependencies=_GUARDS)
async def list_rules(user: UserContext = Depends(get_current_user)) -> RulesOut:
    """The org's rules and the caller's own. Each member with CRM access
    reads them. It reads only."""
    org = _org_or_off(user)
    me = member_of(user)
    async with _tenant_session() as db:
        await _require_mirror(db, org)
        rows = (await db.execute(text(_LIST_SQL), {"org": org, "me": me})).fetchall()
        names = await _names(db, list(rows))
    return RulesOut(rules=[_model(r, user, names) for r in rows], can_admin=is_admin(user))


@router.post("/rules", response_model=RuleModel, dependencies=_GUARDS)
async def create_rule(
    payload: RuleIn, user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]  # FastAPI injects it
) -> RuleModel:
    """Add a rule from the CRM settings. An org rule needs a CRM admin."""
    org = _org_or_off(user)
    body = _body_or_422(payload.body)
    _check_scope(user, payload.scope)
    via = await _via(request)
    async with _tenant_session() as db:
        await _require_mirror(db, org)
        row = await add_rule(db, org, user, body, payload.scope, ORIGIN_SETTINGS, via=via)
        names = await _names(db, [row])
    _log.info("crm.rules.added", organization_id=org, scope=payload.scope, origin="settings")
    return _model(row, user, names)


@router.patch("/rules/{rule_id}", response_model=RuleModel, dependencies=_GUARDS)
async def change_rule(
    rule_id: str, payload: RulePatch, user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]  # FastAPI injects it
) -> RuleModel:
    """Change the words of a rule. The slug stays, so its fact keeps its
    subject."""
    org = _org_or_off(user)
    body = _body_or_422(payload.body)
    via = await _via(request)
    async with _tenant_session() as db:
        await _require_mirror(db, org)
        row = await change_rule_in(db, org, user, rule_id, body, via=via)
        names = await _names(db, [row])
    return _model(row, user, names)


@router.delete("/rules/{rule_id}", dependencies=_GUARDS)
async def remove_rule(rule_id: str, user: UserContext = Depends(get_current_user)) -> dict:
    """Remove a rule."""
    org = _org_or_off(user)
    async with _tenant_session() as db:
        await _require_mirror(db, org)
        await remove_rule_in(db, org, user, rule_id)
    return {"id": rule_id, "removed": True}


@change_log.undoes("rule")
async def _undo_rule(db: Any, user: Any, logged: Logged) -> None:
    """A new rule goes, and a change takes the old words back. Each path
    has the guards of the routes: the flags, Mirror mode and the owner.
    Each path first checks that the rule still holds the values of this
    change, so a rule that changed again since is a 409 and stays."""
    org = _org_or_off(user)
    if not crm_mirror_allowed(org):
        raise HTTPException(status_code=404, detail="Not Found")
    await _require_mirror(db, org)
    rule_id = str(logged.entity_id or "")
    # FOR UPDATE: the check of the values holds until the write.
    current = (await db.execute(
        text(_ONE_SQL + " FOR UPDATE"), {"org": org, "id": rule_id},
    )).first()
    if current is None:
        raise change_log.gone(logged.area)
    # A row of before CRM-Q34-8 names no field, and `same_values` reads only the
    # keys that the row holds, so its Undo works as before.
    now = {"scope": _scope_word(current), "slug": str(current.slug),
           "body": str(current.body), **_about_of(current)}
    if not change_log.same_values(now, logged.after):
        raise change_log.changed_since()
    if logged.action == change_log.CREATE:
        row = await remove_rule_in(db, org, user, rule_id)
        scope = _scope_word(row)
        await log_change(db, user, Change(
            area="rule", action=change_log.DELETE,
            summary=f"Removed the business rule {quoted(row.body)}",
            ladder=_ladder(scope), entity_id=str(row.id),
            before={"scope": scope, "slug": str(row.slug), "body": str(row.body),
                    **_about_of(row)},
            private_to=None if scope == SCOPE_ORG else str(row.member_email or ""),
        ), undoes=logged.id)
        return
    body = _body_or_422((logged.before or {}).get("body"), stored=True)
    await change_rule_in(db, org, user, rule_id, body, undoes=logged.id)


# ── The member purge (CRM-Q33 fix round 1, P2) ──────────────────────────────

#: The word that takes the place of a purged member's address on an org rule.
FORMER_MEMBER = "former-member"

_SCRUB_SQL = (
    "UPDATE crm_business_rules SET "
    "created_by = CASE WHEN lower(created_by) = :email THEN :word ELSE created_by END, "
    "updated_by = CASE WHEN lower(updated_by) = :email THEN :word ELSE updated_by END "
    "WHERE organization_id = CAST(:org AS uuid) AND scope = 'org' "
    "AND (lower(created_by) = :email OR lower(updated_by) = :email) RETURNING id"
)


async def scrub_member(db: Any, org: str, email: str) -> int:
    """Take a purged member's address off each org rule, in the caller's
    transaction. The rule stays, because it is the org's. The member's own
    rules go through the delete list of the purge
    (``routes/admin/members._PURGE_DELETES``). Returns the rows changed."""
    me = (email or "").strip().lower()
    if "@" not in me:
        return 0
    rows = (await db.execute(text(_SCRUB_SQL), {
        "org": org, "email": me, "word": FORMER_MEMBER})).fetchall()
    return len(rows)


# ── From the chat: hold, then confirm ───────────────────────────────────────


def _redis() -> Any:
    from acb_common.tenant_redis import get_tenant_redis

    return get_tenant_redis()


def _pending_key(member: str, token: str) -> Any:
    from acb_common.tenant_redis import key

    return key(PENDING_NAMESPACE, member, token)


def confirm_question(body: str, scope: str, about: str | None = None) -> tuple[str, str]:
    """The question of a confirm, and why it asks. Plain words, and no name
    of the engine. *about* names the field of the rule by its label
    (CRM-Q34-8, :func:`_about_field`)."""
    who = ("everyone in your organization" if scope == SCOPE_ORG
           else "your own answers only")
    return (f'Save this business rule{f" about the field {about}" if about else ""}? "{body}"',
            f"The AI then follows it in each answer about your CRM data. It applies to {who}. "
            "You can change it later in CRM settings, Business rules.")


def option_list() -> list[dict[str, str]]:
    return [{"key": k, "label": v} for k, v in OPTION_LABELS.items()]


async def _about_field(db: Any, module: str, field: str) -> dict[str, str]:
    """The one field that a proposal names (CRM-Q34-8), as the hold keeps it:
    the real entity, the real key, and the words of the card, which name the
    field and its module by label.

    *module* is a core slug, or a module by its API name or a label, with or
    without ``module:``. The resolvers are the ones of a total
    (``modules.resolve_module`` and ``FieldScope.ref``), so an unknown name is
    their 404 or 422, and the caller holds nothing."""
    from gateway.routes.crm.field_sql import _quoted, core_scope, field_hint, module_scope
    from gateway.routes.crm.modules import mirrored_modules, resolve_module
    from gateway.routes.crm.records import refuse_nul

    refuse_nul([(module, field)])
    slug = module.lower()
    if slug in ENTITY_BY_SLUG:
        scope, entity, owner = await core_scope(db, slug), slug, slug
        ref = scope.ref(field)
    else:
        if slug.startswith(MODULE_PREFIX):
            module = module[len(MODULE_PREFIX):].strip()
        mirrored = await mirrored_modules(db)
        name = resolve_module(mirrored, module)
        entity, owner = f"{MODULE_PREFIX}{name}", str(mirrored[name].get("label") or name)
        scope = await module_scope(db, name)
        try:
            ref = scope.ref(field, by_label=True)
        except HTTPException as exc:
            raise await field_hint(db, name, exc) from None
    if ref.parts:
        raise _refuse(422, "rule_one_field", "A rule names one field, and this is a sum of "
                      f"{len(ref.parts)} fields. Give the key of one field.")
    return {"about_entity": entity, "about_field": ref.key,
            "about": (f"{_quoted(_label(ref.label) or ref.key)} of "
                      f"{_quoted(_label(owner) or entity)}")}


async def propose(org: str, user: Any, raw_body: Any, scope: str, *,
                  module: str | None = None, field: str | None = None) -> ProposeOut:
    """Hold a rule for the member's confirm (the chat, never by itself). It
    checks the words and the scope, and saves NOTHING. A Redis outage is a
    503: with no hold, there is nothing to confirm. *module* and *field* name
    the one field of the rule, both or neither (CRM-Q34-8)."""
    from acb_common.tenant_redis import OUTAGE_ERRORS, organization_scope

    body = _body_or_422(raw_body)
    _check_scope(user, scope)
    module, field = (module or "").strip(), (field or "").strip()
    if bool(module) != bool(field):
        raise _refuse(422, "rule_field_pair",
                      "Give module and field together, or give neither. Nothing is held.")
    about: dict[str, str] = {}
    if module and field:
        async with _tenant_session() as db:
            about = await _about_field(db, module, field)
    member = member_of(user)
    token = secrets.token_hex(8)
    try:
        with organization_scope(org):
            await _redis().setex(_pending_key(member, token), PENDING_TTL_S,
                                 json.dumps({"body": body, "scope": scope, **about}))
    except OUTAGE_ERRORS as exc:
        raise HTTPException(status_code=503, headers={"Retry-After": "30"}, detail={
            "code": "hold_unavailable",
            "message": "The rule could not be held for your confirm now. Try again soon.",
        }) from exc
    question, why = confirm_question(body, scope, about.get("about"))
    return ProposeOut(id=f"{RULE_ID_PREFIX}{token}", token=token, scope=scope, body=body,
                      question=question, why=why, options=option_list())


async def pending_rule(org: str, member: str, token: str) -> dict[str, str] | None:
    """The held rule of *member* with *token*, or None. It reads only."""
    from acb_common.tenant_redis import organization_scope

    if not TOKEN_RE.match(token or ""):
        return None
    try:
        with organization_scope(org):
            raw = await _redis().get(_pending_key(member, token))
    except Exception:
        return None
    return _held(raw)


#: CRM-Q34-8: the keys of a hold that name the field of its rule.
_HELD_ABOUT = ("about_entity", "about_field", "about")


def _held(raw: Any) -> dict[str, str] | None:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    try:
        held = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return None
    if (not isinstance(held, dict) or held.get("scope") not in (SCOPE_ORG, SCOPE_ME)
            or clean_body(held.get("body")) is None):
        return None
    out = {"body": str(held["body"]), "scope": str(held["scope"])}
    # CRM-Q34-8: a hold of before the slice names no field. A hold with a part
    # of the field only is no hold of ours, so it is gone.
    about = {k: held[k] for k in _HELD_ABOUT if k in held}
    if about and (len(about) != len(_HELD_ABOUT)
                  or not all(isinstance(v, str) and 0 < len(v) <= ABOUT_MAX
                             for v in about.values())):
        return None
    return {**out, **about}


async def confirm(org: str, user: Any, token: str, choice: str, origin: str) -> PendingOut:
    """The member's confirm of a held rule. The words come from the server's
    hold (GETDEL, one use), never from the request. ``save`` writes the rule
    through :func:`add_rule`, and checks the scope again. ``skip`` drops the
    hold. A hold that is gone gives 409 ``rule_moved``."""
    from acb_common.tenant_redis import OUTAGE_ERRORS, organization_scope

    if not TOKEN_RE.match(token or ""):
        raise _refuse(404, "no_rule", "There is no such rule.")
    member = member_of(user)
    try:
        with organization_scope(org):
            raw = await _redis().getdel(_pending_key(member, token))
    except OUTAGE_ERRORS as exc:
        raise HTTPException(status_code=503, headers={"Retry-After": "30"}, detail={
            "code": "hold_unavailable", "message": "Try again soon.",
        }) from exc
    held = _held(raw)
    if held is None:
        raise _refuse(409, "rule_moved", "This rule is no longer waiting. Say it again.")
    if choice == SKIP:
        return PendingOut(result="skipped", line="The rule is not saved.")
    _check_scope(user, held["scope"])
    # The tenant is the caller's: the request bound it, or the WhatsApp run
    # bound the org of the phone's link (R5).
    async with _tenant_session() as db:
        await _require_mirror(db, org)
        about = ((held["about_entity"], held["about_field"])
                 if "about_field" in held else None)
        row = await add_rule(db, org, user, held["body"], held["scope"], origin, about=about)
        names = await _names(db, [row])
    _log.info("crm.rules.added", organization_id=org, scope=held["scope"], origin=origin)
    who = "for everyone" if held["scope"] == SCOPE_ORG else "for you"
    return PendingOut(result="saved", line=f'Saved {who}: "{held["body"]}"',
                      rule=_model(row, user, names))


def _no_field_when_off(payload: RuleToHold, user: Any) -> None:
    """Off ``CRM_RULE_FIELDS_ORGS``, *module* and *field* are the unknown keys
    that they were before CRM-Q34-8: the 422 of ``extra="forbid"``, to the
    byte, before any other check of the route."""
    extra = [k for k in ("module", "field") if k in payload.model_fields_set]
    if extra and not rule_fields_allowed(getattr(user, "organization_id", None)):
        raise RequestValidationError([{
            "type": "extra_forbidden", "loc": ("body", k),
            "msg": "Extra inputs are not permitted", "input": getattr(payload, k),
        } for k in extra])


@router.post("/rules/propose", response_model=ProposeOut, dependencies=_GUARDS)
async def propose_rule(payload: RuleToHold, user: UserContext = Depends(get_current_user),
                       ) -> ProposeOut:
    """Hold a rule from the chat for the member's confirm. It saves nothing.
    CRM-Q34-8: *module* and *field* name the one field of the rule."""
    _no_field_when_off(payload, user)
    org = _org_or_off(user)
    async with _tenant_session() as db:
        await _require_mirror(db, org)
    return await propose(org, user, payload.body, payload.scope,
                         module=payload.module, field=payload.field)


@router.post("/rules/pending/{rule_id}", response_model=PendingOut, dependencies=_GUARDS)
async def confirm_rule(rule_id: str, payload: PendingIn,
                       user: UserContext = Depends(get_current_user)) -> PendingOut:
    """The confirm of a held rule, from the card gate of the chat. The id is
    ``rule:<token>``, the id of the card."""
    org = _org_or_off(user)
    if not rule_id.startswith(RULE_ID_PREFIX):
        raise _refuse(404, "no_rule", "There is no such rule.")
    return await confirm(org, user, rule_id[len(RULE_ID_PREFIX):], payload.choice,
                         ORIGIN_CHAT)


__all__ = [
    "ABOUT_MAX",
    "BODY_MAX",
    "FORMER_MEMBER",
    "OPTION_LABELS",
    "PENDING_NAMESPACE",
    "PENDING_TTL_S",
    "RULES_MAX",
    "RULES_OFF",
    "RULE_ID_PREFIX",
    "SAVE",
    "SCOPE_ME",
    "SCOPE_ORG",
    "SKIP",
    "TOKEN_RE",
    "PendingIn",
    "PendingOut",
    "ProposeOut",
    "RuleIn",
    "RuleModel",
    "RulePatch",
    "RuleRow",
    "RuleToHold",
    "RulesOut",
    "add_rule",
    "change_rule",
    "change_rule_in",
    "clean_body",
    "confirm",
    "confirm_question",
    "confirm_rule",
    "create_rule",
    "field_rules_beside",
    "list_rules",
    "member_of",
    "option_list",
    "org_rule_texts",
    "pending_rule",
    "propose",
    "propose_rule",
    "remove_rule",
    "remove_rule_in",
    "rules_for",
    "rules_for_fields",
    "rules_off",
    "rules_reader",
    "scrub_member",
    "slug_of",
]
