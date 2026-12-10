"""The pairing of a local connector, and its link credential (WS-LNK LNK-2).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.4, §3.8.7 rules h,
i and k, and §3.8.14. Migration 582 holds the two tables.

**The flow (RFC 8628).** A program on the customer's machine calls
:func:`start` through the agent edge, with the typed domain, the machine
name, its version and its kind. It gets a device code (private) and a user
code (shown). An admin types the user code in the console. The gateway route
``routes/integrations_connectors.py`` checks it with :func:`find_pending` and
approves it in the admin's own tenant session. The program then calls
:func:`poll`. The first poll after the approval takes the record once and
mints the link credential.

**The one store.** This module is the ONE writer and the ONE reader of
``connector_pairing`` and ``connector_link_credential``. Both tables are
RLS-EXEMPT, because the program starts and polls before any tenant exists,
and the door finds a credential before it knows the tenant. So :func:`start`,
:func:`poll`, :func:`lookup_link_credential`, :func:`touch_link_credential`,
:func:`revoke_link` and :func:`sweep` open the one UNBOUND session
of ``agent_tokens``. The
approval runs in the caller's ``tenant_session(org)``, and the functions that
take a ``db`` use that session.

**The org (LNK-Q1, owner answer of 2026-12-01).** The org comes only from the
approving admin's session. The typed domain is a label only: the console
shows it and warns when it differs from ``organization.domain``. It grants
nothing.

**Single use (rule k).** The approval takes the record with one conditional
UPDATE, and the poll claims it with one conditional UPDATE under a row lock.
A second try gets the wrong-code answer or ``expired_token``.

**No secret in a log.** No line of this module holds a code, a credential or
a hash. A line names the pairing id, the connection id or a count only.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common import get_logger, get_settings

from acb_auth import agent_signing, agent_tokens

_log = get_logger("acb_auth.connector_pairing")

# ── Constants ───────────────────────────────────────────────────────────────

#: The version of the data notice that an approval must accept. The words
#: wait for the owner's answer to LNK-Q2, so the value says "draft".
DATA_NOTICE_VERSION = "lnk-q2-draft"

#: The kind of the Business Central on-premises program (§3.8.15, BC-OP-4a).
#: ``BC_CONNECTOR_ORGS`` gates it at four sites (:func:`connector_kind_allowed`).
BC_KIND = "business-central"

#: The kinds of program that may pair (§3.8.3, §3.8.15 BC-D2). The CHECK of
#: migration 654 names the same list. Fence: ``test_connector_pairing_r8.py``.
CONNECTOR_KINDS: tuple[str, ...] = ("tally", BC_KIND)

#: The life of a pending record, and the poll interval (§3.8.4 step 2).
EXPIRES_IN_S = 600
INTERVAL_S = 5
#: RFC 8628 §3.5: a poll too soon adds this to the interval.
INTERVAL_STEP_S = 5
INTERVAL_MAX_S = 60

#: The link credential: the prefix and 43 URL-safe characters (§3.8.4).
CREDENTIAL_PREFIX = "mlc_"
CREDENTIAL_PATTERN = re.compile(r"mlc_[A-Za-z0-9_-]{43}")
#: A device code is ``secrets.token_urlsafe(32)``: 43 URL-safe characters.
DEVICE_CODE_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")

#: Crockford base 32: no I, L, O or U. A user code is 8 of these (40 bits).
USER_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
USER_CODE_LENGTH = 8
#: The longest text that :func:`normalise_user_code` reads.
_USER_CODE_MAX_INPUT = 32

#: The shapes of the start fields (§3.8.14).
DOMAIN_PATTERN = re.compile(
    r"(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
    r"(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+")
VERSION_PATTERN = re.compile(r"[0-9A-Za-z.+-]{1,32}")
MACHINE_MAX = 64

#: The start limit: this many starts in one hour from one source.
START_LIMIT = 10
#: The start alert: at this many starts in one hour from ALL sources, a start
#: still succeeds, and it writes the ERROR line of the ceiling (§3.8.12 row b).
#: The owner chose it on task 5797 (answer 5211849a, 2026-12-09).
START_ALERT = 2000
#: The start ceiling: at this many starts in one hour from ALL sources, a start
#: is refused (§3.8.12 row b). The owner chose it in the same answer.
START_CEILING = 20000
START_WINDOW_S = 3600
#: One process writes the ERROR line of the ceiling at most once in this time.
START_CEILING_ALERT_EVERY_S = 600
#: The lockout of one org: this many wrong codes in 15 minutes.
MISS_LIMIT = 5
MISS_WINDOW_S = 900
#: The pause: MORE than this many wrong codes of every org in 60 minutes. It
#: takes only an org with a wrong code in the same 60 minutes (LCJ-10).
PAUSE_LIMIT = 200
PAUSE_WINDOW_S = 3600
#: The share of one org in that count: its wrong codes count at most this
#: many in the 60 minutes (§3.8.12 row a). The lock of one org already holds
#: it to about 20 wrong codes an hour, so a share must be under 20 to bind.
#: With 10, a pause needs ceil(201 / 10) = 21 orgs that each send 10 or more.
#: The owner accepted the number on task 5797 (answer 5211849a, 2026-12-09).
ORG_PAUSE_SHARE = 10

#: A credential ends after this many days with no use (§3.8.4).
IDLE_DAYS = 90

#: The sweep: rows older than this, at most this many in one run.
SWEEP_AGE_S = 7200
SWEEP_BATCH = 500

#: The label of the key of the user-code hash. The key is derived from each
#: signing key of ``agent_signing``, so a rotation of that key rotates it.
USER_CODE_KEY_LABEL = b"metorite/connector-pairing/user-code/v1"

#: The codes of a gate refusal.
LOCKED = "locked"
PAUSED = "paused"

#: The RFC 8628 answers of a poll that are not a pairing.
PENDING = "authorization_pending"
SLOW_DOWN = "slow_down"
EXPIRED = "expired_token"

# ── Why a credential was revoked ────────────────────────────────────────────
#
# The column has NO CHECK on purpose, as ``agent_connection.revoked_reason``.
# :func:`_reason` refuses an unknown value before any SQL runs.

#: A new pairing of the same connection replaced it.
REVOKE_REPLACED = "replaced"
#: An admin disconnected or removed the connection.
REVOKE_ADMIN = "admin"
#: The program revoked its own credential (uninstall, or a refused name).
REVOKE_PROGRAM = "program"

REVOKE_REASONS: frozenset[str] = frozenset({REVOKE_REPLACED, REVOKE_ADMIN, REVOKE_PROGRAM})


def _reason(reason: str) -> str:
    if reason not in REVOKE_REASONS:
        raise ValueError("unknown revoke reason")
    return reason


# ── Errors and values ───────────────────────────────────────────────────────


class PairingUnavailable(Exception):
    """No usable signing key, so no user code can be hashed. The route
    answers 503."""


class StartCeiling(Exception):
    """All sources together started :data:`START_CEILING` pairings in the
    rolling hour. The route answers the 429 of the limit of one source, with
    ``retry_after``: the seconds until the oldest counted start leaves the
    window, and at least 1."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("start ceiling")
        self.retry_after = max(int(retry_after), 1)


