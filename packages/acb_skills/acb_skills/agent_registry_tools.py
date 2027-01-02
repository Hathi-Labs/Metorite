"""The Agent Registry and its office view, from the chat (PAR-10 part a, task 3970).

Spec: ``project-docs/specs/chat_parity.md``, wave P-6. The Agent Registry
(``/agents``) lists the agents, shows the skill switches and the self-mutation
queue of an agent, and picks the avatar of an agent. Its office view
(``/observability``) shows the roster, the runs, the cost and the activity.
Nine tools do the same from the chat:

* :func:`agent_registry_list` reads the agents (``GET /agent``).
* :func:`agent_registry_skills` reads the skill switches of one agent
  (``GET /agent/{name}/skills``).
* :func:`agent_registry_config` reads the ``config.json`` of an agent
  repository on GitHub, as the Add Agent form does (``GET /agent/config``).
* :func:`agent_registry_mutations` reads the self-mutation queue
  (``GET /agent/mutations``). It shows no diff: no pattern can prove that a
  code diff holds no secret, so the diff stays on the page (task 4818).
* :func:`agent_registry_office` reads the roster, the cost, the recent
  activity or the avatars (``GET /observability/...``).
* :func:`agent_registry_runs` reads the run history (``GET /observability/runs``).
* :func:`agent_registry_machines` reads the agent machines and the room of
  each for more agents (``GET /agent-machines``, MCAP-4, task 4491). The
  route is dark behind ``AGENT_BOX_HEALTH_ORGS``, so a flag-off org gets 404
  and the tool reads nothing.
* :func:`agent_registry_set_avatar` gives an agent a character of the library
  (``PUT /observability/avatars/{name}``), with the body that the avatar
  picker sends.
* :func:`agent_registry_set_skills` turns skill families of one agent off or
  back on (``PUT /agent/{name}/skills``), with the body that the Skills panel
  sends (PAR-10b-1, task 4018).
* :func:`agent_registry_rename` sets or clears the display name of one agent
  (``PATCH /agent/{name}``), with ``display_name`` and no other key
  (PAR-10b-1, task 4018).
* :func:`agent_registry_register` registers an agent from a GitHub
  ``owner/repo`` slug (``POST /agent``), with the fields that its card shows
  (PAR-10b-2a, task 4834).
* :func:`agent_registry_pull` pulls the new code of one agent into its clone
  (``POST /agent/{name}/pull``) (PAR-10b-2a, task 4834).
* :func:`agent_registry_remove` removes one registered agent
  (``DELETE /agent/{name}``) (PAR-10b-2a, task 4834).
* :func:`agent_registry_reject_mutation` rejects one commit of the
  self-mutation queue (``POST /agent/mutations/pending/{id}/reject``), and
  :func:`agent_registry_remutate` clears one commit that failed its tests for
  a new try (``POST /agent/mutations/pending/{id}/remutate``) (PAR-10b-2b,
  task 4835).
* :func:`agent_registry_set_machine_in_use` sets one machine to "Not in use", or
  takes it back (``POST /agent-machines/in-use``) (MCAP-6c, task 7143).
* :func:`agent_registry_delete_mutation` deletes the row of one decided commit
  (``DELETE /agent/mutations/pending/{id}``), and
  :func:`agent_registry_dismiss_mutation` deletes the event rows of one run
  (``DELETE /agent/mutations/audit/{run_id}``) (PAR-10b-2b, task 4835).

The rules:

* **The route decides.** Each tool sends the route of the UI over HTTP as the
  verified member of the run (``chat_pin_tools._member``): the internal
  bearer and ``X-User-Email``, and no org. So the gate of each route applies.
  The list shows only the agents that the member may run, and the mutation
  queue needs ``agents:manage`` and an org that may review. No tool opens a
  database session or writes a Redis key.
* **No member and no org from the model (R5).** No tool takes an org, a
  member or an address argument. An agent name is only a key: a tool that
  names one agent finds it in the member's own list first.
* **No more than the UI.** The routes take any member, and only the page
  checks its feature. So each tool that only a page reads checks the
  feature of that page in ``GET /auth/me`` first, and fails closed:
  ``feature:agents`` for the skills, the config, the queue and the avatar
  write, and ``feature:observability`` for the roster, the cost, the
  activity and the runs. The list and the avatars need no feature, because
  each app reads them. The config read takes an ``owner/repo`` slug of
  GitHub only. It never sends a path on the server. It shows only the five
  fields that the Add Agent form reads: name, description, tags,
  integrations and optional integrations. A skill read and an
  avatar write name only an agent of the member's list. The cost read leaves
  out the cost of each person, which the page does not show.
* **No secret reaches the model.** A key that names a secret is left out
  (``secret_shapes.is_secret_key``), after its hidden characters go. Each
  line of each text loses the value of a ``KEY=value`` or ``KEY: value`` of
  a secret key, anywhere in the line (:func:`_scrub_line`). The key rule is
  best effort on free text (commit messages, run errors, descriptions): it
  removes the known credential shapes, a PEM private key block and the
  assignments of a secret-named key, and it cannot remove a secret passed as
  an argument with no known shape. The chat shows no code diff. Each text loses each credential shape of
  the one list (``secret_shapes``). A route error loses each link, key and
  path (``tool_refusals.scrub_text``). A local path, a sprite and a repo URL
  are not shown.
* **Text of other people is data.** Agent names, descriptions, commit
  messages, run errors and config fields come back in ONE
  ``UntrustedFrame`` block, with no hidden character. A read with rows marks
  the chat as one that read outside text (``egress.mark_untrusted_answer``).
* **Each read pages.** A list goes through ``acb_common.paging``. Each object inside a value keeps 20 keys, and a marker says
  how many went. A framed block holds at most :data:`MAX_BLOCK_CHARS`
  characters, and a cut ends with :data:`CUT_MARK`.
* **The card.** The avatar write shows ONE card where ``chat_pin_tools._must_ask``
  says so, and always when the agent has a custom picture that the write
  removes. Only an approve sends. After the approve the tool reads the avatars
  again, and sends nothing when the avatar changed.
* **The skills write and the rename (PAR-10b-1, task 4018).** Each ALWAYS
  shows ONE card, bound to the member. The skills card shows the families that
  go off, the families that come back on, the reason and the off list after
  the save, each from ``GET /agent/{name}/skills`` of the same call. The
  rename card shows the old name and the new name. After the approve each tool
  reads again, and sends nothing when the stored state changed. Neither is on
  ``egress.HELD_CARD_WRITE_TOOLS``. So with ``HELD_CARD_WRITES_ORGS`` on, a
  held chat drops both, as it drops the avatar write (D169). With the switch
  off, a read of the pack does not block them. A run with no person sends
  nothing. The rename sends
  ``display_name`` only: never a description, tags, integrations or a status,
  because a status away from ``live`` deletes the workspace of the agent.
  The chat reviews no commit.
* **The register, the pull and the remove (PAR-10b-2a, task 4834).** Each
  ALWAYS shows ONE card, bound to the member, and reads again after the
  approve. Each acts for every organization of the deployment, so none is on
  ``egress.HELD_CARD_WRITE_TOOLS``. The register and the pull say
  ``open_world=True``, so a held chat drops them. The remove is in the pack of
  ``org-admin`` (``egress.HELD_WRITE_OWNERS``), so a held chat drops it where
  ``HELD_CARD_WRITES_ORGS`` is on. No tool refuses a held chat by itself. The
  register takes an ``owner/repo`` slug only (:func:`register_slug`), builds
  the link itself, never sends ``local_path``, and sends the fields that its
  card shows. A read of the pack marks the chat and so stops all three where
  the switch is on, as on production. So each takes the slug or the name that
  the member gave, checks it itself, and no read inside it marks the chat.
* **The queue writes (PAR-10b-2b, task 4835).** The owner kept the approve of
  a commit on the page only (owner answer e9ef8df1 on task 4818). The reject,
  the re-mutate, the delete and the dismiss each ALWAYS show ONE card, bound to
  the member. Each reads ``agents:manage`` in ``GET /auth/me``, then the queue
  with the gate of the routes (``GET /agent/mutations``), before its card. The
  card shows the row of that read that the route then writes, and the tool
  reads the queue again after the approve. Each says ``destructive=True``:
  none has an undo. None is on ``egress.HELD_CARD_WRITE_TOOLS``, so a held
  chat drops them where ``HELD_CARD_WRITES_ORGS`` is on. The chat reads no
  diff: the diff is an ``operator-ui`` exemption of ``chat_parity``.
* **Dark.** The tools are the pack ``agent-registry``, owned by ``org-admin``.
  It is in no ``FOLLOWS`` entry, so it is off until the owner names it in the
  pack list of the box (``tool_packs.packs_on``).

Fence: ``tests/unit/test_agent_registry_read_tools.py``.
"""

from __future__ import annotations

import json
import re
import textwrap
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx
from acb_common import get_logger
from acb_common.brand import branded
from acb_common.card_body import one_line
from acb_common.gateway_path import gateway_path
from acb_common.paging import paged, prefix_limit, prefix_page
from acb_common.secret_shapes import (
    REDACTION_BEARER,
    REDACTION_SHAPES,
    SECRET_SHAPES,
    is_secret_field_key,
    is_secret_key,
)
from acb_common.settings import internal_auth_headers
from acb_common.tool_refusals import safe_detail, scrub_text

from acb_skills import chat_pin_tools as _pin
from acb_skills.company_search_tools import _gateway_url
from acb_skills.hidden_text import hidden_problem, strip_hidden
from acb_skills.memory_tools import run_member_address
from acb_skills.tool_annotations import annotate

__all__ = [
    "AGENT_REGISTRY_TOOLS",
    "agent_registry_config",
    "agent_registry_delete_mutation",
    "agent_registry_dismiss_mutation",
    "agent_registry_list",
    "agent_registry_machines",
    "agent_registry_mutations",
    "agent_registry_office",
    "agent_registry_pull",
    "agent_registry_register",
    "agent_registry_reject_mutation",
    "agent_registry_remove",
    "agent_registry_remutate",
    "agent_registry_rename",
    "agent_registry_runs",
    "agent_registry_set_avatar",
    "agent_registry_set_machine_in_use",
    "agent_registry_set_skills",
    "agent_registry_skills",
    "register_slug",
]

_log = get_logger("acb_skills.agent_registry_tools")

#: The gateway routes. A package must not import the gateway, so the paths
#: are text here. ``test_chat_parity.py`` reads them from this source.
AGENTS_PATH = "/agent"
CONFIG_PATH = "/agent/config"
MUTATIONS_PATH = "/agent/mutations"
ROSTER_PATH = "/observability/roster"
COST_PATH = "/observability/cost"
ACTIVITY_PATH = "/observability/activity/recent"
AVATARS_PATH = "/observability/avatars"
RUNS_PATH = "/observability/runs"
#: MCAP-4. The machine read of SW-77b (``agent_oauth.BOX_MACHINES_ROUTE``).
MACHINES_PATH = "/agent-machines"
#: The resolved rights of the member (``gateway.routes.admin.me.get_me``).
ME_PATH = "/auth/me"

#: The feature of each page. The routes take any member, but the pages are
#: for a member with the feature. So a tool that only a page reads needs it.
REGISTRY_FEATURE = "agents"
OFFICE_FEATURE = "observability"

#: The longest wait for a route, in seconds. The config read waits on GitHub.
TIMEOUT_S = 15.0
#: The rows of one page, by default and at most.
DEFAULT_ROWS = 25
MAX_ROWS = 50
#: The longest text of one value, of a commit message and of a route error.
MAX_FIELD_CHARS = 300
MAX_LONG_CHARS = 2000
MAX_ERROR_CHARS = 300
#: The most items of one list inside a value, and the deepest nesting.
MAX_LIST_ITEMS = 20
MAX_DEPTH = 4
#: The most keys of one object inside a value. The keys after it go, and one
#: marker key says how many went.
MAX_KEYS = MAX_LIST_ITEMS
MORE_KEY = "(more)"
#: The longest JSON text of one framed block. A longer text is cut, and the
#: cut ends with :data:`CUT_MARK`, so the model never reads a cut as whole.
MAX_BLOCK_CHARS = 20000
CUT_MARK = "... [CUT: the result was longer than {limit} characters. Ask for less.]"
#: The LIMIT caps of the routes: ``/agent/mutations`` and ``/observability/runs``
#: clamp at 200, and ``/observability/activity/recent`` at 500.
MUTATIONS_CAP = 200
RUNS_CAP = 200
ACTIVITY_CAP = 500
#: The days of the cost read, as the route clamps them.
MIN_DAYS = 1
MAX_DAYS = 90
#: The run statuses that the route filters by (``observability._RUN_STATUSES``).
RUN_STATUSES = ("running", "completed", "error", "cancelled")
#: The most hours of the run filter: one year. The route sends the value to
#: ``make_interval(hours => :sh)``, whose argument is a 32-bit integer, so a
#: larger value fails there and the page reads it as no runs.
MAX_SINCE_HOURS = 24 * 366

#: The name rule of an agent, a copy of ``observability._AGENT_NAME_RE``. The
#: fence holds the two equal.
AGENT_NAME_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
_AGENT_NAME = re.compile(AGENT_NAME_PATTERN)
#: A GitHub ``owner/repo`` slug. The tool sends nothing else to the config route.
_REPO_SLUG = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")

#: The characters of the avatar library, a copy of the keys of
#: ``CHARACTER_LIBRARY`` in ``app/observability/character-library.generated.ts``.
#: The fence holds the two equal.
CHARACTERS: tuple[str, ...] = (
    "data-f", "designer-f", "designer-m", "engineer-f", "engineer-m", "exec-f", "exec-m",
    "finance-f", "finance-m", "hr-f", "hr-m", "marketing-f", "marketing-m", "ops-f", "ops-m",
    "product-f", "product-m", "sales-f", "sales-m", "test-coder", "orchestrator",
    "apis-config", "sales", "task-manager", "email-assistant", "reconciler", "delivery",
    "billing", "strategy",
)

_OFFICE_VIEWS = ("roster", "cost", "activity", "avatars")

#: Each credential shape of the one list (``acb_common.secret_shapes``).
_SECRET_RX = (REDACTION_BEARER, *REDACTION_SHAPES, *(rx for _, rx in SECRET_SHAPES))
#: The user and the password of a link (``https://user:pass@host``).
_LINK_LOGIN = re.compile(r"(://)[^/\s:@]{1,256}:[^/\s@]{1,512}@")
#: An assignment in a line of code or config: the key, then ``=`` or ``:``.
_ASSIGNMENT = re.compile(r"(?<![\w.])([A-Za-z_][\w.-]{0,80})([\"']?\]?\s{0,40}[:=]\s{0,8})(?=\S)")
#: The first word of a value, for the plain-value test.
_VALUE_WORD = re.compile(r"[^\s,;]{0,200}")
#: A value that holds no secret: a number, a switch, null, or an empty text.
_PLAIN_VALUE = re.compile(r"^(?:-?\d{1,20}(?:\.\d{1,20})?|true|false|True|False|null|None|"
                          r"\"\"|''|\{|\[)?$")
_REMOVED = "<secret removed>"
#: A value that is the WHOLE marker (task 5381). A quoted marker needs the
#: same quote after it. A bare marker needs the end of the value after it,
#: and a quote is no end there, because the value opened no quote. A
#: marker with text after it keeps a tail of the secret.
_REMOVED_VALUE = re.compile(
    r"(?P<q>[\"'])" + re.escape(_REMOVED) + r"(?P=q)"
    r"|" + re.escape(_REMOVED) + r"(?![^\s&,;])"
)

_ON_WHATSAPP = (branded("Nothing was done. The Agent Registry belongs to the Metorite web app. Open "
                "the assistant there to use it."))
_NO_MEMBER = (branded("Nothing was done. Metorite could not confirm who asked in this chat. Use the "
              "Agent Registry page."))
_SHARED_ROOM = ("Nothing was done. Each person in a shared chat sees the answer. Ask in your "
                "own chat.")
_BAD_AGENT = ("Send the name of an agent as agent_registry_list shows it. Nothing was "
              "done.")
_NOT_LISTED = ("Your Agent Registry holds no agent with that name. Read agent_registry_list "
               "for the names. Nothing was done.")
_BAD_REPO = ("Send a GitHub repository as owner/repo or as its github.com link. The tool "
             "reads no path on the server. Nothing was read.")
_BAD_VIEW = "view is one of: roster, cost, activity, avatars. Nothing was read."
_BAD_STATUS = "status is one of: running, completed, error, cancelled. Nothing was read."
_BAD_CHARACTER = ("Send the id of a character of the avatar library. Read the avatars for the "
                  "ids. Nothing changed.")
_SAME_AVATAR = "The agent already has that character. Nothing changed."
_CHANGED = ("The avatar of the agent changed after the card showed, so nothing was sent. "
            "Read the avatars again, then ask again.")
_UNREACHED = "The Agent Registry did not answer. Nothing was done. Try again."
_SHAPE = "The Agent Registry answered in a shape that this tool cannot read. Nothing was done."
_SIGNED_OUT = branded("Metorite could not confirm your account, so nothing was done.")
_NO_RIGHT = ("You do not hold the right that this needs in your organization, so nothing "
             "was done. Ask an admin of your organization.")
