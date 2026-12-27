"""Team chats: the routes of ``/team-chats`` (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §4, §5 and §7.2. Dark behind
``TEAM_CHATS_ORGS`` (``gateway.team_channels.flags.team_chats_allowed``).

* ``core``: the router, the flag, the refusals and the answer of a failure.
* ``upload``: the body of a request, read by hand under a cap.
* ``imports``: ``POST /team-chats`` and ``POST /team-chats/{id}/import``.
* ``reads``: the list, the messages of one group, the search and the insights.
* ``changes``: ``PATCH`` and ``DELETE /team-chats/{id}``.
* ``export_files``: one file of an export that a person brings (FILES-6a).
* ``file_reads``: the files of one group, and the bytes of one (FILES-2).
* ``forget``: the senders of one group, and the remove of the messages of one
  person (TC-L3).
* ``my_day``: three insights in My Day, and the two acts on one (TC-6).
* ``sweep``: the hourly delete of the messages that are older than the period
  of their group. ``main.py`` starts it.
* ``voice``: the words of a voice note, for the door ``wa_door`` (TC-8b).

The store, the one read rule and the SQL are in ``gateway.team_channels``.
"""

from gateway.routes.team_chats import (  # noqa: F401  (attach the routes)
    changes,
    export_files,
    file_reads,
    forget,
    imports,
    my_day,
    reads,
)
from gateway.routes.team_chats.core import router

__all__ = ["router"]
