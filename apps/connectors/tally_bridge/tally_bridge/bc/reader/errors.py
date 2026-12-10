"""The errors of the BC reader (§3.8.15.2, "The errors").

Each error has ``code``, the result code of the call log. The BC tools
(BC-OP-3, ``bc/tools/guard.py``) turn a code into one plain sentence. The
text of an error holds no credential, no header and no answer body. It names
only the code, a status or a path, so a log line of it is safe.
"""

from __future__ import annotations


class BcError(Exception):
    """A BC read that failed. ``code`` is one code of §3.8.15.2."""

    code = "bc_unreadable"

    def __init__(self, detail: str = "") -> None:
        super().__init__(detail or self.code)
        self.detail = detail

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.detail!r})"


class BcDown(BcError):
    """No connect, after the tries."""

    code = "bc_down"

    def __init__(self, detail: str = "", server: str = "") -> None:
        super().__init__(detail)
        #: The host of ``bc_url``, for the sentence of the tools.
        self.server = server


class BcTimeout(BcError):
    """The deadline of the call passed, or one read took too long."""

    code = "bc_timeout"


class BcBusy(BcError):
    """429, 502, 503 or 504, after the tries."""

    code = "bc_busy"


class BcAuth(BcError):
    """401: BC refused the sign-in."""

    code = "bc_auth"


class BcForbidden(BcError):
    """403: the BC user may not read this."""

    code = "bc_forbidden"


class BcServiceOff(BcError):
    """405: the API or the OData services are off on the BC server."""

    code = "bc_service_off"


class BcNotFound(BcError):
    """404 on a path that the reader knows, such as ``companies``."""

    code = "bc_not_found"


class BcPageMissing(BcError):
    """404 on an OData V4 service name. ``service`` names it."""

    code = "bc_page_missing"

    def __init__(self, detail: str = "", service: str = "") -> None:
        super().__init__(detail)
        self.service = service


class BcTls(BcError):
    """A certificate that the machine does not trust, or a pin that does not match."""

    code = "bc_tls"


class BcUnreadable(BcError):
    """An answer that does not parse, a ``nextLink`` to another place, or a
    status that §3.8.15.2 does not name."""

    code = "bc_unreadable"


#: Every code that the reader can give, in the order of the table.
CODES = (
    "bc_down",
    "bc_timeout",
    "bc_busy",
    "bc_auth",
    "bc_forbidden",
    "bc_service_off",
    "bc_not_found",
    "bc_page_missing",
    "bc_tls",
    "bc_unreadable",
)
