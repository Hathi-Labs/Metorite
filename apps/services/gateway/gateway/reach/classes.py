"""The reach class of each card kind (WS-59 RE-1a, ``proactive_reach.md`` §4.2).

A class says how far a card may reach the member:

* ``none`` — never leaves My Day.
* ``brief`` — goes into the morning brief.
* ``interrupt`` — may interrupt, inside the budget, and is in the brief too.
* ``urgent`` — reaches like ``interrupt``, and may use the urgent allowance.
  A "Tell me on WhatsApp" request can be ``urgent`` (RE-5, §11.3), and so is
  a due reminder on web push (WS-66 RE-9b).

An unknown kind is ``none``, so a new provider reaches nobody until it adds
its row here. ``tests/unit/test_reach_plan.py`` fails when a kind that a
provider can give has no row.

**The learner lowers a class, and never raises one** (LOOP-5,
``proactive_loop.md`` §7.3 pins L2 to L5). A member's ``lowered`` set holds
each kind with 3 or more "Not useful" in 30 days (``state.learned``). Each
kind of the set moves one place down in :data:`RANK`, before
:func:`reach_class` takes the strongest kind of the card. The kinds of
:data:`NEVER_LOWERED` never move. A ``block_soon`` kind on a card with
``facts.notify_me`` keeps its class too, because the member asked for that
alert. A needs kind goes no lower than ``brief``, and a kind at ``none``
stays at ``none``. :func:`reach_kind` takes no set, so the pair and the line
of a card never change. Fence: ``TestTheLearnerLowers`` in
``tests/unit/test_reach_plan.py``.
"""

from __future__ import annotations

from collections.abc import Set
from typing import Any

from gateway.reach.exceptions import BLOCK_SOON

