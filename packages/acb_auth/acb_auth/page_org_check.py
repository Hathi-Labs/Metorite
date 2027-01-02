"""A save names the organization that its page was opened for.

Spec: ``project-docs/specs/saas_multitenancy.md`` §11 MT-1k, "The page names
its organization". The one caller is ``deps.require_authenticated``, the gate
of each route of the gateway. So the check runs one time for a request, after
the session has an organization, and before the body of the route.

**Who sends what.** A page keeps the organization and the member of its first
access answer (``workbench/control_plane/src/lib/pageAccount.ts``). A save sends
both. The web server checks the shape of the two values, passes them on, and
adds the page mark (``src/lib/gateway.ts``).

**What it may do.** It compares, and it refuses. ⚠️ It gives no value back. The
organization and the member of a request come from the session only (R5, R11).
Do not add a function here that returns a header value to a caller outside this
file.

**What it reads.** A write that the web server makes for the page of a member:
the page mark, the internal bearer, and a member with no narrower scope. It
opens no database session and no Redis call.

**The switch.** ``PAGE_ORG_CHECK_MODES`` has ``org=mode`` pairs
(:func:`mode_for`), for the organization of the session. ``docs/flag_reload.md``
says what each mode does, and the outcome of each pair of values.

**The line.** ``auth.page_org_check`` names the kind of caller in ``caller``. The
check reads the save of a member only, so today the one value is ``member``.

**When the check itself fails** (the settings, the parser, the template or the
line), it gives no server error (``docs/flag_reload.md``). One bounded line,
``auth.page_org_check_failed``, has the class name of the error and the route
template, or ``unknown``. An error of the line alone does not change the answer,
so a different value still gets 409.

An id of the session with another type counts as no id, for its own pair only.
It writes the same line, and the check still compares the other pair. A session
organization that is no UUID has the mode ``off``.

Fences: ``tests/unit/test_page_org_check.py``,
``tests/unit/test_page_org_check_covers_every_write.py`` and
``tests/unit/test_page_org_check_r8.py``.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable

from acb_common import clear_run_context, get_logger, get_settings, run_context_scope
from fastapi import HTTPException, Request

from acb_auth.agent_oauth import org_mode
from acb_auth.roles import UserContext

_log = get_logger("acb_auth.page_org_check")

#: The mark of a call that the web server makes for the page of a member. Only
#: the web server sets it, and its one value is :data:`MARK`.
MARK_HEADER = "X-Page-Call"
MARK = "1"
#: The organization and the member that the page was opened for.
ORG_HEADER = "X-Expected-Organization"
MEMBER_HEADER = "X-Expected-Member"

#: The modes of ``PAGE_ORG_CHECK_MODES``, from the weakest.
PAGE_ORG_CHECK_MODES: tuple[str, ...] = ("off", "log", "refuse")

OTHER_ORGANIZATION = "other_organization"
OTHER_ORGANIZATION_TEXT = (
    "Your account changed since you opened this page, so nothing was saved. "
    "Copy your text, then load the page again."
)

_WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})
#: The length of a UUID. The check of the length comes before the pattern.
_ID_CHARS = 36
_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

#: One line for each kind of event in this time, per process. The next line
#: says how many events it stands for (``count``). The key holds a route
#: template and no value of a request, so the number of keys is bounded.
_LOG_WINDOW_S = 60.0
_logged: dict[tuple[str, ...], tuple[float, int]] = {}


def mode_for(organization_id: object) -> str:
    """The mode of *organization_id*: ``off``, ``log`` or ``refuse``.

    The ONE reader of ``page_org_check_modes``. The grammar is the one of
    ``AGENT_CLAIM_SCOPE_MODES`` (``agent_oauth.org_mode``). It reads the
    settings at each call, so a SIGHUP reload of the gateway applies a change.
    The caller passes the organization of the session, never request input.
    """
    return org_mode(str(get_settings().page_org_check_modes or ""),
                    organization_id, PAGE_ORG_CHECK_MODES)


def _one_id(request: Request, name: str) -> str | None:
    """The UUID of the header *name*, in lower case. None when the header is
    absent, comes two times, or is not one plain UUID."""
    values = request.headers.getlist(name)
    if len(values) != 1 or len(values[0]) != _ID_CHARS:
        return None
    value = values[0].lower()
    return value if _ID.fullmatch(value) else None


def _due(key: tuple[str, ...]) -> int:
    """The number of events that a line for *key* stands for now. 0: no line,
    because this process wrote one in the last :data:`_LOG_WINDOW_S`."""
    now = time.monotonic()
    last = _logged.get(key)
    if last is not None and now - last[0] < _LOG_WINDOW_S:
        _logged[key] = (last[0], last[1] + 1)
        return 0
    _logged[key] = (now, 0)
    return (last[1] if last is not None else 0) + 1


def _note(outcome: str, parts: tuple[str, ...], *, mode: str, method: str,
          route: str, caller: str) -> None:
    """One bounded log line. It holds no id, no address and no raw path."""
    count = _due((outcome, *parts, mode, method, route, caller))
    if not count:
        return
    # The run context of the request holds the address of the member, and the
    # logger adds that context to each line. This line must not have it.
    with run_context_scope():
        clear_run_context()
        _log.info("auth.page_org_check", outcome=outcome, parts=list(parts),
                  mode=mode, method=method, route=route, caller=caller, count=count)


def check(
    request: Request,
    user: UserContext,
    *,
    internal_bearer: Callable[[Request], bool],
    template: Callable[[Request], str | None],
) -> None:
    """Refuse a save of *user* that names another organization or member.

    It returns nothing, and it changes neither *user* nor the bound tenant.
    *internal_bearer* and *template* are functions of ``deps``. They run only
    when the answer needs them.

    ⚠️ An error in the check never reaches the member (``docs/flag_reload.md``).
    :func:`_note_fault` writes one line for it.
    The 409 below is the one thing that leaves this function.
    """
    try:
        refuse = _names_another(request, user, internal_bearer, template)
    except Exception as exc:
        _note_fault(exc, request, template)
        return
    if refuse:
        raise HTTPException(status_code=409, detail={
            "code": OTHER_ORGANIZATION, "message": OTHER_ORGANIZATION_TEXT})


def _own_id(value: object) -> str | None:
    """The id *value* of the session in lower case. None for no value. Another
    type or shape is an error, because a comparison with it says nothing."""
    if value is None or value == "":
        return None
    own = str(value).lower()
    if not _ID.fullmatch(own):
        raise TypeError("an id of the session is not a UUID")
    return own


def _names_another(
    request: Request,
    user: UserContext,
    internal_bearer: Callable[[Request], bool],
    template: Callable[[Request], str | None],
) -> bool:
    """True when the answer of :func:`check` is the 409. It writes the line."""
    if request.method not in _WRITES or request.headers.getlist(MARK_HEADER) != [MARK]:
        return False
    if user.agent is not None or user.sandbox is not None or not internal_bearer(request):
        return False
    mode = mode_for(user.organization_id)
    if mode == "off":
        return False

    def own_id(value: object) -> str | None:
        # A bad id of the session takes its own pair out, and no other one.
        try:
            return _own_id(value)
        except Exception as exc:
            _note_fault(exc, request, template)
            return None

    pairs = (
        ("organization", _one_id(request, ORG_HEADER), own_id(user.organization_id)),
        ("member", _one_id(request, MEMBER_HEADER), own_id(user.user_id)),
    )
    different = tuple(name for name, sent, own in pairs if sent and own and sent != own)
    missing = tuple(name for name, sent, own in pairs if not sent or not own)
    if not different and not missing:
        return False
    route = template(request) or "unknown"
    try:
        _note("different" if different else "missing", different or missing,
              mode=mode, method=request.method, route=route, caller="member")
    except Exception as exc:
        # A line that fails does not change the answer.
        _note_fault(exc, request, template)
    return bool(different) and mode == "refuse"


def _note_fault(exc: Exception, request: Request,
                template: Callable[[Request], str | None]) -> None:
    """One bounded line for an error of the check. It cannot raise.

    It holds the class name of the error and the route template. The text of
    the error stays out, because it can hold a value of the request.
    """
    try:
        route = template(request) or "unknown"
    except Exception:
        route = "unknown"
    try:
        error = type(exc).__name__
        if not _due(("fault", error, route)):
            return
        with run_context_scope():
            clear_run_context()
            _log.warning("auth.page_org_check_failed", error=error, route=route)
    except Exception:
        return  # The request goes on. The line is the only loss.
