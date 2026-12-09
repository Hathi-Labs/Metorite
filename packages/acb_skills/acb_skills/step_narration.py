"""The step lines of a long chat turn (task 5843).

Spec: ``project-docs/specs/projects_ai_chat.md`` §24.13, and the voice
exception in ``project-docs/specs/agent_writing_voice.md`` §12.

In a request of three or more steps, the orchestrator writes one short line
between the steps: what the last step found, and what it does next. The web
chat shows each line while the run works, and folds the lines into the step
trail when the answer comes. This module holds the server half: the flag, and
the one event that tells the client to treat the text before a step as a
step line.

Rules that bind:

1. **One event, no text.** :func:`narration_event` is the ONE builder of the
   CUSTOM event named :data:`EVENT`. Its value is the fixed dict
   ``{"on": True}``. It holds no org, member, run, tool or model text. Do not
   reuse the ``progress`` event of ``progress_notice``. The BFF route and the
   fold drop that name.
2. **No output.** The executor yields the event straight through ``_sse``,
   right after the first phase line. It never puts it on the run queue, so it
   never seals the tier of the turn. ``executor._is_answer_event`` treats it
   as no output.
3. **Saved as a label.** The fold keeps the event on the row, so a reload
   applies the same rule. ``gateway.chat_fold.LABEL_EVENTS`` and
   ``LABEL_EVENTS`` of ``lib/assistantCheckpoint.ts`` name it, so a row that
   holds only labels is no answer. ``PANEL_HIDDEN_EVENTS`` keeps it off the
   generic panel.
4. **One decision per run.** ``executor._step_narration_slot`` decides once,
   from the run boundary: the orchestrator, the member's own web chat, not a
   delegated run, not a batch run (WhatsApp), and the flag on the bound org.
   The same decision sends the event and binds the prompt rule
   (``acb_llm.voice.STEP_NARRATION_RULE``). So a run that reads the rule
   always carries the event.
5. **Dark.** ``CHAT_STEP_NARRATION_ORGS`` (a comma list of organization ids,
   or ``*``) opens it for an org. Empty is the default. Then a run sends no
   byte and no prompt text that it did not send before. The org is the bound
   tenant of the run, never request input (R5).

Fence: ``tests/unit/test_step_narration.py``.
"""
from __future__ import annotations

from typing import Any

#: The name of the CUSTOM event on the run's stream. The client twin is
#: ``STEP_NARRATION_EVENT`` in ``lib/stepNarration.ts``.
EVENT = "step_narration"


def step_narration_on(org: object = None) -> bool:
    """True when ``CHAT_STEP_NARRATION_ORGS`` names *org*. THE reader.

    *org* defaults to the bound tenant of the run. A comma list of org ids, or
    ``*`` for each one. Empty means off, the default. It reads the settings on
    each call, so a flag reload (``docs/flag_reload.md``) applies a change
    with no restart. It fails closed.
    """
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "chat_step_narration_orgs", "") or "")
    except Exception:
        return False
    entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
    if not entries:
        return False
    if "*" in entries:
        return True
    if org is None:
        try:
            from acb_common.db import current_tenant

            org = current_tenant()
        except Exception:
            return False
    return str(org or "").strip().lower() in entries


def narration_event() -> dict[str, Any]:
    """The CUSTOM event that marks a run with step lines. THE builder."""
    return {"type": "CUSTOM", "name": EVENT, "value": {"on": True}}
