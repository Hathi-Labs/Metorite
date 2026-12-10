"""The grammar of an API template, and its validator (API-1).

Spec: ``project-docs/specs/api_connections.md`` §2.1 (the template), §2.7
(secrets and egress) and §5 (the fences). Decision D228.

A template is a reviewed file in the repository, one for each API. It names
the identity, the hosts, the sign-in, the context keys, a closed list of
operations and the limits. The chat never sends a path, a host or a method.
It sends an op name and arguments, and :func:`build` checks them against the
row.

**One builder.** An op holds ONE :class:`Route` of the app door's grammar,
with ``api`` set. :func:`build` calls ``build_route_call`` of
``acb_common.app_manifests.base``, the builder that the door's ``build_call``
calls too. There is no second builder.

**The projection, the summary and the choices (API-10c-P).** A list op can
name a :class:`Projection`: the gateway keeps only those fields of each row,
before the size check. It can name a :class:`Summary`: the gateway walks the
pages itself and gives sums, never rows. A query key can take a closed list
of words (``choices``): the builder puts in the reviewed value of each word,
so a value with a dot, such as ``Status.OverDue``, never comes from a caller.
Each one is opt-in, and an op with none of them works as before.

**The mail class (DATA-2b, ``datasets.md`` §4.4 point 2).** An op with the
mark ``mail``, and each template of a mail provider (:func:`mail_source`),
never fills a dataset. The fetch refuses it before any request.

**Pure.** This module does no I/O and reads no setting, no environment and no
credential. :func:`validate` is a pure function. It raises
:class:`TemplateError`, and the error names the rule that failed.

**The rules of the validator.** These are the names that
:attr:`TemplateError.rule` takes:

* ``id``: the template id does not match :data:`TEMPLATE_ID_PATTERN`.
* ``text``: a label, a summary or a title is empty or too long.
* ``secret_in_field``: a stored text field holds a URL, a host, a header or
  a value that looks like a secret.
* ``http_host``: a host is not a bare ``https://`` origin on port 443, or a
  template names both ``hosts`` and ``host_suffix``, or neither.
* ``foreign_host``: a host is not on the host list of the client that the
  template names, or the client is not one that Metorite holds, or a host
  suffix is not one of :data:`HOST_SUFFIXES` (API-11).
* ``sign_in``: the sign-in is not of the closed list, or its fields do not fit
  its kind.
* ``context``: a context key is not a key, or it is named twice.
* ``no_class``: an op has no class, or a class that is not A, B or C.
* ``method``: an op has a method that is not of the closed list, or a read
  that is not a GET.
* ``op_name``: an op name does not match the op pattern.
* ``duplicate_op``: two ops have one name.
* ``free_path``: the path is not a list of plain segments, whole
  placeholders and API versions (``v62.0``), or a placeholder has no shape.
  A dot stays refused in each other segment (API-11).
* ``open_path_shape``: a path shape can match ``/``, ``?``, ``#``, ``%``,
  ``..``, an empty value, or a character outside the closed shape grammar.
* ``query_no_shape``: a query key has no shape, or a key is named twice.
* ``query_open_shape``: a query shape does not fit the closed shape grammar,
  or it can match ``&``, ``=``, ``#``, a line end, a NUL or a look-alike.
* ``private_host``: a template with no client names a host with a private
  last label (:data:`PRIVATE_SUFFIXES`) or an ``xn--`` label.
* ``context_arg``: an op names a context key or the sign-in key as an
  argument. The gateway sets those keys itself.
* ``write_no_confirm``: a class B or C op does not carry ``always_confirm``.
* ``over_cap``: an answer cap, a page size, a page count or a limit is not in
  its range.
* ``page``: the paging of an op does not name query keys of the op, or the
  shape of the size key allows a number above the page size. The same for a
  bound of an op (``bounds``, API-11).
* ``total``: a total mark is on an op that is not a paged class A read.
* ``shape_read``: a shape read is not a class A read with no required
  argument.
* ``projection``: a projection is not on a class A read, names a bad key, or
  a field twice, keeps a secret field, has a raw cap out of its range, or
  does not hold the fields of the total mark (API-10c-P). DATA-3a adds three
  refusals of ``Projection.types``: an entry that is not a pair of names, a
  type of a field that the projection does not keep or that comes twice,
  and a type that is not of :data:`COLUMN_TYPES`.
* ``summary``: a summary is not on a paged read with a projection, or names
  a field that the projection does not keep, or a bound out of its range
  (API-10c-P).
* ``query_choice``: a choice key is not a query key, a word does not fit the
  shape of its key, or a value is not :data:`CHOICE_VALUE` (API-10c-P).
* ``route``: the door's ``Route`` refuses the row.

**The org rules (API-8a, §2.14).** :func:`validate_org` runs
:func:`validate`, then the rules of a template of one org. It uses these
rule names too:

* ``sign_in``: the kind is not ``none`` or ``key_header``, or the header is
  not of :data:`ORG_KEY_HEADERS`, or the scheme is not of
  :data:`ORG_KEY_SCHEMES`.
* ``foreign_host``: the template names a client.
* ``http_host``: the template does not name exactly one host, or it names a
  host suffix.
* ``context``: the template names a context key.
* ``method``: an op is not a GET of class A.
* ``preset``: a shape is not a preset of :data:`SHAPE_PRESETS` for its
  place, or the bounds are not the bounds of the ``page_size`` keys.
* ``org_op``: an op has paging, a total, a shape read, ``always_confirm``,
  secret fields, a projection, a summary or a choice. S3 has none of these.
* ``over_cap``: the template has more than :data:`MAX_ORG_OPS` ops, or an op
  has more than :data:`MAX_ORG_QUERY_KEYS` query keys.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from acb_common.app_manifests.base import (
    ARG_KEY_PATTERN,
    METHODS,
    OP_PATTERN,
    PATH_PROBES,
    QUERY_PROBES,
    BadCall,
    Call,
    Route,
    build_route_call,
    path_params,
    shape_is_closed,
)
from acb_common.brand import branded

#: The shape of a template id. The connection row's ``provider`` is
#: ``api:<id>`` (§2.2).
TEMPLATE_ID_PATTERN = r"[a-z][a-z0-9_]{0,31}"

#: The classes of an API op. A reads. B and C write (§2.1).
OP_CLASSES: tuple[str, ...] = ("A", "B", "C")

#: The closed list of sign-in kinds (§2.1): OAuth with a code grant, an API
#: key in a header, an API key in the query, basic, OAuth client credentials
#: with the customer's own app (API-11, §2.13), or ``none`` for a public API
#: (API-8a, §2.14). A template of kind ``none`` names no header, no scheme,
#: no client, no query key and no token path.
SIGN_INS: tuple[str, ...] = (
    "oauth_code", "key_header", "key_query", "basic", "client_credentials", "none")

# ── The org rules (API-8a, §2.14) ───────────────────────────────────────────

#: The sign-ins of a template of one org. ``basic`` and ``key_query`` wait
#: for a later slice, and an org template never names a client.
ORG_SIGN_INS: tuple[str, ...] = ("none", "key_header")

#: The closed list of headers of an org ``key_header`` template. The grammar
#: ``_HEADER`` alone lets in ``Host``, ``Transfer-Encoding`` and
#: ``Content-Length``, so the org rules take only these names.
ORG_KEY_HEADERS: tuple[str, ...] = ("Authorization", "X-API-Key", "Api-Key")

#: The closed list of schemes of an org ``key_header`` template. The empty
#: scheme sends the key alone.
ORG_KEY_SCHEMES: tuple[str, ...] = ("", "Bearer", "Token")

#: The shape presets of an org template, by name. A draft and a stored body
#: name a preset, never a pattern, and the code holds each pattern. The
#: hyphen is ``\-``, because the closed grammar refuses a bare hyphen in a
#: class. ``page_size`` is ``salesforce._COUNT``: it takes 0 to 49 by its
#: shape, and its bound (:data:`PAGE_SIZE_MOST`) refuses 0 at the builder.
SHAPE_PRESETS: Mapping[str, str] = MappingProxyType({
    "id": r"[A-Za-z0-9_\-]{1,64}",
    "number": r"[0-9]{1,9}",
    "page_size": r"[1-4]{0,1}[0-9]{1}",
    "word": r"[a-z_]{1,32}",
    "search_word": r"[A-Za-z0-9_\-]{2,64}",
    "date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
})

#: The presets that a path key may name. Each preset may be a query key.
PATH_PRESETS: frozenset[str] = frozenset({"id", "number"})

#: The largest value of a ``page_size`` key. The org rules need the bound
#: ``(key, PAGE_SIZE_MOST)`` on each ``page_size`` key, so the builder
#: refuses 0.
PAGE_SIZE_MOST = 49

#: The most ops of an org template, and the most query keys of one op.
MAX_ORG_OPS = 50
MAX_ORG_QUERY_KEYS = 10

#: The host suffixes that the code allows (API-11, §2.13). A template that
#: names ``host_suffix`` takes one of these, and a template cannot add one.
#: Each host under it is a DNS name of Salesforce, so the secret of a customer
#: reaches only Salesforce servers.
HOST_SUFFIXES: tuple[str, ...] = (".my.salesforce.com",)

#: The partition labels that may stand between a My Domain label and the
#: suffix, such as ``acme-dev-ed.develop.my.salesforce.com`` (§2.13).
HOST_PARTITIONS: tuple[str, ...] = (
    "develop", "sandbox", "scratch", "trailblaze", "demo", "patch")

#: The largest answer of an op, in raw bytes (owner, task 5428: 1 MiB). It is
#: the cap that a page or an answer must fit, and the default of each op.
#: The guard reads 64 KiB by default (``outbound_guard.MAX_ANSWER_BYTES``), so
#: ``api_egress.fetch`` passes the op's cap to the guard as ``max_bytes``. A
#: chat answer of this size reaches the model as a preview and a handle of
#: ``TOOL_RESULT_SPILL`` (``tool_result_spill.MAX_STORED_CHARS`` holds it
#: whole). ``test_api_projection.py`` checks that the caps agree. This module
#: does not import the guard, because the guard holds the network code.
MAX_ANSWER_CAP = 1024 * 1024

# ── The bounds of a walk (API-10c-P, owner limits of task 5428) ───────────
#
# The gateway total and the summary walk read the pages themselves. A walk is
# ONE call of the member's limiter, and each later page is one call of the
# daily budget of the connection, inside the share of a walk (§2.16). No
# bound counts pages. These bounds stop a walk, and each one says
# ``partial``: the rows, the raw bytes, the seconds and the budget share.

#: The most rows of one walk (owner: 100,000).
WALK_MAX_ROWS = 100_000

#: The most raw bytes of one walk, over all its pages. It is sized for
#: :data:`WALK_MAX_ROWS` raw rows of 5 KiB each, the size of a large Zoho
#: invoice row with custom fields. The walk holds one raw page at a time, so
#: this bounds the network and the time, not the memory.
WALK_MAX_BYTES = WALK_MAX_ROWS * 5 * 1024

#: The time of a walk, in seconds (owner: 5 minutes). The walk starts no page
#: whose guard deadline could end past it.
WALK_SECONDS = 300

#: The largest page size of an op. The spec names no number. API-1 takes 200,
#: the largest page that a list read needs for the rung 1 demo.
MAX_PAGE_SIZE = 200

# ── The projection, the summary and the choices (API-10c-P) ─────────────────

#: The most fields that a projection keeps.
MAX_PROJECTION_FIELDS = 40

#: The closed list of the column types that :attr:`Projection.types` may give
#: a kept field (DATA-3a, ``datasets.md`` §6.1). It equals the keys of
#: ``gateway.datasets.query.GRAMMAR_TYPES``. This module is pure and imports
#: no dataset module, so it holds its own copy, and
#: ``test_api_projection.py`` checks that the two lists agree.
COLUMN_TYPES: tuple[str, ...] = (
    "text", "email", "select", "number", "money", "date", "datetime", "checkbox", "boolean",
)

#: The largest raw answer that a projected op reads, before the projection.
#: It is below ``outbound_guard.MAX_ANSWER_CEILING`` (8 MiB).
#: ``test_api_projection.py`` checks that the two agree. Only an op with a
#: projection reads past :data:`MAX_ANSWER_CAP`, because only such an op
#: brings the answer back under its cap before the size check.
MAX_RAW_CAP = 4 * 1024 * 1024

#: The longest time of one walk, in seconds. A walk stops before the next
#: page when its time is gone, and says ``partial``.
MAX_WALK_SECONDS = WALK_SECONDS

#: The most groups of the top list of a summary.
MAX_TOP = 20

#: The most words of one choice key.
MAX_CHOICES = 32

#: The shape of the value that a choice word stands for. One or two words of
#: ASCII letters, digits and ``_``, with one dot between them, such as
#: ``Status.OverDue``. The chat never sends this value: it sends the word,
#: and the gateway puts in the value of the reviewed template.
CHOICE_VALUE = r"[A-Za-z][A-Za-z0-9_]{0,31}(?:\.[A-Za-z][A-Za-z0-9_]{0,31})?"

#: The longest label, summary and title.
MAX_TEXT = 200

#: The clients that Metorite holds, and the origins of each one's hosts. A
#: template that names a client gets its hosts from this map, and never copies
#: a host. The gateway fills it at import from each client's own host list.
ClientHosts = Mapping[str, frozenset[str]]

_TEMPLATE_ID = re.compile(TEMPLATE_ID_PATTERN)
_OP = re.compile(OP_PATTERN)
_KEY = re.compile(ARG_KEY_PATTERN)
_REGION = re.compile(r"[a-z]{2,8}")
_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,31}")
_HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,63}")
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_CHOICE_VALUE = re.compile(CHOICE_VALUE, re.ASCII)
_GROUP_WORD = re.compile(r"[a-z][a-z_]{0,23}")

#: A path is plain segments, whole placeholders and API versions, such as
#: ``v62.0`` (API-11), and nothing else. A dot is refused everywhere else.
_SEGMENT = re.compile(
    r"[A-Za-z0-9_-]{1,64}|\{[a-z_][a-z0-9_]{0,63}\}|v[0-9]{1,3}\.[0-9]")

#: The one rule of a customer host (§2.13): a My Domain label, at most one
#: partition label of :data:`HOST_PARTITIONS`, then the suffix. Lower case
#: ASCII only. :func:`suffix_host` also refuses a label that starts ``xn--``.
_MY_DOMAIN_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"

#: The rate limit of an API is at most this many calls a minute. No public API
#: that a T1 template names allows more for one org. A larger number is a
#: typing error.
MAX_PER_MINUTE = 6000

#: The daily cap of an API is at most this many calls. A larger number is a
#: typing error, and half of it is the daily budget (\u00a72.3).
MAX_PER_DAY = 1_000_000

#: The scheme and header names that hold a credential word but are fixed
#: names, not values. :func:`_check_sign_in` does not search these for a
#: secret. Each other name passes the secret search.
KNOWN_SCHEMES: frozenset[str] = frozenset({"Zoho-oauthtoken", "Bearer"})
KNOWN_HEADERS: frozenset[str] = frozenset({"Authorization", "X-API-Key", "Api-Key"})

#: A host with one of these last labels is a private or local name. A
#: template with no client may not name one (\u00a72.7).
PRIVATE_SUFFIXES: frozenset[str] = frozenset(
    {"local", "internal", "localhost", "lan", "home", "corp"})

#: Signs of a URL, a host, a header or a secret in a stored text field.
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://|\bwww\.", re.IGNORECASE)
_HOSTNAME = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b", re.IGNORECASE)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_HEADER_WORDS = re.compile(
    r"\b(?:authorization|bearer|oauthtoken|api[_-]?key|x-api-key|cookie|"
    r"password|access_token|refresh_token|client_secret)\b|^[A-Za-z][A-Za-z0-9-]*:\s",
    re.IGNORECASE,
)
_SECRET = re.compile(r"[A-Za-z0-9_\-]{32,}|\d{3,5}\.[0-9a-f]{16,}", re.IGNORECASE)


class TemplateError(ValueError):
    """A template that the validator refuses. ``rule`` names the rule."""

    def __init__(self, rule: str, where: str, why: str) -> None:
        super().__init__(f"{where}: {rule}: {why}")
        self.rule = rule
        self.where = where


@dataclass(frozen=True)
class SignIn:
    """How a call signs in (§2.1). ``kind`` is one of :data:`SIGN_INS`."""

    kind: str
    #: The header that carries the credential, such as ``Authorization``.
    header: str = ""
    #: The scheme before the token, such as ``Zoho-oauthtoken``.
    scheme: str = ""
    #: The query key of the key, for ``key_query`` only.
    query_key: str = ""
    #: A client that Metorite holds, such as ``zoho``. Its hosts are the
    #: template's hosts.
    client: str = ""
    #: The token path of ``client_credentials`` on the checked host, such as
    #: ``/services/oauth2/token`` (API-11). Empty for each other kind.
    token_path: str = ""


@dataclass(frozen=True)
class Paging:
    """How a list op pages: the query keys of the page and of its size."""

    page_key: str
    size_key: str
    size: int


@dataclass(frozen=True)
class Total:
    """The mark of a number field that the gateway total adds (§2.3)."""

    #: The key of the answer that holds the list.
    items: str
    #: The number field of each item.
    field: str
    #: The most rows that the total reads. At most :data:`WALK_MAX_ROWS`.
    max_rows: int = WALK_MAX_ROWS
    #: The currency field of each item, or empty. With one, the gateway total
    #: gives one sum for each currency (API-10c-P), and no one total when the
    #: list holds more than one.
    currency: str = ""


@dataclass(frozen=True)
class Projection:
    """The fields of each row of a list op that the gateway keeps (API-10c-P).

    The gateway drops every other field of each row of ``items`` BEFORE the
    size check, so a page of large rows fits the answer cap. An op with no
    projection keeps each field, as before (fail closed). An op opts in with
    one line, such as ``projection=Projection(items="invoices",
    fields=(...), raw_cap=2 * 1024 * 1024)``.

    ``types`` gives a column type to a kept field, for the columns of a
    dataset (DATA-3a, ``datasets.md`` §6.1). It is optional. A field with no
    type falls back to the summary rule of ``datasets.fetch.columns_of``,
    then to ``text``. A type changes no request and no answer of the API, so
    it is not part of ``connect.ops_hash``.
    """

    #: The key of the answer that holds the list of rows.
    items: str
    #: The fields of each row that the gateway keeps, in the order of the
    #: columns of the answer.
    fields: tuple[str, ...]
    #: The largest raw answer that the gateway reads for this op, from
    #: :data:`MAX_ANSWER_CAP` to :data:`MAX_RAW_CAP`. The answer after the
    #: projection must still fit the op's ``answer_cap``.
    raw_cap: int = MAX_ANSWER_CAP
    #: The top-level keys of the answer that the gateway keeps beside the
    #: list, such as ``page_context``. Each other key of the answer goes, so
    #: a key that a later version of the API adds never reaches the chat.
    keep: tuple[str, ...] = ()
    #: The column type of a kept field, as pairs ``(field, type)``, such as
    #: ``(("date", "date"), ("total", "money"))``. Each field is a kept field,
    #: named once, and each type is of :data:`COLUMN_TYPES`. Pairs, as in
    #: ``choices``, keep the frozen row hashable.
    types: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class GroupBy:
    """One grouping of a summary: the word that the caller sends, the field
    that groups the rows, and the field that names a group."""

    word: str
    key: str
    label: str


@dataclass(frozen=True)
class Summary:
    """The summary walk of a projected list op (API-10c-P).

    The gateway reads each page itself, adds one number field of
    :attr:`fields` for each group of :attr:`by`, and puts each row in an age
    bucket from the date field :attr:`age_from`. The model gets the sums,
    never the rows. Each name is a field that the projection keeps.
    """

    #: The number fields that a caller may add up, such as ``balance``.
    fields: tuple[str, ...]
    #: The groupings that a caller may ask for.
    by: tuple[GroupBy, ...]
    #: The date field of the age buckets, or empty for no buckets.
    age_from: str = ""
    #: The currency field of each row, or empty. With one, the walk gives one
    #: sum for each currency, and the file one total line for each.
    currency: str = ""
    #: The most rows of one walk. At most :data:`WALK_MAX_ROWS`.
    max_rows: int = WALK_MAX_ROWS
    #: The longest walk, in seconds. At most :data:`MAX_WALK_SECONDS`.
    max_seconds: int = WALK_SECONDS
    #: The most groups of the top list. At most :data:`MAX_TOP`.
    top: int = 10


@dataclass(frozen=True)
class Limits:
    """The rate limit of the API, and its daily cap where it has one."""

    per_minute: int
    per_day: int | None = None


@dataclass(frozen=True)
class Operation:
    """One op of a template: one row of the closed list (§2.1)."""

    name: str
    method: str
    path: str
    cls: str
    title: str
    #: A shape for each path placeholder. Each placeholder needs one.
    path_shapes: tuple[tuple[str, str], ...] = ()
    #: Each query key of the op, with its shape. The list is closed.
    query: tuple[tuple[str, str], ...] = ()
    paging: Paging | None = None
    #: The largest answer, in bytes, that the gateway passes on.
    answer_cap: int = MAX_ANSWER_CAP
    total: Total | None = None
    #: A class A read with no required argument, for the profile of a
    #: connection (``semantic_model.md`` SEM rule 8).
    shape_read: bool = False
    #: Each write asks a card, also in a member's own run (§2.6).
    always_confirm: bool = False
    #: The answer fields that the gateway removes (§2.3, step 8).
    secret_fields: tuple[str, ...] = ()
    #: A query key that takes a count, with its largest value (API-11). The
    #: builder refuses a count outside 1 to that value, as it refuses a page
    #: size of 0. The shape of the key must not allow a larger number.
    bounds: tuple[tuple[str, int], ...] = ()
    #: The fields of each row that the gateway keeps (API-10c-P). ``None``
    #: keeps each field.
    projection: Projection | None = None
    #: The summary walk of the op (API-10c-P), or ``None``.
    summary: Summary | None = None
    #: A query key whose value is one word of a closed list (API-10c-P). The
    #: caller sends the word, and the builder puts in the value of the
    #: template, such as ``Status.OverDue``. Each word fits the shape of its
    #: key, so the closed grammar still holds each value that a caller sends.
    choices: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = ()
    #: True when the answer of the op holds mail (DATA-2b, ``datasets.md``
    #: §4.4 point 2). Such an op never fills a dataset. The mark only
    #: refuses, so it is not part of ``connect.ops_hash``.
    mail: bool = False

    @functools.cached_property
    def route(self) -> Route:
        """The row in the door's grammar. :func:`build` gives it to the one
        builder."""
        return Route(
            self.method, self.path, tool="", cls=self.cls, op=self.name,
            title=self.title, path_shapes=self.path_shapes, query_shapes=self.query,
            api=True,
        )


@dataclass(frozen=True)
class Template:
    """One reviewed API template (§2.1)."""

    id: str
    label: str
    #: One line that says what the API holds.
    summary: str
    #: Each region, with the https origin of the API there. Empty for a
    #: template with a ``host_suffix``.
    hosts: tuple[tuple[str, str], ...]
    sign_in: SignIn
    #: The keys that the connect step finds, and the gateway sets on each call.
    context: tuple[str, ...]
    operations: tuple[Operation, ...]
    limits: Limits
    version: int = 1
    #: The suffix of a host for each customer, one of :data:`HOST_SUFFIXES`,
    #: or empty (API-11, §2.13). A template names ``hosts`` or this, never
    #: both. The admin gives the host, and :func:`suffix_host` checks it.
    host_suffix: str = ""

    @property
    def provider(self) -> str:
        """The ``provider`` of the connection row (§2.2)."""
        return f"api:{self.id}"

    def op(self, name: str) -> Operation | None:
        """The op *name*, or ``None``."""
        return next((o for o in self.operations if o.name == name), None)

    def reserved_keys(self) -> frozenset[str]:
        """The keys that the gateway sets, and an argument may never name."""
        keys = set(self.context)
        if self.sign_in.query_key:
            keys.add(self.sign_in.query_key)
        return frozenset(keys)


# ── The mail class (DATA-2b, ``datasets.md`` §4.4 point 2) ──────────────────

#: The hosts of a mail provider. A template whose host is one of them is a
#: mail-provider connection, and it never fills a dataset. Microsoft Graph
#: also serves files and calendars, but a Graph connection can read Outlook
#: mail, so the whole host counts as mail (fail closed).
MAIL_PROVIDER_HOSTS: frozenset[str] = frozenset({
    "gmail.googleapis.com", "mail.google.com", "graph.microsoft.com",
    "outlook.office.com", "outlook.office365.com", "outlook.live.com",
    "api.fastmail.com", "api.nylas.com",
})

#: A DNS label or a word of a template id that names a mail provider or a mail
#: protocol, such as ``imap.example.com``, ``mail.zoho.com`` or the template
#: id ``gmail_inbox``.
MAIL_WORDS: frozenset[str] = frozenset({
    "mail", "email", "gmail", "outlook", "imap", "pop", "pop3", "smtp", "jmap",
    "webmail", "exchange", "inbox", "mailbox",
})

_MAIL_SPLIT = re.compile(r"[^a-z0-9]+")


def _host_of(origin: str) -> str:
    """The host of an origin such as ``https://mail.zoho.com``, in lower case."""
    text = str(origin or "").strip().lower()
    text = text.split("://", 1)[-1]
    return text.split("/", 1)[0].split(":", 1)[0].rstrip(".")


