"""The mark of a run that holds text of an app or a workflow of another member (SHARE-1c-5).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-1c-5.md``.

The rule: a run that holds text of an app of another member shows a card before
a Studio write. ``studio_tools._must_ask`` reads the mark with
:func:`holds_shared_app_text`. The places that set it call :func:`mark_shared_app_text`:
the pack step, when the words of the member name such an app or a shared skill
(``orchestrator._tool_injection``), and each read that gives text of such an app or
skill: the Studio tools, the Custom App tools and the company search.

Task 7410 adds the workflows and the code modules. A read that gives text of one that
another member made marks the run: the ``studio_workflow_*`` tools, the workflow rows of
``studio_list_actions``, the publish card, the runs of a record, the used-by list of
``integrations_admin_tools``, the office activity of ``agent_registry_tools`` and the trio of
``orchestrator.workflow_tools``. An unknown writer marks.

**One object for each run.** The run binding (``write_artifact``) is an immutable
mapping in a ContextVar, and each tool call runs in its own asyncio task. So a
new binding in a tool stays in that task. This mark is ONE mutable object that
the executor binds at the start of the run, and a tool changes the object. Each
parallel call of the run reads the same object. A delegated run keeps the object
of its parent, so a mark of one shows in the other.

The mark goes from False to True only. It is no grant and no refusal: it only
makes a card show. Fence: ``tests/unit/test_studio_shared_text_card.py``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from acb_common import get_logger

_log = get_logger("acb_skills.shared_app_text")

#: The key of the run binding that holds the :class:`SharedAppText` of the run.
SHARED_APP_TEXT_KEY = "shared_app_text"


class SharedAppText:
    """One boolean that only goes from False to True."""

    __slots__ = ("_held",)

    def __init__(self) -> None:
        self._held = False

    @property
    def held(self) -> bool:
        return self._held

    def mark(self) -> None:
        self._held = True


def run_binding(parent: Mapping[str, Any] | None) -> dict[str, SharedAppText]:
    """The key and the object for the binding of a run that starts under *parent*,
    the artifact context of the frame that starts it.

    A delegated run gets the SAME object as its parent. A run with no parent gets
    a new one, so two runs never share a mark. The executor calls it, and no tool."""
    found = (parent or {}).get(SHARED_APP_TEXT_KEY)
    return {SHARED_APP_TEXT_KEY: found if isinstance(found, SharedAppText) else SharedAppText()}


def _bound() -> SharedAppText | None:
    from acb_skills.write_artifact import artifact_context

    found = artifact_context().get(SHARED_APP_TEXT_KEY)
    return found if isinstance(found, SharedAppText) else None


def mark_shared_app_text() -> None:
    """THE writer. The run on this frame holds text of an app of another member.

    With no bound object it does nothing, and it logs one line."""
    found = _bound()
    if found is None:
        _log.info("shared_app_text.no_run")
        return
    found.mark()


def holds_shared_app_text() -> bool:
    """THE reader. True when :func:`mark_shared_app_text` ran in the run on this
    frame, or in a run that shares its object. A frame with no object reads False."""
    found = _bound()
    return found is not None and found.held