#: The monotonic time of the last ERROR line of the ceiling in this process.
_ceiling_alert_at: float | None = None
#: The clock of that line. A test replaces it, never ``time.monotonic``.
_monotonic = time.monotonic


def _ceiling_alert(starts: int, refused: bool) -> None:
    """Write ``connector_pair.start_ceiling``, at most once each
    :data:`START_CEILING_ALERT_EVERY_S` in this process. *starts* is the
    count of all sources in the hour, and *refused* says if the start hit
    :data:`START_CEILING`."""
    global _ceiling_alert_at
    now = _monotonic()
    if _ceiling_alert_at is not None and now - _ceiling_alert_at < START_CEILING_ALERT_EVERY_S:
        return
    _ceiling_alert_at = now
    _log.error("connector_pair.start_ceiling", starts=starts, alert=START_ALERT,
               ceiling=START_CEILING, refused=refused, window_s=START_WINDOW_S)


@dataclass(frozen=True, slots=True)
class StartFields:
    """The checked fields of one start."""

    domain: str
    machine: str
    version: str
    kind: str


@dataclass(frozen=True, slots=True)
class Started:
    """The one value that carries the two codes out of this module."""

    device_code: str = field(repr=False)
    user_code: str = field(repr=False)
    expires_in: int
    interval: int
    pairing_id: str


@dataclass(frozen=True, slots=True)
class Paired:
    """The one value that carries a new credential out of this module."""

    credential: str = field(repr=False)
    connector_id: str
    company_name: str


@dataclass(frozen=True, slots=True)
class Pending:
    """A pending record that an admin may approve. It holds no hash."""

    id: str
    kind: str
    machine: str
    version: str
    domain: str
    source_addr: str
    started_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Gate:
    """A refusal of the approve form: ``locked`` or ``paused``."""

    code: str
    retry_after: int


@dataclass(frozen=True, slots=True)
class LinkCredential:
    """A live link credential and its connection. No hash, no secret."""

    credential_id: str
    organization_id: str
    connection_id: str
    name: str
    status: str


@dataclass(frozen=True, slots=True)
class RevokedLink:
    """The ids of a credential that :func:`revoke_link` ended. No secret."""

    credential_id: str
    organization_id: str
    connection_id: str


# ── The flag ────────────────────────────────────────────────────────────────


def _flag_orgs() -> set[str]:
    try:
        raw = str(getattr(get_settings(), "link_connector_orgs", "") or "")
    except Exception:  # a settings fault reads as off
        return set()
    return {p.strip().lower() for p in raw.split(",") if p.strip()}


def link_connector_allowed(organization_id: object) -> bool:
    """True when ``LINK_CONNECTOR_ORGS`` holds the org, or holds ``*``.

    The ONE reader of the flag for one org. The caller passes the org of the
    session or of a credential row, never a request input. Empty is off.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    orgs = _flag_orgs()
    return "*" in orgs or org in orgs


def _bc_flag_orgs() -> set[str]:
    try:
        raw = str(getattr(get_settings(), "bc_connector_orgs", "") or "")
    except Exception:  # a settings fault reads as off
        return set()
    return {p.strip().lower() for p in raw.split(",") if p.strip()}


def bc_connector_allowed(organization_id: object) -> bool:
    """True when ``BC_CONNECTOR_ORGS`` holds the org, or holds ``*``.

    The ONE reader of the flag (§3.8.15.7, BC-OP-4a). The caller passes the
    org of the session or of a stored row, never a request input. Empty is
    off. It is a product gate. ``LINK_CONNECTOR_ORGS`` stays the gate of
    each kind (rule i)."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    orgs = _bc_flag_orgs()
    return "*" in orgs or org in orgs


def connector_kind_allowed(kind: object, organization_id: object) -> bool:
    """False only for the kind :data:`BC_KIND` of an org off
    ``BC_CONNECTOR_ORGS``. Each other kind passes, also an empty one, so the
    Tally behaviour does not change. The four gate sites of §3.8.15.1 call it:
    ``outbound_guard.client_for``, the run read and the meta read of
    ``connections/mcp.py``, and the lookup and the approve of
    ``routes/integrations_connectors.py``."""
    if str(kind or "").strip().lower() != BC_KIND:
        return True
    return bc_connector_allowed(organization_id)


def link_connector_any() -> bool:
    """True when ``LINK_CONNECTOR_ORGS`` names any org. The public routes of
    the edge answer 404 while it is empty, because they know no org yet."""
    return bool(_flag_orgs())


