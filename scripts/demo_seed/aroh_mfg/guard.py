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
6. No URL-like environment value names ``aroh.si`` or ``metorite.com``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlparse

STACK_NAME = "aroh-app-test"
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
    return [h.strip() for h in value.split(",")]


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


def check_loopback(env: Mapping[str, str], local: bool = False) -> None:
    """``local`` is accepted for one call shape. It widens nothing here."""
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

def check_stack(env: Mapping[str, str], local: bool = False) -> None:
    if local:
        return
    got = env.get("AROH_DEMO_STACK", "")
    if got != STACK_NAME:
        raise GuardRefused(
            f"AROH_DEMO_STACK is {got!r}, not {STACK_NAME!r} "
            "(use --local for a dev_up stack)")


# ── 3. Not production ────────────────────────────────────────────────────

def fetch_health(gateway_url: str) -> dict[str, Any]:
    import httpx

    r = httpx.get(gateway_url.rstrip("/") + "/health", timeout=10)
    r.raise_for_status()
    return r.json()


def check_gateway_env(env: Mapping[str, str],
                      health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    if env.get("ACB_ENV", "").strip().lower() == "prod":
        raise GuardRefused("ACB_ENV is prod")
    gateway = env.get("DEMO_GATEWAY_URL", DEFAULT_GATEWAY)
    try:
        body = health(gateway)
    except Exception as exc:
        raise GuardRefused(f"cannot read the gateway /health: {exc}") from exc
    name = str((body or {}).get("env") or "").strip().lower()
    if not name:
        raise GuardRefused("the gateway /health names no env")
    if name == "prod":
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

def check_no_real_domains(conn: Any) -> None:
    rows = conn.execute(
        "SELECT slug, lower(coalesce(domain, '')) FROM organization"
    ).fetchall()
    for slug, domain in rows:
        domain = domain.strip().rstrip(".")
        for real in REAL_ORG_DOMAINS:
            if domain == real or domain.endswith("." + real):
                raise GuardRefused(
                    f"organization {slug!r} has the real domain {domain!r}")


# ── 6. No production URL in the environment ──────────────────────────────

_HOSTNAME = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+\.?$", re.IGNORECASE)


def _url_hosts(value: str) -> list[str]:
    """The host names in a URL-like value.

    A part is ``scheme://host...``, ``//host...`` or a scheme-less
    ``host[:port][/path]``. A plain email address (``user@host``, no scheme)
    is not a URL, so it is skipped.
    """
    hosts = []
    for part in re.split(r"[\s,;]+", value.strip()):
        if not part:
            continue
        if "://" in part or part.startswith("//"):
            h = _host(part)
        elif "@" in part:
            continue
        else:
            h = _host("//" + part)
            if h and not _HOSTNAME.match(h):
                h = None
        if h:
            hosts.append(h.lower().rstrip("."))
    return hosts


def check_env_urls(env: Mapping[str, str]) -> None:
    for name, value in env.items():
        for host in _url_hosts(str(value)):
            for prod in PROD_HOST_SUFFIXES:
                if host == prod or host.endswith("." + prod):
                    raise GuardRefused(f"env {name} names the production host {host}")


# ── All of them ──────────────────────────────────────────────────────────

def check_env(env: Mapping[str, str], local: bool = False,
              health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    """The checks that need no database. Run them BEFORE connecting."""
    check_loopback(env, local)
    check_stack(env, local)
    check_env_urls(env)
    check_gateway_env(env, health)


def check_db(conn: Any) -> None:
    check_seed_orgs(conn)
    check_no_real_domains(conn)


def check(env: Mapping[str, str], conn: Any, local: bool = False,
          health: Callable[[str], Mapping[str, Any]] = fetch_health) -> None:
    """Raise GuardRefused unless every check holds."""
    check_env(env, local, health)
    check_db(conn)
