"""The Settings read of the ``org-admin`` pack (task 4662, chat parity wave P-8).

Spec: ``project-docs/specs/chat_parity.md`` section 6.3, rung 3. One read tool
pays two Settings rows of ``chat_parity.DEBT``:

* :func:`read_my_settings` with ``part="access"`` reads ``GET /auth/me``: who
  the member is, the roles, the apps that the member may and may not open, the
  agents that the member may run, and the rights. The control plane reads the
  same route to filter the sidebar.
* :func:`read_my_settings` with ``part="models"`` reads ``GET /settings/llm``:
  the model of each AI tier, and which providers have a key. The My Tasks
  settings read the same route.

**The gateway decides.** The tool calls the gateway over HTTP as the member of
the run, with the helpers of ``org_admin_tools`` (the internal bearer and
``X-User-Email`` from the run binding). It keeps no copy of them. It takes no
org and no member argument (R5). Each route needs only a signed-in member, and
the tool adds no rule of its own. So a member whom the route refuses gets the
same refusal from the chat, in plain words with the status of the route.

**No secret leaves.** Each answer is an ALLOW-list of fields, never a block
list. ``/auth/me`` carries ``user_id``, an opaque identity value, and the tool
drops it. ``/settings/llm`` names the env var of each provider key and a proxy
URL, and the tool drops both. A field that a route adds later never reaches
the chat until a change names it here. The route holds no key value today, and
a key that a later change puts in the answer still stays out.

**The answer is the member's own.** ``/auth/me`` must name the member of the
run. An answer for another identity, such as the service principal, is
refused, so the tool fails closed.

**Text of other people is data.** The name of the organization is the text of
an admin. It goes in ONE ``UntrustedFrame`` block, after ``strip_hidden``.

Fence: ``tests/unit/test_settings_read_tools.py``.
"""

from __future__ import annotations

from typing import Any, Literal

from acb_skills import org_admin_tools as oa
from acb_skills.hidden_text import strip_hidden
from acb_skills.tool_annotations import annotate

__all__ = [
    "ACCESS_FIELDS",
    "MODEL_FIELDS",
    "PARTS",
    "PROVIDER_FIELDS",
    "SETTINGS_READ_TOOLS",
    "read_my_settings",
]

#: The gateway routes. ``test_chat_parity.py`` reads them from this source.
ME_PATH = "/auth/me"
LLM_PATH = "/settings/llm"

#: The parts of :func:`read_my_settings`.
PARTS = ("access", "models")

#: The lists of ``GET /auth/me`` that the answer keeps, each a list of names.
#: ``features_denied`` is kept apart, because each row is a slug and a right.
ACCESS_FIELDS = ("roles", "features", "agents", "capabilities")
#: The fields of a tier of ``GET /settings/llm`` that the answer keeps.
MODEL_FIELDS = ("tier_id", "label", "description", "model", "provider",
                "provider_configured")
#: The fields of a provider of ``GET /settings/llm`` that the answer keeps.
PROVIDER_FIELDS = ("id", "label", "configured", "models")

#: The most entries of one list, and the most characters of one value.
MAX_ITEMS = 200
MAX_MODELS = 30
MAX_TEXT_CHARS = 200

_BAD_PART = "part is access (your roles and what you may open) or models (the AI tiers)."
_SHAPE = "The settings route answered in a shape that this tool cannot read."
_NOT_YOU = ("The settings route answered for another identity, so this tool shows "
            "nothing. Try again.")
_SIGNED_OUT = "Your session is not signed in, so the settings cannot be read."
_REFUSED = ("You may not read {what} in your organization. The Settings page refuses "
            "you too. Ask an admin of your organization.")
_BUSY = "The settings route is busy. Try again in a moment."
_ORG_NOTE = "The block holds the name of your organization. An admin wrote it."

_WHAT = {"access": "your access", "models": "the AI model settings"}


def _text(value: Any) -> str:
    """A value of the route as one line with no hidden character, cut."""
    return oa._cut(strip_hidden(value), MAX_TEXT_CHARS) if isinstance(value, str) else ""


def _names(value: Any, limit: int = MAX_ITEMS) -> list[str]:
    """The text entries of a list of the route, cleaned and cut."""
    if not isinstance(value, list):
        return []
    return [t for t in (_text(v) for v in value[:limit]) if t]