# ── The codes ───────────────────────────────────────────────────────────────


def new_user_code() -> str:
    """Eight random characters of :data:`USER_CODE_ALPHABET`."""
    return "".join(secrets.choice(USER_CODE_ALPHABET) for _ in range(USER_CODE_LENGTH))


def normalise_user_code(raw: object) -> str | None:
    """The user code that an admin typed, in its stored form, or ``None``.

    It ignores case, spaces and dashes. It reads ``O`` as ``0`` and ``I`` or
    ``L`` as ``1``. A ``U`` and any other character refuse it (§3.8.4).
    """
    if not isinstance(raw, str) or len(raw) > _USER_CODE_MAX_INPUT:
        return None
    code = "".join(raw.split()).replace("-", "").upper()
    code = code.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(code) != USER_CODE_LENGTH or any(c not in USER_CODE_ALPHABET for c in code):
        return None
    return code


def _user_code_key(signing_key: str) -> bytes:
    return hmac.new(signing_key.encode("utf-8"), USER_CODE_KEY_LABEL, hashlib.sha256).digest()


def _keyed_hash(code: str, signing_key: str) -> str:
    return hmac.new(_user_code_key(signing_key), code.encode("utf-8"), hashlib.sha256).hexdigest()


def user_code_hashes(code: str) -> list[str]:
    """The keyed hash of *code* under each usable key: the current key, then
    the previous one. Empty when no key is usable."""
    return [_keyed_hash(code, key) for key in agent_signing.usable_keys().values()]


def _insert_hash(code: str) -> str:
    key = agent_signing.signing_key()
    if key is None:
        raise PairingUnavailable("no usable signing key")
    return _keyed_hash(code, key)


def well_formed_credential(raw: object) -> bool:
    """True when *raw* has the shape of a link credential."""
    return isinstance(raw, str) and CREDENTIAL_PATTERN.fullmatch(raw) is not None


# ── The start fields and the source ─────────────────────────────────────────


def normalise_domain(raw: object) -> str:
    """Lower case, no outer space, no trailing dot. The compare of the
    approval uses the same rule."""
    return str(raw or "").strip().lower().rstrip(".")


def check_start(body: Mapping[str, Any]) -> StartFields | None:
    """The checked fields of a start body, or ``None`` for any bad field."""
    domain = body.get("domain")
    machine = body.get("machine")
    version = body.get("version")
    kind = body.get("kind")
    if not all(isinstance(v, str) for v in (domain, machine, version, kind)):
        return None
    domain = normalise_domain(domain)
    if DOMAIN_PATTERN.fullmatch(domain) is None:
        return None
    if not 1 <= len(machine) <= MACHINE_MAX or not machine.isprintable() \
            or machine != machine.strip():
        return None
    if VERSION_PATTERN.fullmatch(version) is None:
        return None
    if kind not in CONNECTOR_KINDS:
        return None
    return StartFields(domain=domain, machine=machine, version=version, kind=kind)


def source_of(client_addr: str | None) -> tuple[str, str]:
    """``(source_addr, source_key)`` of the client address of the request.

    The key is the IPv4 address, or the /64 of an IPv6 address, so one
    network cannot start more pairings by changing the low bits. An address
    that does not parse shares the key ``unknown``.
    """
    try:
        ip: Any = ipaddress.ip_address(str(client_addr or "").split("%", 1)[0])
    except ValueError:
        return "", "unknown"
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if ip.version == 4:
        return str(ip), str(ip)
    return str(ip), str(ipaddress.ip_network(f"{ip}/64", strict=False))


# ── SQL ─────────────────────────────────────────────────────────────────────

_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:key AS TEXT), 0))"

_START_COUNT_SQL = """
SELECT count(*) FROM connector_pairing
 WHERE kind = 'pairing' AND source_key = :source_key
   AND created_at > now() - interval '1 hour'
"""

#: The starts of every source in the rolling hour, for :data:`START_ALERT`
#: and :data:`START_CEILING`.
_START_ALL_COUNT_SQL = """
SELECT count(*) FROM connector_pairing
 WHERE kind = 'pairing'
   AND created_at > now() - make_interval(secs => CAST(:start_window AS double precision))
"""

#: When the count of all sources falls under the ceiling again: the start
#: that leaves the window last of the ones over it. Under the global lock no
#: start comes between the count and this read.
_START_CEILING_RETRY_SQL = """
SELECT GREATEST(CAST(CEIL(EXTRACT(EPOCH FROM
           created_at + make_interval(secs => CAST(:start_window AS double precision))
           - now())) AS integer), 1)
  FROM connector_pairing
 WHERE kind = 'pairing'
   AND created_at > now() - make_interval(secs => CAST(:start_window AS double precision))
 ORDER BY created_at
 OFFSET CAST(:over AS integer) LIMIT 1
"""

_START_SQL = """
INSERT INTO connector_pairing (
    kind, device_code_hash, user_code_hash, connector_kind, machine,
    program_version, typed_domain, source_addr, source_key, expires_at,
    interval_s
) VALUES (
    'pairing', :device_hash, :user_hash, :kind, :machine, :version, :domain,
    :source_addr, :source_key,
    now() + make_interval(secs => CAST(:ttl_s AS double precision)), :interval_s
)
ON CONFLICT DO NOTHING
RETURNING id
"""

_SWEEP_SQL = """
DELETE FROM connector_pairing
 WHERE id IN (
     SELECT id FROM connector_pairing
      WHERE created_at < now() - make_interval(secs => CAST(:age_s AS double precision))
      ORDER BY created_at
      LIMIT CAST(:batch AS integer)
      FOR UPDATE SKIP LOCKED)
RETURNING 1
"""

