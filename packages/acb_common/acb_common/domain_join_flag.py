"""The switch of a join by company domain (``signin_and_joining.md`` §4.2, SGN-3).

``DOMAIN_JOIN_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none. The default is OFF. The readers run on each call, so a
reload of the settings (SIGHUP) takes effect with no restart.

While it reads off for an org, ``/admin/organization/domain-join`` answers
404, so Settings draws no "Who can join" control. The reader of the open
companies (``acb_auth.access.companies_open_to_domain``) then lists the org
for nobody, also when a claim of the org says ``on``.

The org comes from the session, never from request input (R5).
A fault reads as off.
"""

from __future__ import annotations

import functools


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The entries of a comma list, trimmed and in lower case."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def domain_join_orgs() -> frozenset[str]:
    """The entries of ``DOMAIN_JOIN_ORGS``: organization ids, or ``*``."""
    try:
        from acb_common import get_settings

        return _parse_orgs(str(getattr(get_settings(), "domain_join_orgs", "") or ""))
    except Exception:
        return frozenset()


def domain_join_allowed(organization_id: str | None) -> bool:
    """True when ``DOMAIN_JOIN_ORGS`` holds the org, or holds ``*``. Default OFF."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    listed = domain_join_orgs()
    return "*" in listed or org in listed
