"""Which Salesforce objects and fields the mirror reads (``crm_connectors.md`` §4.2).

Each rule here is pure. It reads one entry of a describe answer and gives a
short code when the mirror must skip the entry, or ``None`` when the mirror
reads it. The adapter reports each code, so a skip is never silent.

Three lists decide an object:

* :data:`SKIP_SUFFIXES`: the share, history, feed, change event and tag
  objects, the external objects (``__x``) and the big objects (``__b``).
* :data:`DENIED`: the closed deny list of the code. It holds the sign-in,
  session, audit, log and secret objects. No setting adds to it or takes
  from it.
* :data:`NEEDS_FILTER`: the objects that Salesforce refuses to read without
  a filter on a parent or a user. A query for them costs a call and fails, so
  the adapter skips them before it asks.
"""

from __future__ import annotations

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


def object_skip(entry: Mapping[str, Any]) -> str | None:
    """The code that skips one entry of ``GET /sobjects``, or ``None``.

    The order is fixed, so one entry gives one code. A name off the shape is
    ``bad_name`` and never reaches a describe.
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
    if name in DENIED:
        return "denied"
    if name.endswith(SKIP_SUFFIXES):
        return "excluded_suffix"
    if name in NEEDS_FILTER or name.endswith(_NEEDS_FILTER_SUFFIXES):
        return "needs_filter"
    return None


def field_kept(field: Mapping[str, Any]) -> bool:
    """True when the mirror selects this field of a describe answer."""
    if not is_name(field.get("name")):
        return False
    if field.get("deprecatedAndHidden") is True:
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
    "DENIED",
    "KEYSET_CANDIDATES",
    "NAME",
    "NEEDS_FILTER",
    "QUERY_ALL_OBJECTS",
    "SKIPPED_FIELD_TYPES",
    "SKIP_SUFFIXES",
    "field_kept",
    "is_name",
    "keyset_field",
    "object_skip",
]