#: The org of an approved record, read with no lock, so the poll can take the
#: form lock of that org before the row lock.
_POLL_ORG_SQL = """
SELECT organization_id FROM connector_pairing
 WHERE kind = 'pairing' AND device_code_hash = :device_hash
"""

_POLL_READ_SQL = """
SELECT id, organization_id, connection_id, approved_at, claimed_at,
       expires_at > now() AS live,
       now() < COALESCE(last_polled_at, created_at)
               + make_interval(secs => GREATEST(interval_s - 1, 0)) AS too_soon
  FROM connector_pairing
 WHERE kind = 'pairing' AND device_code_hash = :device_hash
 FOR UPDATE
"""

_POLL_SLOW_SQL = """
UPDATE connector_pairing
   SET interval_s = LEAST(interval_s + CAST(:step AS integer), CAST(:max AS integer)), last_polled_at = now()
 WHERE id = CAST(:id AS uuid)
"""

_POLL_TOUCH_SQL = """
UPDATE connector_pairing SET last_polled_at = now() WHERE id = CAST(:id AS uuid)
"""

_CLAIM_SQL = """
UPDATE connector_pairing
   SET claimed_at = now(), last_polled_at = now()
 WHERE id = CAST(:id AS uuid)
   AND kind = 'pairing'
   AND claimed_at IS NULL
   AND approved_at IS NOT NULL
   AND connection_id IS NOT NULL
   AND expires_at > now()
RETURNING organization_id, connection_id
"""

_MINT_SQL = """
INSERT INTO connector_link_credential (credential_hash, organization_id, connection_id, pairing_id)
VALUES (:hash, CAST(:org AS uuid), CAST(:connection_id AS uuid), CAST(:pairing_id AS uuid))
RETURNING id
"""

#: ``organization`` is the control-plane tenant list, and it has no row
#: security. The statement names the org of the claimed row.
_COMPANY_SQL = """
SELECT COALESCE(NULLIF(btrim(display_name), ''), slug) AS name
  FROM organization WHERE id = CAST(:org AS uuid)
"""

_ORG_DOMAIN_SQL = "SELECT domain FROM organization WHERE id = CAST(:org AS uuid)"

_REVOKE_CONNECTION_SQL = """
UPDATE connector_link_credential
   SET revoked_at = now(), revoked_reason = :reason
 WHERE organization_id = CAST(:org AS uuid)
   AND connection_id = CAST(:connection_id AS uuid)
   AND revoked_at IS NULL
RETURNING id
"""

_REVOKE_ONE_SQL = """
UPDATE connector_link_credential
   SET revoked_at = now(), revoked_reason = :reason
 WHERE credential_hash = :hash AND revoked_at IS NULL
RETURNING id, organization_id, connection_id
"""

_LOOKUP_SQL = """
SELECT id, organization_id, connection_id
  FROM connector_link_credential
 WHERE credential_hash = :hash
   AND revoked_at IS NULL
   AND COALESCE(last_used_at, created_at) > now() - make_interval(days => CAST(:idle_days AS integer))
"""

#: The idle clock of a credential (LNK-3 audit D10). The door calls it at
#: most once an hour, and the WHERE holds the same hour, so a second process
#: that calls it in the same hour changes no row.
_TOUCH_SQL = """
UPDATE connector_link_credential
   SET last_used_at = now()
 WHERE id = CAST(:id AS uuid)
   AND revoked_at IS NULL
   AND (last_used_at IS NULL
        OR last_used_at < now() - make_interval(secs => CAST(:every_s AS double precision)))
RETURNING id
"""

#: The registry row of a credential, read AFTER the bind, by its id AND the
#: org of the credential row. It names no blob column. This module is the
#: one reader of the registry outside ``connections/store.py``, and it reads
#: these three plain values only (``test_crm_connection_scan.py``).
_LINK_ROW_SQL = """
SELECT provider, status, provider_meta ->> 'transport' AS transport
  FROM integration_connections
 WHERE id = CAST(:connection_id AS uuid) AND organization_id = CAST(:org AS uuid)
"""

#: The live credential of one connection of one org, for the row write of
#: LNK-3b (D9): the time of the claim that minted it. The same idle rule as
#: :data:`_LOOKUP_SQL`. It runs in the caller's ``tenant_session(org)``.
_LIVE_CREDENTIAL_SQL = """
SELECT created_at
  FROM connector_link_credential
 WHERE organization_id = CAST(:org AS uuid)
   AND connection_id = CAST(:connection_id AS uuid)
   AND revoked_at IS NULL
   AND COALESCE(last_used_at, created_at) > now() - make_interval(days => CAST(:idle_days AS integer))
 ORDER BY created_at DESC
 LIMIT 1
"""

#: The wrong codes that count toward the pause of every org: the newest
#: :data:`ORG_PAUSE_SHARE` of each org in the rolling 60 minutes. So the count
#: is the sum over the orgs of min(misses of the org, share). An older miss of
#: an org over its share leaves the window before its newer ones, so it never
#: changes the count. Thus the end of a pause reads from this set only.
_CAPPED_MISSES_CTE = """
capped AS (
    SELECT m.created_at
      FROM (SELECT created_at, organization_id,
                   row_number() OVER (PARTITION BY organization_id
                                      ORDER BY created_at DESC) AS org_rn
              FROM connector_pairing
             WHERE kind = 'miss'
               AND created_at > now() - make_interval(secs => CAST(:pause_window AS double precision))
           ) AS m
     WHERE m.org_rn <= CAST(:org_share AS integer)
)"""