def mail_host(origin: str) -> bool:
    """True when the host of *origin* belongs to a mail provider: a host of
    :data:`MAIL_PROVIDER_HOSTS`, or a DNS label of :data:`MAIL_WORDS`."""
    host = _host_of(origin)
    if not host:
        return False
    return host in MAIL_PROVIDER_HOSTS or any(
        label in MAIL_WORDS for label in host.split("."))


def mail_source(template: Template, op: Operation | None = None) -> bool:
    """True when *template*, or its op *op*, is of the mail class (§4.4).

    The class holds each op with the mark ``mail``, and each template of a
    mail provider: a host of the provider, or a word of :data:`MAIL_WORDS` in
    its id. A source of this class never fills a dataset. It reads the
    reviewed template only, never a value of the caller."""
    if op is not None and op.mail:
        return True
    words = set(_MAIL_SPLIT.split(template.id.lower()))
    if words & MAIL_WORDS:
        return True
    return any(mail_host(origin) for _region, origin in template.hosts) or (
        bool(template.host_suffix) and mail_host(template.host_suffix.lstrip(".")))


# ── The validator ───────────────────────────────────────────────────────────


def _check_text(where: str, value: str, *, required: bool = True) -> None:
    if not isinstance(value, str) or (required and not value.strip()) or len(value) > MAX_TEXT:
        raise TemplateError("text", where, "empty or too long")
    _check_plain(where, value)


