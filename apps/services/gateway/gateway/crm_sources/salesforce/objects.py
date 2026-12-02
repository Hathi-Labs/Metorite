"""Which Salesforce objects and fields the mirror reads (``crm_connectors.md`` §4.2).

Each rule here is pure. It reads one entry of a describe answer and gives a
short code when the mirror must skip the entry, or ``None`` when the mirror
reads it. The adapter reports each code, so a skip is never silent.

These rules decide an object:

* :data:`SKIP_SUFFIXES`: the share, history, feed, change event and tag
  objects, the external objects (``__x``) and the big objects (``__b``).
* :data:`DENIED`: the closed deny list of the code. It holds the sign-in,
  session, audit, log and secret objects. No setting adds to it or takes
  from it.
* MIR-12a: a custom setting (``customSetting``, code ``custom_setting``), a
  custom metadata type (``__mdt``, code ``custom_metadata``) and the code
  objects of :data:`CODE_OBJECTS` (code ``code_object``). Each often holds a
  credential.
* :data:`NEEDS_FILTER`: the objects that Salesforce refuses to read without
  a filter on a parent or a user. A query for them costs a call and fails, so
  the adapter skips them before it asks.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping
from typing import Any

#: The one shape of an object name and a field name (§4.3). A name off this
#: shape never enters a query.
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")

#: The name endings that the mirror never reads (§4.2).
SKIP_SUFFIXES: tuple[str, ...] = (
    "Share", "History", "Feed", "ChangeEvent", "Tag", "__x", "__b")

#: The closed deny list (§4.2): sign-in, session, audit, log and secret
#: objects. ``ContentDistribution`` holds the public link of a file and its
#: password, so it is here too.
DENIED: frozenset[str] = frozenset({
    "ApexLog",
    "ApiEvent",
    "AuthConfig",
    "AuthConfigProviders",
    "AuthProvider",
    "AuthSession",
    "ConnectedApplication",
    "ContentDistribution",
    "ContentDistributionView",
    "Credential",
    "CredentialStuffingEventStore",
    "EventLogFile",
    "ExternalCredential",
    "ExternalCredentialParameter",
    "ExternalDataSource",
    "ExternalDataUserAuth",
    "ExtlClntAppOauthSettings",
    "IdentityProviderEventStore",
    "IdpEventLog",
    "LightningUriEvent",
    "ListViewEvent",
    "LoginAnomalyEventStore",
    "LoginAsEvent",
    "LoginEvent",
    "LoginGeo",
    "LoginHistory",
    "LoginIp",
    "LogoutEvent",
    "NamedCredential",
    "OauthCustomScope",
    "OauthToken",
    "PermissionSetEventStore",
    "ReportAnomalyEventStore",
    "ReportEvent",
    "SamlSsoConfig",
    "SessionHijackingEventStore",
    "SessionPermSetActivation",
    "SetupAuditTrail",
    "TransactionSecurityPolicy",
    "TwoFactorInfo",
    "TwoFactorMethodsInfo",
    "TwoFactorTempCode",
    "UriEvent",
    "UserLogin",
    "UserProvAccount",
    "UserProvAccountStaging",
    "UserProvisioningLog",
    "UserProvisioningRequest",
    "VerificationHistory",
})

#: The code objects (§4.2, MIR-12a). Apex and Lightning code often holds a
#: credential in its text, so the mirror never reads it. Code ``code_object``.
CODE_OBJECTS: frozenset[str] = frozenset({
    "ApexClass",
    "ApexComponent",
    "ApexPage",
    "ApexTrigger",
    "AuraDefinition",
    "LightningComponentResource",
})

#: The ending of a custom metadata type (§4.2, MIR-12a). Its rows often hold
#: a credential. Code ``custom_metadata``.
CUSTOM_METADATA_SUFFIX = "__mdt"

#: A field whose name says it holds a secret (§4.2, MIR-12a). The mirror
#: never selects it, and the status names it. The rule reads the parts of
#: the name (:func:`name_parts`): ``Api_Keys__c`` and ``ApiKeys__c`` give
#: ``api`` and ``key``, because a plural part loses its ``s``. A name rule
#: cannot be complete, so a reader of the copy never assumes that the copy
#: holds no secret (§7.4). Each list is pinned by the tables of
#: ``test_crm_source_salesforce.py`` (MS4).
#:
#: * :data:`SECRET_WORDS`: a part that HOLDS one of these words.
#: * :data:`SECRET_PARTS`: a part that IS one of these words.
#: * :data:`KEY_OWNERS` + ``key``: two parts in a row, or one part that holds
#:   both words (``apikey``). :data:`SECRET_PAIRS` adds two more pairs.
#: * ``secret``: a part that holds it, but not ``secretary``.
#: * ``token`` (review round 3): in an Indian real estate CRM a "token" is
#:   the booking deposit, so most token fields are data. The part ``token``
#:   drops only alone (``Token__c``), or beside a word of
#:   :data:`TOKEN_AUTH` (``Access_Token``, ``GitHub_Token``). A part that
#:   starts with such a word and then ``token`` drops too (``accesstoken``).
#:   Each other token field stays (``Booking_Token``, ``Tokenized``).
#: * ``pin`` and ``pass``: a part that IS the word, unless a part beside it
#:   is one of :data:`PIN_SAFE` (an Indian postal PIN) or :data:`PASS_SAFE`.
#: * ``salt``: a part that IS the word. ``refresh``: only with ``token``.
SECRET_WORDS: tuple[str, ...] = (
    "password", "passwd", "passcode", "passphrase", "passkey", "credential", "bearer",
    "sessionid", "authcode")
SECRET_PARTS: frozenset[str] = frozenset({"pwd", "pw", "otp", "jwt", "salt", "passkey"})
KEY_OWNERS: frozenset[str] = frozenset({
    "api", "private", "auth", "access", "client", "consumer", "signing", "encryption",
    "session", "shared", "ssh", "hmac"})
SECRET_PAIRS: frozenset[tuple[str, str]] = frozenset({
    *((owner, "key") for owner in KEY_OWNERS), ("session", "id"), ("auth", "code")})
TOKEN_AUTH: frozenset[str] = frozenset({
    "access", "refresh", "bearer", "auth", "api", "id", "session", "oauth", "personal",
    "security", "csrf", "jwt", "verification", "reset", "login", "secret", "private",
    "client", "github", "slack", "webhook", "service", "app", "device", "sso"})
PIN_SAFE: frozenset[str] = frozenset({
    "code", "postal", "zip", "area", "city", "shipping", "billing", "mailing", "other"})
PASS_SAFE: frozenset[str] = frozenset({
    "rate", "mark", "count", "percent", "percentage", "fail", "score", "number"})

#: The parts of a name: runs of capitals, a capital and lower case letters,
#: lower case letters, or digits. ``_`` separates too.
_NAME_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|[0-9]+")


def _singular(part: str) -> str:
    """*part* with no plural ``s``: ``keys`` gives ``key``. ``pass`` and a
    part of two letters stay."""
    if len(part) >= 3 and part.endswith("s") and not part.endswith("ss"):
        return part[:-1]
    return part


def name_parts(name: str) -> list[str]:
    """The lower case, singular parts of a field name (:data:`_NAME_PART`)."""
    return [_singular(part.lower()) for part in _NAME_PART.findall(name)]


def _beside(parts: list[str], at: int) -> set[str]:
    return {parts[i] for i in (at - 1, at + 1) if 0 <= i < len(parts)}


def _near(parts: list[str], at: int) -> set[str]:
    """The parts beside *at*, and the two parts on each side joined, so
    ``GitHub_Token`` gives ``github`` and ``O_Auth`` gives ``oauth``."""
    near = _beside(parts, at)
    if at >= 2:
        near.add(parts[at - 2] + parts[at - 1])
    if at + 2 < len(parts):
        near.add(parts[at + 1] + parts[at + 2])
    return near


def _secret_parts(parts: list[str]) -> bool:
    """True when *parts* name a secret (the rules above)."""
    for at, part in enumerate(parts):
        if part in SECRET_PARTS or any(word in part for word in SECRET_WORDS):
            return True
        if any(f"{a}{b}" in part for a, b in SECRET_PAIRS):
            return True
        if "secret" in part and "secretar" not in part:
            return True
        if part == "token" and (len(parts) == 1 or _near(parts, at) & TOKEN_AUTH):
            return True
        if any(part.startswith(f"{word}token") for word in TOKEN_AUTH):
            return True
        if part == "pin" and not _beside(parts, at) & PIN_SAFE:
            return True
        if part == "pass" and not _beside(parts, at) & PASS_SAFE:
            return True
    if "refresh" in parts and "token" in parts:
        return True
    return any(pair in SECRET_PAIRS for pair in itertools.pairwise(parts))


#: The objects that refuse a query with no filter (§4.2, "a required
#: filter"). The adapter skips them with the code ``needs_filter``.
NEEDS_FILTER: frozenset[str] = frozenset({
    "ActivityHistory",
    "AggregateResult",
    "AppTabMember",
    "AttachedContentDocument",
    "ColorDefinition",
    "CombinedAttachment",
    "ContentDocumentLink",
    "ContentFolderItem",
    "ContentFolderMember",
    "ContentHubItem",
    "DataStatistics",
    "DataType",
    "DatacloudAddress",
    "EmailStatus",
    "EntityDefinition",
    "EntityParticle",
    "FieldDefinition",
    "FlexQueueItem",
    "IconDefinition",
    "KnowledgeArticleVersion",
    "ListViewChartInstance",
    "LookedUpFromActivity",
    "Name",
    "NoteAndAttachment",
    "OpenActivity",
    "OutgoingEmail",
    "OutgoingEmailRelation",
    "OwnerChangeOptionInfo",
    "PicklistValueInfo",
    "PlatformAction",
    "ProcessInstanceHistory",
    "RelationshipDomain",
    "RelationshipInfo",
    "SearchLayout",
    "UserEntityAccess",
    "UserFieldAccess",
    "UserRecordAccess",
    "Vote",
})

#: A knowledge article version object (``Article__kav``) needs a filter on
#: its publish status.
_NEEDS_FILTER_SUFFIXES: tuple[str, ...] = ("__kav",)

#: The field types that the mirror never selects (§4.2). ``base64`` holds a
#: file body. ``address`` and ``location`` are compound, and their parts are
#: selected. ``encryptedstring`` holds a secret. ``complexvalue`` is a
#: metadata value that a data query cannot select.
SKIPPED_FIELD_TYPES: frozenset[str] = frozenset({
    "base64", "address", "location", "encryptedstring", "complexvalue"})

#: The two objects whose archived rows only ``queryAll`` returns (§4.3).
QUERY_ALL_OBJECTS: frozenset[str] = frozenset({"Task", "Event"})

#: The time fields that can key a read, in order (§4.3).
KEYSET_CANDIDATES: tuple[str, ...] = ("SystemModstamp", "LastModifiedDate", "CreatedDate")


def is_name(value: object) -> bool:
    """True for an object name or a field name of the shape of §4.3."""
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def name_skip(name: str) -> str | None:
    """The code that skips an object by its name alone, or ``None``.

    The adapter checks it before any call too, also with no discovery."""
    if name in DENIED:
        return "denied"
    if name in CODE_OBJECTS:
        return "code_object"
    if name.endswith(CUSTOM_METADATA_SUFFIX):
        return "custom_metadata"
    if name.endswith(SKIP_SUFFIXES):
        return "excluded_suffix"
    return None


def object_skip(entry: Mapping[str, Any]) -> str | None:
    """The code that skips one entry of ``GET /sobjects``, or ``None``.

    The order is fixed, so one entry gives one code. A name off the shape is
    ``bad_name`` and never reaches a describe. A ``customSetting`` that is
    not exactly the boolean ``false`` skips the object (fail closed). A
    missing key or ``0`` is unknown, so it skips too.
    """
    name = entry.get("name")
    if not isinstance(name, str) or not is_name(name):
        return "bad_name"
    if entry.get("queryable") is not True:
        return "not_queryable"
    if entry.get("retrieveable") is not True:
        return "not_retrieveable"
    if entry.get("deprecatedAndHidden") is True:
        return "deprecated"
    named = name_skip(name)
    if named is not None:
        return named
    if entry.get("customSetting") is not False:
        return "custom_setting"
    if name in NEEDS_FILTER or name.endswith(_NEEDS_FILTER_SUFFIXES):
        return "needs_filter"
    return None


def secret_field(field: Mapping[str, Any]) -> bool:
    """True when the name of this field of a describe answer says that it
    holds a secret (:func:`_secret_parts`). A name that is not text counts as
    a secret (fail closed)."""
    name = field.get("name")
    if not isinstance(name, str):
        return True
    # The suffix of a custom name (``__c``, ``__s``) is no part of its words.
    return _secret_parts(name_parts(re.sub(r"(?i)__(?:c|s|r|x|b|e|mdt|kav)$", "", name)))


def field_kept(field: Mapping[str, Any]) -> bool:
    """True when the mirror selects this field of a describe answer."""
    if not is_name(field.get("name")):
        return False
    if field.get("deprecatedAndHidden") is True:
        return False
    if secret_field(field):
        return False
    return str(field.get("type") or "") not in SKIPPED_FIELD_TYPES


def keyset_field(fields: Mapping[str, Mapping[str, Any]]) -> str | None:
    """The field that keys the read of an object, or ``None`` (§4.3).

    The first of :data:`KEYSET_CANDIDATES` that the describe says is
    ``filterable`` and ``sortable``. With none, ``Id`` alone, when ``Id`` is
    sortable. ``None`` means the object has no keyset, and the adapter skips
    it with the code ``no_keyset``.
    """
    for name in (*KEYSET_CANDIDATES, "Id"):
        field = fields.get(name)
        if field is None or field.get("sortable") is not True:
            continue
        if name == "Id" or field.get("filterable") is True:
            return name
    return None


__all__ = [
    "CODE_OBJECTS",
    "CUSTOM_METADATA_SUFFIX",
    "DENIED",
    "KEYSET_CANDIDATES",
    "KEY_OWNERS",
    "NAME",
    "NEEDS_FILTER",
    "PASS_SAFE",
    "PIN_SAFE",
    "QUERY_ALL_OBJECTS",
    "SECRET_PAIRS",
    "SECRET_PARTS",
    "SECRET_WORDS",
    "SKIPPED_FIELD_TYPES",
    "SKIP_SUFFIXES",
    "TOKEN_AUTH",
    "field_kept",
    "is_name",
    "keyset_field",
    "name_parts",
    "name_skip",
    "object_skip",
    "secret_field",
]