_GATE_SQL = f"""
WITH {_CAPPED_MISSES_CTE}
SELECT
    (SELECT count(*) FROM capped) AS all_misses,
    (SELECT count(*) FROM connector_pairing
      WHERE kind = 'miss' AND organization_id = CAST(:org AS uuid)
        AND created_at > now() - make_interval(secs => CAST(:miss_window AS double precision))) AS org_misses,
    (SELECT CAST(CEIL(EXTRACT(EPOCH FROM
                min(created_at) + make_interval(secs => CAST(:miss_window AS double precision)) - now())) AS integer)
       FROM connector_pairing
      WHERE kind = 'miss' AND organization_id = CAST(:org AS uuid)
        AND created_at > now() - make_interval(secs => CAST(:miss_window AS double precision))) AS org_retry,
    -- When the pause ends: the miss whose end of window takes the rolling
    -- count back to the limit. With n misses, that is the (n - limit)-th
    -- oldest one, 60 minutes after it. One statement reads it with the
    -- count, in one snapshot, so a miss between two reads cannot shorten it.
    (SELECT GREATEST(CAST(CEIL(EXTRACT(EPOCH FROM
                w.created_at + make_interval(secs => CAST(:pause_window AS double precision))
                - now())) AS integer), 1)
       FROM (SELECT created_at, row_number() OVER (ORDER BY created_at) AS rn,
                    count(*) OVER () AS n
               FROM capped
            ) AS w
      WHERE w.rn = w.n - CAST(:pause_limit AS integer)) AS pause_retry,
    -- LCJ-10: the pause takes only an org with a miss in the same 60
    -- minutes. The count of its misses, and when its newest miss leaves
    -- the window. The aggregate gives one row also for an org with none.
    op.misses AS org_pause_misses,
    CAST(CEIL(EXTRACT(EPOCH FROM
        op.newest + make_interval(secs => CAST(:pause_window AS double precision))
        - now())) AS integer) AS org_pause_retry
  FROM (SELECT count(*) AS misses, max(created_at) AS newest
          FROM connector_pairing
         WHERE kind = 'miss' AND organization_id = CAST(:org AS uuid)
           AND created_at > now() - make_interval(secs => CAST(:pause_window AS double precision))
       ) AS op
"""

#: The capped count of every org, and the misses of *org* in the same 60
#: minutes. A new miss of *org* adds one to the capped count only when *org*
#: has fewer than :data:`ORG_PAUSE_SHARE`.
_MISS_COUNT_SQL = f"""
WITH {_CAPPED_MISSES_CTE}
SELECT
    (SELECT count(*) FROM capped) AS all_misses,
    (SELECT count(*) FROM connector_pairing
      WHERE kind = 'miss' AND organization_id = CAST(:org AS uuid)
        AND created_at > now() - make_interval(secs => CAST(:pause_window AS double precision))) AS org_misses
"""

_MISS_SQL = """
INSERT INTO connector_pairing (kind, organization_id) VALUES ('miss', CAST(:org AS uuid))
"""

_PENDING_COLUMNS = """id, connector_kind, machine, program_version, typed_domain,
       source_addr, created_at, expires_at"""

_FIND_PENDING_SQL = f"""
SELECT {_PENDING_COLUMNS}
  FROM connector_pairing
 WHERE kind = 'pairing'
   AND user_code_hash = ANY(CAST(:hashes AS text[]))
   AND approved_at IS NULL
   AND expires_at > now()
"""

_APPROVE_SQL = """
UPDATE connector_pairing
   SET approved_at = now(), organization_id = CAST(:org AS uuid)
 WHERE id = CAST(:id AS uuid)
   AND kind = 'pairing'
   AND user_code_hash = ANY(CAST(:hashes AS text[]))
   AND approved_at IS NULL
   AND expires_at > now()
RETURNING id
"""

_EXPIRE_SIBLINGS_SQL = """
UPDATE connector_pairing
   SET expires_at = LEAST(expires_at, now())
 WHERE organization_id = CAST(:org AS uuid)
   AND connection_id = CAST(:connection_id AS uuid)
   AND kind = 'pairing'
   AND claimed_at IS NULL
   AND id <> CAST(:keep AS uuid)
   AND expires_at > now()
RETURNING id
"""

_ATTACH_SQL = """
UPDATE connector_pairing
   SET connection_id = CAST(:connection_id AS uuid)
 WHERE id = CAST(:id AS uuid)
   AND organization_id = CAST(:org AS uuid)
   AND approved_at IS NOT NULL
   AND claimed_at IS NULL
RETURNING id
"""


async def _exec(session: Any, sql: str, params: Mapping[str, Any] | None = None) -> Any:
    from sqlalchemy import text

    return await session.execute(text(sql), dict(params or {}))


# ── Start, poll and sweep (the edge, no tenant) ─────────────────────────────


async def sweep() -> int:
    """Delete up to :data:`SWEEP_BATCH` rows older than 2 hours. Each start
    calls it. A row that another transaction holds stays for the next run.
    The count of rows deleted."""

    async def _work(session: Any) -> Any:
        return (await _exec(session, _SWEEP_SQL,
                            {"age_s": SWEEP_AGE_S, "batch": SWEEP_BATCH})).all()

    rows = await agent_tokens._run(_work)
    if rows:
        _log.info("connector_pair.swept", count=len(rows))
    return len(rows)


