"""The view check of a form submit (STU-E3-2a, ``ai_studio_rows/E3.md`` rule 4).

A form view of a Studio app sends its view id with its submit. The BFF signs
that id into the direct proof (``acb_auth/direct_proof.py``, version ``v2``).
The action door (``routes/studio/invoke.py``) then asks :func:`press_refused`
whether the call fits that view of the manifest. Only a call that fits can
emit ``studio.form.submitted``.

The call fits only when all of these are true:

- The view exists, and its block is ``form``.
- The action of the call is the ``submit`` of the view. With no ``submit``,
  the action declares ``object:<object>.create`` for the object of the view.
- For a record form whose ``fields`` list is not empty, each key of ``data``
  is in ``fields``.
- For a logic form, each body key is an input key, the ``lines`` key or
  ``key``. Each line holds only the keys of ``lines.fields``.

The module is pure. It holds no SQL, no session and no I/O. The door passes
the manifest that resolved the action in its own check. Fence:
``tests/unit/test_studio_form_submit_event.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from acb_common.studio_manifest import FORM_KEY, parse_uses

# FORM_KEY is the body key of the client key of a logic form (STU task 4848).
# The manifest validator owns it, so the door and the validator read one value.
__all__ = ["FORM_KEY", "press_refused"]


def _mapping(value: Any) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _keys(rows: Any) -> set[str]:
    """The ``key`` of each input in *rows*."""
    out: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        key = row.get("key") if isinstance(row, Mapping) else None
        if isinstance(key, str):
            out.add(key)
    return out


def _view_object(view: Mapping[str, Any], actions: Mapping[str, Mapping[str, Any]]) -> str | None:
    """The object of *view*: ``object``, else ``source.object``, else the
    object of the action of its source. The workbench reads it the same way
    (``pageModel.viewObjectName``)."""
    if isinstance(view.get("object"), str) and view["object"]:
        return str(view["object"])
    source = _mapping(view.get("source")) or {}
    if isinstance(source.get("object"), str) and source["object"]:
        return str(source["object"])
    entry = actions.get(str(source.get("action") or ""))
    ref = parse_uses(entry.get("uses")) if entry is not None else None
    if ref is not None and ref.source == "object" and ref.object:
        return str(ref.object)
    return None


def _record_fits(view: Mapping[str, Any], body: Mapping[str, Any]) -> bool:
    fields = {f for f in view.get("fields") or [] if isinstance(f, str)}
    if not fields:
        return True
    data = _mapping(body.get("data"))
    return data is not None and all(k in fields for k in data)


def _logic_fits(view: Mapping[str, Any], body: Mapping[str, Any]) -> bool:
    lines = _mapping(view.get("lines"))
    lines_key = str(lines.get("key") or "lines") if lines is not None else None
    allowed = _keys(view.get("inputs")) | {FORM_KEY}
    if lines_key is not None:
        allowed.add(lines_key)
    if any(k not in allowed for k in body):
        return False
    if lines is None or lines_key not in body:
        return True
    rows = body[lines_key]
    line_keys = _keys(lines.get("fields"))
    return isinstance(rows, list) and all(
        isinstance(r, Mapping) and all(k in line_keys for k in r) for r in rows)


def press_refused(manifest: Any, view_id: str, action: str, body: Any = None, *,
                  check_body: bool = True) -> bool:
    """True when the call does NOT fit the form view *view_id* of *manifest*.

    *action* is the action id of the call. *body* is the parsed JSON body.
    With *check_body* False, only the view and the action are checked: the
    door does that at its first check, before it reads the body. Each shape
    that the rules do not know is a refusal, so the check fails closed."""
    man = _mapping(manifest)
    if man is None:
        return True
    view = next((v for v in man.get("views") or []
                 if isinstance(v, Mapping) and v.get("id") == view_id), None)
    if view is None or view.get("block") != "form":
        return True
    actions = {str(a["id"]): a for a in man.get("actions") or []
               if isinstance(a, Mapping) and isinstance(a.get("id"), str)}
    entry = actions.get(action)
    if entry is None:
        return True
    ref = parse_uses(entry.get("uses"))
    if ref is None:
        return True
    submit = view.get("submit")
    if submit:
        if action != submit:
            return True
    else:
        obj = _view_object(view, actions)
        if obj is None or (ref.source, ref.object, ref.op) != ("object", obj, "create"):
            return True
    if not check_body:
        return False
    if not isinstance(body, Mapping):
        return True
    if ref.source == "logic":
        return not _logic_fits(view, body)
    return not _record_fits(view, body)