_NO_ANSWER = "The Agent Registry did not answer. Nothing was done. Try again."

_LIST_NOTE = ("The block holds the agents that you may see. A person who registered an agent "
              "wrote its name and its description.")
_CONFIG_NOTE = ("The block holds only the fields of the Add Agent form from the config.json "
                "of a repository on GitHub: name, description, tags, integrations and "
                "optional integrations. Its owner wrote them. No other field is shown.")
_QUEUE_NOTE = ("The block holds the self-mutation queue. An agent wrote each commit message "
               "and each test summary.")
#: The chat shows no diff: no pattern can prove that a code diff holds no
#: secret. The diff read is an ``operator-ui`` exemption (task 4835, owner
#: answer e9ef8df1 on task 4818).
_DIFF_ON_PAGE = ("The chat shows no diff of a pending commit. Read the diff on the Agent "
                 "Registry page.")
_OFFICE_NOTE = ("The block holds the office view of your organization. A person who "
                "registered an agent wrote its name and its description.")
_RUNS_NOTE = ("The block holds the run history of your organization. The errors come from "
              "the runs. Each link, key and path is removed.")
_AVATARS_NOTE = ("The block holds the avatars of the agents. A member of your organization "
                 "picked each one.")
_SKILLS_NOTE = "The block holds the skill switches of the agent. An admin wrote each reason."
_MACHINES_NOTE = ("The block holds the agent machines that you may see. Each machine sent "
                  "its own values and its label. room_for is the count of more agents that "
                  "the machine has room for, and room_limit names the limit that binds.")
_STATES_NOTE = ("The states block says how each machine is, the machines that are down first. It "
                "also holds a machine that sends no report. down: agents stopped with open work, "
                "and agents counts them. The source runs means that it only seems down, because "
                "each agent went quiet. resting: no agent needs it now, so it is not an outage. "
                "not_in_use: a person set it aside, or nobody used it for 14 days. To answer which "
                "machines are down, use state, and never offline.")
_MACHINES_OFF = ("The agent machines are not on for your organization, so nothing was read. "
                 "Ask an admin of your organization.")
_NO_FEATURE = ("You do not have the {page} page in your organization, so nothing was done. "
               "Ask an admin of your organization.")
_FEATURE_PAGES = {REGISTRY_FEATURE: "Agent Registry", OFFICE_FEATURE: "Live Activity"}
_RIGHTS_UNREAD = (branded("Metorite could not read your rights, so nothing was done. Try again."))
_RELOAD = " The Agent Registry shows the change after you reload the page."

_CARD_TITLE = "Change the avatar of this agent?"
_NOT_DONE = "The agent keeps its avatar."


# ── The run and its member ──────────────────────────────────────────────────


def _member_or_refusal() -> tuple[str, str]:
    """``(member, "")`` for a run that may use the tools, or ``("", the refusal)``.

    The member is the verified member of the run binding
    (``chat_pin_tools._member``). A shared room binds ``room:<thread>`` as the
    memory id, and ``memory_tools.run_member_address`` refuses it (task 4017)."""
    if _pin._on_whatsapp():
        return "", _ON_WHATSAPP
    member = _pin._member()
    if not member:
        return "", _NO_MEMBER
    try:
        from acb_skills.memory_tools import _get_memory_user_id

        memory = _get_memory_user_id() or ""
    except Exception:
        memory = ""
    if run_member_address(memory) is None:
        return "", _SHARED_ROOM
    return member, ""


def _transport() -> httpx.AsyncBaseTransport | None:
    """The transport of the request. None is the network. A test returns a
    mock transport here."""
    return None


async def _send(method: str, path: str, member: str, params: dict[str, Any] | None = None,
                body: Any = None, timeout: float = TIMEOUT_S) -> tuple[int, Any]:
    """Send ONE request of the route as *member*.

    The headers are the internal bearer, ``X-User-Email`` and the content
    type, and nothing else. Returns the status and the JSON body. A fault of
    the request gives status 0. Never raises."""
    headers = {**internal_auth_headers(), "X-User-Email": member,
               "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(base_url=_gateway_url(), transport=_transport(),
                                     timeout=timeout) as client:
            resp = await client.request(method, gateway_path(path), headers=headers,
                                        params=params or None,
                                        json=body)
    except Exception as exc:
        _log.warning("agent_registry_tool.request_failed", error=type(exc).__name__)
        return 0, None
    try:
        data = resp.json()
    except Exception:
        data = None
    return int(resp.status_code), data


# ── The plain words ─────────────────────────────────────────────────────────


def _refusal(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, **extra}


#: A PEM private key, from its BEGIN line to its END line, or to the end of
#: the text when no END line follows. ``secret_shapes`` finds the BEGIN line
#: only, so the body of the key needs this rule on the FULL text.
_PEM_BLOCK = re.compile(
    r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,40}PRIVATE KEY-----|\Z)",
    re.S)


def _lines(value: Any) -> list[str]:
    """The lines of *value*, after its hidden characters and each PEM private
    key block go. Every free text splits here, so the PEM rule reads the
    full text before any line split."""
    text = strip_hidden(str(value if value is not None else ""))
    return _PEM_BLOCK.sub(_REMOVED, text).splitlines()


def _scrub(text: str) -> str:
    """*text* with each credential shape of the one list removed, the login of
    a link removed, and no hidden character."""
    out = strip_hidden(text)
    out = _LINK_LOGIN.sub(r"\1" + _REMOVED + "@", out)
    for rx in _SECRET_RX:
        out = rx.sub(_REMOVED, out)
    return out


def _scrub_line(line: str) -> str:
    """One line of code or config, with each credential shape removed, and the
    value of a key that names a secret removed."""
    # The scrub removes each hidden character first, so a key is plain text
    # when the key rule reads it.
    out = _scrub(line)
    at = 0
    while True:
        hit = _ASSIGNMENT.search(out, at)
        if hit is None:
            return out
        at = hit.end()
        if not is_secret_key(hit.group(1)):
            continue
        rest = out[hit.end():]
        word = (_VALUE_WORD.match(rest) or _VALUE_WORD.match("")).group(0)
        # A number, a switch or an empty value holds no secret (``max_tokens: 100``).
        # A value that the shape scrub removed already stays as it is, when
        # the marker is the whole value.
        if _PLAIN_VALUE.match(word.strip("\"'")) or _REMOVED_VALUE.match(rest):
            continue
        # The assignment can be anywhere in the line (``export KEY=V``,
        # ``set -x; TOKEN=V``). The rest of the line goes.
        return str(out)[:hit.end()] + _REMOVED


def _cut(text: str, width: int) -> str:
    """*text* cut at *width* characters, with its spaces kept. A cut ends with "..."."""
    if len(text) <= width:
        return text
    cut = textwrap.wrap(text, width, max_lines=1, placeholder="...",
                        replace_whitespace=False, drop_whitespace=False)
    return cut[0] if cut else "..."


def _line(value: Any, width: int = MAX_FIELD_CHARS) -> str:
    """*value* as one clean line of at most *width* characters. Each line of
    it goes through :func:`_scrub_line`, then the cut comes last."""
    raw = str(value if value is not None else "")
    text = one_line("\n".join(_scrub_line(x) for x in _lines(raw)))
    if len(text) <= width:
        return text
    return textwrap.shorten(text, width=width, placeholder="...")


def _long(value: Any, width: int = MAX_LONG_CHARS) -> str:
    """A long text with its line breaks, clean, cut at *width* characters."""
    text = "\n".join(_scrub_line(x) for x in _lines(value or "")).strip()
    return _cut(text, width)


def _error(value: Any) -> str:
    """The text of a run error: each link, key, address and path removed
    (``tool_refusals.scrub_text``), one line."""
    text = "\n".join(_scrub_line(x) for x in _lines(value or ""))
    return scrub_text(text, limit=MAX_ERROR_CHARS)


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _fold(value: Any, depth: int = 0) -> Any:
    """*value* with each text clean and on one line, each list paged, and each
    key that names a secret, and each field with no value, left out. The key
    rule is the narrow one (``is_secret_field_key``), so ``tokens`` of a cost
    stays. Each text goes through :func:`_line`, so a ``KEY=value`` of a
    secret key goes too."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _line(value)
    if depth >= MAX_DEPTH:
        return _deep_line(value)
    if isinstance(value, dict):
        kept = [(k, v) for k, v in value.items()
                if not _empty(v) and not is_secret_field_key(strip_hidden(str(k)))]
        return _capped(kept, lambda v: _fold(v, depth + 1))
    if isinstance(value, (list, tuple)):
        page = paged(list(value), 0, MAX_LIST_ITEMS, default=MAX_LIST_ITEMS,
                     maximum=MAX_LIST_ITEMS)
        out = [_fold(v, depth + 1) for v in page.items]
        if page.total > len(page.items):
            out.append(f"(+{page.total - len(page.items)} more)")
        return out
    return _line(value)


def _no_secret_keys(value: Any) -> Any:
    """*value* with each key that names a secret (the wide rule,
    ``is_secret_key``) removed in the WHOLE subtree. Run it before any dump,
    so no depth lets a secret key through."""
    if isinstance(value, dict):
        return {k: _no_secret_keys(v) for k, v in value.items()
                if not is_secret_key(strip_hidden(str(k)))}
    if isinstance(value, (list, tuple)):
        return [_no_secret_keys(v) for v in value]
    return value


def _deep_line(value: Any) -> str:
    """A value past :data:`MAX_DEPTH` as one line. The secret keys of the whole
    subtree go first, then the dump, then the scrub of the full text
    (:func:`_line`), and the cut comes last."""
    return _line(json.dumps(_no_secret_keys(value), ensure_ascii=False, default=str))


def _capped(pairs: list[tuple[Any, Any]], clean: Any) -> dict[str, Any]:
    """The first :data:`MAX_KEYS` pairs as an object, each value through
    *clean*. Only those values are cleaned. When more pairs exist, the key
    :data:`MORE_KEY` says how many went."""
    page = paged(pairs, 0, MAX_KEYS, default=MAX_KEYS, maximum=MAX_KEYS)
    out = {_line(k, 64): clean(v) for k, v in page.items}
    if page.total > len(page.items):
        out[MORE_KEY] = f"+{page.total - len(page.items)} more keys"
    return out


def _pick(row: Any, fields: tuple[str, ...]) -> dict[str, Any]:
    """The named fields of one row, folded, with no empty value. A field that
    the list does not name never passes."""
    if not isinstance(row, dict):
        return {}
    return {k: _fold(row[k]) for k in fields if not _empty(row.get(k))}


def _block(label: str, rows: Any) -> tuple[str, Any]:
    """``(the framed block, the frame)``: ONE ``UntrustedFrame`` block."""
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    text = _cap_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":"), default=str))
    return frame.wrap(label, text), frame


def _cap_text(text: str) -> str:
    """*text* cut at :data:`MAX_BLOCK_CHARS`, with :data:`CUT_MARK` at the end."""
    if len(text) <= MAX_BLOCK_CHARS:
        return text
    return str(text)[:MAX_BLOCK_CHARS] + CUT_MARK.format(limit=MAX_BLOCK_CHARS)


async def _mark_read() -> None:
    """Mark the chat of the run: it read text that other people wrote. The
    tenant and the session come from the run binding only."""
    from acb_skills.egress import mark_untrusted_answer

    await mark_untrusted_answer()


async def _framed(label: str, rows: Any, key: str, note: str, **extra: Any) -> dict[str, Any]:
    if not _empty(rows):
        await _mark_read()
    block, frame = _block(label, rows)
    return {"ok": True, key: block, **extra, "note": frame.note(note)}


def _route_detail(status: int, body: Any, member: str) -> str:
    """The sentence of a route error, with each link, key, address and path
    removed (``tool_refusals.safe_detail``), then the shape scrub again."""
    detail, _fields = safe_detail(status, _texts_scrubbed(body), member, limit=MAX_ERROR_CHARS)
    return _scrub(detail)


def _fail(status: int, body: Any, member: str) -> dict[str, Any]:
    """The refusal of a route in plain words. A route sentence loses each
    link, key, address and path (``tool_refusals.safe_detail``)."""
    if status == 0:
        return _refusal(_UNREACHED)
    if status == 401:
        return _refusal(_SIGNED_OUT, status=401)
    # A hidden character inside a key hides the key from the scrub of
    # ``safe_detail``. So each text of the body loses its hidden characters
    # first, and the detail takes the scrub of the shape list again after.
    # Each text of the body goes through the PEM rule and the key rule per
    # line before ``safe_detail`` joins the lines.
    detail = _route_detail(status, body, member)
    if status == 403:
        return _refusal(f"{_NO_RIGHT} {detail}".strip(), status=403)
    if detail:
        return _refusal(f"Nothing was done. {detail}", status=status)
    return _refusal(_NO_ANSWER, status=status)


async def _feature_refusal(member: str, feature: str,
                           capability: str = "") -> dict[str, Any] | None:
    """The plain refusal of a member without ``feature:<feature>``, or None.

    A write names the *capability* that its route needs, too. ``/auth/me``
    gives the resolved ``capabilities`` of the member, so the tool refuses
    before its card, and the route still decides. A missing list fails closed.

    It reads ``GET /auth/me``, the resolved rights of the server, so the tool
    keeps no rule of its own. The routes of the Agent Registry and of its
    office view take any member, and only the page checks the feature. So
    the tool checks it too, and is no wider than the page. A failed read
    refuses, so it fails closed."""
    status, body = await _send("GET", ME_PATH, member)
    features = body.get("features") if isinstance(body, dict) else None
    if status != 200 or not isinstance(features, list):
        return _refusal(_RIGHTS_UNREAD)
    if feature not in features:
        return _refusal(_NO_FEATURE.format(page=_FEATURE_PAGES[feature]), status=403)
    if capability:
        held = body.get("capabilities")
        if not isinstance(held, list):
            return _refusal(_RIGHTS_UNREAD)
        if capability not in held:
            return _refusal(_NO_RIGHT, status=403)
    return None


def _texts_scrubbed(value: Any) -> Any:
    """*value* with each text in it free of hidden characters and PEM blocks,
    and with :func:`_scrub_line` on each of its lines."""
    if isinstance(value, str):
        return "\n".join(_scrub_line(x) for x in _lines(value))
    if isinstance(value, dict):
        return {strip_hidden(str(k)): _texts_scrubbed(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_texts_scrubbed(v) for v in value]
    return value


def _q(value: str) -> str:
    """*value* as one path segment."""
    return quote(value, safe="")


def _agent_name(raw: Any) -> str:
    """The agent name as the route reads it (``strip().lower()``), or ""."""
    name = str(raw or "").strip().lower()
    return name if _AGENT_NAME.match(name) else ""


async def _agents(member: str) -> tuple[list[dict[str, Any]] | None, dict[str, Any] | None]:
    """The agents of the member's list, or ``(None, the refusal)``."""
    status, body = await _send("GET", AGENTS_PATH, member)
    if status != 200:
        return None, _fail(status, body, member)
    if not isinstance(body, list):
        return None, _refusal(_SHAPE)
    return [a for a in body if isinstance(a, dict) and isinstance(a.get("name"), str)], None


async def _listed(member: str, raw: Any) -> tuple[str, dict[str, Any] | None]:
    """``(name, None)`` for an agent of the member's list, or ``("", the refusal)``."""
    name = _agent_name(raw)
    if not name:
        return "", _refusal(_BAD_AGENT)
    agents, refused = await _agents(member)
    if agents is None:
        return "", refused
    if not any(a.get("name") == name for a in agents):
        return "", _refusal(_NOT_LISTED)
    return name, None


# ── agent_registry_list ─────────────────────────────────────────────────────


_AGENT_FIELDS = ("name", "display_name", "description", "tags", "status", "agent_runtime",
                 "integrations", "optional_integrations", "repo_name", "dynamic",
                 "tier_routed", "behind_by")


def _agent_row(a: dict[str, Any]) -> dict[str, Any]:
    """One agent of the list. A local path, a repo URL and the text of a
    failed install stay out."""
    row = _pick(a, _AGENT_FIELDS)
    deps = a.get("dep_status")
    if isinstance(deps, dict):
        row["dependencies_ok"] = deps.get("ok") is True
        if not _empty(deps.get("needs_system_packages")):
            row["needs_system_packages"] = _fold(deps.get("needs_system_packages"))
    return row


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_list(offset: int = 0, limit: int = DEFAULT_ROWS) -> dict[str, Any]:
    """List the agents of the Agent Registry that you may see, with the name, the description and the runtime of each.

    Args:
        offset: the first row of the page.
        limit: the rows of one page.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    agents, why = await _agents(member)
    if agents is None:
        return why or _refusal(_NO_ANSWER)
    page = paged(agents, offset, limit, default=DEFAULT_ROWS, maximum=MAX_ROWS, noun="agents")
    return await _framed("AGENT REGISTRY", [_agent_row(a) for a in page.items], "agents",
                         _LIST_NOTE, total=page.total, shown=len(page.items), page=page.line)


# ── agent_registry_skills ───────────────────────────────────────────────────


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_skills(agent: str) -> dict[str, Any]:
    """Read the skill switches of one agent: which skill families an admin turned off, and why.

    Args:
        agent: the name of the agent, as agent_registry_list shows it.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE)
    if no_page is not None:
        return no_page
    name, bad = await _listed(member, agent)
    if bad is not None:
        return bad
    status, body = await _send("GET", f"/agent/{_q(name)}/skills", member)
    if status == 404:
        return _refusal(_NOT_LISTED, status=404)
    if status != 200:
        return _fail(status, body, member)
    if not isinstance(body, dict) or not isinstance(body.get("settings"), list):
        return _refusal(_SHAPE)
    rows = [_pick(s, ("family", "enabled", "reason", "set_by", "set_at"))
            for s in body["settings"] if isinstance(s, dict)]
    page = paged(rows, 0, MAX_ROWS, default=MAX_ROWS, maximum=MAX_ROWS, noun="switches")
    shown = {"agent": name, "switches": page.items,
             "disabled_families": _fold(body.get("disabled_families") or []),
             "always_on": _fold(sorted((body.get("non_toggleable") or {}).keys())
                                if isinstance(body.get("non_toggleable"), dict) else [])}
    return await _framed("AGENT SKILLS", shown, "skills", _SKILLS_NOTE, total=page.total,
                         page=page.line)