async def start(fields: StartFields, client_addr: str | None) -> Started | None:
    """Write one pending record, and give its two codes once.

    ``None`` when the source already started :data:`START_LIMIT` pairings in
    the last hour. Raises :class:`StartCeiling` when all sources started
    :data:`START_CEILING`. The count runs under an advisory lock of the
    source, so 20 starts at once give exactly 10. The count of all sources
    runs under one global lock, taken after the lock of the source. Each
    start that takes that count to :data:`START_ALERT` or more, also a
    refused one, writes the ERROR line ``connector_pair.start_ceiling``.
    One process writes it at most once in 10 minutes. It reads
    no ``organization`` row, and its answer has one shape for every domain
    (rule h). Raises :class:`PairingUnavailable` when no signing key is usable.
    """
    source_addr, source_key = source_of(client_addr)
    if agent_signing.signing_key() is None:
        raise PairingUnavailable("no usable signing key")
    alert_starts: int | None = None
    ceiling_retry: int | None = None

    async def _work(session: Any) -> Any:
        nonlocal alert_starts, ceiling_retry
        alert_starts = None
        ceiling_retry = None
        await _exec(session, _LOCK_SQL, {"key": f"connector-pair-start:{source_key}"})
        used = (await _exec(session, _START_COUNT_SQL, {"source_key": source_key})).scalar_one()
        if int(used) >= START_LIMIT:
            return None
        await _exec(session, _LOCK_SQL, {"key": "connector-pair-start-all"})
        every = int((await _exec(session, _START_ALL_COUNT_SQL,
                                 {"start_window": START_WINDOW_S})).scalar_one())
        if every >= START_CEILING:
            retry = (await _exec(session, _START_CEILING_RETRY_SQL, {
                "start_window": START_WINDOW_S, "over": every - START_CEILING,
            })).scalar_one_or_none()
            ceiling_retry = int(retry or 1)
            alert_starts = every
            return None
        if every + 1 >= START_ALERT:
            alert_starts = every + 1
        for _ in range(3):
            device_code = secrets.token_urlsafe(32)
            user_code = new_user_code()
            row = (await _exec(session, _START_SQL, {
                "device_hash": agent_tokens.hash_token(device_code),
                "user_hash": _insert_hash(user_code),
                "kind": fields.kind, "machine": fields.machine, "version": fields.version,
                "domain": fields.domain, "source_addr": source_addr,
                "source_key": source_key, "ttl_s": EXPIRES_IN_S, "interval_s": INTERVAL_S,
            })).one_or_none()
            if row is not None:
                return Started(device_code=device_code, user_code=user_code,
                               expires_in=EXPIRES_IN_S, interval=INTERVAL_S,
                               pairing_id=str(row.id))
        raise RuntimeError("no free code after three tries")

    started = await agent_tokens._run(_work)
    if alert_starts is not None:
        _ceiling_alert(alert_starts, refused=ceiling_retry is not None)
    if started is None:
        _log.info("connector_pair.start_limited", ceiling=ceiling_retry is not None)
        if ceiling_retry is not None:
            raise StartCeiling(ceiling_retry)
        return None
    _log.info("connector_pair.started", pairing=started.pairing_id, kind=fields.kind)
    try:
        await sweep()
    except Exception as exc:  # the sweep never fails a start
        _log.warning("connector_pair.sweep_failed", error=type(exc).__name__)
    return started


async def poll(device_code: object) -> Paired | str:
    """The pairing, or :data:`PENDING`, :data:`SLOW_DOWN` or :data:`EXPIRED`.

    One answer, :data:`EXPIRED`, covers an unknown, an expired and a claimed
    device code alike. The row is read with ``FOR UPDATE``, so polls of one
    code queue. The first poll after the approval claims the row with one
    conditional UPDATE, revokes any live credential of the connection, and
    mints the new one in the same transaction. A poll sooner than
    ``interval_s - 1`` seconds after the last one gets :data:`SLOW_DOWN`, and
    its interval grows by :data:`INTERVAL_STEP_S`.

    ⚠️ **The lock order.** A claim inserts a credential, and the foreign key
    of that insert takes a key-share lock of the registry row. An approval
    of the same connection holds that row ``FOR UPDATE`` and then expires
    the other records of the connection, and ``mcp.remove`` deletes them by
    cascade. So a poll of an approved record takes the form lock of its org
    (:func:`lock_org`) BEFORE the row lock, as both of those do. A record
    that turned approved between the two reads answers :data:`PENDING`
    once, and the next poll claims it under the form lock.
    """
    if not isinstance(device_code, str) or DEVICE_CODE_PATTERN.fullmatch(device_code) is None:
        return EXPIRED
    digest = agent_tokens.hash_token(device_code)

    async def _work(session: Any) -> Any:
        org_of = (await _exec(session, _POLL_ORG_SQL, {"device_hash": digest})).scalar_one_or_none()
        locked_org = str(org_of) if org_of is not None else None
        if locked_org is not None:
            await lock_org(session, locked_org)
        row = (await _exec(session, _POLL_READ_SQL, {"device_hash": digest})).one_or_none()
        if row is None or not row.live or row.claimed_at is not None:
            return EXPIRED, None
        pairing_id = str(row.id)
        if row.too_soon:
            await _exec(session, _POLL_SLOW_SQL, {
                "id": pairing_id, "step": INTERVAL_STEP_S, "max": INTERVAL_MAX_S})
            return SLOW_DOWN, pairing_id
        if (row.approved_at is None or row.connection_id is None
                or str(row.organization_id) != locked_org):
            await _exec(session, _POLL_TOUCH_SQL, {"id": pairing_id})
            return PENDING, pairing_id
        claimed = (await _exec(session, _CLAIM_SQL, {"id": pairing_id})).one_or_none()
        if claimed is None:
            return EXPIRED, pairing_id
        org = str(claimed.organization_id)
        connection_id = str(claimed.connection_id)
        await _exec(session, _REVOKE_CONNECTION_SQL, {
            "org": org, "connection_id": connection_id, "reason": REVOKE_REPLACED})
        raw = CREDENTIAL_PREFIX + secrets.token_urlsafe(32)
        await _exec(session, _MINT_SQL, {
            "hash": agent_tokens.hash_token(raw), "org": org,
            "connection_id": connection_id, "pairing_id": pairing_id})
        company = (await _exec(session, _COMPANY_SQL, {"org": org})).scalar_one_or_none()
        return Paired(credential=raw, connector_id=connection_id,
                      company_name=str(company or "")), pairing_id

    answer, pairing_id = await agent_tokens._run(_work)
    if isinstance(answer, Paired):
        _log.info("connector_pair.claimed", pairing=pairing_id, connection=answer.connector_id)
    else:
        _log.info("connector_pair.polled", pairing=pairing_id, answer=answer)
    return answer


