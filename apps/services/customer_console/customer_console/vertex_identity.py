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
* A schema is built again by :func:`_schema`, from a CLOSED list of
  keywords. Each value is a schema, a map of names to schemas, a scalar or a
  list of scalars. Every other keyword goes. ``$ref`` must hold ``#``, a
  plain anchor after ``#``, or a JSON pointer of plain segments after ``#``
  (:data:`_LOCAL_REF`). Any other ``$ref`` is refused, because no test shows
  what Vertex does with it.
* ``response_format`` keeps the keys litellm reads for Vertex, and no more.
* No schema budget here. ``main.chat_completions`` counts each schema once,
  on a worker thread, before any provider work (task 4367). This function
  runs on the event loop for a stream, so it must not count.
* ``stop`` is text or a list of text. ``tool_choice`` is a mode word or one
  named function, built again (AROH-4b, task 4376).

A field that is not on the list is dropped. A part, role or tool that is not
on the list refuses the request with 400.

**A refusal ends the Vertex steps only.** :class:`VertexRefused` is a 400
with ``skip_vendor`` set, so ``walk_chain`` strikes the vendor and tries the
next step of another vendor.

**The token comes first, on its own thread** (:func:`fresh_token`). litellm
keeps ONE token cache for the process, and its async refresh holds an
``asyncio.Lock``. The Console calls from many event loops, and that lock
raises or hangs on a second loop. So the Router refreshes the token with the
SYNC call first, which holds a thread lock. litellm then finds a fresh token
and does not take its async lock.

**The token step has a deadline** (AROH-4b, task 4376). One gate lets one
thread into the refresh. The caller waits :data:`TOKEN_DEADLINE_S` at most,
and then the chain goes to its next step. A thread that cannot pass the gate
in :data:`TOKEN_DEADLINE_S` gives up by itself. Its wait starts when the
thread starts, so a thread can outlive its caller by one more deadline. The
pool has 4 threads, so a slow or failing token source holds at most 4
threads, never one thread for each call.

**The process too.** litellm reads a key file and a base URL from the process
environment. Vertex is not served while one is set (``_FORBIDDEN_ENV``).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from typing import Any

__all__ = [
    "DEFAULT_LOCATION",
    "FEED_PROVIDERS",
    "LOCATION_ENV",
    "PROJECT_ENV",
    "TOKEN_DEADLINE_S",
    "VertexNoToken",
    "VertexRefused",
    "VertexUnserved",
    "feed_router_model",
    "fresh_token",
    "is_vertex",
    "machine_identity_vendors",
    "no_credential_detail",
    "public_refusal",
    "serves",
    "signed_call",
]

_log = logging.getLogger(__name__)

PROJECT_ENV = "CUSTOMER_CONSOLE_VERTEX_PROJECT"
LOCATION_ENV = "CUSTOMER_CONSOLE_VERTEX_LOCATION"
DEFAULT_LOCATION = "global"

#: The longest time that one call waits for the machine's token, in seconds.
#: The wait at the gate and the refresh both count. A metadata server answers
#: in milliseconds, so this only ends a token source that hangs.
TOKEN_DEADLINE_S = 10.0

#: One refresh at a time. litellm holds its own ``RLock`` for the refresh, but
#: a thread waits on it with no limit. This gate has a limit.
_TOKEN_GATE = threading.Lock()

#: The threads of the token step. NOT the loop's default executor:
#: ``asyncio.run`` joins that one when it ends, so a hung refresh would hold
#: the caller past the deadline. A queued refresh is cancelled with its call.
_TOKEN_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="vertex-token")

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

# ── The schema keywords that a Vertex schema keeps (a CLOSED list) ──────────
# Each value is a rebuilt schema, a map of names to rebuilt schemas, a scalar
# or a list of scalars. No free object and no free list passes. Every other
# keyword goes, for example ``default``, ``examples``, ``discriminator``,
# ``dependencies``, ``not``, ``$id`` and ``x-*``.

