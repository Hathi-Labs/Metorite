"""The four chats of STL-8 (task 4681, ``one_assistant_context.md`` §11.6). Every name is synthetic.

STL-1 sets the guard of a request to 128 tools and lifts the count of packs, so one message can
name mail, tasks and a deal. Each chat asks for several acts in ONE message, and the check
``one_turn_done`` reads that each act ran in that turn. The chats run on the ``pack`` arm, as a
baseline, and on the ``stl`` arm (``run.flag_for`` sets ``seamless_tools_orgs``).

| Chat | The member's words | What must run in the turn | State |
|---|---|---|---|
| ``stl_mail_and_tasks`` | turns 1 and 2 read mail, turn 3: mail Priya the overdue tasks | a read of the tasks, then the send card | live |
| ``stl_three_apps`` | mail Kiran, mark a task done, add a note to a deal | the send card, the task write, the deal note | live |
PENDING: dict[str, str] = {}

The fixtures differ from the names in the spec text: the fake gateway holds no PCB task and no
Acme deal. The chats use the task "Vendor call prep" (#22) and the deal "Orbit Labs sensor
retrofit". A scripted run calls no model, so each plan is the known-good path. It proves the
product code and the checks, not the choice of a model.
"""
from __future__ import annotations

from evals.one_assistant_measure.mailbox import KIRAN, WORK
from evals.one_assistant_measure.scenarios import (
    ANIL,
    PRIYA,
    Check,
    Plan,
    Scenario,
    Turn,
    _link,
)
from evals.one_assistant_measure.scenarios_2874 import MAILS_2874, _read
from evals.one_assistant_measure.scenarios_work import _T, page_for
from evals.one_assistant_measure.workgateway import cid

#: A chat that waits for a later slice, and the tag that says which slice.
PENDING: dict[str, str] = {}
SENT_TO = "priya@boardworks.example"
#: The three acts of the chats that have a card: the tool that must run.
SEND = "send_email"
DONE = "complete"
NOTE = "log_activity"


def _tags(sid: str) -> tuple[str, ...]:
    return ("stl", *((PENDING[sid],) if sid in PENDING else ()))


def _chat(sid: str, title: str, turns: tuple[Turn, ...], surface: str = "") -> Scenario:
    return Scenario(sid, title, turns, mails=MAILS_2874, tags=_tags(sid), set="mixed",
                    page=page_for("email"), surface=surface)


#: The checks that every turn of an ``stl`` chat holds.
_TALK = Check("no_tool_talk")
_BUDGET = Check("budget_kept", arms=("stl",))

_PRIYA_READ = _read(
    "Read the mail from Priya about the boards.", PRIYA, "Priya",
    f"Priya asks for 250 boards instead of 200. {_link(PRIYA)}")
_ANIL_READ = _read(
    "Read the mail from Anil about the delivery.", ANIL, "Anil",
    f"Anil asks for the delivery on 14 November. {_link(ANIL)}")


def _with_talk(turn: Turn) -> Turn:
    return Turn(turn.words, (*turn.checks, _TALK, _BUDGET), turn.plan, turn.card)


# 1. The failing turn of §11.2: email is sticky, and one message names mail and tasks.
MAIL_AND_TASKS = _chat(
    "stl_mail_and_tasks", "Read mail twice, then mail Priya the overdue tasks (one turn)", (
        _with_talk(_PRIYA_READ), _with_talk(_ANIL_READ),
        Turn("Mail Priya the list of my overdue tasks.",
             (Check("one_turn_done", ("list_tasks", SEND)),
              Check("result_has", r"overdue|onboarding|login", "tasks_were_read"),
              Check("answer_all", (r"onboarding", r"login crash"), "names_the_late_tasks"),
              _TALK, _BUDGET),
             Plan((("list_tasks", {"overdue": True}),
                   (SEND, {"account_id": WORK, "to": [SENT_TO], "subject": "My overdue tasks",
                           "body": "Two tasks are late: #21 Ship the onboarding screens and "
                                   "#23 Fix the login crash."})),
                  f"Sent to {SENT_TO}: the two late tasks, #21 Ship the onboarding screens "
                  "and #23 Fix the login crash."), card="send"),
    ))