# ── The link credential (the door, no tenant) ───────────────────────────────


async def lookup_link_credential(raw: object) -> LinkCredential | None:
    """The live link credential of *raw* and its connection, or ``None``.

    It refuses a value with the wrong shape before any read. The first read
    finds the credential by its hash, with no tenant bound. Then it binds the
    org of that row and reads the registry row by its id AND that org.
    ``None`` covers an unknown, a revoked and an idle credential (no use for
    :data:`IDLE_DAYS` days), a missing row, a row that is not a ``link``
    row, and a row with the status ``disconnected``. A failed read raises,
    so the door can tell an outage from a refusal.
    """
    if not well_formed_credential(raw):
        return None
    digest = agent_tokens.hash_token(str(raw))

    async def _work(session: Any) -> Any:
        row = (await _exec(session, _LOOKUP_SQL,
                           {"hash": digest, "idle_days": IDLE_DAYS})).one_or_none()
        if row is None:
            return None
        org = str(row.organization_id)
        await agent_tokens._bind(session, org)
        conn = (await _exec(session, _LINK_ROW_SQL, {
            "connection_id": str(row.connection_id), "org": org})).one_or_none()
        return row, conn

    found = await agent_tokens._run(_work)
    if found is None:
        return None
    row, conn = found
    if conn is None:
        return None
    provider = str(conn.provider or "")
    transport = str(conn.transport or "").strip().lower()
    if not provider.startswith("mcp:") or transport != "link" or conn.status == "disconnected":
        return None
    return LinkCredential(
        credential_id=str(row.id), organization_id=str(row.organization_id),
        connection_id=str(row.connection_id), name=provider[len("mcp:"):],
        status=str(conn.status))


async def touch_link_credential(credential_id: str, *, every_s: int = 3600) -> bool:
    """Write ``last_used_at`` of one live credential, unless the column is
    younger than *every_s*. ``True`` when a row changed (LNK-3 audit D10).

    The 90-day idle end of :func:`lookup_link_credential` reads this column.
    The door passes the id of the credential row that its lookup found.
    """

    async def _work(session: Any) -> Any:
        return (await _exec(session, _TOUCH_SQL,
                            {"id": str(credential_id), "every_s": int(every_s)})).one_or_none()

    return (await agent_tokens._run(_work)) is not None


async def revoke_link(raw: object, *, reason: str) -> RevokedLink | None:
    """End one live credential by its raw value. Give the ids of the row that
    changed, or ``None``. An unknown or badly shaped value changes nothing
    (RFC 7009).

    The door uses the org and the connection of the result to delete the
    health key of that connection (LNK-4b part a). Both come from the row,
    never from the request (R5).
    """
    why = _reason(reason)
    if not well_formed_credential(raw):
        return None
    digest = agent_tokens.hash_token(str(raw))

    async def _work(session: Any) -> Any:
        return (await _exec(session, _REVOKE_ONE_SQL, {"hash": digest, "reason": why})).one_or_none()

    row = await agent_tokens._run(_work)
    if row is None:
        return None
    _log.info("connector_link.revoked", connection=str(row.connection_id), reason=why)
    return RevokedLink(credential_id=str(row.id), organization_id=str(row.organization_id),
                       connection_id=str(row.connection_id))


async def revoke_link_credential(raw: object, *, reason: str) -> bool:
    """End one live credential by its raw value. ``True`` when a row changed.
    An unknown or badly shaped value changes nothing (RFC 7009). The bool
    form of :func:`revoke_link`."""
    return (await revoke_link(raw, reason=reason)) is not None


async def revoke_connection_credentials(db: Any, org: str, connection_id: str, *,
                                        reason: str) -> int:
    """End each live credential of one connection of *org*, in the caller's
    session *db*. The count of rows that changed."""
    why = _reason(reason)
    rows = (await _exec(db, _REVOKE_CONNECTION_SQL, {
        "org": str(org), "connection_id": str(connection_id), "reason": why})).all()
    if rows:
        _log.info("connector_link.revoked", connection=str(connection_id), reason=why,
                  count=len(rows))
    return len(rows)


async def live_credential_at(db: Any, org: str, connection_id: str) -> datetime | None:
    """The claim time of the live credential of one connection of *org*, in
    the caller's session *db*, or ``None`` when no live credential exists.

    LNK-3b reads it before the row write of D9 (§3.8.6). A connection whose
    credential the program revoked, an admin replaced or the idle clock ended
    has none. A health key older than the claim belongs to a credential before
    it, so the caller compares the two.
    """
    row = (await _exec(db, _LIVE_CREDENTIAL_SQL, {
        "org": str(org), "connection_id": str(connection_id),
        "idle_days": IDLE_DAYS})).one_or_none()
    return None if row is None else row.created_at


# ── The approve form (the gateway, in the admin's tenant session) ───────────


async def lock_org(db: Any, org: str) -> None:
    """Take the advisory lock of the approve form of *org*, to the end of the
    transaction. The lookup and the approve take it first, so the count of
    misses and the try of a code never interleave. A claiming :func:`poll`
    and ``mcp.remove`` take it first too, so the lock order of the pairing
    records, the registry row and the credentials stays one order."""
    await _exec(db, _LOCK_SQL, {"key": f"connector-pair-org:{str(org).strip().lower()}"})


