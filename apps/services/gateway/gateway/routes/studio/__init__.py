"""AI Studio routes (``project-docs/specs/ai_studio.md``).

STU-B1 ships ``GET /studio/actions`` (``actions.py``). It is read-only, and
it never runs an action. STU-F2a adds the skill routes (``skills.py``) on the
same router, as an import side effect. STU-B2a adds the action door
(``invoke.py``) on the same router in the same way. STU-A5 adds the package
routes (``packages.py``) on it too. STU-AF-10a adds the saved views
(``views.py``) in the same way. STU-I8a adds the connections of a draft
(``connections.py``) in the same way. SBX-1a adds the gap view of an
approver (``tool_gaps.py``) in the same way. STU-D13b adds the serve route
of a record file (``files.py``) in the same way. STU-LOGO adds the logo
routes (``logo.py``) in the same way. STU-ART adds the graphic routes (``art.py``)
in the same way. STU-MCP S3a adds the data backups
(``backups.py``) in the same way. STU-J7a adds the admin
routes of the code right (``code_settings.py``) in the same way. Each route is gated on
``STUDIO_ORGS`` (default OFF), and on the ``studio`` feature (J1).
"""

from gateway.routes.studio import art as _art  # noqa: F401
from gateway.routes.studio import backups as _backups  # noqa: F401
from gateway.routes.studio import code_settings as _code_settings  # noqa: F401
from gateway.routes.studio import connections as _connections  # noqa: F401
from gateway.routes.studio import csv_import as _csv_import  # noqa: F401
from gateway.routes.studio import files as _files  # noqa: F401
from gateway.routes.studio import invoke as _invoke  # noqa: F401
from gateway.routes.studio import logo as _logo  # noqa: F401
from gateway.routes.studio import packages as _packages  # noqa: F401
from gateway.routes.studio import skills as _skills  # noqa: F401
from gateway.routes.studio import tool_gaps as _tool_gaps  # noqa: F401
from gateway.routes.studio import views as _views  # noqa: F401
from gateway.routes.studio.actions import router

__all__ = ["router"]
