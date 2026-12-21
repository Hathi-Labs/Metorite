"""The run context that every slice of the Aroh manufacturing demo receives.

``Ctx`` holds the database connection, the gateway client (acting as the
OWNER by default), the bound tenant and the date anchor. It uses the same
idioms as ``scripts/demo_seed/seed_demo.py``:

* the database: ``DEMO_DATABASE_URL`` through ``psycopg.connect(..., autocommit=True)``;
* the tenant: ``set_config('app.tenant_id', <org>, false)``, so FORCE ROW LEVEL
  SECURITY admits the writes (``seed_demo.bind``);
* the gateway: ``DEMO_GATEWAY_URL`` with the ``DEMO_GATEWAY_TOKEN`` Bearer and
  the ``X-User-Email`` / ``X-User-Role`` headers (``seed_demo.Api``).

Tests build a ``Ctx`` with fakes: pass any ``conn`` and ``api`` objects.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import world

IST = timezone(timedelta(hours=5, minutes=30))

DEFAULT_DSN = "postgresql://acb:acb@127.0.0.1:5436/acb_tenant"
DEFAULT_GATEWAY = "http://127.0.0.1:8011"
DEFAULT_TOKEN = "dev-local-token"


def dsn_from(env: Mapping[str, str]) -> str:
    return env.get("DEMO_DATABASE_URL", DEFAULT_DSN).replace(
        "postgresql+psycopg://", "postgresql://")


def gateway_from(env: Mapping[str, str]) -> str:
    return env.get("DEMO_GATEWAY_URL", DEFAULT_GATEWAY)


def sid(kind: str, key: str) -> uuid.UUID:
    """The deterministic id of one seeded row: uuid5(NAMESPACE, "kind:key")."""
    return uuid.uuid5(world.NAMESPACE, f"{kind}:{key}")


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


class Api:
    """The gateway client, the same headers as ``seed_demo.Api``.

    ``call`` acts as the OWNER unless ``as_`` names another address. The OWNER
    acts as ``executive``; every other member acts as ``employee``.
    """

    def __init__(self, base_url: str, token: str, http: Any = None) -> None:
        if http is None:
            import httpx

            # trust_env=False: no HTTP_PROXY or ALL_PROXY can send a call elsewhere.
            http = httpx.Client(base_url=base_url, timeout=60, trust_env=False)
        self.http = http
        self.token = token

    def headers(self, as_: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "X-User-Email": as_,
            "X-User-Role": ("executive" if as_.lower() == world.OWNER.email.lower()
                            else "employee"),
        }

    def call(self, method: str, path: str, as_: str | None = None, **kw):
        # The OWNER at call time, never at import: the production path gives
        # him another address (world.use_owner_email).
        as_ = as_ or world.OWNER.email
        r = self.http.request(method, path, headers=self.headers(as_), **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else None


@dataclass
class Ctx:
    conn: Any  # psycopg.Connection, autocommit
    api: Any  # Api
    org_id: str
    anchor: date  # Monday of the run week
    today: date = field(default_factory=lambda: datetime.now(IST).date())

    # ── Factory ──────────────────────────────────────────────────────────
    @classmethod
    def open(cls, env: Mapping[str, str] | None = None, today: date | None = None,
             conn: Any = None, api: Any = None, bind: bool = True) -> Ctx:
        """Build the context from the environment, and bind the tenant.

        The guard (``guard.check``) must run before this. ``conn`` and ``api``
        replace the real ones in a test.
        """
        env = os.environ if env is None else env
        if conn is None:
            import psycopg

            conn = psycopg.connect(dsn_from(env), autocommit=True)
        if api is None:
            api = Api(gateway_from(env), env.get("DEMO_GATEWAY_TOKEN", DEFAULT_TOKEN))
        today = today or datetime.now(IST).date()
        ctx = cls(conn=conn, api=api, org_id=str(world.ORG_ID),
                  anchor=monday_of(today), today=today)
        if bind:
            ctx.bind()
        return ctx

    def bind(self) -> None:
        """Bind the tenant, the same idiom as ``seed_demo.bind``."""
        self.conn.execute("SELECT set_config('app.tenant_id', %s, false)",
                          (self.org_id,))

    # ── World lookups ────────────────────────────────────────────────────
    def person(self, key: str) -> world.Person:
        return world.person(key)

    def email_of(self, key: str) -> str:
        return world.person(key).email

    @staticmethod
    def sid(kind: str, key: str) -> uuid.UUID:
        return sid(kind, key)

    # ── Time ─────────────────────────────────────────────────────────────
    def day(self, offset: int) -> date:
        """The date ``offset`` days from the anchor Monday."""
        return self.anchor + timedelta(days=offset)

    def at(self, offset_days: int, hh: int, mm: int = 0) -> datetime:
        """A wall-clock time in IST, ``offset_days`` from the anchor Monday."""
        d = self.day(offset_days)
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST)

    def close(self) -> None:
        for thing in (self.api and getattr(self.api, "http", None), self.conn):
            closer = getattr(thing, "close", None)
            if closer:
                closer()
