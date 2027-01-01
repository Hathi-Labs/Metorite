"""What text of a Studio app goes to the vendor of the embeddings (WS-STU BRAIN-10, task 7478).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-10.md``. An author says two times yes: ``shell.search`` names
the object, and its ``search`` has ``semantic: true``. The gateway sends by this rule, and each card that a
member approves names the text by the same rule. So it lives here, and neither side keeps a copy. The twin for
the publish dialog is ``diffSent`` of ``src/lib/studio/manifestDiff.ts``.

Pure: no gateway import, no SQL and no I/O. Each function takes any value, and it fails closed.
Fences: ``tests/unit/test_studio_vector_sweep.py`` and ``tests/unit/test_studio_publish_card.py``.
"""

from __future__ import annotations

from typing import Any

__all__ = ["newly_sent", "opted_in", "search_objects"]


def search_objects(manifest: Any) -> list[str]:
    """Each object name of ``shell.search`` of *manifest*, the author's yes to
    a find. Fails closed. The graph asks it too (BRAIN-7), with no cut. ⚠️ Never
    add the default of BRAIN-6 here, or the graph opens an app that said nothing."""
    shell = manifest.get("shell") if isinstance(manifest, dict) else None
    named = shell.get("search") if isinstance(shell, dict) else None
    if not isinstance(named, list):
        return []
    return [n for n in named if isinstance(n, str)]


def opted_in(manifest: Any) -> dict[str, tuple[str, ...]]:
    """The keys of ``search.fields`` of each object that opts in and that ``shell.search`` names
    (C5a, :func:`search_objects`). It fails closed."""
    listed = set(search_objects(manifest))
    out: dict[str, tuple[str, ...]] = {}
    objects = manifest.get("objects") if isinstance(manifest, dict) else None
    for entry in objects if isinstance(objects, list) else []:
        name, search = (entry.get("name"), entry.get("search")) if isinstance(entry, dict) else (None, None)
        if not isinstance(name, str) or name not in listed:
            continue
        if not isinstance(search, dict) or search.get("semantic") is not True:
            continue
        keys = search.get("fields")
        out[name] = tuple(k for k in keys if isinstance(k, str)) if isinstance(keys, list) else ()
    return out


def newly_sent(live: Any, after: Any) -> dict[str, list[list[str]]]:
    """BRAIN-10g. ``sent``: each object and field whose text goes to the vendor with the manifest
    *after*, and did not with *live*, the live version (None is "no version"). A publish, a prepared
    version and a restore answer it, and with no row the key is absent. The versions of the installs do
    not count, because only the live version decides what the sweep sends. Pure. The twin for the
    publish dialog is ``diffSent`` of ``manifestDiff.ts``."""
    held = opted_in(live)
    rows = sorted({(name, k) for name, keys in opted_in(after).items()
                   for k in keys if k not in held.get(name, ())})
    return {"sent": [list(row) for row in rows]} if rows else {}