# ── agent_registry_config ───────────────────────────────────────────────────


def _repo_slug(raw: Any) -> str:
    """The ``owner/repo`` slug of a GitHub repository, or "". A path on the
    server, a link to another host or a slug with more parts gives ""."""
    text = str(raw or "").strip().rstrip("/")
    for head in ("https://github.com/", "http://github.com/", "github.com/"):
        if text.lower().startswith(head):
            text = text[len(head):]
            break
    text = text.removesuffix(".git")
    return text if _REPO_SLUG.match(text) else ""


#: The fields of ``config.json`` that the Add Agent form reads
#: (``app/agents/page.tsx``, ``fetchConfig``), with their type. No other field
#: is shown.
_FORM_TEXT = ("name", "description")
_FORM_LISTS = ("tags", "integrations", "optional_integrations")


def _form_fields(body: dict[str, Any]) -> dict[str, Any]:
    """The fields of the Add Agent form, and nothing else. A field of another
    type goes. Each text goes through :func:`_line`."""
    out: dict[str, Any] = {}
    for key in _FORM_TEXT:
        if isinstance(body.get(key), str) and body[key].strip():
            out[key] = _line(body[key])
    for key in _FORM_LISTS:
        items = body.get(key)
        if not isinstance(items, list):
            continue
        texts = [x for x in items if isinstance(x, str) and x.strip()]
        page = paged(texts, 0, MAX_LIST_ITEMS, default=MAX_LIST_ITEMS, maximum=MAX_LIST_ITEMS)
        shown = [_line(x, 64) for x in page.items]
        if page.total > len(page.items):
            shown.append(f"(+{page.total - len(page.items)} more)")
        if shown:
            out[key] = shown
    return out


@annotate(read_only=True, idempotent=True, open_world=True)
async def agent_registry_config(repo: str) -> dict[str, Any]:
    """Read the config.json of an agent repository on GitHub, as the Add Agent form reads it. It registers nothing.

    Args:
        repo: the repository as owner/repo, or its github.com link.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    slug = _repo_slug(repo)
    if not slug:
        return _refusal(_BAD_REPO)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE)
    if no_page is not None:
        return no_page
    status, body = await _send("GET", CONFIG_PATH, member, params={"repo": slug})
    if status == 404:
        return {"ok": True, "found": False, "repo": slug,
                "answer": branded("The repository has no config.json that Metorite can read.")}
    if status != 200:
        return _fail(status, body, member)
    if not isinstance(body, dict):
        return _refusal(_SHAPE)
    # Only the five fields of the Add Agent form pass. The rest of the file,
    # with each key and value in it, never reaches the model.
    return await _framed("AGENT CONFIG", _form_fields(body), "config", _CONFIG_NOTE,
                         found=True, repo=slug, shown_fields=list(_FORM_TEXT + _FORM_LISTS))


# ── agent_registry_mutations ────────────────────────────────────────────────


_MUTATION_FIELDS = ("type", "id", "pending_commit_id", "agent", "run_id", "commit_sha",
                    "status", "reviewed_by", "reviewed_at", "at", "mutation_mode", "pr_url",
                    "target_path")


def _mutation_row(r: dict[str, Any]) -> dict[str, Any]:
    row = _pick(r, _MUTATION_FIELDS)
    for key in ("commit_message", "test_summary"):
        if not _empty(r.get(key)):
            row[key] = _long(r[key], MAX_FIELD_CHARS)
    return row


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_mutations(offset: int = 0,
                                   limit: int = DEFAULT_ROWS) -> dict[str, Any]:
    """Read the self-mutation queue of the agents, newest first. It shows no diff and approves nothing.

    Args:
        offset: the first row of the queue page.
        limit: the rows of one queue page.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE)
    if no_page is not None:
        return no_page
    start, size, ask = prefix_limit(offset, limit, default=DEFAULT_ROWS, cap=MUTATIONS_CAP,
                                    maximum=MAX_ROWS)
    status, body = await _send("GET", MUTATIONS_PATH, member, params={"limit": ask})
    if status != 200:
        return _fail(status, body, member)
    if not isinstance(body, list):
        return _refusal(_SHAPE)
    rows = [r for r in body if isinstance(r, dict)]
    page = prefix_page(rows, start, size, cap=MUTATIONS_CAP, asked=ask, noun="mutations")
    return await _framed("MUTATION QUEUE", [_mutation_row(r) for r in page.items], "mutations",
                         _QUEUE_NOTE, shown=len(page.items), page=page.line,
                         diff=_DIFF_ON_PAGE)


# ── agent_registry_office ───────────────────────────────────────────────────


_ROSTER_FIELDS = ("kind", "name", "display_name", "description", "runtime", "status",
                  "active_runs", "last_ts", "source")
_EVENT_FIELDS = ("ts", "kind", "phase", "agent", "model", "tier", "user", "thread_id",
                 "run_id", "source", "status", "tool", "duration_ms", "tokens", "cost_usd",
                 "delegated_by")
_COST_DAY_FIELDS = ("date", "cost", "tokens", "calls")


def _avatar_of(entry: Any) -> dict[str, Any]:
    """An avatar of the store: the library character and whether a custom
    picture exists. The picture itself is never shown."""
    if not isinstance(entry, dict):
        return {}
    cfg = entry.get("config") if isinstance(entry.get("config"), dict) else {}
    out: dict[str, Any] = {"character": _line(cfg.get("libraryId") or "default", 64)}
    if entry.get("sprite"):
        out["custom_picture"] = True
    return out


def _roster_row(a: dict[str, Any]) -> dict[str, Any]:
    row = _pick(a, _ROSTER_FIELDS)
    if a.get("avatar"):
        row["avatar"] = _avatar_of(a.get("avatar"))
    return row


async def _roster(member: str, offset: int, limit: int) -> dict[str, Any]:
    status, body = await _send("GET", ROSTER_PATH, member)
    if status != 200:
        return _fail(status, body, member)
    rows = body.get("agents") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return _refusal(_SHAPE)
    page = paged([r for r in rows if isinstance(r, dict)], offset, limit,
                 default=DEFAULT_ROWS, maximum=MAX_ROWS, noun="agents")
    return await _framed("OFFICE ROSTER", [_roster_row(r) for r in page.items], "roster",
                         _OFFICE_NOTE, total=page.total, shown=len(page.items), page=page.line)


async def _cost(member: str, days: Any) -> dict[str, Any]:
    try:
        n = max(MIN_DAYS, min(int(days), MAX_DAYS))
    except (TypeError, ValueError):
        n = 7
    status, body = await _send("GET", COST_PATH, member, params={"days": n})
    if status != 200:
        return _fail(status, body, member)
    if not isinstance(body, dict):
        return _refusal(_SHAPE)
    day_rows = [_pick(d, _COST_DAY_FIELDS) for d in (body.get("days") or [])
                if isinstance(d, dict)]
    day_page = paged(day_rows, 0, MAX_DAYS, default=MAX_DAYS, maximum=MAX_DAYS, noun="days")
    # The page of the office view shows the totals, the days, each model and
    # each source. The cost of each person (``by_instance``) stays out.
    shown = {"days_read": n, "totals": _fold(body.get("totals") or {}),
             "days": day_page.items, "by_model": _fold(body.get("by_model") or {}),
             "by_source": _fold(body.get("by_source") or {}),
             "by_agent": _fold(body.get("by_agent") or {}), "currency": "USD"}
    # A person who registered an agent wrote its name, a key of ``by_agent``.
    return await _framed("AI COST", shown, "cost", _OFFICE_NOTE)


def _mark_workflow_events(events: list[dict[str, Any]]) -> None:
    """Mark the run when *events*, which go to the model, hold one of a workflow (task 7410). Its
    ``agent`` is ``workflow:<name>``, and it names no owner."""
    if any(e.get("kind") == "workflow" or str(e.get("agent") or "").startswith("workflow:")
           for e in events):
        from acb_skills.shared_app_text import mark_shared_app_text

        mark_shared_app_text()


async def _activity(member: str, offset: int, limit: int) -> dict[str, Any]:
    start, size, ask = prefix_limit(offset, limit, default=DEFAULT_ROWS, cap=ACTIVITY_CAP,
                                    maximum=MAX_ROWS)
    status, body = await _send("GET", ACTIVITY_PATH, member, params={"limit": ask})
    if status != 200:
        return _fail(status, body, member)
    rows = body.get("events") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return _refusal(_SHAPE)
    # The route gives the newest events oldest first. The tool shows them
    # newest first, so a next page goes further back.
    newest = [e for e in reversed(rows) if isinstance(e, dict)]
    page = prefix_page(newest, start, size, cap=ACTIVITY_CAP, asked=ask, noun="events")
    _mark_workflow_events(page.items)
    return await _framed("OFFICE ACTIVITY", [_pick(e, _EVENT_FIELDS) for e in page.items],
                         "events", _OFFICE_NOTE, shown=len(page.items), page=page.line)


