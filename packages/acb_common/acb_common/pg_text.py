"""Make a value that Postgres can store in a ``text`` or ``jsonb`` column.

🔴 **Postgres refuses two kinds of character that Python strings can hold.**

1. **U+0000 (NUL).** A ``text`` value cannot hold it, and a ``jsonb`` value
   refuses the escape ``\\u0000`` with ``UntranslatableCharacter``.
2. **A lone surrogate (U+D800 to U+DFFF).** psycopg cannot encode it as
   UTF-8, and ``jsonb`` refuses an unpaired ``\\udXXX`` escape.

Either one fails the whole statement. On 2026-10-09 a tool result held the
raw bytes of a ZIP file (``PK\\x03\\x04\\x14\\x00``), and
``POST /chat/sessions/{id}/messages`` answered 500 for 42 seconds. The reply
of that run was never saved.

:func:`storable` is the ONE answer. A writer of model output, tool output or
client text calls it on the Python value BEFORE ``json.dumps`` and before the
bind. Do not write a second copy of the rule in a caller.

**Each such character becomes U+FFFD (REPLACEMENT CHARACTER).** It is not
removed, for three reasons. The reader sees that the text changed at that
place. Every offset in the text stays valid, because the length does not
change. And it is the character that Python's own decoder writes for a byte it
cannot read, and that ``orchestrator/sandbox/data_engine.py`` already writes
for a NUL in a CSV file.

Callers: ``gateway/routes/chat.py`` (``_upsert_messages``, the session upsert
and the session patch), ``gateway/run_trace.py`` (``_persist_row``) and
``orchestrator/native_session_store.py`` (``_session_body``).
Fence: ``tests/unit/test_chat_nul_persist.py`` (hermetic and R8).

**The mail persist seam removes each such character** (task 5528).
``email_ingestion.persist.strip_nul`` calls ``storable(value, replacement="")``.
A mail field kept the removal of task 5395, so the stored text of a mail does
not change. The rule stays here, in one place. Fence:
``tests/unit/test_email_batch_write.py``.
"""
from __future__ import annotations

import re
from typing import Any

from acb_common._log import get_logger

__all__ = ["REPLACEMENT", "storable"]

_log = get_logger("acb_common.pg_text")

#: The character that takes the place of each character Postgres refuses.
REPLACEMENT = "\ufffd"

#: NUL, and every surrogate code point. A Python ``str`` holds an astral
#: character as ONE code point, so a surrogate in a ``str`` is always unpaired.
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")


def storable(value: Any, *, replacement: str = REPLACEMENT) -> Any:
    """*value*, with each NUL and each lone surrogate replaced by U+FFFD.

    A caller can give another *replacement*. The empty string removes each
    such character (the mail persist seam, task 5528).

    It walks a ``dict`` (keys and values), a ``list`` and a ``tuple`` to any
    depth, and it returns a new container. A ``str`` with nothing to replace
    comes back as the same object. Any other value comes back unchanged.

    **A key collision keeps the FIRST value** (fix round 1). Two keys can
    become one key: "a" + NUL and "a" + U+FFFD both become "a" + U+FFFD. The
    key that comes first in the order of the dict keeps its value. Each later
    key with the same result is dropped, and one ``pg_text.key_collision``
    warning gives the count of dropped keys. The warning never names a key or
    a value, because both are member data.
    """
    if isinstance(value, str):
        if _UNSTORABLE.search(value) is None:
            return value
        return _UNSTORABLE.sub(replacement, value)
    if isinstance(value, dict):
        out: dict[Any, Any] = {}
        dropped = 0
        for k, v in value.items():
            key = storable(k, replacement=replacement)
            if key in out:
                dropped += 1
                continue
            out[key] = storable(v, replacement=replacement)
        if dropped:
            _log.warning("pg_text.key_collision", dropped_keys=dropped)
        return out
    if isinstance(value, list):
        return [storable(v, replacement=replacement) for v in value]
    if isinstance(value, tuple):
        return tuple(storable(v, replacement=replacement) for v in value)
    return value