def _check_plain(where: str, value: str) -> None:
    """Refuse a URL, a host, a header or a secret in a stored field (§2.7)."""
    for pattern, what in ((_URL, "a URL"), (_IP, "an address"), (_HOSTNAME, "a host"),
                          (_HEADER_WORDS, "a header"), (_SECRET, "a secret")):
        if pattern.search(value):
            raise TemplateError("secret_in_field", where, f"the field holds {what}")


def _check_origin(where: str, origin: str) -> None:
    """A bare https origin on port 443, with a public host name."""
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        raise TemplateError("http_host", where, "not a URL") from None
    if parts.scheme != "https":
        raise TemplateError("http_host", where, "a host must be https")
    host = parts.hostname or ""
    labels = host.split(".")
    if (
        origin != f"https://{host}"
        or port is not None
        or len(labels) < 2
        or not all(_HOST_LABEL.fullmatch(label) for label in labels)
        or labels[-1].isdigit()
        or host == "localhost"
    ):
        raise TemplateError("http_host", where, "a host is a bare https origin on 443")


def path_shape_is_closed(pattern: str) -> bool:
    """True when *pattern* keeps a path value in its place.

    The pattern must fit the closed shape grammar of ``base``, and it must
    match none of :data:`PATH_PROBES`. So it cannot match ``/``, ``?``,
    ``#``, ``%``, ``..``, a NUL or a look-alike of these.
    """
    return shape_is_closed(pattern, PATH_PROBES)