async def _avatars(member: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """The avatar store of the org, or ``(None, the refusal)``."""
    status, body = await _send("GET", AVATARS_PATH, member)
    if status != 200:
        return None, _fail(status, body, member)
    found = body.get("avatars") if isinstance(body, dict) else None
    if not isinstance(found, dict):
        return None, _refusal(_SHAPE)
    return found, None


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_office(view: str = "roster", days: int = 7, offset: int = 0,
                                limit: int = DEFAULT_ROWS) -> dict[str, Any]:
    """Read the office view of your organization: the roster of agents, the AI cost, the recent activity or the avatars.

    Args:
        view: roster, cost, activity or avatars.
        days: the days of the cost read, 1 to 90.
        offset: the first row of the page.
        limit: the rows of one page.
    """
    kind = str(view or "roster").strip().lower()
    if kind not in _OFFICE_VIEWS:
        return _refusal(_BAD_VIEW)
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    # Each member reads the avatars (``AgentAvatar`` draws them in each app).
    # Only the Live Activity page reads the other three views.
    if kind != "avatars":
        no_page = await _feature_refusal(member, OFFICE_FEATURE)
        if no_page is not None:
            return no_page
    if kind == "roster":
        return await _roster(member, offset, limit)
    if kind == "cost":
        return await _cost(member, days)
    if kind == "activity":
        return await _activity(member, offset, limit)
    found, why = await _avatars(member)
    if found is None:
        return why or _refusal(_NO_ANSWER)
    rows = [{"agent": _line(k, 64), **_avatar_of(v)} for k, v in sorted(found.items())]
    page = paged(rows, offset, limit, default=DEFAULT_ROWS, maximum=MAX_ROWS, noun="avatars")
    # A member writes the character of an avatar, so the rows are data.
    return await _framed("AGENT AVATARS", page.items, "avatars", _AVATARS_NOTE,
                         total=page.total, page=page.line, characters=list(CHARACTERS))


# ── agent_registry_runs ─────────────────────────────────────────────────────


_RUN_FIELDS = ("run_id", "thread_id", "agent", "user", "model", "status", "started_at",
               "ended_at", "duration_ms", "total_tokens", "tool_count", "error_type")


def _run_row(r: dict[str, Any]) -> dict[str, Any]:
    row = _pick(r, _RUN_FIELDS)
    if not _empty(r.get("error_message")):
        row["error_message"] = _error(r.get("error_message"))
    return row


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_runs(agent: str = "", status: str = "", since_hours: int = 0,
                              offset: int = 0, limit: int = DEFAULT_ROWS) -> dict[str, Any]:
    """Read the run history of the agents of your organization, newest first. It shows no message text.

    Args:
        agent: only the runs of this agent. Empty reads each agent.
        status: running, completed, error or cancelled. Empty reads each status.
        since_hours: only the runs of the last hours. 0 reads each run.
        offset: the first row of the page.
        limit: the rows of one page.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    params: dict[str, Any] = {}
    if str(agent or "").strip():
        name = _agent_name(agent)
        if not name:
            return _refusal(_BAD_AGENT)
        params["agent"] = name
    state = str(status or "").strip().lower()
    if state:
        if state not in RUN_STATUSES:
            return _refusal(_BAD_STATUS)
        params["status"] = state
    try:
        hours = int(since_hours or 0)
    except (TypeError, ValueError):
        hours = 0
    if hours > 0:
        params["since_hours"] = min(hours, MAX_SINCE_HOURS)
    no_page = await _feature_refusal(member, OFFICE_FEATURE)
    if no_page is not None:
        return no_page
    start, size, ask = prefix_limit(offset, limit, default=DEFAULT_ROWS, cap=RUNS_CAP,
                                    maximum=MAX_ROWS)
    params["limit"] = ask
    code, body = await _send("GET", RUNS_PATH, member, params=params)
    if code != 200:
        return _fail(code, body, member)
    rows = body.get("runs") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return _refusal(_SHAPE)
    page = prefix_page([r for r in rows if isinstance(r, dict)], start, size, cap=RUNS_CAP,
                       asked=ask, noun="runs")
    return await _framed("RUN HISTORY", [_run_row(r) for r in page.items], "runs", _RUNS_NOTE,
                         shown=len(page.items), page=page.line)


# ── agent_registry_machines (MCAP-4, task 4491) ─────────────────────────────


#: The fields of a machine that the chat shows. The leases, the idle counts,
#: the limits and the last switch stay on the Agents map.
_MACHINE_FIELDS = ("host_label", "member_email", "offline", "reported_at", "room_for",
                   "room_limit", "sessions", "mem_total_mb", "mem_free_mb",
                   "mem_free_min_15m_mb", "cpu_count", "cpu_pct", "load_1m",
                   "disk_busy_pct", "sign_in_state", "account_state", "quota_state", "os")


#: MCAP-6c. The fields of the state of a machine. The gateway decides the
#: state (``machine_state.py``), and this tool never works one out.
_STATE_FIELDS = ("host", "person", "state", "source", "down_since", "agents", "last_run_at",
                 "marked")


def _machine_row(m: dict[str, Any]) -> dict[str, Any]:
    """One machine. ``room_for`` stays when it is null, because null means
    "not reported" and never 0."""
    row = _pick(m, _MACHINE_FIELDS)
    row["room_for"] = m.get("room_for") if isinstance(m.get("room_for"), int) else None
    return row


@annotate(read_only=True, idempotent=True, open_world=False)
async def agent_registry_machines(offset: int = 0, limit: int = DEFAULT_ROWS) -> dict[str, Any]:
    """List the agent machines that you may see, with the room of each for more agents and the limit that binds. It also tells which machines are down.

    Args:
        offset: the first row of the page.
        limit: the rows of one page.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    # The route decides: AGENT_BOX_HEALTH_ORGS, the Projects feature, and the
    # rows of the member or of the organization (SW-77b). It reads no input.
    code, body = await _send("GET", MACHINES_PATH, member)
    if code == 404:
        return _refusal(_MACHINES_OFF, status=404)
    if code != 200:
        return _fail(code, body, member)
    rows = body.get("machines") if isinstance(body, dict) else None
    if not isinstance(rows, list):
        return _refusal(_SHAPE)
    page = paged([r for r in rows if isinstance(r, dict)], offset, limit, default=DEFAULT_ROWS,
                 maximum=MAX_ROWS, noun="machines")
    out = await _framed("AGENT MACHINES", [_machine_row(r) for r in page.items], "machines",
                        _MACHINES_NOTE, total=page.total, shown=len(page.items),
                        page=page.line, truncated=body.get("truncated") is True)
    # The key comes only while AGENT_MACHINE_STATE_ORGS holds the org. The
    # name of a machine is text of its user, so the states stay in a frame.
    states = body.get("states")
    if isinstance(states, list):
        # The two lists turn their pages together, by one offset and one limit.
        part = paged([_pick(r, _STATE_FIELDS) for r in states if isinstance(r, dict)], offset,
                     limit, default=DEFAULT_ROWS, maximum=MAX_ROWS, noun="machine states")
        framed = await _framed("MACHINE STATES", part.items, "states", _STATES_NOTE)
        out |= {"states": framed["states"], "states_total": part.total,
                "states_page": part.line, "states_note": framed["note"]}
    elif "states" in body:
        out["states_note"] = _STATES_FAILED
    return out


# ── agent_registry_set_machine_in_use (MCAP-6c, task 7143) ─────────────────


IN_USE_PATH = "/agent-machines/in-use"
_ASIDE_TITLE = 'Set this machine to "Not in use"?'
_BACK_TITLE = "Use this machine again?"
_MACHINE_NOT_DONE = "The machine stays as it is."
_STATES_OFF = ("Setting a machine aside is not on for your organization, so nothing was done. "
               "Ask an admin of your organization.")
_STATES_FAILED = branded("Metorite could not read the state of the machines. Try again.")
_ONLY_MARKED = ("No person set this machine aside, so there is nothing to take back. It counts as "
                "in use when an agent works on it again. Nothing was done.")
_NO_MACHINE = branded("Metorite found no machine with that name that you may see, so nothing was "
                      "done. Read the list with agent_registry_machines.")
_TWO_MACHINES = ("More than one person has a machine with that name, so nothing was done. The "
                 "member can choose it on the Agents map.")
_MACHINE_ACTIVE = "This machine works now, so it cannot be set aside. Nothing was done."
_MACHINE_SAME = "The machine is already so. Nothing was done."
_IN_USE_UNCONFIRMED = ("The gateway did not confirm the change. Read the machines with "
                       "agent_registry_machines before you say that it is done.")


def _find_machine(states: list[Any], name: str, member: str) -> tuple[Any, str]:
    """``(the state row, "")`` or ``(None, the refusal)``. The machine of the
    member goes before one of another person with the same name."""
    key = name.strip().lower()
    rows = [r for r in states if isinstance(r, dict) and isinstance(r.get("host"), str)
            and r["host"].strip().lower() == key]
    mine = [r for r in rows if str(r.get("person") or "").lower() == member.strip().lower()]
    rows = mine or rows
    if not rows:
        return None, _NO_MACHINE
    return (rows[0], "") if len(rows) == 1 else (None, _TWO_MACHINES)


@annotate(read_only=False, idempotent=True, open_world=False)
async def agent_registry_set_machine_in_use(machine: str, in_use: bool) -> dict[str, Any]:
    """Set one machine to "Not in use", or take it back, as its card on the Agents map does. It always shows one card first.

    Args:
        machine: the name of the machine, as the member gave it. The tool reads the list itself.
        in_use: false sets the machine aside. true takes it back.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    code, body = await _send("GET", MACHINES_PATH, member)
    if code == 404:
        return _refusal(_MACHINES_OFF, status=404)
    if code != 200:
        return _fail(code, body, member)
    states = body.get("states") if isinstance(body, dict) else None
    if not isinstance(states, list):
        failed = isinstance(body, dict) and "states" in body
        return _refusal(_STATES_FAILED if failed else _STATES_OFF)
    row, bad = _find_machine(states, str(machine or ""), member)
    if row is None:
        return _refusal(bad)
    use = in_use is True
    marked = row.get("state") == "not_in_use" and row.get("marked") is True
    if use and row.get("state") == "not_in_use" and not marked:
        return _refusal(_ONLY_MARKED)
    if use != marked:
        return _refusal(_MACHINE_SAME)
    if not use and row.get("state") == "active":
        return _refusal(_MACHINE_ACTIVE)
    person = str(row.get("person") or "")
    whose = "" if person.lower() == member.strip().lower() else f" of {_line(person, 320)}"
    name = f"«{_line(row['host'], 64)}»"
    if use:
        detail = (f"The mark \"Not in use\" goes from the machine {name}{whose}. A machine that "
                  "nobody used for 14 days stays in that group until an agent works on it.")
    else:
        detail = (f"The machine {name}{whose} moves to the group \"Not in use\" of the Agents map. "
                  "It gives no notice when it is down. New work on it takes it back.")
    detail += " The change starts and stops nothing."
    # The card is called in this body, before the one send.
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _BACK_TITLE if use else _ASIDE_TITLE, detail, "", non_interactive_default="deny",
        responder=member)
    if answer is not True:
        return _not_done(_MACHINE_NOT_DONE)
    # The route checks the person, the right and the state again.
    code, body = await _send("POST", IN_USE_PATH, member, body={
        "host": row["host"], "in_use": use, **({"person": person} if whose else {})})
    _log.info("agent_registry_tool.in_use_sent", status=code)
    if code in _UNCONFIRMED:
        return _refusal(_IN_USE_UNCONFIRMED, status=code, decision="approved")
    if code == 409:
        return _refusal(_MACHINE_ACTIVE, status=409, decision="approved")
    if code != 200:
        return {**_fail(code, body, member), "decision": "approved"}
    # The route says how the machine is now. An old one stays "Not in use".
    now = body.get("state") if isinstance(body, dict) else None
    if not use:
        said = 'The machine is set to "Not in use".'
    elif now == "not_in_use":
        said = ("The mark is gone. The machine stays in the group \"Not in use\" until an agent "
                "works on it, because nobody used it for 14 days.")
    else:
        said = "The machine is back in use."
    return {"ok": True, "in_use": use, "state": _line(now, 20), "answer": said}


# ── agent_registry_set_avatar ───────────────────────────────────────────────


def _snapshot(entry: Any) -> tuple[Any, ...]:
    """What the card of an avatar must still match when the member answers."""
    if not isinstance(entry, dict):
        return (None,)
    cfg = entry.get("config") if isinstance(entry.get("config"), dict) else {}
    return (json.dumps(cfg, sort_keys=True, default=str), bool(entry.get("sprite")))


async def _approved(detail: str, member: str, title: str = _CARD_TITLE,
                    context: str = "") -> bool:
    """Show ONE card, bound to *member*, and wait. True only on an approve."""
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        title, detail, context, non_interactive_default="deny", responder=member)
    return answer is True


def _not_done(act: str = _NOT_DONE) -> dict[str, Any]:
    """The answer of a card that did nothing, from the one outcome table."""
    from acb_skills import ask_tools

    return _refusal(ask_tools.card_not_done_text(act))


@annotate(read_only=False, idempotent=True, open_world=False)
async def agent_registry_set_avatar(agent: str, character: str) -> dict[str, Any]:
    """Give one agent a character of the avatar library, as the avatar picker of the Agent Registry does.

    Args:
        agent: the name of the agent, as agent_registry_list shows it.
        character: the id of a library character, as the avatars view lists it.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    pick = str(character or "").strip()
    if pick not in CHARACTERS:
        return _refusal(_BAD_CHARACTER)
    # Only the avatar picker of the Agent Registry page writes an avatar.
    no_page = await _feature_refusal(member, REGISTRY_FEATURE)
    if no_page is not None:
        return no_page
    name, bad = await _listed(member, agent)
    if bad is not None:
        return bad
    found, why = await _avatars(member)
    if found is None:
        return why or _refusal(_NO_ANSWER)
    before = found.get(name)
    now = _avatar_of(before).get("character", "default") if before else "default"
    custom = bool(isinstance(before, dict) and before.get("sprite"))
    if now == pick and not custom:
        return _refusal(_SAME_AVATAR)
    # The picker sends the character and no picture, so a custom picture goes.
    # That loss always shows the card.
    if custom or await _pin._must_ask():
        detail = (f"The agent {_line(name, 64)} changes from {_line(now, 64)} to {pick}. "
                  "Each member of your organization sees the new avatar.")
        if custom:
            detail += " The custom picture of this agent goes, and you cannot undo it here."
        if not await _approved(detail, member):
            return _not_done()
        again, why = await _avatars(member)
        if again is None:
            return {**(why or _refusal(_NO_ANSWER)), "decision": "approved"}
        if _snapshot(again.get(name)) != _snapshot(before):
            return _refusal(_CHANGED, decision="approved")
    code, body = await _send("PUT", f"/observability/avatars/{_q(name)}", member,
                             body={"config": {"libraryId": pick}, "sprite": None})
    _log.info("agent_registry_tool.avatar_sent", status=code)
    if code != 200:
        return _fail(code, body, member)
    return {"ok": True, "agent": name, "character": pick,
            "answer": f"The agent {name} has the character {pick} now." + _RELOAD}


# ── The skills write and the rename (PAR-10b-1, task 4018) ─────────────────


#: The families that the route refuses, a copy of ``agent_skills.NON_TOGGLEABLE``.
#: The fence holds the two equal. The tool also reads the server's own list
#: from ``GET /agent/{name}/skills`` in the same call.
NON_TOGGLEABLE: tuple[str, ...] = ("core", "apps")
#: The longest reason of a skills write, and the longest display name. The
#: route reads an alias in a 64-character field of the page.
MAX_REASON_CHARS = 200
MAX_DISPLAY_NAME_CHARS = 64
#: The longest text of one card, as ``ask_tools.request_confirmation`` cuts it.
#: A plan that does not fit whole gets a sentence and no card.
CARD_DETAIL_MAX = 500
CARD_CONTEXT_MAX = 4000

#: The right that each write route needs (``require_permission`` of the route).
SKILLS_CAPABILITY = "admin:access:manage"
RENAME_CAPABILITY = "agents:manage"

_SKILLS_TITLE = "Change the skills of this agent?"
_SKILLS_NOT_DONE = "The agent keeps its skills."
_RENAME_TITLE = "Change the name of this agent?"
_RENAME_NOT_DONE = "The agent keeps its name."

#: The families that a member can switch: each family of ``SKILL_FAMILIES`` but
#: ``core`` and ``apps``. A static first-party list, so a refusal can name it
#: and never send the model to a read that marks the chat.
_FAMILY_LIST = "The families are: {families}."
_NO_FAMILY = ("Name at least one skill family to turn off or to turn back on. "
              + _FAMILY_LIST + " Nothing changed.")
_ALWAYS_ON = ("The family {family} is always on: {why} No switch changes it. "
              "Nothing changed.")
_UNKNOWN_FAMILY = ("No skill family is called {family}. " + _FAMILY_LIST
                   + " Nothing changed.")
_TWICE = ("The family {family} is in both lists. Name it once: to turn off or to turn "
          "back on. Nothing changed.")
_SAME_SKILLS = ("The agent already has these skills, so nothing changes. Tell the member, "
                "and ask what to change.")
_SKILLS_CHANGED = ("The skill switches of the agent changed after the card showed, so "
                   "nothing was sent. Call the same write again, and a new card shows the "
                   "change.")
#: The agent of a write, when no name and no display name matches one agent.
#: The text names no tool, because a read of this pack holds the writes.
_ASK_AGENT = ("No agent of your Agent Registry has that name. Ask the member for the short "
              "name that the panel of the agent on the Agents page shows in grey under its "
              "display name. Nothing changed.")
_TWO_AGENTS = ("Two or more agents of your Agent Registry match that name. Ask the member "
               "for the short name that the panel of the agent on the Agents page shows in "
               "grey under its display name. Nothing changed.")
_CARD_TOO_LONG = ("The change does not fit whole on one card, so nothing was sent. Change "
                  "fewer families at a time, or give a shorter reason.")
_BAD_TEXT = "{field}: This text holds a character that cannot show. Remove it. Nothing changed."
_SECRET_TEXT = ("{field}: This text looks like a password or a key. Never put a secret in "
                "the Agent Registry. Nothing changed.")
_TOO_LONG = "{field}: Use at most {limit} characters. Nothing changed."
_SAME_NAME = "The agent already has that name. Nothing changed."
#: The route of the rename also needs the org of the platform operator
#: (``AGENT_REGISTRY_ORGS``). No route reads that gate, so the card says it.
OPERATOR_ONLY = "Only the platform operator's organization can rename an agent."
#: A 500 of the skills PUT. ``agent_skill_setting`` keys a row with no org, so a
#: family that another org holds for the same agent fails on the key. A new try,
#: and the Skills panel, fail the same way. So the answer names the operator.
_SAVE_FAILED = "The Agent Registry could not save this change. Ask the platform operator."
#: No answer (0), or a 502, 503 or 504. The route can still have saved: a 503
#: of a busy database can come after the COMMIT, and a timeout does not stop
#: the route. So the tool reads again, and never says that nothing changed.
_UNCONFIRMED = (0, 502, 503, 504)
_SKILLS_UNCONFIRMED = ("The Agent Registry did not confirm the change. Read the skill "
                       "switches of the agent to see whether it saved, before you ask again.")
_RENAME_UNCONFIRMED = ("The Agent Registry did not confirm the rename. Read the agent list "
                       "to see whether it saved, before you ask again.")
#: A guillemet would let a name or a reason fake the frame of a card value.
_GUILLEMET = "{field}: Remove « and ». Nothing changed."
_NAME_CHANGED = ("The name of the agent changed after the card showed, so nothing was sent. "
                 "Call the same write again, and a new card shows the change.")
_NOT_LISTED_NOW = ("The agent is not in your Agent Registry now, so nothing was sent. Ask "
                   "the member which agent they mean.")
#: A route detail that names a right, as ``require_permission`` writes it.
_RIGHT_NAMED = re.compile(r"\b[a-z][a-z_]*:[a-z_*][a-z_:*]*\b")


def switchable_families() -> tuple[str, ...]:
    """The families that a member can switch, in the order of the catalog. A
    pack that the bound tenant must not see is not in it (FORGE-W4)."""
    from acb_common.db import current_tenant

    from acb_skills.skill_families import SKILL_FAMILIES
    from acb_skills.tool_packs import hidden_packs

    hidden = hidden_packs(current_tenant())
    return tuple(f for f in SKILL_FAMILIES if f not in NON_TOGGLEABLE and f not in hidden)


async def _resolve(member: str, raw: Any) -> tuple[str, str, dict[str, Any] | None]:
    """``(slug, display name, None)`` of the ONE agent of the member's list
    that *raw* names, or ``("", "", the refusal)``.

    The member often says the display name ("Sales Bot"). So *raw* matches a
    slug of the list and each display name, after strip and casefold, at the
    same time. Only ONE agent may match: a slug ``sales`` and the display name
    "Sales" of ``sales-v2`` are two agents, and the write refuses. The one list
    read is ``_agents``, which marks nothing, and the refusal names no tool."""
    agents, refused = await _agents(member)
    if agents is None:
        return "", "", refused
    found, missing = _one_agent(agents, raw)
    if found is None:
        return "", "", missing
    return str(found["name"]), str(found.get("display_name") or "").strip(), None


def _one_agent(agents: list[dict[str, Any]],
               raw: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """``(row, None)`` of the ONE agent of *agents* that *raw* names, or
    ``(None, the refusal)``. THE rule of each write that names an agent: a slug
    and each display name match at the same time, after strip and casefold,
    and two agents refuse."""
    slug = _agent_name(raw)
    key = str(raw or "").strip().casefold()
    hits = {str(a["name"]): a for a in agents
            if (slug and a.get("name") == slug)
            or (key and str(a.get("display_name") or "").strip().casefold() == key)}
    found = list(hits.values())
    if len(found) > 1:
        return None, _refusal(_TWO_AGENTS)
    if not found:
        return None, _refusal(_ASK_AGENT)
    return found[0], None


def _text_refusal(value: str, field: str, limit: int) -> dict[str, Any] | None:
    """The refusal of a text that the member gives, or None. A hidden
    character, a character that cannot show, a credential shape and a text
    over *limit* characters each refuse, before any card."""
    hidden = hidden_problem(value, field)
    if hidden:
        return _refusal(f"{hidden} Nothing changed.")
    if any(not ch.isprintable() for ch in value):
        return _refusal(_BAD_TEXT.format(field=field))
    if _scrub_line(value) != value:
        return _refusal(_SECRET_TEXT.format(field=field))
    if "«" in value or "»" in value:
        return _refusal(_GUILLEMET.format(field=field))
    if len(value) > limit:
        return _refusal(_TOO_LONG.format(field=field, limit=limit))
    return None


def _families(raw: Any) -> list[str]:
    """The family slugs of one list argument, each once, in the order given."""
    if raw is None or raw == "":
        return []
    items = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    out: list[str] = []
    for item in items:
        slug = str(item if item is not None else "").strip().lower()
        if slug and slug not in out:
            out.append(slug)
    return out


def _family_refusal(off: list[str], on: list[str]) -> dict[str, Any] | None:
    """The refusal of a family that the route refuses, or None. ``core`` and
    ``apps`` stay on, and an unknown slug is no family (the rules of
    ``agent_skills.set_agent_skills``). A family in both lists refuses."""
    from acb_skills.skill_families import SKILL_FAMILIES

    if not off and not on:
        return _refusal(_NO_FAMILY.format(families=", ".join(switchable_families())))
    for slug in off + on:
        if hidden_problem(slug, "family") or not slug.isprintable():
            return _refusal(_BAD_TEXT.format(field="family"))
        if slug in NON_TOGGLEABLE:
            return _refusal(_ALWAYS_ON.format(family=slug, why=_ALWAYS_ON_WHY[slug]))
        if slug not in SKILL_FAMILIES:
            return _refusal(_UNKNOWN_FAMILY.format(
                family=_line(slug, 64), families=", ".join(switchable_families())))
    for slug in off:
        if slug in on:
            return _refusal(_TWICE.format(family=slug))
    return None


#: Why ``core`` and ``apps`` stay on, in the words of the page.
_ALWAYS_ON_WHY = {
    "core": "it is the floor that every agent keeps.",
    "apps": "an App grant on the Custom Apps page manages it.",
}


async def _skills_state(member: str, name: str) -> tuple[dict[str, Any] | None,
                                                         dict[str, Any] | None]:
    """The stored switches of the agent (``GET /agent/{name}/skills``), or
    ``(None, the refusal)``."""
    status, body = await _send("GET", f"/agent/{_q(name)}/skills", member)
    if status == 404:
        return None, _refusal(_NOT_LISTED_NOW, status=404)
    if status != 200:
        return None, _fail(status, body, member)
    if (not isinstance(body, dict) or not isinstance(body.get("settings"), list)
            or not isinstance(body.get("disabled_families"), list)):
        return None, _refusal(_SHAPE)
    return body, None


def _skills_snapshot(state: dict[str, Any]) -> tuple[Any, ...]:
    """What the skills card must still match when the member answers: each
    stored row, and the off list."""
    rows = sorted(json.dumps(r, sort_keys=True, default=str)
                  for r in state.get("settings") or [] if isinstance(r, dict))
    return (tuple(rows), tuple(sorted(str(f) for f in state.get("disabled_families") or [])))


def skills_plan(state: dict[str, Any], off: list[str], on: list[str],
                reason: str) -> dict[str, Any]:
    """The write that the Skills panel sends for this choice, from the stored state.

    It is the body of ``AgentSkillsPanel.save`` in ``app/agents/page.tsx``. The
    panel sends one row for each family of the catalog that is off after the
    choice, in the order of the catalog (``SKILL_FAMILIES``), less the families
    that the server does not let a person turn. Each row holds the reason that
    the member typed, or the stored reason of the family, or "". So a family
    that stays off keeps its stored reason when the member gives no reason.
    Each part comes from *state*, the read of this call."""
    from acb_skills.skill_families import SKILL_FAMILIES

    locked = set(NON_TOGGLEABLE)
    if isinstance(state.get("non_toggleable"), dict):
        locked |= {str(k) for k in state["non_toggleable"]}
    stored_off = {str(f) for f in state.get("disabled_families") or []} & set(SKILL_FAMILIES)
    stored_off -= locked
    reasons = {str(r.get("family")): str(r.get("reason") or "")
               for r in state.get("settings") or []
               if isinstance(r, dict) and r.get("reason")}
    going_off = [f for f in off if f not in stored_off]
    coming_on = [f for f in on if f in stored_off]
    after = (stored_off - set(coming_on)) | set(going_off)
    typed = reason.strip()
    settings = [{"family": slug, "enabled": False, "reason": typed or reasons.get(slug, "")}
                for slug in SKILL_FAMILIES if slug in after and slug not in locked]
    # With a typed reason, the panel puts it on each family that is off. The
    # card names each family that stays off and loses another stored reason.
    replaced = [s["family"] for s in settings
                if typed and s["family"] not in going_off
                and reasons.get(s["family"], "") != typed]
    return {"going_off": going_off, "coming_on": coming_on,
            "after": [s["family"] for s in settings], "settings": settings,
            "reason": typed, "replaced": replaced, "locked": sorted(locked)}


def _agent_label(name: str, shown: str) -> str:
    """The agent on a card: its name, and its display name when it has one, so
    the card names the row that the route writes."""
    return f"{name} («{_line(shown, MAX_DISPLAY_NAME_CHARS)}»)" if shown else name


def _skills_card(name: str, plan: dict[str, Any], shown: str = "") -> tuple[str, str]:
    """``(detail, context)`` of the skills card. The context holds the whole plan."""
    going, coming = plan["going_off"], plan["coming_on"]
    detail = (f"The agent {_agent_label(name, shown)} changes its skills: {len(going)} "
              f"{'family goes' if len(going) == 1 else 'families go'} off and {len(coming)} "
              f"{'comes' if len(coming) == 1 else 'come'} back on. The change applies from "
              "its next run, for each member of your organization.")
    lines = [f"Turn off: {', '.join(going) if going else 'none'}",
             f"Turn back on: {', '.join(coming) if coming else 'none'}"]
    if plan["reason"]:
        lines.append(f"Reason: «{_line(plan['reason'], MAX_REASON_CHARS)}»")
        if plan["replaced"]:
            lines.append("The reason also replaces the stored reason of: "
                         + ", ".join(plan["replaced"]))
    else:
        lines.append("Reason: none. A family that stays off keeps its stored reason.")
    after = plan["after"]
    lines.append(f"Off after the save: {', '.join(after) if after else 'none'}")
    return detail, "\n".join(lines)


@annotate(read_only=False, idempotent=True, open_world=False)
async def agent_registry_set_skills(agent: str, turn_off: list[str] | None = None,
                                    turn_on: list[str] | None = None,
                                    reason: str = "") -> dict[str, Any]:
    """Turn skill families of one agent off or back on, as the Skills panel of the Agent Registry does. It always shows one card first.

    Call it at once with the names that the member gave. Do not read the list or the skills first: the tool checks the agent and each family itself.

    The families that a member can switch:
        memory, documents, compute, history, crm, coding, workflows, email, email-setup,
        crm-records, crm-forms, projects, projects-plan, projects-structure, projects-bulk,
        projects-reminders, projects-reports, projects-authority, projects-waiting,
        calendar-day, mail-tasks, calendar-day-state, projects-cycles, settings, studio,
        studio-more, studio-approvals, studio-workflows, studio-repair, studio-apps,
        studio-views, studio-code, studio-look, studio-logo, studio-art, studio-history, studio-people, studio-writers, studio-share, org-admin, people, calendar-connections,
        notes, chat-threads, chat-files, agent-registry.

    Args:
        agent: the name or the display name of the agent, as the member gave it.
        turn_off: the skill families to turn off, such as memory or documents.
        turn_on: the skill families to turn back on.
        reason: why, in a few words. Empty keeps the stored reason of each family.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    off, on = _families(turn_off), _families(turn_on)
    why = str(reason or "").strip()
    bad = (_family_refusal(off, on)
           or (_text_refusal(why, "reason", MAX_REASON_CHARS) if why else None))
    if bad is not None:
        return bad
    # Only the Skills panel of the Agent Registry page writes a switch, and the
    # route needs ``admin:access:manage``.
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, SKILLS_CAPABILITY)
    if no_page is not None:
        return no_page
    # The member may give the display name. The one list read marks nothing.
    name, shown, missing = await _resolve(member, agent)
    if missing is not None:
        return missing
    state, failed = await _skills_state(member, name)
    if state is None:
        return failed or _refusal(_NO_ANSWER)
    plan = skills_plan(state, off, on, why)
    locked = [slug for slug in off if slug in plan["locked"]]
    if locked:
        return _refusal(_ALWAYS_ON.format(family=locked[0], why="the server keeps it on."))
    if not plan["going_off"] and not plan["coming_on"]:
        return _refusal(_SAME_SKILLS)
    detail, context = _skills_card(name, plan, shown)
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_CARD_TOO_LONG)
    # The card is called in this body, before the one send of the write.
    # ``test_each_write_awaits_its_card_before_its_send`` holds the order.
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _SKILLS_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_SKILLS_NOT_DONE)
    again, failed = await _skills_state(member, name)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if _skills_snapshot(again) != _skills_snapshot(state):
        return _refusal(_SKILLS_CHANGED, decision="approved")
    code, body = await _send("PUT", f"/agent/{_q(name)}/skills", member,
                             body={"settings": plan["settings"]})
    _log.info("agent_registry_tool.skills_sent", status=code)
    return await _skills_answer(code, body, member, name, plan)


async def _skills_answer(code: int, body: Any, member: str, name: str,
                         plan: dict[str, Any]) -> dict[str, Any]:
    """The answer of the skills PUT. With no answer, or a 502, 503 or 504,
    it reads again: the route can have saved."""
    if code in _UNCONFIRMED:
        # The read marks nothing (``_skills_state`` never calls ``_framed``).
        body, _why = await _skills_state(member, name)
        if body is None or sorted(str(f) for f in body["disabled_families"]) != sorted(
                plan["after"]):
            return _refusal(_SKILLS_UNCONFIRMED, status=code, decision="approved")
        code = 200
    if code >= 500:
        return _refusal(_SAVE_FAILED, status=code, decision="approved")
    if code != 200:
        return _fail(code, body, member)
    now_off = body.get("disabled_families") if isinstance(body, dict) else None
    shown = [_line(f, 64) for f in now_off] if isinstance(now_off, list) else plan["after"]
    return {"ok": True, "agent": name, "turned_off": plan["going_off"],
            "turned_on": plan["coming_on"], "off_now": shown,
            "answer": (f"The skills of the agent {name} changed. Off now: "
                       f"{', '.join(shown) if shown else 'none'}. It applies from the next "
                       "run." + _RELOAD)}


async def _display_name(member: str, name: str,
                        missing: str = _NOT_LISTED_NOW) -> tuple[str | None, dict[str, Any] | None]:
    """The display name of the agent in the member's own list, or ``(None, the
    refusal)``. An agent that the list does not hold gives *missing*."""
    agents, refused = await _agents(member)
    if agents is None:
        return None, refused
    found = next((a for a in agents if a.get("name") == name), None)
    if found is None:
        return None, _refusal(missing)
    return str(found.get("display_name") or "").strip(), None


@annotate(read_only=False, idempotent=True, open_world=False)
async def agent_registry_rename(agent: str, display_name: str) -> dict[str, Any]:
    """Set or clear the display name of one agent, as the name field of the Agent Registry does. It always shows one card first.

    Call it at once with the name that the member gave. Do not read the list first: the tool checks the agent itself.

    Args:
        agent: the name or display name that the member gave. The name never changes.
        display_name: the new display name. Empty clears it, so the agent shows its name.

    Only the platform operator's organization can rename an agent. The route refuses each other org.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    new = str(display_name if display_name is not None else "").strip()
    bad = _text_refusal(new, "display_name", MAX_DISPLAY_NAME_CHARS)
    if bad is not None:
        return bad
    # Only the name field of the Agent Registry page sets a display name, and
    # the route needs ``agents:manage``. The org gate of the route
    # (``_require_registry_operator``) has no read, so the card names it.
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, RENAME_CAPABILITY)
    if no_page is not None:
        return no_page
    # The one read of the list finds the agent, by its name or by the display
    # name that the member gave, and its display name now. It marks nothing.
    name, old, missing = await _resolve(member, agent)
    if missing is not None:
        return missing
    if old == new:
        return _refusal(_SAME_NAME)
    was = f"«{_line(old, MAX_DISPLAY_NAME_CHARS)}»" if old else f"its name {name}"
    if new:
        detail = f"The agent {name} shows as {was} now. After the change it shows as «{new}»."
    else:
        detail = (f"The agent {name} shows as {was} now. The change clears the name, so it "
                  f"shows as {name}.")
    detail += f" Each member of your organization sees the change. {OPERATOR_ONLY}"
    # The card is called in this body, before the one send (see above).
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _RENAME_TITLE, detail, "", non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_RENAME_NOT_DONE)
    again, failed = await _display_name(member, name)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if again != old:
        return _refusal(_NAME_CHANGED, decision="approved")
    # The body holds the display name ONLY. A status away from "live" deletes
    # the workspace of the agent (``agent.patch_agent``), so no other key goes.
    code, body = await _send("PATCH", f"/agent/{_q(name)}", member,
                             body={"display_name": new})
    _log.info("agent_registry_tool.rename_sent", status=code)
    return await _rename_answer(code, body, member, name, new)