#: A name maps to a schema. A name is never a keyword, so
#: ``{"properties": {"$ref": {...}}}`` names a property.
_SCHEMA_MAPS = frozenset({"properties", "$defs", "definitions"})
#: One schema. ``items`` can also hold a list of schemas.
_SCHEMA_ONE = frozenset({"items", "additionalProperties"})
#: A list of schemas.
_SCHEMA_LISTS = frozenset({"prefixItems", "anyOf", "oneOf", "allOf"})
_SCHEMA_TEXT = frozenset({"format", "title", "description", "pattern"})
_SCHEMA_NUMBERS = frozenset({
    "minItems", "maxItems", "minimum", "maximum", "minLength", "maxLength",
    "minProperties", "maxProperties", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
})
_SCHEMA_TEXT_LISTS = frozenset({"required", "propertyOrdering"})
#: A plain anchor name. It cannot hold a ``:`` or a ``/``, so it names no location.
_ANCHOR = re.compile(r"[A-Za-z_][A-Za-z0-9._-]*")
#: A ``$ref`` inside the schema: ``#``, ``#<anchor>`` or ``#/<segment>/...``.
#: A segment is plain text with the JSON pointer escapes ``~0`` and ``~1``. No
#: ``:``, ``%``, ``#``, space or second ``/`` run, so the value names no other
#: document and no location.
_LOCAL_REF = re.compile(
    rf"#(?:{_ANCHOR.pattern}|(?:/(?:[A-Za-z0-9._$-]|~[01])+)*)"
)
#: The ``tool_choice`` words that litellm 1.103.0 maps for Vertex.
_TOOL_CHOICE_MODES = frozenset({"auto", "none", "required"})
#: A deeper schema is refused, so the rebuild never meets the recursion limit.
_SCHEMA_DEPTH = 64
#: The mark of a value that the rebuild drops.
_DROP: Any = object()
#: The ``response_format`` types that litellm 1.103.0 maps for Vertex.
_RESPONSE_TYPES = frozenset({"text", "json_object", "json_schema"})


class VertexUnserved(Exception):
    """A Vertex step that this Router does not serve.

    The setting is off, the verb or model is not served, or the process names
    a key file. No ``status_code``, so ``walk_chain`` tries the next step.
    """


class VertexNoToken(VertexUnserved):
    """The token step failed, so no Vertex step of this walk can be signed.

    ``skip_vendor`` is True, so ``walk_chain`` strikes the vendor and skips
    the other Vertex steps of the chain (AROH-4c, review P3). Each of them
    would wait for the same token again, up to :data:`TOKEN_DEADLINE_S`, and
    count the same outage twice. No ``status_code``, so the walk still tries
    the next step of another vendor.
    """

    skip_vendor = True


class VertexRefused(Exception):
    """A request that the shared identity does not send.

    ``status_code`` is 400, and ``skip_vendor`` is True. ``walk_chain``
    reads the flag: the request is wrong for every Vertex step, so it skips
    them and tries the next step of another vendor. With no such step left,
    the caller gets 400. The message names the rule and quotes nothing from
    the request.
    """

    status_code = 400
    skip_vendor = True

    def __init__(self, rule: str) -> None:
        super().__init__(f"Vertex does not take this request: {rule}")
        #: OUR words, from a literal in this module. Never request text.
        self.rule = rule


def public_refusal(error: BaseException | None) -> str | None:
    """The sentence a caller may read for *error*, or None.

    Only a :class:`VertexRefused` has one. Its text is built from a rule of
    this module and quotes nothing from the request, so the door can show it
    where every other refusal says "upstream provider error" (AROH-4b).
    """
    if isinstance(error, VertexRefused):
        return str(error)
    return None


def no_credential_detail(provider: str) -> str:
    """The 503 sentence for a chain whose first step has no credential.

    The sentence is unchanged for every vendor but one. While the setting is
    on, a Vertex step has no credential only when the organization holds a
    ``vertex_ai`` row of its own (``router.provider_credential``). So the
    sentence says that, and not "configure a key", which cannot help.

    ⚠️ The sentence keeps its first words. The gateway reads
    ``no provider credential`` as a setup fault (``chat_transcribe.py``).
    """
    detail = f"no provider credential configured for {provider!r}"
    if provider in machine_identity_vendors():
        return (
            f"{detail}: this organization holds its own {provider!r} key. "
            "Vertex signs only with the platform's Google identity, so the "
            "step is skipped. Revoke that key to use this tier."
        )
    return detail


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