def query_shape_is_closed(pattern: str) -> bool:
    """True when *pattern* keeps a query value to one value of one key.

    The pattern must fit the closed shape grammar of ``base``, and it must
    match none of :data:`QUERY_PROBES`. So it cannot match ``&``, ``=``,
    ``#``, a line end, a NUL or a look-alike of these.
    """
    return shape_is_closed(pattern, QUERY_PROBES)


def _check_sign_in(where: str, sign_in: SignIn, client_hosts: ClientHosts) -> None:
    kind = sign_in.kind
    if kind not in SIGN_INS:
        raise TemplateError("sign_in", where, f"the kind is not one of {SIGN_INS}")
    if sign_in.scheme and sign_in.scheme not in KNOWN_SCHEMES:
        _check_plain(f"{where}.scheme", sign_in.scheme)
    if sign_in.header and sign_in.header not in KNOWN_HEADERS:
        _check_plain(f"{where}.header", sign_in.header)
    if sign_in.scheme and not _SCHEME.fullmatch(sign_in.scheme):
        raise TemplateError("secret_in_field", where, "the scheme is a name, not a value")
    if sign_in.header and not _HEADER.fullmatch(sign_in.header):
        raise TemplateError("secret_in_field", where, "the header is a name, not a value")
    if kind in ("oauth_code", "key_header") and not sign_in.header:
        raise TemplateError("sign_in", where, f"{kind} names its header")
    if kind == "key_query":
        if not _KEY.fullmatch(sign_in.query_key):
            raise TemplateError("sign_in", where, "key_query names its query key")
    elif sign_in.query_key:
        raise TemplateError("sign_in", where, "only key_query names a query key")
    if kind == "basic" and (sign_in.header or sign_in.scheme):
        raise TemplateError("sign_in", where, "basic names no header and no scheme")
    if kind == "none" and (sign_in.header or sign_in.scheme):
        raise TemplateError("sign_in", where, "none names no header and no scheme")
    if sign_in.client:
        if sign_in.client not in client_hosts:
            raise TemplateError("foreign_host", where, branded("the client is not one that Metorite holds"))
        if kind != "oauth_code":
            raise TemplateError("sign_in", where, "a client signs in with oauth_code")
    _check_token_path(where, sign_in)