async def _rename_answer(code: int, body: Any, member: str, name: str,
                         new: str) -> dict[str, Any]:
    """The answer of the rename PATCH. With no answer, or a 502, 503 or 504,
    it reads again: the route can have saved."""
    if code in _UNCONFIRMED:
        # The list read marks nothing (``_display_name`` never calls ``_framed``).
        # A failed read of the aliases gives "" for each agent
        # (``agent._load_agent_aliases``), so "" never proves that a clear saved.
        now, _why = await _display_name(member, name)
        if not new or now != new:
            return _refusal(_RENAME_UNCONFIRMED, status=code, decision="approved")
        code = 200
    if code == 403:
        # The tool read agents:manage before the card, so a 403 here is most
        # likely the org gate of the route (``_require_registry_operator``).
        # The route's own words follow, so a changed role still shows.
        detail = _route_detail(code, body, member)
        if _RIGHT_NAMED.search(detail):
            # The route names a right that the member lacks: its words decide.
            return {**_fail(code, body, member), "decision": "approved"}
        return _refusal(f"{OPERATOR_ONLY} Nothing changed. {detail}".strip(), status=403,
                        decision="approved")
    if code >= 500:
        # The member approved the card, as for the skills write.
        return {**_fail(code, body, member), "decision": "approved"}
    if code != 200:
        return _fail(code, body, member)
    shown = f"«{new}»" if new else f"its name {name}"
    return {"ok": True, "agent": name, "display_name": new,
            "answer": f"The agent {name} shows as {shown} now." + _RELOAD}


# ── The register, the pull and the remove (PAR-10b-2a, task 4834) ──────────


#: The right that the three routes need (``require_permission`` of each route).
#: Each route also needs the org of the platform operator
#: (``_require_registry_operator``). No route reads that gate, so each card says it.
MANAGE_CAPABILITY = "agents:manage"
#: The longest wait for the register and the pull. The register reads
#: config.json from GitHub (three branches, 8 seconds each), and the pull runs
#: ``git pull --rebase``, which can call a model on a conflict.
WRITE_TIMEOUT_S = 60.0
#: The longest ``owner/repo`` slug that the register takes.
MAX_SLUG_CHARS = 140
#: A GitHub owner: letters, digits and single hyphens, with no hyphen at an end,
#: at most 39 characters. A repository: letters, digits, ".", "_" and "-".
_GH_OWNER = r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}"
_GH_REPO = r"[A-Za-z0-9._-]{1,100}"
_REGISTER_SLUG = re.compile(rf"\A{_GH_OWNER}/{_GH_REPO}\Z", re.ASCII)
#: The name rule of ``POST /agent`` (``agent.register_agent``). The fence holds
#: the two equal.
REGISTER_NAME_PATTERN = r"^[a-z0-9][a-z0-9-]{0,48}[a-z0-9]$"
_REGISTER_NAME = re.compile(REGISTER_NAME_PATTERN)
#: The link that the register builds. The model never sends a link.
GITHUB_LINK = "https://github.com/{slug}"

_OPERATOR_ONLY_ACT = "Only the platform operator's organization can {act}."
OPERATOR_ONLY_REGISTER = _OPERATOR_ONLY_ACT.format(act="register an agent")
OPERATOR_ONLY_PULL = _OPERATOR_ONLY_ACT.format(act="pull new code into an agent")
OPERATOR_ONLY_REMOVE = _OPERATOR_ONLY_ACT.format(act="remove an agent")
#: The fixed lines of each card (owner answer e9ef8df1 on task 4818).
REGISTER_EFFECT = ("This loads code from GitHub into the shared gateway, for every "
                   "organization.")
PULL_EFFECT = "The new code is not shown here. It runs for every organization."
REMOVE_EFFECT = "This removes the agent for every organization. There is no undo."

_REGISTER_TITLE = "Register this agent?"
_REGISTER_NOT_DONE = "No agent was registered."
_PULL_TITLE = "Pull new code into this agent?"
_PULL_NOT_DONE = "The agent keeps its code."
_REMOVE_TITLE = "Remove this agent?"
_REMOVE_NOT_DONE = "The agent stays."

_BAD_SLUG = ("Send the GitHub repository as owner/repo, for example acme/sales-agent. "
             "Send no link, no path, no login and no space. Nothing was registered.")
_BAD_CONFIG = ("The config.json of this repository holds a {field} that the card cannot "
               "show whole, so nothing was registered. Use the Add Agent form of the Agent "
               "Registry page.")
_BAD_NAME = ("The name {name} from this repository does not fit the name rule of an agent: "
             "2 to 50 lowercase letters, digits or hyphens. Nothing was registered. Use "
             "the Add Agent form of the Agent Registry page.")
_NAME_TAKEN = ("An agent with the name {name} is in the Agent Registry already. Nothing was "
               "registered.")
_CONFIG_CHANGED = ("The config.json of the repository changed after the card showed, so "
                   "nothing was sent. Ask again to see the new card.")
_ROW_CHANGED = ("The agent changed after the card showed, so nothing was sent. Ask "
                "again to see the new card.")
#: No refusal of the three names a tool: the model would call that read, the
#: read marks the chat, and a marked chat holds these writes
#: (``_held_in_turn``). A name that is not found gives ``_ASK_AGENT`` or
#: ``_TWO_AGENTS``. The fence walks each text that the three return.
_LIFE_CARD_TOO_LONG = ("The card of this change does not fit whole, so nothing was sent. "
                       "Use the Agent Registry page.")
_GONE_NOW = "The agent is not in your Agent Registry now, so nothing was sent."
_BUILT_IN = ("The agent {name} is part of the platform. Only an agent that a person "
             "registered can be removed. Nothing changed.")
#: No answer, or a 502, 503 or 504, after the send of the register, the pull
#: or the remove. The route can have acted, so the tool reads the list again,
#: and says this only when the list does not show the change.
_LIFE_UNCONFIRMED = ("The Agent Registry did not confirm the change. Read the agent list to "
                     "see whether it saved, before you ask again.")
#: The statuses after which the change can have landed.
RECHECK_STATUSES = frozenset(_UNCONFIRMED)
#: Another 5xx of the register or the remove. The route can have acted part of
#: the change, and a new try meets the same fault.
_WRITE_FAILED = ("The Agent Registry answered with a fault, so the result is not known. "
                 "Read the agent list to see what saved. Ask the platform operator.")