def serves(model: str, invocation: str = _SERVED_VERB) -> bool:
    """True when the machine's identity serves *model* with *invocation*.

    The one rule of what Vertex serves here: chat on ``vertex_ai/gemini-*``.
    :func:`signed_call` refuses every other step by it, and the catalog read
    offers only the feed rows that it passes (AROH-4c, task 4812). The
    setting is not read here. :func:`machine_identity_vendors` answers that.
    """
    return invocation == _SERVED_VERB and _SERVED_MODEL.fullmatch(model) is not None


#: The ``litellm_provider`` values of the price list whose rows Vertex serves
#: (AROH-4c, review P2-b). litellm files most GA Gemini models, such as
#: ``gemini-2.5-flash``, under ``vertex_ai-language-models``, and the feed
#: stores them as ``vertex_ai-language-models/<key>``.
FEED_PROVIDERS = (_VENDOR, "vertex_ai-language-models")


def feed_router_model(model: str) -> str | None:
    """The Router id of one Vertex row of the feed, or None.

    ``vertex_ai-language-models/gemini-2.5-flash`` and
    ``vertex_ai-language-models/vertex_ai/gemini-2.5-flash`` both become
    ``vertex_ai/gemini-2.5-flash``. A ``vertex_ai/`` id stays as it is. The
    answer is not checked here. :func:`serves` decides if Vertex serves it.
    """
    alias = FEED_PROVIDERS[1] + "/"
    if model.startswith(alias):
        rest = model[len(alias):]
        return rest if rest.startswith(_VENDOR + "/") else f"{_VENDOR}/{rest}"
    if model.startswith(_VENDOR + "/"):
        return model
    return None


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
    return VertexRefused(rule)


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


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_text(value: Any) -> bool:
    return isinstance(value, str)


def _is_anchor(value: Any) -> bool:
    return isinstance(value, str) and _ANCHOR.fullmatch(value) is not None


def _is_flag(value: Any) -> bool:
    return isinstance(value, bool)


#: A keyword that holds one scalar, and the test its value must pass.
_SCALAR_RULES: dict[str, Callable[[Any], bool]] = {
    **dict.fromkeys(_SCHEMA_TEXT, _is_text),
    **dict.fromkeys(_SCHEMA_NUMBERS, _is_number),
    "$anchor": _is_anchor,
    "nullable": _is_flag,
    "const": _is_scalar,
}
#: A keyword that holds a list of scalars, and the test each item must pass.
_SCALAR_LIST_RULES: dict[str, Callable[[Any], bool]] = {
    **dict.fromkeys(_SCHEMA_TEXT_LISTS, _is_text),
    "enum": _is_scalar,
}


def _scalars(value: Any, test: Any) -> Any:
    """A NEW list when every item passes *test*, else :data:`_DROP`."""
    if isinstance(value, (list, tuple)) and all(test(item) for item in value):
        return list(value)
    return _DROP


def _subschema(node: Any, depth: int) -> Any:
    """One schema position: a rebuilt mapping or a bool. Anything else drops."""
    if isinstance(node, bool):
        return node
    if isinstance(node, Mapping):
        return _schema(node, depth)
    return _DROP


def _subschemas(values: Any, depth: int) -> Any:
    if not isinstance(values, (list, tuple)):
        return _DROP
    return [s for s in (_subschema(v, depth) for v in values) if s is not _DROP]


def _keyword(key: Any, value: Any, depth: int) -> Any:
    """The rebuilt value of one schema keyword, or :data:`_DROP`."""
    if key == "$ref":
        if not (isinstance(value, str) and _LOCAL_REF.fullmatch(value)):
            raise _refuse("a schema may not point outside itself")
        return value
    if key in _SCHEMA_MAPS:
        if not isinstance(value, Mapping):
            return _DROP
        named = {n: _subschema(s, depth) for n, s in value.items() if isinstance(n, str)}
        return {n: s for n, s in named.items() if s is not _DROP}
    if key in _SCHEMA_ONE:
        if key == "items" and isinstance(value, (list, tuple)):
            return _subschemas(value, depth)
        return _subschema(value, depth)
    if key in _SCHEMA_LISTS:
        return _subschemas(value, depth)
    if key == "type":
        return value if _is_text(value) else _scalars(value, _is_text)
    if key in _SCALAR_RULES:
        return value if _SCALAR_RULES[key](value) else _DROP
    if key in _SCALAR_LIST_RULES:
        return _scalars(value, _SCALAR_LIST_RULES[key])
    return _DROP