def _check_token_path(where: str, sign_in: SignIn) -> None:
    """``client_credentials`` names its header and a plain token path, and no
    other kind names a token path (API-11)."""
    if sign_in.kind == "client_credentials":
        if not sign_in.header or not sign_in.token_path:
            raise TemplateError("sign_in", where, "client_credentials names its header and token path")
        if not _plain_path(sign_in.token_path):
            raise TemplateError("sign_in", where, "the token path is plain segments")
    elif sign_in.token_path:
        raise TemplateError("sign_in", where, "only client_credentials names a token path")


def _plain_path(path: object) -> bool:
    """True for a path of plain segments and versions, with no placeholder."""
    return (isinstance(path, str) and path.startswith("/") and not path.endswith("/")
            and all(_SEGMENT.fullmatch(s) and not s.startswith("{") for s in path[1:].split("/")))


def suffix_host(host: object, suffix: str) -> str | None:
    """*host* when it is a customer host under *suffix*, else ``None``.

    The rule of §2.13: *suffix* must be one of :data:`HOST_SUFFIXES`. *host*
    is a bare host in lower case ASCII: a My Domain label, at most one
    partition label of :data:`HOST_PARTITIONS`, then the suffix. ONE
    ``fullmatch`` decides, so an upper case letter, a trailing dot, a port, a
    path, userinfo, a backslash, an encoded or look-alike dot, a space and an
    IP never match. A label that starts ``xn--`` is refused. This function
    never parses the text as a URL.
    """
    if suffix not in HOST_SUFFIXES or not isinstance(host, str) or not host.isascii():
        return None
    partitions = "|".join(re.escape(p) for p in HOST_PARTITIONS)
    pattern = rf"({_MY_DOMAIN_LABEL})(?:\.(?:{partitions}))?{re.escape(suffix)}"
    found = re.fullmatch(pattern, host, re.ASCII)
    if found is None or found.group(1).startswith("xn--"):
        return None
    return host


def _check_hosts(template: Template, client_hosts: ClientHosts) -> None:
    where = f"{template.id}.hosts"
    if template.host_suffix:
        if template.hosts:
            raise TemplateError("http_host", where, "a template names hosts or a host suffix, not both")
        if template.host_suffix not in HOST_SUFFIXES:
            raise TemplateError("foreign_host", where, "the host suffix is not one that the code allows")
        if template.sign_in.client:
            raise TemplateError("foreign_host", where, "a client token goes only to the client's own hosts")
        return
    if template.sign_in.kind == "client_credentials":
        raise TemplateError("sign_in", where, "client_credentials signs in at a host suffix")
    if not template.hosts:
        raise TemplateError("http_host", where, "a template names at least one host")
    regions = [r for r, _ in template.hosts]
    if len(regions) != len(set(regions)):
        raise TemplateError("http_host", where, "a region is named twice")
    allowed = client_hosts.get(template.sign_in.client) if template.sign_in.client else None
    for region, origin in template.hosts:
        if not isinstance(region, str) or not _REGION.fullmatch(region):
            raise TemplateError("http_host", where, "a region is a short key")
        if not isinstance(origin, str):
            raise TemplateError("http_host", where, "a host is text")
        _check_origin(f"{where}.{region}", origin)
        if allowed is not None:
            if origin not in allowed:
                raise TemplateError("foreign_host", f"{where}.{region}",
                                    "the host is not on the client's own list")
            continue
        labels = origin.removeprefix("https://").split(".")
        if labels[-1] in PRIVATE_SUFFIXES or any(label.startswith("xn--") for label in labels):
            raise TemplateError("private_host", f"{where}.{region}",
                                "a host is a public name in plain ASCII")


def _check_path(where: str, op: Operation) -> None:
    path = op.path
    if not isinstance(path, str) or not path.startswith("/") or path.endswith("/"):
        raise TemplateError("free_path", where, "a path starts with / and ends with a segment")
    for segment in path[1:].split("/"):
        if not _SEGMENT.fullmatch(segment):
            raise TemplateError("free_path", where, "a segment is plain text or one placeholder")
    names = path_params(path)
    if len(names) != len(set(names)):
        raise TemplateError("free_path", where, "a placeholder is named twice")
    shapes = dict(op.path_shapes)
    if len(shapes) != len(op.path_shapes):
        raise TemplateError("free_path", where, "a path shape is named twice")
    for name in names:
        if name not in shapes:
            raise TemplateError("free_path", where, f"the placeholder {name!r} has no shape")
    for name, pattern in op.path_shapes:
        if name not in names:
            raise TemplateError("free_path", where, f"the shape {name!r} is not a placeholder")
        if not path_shape_is_closed(pattern):
            raise TemplateError("open_path_shape", where,
                                f"the shape of {name!r} can leave its place in the path")


def _check_query(where: str, op: Operation) -> None:
    keys = [k for k, _ in op.query]
    if len(keys) != len(set(keys)):
        raise TemplateError("query_no_shape", where, "a query key is named twice")
    for key, pattern in op.query:
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise TemplateError("query_no_shape", where, "a query key is not a key")
        if not isinstance(pattern, str) or not pattern:
            raise TemplateError("query_no_shape", where, f"the query key {key!r} has no shape")
        if not query_shape_is_closed(pattern):
            raise TemplateError("query_open_shape", where,
                                f"the shape of {key!r} can let a second value or key through")


def _check_limits(template: Template) -> None:
    where = f"{template.id}.limits"
    limits = template.limits
    if not _positive(limits.per_minute) or limits.per_minute > MAX_PER_MINUTE:
        raise TemplateError("over_cap", where, f"the rate limit is 1 to {MAX_PER_MINUTE}")
    if limits.per_day is not None and (
        not _positive(limits.per_day) or limits.per_day > MAX_PER_DAY
    ):
        raise TemplateError("over_cap", where, f"the daily cap is 1 to {MAX_PER_DAY}")


