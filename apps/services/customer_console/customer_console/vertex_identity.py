"""Gemini on Vertex, signed with the machine's own Google identity (AROH-4).

Spec: ``docs/gcp_aroh.md`` §7a. Task 4241. Resolves H-449.

Vertex takes a Google OAuth token and refuses a fixed key. So the AI Router
holds no ``provider_credential`` secret for Vertex. litellm signs each call
with Application Default Credentials: the service account of the VM on Google
Cloud, or ``gcloud auth application-default login`` on a dev box. Nothing
here reads, stores or passes a key file.

**The setting.** ``CUSTOMER_CONSOLE_VERTEX_PROJECT``, the Google Cloud
project that serves and pays for the call. Empty or unset means OFF, and
Metorite sets nothing. ``CUSTOMER_CONSOLE_VERTEX_LOCATION`` defaults to
``global``. Both are read at each call from the process environment of the
Console unit.

**One seam, two hooks.** ``router.provider_credential`` asks
:func:`machine_identity_vendors`, and ``router._litellm_call`` asks
:func:`signed_call`. Every door of the Router goes through both, so there is
no second client path.

🔴 **The machine's identity is shared by every tenant**, so a request must not
choose what that identity reads. Two things in an OpenAI-shaped request would
make Vertex read data of the project:

* a ``gs://`` link in a media part (Vertex reads the object with the
  project's own rights), and
* a Vertex built-in tool, for example search, retrieval or URL context
  (it reads outside the request, and nothing meters it).

:func:`signed_call` refuses both with a 400. A plain function tool and an
inline (base64) or public ``https://`` media part pass.
"""
from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

__all__ = [
    "DEFAULT_LOCATION",
    "LOCATION_ENV",
    "PROJECT_ENV",
    "VERTEX_VENDORS",
    "VertexOff",
    "VertexRefused",
    "is_vertex",
    "machine_identity_vendors",
    "signed_call",
]

PROJECT_ENV = "CUSTOMER_CONSOLE_VERTEX_PROJECT"
LOCATION_ENV = "CUSTOMER_CONSOLE_VERTEX_LOCATION"
DEFAULT_LOCATION = "global"

#: The litellm providers that sign with a Google identity.
VERTEX_VENDORS = frozenset({"vertex_ai", "vertex_ai_beta"})

_GCS_SCHEME = "gs://"


class VertexOff(Exception):
    """A Vertex step while the setting is off.

    No ``status_code``, so ``walk_chain`` tries the next step of the chain.
    The Router never signs with the machine's identity unless a deployment
    turned that on.
    """


class VertexRefused(Exception):
    """A request that would make the machine's identity read project data.

    ``status_code`` 400 is terminal in ``walk_chain``: the request is wrong
    for every Vertex step. The message names the rule and quotes nothing from
    the request.
    """

    status_code = 400


def _project() -> str:
    return os.environ.get(PROJECT_ENV, "").strip()


def _location() -> str:
    return os.environ.get(LOCATION_ENV, "").strip() or DEFAULT_LOCATION


def machine_identity_vendors() -> frozenset[str]:
    """The vendors that need no stored key. Empty while the setting is off."""
    return VERTEX_VENDORS if _project() else frozenset()


def is_vertex(model: str) -> bool:
    """True when litellm would send *model* to Vertex.

    The prefix answers for every ``provider/model`` id, so the normal path
    costs one string split. litellm also sends some ids with NO prefix to
    Vertex, so it is asked about those only.
    """
    prefix, slash, _ = model.partition("/")
    if slash:
        return prefix in VERTEX_VENDORS
    try:
        import litellm

        return litellm.get_llm_provider(model)[1] in VERTEX_VENDORS
    except Exception:  # a model that litellm cannot place is not Vertex
        return False


def _holds_gcs_link(value: Any) -> bool:
    """True when any string inside *value* holds a ``gs://`` link.

    A substring test, as litellm's own: it treats ``gs://`` anywhere in a
    media string as a Cloud Storage object.
    """
    if isinstance(value, str):
        return _GCS_SCHEME in value.lower()
    if isinstance(value, Mapping):
        return any(_holds_gcs_link(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_holds_gcs_link(v) for v in value)
    return False


def _check_messages(messages: Any) -> None:
    """Refuse a ``gs://`` link in a media position.

    ⚠️ **Text stays free.** A string ``content`` and a ``text`` part are sent
    as words and never fetched, so a member may write about ``gs://``.
    """
    for message in messages or []:
        if not isinstance(message, Mapping):
            continue
        # The assistant's own `images` list is read like a user's media.
        media: list[Any] = [message.get("images")]
        content = message.get("content")
        if isinstance(content, (list, tuple)):
            media += [
                part for part in content
                if not (isinstance(part, Mapping) and part.get("type") == "text")
            ]
        if _holds_gcs_link(media):
            raise VertexRefused("a Cloud Storage link is not allowed in a Vertex request")


def _check_tools(tools: Any) -> None:
    """Allow plain function tools only.

    litellm turns a tool such as ``{"googleSearch": {}}`` or
    ``{"type": "web_search"}`` into a Vertex built-in. A tool that carries a
    ``function`` object and the type ``function`` is always a plain function.
    """
    for tool in tools or []:
        if not (
            isinstance(tool, Mapping)
            and tool.get("type", "function") == "function"
            and isinstance(tool.get("function"), Mapping)
        ):
            raise VertexRefused("only function tools are allowed in a Vertex request")


def _check_embedding_input(model: str, inputs: Any) -> None:
    """A multimodal embedding model reads a ``gs://`` input as an object."""
    items = inputs if isinstance(inputs, (list, tuple)) else [inputs]
    multimodal = "multimodal" in model.lower()
    for item in items:
        if not isinstance(item, str):
            continue
        low = item.strip().lower()
        if low.startswith(_GCS_SCHEME) or (multimodal and _GCS_SCHEME in low):
            raise VertexRefused("a Cloud Storage link is not allowed in a Vertex request")


def signed_call(kwargs: dict[str, Any]) -> dict[str, Any]:
    """The litellm kwargs of one step, set up for the machine's identity.

    Returns *kwargs* itself for every other vendor. For Vertex it removes
    ``api_key`` and ``api_base`` and adds the project and the location.

    🔴 **``api_base`` goes, always.** The call carries a Google OAuth token of
    the machine, and a stored base URL would send that token to its host.
    """
    model = str(kwargs.get("model") or "")
    if not is_vertex(model):
        return kwargs
    project = _project()
    if not project:
        raise VertexOff(f"Vertex is off: {PROJECT_ENV} is not set")
    _check_messages(kwargs.get("messages"))
    _check_tools(kwargs.get("tools"))
    if "input" in kwargs:
        _check_embedding_input(model, kwargs["input"])
    out = {
        k: v for k, v in kwargs.items()
        if k not in ("api_key", "api_base", "vertex_credentials")
    }
    out["vertex_project"] = project
    out["vertex_location"] = _location()
    return out