#: The class of each kind. The CRM and sales kinds of MD-3c to MD-3f are
#: here before their providers land, so they reach WhatsApp on that day.
REACH_CLASS: dict[str, str] = {
    # The needs kinds.
    "needs_reply": "interrupt",
    "approval": "interrupt",
    "notification": "brief",  # interrupt when it assigns or mentions (below)
    "overdue": "brief",
    "due_today": "brief",
    # The Calendar kinds.
    "block_soon": "interrupt",
    "block_overlap": "brief",
    "day_overbooked": "brief",
    "no_plan_yet": "brief",
    # The planned CRM and sales kinds.
    "crm_followup_due": "interrupt",
    "deal_quiet": "interrupt",
    # CRM-M7 item 3: one row for the member, in the brief. It goes to nobody else.
    "deals_waiting": "brief",
    "lead_replied": "interrupt",
    "deal_stage_changed": "brief",
    "deal_close_passed": "brief",
    # The MD-3 kinds, as the table of proactive_reach.md §4.2 gives them.
    "no_answer": "brief",
    "promise_due": "brief",
    # WN-5 PR 2 (email_app_master_plan.md §28.9): a mail that the member must
    # know about. ``facts.notify`` holds ``now`` or ``brief``. Both are in the
    # brief until the owner approves a class that interrupts.
    "email_notify": "brief",
    # PW-1 (proactive_agent.md §13.6): the offer "Draft follow-ups for me".
    # An offer asks for a choice in the app, so it never leaves My Day.
    "followup_offer": "none",
    "unblocked": "brief",
    "colleague_out": "brief",
    "agent_asks": "interrupt",
    # NDG-2 (§19.2): a question that got too old. Nobody can answer it, so it
    # never leaves My Day. ``OFF_BRIEF`` below keeps it out of each brief.
    "agent_ask_expired": "none",
    "agent_questions": "interrupt",
    # IDLE-6d (agent_coordination.md §3.12.21 decision 7): the idle work of
    # the machines waits for a person and needs no answer now. So it goes in
    # the brief and never interrupts.
    "idle_work": "brief",
    # §4.2 names no class for these three. Each one is a thing to know, not a
    # thing to act on now, so each one goes in the brief and interrupts nobody.
    "waiting_quiet": "brief",
    "stale_next": "brief",
    "absent_on_due": "brief",
    # WS-53 CRM-Q28 item 14: the weekly CRM digest. It never leaves My Day.
    # Delivery outside the app is CRM-Q28b, an owner gate.
    "digest_ready": "none",
    # WS-53 CRM-Q32-4: the open questions of the CRM, for a CRM admin. The
    # admin answers them in CRM settings, so the card never leaves My Day.
    "crm_open_questions": "none",
    # WS-61 KB-9a (knowledge_base.md §9): a question that Knowledge could not
    # answer. A thing to know for a manager, so it goes in the brief.
    "kb_gap": "brief",
    # WS-61 KB-9b (knowledge_base.md §9): a page past its review date, and a
    # page that another author published. Each is a thing to know, so each
    # goes in the brief and interrupts nobody.
    "doc_needs_review": "brief",
    "doc_shared_with_me": "brief",
    # KB-9b slice 2: a source stopped syncing, for the member who connected it
    # (only that member gets the card). It may interrupt, inside the budget.
    "source_sync_failed": "interrupt",
    # WS-66 RE-9b (calendar_events_reminders.md §5.6, decision 3): the
    # member's own reminders reach the member by web push only
    # (`reach/push_channel.py`). `reminder_due` is `urgent`: it may break
    # quiet hours, with its own cap of 10 a day (D114.3). `reminder_check` is
    # `interrupt`, inside the interrupt cap and never in quiet hours.
    # `reminder_unconfirmed` is `brief`, so it sends no push in quiet hours.
    # ⚠️ A class does not keep a card off WhatsApp. `NOT_ON_WHATSAPP` below
    # does that, so the Reach loop never sends a reminder (D114.7).
    "reminder_due": "urgent",
    "reminder_check": "interrupt",
    "reminder_unconfirmed": "brief",
    # WS-ALN ALN-2a (project_alignment.md §3.2, §7.4): a question that waits on
    # the member by name. It may interrupt, inside the budget. ALN-2b adds the
    # provider. DECISIONS_ORGS (off by default) keeps the table empty until then.
    "decision": "interrupt",
    # "Tell me on WhatsApp" (RE-5, §11.3). A rule or a workflow at ``normal``
    # interrupts. The member's own request, and a rule at ``urgent``, are
    # ``urgent`` (below).
    "notify_me": "interrupt",
    # AO-2 (customer_console.md §6A.17b): the AI vendor alert. `gateway.
    # provider_alerts` sends its own push through the one sender, once an
    # hour at most, so the Reach loop never sends it a second time.
    "provider_alert": "none",
    # WS-STU I8b-1b (ai_studio.md §8.2, "The reach"): a member asks an admin
    # to connect a provider. The item stays in the app: no mail and no push.
    # A wider class waits for an owner decision.
    "connection_ask": "none",
    # STU-E9c-1 (ai_studio_rows/E9c.md): a Studio record whose timer ends
    # soon. The item stays in the bell: no mail and no push. A wider class
    # waits for an owner decision.
    "timer_soon": "none",
    # BRAIN-11 (ai_studio_rows/BRAIN-11.md): a Studio record that is late and
    # waits on the member. The card stays in the app: no mail and no push.
    # ``OFF_WHATSAPP`` below keeps it out of the WhatsApp brief too.
    "record_late": "none",
    # WS-STU I10a-2b (ai_studio_rows/I10a.md, §8.2): an org connection that an
    # app needs broke. The item stays in the app: no mail and no push.
    "connection_broken": "none",
    # LCJ-5 (integrations_console.md §3.11.5): a connection of the org that
    # needs an admin. The item stays in the bell: no mail and no push. A
    # wider class waits for an owner decision.
    "connection_attention": "none",
    # CSY-12 (chat_connected_systems.md §3.6): an MCP server that stopped
    # answering the chat. The item stays in the bell: no mail and no push.
    "server_down": "none",
    # ORG-USAGE-4a (launch_surface.md §12.8): the weekly usage totals of the
    # org, for an admin. The card stays in My Day: no brief, no mail, no push.
    "usage_week": "none",
    # CRM-FORMS S8 (crm_conversational.md "S8 build notes"): a record that
    # holds an open form task of the member. The item stays in the bell: no
    # mail and no push. A wider class waits for an owner decision.
    "form_record": "none",
    # WN-6 (proactive_reach.md §20.7): an admin invites the member to link WhatsApp.
    # The bell row and the My Day card are the whole invite: no mail and no push, and
    # ``OFF_WHATSAPP`` below keeps it out of the WhatsApp brief. A message to a member
    # who never said yes is the thing that §20.3 forbids.
    "whatsapp_invite": "none",
}