def _positive(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _check_op(template: Template, op: Operation) -> None:
    where = f"{template.id}.{op.name}"
    if not isinstance(op.name, str) or not _OP.fullmatch(op.name):
        raise TemplateError("op_name", where, f"the op name does not match {OP_PATTERN}")
    if op.cls not in OP_CLASSES:
        raise TemplateError("no_class", where, f"the class is not one of {OP_CLASSES}")
    if op.method not in METHODS:
        raise TemplateError("method", where, f"the method is not one of {METHODS}")
    if op.cls == "A" and op.method != "GET":
        raise TemplateError("method", where, "a class A read is a GET")
    _check_text(f"{where}.title", op.title)
    _check_path(where, op)
    _check_plain(f"{where}.path", op.path)
    _check_query(where, op)
    reserved = template.reserved_keys()
    for key in (*path_params(op.path), *(k for k, _ in op.query)):
        if key in reserved:
            raise TemplateError("context_arg", where, f"{key!r} is a key that the gateway sets")
    if op.cls in ("B", "C") and not op.always_confirm:
        raise TemplateError("write_no_confirm", where, "a write asks a card at each call")
    if not _positive(op.answer_cap) or op.answer_cap > MAX_ANSWER_CAP:
        raise TemplateError("over_cap", where, f"the answer cap is 1 to {MAX_ANSWER_CAP} bytes")
    _check_paging_and_total(where, op)
    _check_bounds(where, op)
    if op.shape_read and (op.cls != "A" or path_params(op.path)):
        raise TemplateError("shape_read", where, "a shape read is a class A read with no required argument")
    for field in op.secret_fields:
        if not isinstance(field, str) or not _KEY.fullmatch(field):
            raise TemplateError("secret_in_field", where, "a secret field is a key")
    _check_projection(where, op)
    _check_summary(where, op)
    _check_choices(where, op)
    try:
        op.route  # noqa: B018 - the door's Route checks the row
    except ValueError as exc:
        raise TemplateError("route", where, str(exc)) from None


def _keys(values: Any) -> bool:
    """True for a tuple of keys, each one named once."""
    return (isinstance(values, tuple) and len(values) == len(set(values))
            and all(isinstance(v, str) and _KEY.fullmatch(v) for v in values))


def _check_projection(where: str, op: Operation) -> None:
    """The projection of a list op (API-10c-P). It keeps a closed list of
    keys, and never a secret field. The raw cap lets the guard read a page
    that the projection then brings back under the answer cap."""
    proj = op.projection
    if proj is None:
        return
    if op.cls != "A" or op.method != "GET":
        raise TemplateError("projection", where, "a projection is on a class A read")
    if not isinstance(proj.items, str) or not _KEY.fullmatch(proj.items):
        raise TemplateError("projection", where, "the list of a projection is a key")
    if not _keys(proj.fields) or not 1 <= len(proj.fields) <= MAX_PROJECTION_FIELDS:
        raise TemplateError("projection", where,
                            f"a projection keeps 1 to {MAX_PROJECTION_FIELDS} keys, each once")
    if set(proj.fields) & set(op.secret_fields):
        raise TemplateError("projection", where, "a projection never keeps a secret field")
    if (not isinstance(proj.keep, tuple) or (proj.keep and not _keys(proj.keep))
            or proj.items in proj.keep or set(proj.keep) & set(op.secret_fields)):
        raise TemplateError("projection", where,
                            "a kept top-level key is a key, named once, never the list or a secret")
    if not _positive(proj.raw_cap) or not op.answer_cap <= proj.raw_cap <= MAX_RAW_CAP:
        raise TemplateError("over_cap", where,
                            f"the raw cap is the answer cap to {MAX_RAW_CAP} bytes")
    if op.total is not None:
        named = {op.total.field, *([op.total.currency] if op.total.currency else [])}
        if op.total.items != proj.items or not named <= set(proj.fields):
            raise TemplateError("projection", where, "the projection keeps the fields of the total")
    _check_projection_types(where, proj)


def _check_projection_types(where: str, proj: Projection) -> None:
    """The column types of a projection (DATA-3a): each pair names a kept
    field once, with a type of :data:`COLUMN_TYPES`."""
    types = proj.types
    if not isinstance(types, tuple) or not all(
            isinstance(pair, tuple) and len(pair) == 2
            and isinstance(pair[0], str) and isinstance(pair[1], str) for pair in types):
        raise TemplateError("projection", where, "the types of a projection are pairs")
    names = [name for name, _ in types]
    if len(names) != len(set(names)) or not set(names) <= set(proj.fields):
        raise TemplateError("projection", where,
                            "a type names a field that the projection keeps, once")
    if any(kind not in COLUMN_TYPES for _, kind in types):
        raise TemplateError("projection", where, "a column type is of the closed list")


def _check_summary(where: str, op: Operation) -> None:
    """The summary walk (API-10c-P): a paged read with a projection, whose
    each name is a field that the projection keeps."""
    summ = op.summary
    if summ is None:
        return
    if op.projection is None or op.paging is None or op.cls != "A":
        raise TemplateError("summary", where, "a summary is on a paged read with a projection")
    kept = set(op.projection.fields)
    if not _keys(summ.fields) or not summ.fields or not set(summ.fields) <= kept:
        raise TemplateError("summary", where, "a summary adds fields that the projection keeps")
    words = [g.word for g in summ.by]
    if not summ.by or len(words) != len(set(words)):
        raise TemplateError("summary", where, "a summary names each grouping once")
    for group in summ.by:
        if not isinstance(group.word, str) or not _GROUP_WORD.fullmatch(group.word):
            raise TemplateError("summary", where, "a grouping word is a short word")
        if not {group.key, group.label} <= kept:
            raise TemplateError("summary", where, "a grouping names fields that the projection keeps")
    for name in (summ.age_from, summ.currency):
        if name and (not isinstance(name, str) or name not in kept):
            raise TemplateError("summary", where, "the date and the currency are kept fields")
    if not _positive(summ.max_rows) or summ.max_rows > WALK_MAX_ROWS:
        raise TemplateError("over_cap", where, f"a summary reads 1 to {WALK_MAX_ROWS} rows")
    if not _positive(summ.max_seconds) or summ.max_seconds > MAX_WALK_SECONDS:
        raise TemplateError("over_cap", where, f"a summary walks 1 to {MAX_WALK_SECONDS} seconds")
    if not _positive(summ.top) or summ.top > MAX_TOP:
        raise TemplateError("over_cap", where, f"a top list holds 1 to {MAX_TOP} groups")


def _check_choices(where: str, op: Operation) -> None:
    """Each choice key is a query key. Each word fits the shape of its key,
    and each value is :data:`CHOICE_VALUE` (API-10c-P)."""
    shapes = dict(op.query)
    keys = [k for k, _ in op.choices]
    if len(keys) != len(set(keys)):
        raise TemplateError("query_choice", where, "a choice key is named twice")
    for key, pairs in op.choices:
        if key not in shapes:
            raise TemplateError("query_choice", where, f"the choice {key!r} is not a query key")
        words = [w for w, _ in pairs]
        if not pairs or len(pairs) > MAX_CHOICES or len(words) != len(set(words)):
            raise TemplateError("query_choice", where,
                                f"a choice key has 1 to {MAX_CHOICES} words, each once")
        for word, value in pairs:
            if not isinstance(word, str) or not re.fullmatch(shapes[key], word):
                raise TemplateError("query_choice", where, "a choice word fits the shape of its key")
            if not isinstance(value, str) or not _CHOICE_VALUE.fullmatch(value):
                raise TemplateError("query_choice", where, "a choice value is a closed word")


@functools.lru_cache(maxsize=256)
def _size_shape_exceeds(pattern: str, size: int) -> bool:
    """True when *pattern* matches a number above *size*.

    The closed grammar has no number bound, so the validator probes it: each
    number from ``size + 1`` to 9999, the same with leading zeros, and runs
    of ``9`` up to 24 digits.

    The answer depends on the two arguments only, so it is cached (task
    4900). Each ``page_size`` key of each op asks the same pair, and one
    draft of 50 ops with 10 such keys made 500 runs of about 10,000 probes:
    over a second in the event loop. The cache holds at most 256 pairs, and
    an org template asks only the pair of the ``page_size`` preset.
    """
    compiled = re.compile(pattern)
    probes = [str(n) for n in range(size + 1, 10_000)]
    probes += ["0" * pad + str(size + 1) for pad in range(1, 6)]
    probes += ["9" * width for width in range(1, 25)]
    return any(compiled.fullmatch(p) and int(p) > size for p in probes)


_SHAPE_TOKEN = re.compile(r"\[[^\]]+\]\{([0-9]{1,3})(?:,([0-9]{1,3}))?\}|\\-|.")


def shape_most_chars(pattern: str) -> int:
    """The most characters that a closed shape *pattern* can match: each
    class token counts its largest count, and each literal counts one. The
    closed grammar has no ``+``, ``*`` or group, so the sum is exact."""
    most = 0
    for token in _SHAPE_TOKEN.finditer(pattern):
        low, high = token.group(1), token.group(2)
        most += int(high or low) if low is not None else 1
    return most


def _size_digits_held(pattern: str, size: int) -> bool:
    """True when the size shape *pattern* takes no more digits than *size*
    has, and no leading zero (API-10c-P, owner task 5428).

    The closed grammar has no alternation, so no shape takes 1 to 200 and
    refuses 201. Such a shape bounds the digits, and the ONE builder bounds
    the value: :func:`_check_size` refuses each number above the page size at
    each call, before any request (fence: ``test_api_projection.py``,
    ``test_the_invoice_page_takes_200_and_refuses_201``)."""
    compiled = re.compile(pattern)
    return (shape_most_chars(pattern) <= len(str(size))
            and not any(compiled.fullmatch(p) for p in ("0", "00", "000", "0" + str(size))))


def _check_bounds(where: str, op: Operation) -> None:
    """Each bound names a query key once, with 1 to :data:`MAX_PAGE_SIZE`, and
    the shape of the key allows no larger number (API-11)."""
    shapes = dict(op.query)
    keys = [k for k, _ in op.bounds]
    if len(keys) != len(set(keys)):
        raise TemplateError("page", where, "a bound is named twice")
    for key, most in op.bounds:
        if key not in shapes:
            raise TemplateError("page", where, f"the bound {key!r} is not a query key")
        if not _positive(most) or most > MAX_PAGE_SIZE:
            raise TemplateError("over_cap", where, f"a bound is 1 to {MAX_PAGE_SIZE}")
        if _size_shape_exceeds(shapes[key], most):
            raise TemplateError("page", where, f"the shape of {key!r} allows a number above {most}")


def _check_paging_and_total(where: str, op: Operation) -> None:
    query_keys = {k for k, _ in op.query}
    if op.paging is not None:
        paging = op.paging
        if not _positive(paging.size) or paging.size > MAX_PAGE_SIZE:
            raise TemplateError("over_cap", where, f"the page size is 1 to {MAX_PAGE_SIZE}")
        if paging.page_key not in query_keys or paging.size_key not in query_keys:
            raise TemplateError("page", where, "the paging names query keys of the op")
        if paging.page_key == paging.size_key:
            raise TemplateError("page", where, "the page key and the size key differ")
        size_shape = dict(op.query)[paging.size_key]
        if _size_shape_exceeds(size_shape, paging.size) and not _size_digits_held(
                size_shape, paging.size):
            raise TemplateError("page", where,
                                f"the shape of {paging.size_key!r} allows a page above {paging.size}")
    if op.total is not None:
        if op.cls != "A" or op.paging is None:
            raise TemplateError("total", where, "a total is on a paged class A read")
        if not (_KEY.fullmatch(op.total.items) and _KEY.fullmatch(op.total.field)):
            raise TemplateError("total", where, "a total names keys of the answer")
        if op.total.currency and not _KEY.fullmatch(op.total.currency):
            raise TemplateError("total", where, "a currency field is a key of the answer")
        if not _positive(op.total.max_rows) or op.total.max_rows > WALK_MAX_ROWS:
            raise TemplateError("over_cap", where, f"a total reads 1 to {WALK_MAX_ROWS} rows")


def validate(template: Template, client_hosts: ClientHosts) -> None:
    """Refuse a template that breaks a rule of §2.1, §2.7 or §5.

    *client_hosts* maps each client that Metorite holds to its host origins.
    It is an argument, so this function stays pure. Raises
    :class:`TemplateError`, whose ``rule`` names the rule.
    """
    if not isinstance(template.id, str) or not _TEMPLATE_ID.fullmatch(template.id):
        raise TemplateError("id", "template", f"the id does not match {TEMPLATE_ID_PATTERN}")
    _check_text(f"{template.id}.label", template.label)
    _check_text(f"{template.id}.summary", template.summary)
    if not _positive(template.version):
        raise TemplateError("over_cap", f"{template.id}.version", "the version is a positive number")
    _check_sign_in(f"{template.id}.sign_in", template.sign_in, client_hosts)
    _check_hosts(template, client_hosts)
    context = list(template.context)
    if len(context) != len(set(context)) or not all(
        isinstance(k, str) and _KEY.fullmatch(k) for k in context
    ):
        raise TemplateError("context", f"{template.id}.context", "a context key is a key, named once")
    _check_limits(template)
    if not template.operations:
        raise TemplateError("op_name", template.id, "a template has at least one op")
    names = [op.name for op in template.operations]
    if len(names) != len(set(names)):
        raise TemplateError("duplicate_op", template.id, "an op name is used twice")
    for op in template.operations:
        _check_op(template, op)


# ── The org rules (API-8a, §2.14) ───────────────────────────────────────────


def preset_operation(name: str, path: str, title: str, path_keys: Mapping[str, str],
                     query_keys: Mapping[str, str]) -> Operation:
    """The op of a draft: a GET of class A, with the pattern of each preset.

    *path_keys* and *query_keys* map each key to a preset name of
    :data:`SHAPE_PRESETS`. A path key takes a preset of
    :data:`PATH_PRESETS` only. Each ``page_size`` key gets the bound
    :data:`PAGE_SIZE_MOST`. The keys go in sorted order, so one draft gives one
    ``connect.ops_hash``. Raises :class:`TemplateError` ``preset`` for a name
    that is not a preset of its place. The error names no key and no value.
    :func:`validate_org` checks the rest.
    """
    if not isinstance(path_keys, Mapping) or not isinstance(query_keys, Mapping):
        raise TemplateError("preset", "op", "the keys are a map of a key to a preset")
    path_shapes: list[tuple[str, str]] = []
    for key, preset in sorted(path_keys.items(), key=lambda kv: str(kv[0])):
        if not isinstance(preset, str) or preset not in PATH_PRESETS:
            raise TemplateError("preset", "op", "a path key names a preset of the path")
        path_shapes.append((key, SHAPE_PRESETS[preset]))
    query: list[tuple[str, str]] = []
    bounds: list[tuple[str, int]] = []
    for key, preset in sorted(query_keys.items(), key=lambda kv: str(kv[0])):
        if not isinstance(preset, str) or preset not in SHAPE_PRESETS:
            raise TemplateError("preset", "op", "a query key names a preset")
        query.append((key, SHAPE_PRESETS[preset]))
        if preset == "page_size":
            bounds.append((key, PAGE_SIZE_MOST))
    return Operation(name=name, method="GET", path=path, cls="A", title=title,
                     path_shapes=tuple(path_shapes), query=tuple(query), bounds=tuple(bounds))


def _check_org_sign_in(template: Template) -> None:
    where = f"{template.id}.sign_in"
    sign_in = template.sign_in
    if sign_in.kind not in ORG_SIGN_INS:
        raise TemplateError("sign_in", where, f"an org template signs in with one of {ORG_SIGN_INS}")
    if sign_in.client:
        raise TemplateError("foreign_host", where, "an org template names no client")
    if sign_in.kind == "key_header" and (
            sign_in.header not in ORG_KEY_HEADERS or sign_in.scheme not in ORG_KEY_SCHEMES):
        raise TemplateError("sign_in", where, "the header and the scheme are of the closed lists")


def _check_org_op(template: Template, op: Operation) -> None:
    where = f"{template.id}.{op.name}"
    if op.method != "GET" or op.cls != "A":
        raise TemplateError("method", where, "an op of an org template is a GET of class A")
    if (op.paging is not None or op.total is not None or op.shape_read or op.always_confirm
            or op.secret_fields or op.projection is not None or op.summary is not None
            or op.choices):
        raise TemplateError("org_op", where, "an op of an org template has no paging, total, "
                            "shape read, confirm, secret field, projection, summary or choice")
    if len(op.query) > MAX_ORG_QUERY_KEYS:
        raise TemplateError("over_cap", where, f"an op has at most {MAX_ORG_QUERY_KEYS} query keys")
    path_patterns = {SHAPE_PRESETS[name] for name in PATH_PRESETS}
    if any(pattern not in path_patterns for _, pattern in op.path_shapes):
        raise TemplateError("preset", where, "a path shape is a preset of the path")
    presets = set(SHAPE_PRESETS.values())
    if any(pattern not in presets for _, pattern in op.query):
        raise TemplateError("preset", where, "a query shape is a preset")
    page_keys = {key for key, pattern in op.query if pattern == SHAPE_PRESETS["page_size"]}
    if len(op.bounds) != len(page_keys) or set(op.bounds) != {
            (key, PAGE_SIZE_MOST) for key in page_keys}:
        raise TemplateError("preset", where, "each page_size key has its bound, and no other key")


def validate_org(template: Template, client_hosts: ClientHosts) -> None:
    """Refuse a template of one org that breaks :func:`validate` or the org
    rules of §2.14.

    The org rules: the sign-in is ``none`` or ``key_header``, with a header of
    :data:`ORG_KEY_HEADERS` and a scheme of :data:`ORG_KEY_SCHEMES`. No
    client, one host and no host suffix, no context key. Each op is a GET of
    class A, and each shape is a preset of its place. Raises
    :class:`TemplateError`. The ``where`` of an error can name the template
    id or an op name, so a route answers with ``rule`` only.
    """
    validate(template, client_hosts)
    _check_org_sign_in(template)
    where = f"{template.id}.hosts"
    if template.host_suffix or len(template.hosts) != 1:
        raise TemplateError("http_host", where, "an org template names one host")
    if template.context:
        raise TemplateError("context", f"{template.id}.context", "an org template names no context key")
    if len(template.operations) > MAX_ORG_OPS:
        raise TemplateError("over_cap", template.id, f"an org template has at most {MAX_ORG_OPS} ops")
    for op in template.operations:
        _check_org_op(template, op)


# ── The call ────────────────────────────────────────────────────────────────


def build(template: Template, op_name: str, args: Mapping[str, Any]) -> Call:
    """The call of *op_name* with *args*, through the ONE builder (§2.1).

    The keys of *args* are a closed list: the path keys and the query keys of
    the row. A key that the gateway sets (a context key or the sign-in key) is
    refused as ``context``. The builder percent-encodes each path value. The
    caller then sets the context keys and the sign-in (§2.3, step 5).
    """
    op = template.op(op_name) if isinstance(op_name, str) else None
    if op is None:
        raise BadCall("op", "unknown")
    if isinstance(args, Mapping):
        for key in args:
            if key in template.reserved_keys():
                raise BadCall(str(key), "context")
        _check_size(op, args)
    return _with_choices(op, build_route_call(op.route, args))


def _with_choices(op: Operation, built: Call) -> Call:
    """*built* with each word of a choice key replaced by its value
    (API-10c-P). The builder already held the word to the shape of its key.
    A word that is not in the list raises :class:`BadCall` ``choice``."""
    if not op.choices:
        return built
    table = {key: dict(pairs) for key, pairs in op.choices}
    query: list[tuple[str, str]] = []
    for key, value in built.query:
        if key in table:
            if value not in table[key]:
                raise BadCall(key, "choice")
            value = table[key][value]
        query.append((key, value))
    return replace(built, query=tuple(query))


def _check_size(op: Operation, args: Mapping[str, Any]) -> None:
    """Refuse a page size outside 1 to the op's page size, as ``size``. The
    same for each bound of the op (API-11).

    The validator already refuses a size shape that allows a larger number.
    This check holds the cap again at each call. The closed shape grammar has
    no alternation, so a size shape can take ``0``. This check refuses it.
    """
    limits = list(op.bounds)
    if op.paging is not None:
        limits.append((op.paging.size_key, op.paging.size))
    for key, most in limits:
        value = args.get(key)
        if isinstance(value, bool) or value is None:
            continue
        text = str(value) if isinstance(value, int) else value
        if isinstance(text, str) and text.isascii() and text.isdigit() and not 1 <= int(text) <= most:
            raise BadCall(key, "size")


__all__ = [
    "CHOICE_VALUE",
    "COLUMN_TYPES",
    "HOST_PARTITIONS",
    "HOST_SUFFIXES",
    "MAIL_PROVIDER_HOSTS",
    "MAIL_WORDS",
    "MAX_ANSWER_CAP",
    "MAX_CHOICES",
    "MAX_ORG_OPS",
    "MAX_ORG_QUERY_KEYS",
    "MAX_PAGE_SIZE",
    "MAX_PROJECTION_FIELDS",
    "MAX_RAW_CAP",
    "MAX_TOP",
    "MAX_WALK_SECONDS",
    "OP_CLASSES",
    "ORG_KEY_HEADERS",
    "ORG_KEY_SCHEMES",
    "ORG_SIGN_INS",
    "PAGE_SIZE_MOST",
    "PATH_PRESETS",
    "PATH_PROBES",
    "SHAPE_PRESETS",
    "SIGN_INS",
    "TEMPLATE_ID_PATTERN",
    "WALK_MAX_BYTES",
    "WALK_MAX_ROWS",
    "WALK_SECONDS",
    "ClientHosts",
    "GroupBy",
    "Limits",
    "Operation",
    "Paging",
    "Projection",
    "SignIn",
    "Summary",
    "Template",
    "TemplateError",
    "Total",
    "build",
    "mail_host",
    "mail_source",
    "path_shape_is_closed",
    "preset_operation",
    "suffix_host",
    "validate",
    "validate_org",
]
