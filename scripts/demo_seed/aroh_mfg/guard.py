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

LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})
STACK_NAME = "aroh-app-test"
SEED_ORG_SLUGS = ("default", "northwind-demo")
REAL_ORG_DOMAINS = ("dewin.in", "fracktal.in", "metorite.com")
PROD_HOST_SUFFIXES = ("aroh.si", "metorite.com")

DEFAULT_DSN = "postgresql://acb:acb@127.0.0.1:5436/acb_tenant"
DEFAULT_GATEWAY = "http://127.0.0.1:8011"


class GuardRefused(RuntimeError):
    """The target is not a safe demo stack. Nothing was written."""


def _host(url: str) -> str | None:
    return urlparse(url.replace("postgresql+psycopg", "postgresql")).hostname


# ── 1. Loopback ──────────────────────────────────────────────────────────

def check_loopback(env: Mapping[str, str], local: bool = False) -> None:
    dsn = env.get("DEMO_DATABASE_URL", DEFAULT_DSN)
    gateway = env.get("DEMO_GATEWAY_URL", DEFAULT_GATEWAY)
    for what, url in (("database", dsn), ("gateway", gateway)):
        host = _host(url)
        # The seed_demo.py exception: inside the dev container (task 5638) the
        # host's Docker publishes the database. Only for a --local run.
        container = (local and env.get("DEV_UP_IN_CONTAINER") == "1"
                     and host == "host.docker.internal")
        if host not in LOOPBACK and not container:
            raise GuardRefused(f"the {what} URL is not on loopback ({host})")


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
    """The host names in a URL-like value: each ``scheme://host`` part, or the
    whole value when it is a bare host name. An email address is not a URL."""
    hosts = []
    for part in re.split(r"[\s,;]+", value.strip()):
        if "://" in part:
            h = _host(part)
            if h:
                hosts.append(h.lower())
        elif _HOSTNAME.match(part):
            hosts.append(part.lower().rstrip("."))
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
