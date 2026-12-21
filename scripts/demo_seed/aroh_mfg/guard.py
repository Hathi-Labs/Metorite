"""The fail-closed guard of the Aroh manufacturing demo seed.

The seed writes a made-up company, and a real person (the OWNER) as its owner.
It must never reach production. ``check`` raises ``GuardRefused`` unless every
check below holds. Each check is its own function, so a test can hit each one.

1. The database DSN and the gateway URL are on loopback.
2. ``AROH_DEMO_STACK`` is ``aroh-app-test``, or ``local=True`` (``--local``,
   a ``scripts/dev_up.sh`` stack).
3. The gateway does not run as ``prod``: its ``/health`` names its ``ACB_ENV``,
   and an ``ACB_ENV`` in the environment is not ``prod`` either.
4. The two seed organizations, slugs ``default`` and ``northwind-demo``, both
   exist. Production has no Northwind.
5. No organization has a real domain (``dewin.in``, ``fracktal.in``,
   ``metorite.com``).
6. No environment value names ``aroh.si`` or ``metorite.com``, and no value
   is over 64 KiB.
7. No HTTP proxy variable is set.

The production path (AROH-DEMO S11, task 6309). It opens only with an
explicit PAIR: ``AROH_DEMO_STACK=aroh-prod-1`` AND ``AROH_DEMO_PROD=aroh-prod-1``.
deploy.sh step 8e sets both only on its production path. With the pair:
check 3 accepts a gateway that runs as ``prod``, check 4 is skipped (production
has no Kite or Northwind), and check 5 allows exactly ONE other organization,
with the domain ``dewin.in``. Checks 1, 6 and 7 do not change. Half of the
pair, or ``AROH_DEMO_PROD`` with ``--local``, refuses.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import unquote, urlparse

STACK_NAME = "aroh-app-test"
#: The production VM (S11). Both halves of the pair must name it.
PROD_STACK_NAME = "aroh-prod-1"
PROD_KEY = "AROH_DEMO_PROD"
#: The one real organization that the production path accepts beside Kaveri.
PROD_ALLOWED_DOMAIN = "dewin.in"
SEED_ORG_SLUGS = ("default", "northwind-demo")
REAL_ORG_DOMAINS = ("dewin.in", "fracktal.in", "metorite.com")
PROD_HOST_SUFFIXES = ("aroh.si", "metorite.com")

DEFAULT_DSN = "postgresql://acb:acb@127.0.0.1:5436/acb_tenant"
DEFAULT_GATEWAY = "http://127.0.0.1:8011"


class GuardRefused(RuntimeError):
    """The target is not a safe demo stack. Nothing was written."""


def _host(url: str) -> str | None:
    try:
        return urlparse(url.replace("postgresql+psycopg", "postgresql")).hostname
    except ValueError:
        return None


# ── 1. Loopback ──────────────────────────────────────────────────────────
#
# An EXACT allow-list: every host is "127.0.0.1", "::1" ("[::1]" in a URL) or
# "localhost". Nothing else passes: no other 127.x address, no unix-socket
# path, no empty element (libpq reads it as the default socket), and no
# container host name. Both callers use TCP to 127.0.0.1: deploy/gcp/deploy.sh
# step 8b (a socat forward) and scripts/dev_up.sh (DB_HOST defaults to it).
#
# The database DSN goes through libpq's own parser, because a query parameter
# (`?host=`, `?hostaddr=`) overrides the netloc, and a `service` reads its host
# from a file this guard cannot see. libpq splits host and hostaddr on commas,
# so each element must pass. A DSN with no host refuses, because libpq then
# takes PGHOST or the default socket.

ALLOWED_HOSTS = frozenset({"127.0.0.1", "::1", "[::1]", "localhost"})
_ENV_HOST_KEYS = ("PGHOST", "PGHOSTADDR")


def is_loopback(host: str) -> bool:
    """True only for an exact allow-listed host (case-insensitive)."""
    return host.lower() in ALLOWED_HOSTS


def _elements(value: str) -> list[str]:
    """The comma-split elements, RAW: "localhost " is not "localhost"."""
    return value.split(",")


def _db_hosts(dsn: str) -> list[str]:
    from psycopg.conninfo import conninfo_to_dict

    try:
        params = conninfo_to_dict(dsn.replace("postgresql+psycopg://", "postgresql://"))
    except Exception as exc:
        raise GuardRefused(f"the database DSN does not parse: {exc}") from exc
    if "service" in params:
        raise GuardRefused("the database DSN names a service")
    hosts: list[str] = []
    for key in ("host", "hostaddr"):
        if key in params:
            hosts.extend(_elements(str(params[key])))
    if not hosts:
        raise GuardRefused("the database DSN names no host")
    return hosts


def check_loopback(env: Mapping[str, str]) -> None:
    if env.get("PGSERVICE"):
        raise GuardRefused("PGSERVICE is set")
    for key in _ENV_HOST_KEYS:
        value = env.get(key)
        if value:
            for h in _elements(value):
                if not is_loopback(h):
                    raise GuardRefused(f"{key} is not on loopback ({h or 'empty'})")
    for h in _db_hosts(env.get("DEMO_DATABASE_URL", DEFAULT_DSN)):
        if not is_loopback(h):
            raise GuardRefused(f"the database URL is not on loopback ({h or 'empty'})")
    gateway = _host(env.get("DEMO_GATEWAY_URL", DEFAULT_GATEWAY))
    if not gateway or not is_loopback(gateway):
        raise GuardRefused(f"the gateway URL is not on loopback ({gateway})")


# ── 2. The stack name ────────────────────────────────────────────────────

def is_prod(env: Mapping[str, str]) -> bool:
    """True only for the exact pair. ``check_stack`` refuses half of it."""
    return (env.get("AROH_DEMO_STACK") == PROD_STACK_NAME
            and env.get(PROD_KEY) == PROD_STACK_NAME)


def check_stack(env: Mapping[str, str], local: bool = False) -> None:
    got = env.get("AROH_DEMO_STACK", "")
    if PROD_KEY in env or got == PROD_STACK_NAME:
        # The production path: never with --local, and only as the exact pair.
        if local:
            raise GuardRefused(f"{PROD_KEY} is set with --local")
        if not is_prod(env):
            raise GuardRefused(
                f"AROH_DEMO_STACK is {got!r} and {PROD_KEY} is "
                f"{env.get(PROD_KEY, '')!r}: the production path needs both to be "
                f"{PROD_STACK_NAME!r}")
        return
    if local:
        return
    if got != STACK_NAME:
        raise GuardRefused(
            f"AROH_DEMO_STACK is {got!r}, not {STACK_NAME!r} "
            "(use --local for a dev_up stack)")


# ── 3. Not production ────────────────────────────────────────────────────

def fetch_health(gateway_url: str) -> dict[str, Any]:
    import httpx

    # trust_env=False: no HTTP_PROXY or ALL_PROXY can send this to another box.
    with httpx.Client(timeout=10, trust_env=False) as client:
        r = client.get(gateway_url.rstrip("/") + "/health")
        r.raise_for_status()
        return r.json()


def check_gateway_env(env: Mapping[str, str],
                      health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    """With the production pair (``is_prod``), the gateway may run as prod."""
    prod = is_prod(env)
    if not prod and env.get("ACB_ENV", "").strip().lower() == "prod":
        raise GuardRefused("ACB_ENV is prod")
    gateway = env.get("DEMO_GATEWAY_URL", DEFAULT_GATEWAY)
    try:
        body = health(gateway)
    except Exception as exc:
        raise GuardRefused(f"cannot read the gateway /health: {exc}") from exc
    name = str((body or {}).get("env") or "").strip().lower()
    if not name:
        raise GuardRefused("the gateway /health names no env")
    if name == "prod" and not prod:
        raise GuardRefused("the gateway runs as prod")


# ── 4. The seed organizations exist ──────────────────────────────────────

def check_seed_orgs(conn: Any) -> None:
    rows = conn.execute(
        "SELECT slug FROM organization WHERE slug = ANY(%s)", (list(SEED_ORG_SLUGS),)
    ).fetchall()
    have = {r[0] for r in rows}
    missing = [s for s in SEED_ORG_SLUGS if s not in have]
    if missing:
        raise GuardRefused(
            f"organization(s) {missing} missing: this is not a seeded demo stack")


# ── 5. No real organization ──────────────────────────────────────────────

def check_no_real_domains(conn: Any, prod: bool = False) -> None:
    """No real domain. On the production path: exactly the Dewin org.

    With ``prod``, the rows other than Kaveri (``world.ORG_ID``) must be
    exactly ONE organization, and its domain must be exactly ``dewin.in``.
    A second organization, a blank domain or another real domain refuses.
    """
    from . import world

    kaveri = str(world.ORG_ID)
    rows = conn.execute(
        "SELECT slug, lower(coalesce(domain, '')), id::text FROM organization"
    ).fetchall()
    others = [r for r in rows if len(r) < 3 or str(r[2]) != kaveri]
    if prod and len(others) != 1:
        raise GuardRefused(
            f"the production path needs exactly one other organization, "
            f"and there are {len(others)}")
    for row in (others if prod else rows):
        slug, domain = row[0], row[1].strip().rstrip(".")
        if prod:
            if domain != PROD_ALLOWED_DOMAIN:
                raise GuardRefused(
                    f"organization {slug!r} has the domain {domain!r}, "
                    f"not {PROD_ALLOWED_DOMAIN!r}")
            continue
        for real in REAL_ORG_DOMAINS:
            if domain == real or domain.endswith("." + real):
                raise GuardRefused(
                    f"organization {slug!r} has the real domain {domain!r}")


# ── 6. No production URL in the environment ──────────────────────────────
#
# Each value is normalised, then the WHOLE value is searched for a production
# host name, wherever it sits: in quotes, brackets, JSON, after "key=", with
# userinfo or with a broken scheme.
#
# Normalising: NFKC, then every format character (Unicode category Cf: soft
# hyphen, zero-width space, joiner and non-joiner, word joiner, BOM) is
# deleted, then the value is lower-cased and the ideographic dots map to ".".
# Then percent-decoding repeats until the value stops changing. A value that
# needs more than _MAX_DECODE_ROUNDS rounds refuses (fail closed).
#
# The scan reads each value in TWO forms, and refuses if either form names a
# production host. Form (a) deletes each Cf character, so "aro\u200bh.si"
# refuses. Form (b) puts a space in its place, so "x\u2060aroh.si" still
# refuses: in form (a) the "x" joins the suffix and the match fails.
#
# A value longer than MAX_ENV_VALUE_BYTES refuses before any scan.
#
# A value that is exactly one plain email address passes: a plain local part,
# "@", and a plain dotted host name. Anything else around it (";", ",", "\",
# ":", "/", a space) makes it a value to scan.
#
# _PROD_HOST is linear: each start position costs a fixed amount of work. It
# makes the same decision as the old "(?<![a-z0-9-])(?:[a-z0-9-]+\.)*suffix"
# pattern, because "." is not in [a-z0-9-]: the suffix matches exactly when the
# character before it is not a host character other than ".". The host name in
# the message is read back from the match position, at most _HOST_MAX chars.

MAX_ENV_VALUE_BYTES = 64 * 1024
_MAX_DECODE_ROUNDS = 5
_HOST_MAX = 253
_HOST_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789.-")

_IDEOGRAPHIC_DOTS = str.maketrans({"\u3002": ".", "\uff0e": ".", "\uff61": "."})
_PROD_HOST = re.compile(r"(?<![a-z0-9-])(?:aroh\.si|metorite\.com)(?!\.?[a-z0-9-])")
_ONE_EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+")


def _clean(value: str, cf: str) -> str:
    v = unicodedata.normalize("NFKC", value)
    v = "".join(cf if unicodedata.category(c) == "Cf" else c for c in v)
    return v.lower().translate(_IDEOGRAPHIC_DOTS)


def normalise(value: str, cf: str = "") -> str:
    """The value as the scan reads it, with each Cf character made ``cf``.

    Raises GuardRefused if the percent-decoding never settles.
    """
    v = _clean(value, cf)
    # One round more than the limit, to see that the value has settled.
    for _ in range(_MAX_DECODE_ROUNDS + 1):
        decoded = _clean(unquote(v), cf)
        if decoded == v:
            return v
        v = decoded
    raise GuardRefused(
        f"a value needs more than {_MAX_DECODE_ROUNDS} percent-decode rounds")


def _host_at(v: str, m: re.Match[str]) -> str:
    """The dotted host name that ends at the match, read back from its start."""
    start = m.start()
    floor = max(0, start - _HOST_MAX)
    while start > floor and v[start - 1] in _HOST_CHARS:
        start -= 1
    return v[start:m.end()].lstrip(".-") or m.group(0)


def prod_hosts(value: str) -> list[str]:
    """The production host names that a value names, after normalising it."""
    v = normalise(value)
    if _ONE_EMAIL.fullmatch(v.strip()):
        return []
    hosts = [_host_at(v, m) for m in _PROD_HOST.finditer(v)]
    spaced = normalise(value, " ")
    if spaced != v:
        hosts += [_host_at(spaced, m) for m in _PROD_HOST.finditer(spaced)]
    return hosts


def check_env_urls(env: Mapping[str, str]) -> None:
    for name, value in env.items():
        text = str(value)
        size = len(text.encode("utf-8", "surrogatepass"))
        if size > MAX_ENV_VALUE_BYTES:
            raise GuardRefused(
                f"env {name} is {size} bytes, over the {MAX_ENV_VALUE_BYTES}-byte limit")
        try:
            hosts = prod_hosts(text)
        except GuardRefused as exc:
            raise GuardRefused(f"env {name}: {exc}") from exc
        if hosts:
            raise GuardRefused(f"env {name} names the production host {hosts[0]}")


# ── 7. No HTTP proxy ─────────────────────────────────────────────────────

PROXY_KEYS = frozenset({"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"})


def check_no_proxy(env: Mapping[str, str]) -> None:
    """Refuse when a proxy variable is present, in any case, even when empty."""
    for name in env:
        if name.upper() in PROXY_KEYS:
            raise GuardRefused(f"env {name} is set: a proxy could reach another box")


# ── All of them ──────────────────────────────────────────────────────────

def check_env(env: Mapping[str, str], local: bool = False,
              health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    """The checks that need no database. Run them BEFORE connecting."""
    check_loopback(env)
    check_no_proxy(env)
    check_stack(env, local)
    check_env_urls(env)
    check_gateway_env(env, health)


def check_db(conn: Any, prod: bool = False) -> None:
    """``prod`` comes from ``is_prod(env)``, after ``check_env`` passed."""
    if not prod:
        check_seed_orgs(conn)
    check_no_real_domains(conn, prod)


def check(env: Mapping[str, str], conn: Any, local: bool = False,
          health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    """Raise GuardRefused unless every check holds."""
    check_env(env, local, health)
    check_db(conn, is_prod(env))