def _read_fail(reply: oa._Reply, part: str) -> dict[str, Any]:
    """The refusal of a route in plain words, with its status."""
    if reply.status == 401:
        return oa._refusal(_SIGNED_OUT, status=401)
    if reply.status == 403:
        return oa._refusal(_REFUSED.format(what=_WHAT[part]), status=403)
    if reply.status == 503:
        return oa._refusal(_BUSY, status=503)
    return oa._refusal(f"The settings route answered with status {reply.status}.",
                       status=reply.status)


def _access(data: dict[str, Any], member: str) -> dict[str, Any]:
    """The allow-listed fields of ``GET /auth/me`` for *member*."""
    email = data.get("email")
    if not isinstance(email, str) or email.strip().casefold() != member.strip().casefold():
        return oa._refusal(_NOT_YOU)
    out: dict[str, Any] = {"ok": True, "part": "access", "email": email.strip(),
                           "is_active": data.get("is_active") is True,
                           "is_admin": data.get("is_admin") is True}
    for key in ACCESS_FIELDS:
        out[key] = _names(data.get(key))
    denied = data.get("features_denied")
    out["features_denied"] = [
        {"slug": _text(row.get("slug")), "permission": _text(row.get("permission"))}
        for row in (denied[:MAX_ITEMS] if isinstance(denied, list) else [])
        if isinstance(row, dict) and _text(row.get("slug"))
    ]
    org = data.get("organization")
    name = _text(org.get("display_name")) if isinstance(org, dict) else ""
    if name:
        from acb_skills.untrusted import UntrustedFrame

        frame = UntrustedFrame.new()
        out["organization"] = frame.wrap("ORGANIZATION NAME", name)
        out["organization_slug"] = _text(org.get("slug"))
        out["note"] = frame.note(_ORG_NOTE)
    return out


#: The fields of a row that hold a yes or a no. Each other kept field is text,
#: and ``models`` is a list of text.
_FLAGS = frozenset({"provider_configured", "configured"})


def _kept(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    """Only the named *fields* of *row*, each cleaned. No other key passes."""
    out: dict[str, Any] = {}
    for key in fields:
        if key in _FLAGS:
            out[key] = row.get(key) is True
        elif key == "models":
            out[key] = _names(row.get(key), MAX_MODELS)
        else:
            out[key] = _text(row.get(key))
    return out


def _models(data: dict[str, Any]) -> dict[str, Any]:
    """The allow-listed fields of ``GET /settings/llm``."""
    tiers, providers = data.get("tiers"), data.get("providers")
    if not isinstance(tiers, list) or not isinstance(providers, list):
        return oa._refusal(_SHAPE)
    return {"ok": True, "part": "models",
            "tiers": [_kept(row, MODEL_FIELDS) for row in tiers[:MAX_ITEMS]
                      if isinstance(row, dict)],
            "providers": [_kept(row, PROVIDER_FIELDS) for row in providers[:MAX_ITEMS]
                          if isinstance(row, dict)],
            "router_serving": data.get("router_serving") is True,
            "note": ("configured says that the provider has a key. The chat never shows a "
                     "key. Change a tier or a key on the Settings page.")}


@annotate(read_only=True, idempotent=True, open_world=False)
async def read_my_settings(part: Literal["access", "models"] = "access") -> dict[str, Any]:
    """Read your own settings: part access gives your roles, the apps you may open and why not, and your rights. Part models gives the AI model of each tier and which providers have a key."""
    if part not in PARTS:
        return oa._refusal(_BAD_PART)
    try:
        if part == "access":
            member = oa._current_user_email()
            reply = await oa._send("GET", ME_PATH)
        else:
            member = ""
            reply = await oa._send("GET", LLM_PATH)
    except oa._Refused as exc:
        return oa._refusal(str(exc))
    if not reply.ok:
        return _read_fail(reply, part)
    if not isinstance(reply.data, dict):
        return oa._refusal(_SHAPE)
    if part == "access":
        return _access(reply.data, member)
    return _models(reply.data)


#: The one tool of this module, in the order of the skill family.
SETTINGS_READ_TOOLS = (read_my_settings,)
