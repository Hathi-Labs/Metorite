"""The rule/automation drafting paths must have the same context as the manual
ones (review §2.4). Three drifts these pin, on the source:

  * the rule-action drafter (``_reply_draft``) built its own reply-context
    dict that carried neither ``sender_scope`` nor the To/Cc lines, so the
    direction note + greet-by-name were silent on the highest-volume path — it
    must route through the ONE shared ``_build_reply_context`` builder instead;
  * ``compose_assist``'s reply-from-scratch must store the AI draft
    (``_store_ai_draft``) so composer edits teach ``_learn_from_sent`` — the
    manual /draft-reply path already did, "Draft with AI" did not;
  * the follow-up nudge drafter read ``body_text or snippet`` — a header-only
    Outlook row handed it a ~200-char snippet — so it must hydrate first
    (``hydrate_message_body``), the last surviving snippet-bug path.
"""
from __future__ import annotations

import inspect

from gateway.routes.email.automation import actions, drafting, followups, rule_draft


def test_rule_action_drafter_uses_the_shared_reply_context_builder() -> None:
    for form in (actions._OneBlockDraft, rule_draft.SplitDraft):
        assert "_build_reply_context(" in inspect.getsource(form.context), (
            "the rule-path drafter must build context via the shared builder so it "
            "gets sender_scope + To/Cc parity, not a hand-assembled subset")


def test_compose_assist_stores_the_ai_draft_for_edit_learning() -> None:
    # The implementation lives in _compose_assist_run (shared by the JSON and
    # SSE-streaming endpoints), so the invariant is pinned there.
    src = inspect.getsource(drafting._compose_assist_run)
    assert "_store_ai_draft" in src, (
        "compose-assist reply-from-scratch must remember the draft so edits "
        "before send can teach _learn_from_sent")


def test_follow_up_nudge_hydrates_the_body_before_drafting() -> None:
    # EM-T4a-3 item 4: the nudge hydrates through ``BodyFetch``, the split form
    # of ``hydrate_message_body``, so no session is open across the provider.
    nudge = inspect.getsource(followups._nudge)
    assert "_full_body(" in nudge, (
        "the follow-up nudge must hydrate the full body, not draft off a "
        "~200-char Outlook snippet")
    assert nudge.index("_full_body(") < nudge.index("_agent_draft_reply(")
    body = inspect.getsource(followups._full_body)
    for step in ("BodyFetch.load(", "fetch.fetch(", "fetch.store("):
        assert step in body, f"the hydrate of the nudge lost {step}"
