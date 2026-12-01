"""A test helper of WS-STU J6b-1: the consent hash of an org or group install.

Since J6b-1 the install route needs the ``consent_hash`` of the live consent
for a first install and for a move that widens. A test whose subject is not
the consent (a pause, a viewer, a run_as) calls :func:`with_consent` on its
install body first. The helper reads the live version through the package
store and hashes its consent with ``studio_consent.consent_hash``, the hash
that ``GET .../install/consent`` gives. The consent itself is fenced in
``test_studio_package_install.py`` and its R8 twin.
"""

from __future__ import annotations

from typing import Any

from acb_common.db import tenant_session
from acb_common.studio_consent import consent_hash
from gateway.studio import packages_store


async def live_consent_hash(org: str, owner: str, pid: str) -> str | None:
    """The consent hash of the live version of *pid* of *owner* in *org*, or
    None when *owner* has no such package or it has no live version."""
    async with tenant_session(org) as db:
        found = await packages_store.get_package(db, owner, pid)
        if found is None or found.live_version is None:
            return None
        live = await packages_store.get_version(db, owner, pid, found.live_version)
    return None if live is None or live.manifest is None else consent_hash(live.manifest)


async def with_consent(org: str, owner: str, pid: str | None, payload: Any) -> Any:
    """*payload* with the ``consent_hash`` of the live version added. A body
    that is not a dict, that holds a hash already, or whose package has no
    live version of *owner* stays as it is, so the route answers as before."""
    if pid is None or not isinstance(payload, dict) or "consent_hash" in payload:
        return payload
    agreed = await live_consent_hash(org, owner, pid)
    return payload if agreed is None else {**payload, "consent_hash": agreed}