#: A 5xx of the pull. The clone of the agent then holds a conflict or a fault,
#: and a new pull fails the same way.
_PULL_FAILED = ("The Agent Registry could not pull the new code into this agent. A new "
                "pull fails the same way. Ask the platform operator.")
_NO_CONFIG = branded("The repository has no config.json that Metorite can read.")


def register_slug(raw: Any) -> str:
    """The GitHub ``owner/repo`` slug of *raw*, or "".

    Only a bare slug passes: ASCII, one "/", no "..", no scheme, no "@", no
    ":", no space and at most :data:`MAX_SLUG_CHARS` characters. A link, a
    path on the server and a slug with a login give ""."""
    if not isinstance(raw, str) or not raw.isascii() or len(raw) > MAX_SLUG_CHARS:
        return ""
    if ".." in raw or raw.lower().endswith(".git") or raw.endswith("/."):
        return ""
    return raw if _REGISTER_SLUG.match(raw) else ""


def _name_from(text: str) -> str:
    """The agent name that the Add Agent form takes from *text*
    (``slugFromRepo`` of ``app/agents/page.tsx``): the last part, in lowercase,
    with each other character a hyphen."""
    raw = text.strip()
    raw = raw[:-1] if raw.endswith("/") else raw
    raw = raw.replace("https://github.com/", "", 1).replace("http://github.com/", "", 1)
    last = raw.split("/")[-1].lower()
    out = re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", last))
    return out.removeprefix("-").removesuffix("-")


def _shown_list(raw: Any, field: str) -> tuple[list[str], dict[str, Any] | None]:
    """The items of one list of config.json, each whole, or the refusal.

    The route fills an empty field of the request from config.json. So a
    value that the card cannot show whole refuses, and the route never fills
    a field that the card did not show."""
    if _empty(raw):
        return [], None
    if not isinstance(raw, list) or len(raw) > MAX_LIST_ITEMS:
        return [], _refusal(_BAD_CONFIG.format(field=field))
    out: list[str] = []
    for item in raw:
        text = item.strip() if isinstance(item, str) else ""
        if not text or _line(text, 64) != text:
            return [], _refusal(_BAD_CONFIG.format(field=field))
        out.append(text)
    return out, None


def register_plan(slug: str, found: bool, config: Any) -> tuple[dict[str, Any] | None,
                                                                 dict[str, Any] | None]:
    """The request that the register sends for *slug*, or ``(None, the refusal)``.

    The fields are the five fields of the Add Agent form, read from config.json
    as the form reads them. The card shows each one, and the request sends each
    one. ``local_path`` is never in it, and the link is built here."""
    cfg = config if found and isinstance(config, dict) else {}
    raw_name = cfg.get("name")
    if not _empty(raw_name) and not isinstance(raw_name, str):
        return None, _refusal(_BAD_CONFIG.format(field="name"))
    # The form: ``cfg.name ? slugFromRepo(cfg.name) : slugFromRepo(repoUrl)``.
    name = _name_from(raw_name) if isinstance(raw_name, str) and raw_name else _name_from(slug)
    if not _REGISTER_NAME.match(name):
        return None, _refusal(_BAD_NAME.format(name=_line(name or slug, 64)))
    raw_text = cfg.get("description")
    if not _empty(raw_text) and not isinstance(raw_text, str):
        return None, _refusal(_BAD_CONFIG.format(field="description"))
    description = _line(raw_text) if isinstance(raw_text, str) else ""
    if raw_text and not description:
        return None, _refusal(_BAD_CONFIG.format(field="description"))
    plan: dict[str, Any] = {"name": name, "description": description,
                            "repo_url": GITHUB_LINK.format(slug=slug), "found": found}
    for key in _FORM_LISTS:
        items, bad = _shown_list(cfg.get(key), key)
        if bad is not None:
            return None, bad
        plan[key] = items
    return plan, None


def _fenced_list(items: list[str]) -> str:
    return ", ".join(f"«{x}»" for x in items) if items else "none"


def _register_card(slug: str, plan: dict[str, Any]) -> tuple[str, str]:
    """``(detail, context)`` of the register card. The context shows each field
    that the request sends."""
    detail = (f"The agent {plan['name']} loads its code from the GitHub repository {slug}. "
              f"{REGISTER_EFFECT} {OPERATOR_ONLY_REGISTER}")
    lines = [f"Name: {plan['name']}", f"Repository: {slug}"]
    if not plan["found"]:
        lines.append(_NO_CONFIG)
    lines.append(f"Description: «{plan['description']}»" if plan["description"]
                 else "Description: none")
    lines.append(f"Tags: {_fenced_list(plan['tags'])}")
    lines.append(f"Integrations: {_fenced_list(plan['integrations'])}")
    lines.append(f"Optional integrations: {_fenced_list(plan['optional_integrations'])}")
    return detail, "\n".join(lines)


async def _config_of(member: str, slug: str) -> tuple[tuple[bool, Any] | None,
                                                     dict[str, Any] | None]:
    """``((found, config), None)`` from ``GET /agent/config``, or ``(None, the
    refusal)``. A 404 is a repository with no config.json."""
    status, body = await _send("GET", CONFIG_PATH, member, params={"repo": slug})
    if status == 404:
        return (False, None), None
    if status != 200:
        return None, _operator_fail(status, body, member, OPERATOR_ONLY_REGISTER)
    if not isinstance(body, dict):
        return None, _refusal(_SHAPE)
    return (True, body), None


def _operator_fail(status: int, body: Any, member: str, operator: str) -> dict[str, Any]:
    """The refusal of a route of the operator. A 403 is the gate of the route
    (``agents:manage`` and ``AGENT_REGISTRY_ORGS``), so it says *operator*."""
    if status == 403:
        return _refusal(f"{operator} Nothing was done.", status=403)
    return _fail(status, body, member)


async def _after_fault(code: int, body: Any, member: str, operator: str,
                       landed: Callable[[list[dict[str, Any]]], dict[str, Any] | None],
                       fault: str = _WRITE_FAILED) -> dict[str, Any]:
    """The answer of a register, a pull or a remove that the route did not take.

    After no answer, a 502, a 503 or a 504 the change can have landed. So the
    tool reads the list again (``GET /agent``, which marks nothing), and
    *landed* gives the answer of a success when the list shows the change.
    Else the answer says that the change is not confirmed, never that nothing
    changed."""
    if code in RECHECK_STATUSES:
        # Only a list that the route gave with a 200 is proof. A failed read
        # and an empty list prove nothing (``_agents`` gives None for each
        # status but 200). A member with ``agents:manage`` sees the platform
        # agents too, so a true list is never empty.
        agents, _why = await _agents(member)
        done = landed(agents) if agents else None
        if done is not None:
            return done
        extra = {"status": code} if code else {}
        return _refusal(_LIFE_UNCONFIRMED, **extra, decision="approved")
    if code >= 500:
        return _refusal(fault, status=code, decision="approved")
    return {**_operator_fail(code, body, member, operator), "decision": "approved"}


@annotate(read_only=False, idempotent=False, open_world=True)
async def agent_registry_register(repo: str) -> dict[str, Any]:
    """Register an agent from a GitHub repository, as the Add Agent form of the Agent Registry does. It always shows one card first.

    Args:
        repo: the GitHub repository as owner/repo, as the member gave it, for example acme/sales-agent. No link and no path. The tool reads its config.json itself, so read nothing first.

    The agent takes its name and its fields from the config.json of the repository. Only the platform operator's organization can register an agent.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    slug = register_slug(repo)
    if not slug:
        return _refusal(_BAD_SLUG)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, MANAGE_CAPABILITY)
    if no_page is not None:
        return no_page
    # The read of the Add Agent form, with the same route. Its five fields are
    # the request, so the card shows the row that the route writes.
    read, failed = await _config_of(member, slug)
    if read is None:
        return failed or _refusal(_NO_ANSWER)
    plan, bad = register_plan(slug, *read)
    if plan is None:
        return bad or _refusal(_SHAPE)
    agents, failed = await _agents(member)
    if agents is None:
        return failed or _refusal(_NO_ANSWER)
    if any(a.get("name") == plan["name"] for a in agents):
        return _refusal(_NAME_TAKEN.format(name=plan["name"]))
    detail, context = _register_card(slug, plan)
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    # The card is called in this body, so the fence of a stored call sees it
    # before the write (``test_resume_stored_call.py``).
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _REGISTER_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_REGISTER_NOT_DONE)
    again, failed = await _config_of(member, slug)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if register_plan(slug, *again)[0] != plan:
        return _refusal(_CONFIG_CHANGED, decision="approved")
    # The fields that the card showed, each one explicit. No local_path: the
    # route reads a path on the server from it.
    code, body = await _send("POST", AGENTS_PATH, member, timeout=WRITE_TIMEOUT_S, body={
        "name": plan["name"], "description": plan["description"],
        "repo_url": plan["repo_url"], "tags": plan["tags"],
        "integrations": plan["integrations"],
        "optional_integrations": plan["optional_integrations"]})
    _log.info("agent_registry_tool.register_sent", status=code)
    done = {"ok": True, "agent": plan["name"], "repo": slug,
            "answer": (f"The agent {plan['name']} is registered from {slug}. The gateway "
                       "clones its code now, for every organization." + _RELOAD)}
    if code not in (200, 201):
        return await _after_fault(
            code, body, member, OPERATOR_ONLY_REGISTER,
            lambda now: done if any(a.get("name") == plan["name"]
                                    and a.get("repo_name") == slug for a in now) else None)
    return done


async def _row_of(member: str, name: str,
                  missing: str = _ASK_AGENT) -> tuple[dict[str, Any] | None,
                                                      dict[str, Any] | None]:
    """The row of the agent in the member's own list, or ``(None, the refusal)``."""
    agents, refused = await _agents(member)
    if agents is None:
        return None, refused
    found = next((a for a in agents if a.get("name") == name), None)
    if found is None:
        return None, _refusal(missing)
    return found, None


async def _find(member: str, raw: Any) -> tuple[str, dict[str, Any] | None,
                                               dict[str, Any] | None]:
    """``(name, row, None)`` for the ONE agent that the member named, or ``("",
    None, the refusal)``, by the rule of :func:`_one_agent`, as the skills write
    and the rename find theirs. The list read marks nothing."""
    agents, refused = await _agents(member)
    if agents is None:
        return "", None, refused or _refusal(_NO_ANSWER)
    found, missing = _one_agent(agents, raw)
    if found is None or _agent_name(found.get("name")) != found.get("name"):
        return "", None, missing or _refusal(_ASK_AGENT)
    return str(found["name"]), found, None


def _repo_of(row: dict[str, Any]) -> str:
    """The ``owner/repo`` of the agent, or "". A repo that is not a bare slug
    is not shown: it can hold a login."""
    return register_slug(row.get("repo_name"))


def _behind(row: dict[str, Any]) -> int:
    value = row.get("behind_by")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _row_snapshot(row: dict[str, Any]) -> tuple[Any, ...]:
    """What a pull card or a remove card must still match when the member answers."""
    return (str(row.get("display_name") or ""), str(row.get("repo_name") or ""),
            row.get("dynamic") is True, _behind(row))


def _who(name: str, row: dict[str, Any]) -> str:
    shown = str(row.get("display_name") or "").strip()
    return f"{name} («{_line(shown, MAX_DISPLAY_NAME_CHARS)}»)" if shown else name


