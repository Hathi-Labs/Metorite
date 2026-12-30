"""The BC reader: reads Business Central on-premises over HTTP (BC-OP-2).

It knows nothing of MCP, the transport or the setup page. It imports only
``tally_bridge.settings`` and its own modules (BC-D7). Spec:
``integrations_console.md`` §3.8.15.2 to §3.8.15.4.

- ``query``: the URLs and the ``$filter`` text, built from checked values.
- ``auth``: the sign-in modes ``basic`` and ``windows``.
- ``tls``: the TLS choices ``verify``, ``pin`` and ``plain``.
- ``client``: the GET, the timeouts, the retries, the paging and the mode detect.
- ``errors``: one error class for each code of §3.8.15.2.
"""

from tally_bridge.bc.reader.client import BcClient, Detected, Page, Scan
from tally_bridge.bc.reader.errors import (
    CODES,
    BcAuth,
    BcBusy,
    BcDown,
    BcError,
    BcForbidden,
    BcNotFound,
    BcPageMissing,
    BcServiceOff,
    BcTimeout,
    BcTls,
    BcUnreadable,
)

__all__ = [
    "CODES",
    "BcAuth",
    "BcBusy",
    "BcClient",
    "BcDown",
    "BcError",
    "BcForbidden",
    "BcNotFound",
    "BcPageMissing",
    "BcServiceOff",
    "BcTimeout",
    "BcTls",
    "BcUnreadable",
    "Detected",
    "Page",
    "Scan",
]
