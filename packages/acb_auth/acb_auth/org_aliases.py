"""The ONE map from a Console slug to a tenant org id (tasks 6417 and 6614).

The slug joins the two planes (``customer_console.md`` §6(k)). On most boxes
the Console org and the tenant org have the same slug. On Aroh production the
first org of the box (Dewin) has the tenant slug ``default``, and its Console
org has the slug ``dewin``. ``GATEWAY_OPERATOR_ORG_ALIASES`` states that pair.

Three readers share this map, and none keeps a copy
(``signin_and_joining.md`` §4.1):

* the landing at sign-in, and the cache write behind it (``console_resolve``);
* the bootstrap sweep (``console_resolve.bootstrap_placed_orgs``);
* the three member doors of the operator (``gateway/routes/operator.py``).

🔴 The purge, the rename and the form doors must never read it. A purge by an
alias would be a second name for a destructive act. Fence:
``tests/unit/test_operator_org_alias.py``.
"""
from __future__ import annotations

import os
import re

__all__ = ["console_org_aliases"]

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
