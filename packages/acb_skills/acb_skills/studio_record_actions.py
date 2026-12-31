"""The record actions that a Studio manifest lacks (STU-BETA-2), as pure code.

``studio_tools`` owned it. The join of a folder needs it in a confined child
(``studio_checks.join_checked``), and that child must not load the tool set of the
agents. So it is here, and ``studio_tools`` gives each name as before.
"""

from __future__ import annotations

import json
import re
from typing import Any

from acb_common.studio_manifest import RECORD_OPS

#: The most characters of one serialized manifest in a tool call (G1 cap).
MAX_MANIFEST_CHARS = 24_000


def _size(manifest: Any) -> int:
    return len(json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), default=repr))


#: The rule (STU-BETA-2). A "plain" action has no ``set``: the web door skips
#: each action with a ``set``. (a) Each object always gets a plain ``list`` and
#: a plain ``get`` when it has none, because the page cannot open without them.
#: (b) An object with no plain write action (``create``, ``update``, ``delete``)
#: gets the three. An object with one or more keeps its writes as written, so a
#: member keeps any one plain write action to opt out of the other two.
_OBJECT_USES = r"object:([a-z][a-z0-9_]{0,47})\.(list|get|create|update|delete)"


def with_record_actions(manifest: Any) -> tuple[Any, list[dict[str, str]]]:
    """*manifest* with the record actions that its objects lack, and the list
    of the actions it added, each ``{id, uses}``.

    Pure. It never raises and never changes its input. Each object gets a
    plain ``list`` and a plain ``get`` when it has none, and the three writes
    when it has no plain write action. A plain action has no ``set``. A web
    page reads an object only through plain actions, so an app without them
    opens to an empty screen. An action id is ``<object>_<verb>``, cut to
    fit, and a number follows it when the id is taken."""
    objects = manifest.get("objects") if isinstance(manifest, dict) else None
    actions = manifest.get("actions", []) if isinstance(manifest, dict) else None
    if not isinstance(objects, list) or not isinstance(actions, list):
        return manifest, []
    plain: dict[str, set[str]] = {}
    taken: set[str] = set()
    for a in actions:
        if isinstance(a, dict):
            taken.add(str(a.get("id")))
            m = re.fullmatch(_OBJECT_USES, str(a.get("uses")))
            if m and a.get("set") is None:
                plain.setdefault(m.group(1), set()).add(m.group(2))
    added: list[dict[str, str]] = []
    seen: set[str] = set()
    for obj in objects:
        name = obj.get("name") if isinstance(obj, dict) else None
        if (not isinstance(name, str) or name in seen
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", name)):
            continue
        seen.add(name)  # a second object of this name adds nothing twice
        have = plain.get(name, set())
        writes = not have & {"create", "update", "delete"}
        # The record verbs only. An aggregate is a read that a package declares
        # by itself (STU-D4b), so no object gets one by default.
        for verb in RECORD_OPS:
            if verb in have or (verb not in ("list", "get") and not writes):
                continue
            tail = f"_{verb}"
            base = name[: 48 - len(tail)] + tail
            ident, n = base, 1
            while ident in taken:
                n += 1
                ident = base[: 48 - len(str(n))] + str(n)
            taken.add(ident)
            added.append({"id": ident, "uses": f"object:{name}.{verb}"})
    if not added:
        return manifest, []
    return {**manifest, "actions": [*actions, *added]}, added


def _object_of(action: dict[str, str]) -> str:
    return action["uses"][len("object:"):].split(".")[0]


def complete_record_actions(
    manifest: Any,
) -> tuple[Any, list[dict[str, str]], list[str]]:
    """:func:`with_record_actions` with the size guard. Returns the manifest,
    the added actions and the names of the objects that got none because the
    result would pass the size limit. A manifest that passed before still
    passes, so over the limit the check adds nothing and names the objects."""
    done, added = with_record_actions(manifest)
    if added and _size(done) > MAX_MANIFEST_CHARS:
        names = list(dict.fromkeys(_object_of(a) for a in added))
        return manifest, [], names
    return done, added, []
