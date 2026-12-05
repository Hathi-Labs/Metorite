"""The preview mark of AI Studio (STU-G4, ``ai_studio.md`` §6.2 step 4 and §14 G4).

The action door (``routes/studio/invoke.py``) runs a call with ``preview=1``
inside :func:`preview_scope`. In that scope the door commits no write and runs
no send. This module holds the one mark, so a later side effect can see it.

**The record event (C3).** C3 makes a create, an update and a delete emit
``studio.record.*`` through ``ingestion/event_hooks.py``, and a workflow can
start from that event. C3 is not built. :func:`emit_record_event` is the ONE
way that Studio code may emit such an event. It emits nothing inside a
preview, so a preview cannot start a workflow. C3 calls it and adds no second
path. Fence: ``tests/unit/test_studio_preview_door.py``
(``test_only_the_preview_module_reaches_the_event_hooks``) refuses a module of
``gateway/studio`` or ``gateway/routes/studio`` that names ``event_hooks`` or
``emit_event``, except this one.

**The form event (STU-E3-2a, ``ai_studio_rows/E3.md`` rule 5).**
:func:`emit_form_event` is the ONE way that Studio code may emit
``studio.form.submitted``, with the source :data:`FORM_EVENT_SOURCE`. It
emits nothing inside a preview, as the record event does. A form event has its
own source, so a trigger with the source ``studio`` never hears it.
:data:`STUDIO_EVENT_SOURCES` names both sources. The trigger door checks the
access of the author for each of them (``routes/workflows/triggers.py``).

The mark is a ContextVar, so it binds the in-process caller only. It is never
read from request input: the door sets it from its own check of the query.

**The record link (STU-D22c-1).** :func:`emit_record_event` takes the package
and the record of the event in ``link``, from the server-made payload of the
door (``invoke._record_payload``). It holds them in a second ContextVar for
the emit only, and resets it after. ``triggers.dispatch_event`` takes the link
with :func:`take_record_link`, once, and clears it before a run starts. So a
run task copies no link, and a nested emit or a later dispatch never reads an
old one. A webhook can send the source ``studio`` with any payload, so the
link never comes from a payload.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextvars import ContextVar
from typing import Any

from acb_common import get_logger

__all__ = [
    "FORM_EVENT_SOURCE",
    "FORM_EVENT_TYPE",
    "RECORD_EVENT_SOURCE",
    "STUDIO_EVENT_SOURCES",
    "emit_form_event",
    "emit_record_event",
    "in_preview",
    "preview_scope",
    "take_record_link",
]

_log = get_logger("gateway.studio.preview")

#: The source name of a record event (C3).
RECORD_EVENT_SOURCE = "studio"

#: The source name and the event type of a form submit (STU-E3-2a).
FORM_EVENT_SOURCE = "studio.form"
FORM_EVENT_TYPE = "studio.form.submitted"

#: Each source of a Studio event. A trigger of one of them runs only when its
#: author can read the package of the payload (``triggers._author_may_hear``).
STUDIO_EVENT_SOURCES = (RECORD_EVENT_SOURCE, FORM_EVENT_SOURCE)

_PREVIEW: ContextVar[bool] = ContextVar("studio_preview", default=False)

#: The package and the record of the record event that is in emit (D22c-1).
#: Fix round 3: a third item is the history row of the write, or None.
_RECORD_LINK: ContextVar[tuple[Any, ...] | None] = ContextVar("studio_record_link", default=None)


def in_preview() -> bool:
    """True inside a preview call of the door (G4)."""
    return _PREVIEW.get()


@contextlib.contextmanager
def preview_scope(on: bool = True) -> Iterator[None]:
    """Mark the code in the block as a preview when *on*. A scope inside a
    preview never clears the mark, so ``preview_scope(False)`` in a preview
    stays a preview. The old value comes back as the block ends."""
    token = _PREVIEW.set(_PREVIEW.get() or on)
    try:
        yield
    finally:
        _PREVIEW.reset(token)


def take_record_link() -> tuple[Any, ...] | None:
    """The package and the record of the record event in emit, or None
    (D22c-1). It clears the value in this context, so a run that the caller
    starts after it copies no link. The emit resets the value when it ends."""
    link = _RECORD_LINK.get()
    if link is not None:
        _RECORD_LINK.set(None)
    return link


async def emit_record_event(event_type: str, payload: dict[str, Any], *,
                            link: tuple[Any, ...] | None = None) -> bool:
    """Emit one record event (C3), and answer True. Inside a preview it emits
    nothing, logs ``studio.preview.event_held`` and answers False. The import
    is late, as in ``routes/projects/core.py``, so the gateway loads without
    the ingestion package.

    *link* is the package and the record of the event (D22c-1). The door
    passes them from its own payload, and the history row id of the write
    from ``objects_store.collect_change_ids`` (fix round 3), never from the
    payload. They bind for the emit only."""
    if in_preview():
        _log.info("studio.preview.event_held", event_type=event_type)
        return False
    from ingestion.event_hooks import emit_event

    token = _RECORD_LINK.set(link)
    try:
        await emit_event(RECORD_EVENT_SOURCE, event_type, payload)
    finally:
        _RECORD_LINK.reset(token)
    return True


async def emit_form_event(payload: dict[str, Any]) -> bool:
    """Emit one ``studio.form.submitted`` event (STU-E3-2a), and answer True.
    Inside a preview it emits nothing, logs ``studio.preview.event_held`` and
    answers False. The payload holds ids and names only, never a field value."""
    if in_preview():
        _log.info("studio.preview.event_held", event_type=FORM_EVENT_TYPE)
        return False
    from ingestion.event_hooks import emit_event

    await emit_event(FORM_EVENT_SOURCE, FORM_EVENT_TYPE, payload)
    return True