async def gate(db: Any, org: str) -> Gate | None:
    """The refusal of the form for *org*, or ``None``. Call it under
    :func:`lock_org`, before any code is tried.

    More than :data:`PAUSE_LIMIT` wrong codes of every org in the rolling 60
    minutes pause the form, but only for an org with 1 or more wrong codes in
    the same 60 minutes (LCJ-10). An org with none passes, so a guesser in
    other orgs cannot shut it out. Each org counts at most
    :data:`ORG_PAUSE_SHARE` of them toward that count. The pause of *org* ends
    at the earlier of two times: when the capped count of every org is
    :data:`PAUSE_LIMIT` or less again, and when the newest miss of *org* is 60
    minutes old. ``retry_after`` says when. :data:`MISS_LIMIT` wrong codes of
    *org* in 15 minutes lock it, until the oldest one is 15 minutes old.
    """
    row = (await _exec(db, _GATE_SQL, {
        "org": str(org), "pause_window": PAUSE_WINDOW_S, "miss_window": MISS_WINDOW_S,
        "pause_limit": PAUSE_LIMIT, "org_share": ORG_PAUSE_SHARE,
    })).one()
    if int(row.all_misses) > PAUSE_LIMIT and int(row.org_pause_misses or 0) > 0:
        ends = [int(v) for v in (row.pause_retry, row.org_pause_retry) if v is not None]
        return Gate(PAUSED, max(min(ends, default=1), 1))
    if int(row.org_misses) >= MISS_LIMIT:
        return Gate(LOCKED, max(int(row.org_retry or 1), 1))
    return None


async def record_miss(db: Any, org: str) -> None:
    """Write one wrong code of *org*. The caller commits it, also when the
    request ends in a refusal. The miss that takes the capped count of every
    org past :data:`PAUSE_LIMIT` writes one ERROR line, ``connector_pair.paused``.
    A miss of an org that already has :data:`ORG_PAUSE_SHARE` adds nothing to
    that count, so it never crosses. The count runs under a global advisory
    lock, so only one miss crosses. The line counts every org. :func:`gate`
    then pauses only an org with a miss in the window (LCJ-10)."""
    await _exec(db, _LOCK_SQL, {"key": "connector-pair-misses"})
    row = (await _exec(db, _MISS_COUNT_SQL, {
        "org": str(org), "pause_window": PAUSE_WINDOW_S, "org_share": ORG_PAUSE_SHARE,
    })).one()
    before = int(row.all_misses)
    await _exec(db, _MISS_SQL, {"org": str(org)})
    if before == PAUSE_LIMIT and int(row.org_misses) < ORG_PAUSE_SHARE:
        _log.error("connector_pair.paused", misses=before + 1, window_s=PAUSE_WINDOW_S)


async def find_pending(db: Any, code: str) -> Pending | None:
    """The live, unapproved record of the normalised *code*, locked with
    ``FOR UPDATE`` to the end of the transaction, or ``None``. It looks the
    code up under the current and the previous key."""
    hashes = user_code_hashes(code)
    if not hashes:
        raise PairingUnavailable("no usable signing key")
    row = (await _exec(db, _FIND_PENDING_SQL + " FOR UPDATE", {"hashes": hashes})).one_or_none()
    if row is None:
        return None
    return Pending(
        id=str(row.id), kind=str(row.connector_kind), machine=str(row.machine),
        version=str(row.program_version), domain=str(row.typed_domain),
        source_addr=str(row.source_addr), started_at=row.created_at,
        expires_at=row.expires_at)


async def approve(db: Any, org: str, pending: Pending, code: str) -> bool:
    """Take the record for *org* with one conditional UPDATE (rule k).
    ``False`` when another approval took it first, or it expired."""
    row = (await _exec(db, _APPROVE_SQL, {
        "id": pending.id, "org": str(org), "hashes": user_code_hashes(code),
    })).one_or_none()
    return row is not None


async def attach_connection(db: Any, org: str, pending_id: str, connection_id: str) -> int:
    """Expire each other unclaimed record of the connection, then name the
    connection on the approved record. The count of records expired."""
    expired = (await _exec(db, _EXPIRE_SIBLINGS_SQL, {
        "org": str(org), "connection_id": str(connection_id), "keep": pending_id,
    })).all()
    attached = (await _exec(db, _ATTACH_SQL, {
        "org": str(org), "id": pending_id, "connection_id": str(connection_id),
    })).one_or_none()
    if attached is None:
        raise RuntimeError("the approved pairing was not attached")
    return len(expired)


async def org_domain(db: Any, org: str) -> str:
    """The ``organization.domain`` of *org*, normalised, or an empty text."""
    value = (await _exec(db, _ORG_DOMAIN_SQL, {"org": str(org)})).scalar_one_or_none()
    return normalise_domain(value)


def domain_matches(typed: str, stored: str) -> bool:
    """True when the typed domain equals the org's domain. An org with no
    domain never matches, so the admin confirms again."""
    return bool(stored) and normalise_domain(typed) == normalise_domain(stored)


__all__ = [
    "BC_KIND",
    "CONNECTOR_KINDS",
    "DATA_NOTICE_VERSION",
    "EXPIRED",
    "LOCKED",
    "PAUSED",
    "PENDING",
    "REVOKE_ADMIN",
    "REVOKE_PROGRAM",
    "REVOKE_REASONS",
    "REVOKE_REPLACED",
    "SLOW_DOWN",
    "Gate",
    "LinkCredential",
    "Paired",
    "PairingUnavailable",
    "Pending",
    "RevokedLink",
    "StartCeiling",
    "StartFields",
    "Started",
    "approve",
    "attach_connection",
    "bc_connector_allowed",
    "check_start",
    "connector_kind_allowed",
    "domain_matches",
    "find_pending",
    "gate",
    "link_connector_allowed",
    "link_connector_any",
    "live_credential_at",
    "lock_org",
    "lookup_link_credential",
    "normalise_domain",
    "normalise_user_code",
    "org_domain",
    "poll",
    "record_miss",
    "revoke_connection_credentials",
    "revoke_link",
    "revoke_link_credential",
    "source_of",
    "start",
    "sweep",
    "touch_link_credential",
    "user_code_hashes",
    "well_formed_credential",
]