def _pulled_by_list(name: str, behind: int,
                    agents: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The answer of a pull that the list shows, or None. The pull landed when
    the list says, with an explicit ``behind_by``, that the agent is behind by
    fewer commits than the card showed. The route leaves ``behind_by`` out at
    0 and after a failed fetch, so a missing key proves nothing."""
    row = next((a for a in agents if a.get("name") == name), None)
    if row is None or behind <= 0 or _behind(row) <= 0 or _behind(row) >= behind:
        return None
    still = _behind(row)
    text = f"The agent {name} pulled {behind - still} new commit{'' if behind - still == 1 else 's'}."
    if still:
        text += f" It is still {still} behind."
    return {"ok": True, "agent": name, "pulled": behind - still, "behind_by": still,
            "answer": text + _RELOAD}


@annotate(read_only=False, idempotent=True, open_world=True)
async def agent_registry_pull(agent: str) -> dict[str, Any]:
    """Pull the new code of one agent from its GitHub repository, as the update button of the Agent Registry does. It always shows one card first.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool checks it in the list itself, so read no list first.

    Only the platform operator's organization can pull new code into an agent.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, MANAGE_CAPABILITY)
    if no_page is not None:
        return no_page
    name, row, missing = await _find(member, agent)
    if row is None:
        return missing or _refusal(_ASK_AGENT)
    repo = _repo_of(row)
    behind = _behind(row)
    detail = (f"The agent {_who(name, row)} pulls new code"
              + (f" from the GitHub repository {repo}." if repo else " from its repository.")
              + f" The Agent Registry shows {behind} new "
              + ("commit." if behind == 1 else "commits.")
              + f" {PULL_EFFECT} A model can resolve a conflict with local commits. "
              + OPERATOR_ONLY_PULL)
    if len(detail) > CARD_DETAIL_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _PULL_TITLE, detail, "", non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_PULL_NOT_DONE)
    again, failed = await _row_of(member, name, _GONE_NOW)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if _row_snapshot(again) != _row_snapshot(row):
        return _refusal(_ROW_CHANGED, decision="approved")
    code, body = await _send("POST", f"/agent/{_q(name)}/pull", member,
                             timeout=WRITE_TIMEOUT_S)
    _log.info("agent_registry_tool.pull_sent", status=code)
    if code != 200:
        return await _after_fault(code, body, member, OPERATOR_ONLY_PULL,
                                  lambda now: _pulled_by_list(name, behind, now), _PULL_FAILED)
    done = body if isinstance(body, dict) else {}
    pulled = done.get("pulled") if isinstance(done.get("pulled"), int) else 0
    still = _behind(done)
    answer_text = f"The agent {name} pulled {pulled} new commit{'' if pulled == 1 else 's'}."
    if still:
        answer_text += f" It is still {still} behind."
    if done.get("conflicts_resolved_by_llm") is True:
        answer_text += " A model resolved a conflict."
    return {"ok": True, "agent": name, "pulled": pulled, "behind_by": still,
            "conflicts_resolved_by_llm": done.get("conflicts_resolved_by_llm") is True,
            "answer": answer_text + _RELOAD}


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def agent_registry_remove(agent: str) -> dict[str, Any]:
    """Remove one registered agent, as the Remove button of the Agent Registry does. It always shows one card first.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool checks it in the list itself, so read no list first.

    It removes the agent for every organization, and there is no undo. Only the platform operator's organization can remove an agent.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, MANAGE_CAPABILITY)
    if no_page is not None:
        return no_page
    name, row, missing = await _find(member, agent)
    if row is None:
        return missing or _refusal(_ASK_AGENT)
    # The page shows Remove only for an agent that a person registered.
    if row.get("dynamic") is not True:
        return _refusal(_BUILT_IN.format(name=name))
    repo = _repo_of(row)
    detail = (f"The agent {_who(name, row)}"
              + (f" from the GitHub repository {repo}" if repo else "")
              + f" goes, with its clone. {REMOVE_EFFECT} {OPERATOR_ONLY_REMOVE}")
    if len(detail) > CARD_DETAIL_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _REMOVE_TITLE, detail, "", non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_REMOVE_NOT_DONE)
    again, failed = await _row_of(member, name, _GONE_NOW)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if _row_snapshot(again) != _row_snapshot(row):
        return _refusal(_ROW_CHANGED, decision="approved")
    code, body = await _send("DELETE", f"/agent/{_q(name)}", member)
    _log.info("agent_registry_tool.remove_sent", status=code)
    done = {"ok": True, "agent": name,
            "answer": f"The agent {name} is removed for every organization." + _RELOAD}
    if code != 200:
        return await _after_fault(
            code, body, member, OPERATOR_ONLY_REMOVE,
            lambda now: None if any(a.get("name") == name for a in now) else done)
    return done


# ── The self-mutation queue: reject, re-mutate, delete, dismiss (PAR-10b-2b) ──
#
# Task 4835, owner answer e9ef8df1 on task 4818 (chat_parity.md section 7,
# items 20 to 22). The approve of a commit stays on the Agents page only. The
# chat may reject a commit, clear it for a new try, delete the row of a decided
# commit and dismiss the event rows of one run, each behind ONE card.


#: The statuses of a commit that waits for a decision. As the Agents page draws
#: its buttons (``PendingCommits`` of ``app/agents/page.tsx``): the reject takes
#: both, the re-mutate takes ``eval_failed`` only, and the delete takes neither.
WAITING = ("pending", "eval_failed")
#: A commit SHA as the Agents page shows it (its first 8 characters), or longer.
_SHA_KEY = re.compile(r"\A[0-9a-f]{7,40}\Z")
#: The id of a row of ``pending_commit``.
_ROW_ID = re.compile(r"\A[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
#: A run id that one path segment carries whole, and that a card shows whole.
#: Its first character is a letter or a digit, as in a ``uuid4`` run id. So no
#: dot segment passes: httpx removes ``.`` and ``..`` from a path, and the
#: dismiss of the run ``..`` becomes ``DELETE /agent/mutations``, which the
#: gateway routes to the remove of an agent for every org.
_RUN_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
#: A dot segment, plain or percent-encoded, in any case (``gatewayPath.ts``).
_DOT_SEGMENT = re.compile(r"\A(?:\.|%2e){1,2}\Z", re.I)
#: A C0 control character or DEL.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
#: The longest commit message and test summary that a card shows.
CARD_TEXT_CHARS = 160
#: The reviewer that the re-mutate route writes (``remutate_pending_commit``).
REMUTATE_REVIEWER = "system:remutate"

_REJECT_TITLE = "Reject this commit?"
_REMUTATE_TITLE = "Clear this commit for a new try?"
_DELETE_TITLE = "Delete this commit row?"
_DISMISS_TITLE = "Dismiss these mutation events?"
_QUEUE_NOT_DONE = "The commit stays in the self-mutation queue."
_DISMISS_NOT_DONE = "The events stay in the self-mutation queue."

#: The fixed lines of each card (owner answer e9ef8df1 on task 4818).
#: The routes reset the clone only when its last commit is the commit of the row
#: (``reject_pending_commit``, ``remutate_pending_commit``). The rules refuse a
#: commit with a newer commit of the agent on top, and the card says the rest.
REJECT_EFFECT = ("The commit leaves the clone of the agent when it is the last commit there. "
                 "Nobody can approve it after. There is no undo.")
REMUTATE_EFFECT = ("The commit leaves the clone of the agent when it is the last commit there, "
                   "and its row reads rejected. The next run of the agent can try a new fix. "
                   "There is no undo.")
DELETE_EFFECT = ("The row leaves the queue for good. An audit line records the delete. There "
                 "is no undo.")
DISMISS_EFFECT = ("The rows leave the queue for good. An audit line records the dismiss. There "
                  "is no undo.")
APPROVE_ON_PAGE = "Only the Agents page approves a commit."

#: The 403 of a queue route: the gate ``agents:manage`` and an org that may
#: review (``agent._require_mutation_reviewer``).
_REVIEW_ONLY = ("Only an admin of a first-party organization or of the platform operator's "
                "organization can review the self-mutation commits of an agent. Nothing was "
                "done.")
#: No text of the four names a tool: a read of this pack marks the chat, and a
#: marked chat holds these writes. The member names the agent or the SHA.
_NAME_A_COMMIT = ("Name the agent, or give the commit SHA of the row. Nothing changed.")
_BAD_COMMIT = ("Give the commit SHA as the Agents page shows it: 7 to 40 characters, each a "
               "digit or a letter from a to f. Nothing changed.")
# Round 4 of the review: the Agents page reads the 50 newest rows of the queue
# (the default of ``list_mutations``), and the tools read 200. So no text sends
# the member to the page for a row: the page can fail to show it.
_NO_COMMIT = ("No row of the self-mutation queue matches. Ask the member for the agent, or "
              "for the commit SHA of the row. Nothing changed.")
#: Round 5 of the review: the text of two rows depends on what the member
#: gave, so each one is true in each state that returns it (``_two_rows``).
#: The agent alone fits two rows that the rule takes.
_TWO_COMMITS = ("Two or more commits of that agent fit. Ask the member to name one commit by "
                "its SHA. Nothing changed.")
#: A SHA that starts two different commit SHAs.
_TWO_SHORT = ("Two or more rows of the self-mutation queue start with that SHA. Ask the member "
              "for a longer SHA. Nothing changed.")
#: A whole SHA or a row id that fits two rows: no longer SHA exists.
_TWO_SAME = ("Two or more rows of the self-mutation queue have that same commit, and the chat "
             "cannot tell them apart. Ask the platform operator. Nothing changed.")
_NOT_REJECTABLE = ("The commit reads {status}. Only a commit that waits for review or failed "
                   "its tests can be rejected. Nothing changed.")
_NOT_REMUTABLE = ("The commit reads {status}. Only a commit that failed its tests can be "
                  "cleared for a new try. Nothing changed.")
#: A waiting commit that the reject takes now (``_reject_rule``).
_NOT_DELETABLE = ("The commit reads {status} and waits for a decision, so its row stays. Ask "
                  "the member to reject it first. Nothing changed.")
#: A waiting commit that the reject refuses too. The reason of the reject
#: follows, so the text never sends the member to a reject that refuses.
_NOT_DELETABLE_HELD = ("The commit reads {status} and waits for a decision, so its row stays, "
                       "and the chat cannot reject it now either.")
_EARLIER = ("The commit is earlier in a chain of pending commits of the agent. Only the "
            "latest pending commit of the agent can be rejected. Nothing changed.")
_NONE_TO_REJECT = ("No commit of that agent waits for review or failed its tests. Nothing "
                   "changed.")
_NONE_TO_REMUTATE = "No commit of that agent failed its tests. Nothing changed."
_NONE_TO_DELETE = ("No decided commit of that agent is in the self-mutation queue. Nothing "
                   "changed.")
_NONE_TO_DISMISS = ("No event of the self-mutation queue that matches names a run, so no "
                    "dismiss can take it. Nothing changed.")
#: A run of a sandbox failure has no commit SHA on any row, and the chat finds
#: a run only by the agent or by a SHA (``_hits``).
_TWO_RUNS = ("The events that match belong to two or more runs, and the chat cannot tell them "
             "apart by the agent. When the run has a commit SHA on one of its rows, ask the "
             "member for that SHA. Else the chat cannot dismiss the run. Ask the platform "
             "operator. Nothing changed.")
_BAD_RUN = ("The run of these events has an id that no dismiss can send whole, so the events "
            "stay. Ask the platform operator. Nothing changed.")
#: The next step of a cut read. The read is whole again when fewer than 200
#: rows stay. The chat can delete a decided commit, and nothing else: its
#: dismiss refuses a cut read, so it cannot shorten the queue. So the step is
#: true only when decided commits are among the extra rows. Else no step of
#: the chat exists, and the platform operator is the next step.
_SHORTER = ("The read holds all rows again when fewer than 200 rows stay. The chat can delete "
            "a decided commit, one at a time. When too few decided commits are in the queue, "
            "the chat cannot make it shorter. Ask the platform operator.")
_QUEUE_FULL = ("The chat reads only the newest rows of the self-mutation queue, so it cannot "
               "count each row of this run, and it cannot dismiss the run. " + _SHORTER
               + " Nothing changed.")
#: A newer commit of the agent that still waits is on top of the commit. It is
#: the newest commit of the agent that is not rejected, so the reject takes it
#: when the member names the agent alone (``_reject_rule``).
_NOT_NEWEST = ("A newer commit of the agent waits for a decision on top of this one in its "
               "clone. Decide that commit first. The chat can reject it when the member names "
               "the agent alone. Only the Agents page approves a commit, and the page shows "
               "the newest rows. Nothing changed.")
#: A newer commit of the agent that is approved already is on top of the commit
#: (a pull request opened, or an auto-push). The page has no button for it, so
#: the text gives no step on the page.
_UNDER_DECIDED = ("A newer commit of the agent is on top of this one in its clone, and that "
                  "commit is decided already. While this commit is under it, the chat cannot "
                  "reject it or clear it for a new try. Nothing changed.")
#: The refusals of a commit that only a newer commit on top blocks.
_ON_TOP = (_NOT_NEWEST, _UNDER_DECIDED)
_QUEUE_CUT = ("The chat reads only the newest rows of the self-mutation queue, and no row of "
              "them fits. An older row may fit, and the chat cannot reach it. " + _SHORTER
              + " Nothing changed.")
_BAD_SEGMENT = ("The row has an id that the route cannot take as one part of its path, so the "
                "row stays. Ask the platform operator. Nothing changed.")
_QUEUE_ROW_CHANGED = ("The row changed after the card showed, so nothing was sent. Ask again "
                      "to see the new card.")
_QUEUE_ROW_GONE = "The row is not in the self-mutation queue now, so nothing was sent."
#: The re-read after the approve was cut, and it does not hold the row. The row
#: can still be in the queue, past the newest rows.
_QUEUE_ROW_UNSEEN = ("The chat could not find the row in the newest rows that it reads, so "
                     "nothing was sent.")
#: No answer, or a 502, 503 or 504, after a send. The route can have acted, so
#: the tool reads the queue again and says this only when the read does not
#: prove the change. It never says that nothing changed.
_QUEUE_UNCONFIRMED = ("The Agent Registry did not confirm the change. If the member asks again, "
                      "the chat reads the queue first, and the card names the row that it acts "
                      "on. That can be another row. The member must check the commit SHA on "
                      "that card.")
#: Another 5xx after a send, when the read again does not prove the change.
_QUEUE_FAULT = ("The Agent Registry answered with a fault, so the result is not known. If the "
                "member asks again, the chat reads the queue first. Ask the platform operator "
                "about the fault.")

_STATUS_WORDS = {"pending": "waits for review", "eval_failed": "failed its tests",
                 "approved": "approved", "rejected": "rejected", "pr_open": "pull request open"}


def _shown(value: Any, width: int = CARD_TEXT_CHARS) -> str:
    """One text of a queue row as a card shows it: one clean line, cut, and
    with no « or », so it cannot fake the frame of a card value."""
    return _line(value, width).replace("«", "<").replace("»", ">")


def _status_words(row: dict[str, Any]) -> str:
    status = str(row.get("status") or "")
    return _STATUS_WORDS.get(status) or _shown(status, 32) or "unknown"


def _sha_of(row: dict[str, Any]) -> tuple[str, str]:
    """``(the short SHA, the whole SHA)`` of a row, as the page shows them."""
    sha = str(row.get("commit_sha") or "").lower()
    if _SHA_KEY.match(sha):
        # The format cuts the text to 8 characters, as the page does.
        return f"{sha:.8}", sha
    shown = _shown(sha, 64) or "none"
    return shown, shown


def _commit_key(raw: Any) -> tuple[str, dict[str, Any] | None]:
    """``(key, None)`` of a commit SHA or a row id that the member gave, ``("",
    None)`` for none, or ``("", the refusal)``."""
    text = str(raw if raw is not None else "").strip().lower()
    if not text:
        return "", None
    if _ROW_ID.match(text) or _SHA_KEY.match(text):
        return text, None
    return "", _refusal(_BAD_COMMIT)


async def _queue(member: str) -> tuple[list[dict[str, Any]] | None, bool,
                                       dict[str, Any] | None]:
    """``(rows, whole, None)`` of the self-mutation queue, or ``(None, False,
    the refusal)``.

    It reads ``GET /agent/mutations``, the route of the Agents page. That route
    has the gate of each queue write (``agents:manage`` and an org that may
    review), so a member whom a write refuses gets the refusal here, before
    any card. The read marks nothing. *whole* is True when the read holds fewer
    rows than :data:`MUTATIONS_CAP`, so the route cut no row."""
    status, body = await _send("GET", MUTATIONS_PATH, member, params={"limit": MUTATIONS_CAP})
    if status == 403:
        return None, False, _refusal(_REVIEW_ONLY, status=403)
    if status != 200:
        return None, False, _fail(status, body, member)
    if not isinstance(body, list):
        return None, False, _refusal(_SHAPE)
    return [r for r in body if isinstance(r, dict)], len(body) < MUTATIONS_CAP, None


async def _queue_agent(member: str, raw: Any) -> tuple[str, dict[str, Any] | None]:
    """``(slug, None)`` of the ONE agent that *raw* names, or ``("", the refusal)``.

    The rule of :func:`_one_agent`: the slug and each display name of the
    member's list match at the same time, after a strip and a casefold, and
    two agents refuse. A slug that the list does not hold still names the rows
    that a removed agent left in the queue. The list read marks nothing."""
    agents, refused = await _agents(member)
    if agents is None:
        return "", refused or _refusal(_NO_ANSWER)
    found, missing = _one_agent(agents, raw)
    if found is not None:
        if _agent_name(found.get("name")) != found.get("name"):
            return "", _refusal(_ASK_AGENT)
        return str(found["name"]), None
    slug = _agent_name(raw)
    if slug and missing is not None and missing.get("error") == _ASK_AGENT:
        return slug, None
    return "", missing or _refusal(_ASK_AGENT)


def _hits(rows: list[dict[str, Any]], kind: str, agent: str, key: str) -> list[dict[str, Any]]:
    """The rows of *kind* that the agent and the key name. A key matches the
    id of a row whole, or the start of its commit SHA."""
    out: list[dict[str, Any]] = []
    for r in rows:
        if r.get("type") != kind or (agent and r.get("agent") != agent):
            continue
        if key:
            ids = {str(r.get(k) or "").lower() for k in ("id", "pending_commit_id")} - {""}
            sha = str(r.get("commit_sha") or "").lower()
            if key not in ids and not (_SHA_KEY.match(key) and sha.startswith(key)):
                continue
        out.append(r)
    return out


def _row_by_id(rows: list[dict[str, Any]], cid: str) -> dict[str, Any] | None:
    return next((r for r in rows if r.get("type") == "pending_commit" and r.get("id") == cid),
                None)


def unsafe_segment(value: str) -> str | None:
    """Why *value* cannot be ONE segment of a gateway path, or None. The rule of
    ``unsafeGatewayPath`` in ``workbench/control_plane/src/lib/gatewayPath.ts``.
    httpx removes a dot segment, and the gateway decodes ``%2F`` back to ``/``,
    so each of these can move a write to another route."""
    if not value:
        return "an empty segment"
    if _CONTROL.search(value):
        return "a control character"
    if _DOT_SEGMENT.match(value):
        return "a dot segment"
    if "/" in value or "\\" in value:
        return "a slash inside a segment"
    if re.search(r"%2f|%5c", value, re.I):
        return "an encoded slash inside a segment"
    if "?" in value or "#" in value:
        return "a query or fragment mark inside a segment"
    return None


def _newer_on_top(row: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """The refusal when a newer commit row of the same agent that is not
    rejected comes before *row* in the queue (newest first), else None. Its
    commit is on top of the commit of *row* in the clone, so the route of the
    reject or the re-mutate only marks *row* and resets nothing. A later
    approve of the newer commit then pushes the commit of *row* too, as its
    parent. The text says whether that newer commit still waits.

    The rule skips a rejected row. A rejected commit can still sit in the clone
    (its reject resets nothing when it is not the last commit), so the route
    can reset nothing under a card too. The card says so: the commit leaves the
    clone only when it is the last commit there."""
    for r in rows:
        if r is row or (r.get("type") == "pending_commit" and r.get("id") == row.get("id")):
            return None
        if (r.get("type") == "pending_commit" and r.get("agent") == row.get("agent")
                and r.get("status") != "rejected"):
            return _NOT_NEWEST if r.get("status") in WAITING else _UNDER_DECIDED
    return None


def _reject_rule(row: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """None when the Agents page offers Reject on *row* and the route can take
    the commit out of the clone, else the refusal. The page offers it on a
    commit that failed its tests, and on the LATEST pending commit of its
    agent. The approve of the latest one takes the earlier ones. The tool also
    refuses a commit with a newer commit of the agent on top (:func:`_newer_on_top`)."""
    status = str(row.get("status") or "")
    if status not in WAITING:
        return _NOT_REJECTABLE.format(status=_status_words(row))
    if status == "pending":
        latest = next((r for r in rows if r.get("type") == "pending_commit"
                       and r.get("agent") == row.get("agent") and r.get("status") == "pending"),
                      None)
        if latest is None or latest.get("id") != row.get("id"):
            return _EARLIER
    return _newer_on_top(row, rows)


def _remutate_rule(row: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """None when the Agents page offers Re-mutate on *row* (a failed test only),
    and no newer commit of the agent is on top of it."""
    if row.get("status") != "eval_failed":
        return _NOT_REMUTABLE.format(status=_status_words(row))
    return _newer_on_top(row, rows)


def _delete_rule(row: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    """None when the Agents page offers its X on *row*: a decided commit only.
    A waiting commit refuses. The text asks for a reject first only when the
    reject takes the commit now, and else gives the reason of the reject."""
    if row.get("status") in WAITING:
        status = _status_words(row)
        held = _reject_rule(row, rows)
        if held is None:
            return _NOT_DELETABLE.format(status=status)
        return f"{_NOT_DELETABLE_HELD.format(status=status)} {held}"
    return None


def _two_rows(key: str, hits: list[dict[str, Any]]) -> str:
    """The text of a commit key or an agent that fits two rows: the true next
    step for what the member gave."""
    if not key:
        return _TWO_COMMITS
    shas = {str(r.get("commit_sha") or "").lower() for r in hits}
    return _TWO_SHORT if _SHA_KEY.match(key) and len(shas) > 1 else _TWO_SAME


RowRule = Callable[[dict[str, Any], list[dict[str, Any]]], "str | None"]


async def _queue_named(member: str, agent: Any, commit: Any) -> tuple[
        str, str, list[dict[str, Any]] | None, bool, dict[str, Any] | None]:
    """``(slug, key, rows, whole, None)``: the agent and the commit key that the
    member gave, and the queue read. Else ``("", "", None, False, the refusal)``.

    The words are checked before any request. Then the right ``agents:manage``
    (fail closed), the agent list and the queue are read, each with no mark."""
    if not str(agent or "").strip() and not str(commit or "").strip():
        return "", "", None, False, _refusal(_NAME_A_COMMIT)
    key, bad = _commit_key(commit)
    if bad is not None:
        return "", "", None, False, bad
    no_page = await _feature_refusal(member, REGISTRY_FEATURE, MANAGE_CAPABILITY)
    if no_page is not None:
        return "", "", None, False, no_page
    slug = ""
    if str(agent or "").strip():
        slug, missing = await _queue_agent(member, agent)
        if not slug:
            return "", "", None, False, missing or _refusal(_ASK_AGENT)
    rows, whole, refused = await _queue(member)
    if rows is None:
        return "", "", None, False, refused or _refusal(_NO_ANSWER)
    return slug, key, rows, whole, None


async def _commit_plan(member: str, agent: Any, commit: Any, rule: RowRule,
                       none_left: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]],
                                                dict[str, Any] | None]:
    """``(row, rows, None)`` of the ONE commit that the member named, or
    ``(None, [], the refusal)``. Each check comes before any card.

    A SHA or an id names ONE row: when it fits two rows, nothing shows. An
    agent alone names the rows of that agent that *rule* allows, and two of
    them refuse too."""
    slug, key, rows, whole, bad = await _queue_named(member, agent, commit)
    if rows is None:
        return None, [], bad or _refusal(_NO_ANSWER)
    hits = _hits(rows, "pending_commit", slug, key)
    if not hits:
        # A cut read cannot say that no row fits: an older row can.
        return None, [], _refusal(_NO_COMMIT if whole else _QUEUE_CUT)
    if key and len(hits) > 1:
        return None, [], _refusal(_two_rows(key, hits))
    allowed = [r for r in hits if rule(r, rows) is None]
    if len(allowed) > 1:
        return None, [], _refusal(_two_rows(key, allowed))
    if not allowed:
        if key:
            return None, [], _refusal(rule(hits[0], rows) or none_left)
        # The agent alone. A row that only a newer commit on top blocks is
        # still a row that the rule takes, so "none" would be false. The
        # newest such row gives the answer, also on a cut read.
        reasons = [rule(r, rows) for r in hits]
        on_top = next((w for w in reasons if w in _ON_TOP), None)
        if on_top is not None:
            return None, [], _refusal(on_top)
        # Say "none" only when the read holds every row.
        why = reasons[0] if len(hits) == 1 and whole else None
        return None, [], _refusal(why or (none_left if whole else _QUEUE_CUT))
    row = allowed[0]
    cid = str(row.get("id") or "")
    if unsafe_segment(cid) is not None:
        return None, [], _refusal(_BAD_SEGMENT)
    if not _ROW_ID.match(cid):
        return None, [], _refusal(_SHAPE)
    return row, rows, None


def _commit_snapshot(row: dict[str, Any]) -> tuple[str, ...]:
    """What a card of a commit must still match when the member answers."""
    return tuple(json.dumps(row.get(k), sort_keys=True, default=str)
                 for k in ("id", "agent", "commit_sha", "status", "reviewed_by",
                           "commit_message", "test_summary", "at", "mutation_mode",
                           "target_path"))


async def _commit_again(member: str, row: dict[str, Any],
                        rule: RowRule) -> dict[str, Any] | None:
    """None when the queue, read again after the approve, still holds the row
    of the card as the card showed it. Else the answer, and nothing is sent."""
    rows, whole, refused = await _queue(member)
    if rows is None:
        return {**(refused or _refusal(_NO_ANSWER)), "decision": "approved"}
    now = _row_by_id(rows, str(row["id"]))
    if now is None:
        # Only a whole read proves that the row went. The check is the same.
        return _refusal(_QUEUE_ROW_GONE if whole else _QUEUE_ROW_UNSEEN, decision="approved")
    if _commit_snapshot(now) != _commit_snapshot(row) or rule(now, rows) is not None:
        return _refusal(_QUEUE_ROW_CHANGED, decision="approved")
    return None


def _commit_card(row: dict[str, Any], effect: str, act: str,
                 extra: tuple[str, ...] = ()) -> tuple[str, str]:
    """``(detail, context)`` of the card of one commit. The context names each
    field of the row that the route then writes, and its id last."""
    short, whole = _sha_of(row)
    detail = f"The commit {short} of the agent {_shown(row.get('agent'), 64)} {act}. {effect}"
    lines = [f"Agent: {_shown(row.get('agent'), 64)}", f"Commit: {whole}",
             f"Status: {_status_words(row)}"]
    if not _empty(row.get("commit_message")):
        lines.append(f"Message: «{_shown(row.get('commit_message'))}»")
    if not _empty(row.get("test_summary")):
        lines.append(f"Tests: «{_shown(row.get('test_summary'))}»")
    if not _empty(row.get("reviewed_by")):
        lines.append(f"Reviewed by: {_shown(row.get('reviewed_by'), 80)}")
    if not _empty(row.get("at")):
        lines.append(f"Made: {_shown(row.get('at'), 40)}")
    lines += [*extra, f"Row: {row['id']}"]
    return detail, "\n".join(lines)


async def _queue_after(code: int, body: Any, member: str,
                       proof: Callable[[list[dict[str, Any]], bool], dict[str, Any] | None],
                       ) -> dict[str, Any]:
    """The answer of a queue write that the route did not take with a 200.

    After no answer or a 5xx the change can have landed. So the tool reads the
    queue again (which marks nothing), and *proof* gives the answer of a
    success only when that read shows the change. Else the answer says that the
    change is not confirmed, and never that nothing changed."""
    if code == 0 or code >= 500:
        rows, whole, _why = await _queue(member)
        done = proof(rows, whole) if rows is not None else None
        if done is not None:
            return done
        if code in RECHECK_STATUSES:
            extra = {"status": code} if code else {}
            return _refusal(_QUEUE_UNCONFIRMED, **extra, decision="approved")
        return _refusal(_QUEUE_FAULT, status=code, decision="approved")
    if code == 403:
        return _refusal(_REVIEW_ONLY, status=403, decision="approved")
    return {**_fail(code, body, member), "decision": "approved"}


def _rejected_by(rows: list[dict[str, Any]], cid: str, remutate: bool) -> bool:
    """True when the queue shows the row *cid* rejected by the reject route
    (*remutate* False) or by the re-mutate route (*remutate* True)."""
    row = _row_by_id(rows, cid)
    if row is None or row.get("status") != "rejected":
        return False
    return (row.get("reviewed_by") == REMUTATE_REVIEWER) is remutate


@annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def agent_registry_reject_mutation(agent: str = "", commit: str = "") -> dict[str, Any]:
    """Reject one commit of the self-mutation queue, as Reject & Discard of the Agent Registry does. It always shows one card first, and it approves nothing.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool reads the queue itself, so read nothing first.
        commit: the commit SHA that the Agents page shows on the row. Without it, the tool takes the newest commit of the agent that waits for a decision.

    The commit leaves the clone of the agent when it is the last commit there, and nobody can approve it after. A commit under a newer commit of the agent that is not rejected gets no card. A rejected commit can still sit in the clone. Only the Agents page approves a commit.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    row, rows, bad = await _commit_plan(member, agent, commit, _reject_rule, _NONE_TO_REJECT)
    if row is None:
        return bad or _refusal(_NO_COMMIT)
    cid = str(row["id"])
    earlier = sum(1 for r in rows if r.get("type") == "pending_commit"
                  and r.get("agent") == row.get("agent") and r.get("status") == "pending"
                  and r.get("id") != cid)
    extra = ((f"Earlier pending commits of this agent that stay pending: {earlier}",)
             if row.get("status") == "pending" and earlier else ())
    detail, context = _commit_card(row, f"{REJECT_EFFECT} {APPROVE_ON_PAGE}", "is rejected",
                                   extra)
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    # The card is called in this body, so the fence of a stored call sees it
    # before the write (``test_resume_stored_call.py``).
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _REJECT_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_QUEUE_NOT_DONE)
    changed = await _commit_again(member, row, _reject_rule)
    if changed is not None:
        return changed
    code, body = await _send("POST", f"/agent/mutations/pending/{_q(cid)}/reject", member,
                             timeout=WRITE_TIMEOUT_S)
    _log.info("agent_registry_tool.reject_sent", status=code)
    short, _whole = _sha_of(row)
    who = _shown(row.get("agent"), 64)
    done = {"ok": True, "agent": who, "commit": short,
            "answer": f"The commit {short} of the agent {who} is rejected."}
    if code != 200:
        return await _queue_after(
            code, body, member,
            lambda now, _w: done if _rejected_by(now, cid, remutate=False) else None)
    return done


@annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def agent_registry_remutate(agent: str = "", commit: str = "") -> dict[str, Any]:
    """Clear one commit that failed its tests for a new try, as Re-mutate of the Agent Registry does. It always shows one card first.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool reads the queue itself, so read nothing first.
        commit: the commit SHA that the Agents page shows on the row. Without it, the tool takes the newest commit of the agent that is not rejected, when that commit failed its tests.

    The commit leaves the clone of the agent when it is the last commit there, and the next run of the agent can try a new fix. A commit under a newer commit of the agent that is not rejected gets no card. A rejected commit can still sit in the clone.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    row, _rows, bad = await _commit_plan(member, agent, commit, _remutate_rule,
                                         _NONE_TO_REMUTATE)
    if row is None:
        return bad or _refusal(_NO_COMMIT)
    cid = str(row["id"])
    detail, context = _commit_card(row, REMUTATE_EFFECT, "is cleared for a new try")
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _REMUTATE_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_QUEUE_NOT_DONE)
    changed = await _commit_again(member, row, _remutate_rule)
    if changed is not None:
        return changed
    code, body = await _send("POST", f"/agent/mutations/pending/{_q(cid)}/remutate", member,
                             timeout=WRITE_TIMEOUT_S)
    _log.info("agent_registry_tool.remutate_sent", status=code)
    short, _whole = _sha_of(row)
    who = _shown(row.get("agent"), 64)
    done = {"ok": True, "agent": who, "commit": short,
            "answer": (f"The commit {short} of the agent {who} is cleared. The next run of the "
                       "agent can try a new fix.")}
    if code != 200:
        return await _queue_after(
            code, body, member,
            lambda now, _w: done if _rejected_by(now, cid, remutate=True) else None)
    return done


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def agent_registry_delete_mutation(agent: str = "", commit: str = "") -> dict[str, Any]:
    """Delete the row of one decided commit from the self-mutation queue, as the X of the Agent Registry does. It always shows one card first.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool reads the queue itself, so read nothing first.
        commit: the commit SHA that the Agents page shows on the row. Give it when the agent has more than one decided commit.

    Only a commit that was approved or rejected can go. The row leaves the queue for good.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    row, _rows, bad = await _commit_plan(member, agent, commit, _delete_rule, _NONE_TO_DELETE)
    if row is None:
        return bad or _refusal(_NO_COMMIT)
    cid = str(row["id"])
    detail, context = _commit_card(row, DELETE_EFFECT, "leaves the self-mutation queue")
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _DELETE_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_QUEUE_NOT_DONE)
    changed = await _commit_again(member, row, _delete_rule)
    if changed is not None:
        return changed
    code, body = await _send("DELETE", f"/agent/mutations/pending/{_q(cid)}", member)
    _log.info("agent_registry_tool.delete_sent", status=code)
    short, _whole = _sha_of(row)
    who = _shown(row.get("agent"), 64)
    done = {"ok": True, "agent": who, "commit": short, "rows_deleted": 1,
            "answer": f"The row of the commit {short} of the agent {who} is deleted."}
    if code != 200:
        # Only a whole read with no row of that id proves the delete.
        return await _queue_after(
            code, body, member,
            lambda now, whole: done if whole and _row_by_id(now, cid) is None else None)
    deleted = body.get("rows_deleted") if isinstance(body, dict) else None
    if deleted == 0:
        return {"ok": True, "agent": who, "commit": short, "rows_deleted": 0,
                "answer": f"The row of the commit {short} was gone already, so nothing was "
                          "deleted."}
    return done


def _event_line(row: dict[str, Any]) -> str:
    short, _whole = _sha_of(row)
    line = (f"- {_shown(row.get('at'), 40)}, agent {_shown(row.get('agent'), 64)}, "
            f"{_status_words(row)}")
    return line + (f", commit {short}" if not _empty(row.get("commit_sha")) else "")


def _run_rows(rows: list[dict[str, Any]], run: str) -> list[dict[str, Any]]:
    """Each event row of the queue that the dismiss of *run* deletes: the route
    deletes each row of ``system:mutation`` with that run id, and the queue
    read shows exactly those rows as ``audit_event``."""
    return [r for r in rows if r.get("type") == "audit_event"
            and str(r.get("run_id") if r.get("run_id") is not None else "") == run]


def _events_snapshot(rows: list[dict[str, Any]]) -> list[str]:
    return sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)


async def _dismiss_plan(member: str, agent: Any, commit: Any) -> tuple[str, list[dict[str, Any]],
                                                                      dict[str, Any] | None]:
    """``(run, rows, None)``: the ONE run that the member named, and each event
    row that its dismiss deletes. Else ``("", [], the refusal)``, before any card."""
    slug, key, rows, whole, bad = await _queue_named(member, agent, commit)
    if rows is None:
        return "", [], bad or _refusal(_NO_ANSWER)
    hits = _hits(rows, "audit_event", slug, key)
    if not hits:
        return "", [], _refusal(_NO_COMMIT if whole else _QUEUE_CUT)
    runs = sorted({str(r["run_id"]) for r in hits if not _empty(r.get("run_id"))})
    if not runs:
        return "", [], _refusal(_NONE_TO_DISMISS)
    if len(runs) > 1:
        return "", [], _refusal(_TWO_RUNS)
    # Two checks: the shape of a run id, and the path rule of the BFF.
    if unsafe_segment(runs[0]) is not None or not _RUN_ID.match(runs[0]):
        return "", [], _refusal(_BAD_RUN)
    # The route deletes each row of the run, also a row that a cut read does
    # not show. So only a whole read can count them for the card.
    if not whole:
        return "", [], _refusal(_QUEUE_FULL)
    return runs[0], _run_rows(rows, runs[0]), None


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def agent_registry_dismiss_mutation(agent: str = "", commit: str = "") -> dict[str, Any]:
    """Dismiss the event rows of one self-mutation run from the queue, as the X of the Agent Registry does. It always shows one card first.

    Args:
        agent: the name or the display name of the agent, as the member gave it. The tool reads the queue itself, so read nothing first.
        commit: the commit SHA that the Agents page shows on the event row, when the agent has events of more than one run.

    The dismiss deletes each event row of that run. The rows leave the queue for good.
    """
    member, refused = _member_or_refusal()
    if refused:
        return _refusal(refused)
    run, gone, bad = await _dismiss_plan(member, agent, commit)
    if not run:
        return bad or _refusal(_NO_COMMIT)
    count = len(gone)
    detail = (f"{count} event row{'' if count == 1 else 's'} of the run {run} "
              f"{'leaves' if count == 1 else 'leave'} the self-mutation queue. {DISMISS_EFFECT}")
    context = "\n".join([f"Run: {run}", f"Rows: {count}", *(_event_line(r) for r in gone)])
    if len(detail) > CARD_DETAIL_MAX or len(context) > CARD_CONTEXT_MAX:
        return _refusal(_LIFE_CARD_TOO_LONG)
    from acb_skills import ask_tools

    answer = await ask_tools.request_confirmation(
        _DISMISS_TITLE, detail, context, non_interactive_default="deny", responder=member)
    if answer is not True:
        return _not_done(_DISMISS_NOT_DONE)
    again, whole_again, failed = await _queue(member)
    if again is None:
        return {**(failed or _refusal(_NO_ANSWER)), "decision": "approved"}
    if not whole_again:
        return _refusal(_QUEUE_FULL, decision="approved")
    now = _run_rows(again, run)
    if not now:
        return _refusal(_QUEUE_ROW_GONE, decision="approved")
    if _events_snapshot(now) != _events_snapshot(gone):
        return _refusal(_QUEUE_ROW_CHANGED, decision="approved")
    code, body = await _send("DELETE", f"/agent/mutations/audit/{_q(run)}", member)
    _log.info("agent_registry_tool.dismiss_sent", status=code)
    done = {"ok": True, "run": run, "rows_deleted": count,
            "answer": (f"{count} event row{'' if count == 1 else 's'} of the run {run} "
                       f"{'is' if count == 1 else 'are'} dismissed.")}
    if code != 200:
        return await _queue_after(
            code, body, member,
            lambda read, whole: done if whole and not _run_rows(read, run) else None)
    deleted = body.get("rows_deleted") if isinstance(body, dict) else None
    if isinstance(deleted, int) and not isinstance(deleted, bool) and deleted != count:
        return {**done, "rows_deleted": deleted,
                "answer": (f"The dismiss deleted {deleted} event rows of the run {run}, and the "
                           f"card showed {count}. The queue changed after the last read."
)}
    return done


#: Each tool of the ``agent-registry`` pack, in the order of its skill family.
AGENT_REGISTRY_TOOLS = (
    agent_registry_list, agent_registry_skills, agent_registry_config,
    agent_registry_mutations, agent_registry_office, agent_registry_runs,
    agent_registry_machines, agent_registry_set_avatar, agent_registry_set_skills,
    agent_registry_rename, agent_registry_set_machine_in_use,
    agent_registry_register, agent_registry_pull, agent_registry_remove,
    agent_registry_reject_mutation, agent_registry_remutate,
    agent_registry_delete_mutation, agent_registry_dismiss_mutation,
)
