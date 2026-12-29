"""The ONE map from a Console slug to a tenant org id (tasks 6417 and 6614).

The slug joins the two planes (``customer_console.md`` §6(k)). On most boxes
the Console org and the tenant org have the same slug. On Aroh production the
first org of the box (Dewin) has the tenant slug ``default``, and its Console
org has the slug ``dewin``. ``GATEWAY_OPERATOR_ORG_ALIASES`` states that pair.

These readers share this map, and none keeps a copy
(``signin_and_joining.md`` §4.1):

* the landing at sign-in, and the cache write behind it (``console_resolve``);
* the bootstrap sweep (``console_resolve.bootstrap_placed_orgs``);
* the three member doors of the operator (``gateway/routes/operator.py``);
* the join by domain, which reads the map in the other direction
  (:func:`console_slug_for_org`, SGN-4b);
* the push of module use, with the same function (``gateway/usage_push.py``, USG-3).

🔴 The purge, the rename and the form doors must never read it. A purge by an
alias would be a second name for a destructive act. Fence:
``tests/unit/test_operator_org_alias.py``.
"""
from __future__ import annotations

import os
import re

__all__ = ["console_org_aliases", "console_slug_for_org"]

#: One entry of ``GATEWAY_OPERATOR_ORG_ALIASES``: a Console slug, ``=``, and a
#: tenant org id. The slug grammar is the signup grammar (lower case, a
#: DNS-label shape), and the id is a lower-case UUID.
_ALIAS_ENTRY_RE = re.compile(
    r"^([a-z0-9](?:[a-z0-9-]{0,62}))="
    r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)


def console_org_aliases() -> dict[str, str]:
    """The Console slug to tenant org id map of this deployment.

    ``GATEWAY_OPERATOR_ORG_ALIASES`` is a server setting, ``slug=uuid``
    entries separated by ``,`` or ``;``. Unset or blank is an empty map, so
    Metorite does not change. A malformed entry is dropped, never guessed.
    Read per call, as ``GATEWAY_OPERATOR_ACTS`` is.

    R11 holds: the tenant org comes from this server-side map or from the slug
    lookup, never from request input.
    """
    raw = os.environ.get("GATEWAY_OPERATOR_ORG_ALIASES", "").strip()
    out: dict[str, str] = {}
    for entry in re.split(r"[,;\s]+", raw):
        m = _ALIAS_ENTRY_RE.match(entry)
        if m is not None:
            out[m.group(1)] = m.group(2)
    return out


def console_slug_for_org(*, organization_id: str, tenant_slug: str) -> str | None:
    """The Console slug of one tenant org: the reverse of the map above.

    With no alias the two planes have one slug, so the answer is *tenant_slug*.
    🔴 Equal slugs are TRUSTED here, not proved. The Console can hold another
    company with that slug. So the caller must first require that the org has a
    ``console_mirrored_at``, or an alias in this map.

    None means that no slug is safe to send, and the caller must stop. That is
    so when two Console slugs name this org. It is also so when *tenant_slug* is
    the Console slug of ANOTHER org of this box. A guess there would write a
    person into the wrong company.
    """
    org_id = str(organization_id).strip().lower()
    aliases = console_org_aliases()
    named = [slug for slug, aliased in aliases.items() if aliased == org_id]
    if named:
        return named[0] if len(named) == 1 else None
    slug = tenant_slug.strip()
    return slug if slug and slug not in aliases else None