def _schema(node: Mapping[str, Any], depth: int = 0) -> dict[str, Any]:
    """One JSON schema, built again from a CLOSED list of keywords.

    Each keyword of the lists above is rebuilt by its shape. A keyword that is
    not on a list goes, and so does a value of the wrong shape. A schema
    position that holds neither an object nor a bool goes too. Two cases
    refuse: a ``$ref`` that does not start with ``#``, and a schema that
    nests deeper than :data:`_SCHEMA_DEPTH`.
    """
    if depth >= _SCHEMA_DEPTH:
        raise _refuse("a schema may not nest this deep")
    out: dict[str, Any] = {}
    for key, value in node.items():
        kept = _keyword(key, value, depth + 1)
        if kept is not _DROP:
            out[key] = kept
    return out


def _response_format(value: Any) -> dict[str, Any]:
    """``response_format``, built from the keys litellm 1.103.0 reads for Vertex.

    ``type``, ``response_schema`` and ``json_schema.schema``. litellm reads
    ``enforce_validation`` too, for a check on our side only, so it goes.
    """
    if not isinstance(value, Mapping):
        raise _refuse("response_format must be an object")
    kind = value.get("type")
    if kind is not None and kind not in _RESPONSE_TYPES:
        raise _refuse("this response_format type is not allowed")
    out: dict[str, Any] = {} if kind is None else {"type": kind}
    if "response_schema" in value:
        if not isinstance(value["response_schema"], Mapping):
            raise _refuse("a response schema must be an object")
        out["response_schema"] = _schema(value["response_schema"])
    wrapper = value.get("json_schema")
    if wrapper is not None:
        if not isinstance(wrapper, Mapping):
            raise _refuse("json_schema must be an object")
        out["json_schema"] = {}
        if "schema" in wrapper:
            if not isinstance(wrapper["schema"], Mapping):
                raise _refuse("a response schema must be an object")
            out["json_schema"]["schema"] = _schema(wrapper["schema"])
    return out


def _stop(value: Any) -> Any:
    """``stop``: text or a list of text, as a NEW value."""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)) and all(isinstance(v, str) for v in value):
        return list(value)
    raise _refuse("stop must be text or a list of text")


def _tool_choice(value: Any) -> Any:
    """``tool_choice``: a mode word, or one function by name, built again."""
    if isinstance(value, str) and value in _TOOL_CHOICE_MODES:
        return value
    if isinstance(value, Mapping) and value.get("type", "function") == "function":
        function = value.get("function")
        if isinstance(function, Mapping) and isinstance(function.get("name"), str):
            return {"type": "function", "function": {"name": function["name"]}}
    raise _refuse("tool_choice must be auto, none, required or one function")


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
        out["parameters"] = _schema(function["parameters"])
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
    if not serves(model, invocation):
        raise VertexUnserved("Vertex serves chat on vertex_ai/gemini-* only")
    setting = _unsafe_process_setting()
    if setting is not None:
        _log.warning("router.vertex_unsafe_setting", extra={"vx_setting": setting})
        raise VertexUnserved(f"Vertex is not served while {setting} is set")
    messages = kwargs.get("messages")
    if not isinstance(messages, (list, tuple)) or not messages:
        raise _refuse("messages are required")
    out = {k: kwargs[k] for k in _ARGUMENTS if k in kwargs}
    if out.get("response_format") is not None:
        out["response_format"] = _response_format(out["response_format"])
    if out.get("stop") is not None:
        out["stop"] = _stop(out["stop"])
    if out.get("tool_choice") is not None:
        out["tool_choice"] = _tool_choice(out["tool_choice"])
    out["messages"] = [_message(m) for m in messages]
    if kwargs.get("tools"):
        out["tools"] = [_tool(t) for t in kwargs["tools"]]
    out["vertex_project"] = project
    out["vertex_location"] = _location()
    return out


