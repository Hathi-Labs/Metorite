"""The catalog of Studio actions as a map of id to class (SBX-5b3, task 4294).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.6 decision 18. The loader
was ``_catalog`` in ``routes/studio/packages.py``. It moved here, so that the
persist step of a user tool (``acb_skills.user_tool_build``) and the package
routes read one loader. ``packages_store`` takes the catalog as an argument
and never imports this module or a route.

:func:`load_catalog` opens its own session through
``routes/studio/actions.catalog_rows``. So the caller runs it BEFORE it opens
a store session, and no request holds two sessions. A fault raises
:class:`CatalogUnavailable`. The route maps it to 503 ``catalog_unavailable``.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping

from acb_common import get_logger

_log = get_logger("gateway.studio.catalog")


class CatalogUnavailable(RuntimeError):
    """The catalog did not load. The line names the error class only."""


async def load_catalog(*, may_use: Callable[[str], bool] | None,
                       exports_for: str | None = None) -> Mapping[str, str]:
    """The catalog as ``{id: class}``, for the publish check of
    ``packages_store``. Raises :class:`CatalogUnavailable` on any fault.

    STU-I11a-f1: *may_use* is ``actions.member_check`` of the member, and it
    has no default. None gives no MCP row. BRAIN-9a: *exports_for* is the session
    member who publishes. None gives no export of another app."""
    from gateway.routes.studio import actions

    try:
        rows = await actions.catalog_rows(may_use=may_use, exports_for=exports_for)
    except Exception as exc:
        _log.warning("studio.packages.catalog_failed", error=type(exc).__name__)
        raise CatalogUnavailable("The catalog did not load.") from None
    return actions.MemberClasses(rows, may_use)


__all__ = ["CatalogUnavailable", "load_catalog"]