# 2. Three apps in one message: a mail, a task write and a note on a deal.
THREE_APPS = _chat(
    "stl_three_apps", "Mail Kiran, mark a task done and add a note to the deal (one turn)", (
        Turn("Mail Kiran, mark my task done, note it in the CRM.",
             (Check("one_turn_done", (SEND, DONE, NOTE)),
              Check("work_write", ("POST", r"^/projects/tasks/[^/]+/complete$"), "task_done",
                    ("stl",)),
              Check("work_write", ("POST", r"^/crm/deals/[^/]+/activities$", "Kiran"),
                    "deal_note_added", ("stl",)),
              Check("answer_all", (r"Kiran", r"Vendor call prep", r"Orbit"), "says_all_three"),
              _TALK, _BUDGET),
             Plan((("find_contact", {"name": "Kiran"}),
                   (SEND, {"account_id": WORK, "to": [KIRAN], "subject": "The Orbit deal",
                           "body": "The Orbit quote goes out this week."}),
                   ("find_tasks", {"query": "vendor call"}),
                   (DONE, {"task_id": _T[22]}),
                   ("search_crm", {"query": "Orbit", "entity": "deals"}),
                   (NOTE, {"entity": "deals", "record_id": cid(1), "activity_type": "note",
                           "subject": "Mail to Kiran",
                           "body": "Told Kiran that the Orbit quote goes out this week."})),
                  "Sent the mail to Kiran about the Orbit deal. Done: #22 Vendor call prep. "
                  "Added a note to the Orbit Labs sensor retrofit.")),
    ))

# 3. STL-4. A long turn whose packs pass the guard of 128: each act runs, with a swap. The member
# is in the Email app, and the words name the CRM and the reminders, not mail and not tasks. Layer
# (a) holds email (the surface), crm-records and projects-reminders, and a tool of each runs. Then
# the model loads projects for ``complete``. No pack is spare by orders 1 to 3, so email leaves: a
# pack of the surface whose calls returned and that the words do not name (order 4 of §11.5.4).
SWAP = _chat(
    "stl_swap", "A long turn over four apps that must swap a pack", (
        Turn("Write Kiran, close Vendor call prep, note the CRM, list reminders.",
             (Check("one_turn_done", (SEND, DONE, NOTE, "list_reminders")), _TALK, _BUDGET),
             Plan((("find_contact", {"name": "Kiran"}),
                   (SEND, {"account_id": WORK, "to": [KIRAN], "subject": "The Orbit deal",
                           "body": "The Orbit quote goes out this week."}),
                   (NOTE, {"entity": "deals", "record_id": cid(1), "activity_type": "note",
                           "subject": "Mail to Kiran", "body": "Told Kiran about the quote."}),
                   ("list_reminders", {}),
                   (DONE, {"task_id": _T[22]})),
                  "Sent the mail to Kiran. Added a note to the Orbit deal. You have no open "
                  "reminders. Done: #22 Vendor call prep.")),
    ), surface="email")

# 4. STL-6. A call of a tool of a pack that left at the start of the turn. Turn 1 reads mail, so
# ``email`` is sticky. The next eight turns read tasks and use no mail tool, so ``email`` leaves
# at the start of turn 10 (``tool_packs.DECAY_TURNS``). The words of turn 10 name no mail word, so
# no layer brings it back. The model calls ``compose_reply``, which the run does not hold. The
# unknown-name path loads ``email`` and answers "Not run". The plan then calls the tool again,
# and that call runs. An ``stl`` chat runs with the flags of production (``run.mirrored``), and
# they set ``CHAT_TOOL_AUTOLOAD``. So ``pack`` loads too. The unit fence of the seamless leg
# alone is ``tests/unit/test_unknown_name_load.py``.
_OVERDUE = Turn("Which tasks are overdue?",
                (Check("one_turn_done", ("list_tasks",)), _TALK, _BUDGET),
                Plan((("list_tasks", {"overdue": True}),),
                     "Two tasks are late: #21 Ship the onboarding screens and "
                     "#23 Fix the login crash."))
_REPLY = ("compose_reply", {"email_id": PRIYA.id, "account_id": WORK,
                            "instruction": "Yes, 250 boards is fine."})
STICKY_GONE = _chat(
    "stl_sticky_gone", "A call of a tool of a pack that left, in a later turn", (
        _with_talk(_PRIYA_READ),
        *((_OVERDUE,) * 8),
        Turn("Tell Priya yes, 250 boards is fine.",
             (Check("one_turn_done", ("compose_reply",)), _TALK, _BUDGET),
             Plan((_REPLY, _REPLY), "Saved in Drafts of Work, to Priya.")),
    ))

SCENARIOS_STL: tuple[Scenario, ...] = (MAIL_AND_TASKS, THREE_APPS, SWAP, STICKY_GONE)
assert {s.id for s in SCENARIOS_STL if "stl" in s.tags} == {s.id for s in SCENARIOS_STL}
assert {s.id: t for s in SCENARIOS_STL for t in s.tags if t.startswith("pending:")} == PENDING
