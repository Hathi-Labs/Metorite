"""Test support: a private clone of the H3 template for one projects suite.

AROH-1i (task 5058), slice 2d-2. Each projects R8 suite used to build the tenant
schema in the shared ladder database. On Cloud SQL the R8 login is not a
superuser and has no BYPASSRLS, so FORCE RLS refuses its unbound seeds. The
template carries the test-only ``r8_owner_parity`` policy for that login, and
``owner_parity`` refuses the shared base on purpose. So each suite runs in its
own database, cloned from the template.

Use it so, at the top of the suite::

    _TENANT_URL = clone_url("name")
    _projects_clone = module_clone("name")

``clone_url`` is plain text, so it works at import time. ``module_clone`` makes
the database before the first test of the module and drops it after the last.
Nothing here changes a login or a policy: the template does that.
"""
from __future__ import annotations

import hashlib
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

_PREFIX = "pj_"
_MAX_NAME = 63  # the Postgres limit for an identifier


def _ladder_url() -> str:
    """The ladder DSN, read as the H3 suite reads it: the launch snapshot first."""
    snap = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
    return (snap if snap is not None else os.environ.get("TENANT_LADDER_DATABASE_URL", "")).strip()


def clone_name(base: str, short: str) -> str:
    """``<base>_pj_<short>``. The guard of owner_parity needs the ``<base>_`` prefix."""
    name = f"{base}_{_PREFIX}{short}"
    if len(name) <= _MAX_NAME:
        return name
    tail = hashlib.sha1(name.encode()).hexdigest()[:8]
    return f"{name[:_MAX_NAME - 9]}_{tail}"


def clone_url(short: str) -> str:
    """The DSN of the clone of suite ``short``. It is "" when the ladder DSN is unset,
    so the suite's own skip still works."""
    url = _ladder_url()
    if not url:
        return ""
    base = make_url(url)
    return base.set(database=clone_name(base.database or "", short)).render_as_string(
        hide_password=False)


def module_clone(short: str):
    """A module-scoped autouse fixture: clone the template, yield, drop the clone."""

    @pytest.fixture(scope="module", autouse=True)
    def _projects_clone():
        url = _ladder_url()
        if not url:
            yield
            return
        admin_url = make_url(url)
        dedicated = clone_name(admin_url.database or "", short)
        _clone_promoted_database(admin_url, dedicated)
        try:
            yield
        finally:
            maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
            try:
                with maint.connect() as c:
                    c.execute(text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": dedicated})
                    c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
            finally:
                maint.dispose()

    return _projects_clone