async def fresh_token(kwargs: Mapping[str, Any]) -> None:
    """Make the machine's token fresh before litellm makes a Vertex call.

    Does nothing for another vendor. *kwargs* is the answer of
    :func:`signed_call`.

    🔴 **Why it exists (review P1).** litellm keeps ONE
    ``vertex_chat_completion`` for the process. Its async token path takes an
    ``asyncio.Lock`` for each key when the cached token is not usable. The
    Console once called from many event loops: ``asyncio.run`` in worker
    threads, and the serving loop for a stream. Since task 5675 every route
    uses the serving loop (``main._call_chain``), but a caller outside a route
    can still make its own loop. A lock that one loop holds raises in a second
    loop, and a waiter can hang with its credit hold.

    The SYNC ``get_access_token`` holds a ``threading.RLock``. It refreshes
    when ``.expired`` is True, which is 3 min 45 s before the expiry, the
    same edge as the STALE state of google-auth. Its key is
    ``(None, project)``, the key litellm's async path reads. So the async
    path then finds a FRESH token and takes its fast path, with no lock.

    ⚠️ **A failure is retryable.** :class:`VertexUnserved` has no status, so
    ``walk_chain`` tries the next step. The log names the type of the error,
    and never its text.

    ⚠️ **The deadline (AROH-4b).** The call waits :data:`TOKEN_DEADLINE_S` at
    most. A thread cannot be stopped, so the thread also gives up at the
    gate by itself, one deadline after it starts. A thread that gets the gate
    after its caller gave up still refreshes, and that only warms litellm's
    cache. The threads come from :data:`_TOKEN_POOL` (4 threads), so
    ``asyncio.run`` does not wait for them, and no more than 4 are held.
    """
    if not is_vertex(str(kwargs.get("model") or "")):
        return
    loop = asyncio.get_running_loop()
    try:
        await asyncio.wait_for(
            loop.run_in_executor(_TOKEN_POOL, _refresh_token, kwargs.get("vertex_project")),
            TOKEN_DEADLINE_S,
        )
    except Exception as exc:
        _log.warning("router.vertex_token_failed", extra={"vx_error": type(exc).__name__})
        _note_token_failure(_token_failure_status(exc))
        raise VertexNoToken("Vertex got no token for the machine identity") from exc


#: The status that the provider health counts when Google refuses the
#: identity. Google answers 401 to a call with no valid token, so the step
#: failed as that call would. ONE 401 is decisive in
#: ``provider_balance.assess``, and a served call after it clears it.
TOKEN_FAILED_STATUS = 401

#: The status for every other token fault: a deadline, a full pool, a slow
#: metadata server. It is a local fault, not a refused identity, so it counts
#: as a server error and never as "key rejected" (review P2-a).
TOKEN_FAULT_STATUS = 503


def _token_failure_status(exc: BaseException) -> int:
    """401 for an error of google-auth that refuses the identity, else 503.

    ``RefreshError``: the token source answered and refused. ``DefaultCredentialsError``:
    the machine has no identity to sign with. litellm raises both as they are.
    """
    from google.auth import exceptions as google_errors

    if isinstance(exc, (google_errors.RefreshError, google_errors.DefaultCredentialsError)):
        return TOKEN_FAILED_STATUS
    return TOKEN_FAULT_STATUS


def _note_token_failure(status: int = TOKEN_FAILED_STATUS) -> None:
    """Count a failed token step on the provider health (AROH-4c, task 4812).

    ``walk_chain`` reports the step with no status, because
    :class:`VertexNoToken` must stay retryable. The health counts only a
    status, so a Vertex outage at the token step was invisible. This counts
    it under *status*, through the one buffer that the serving path already
    fills. The machine's identity is always a PLATFORM account: an
    organization with a key of its own never reaches this step.
    ``note_refusal`` never raises and never touches the database.
    """
    from customer_console import provider_balance

    provider_balance.note_refusal(_VENDOR, status)


def _refresh_token(project: Any) -> None:
    """The sync refresh, behind the gate. Runs on a worker thread."""
    from litellm.main import vertex_chat_completion

    if not _TOKEN_GATE.acquire(timeout=TOKEN_DEADLINE_S):
        raise TimeoutError("another refresh holds the token gate")
    try:
        vertex_chat_completion.get_access_token(credentials=None, project_id=project)
    finally:
        _TOKEN_GATE.release()
