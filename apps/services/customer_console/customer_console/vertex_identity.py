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

**What it serves:** chat (``acompletion``) on ``vertex_ai/gemini-*``. Every
other verb and Vertex model is refused, and the chain tries its next step.

🔴 **The machine's identity is shared by every tenant, so this is an ALLOW
LIST.** :func:`signed_call` builds each Vertex request again from the fields
named here. It does not look for bad fields, because litellm reads an
OpenAI-shaped message in many places. Two found in review:

* ``thinking_blocks[].thinking`` is parsed as JSON and spread into a raw
  Gemini part, so it can name any ``file_data`` object of the project.
* ``cache_control`` creates cached content in the shared project, with a
  lifetime that the caller chooses and nothing meters.

The rules of the rebuilt request:

* A media part holds inline base64 data only. No ``gs://`` link, no
  ``https://`` link and no file id, so nothing is fetched for a caller.
* A tool is a plain function. No Vertex built-in, such as search,
  retrieval or URL context.
* A message keeps its role, text, inline media, tool calls and tool call id.
  A thought signature travels inside the tool call id, as litellm writes it.
* A schema may point inside itself only (``#/...``). A ``$ref`` with a URL or
  a ``gs://`` link is refused, because no test shows what Vertex does with it.

A field that is not on the list is dropped. A part, role or tool that is not
on the list refuses the request with 400.

**The process too.** litellm reads a key file and a base URL from the process
environment. Vertex is not served while one is set (``_FORBIDDEN_ENV``).
"""
from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from typing import Any

__all__ = [
    "DEFAULT_LOCATION",
    "LOCATION_ENV",
    "PROJECT_ENV",
    "VertexRefused",
    "VertexUnserved",
    "is_vertex",
    "machine_identity_vendors",
    "signed_call",
]

_log = logging.getLogger(__name__)

PROJECT_ENV = "CUSTOMER_CONSOLE_VERTEX_PROJECT"
LOCATION_ENV = "CUSTOMER_CONSOLE_VERTEX_LOCATION"
DEFAULT_LOCATION = "global"

#: The one provider prefix that signs with the machine's identity.
_VENDOR = "vertex_ai"

#: The litellm providers that would sign with a Google identity. The extra one
#: is never served. It is named so that it is refused and not sent.
_GOOGLE_PROVIDERS = frozenset({_VENDOR, "vertex_ai_beta"})

#: The models served. A Gemini id and nothing after it, so no tuned endpoint
#: path and no partner model.
_SERVED_MODEL = re.compile(r"vertex_ai/gemini-[A-Za-z0-9._-]+")

_SERVED_VERB = "acompletion"

#: The litellm arguments a Vertex step keeps. ``api_key``, ``api_base``,
#: ``extra_body``, ``vertex_credentials`` and every new key are dropped.
#: ⚠️ ``presence_penalty``, ``frequency_penalty`` and ``logit_bias`` are not
#: here: litellm 1.103.0 answers 400 for them on Vertex, and a 400 stops the
#: chain. They only tune the words, so the step runs without them.
_ARGUMENTS = (
    "model", "stream", "stream_options", "temperature", "top_p", "n", "stop",
    "max_tokens", "user", "response_format", "seed", "tool_choice",
    "parallel_tool_calls", "reasoning_effort", "thinking", "num_retries",
    "timeout",
)

_MIME = r"[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+"
#: The head of an inline data URI. No ``:`` after ``data:``, so no URL fits.
_DATA_HEAD = re.compile(rf"data:{_MIME}(?:;[A-Za-z0-9-]+=[A-Za-z0-9.+-]+)*;base64,")
#: Base64, plain or URL-safe. It holds no ``:``, so it can hold no link.
_BASE64 = re.compile(r"[A-Za-z0-9+/_\s-]*={0,2}\s*")
_AUDIO_FORMAT = re.compile(r"[A-Za-z0-9.+-]+(?:/[A-Za-z0-9.+-]+)?")
_MEDIA_TYPE = re.compile(_MIME)
_DETAILS = frozenset({"auto", "low", "medium", "high", "ultra_high"})

#: A key file (the first three) or another host for the machine's token (the
#: last two). litellm and google-auth read each one from the environment.
_FORBIDDEN_ENV = (
    "VERTEXAI_CREDENTIALS", "VERTEX_CREDENTIALS", "GOOGLE_APPLICATION_CREDENTIALS",
    "VERTEXAI_API_BASE", "VERTEX_API_BASE",
)

#: The schema keywords that point at another schema.
_POINTER_KEYS = frozenset({"$ref", "$dynamicRef", "$recursiveRef", "$id", "ref"})


class VertexUnserved(Exception):
    """A Vertex step that this Router does not serve.

    The setting is off, the verb or model is not served, or the process names
    a key file. No ``status_code``, so ``walk_chain`` tries the next step.
    """


class VertexRefused(Exception):
    """A request that the shared identity does not send.

    ``status_code`` 400 is terminal in ``walk_chain``: the request is wrong
    for every Vertex step. The message names the rule and quotes nothing from
    the request.
    """

    status_code = 400


def _project() -> str:
    return os.environ.get(PROJECT_ENV, "").strip()


def _location() -> str:
    return os.environ.get(LOCATION_ENV, "").strip() or DEFAULT_LOCATION


def _unsafe_process_setting() -> str | None:
    """The name of a process setting that stops Vertex, or None."""
    name = next((n for n in _FORBIDDEN_ENV if os.environ.get(n)), None)
    if name is not None:
        return name
    import litellm

    return "litellm.api_base" if litellm.api_base else None


def machine_identity_vendors() -> frozenset[str]:
    """The vendors that need no stored key. Empty while the setting is off."""
    return frozenset({_VENDOR}) if _project() else frozenset()


def is_vertex(model: str) -> bool:
    """True when litellm would send *model* to Vertex.

    The prefix answers for every ``provider/model`` id, so the normal path
    costs one string split. litellm also sends some ids with NO prefix to
    Vertex, so it is asked about those only.
    """
    prefix, slash, _ = model.partition("/")
    if slash:
        return prefix in _GOOGLE_PROVIDERS
    try:
        import litellm

        return litellm.get_llm_provider(model)[1] in _GOOGLE_PROVIDERS
    except Exception:  # a model that litellm cannot place is not Vertex
        return False


# ── The rebuild ─────────────────────────────────────────────────────────────


def _refuse(rule: str) -> VertexRefused:
    _log.warning("router.vertex_refused", extra={"vx_rule": rule})
    return VertexRefused(f"Vertex does not take this request: {rule}")


def _text(value: Any, rule: str) -> str:
    if not isinstance(value, str):
        raise _refuse(rule)
    return value


def _data_uri(value: Any) -> str:
    """An inline base64 data URI, or a refusal. Never a link."""
    head = _DATA_HEAD.match(value) if isinstance(value, str) else None
    if head is None or _BASE64.fullmatch(value, head.end()) is None:
        raise _refuse("media must be inline base64 data")
    return value


def _part(part: Any) -> dict[str, Any]:
    """One content part, built from the fields of its type."""
    if not isinstance(part, Mapping):
        raise _refuse("a content part must be an object")
    kind = part.get("type")
    if kind == "text":
        return {"type": "text", "text": _text(part.get("text"), "a text part needs text")}
    if kind == "image_url":
        raw = part.get("image_url")
        source = raw if isinstance(raw, Mapping) else {"url": raw}
        image: dict[str, Any] = {"url": _data_uri(source.get("url"))}
        if source.get("detail") in _DETAILS:
            image["detail"] = source["detail"]
        return {"type": "image_url", "image_url": image}
    if kind == "input_audio":
        audio = part.get("input_audio")
        audio = audio if isinstance(audio, Mapping) else {}
        data, form = audio.get("data"), audio.get("format")
        if not (
            isinstance(data, str) and _BASE64.fullmatch(data)
            and isinstance(form, str) and _AUDIO_FORMAT.fullmatch(form)
        ):
            raise _refuse("audio must be inline base64 data")
        return {"type": "input_audio", "input_audio": {"data": data, "format": form}}
    if kind == "file":
        file = part.get("file")
        file = file if isinstance(file, Mapping) else {}
        if file.get("file_id") is not None:
            raise _refuse("a file id is not allowed")
        out: dict[str, Any] = {"file_data": _data_uri(file.get("file_data"))}
        form = file.get("format")
        if isinstance(form, str) and _MEDIA_TYPE.fullmatch(form):
            out["format"] = form
        return {"type": "file", "file": out}
    raise _refuse("this content part type is not allowed")


def _check_pointers(node: Any) -> None:
    """Refuse a schema that points at a URL or a Cloud Storage object."""
    if isinstance(node, Mapping):
        for key, value in node.items():
            if key in _POINTER_KEYS and isinstance(value, str) and "://" in value:
                raise _refuse("a schema may not point outside itself")
            _check_pointers(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            _check_pointers(value)


def _content(content: Any) -> Any:
    if content is None or isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        return [_part(p) for p in content]
    raise _refuse("content must be text or a list of parts")


def _tool_call(call: Any) -> dict[str, Any]:
    function = call.get("function") if isinstance(call, Mapping) else None
    if not isinstance(function, Mapping):
        raise _refuse("a tool call must name a function")
    return {
        "id": _text(call.get("id"), "a tool call needs an id"),
        "type": "function",
        "function": {
            "name": _text(function.get("name"), "a tool call needs a name"),
            "arguments": _text(function.get("arguments") or "", "arguments must be text"),
        },
    }


def _message(message: Any) -> dict[str, Any]:
    """One message, built from the fields of its role."""
    if not isinstance(message, Mapping):
        raise _refuse("a message must be an object")
    role = message.get("role")
    if role not in ("system", "developer", "user", "assistant", "tool"):
        raise _refuse("this message role is not allowed")
    out: dict[str, Any] = {"role": role, "content": _content(message.get("content"))}
    if role == "assistant" and message.get("tool_calls"):
        calls = message["tool_calls"]
        if not isinstance(calls, (list, tuple)):
            raise _refuse("tool_calls must be a list")
        out["tool_calls"] = [_tool_call(c) for c in calls]
    if role == "tool":
        out["tool_call_id"] = _text(message.get("tool_call_id"), "a tool result needs an id")
        if isinstance(message.get("name"), str):
            out["name"] = message["name"]
    return out


def _tool(tool: Any) -> dict[str, Any]:
    """A plain function tool. litellm turns other keys into Vertex built-ins."""
    function = tool.get("function") if isinstance(tool, Mapping) else None
    if not isinstance(function, Mapping) or tool.get("type", "function") != "function":
        raise _refuse("only function tools are allowed")
    out: dict[str, Any] = {"name": _text(function.get("name"), "a tool needs a name")}
    if isinstance(function.get("description"), str):
        out["description"] = function["description"]
    if isinstance(function.get("parameters"), Mapping):
        _check_pointers(function["parameters"])
        out["parameters"] = dict(function["parameters"])
    return {"type": "function", "function": out}


def signed_call(kwargs: dict[str, Any], invocation: str = _SERVED_VERB) -> dict[str, Any]:
    """The litellm kwargs of one step, set up for the machine's identity.

    Returns *kwargs* itself for every other vendor. For Vertex it returns a
    NEW dict that holds only the allowed arguments, the rebuilt messages and
    tools, the project and the location.

    🔴 **``api_base`` goes, always.** The call carries a Google OAuth token of
    the machine, and a stored base URL would send that token to its host.
    """
    model = str(kwargs.get("model") or "")
    if not is_vertex(model):
        return kwargs
    project = _project()
    if not project:
        raise VertexUnserved(f"Vertex is off: {PROJECT_ENV} is not set")
    if invocation != _SERVED_VERB or not _SERVED_MODEL.fullmatch(model):
        raise VertexUnserved("Vertex serves chat on vertex_ai/gemini-* only")
    setting = _unsafe_process_setting()
    if setting is not None:
        _log.warning("router.vertex_unsafe_setting", extra={"vx_setting": setting})
        raise VertexUnserved(f"Vertex is not served while {setting} is set")
    messages = kwargs.get("messages")
    if not isinstance(messages, (list, tuple)) or not messages:
        raise _refuse("messages are required")
    _check_pointers(kwargs.get("response_format"))
    out = {k: kwargs[k] for k in _ARGUMENTS if k in kwargs}
    out["messages"] = [_message(m) for m in messages]
    if kwargs.get("tools"):
        out["tools"] = [_tool(t) for t in kwargs["tools"]]
    out["vertex_project"] = project
    out["vertex_location"] = _location()
    return out
