"""The one form of a value of the record in a Studio write step (WS-STU BRAIN-5d).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5d, task 6689.

A step names a value as ``{{trigger.record.<key>}}``. It is a WHOLE top-level
value of ``data``, and the config names the app and the list in ``source``. No
other root, no mix with text, no value inside a line or a list, and no
``record_id``. This module is pure: the publish check (``graph.py``) and the
gate (``record_values.py``) ask the same function, so no shape passes one of
them only. ``templating.py`` never resolves a step of this type.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from acb_common.studio_fields import NAME_PATTERN

#: The config key that names where the values come from.
SOURCE_KEY = "source"
_MARK = "{{"
_REF = re.compile(r"\{\{trigger\.record\.(" + NAME_PATTERN + r")\}\}", re.ASCII)


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    return [s for v in value for s in _strings(v)] if isinstance(value, list) else []


def holds_mark(config: Any) -> bool:
    """True when a value of the config holds ``{{``, in any form."""
    return any(_MARK in s for s in _strings(config))


def references(config: Any) -> dict[str, str]:
    """The source key of each target key of ``data`` that takes a value of the
    record. Only the one exact form counts, so call :func:`problem` first."""
    data = config.get("data") if isinstance(config, dict) else None
    found = {k: _REF.fullmatch(v) for k, v in data.items() if isinstance(v, str)} if isinstance(
        data, dict) else {}
    return {k: m.group(1) for k, m in found.items() if m is not None}


def source_of(config: Any) -> tuple[str, str] | None:
    """The package id and the list that ``source`` names, or None."""
    source = config.get(SOURCE_KEY) if isinstance(config, dict) else None
    if not isinstance(source, dict) or set(source) != {"package_id", "object"}:
        return None
    name = source["object"]
    if not isinstance(name, str) or not re.fullmatch(NAME_PATTERN, name, re.ASCII):
        return None
    try:
        return str(uuid.UUID(str(source["package_id"]))), name
    except ValueError:
        return None


def problem(config: Any) -> str | None:
    """Why the step may not take its values, in one sentence, or None. A step
    with no ``{{`` and no ``source`` has no problem."""
    refs = references(config)
    data = config.get("data") if isinstance(config, dict) else None
    rest = {**config, "data": {k: v for k, v in data.items() if k not in refs}} if isinstance(
        data, dict) else config
    if holds_mark(rest):
        return ("a value of the record is a whole value of the data, as "
                "{{trigger.record.<field key>}}, with no other text and in no line")
    if (refs or (isinstance(config, dict) and SOURCE_KEY in config)) and source_of(config) is None:
        return "a step that takes a value of the record names its source: a package id and an object"
    return None
