"""The ``<<<SETUP:service:KEY=value>>>`` markers of a model answer, removed
before anything is stored (WS-54 fix round 2, item 5).

A chat agent that helps a member set up an integration writes the key into
its answer as ``<<<SETUP:github:GITHUB_TOKEN=ghp_…>>>``. The executor and the
chat BFF read the marker and save the key through its own writer. The answer
TEXT is stored as well, in two places: the native session of the run
(``orchestrator.native_session_store``) and the chat transcript
(``gateway.routes.chat._upsert_messages``). Before this module both stored the
raw marker, so the secret sat in plain text in a session row and in a chat row.

:func:`redact` replaces each marker with :data:`REPLACEMENT`, which names
the service and the key and holds no value. :func:`redact_tree` does it in
every string of a JSON-like value. Both stores call them on their write path,
so every path (the batch run, the stream, the server fold, a browser save)
stores no value of a MARKER.

⚠️ **What this does not cover** (fix round 3, item 3). It removes the
model's marker only. A member who pastes ``ghp_…`` as a plain chat message is
stored as typed: in ``chat_message``, in the run input and in memory. Nothing
here detects a member's own pasted secret. The remedy for a leaked key is to
rotate it (HANDOFF H-357).

The replacement is not a marker, so a model that reads it back writes no
new key from it. Fence: ``tests/unit/test_setup_marker_redaction.py``.
"""

from __future__ import annotations

import re
from typing import Any

from acb_common.linear_text import sub_closed

#: ⚠️ **Decoded text only** (fix round 5, item 1). :func:`redact` works on a
#: DECODED string: a chat message, a title, or one string that
#: :func:`redact_tree` meets inside a parsed object. It must never get the
#: output of ``json.dumps``. Round 3 bounded the patterns at a double quote to
#: protect serialized JSON, and a quoted value
#: ``<<<SETUP:github:GITHUB_TOKEN="ghp_…">>>`` then kept its whole token. The
#: callers' own pattern ``=([^>]+)`` takes that form, so it is real. Now the
#: value runs to ``>>>``, and quotes belong to it. To redact JSON, parse it,
#: call :func:`redact_tree`, and serialize the result.
#:
#: One marker, up to the first ``>>>`` on its line. It is wider than the shape
#: that the callers read, on purpose: a value that holds a ``>`` is not saved
#: by them, and it must not be stored either.
MARKER_RE = re.compile(r"<<<SETUP:([^:>\n]{0,100}):?([A-Za-z0-9_]{0,100})[^\n]*?>>>")
#: A marker that never closes (a stream cut short): removed to the end of its
#: line, because the value has no other end.
OPEN_MARKER_RE = re.compile(r"<<<SETUP:([^:>\n]{0,100}):?([A-Za-z0-9_]{0,100})[^\n]*")

#: What a marker becomes. It holds no value and is not a marker.
REPLACEMENT = "[setup value removed: {service} {key}]"


def redact(text: str) -> str:
    """*text* with every SETUP marker replaced. Pure."""
    if "<<<SETUP:" not in text:
        return text

    def _one(m: re.Match[str]) -> str:
        return REPLACEMENT.format(service=m.group(1) or "?", key=m.group(2) or "?")

    # One line at a time, because a marker never leaves its line. The text can
    # hold the mail of a stranger, and 24 KB of markers with no end took 9 s
    # (task 6069).
    closed = "\n".join(sub_closed(MARKER_RE, _one, line, ">>>")
                       for line in text.split("\n"))
    return OPEN_MARKER_RE.sub(_one, closed)


def redact_tree(value: Any) -> Any:
    """*value* with :func:`redact` applied to every string inside it. Pure."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_tree(v) for v in value]
    if isinstance(value, tuple):
        return tuple(redact_tree(v) for v in value)
    return value


__all__ = ["MARKER_RE", "OPEN_MARKER_RE", "REPLACEMENT", "redact", "redact_tree"]