#: The kinds that never go on WhatsApp: no brief, no template parameter, no
#: interrupt and no preview names them (D114.7). They are the member's own
#: reminders, which can hold private text, and RM-9 lifts this. The chat
#: brief (``routes/chat_brief.py``) still shows them: the chat is a channel
#: that D114.7 allows. ``plan.on_whatsapp`` applies it, and
#: ``tests/unit/test_reach_loop.py`` holds it.
NOT_ON_WHATSAPP = frozenset({"reminder_due", "reminder_check", "reminder_unconfirmed"})

#: The kinds that no brief names, on WhatsApp or in the chat (NDG-2). The class
#: ``none`` alone does not do it, because a brief takes a card by its group.
#: ``plan.brief_items`` applies it. Fence: ``tests/unit/test_feed_ask_again.py``.
OFF_BRIEF = frozenset({"agent_ask_expired"})

#: Each kind that ``plan.on_whatsapp`` drops: the reminders, and a late Studio
#: record (BRAIN-11), whose title is text of an app of the company. The class
#: ``none`` alone does not do it, because the brief takes a card by its group.
#: The Reconnect card of an own account (OB-16a) stays in the app too: its title
#: holds the address of the account.
#: The invite to link WhatsApp (WN-6) stays in the app: it is for a member who has not
#: linked a phone.
OFF_WHATSAPP = NOT_ON_WHATSAPP | OFF_BRIEF | {
    "record_late", "connection_attention", "whatsapp_invite"}

#: The notification reasons that interrupt. A comment or a change does not.
INTERRUPTING_NOTIFICATIONS = frozenset({"assigned", "mention"})

REACHING = frozenset({"interrupt", "urgent"})


#: The order of the classes, weakest first.
RANK = ("none", "brief", "interrupt", "urgent")

#: The kinds that the learner never lowers (LOOP-5, ``proactive_loop.md``
#: §7.3 L3): the member's own request, and the reminder kinds. So
#: ``push_channel.py``, which reads :data:`REACH_CLASS` for the reminders,
#: does not change.
NEVER_LOWERED = frozenset({"notify_me", *NOT_ON_WHATSAPP})


def _kind_class(kind: str, facts: dict[str, Any]) -> str:
    if kind == "notify_me" and (facts.get("self") is True
                                or facts.get("urgency") == "urgent"):
        return "urgent"
    if (kind == "notification"
            and str(facts.get("notification") or "") in INTERRUPTING_NOTIFICATIONS):
        return "interrupt"
    return REACH_CLASS.get(kind, "none")


def reach_kind(card: dict[str, Any]) -> str:
    """The kind on the card that reaches furthest: the main kind, or a kind
    folded into it. A mention folded under an overdue task still interrupts.
    A tie keeps the main kind."""
    facts = card.get("facts") or {}
    kinds = [str(card.get("kind") or ""), *(str(k) for k in card.get("folded") or ())]
    return max(kinds, key=lambda k: RANK.index(_kind_class(k, facts)))


def step_down(kind: str, facts: dict[str, Any], cls: str) -> str:
    """The class *cls* of *kind*, one place lower for a member who lowered
    the kind (LOOP-5, ``proactive_loop.md`` §7.3 L2 to L4). It never raises a
    class, and it moves one place at most.

    The kinds of :data:`NEVER_LOWERED` keep *cls*. So does a ``block_soon``
    kind when the card holds ``facts.notify_me``. A needs kind
    (``feed_decide.NEEDS_KINDS``) goes no lower than ``brief``."""
    if kind in NEVER_LOWERED or (kind == BLOCK_SOON and facts.get("notify_me") is True):
        return cls
    place = RANK.index(cls) if cls in RANK else 0
    if place == 0:
        return cls
    lower = RANK[place - 1]
    if lower == "none":
        # feed_decide imports feed, and feed imports the shell state.
        from gateway.routes.shell.feed_decide import NEEDS_KINDS

        if kind in NEEDS_KINDS:
            return cls
    return lower


def reach_class(card: dict[str, Any], lowered: Set[str] = frozenset()) -> str:
    """The class of one card: the strongest of its main and folded kinds.

    *lowered* holds the kinds that the member's learner lowered (LOOP-5).
    The step applies to each kind of the card before the strongest is taken,
    so a folded mention that is not lowered still interrupts. An empty set
    gives the class of before."""
    facts = card.get("facts") or {}
    if not lowered:
        return _kind_class(reach_kind(card), facts)
    kinds = [str(card.get("kind") or ""), *(str(k) for k in card.get("folded") or ())]
    found = [step_down(k, facts, _kind_class(k, facts)) if k in lowered
             else _kind_class(k, facts) for k in kinds]
    return max(found, key=RANK.index)
