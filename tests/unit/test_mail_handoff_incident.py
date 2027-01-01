"""WS-17 incident 2026-10-18: an email hand-off refused on WhatsApp (task 2126).

Spec ``project-docs/specs/email_app_master_plan.md`` §12.3.13.8.2. The owner
asked over WhatsApp to send a mail. Each email request of the thread was
refused, and the member read "an outgoing mail needs your approval in the
Metorite app, and I can't take that step from here".

The fix of that incident was built on the branch ``mail-handoff-refused``
and never merged. Main closes the same defects another way: the hand-off
card (EM-CR, ``_tool_injection._handoff_child_held``), the held-chat sends
(H-374 and §21, ``egress.CARD_BOUND_SEND_TOOLS``), the WhatsApp Confirm of
an egress call (WAC-P4, ``whatsapp_acts.answer_egress``) and the email
writes by a reply code (H-391). Two of them hold only behind a switch:
a new mail and a forward join a held run only with ``EMAIL_HELD_CARD_SEND``,
and each WhatsApp park needs ``WHATSAPP_ASSISTANT_WRITES``. Their fences are
``test_delegation_no_egress.py``, ``test_wac_untrusted_confirm.py`` and
``test_wac_email_confirm.py``.

This file ports a guard of the branch that main did not hold: a fence on
each text that tells a member or the model "no card here" or "go to the
app". The owner rule of 2026-10-10 says that a channel changes delivery,
never function. So a NEW such text fails here until :data:`NO_CARD_TEXTS`
names what a WhatsApp member gets. A stale entry fails too. The fence reads
only the wordings of :data:`_NO_CARD`, so a text in other words passes.
``test_wac_channel_parity.py`` holds the tools and the context blocks of the
two channels, and this file holds the refusal texts.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]

#: Why a WhatsApp turn holds no write of a pack. The turn is a batch run, and
#: it loads only the read tools of a pack (``executor._start_pack_turn``,
#: ``tool_packs.batch_read_tools``).
_READS_ONLY = "A WhatsApp turn loads only the read tools of a pack."

#: The same for a pack of ``org-admin``, an owner that also takes no hand-off
#: (``tool_packs.PACK_ONLY_OWNERS``). The act follows this text.
_ORG_ADMIN_WRITE = (
    f"{_READS_ONLY} A hand-off to org-admin is refused. So no WhatsApp turn "
    "holds this write, and this text never reaches WhatsApp. Finding: "
    "WhatsApp has no way to do ")

#: Each text that answers "no card here", or that sends a member to an app for
#: an approval or a change. The key is the file and an ASCII part of the text.
#: The value says what a WhatsApp member gets. A new text fails the fence
#: until it is here. "Finding" marks an act that a WhatsApp member cannot do
#: (task 2126, read in the code on 2026-11-30).
NO_CARD_TEXTS: dict[tuple[str, str], str] = {
    # ── The email assistant and the email gateway: refusals of content ──
    ("apps/agents/agent-email-assistant/agents.py",
     "This draft holds spaces that the card cannot show"): (
        "Content: the draft text holds spaces that no card shows. The same "
        "answer on every channel."),
    ("apps/agents/agent-email-assistant/agents.py",
     "The files of the draft could not be read, so the card cannot show them"): (
        "A read fault of the files of the draft. The same answer on every "
        "channel."),
    ("apps/agents/agent-email-assistant/agents.py",
     "characters, so the card cannot show it. Ask the member for the right address"): (
        "Content: an address longer than the card limit. The same answer on "
        "every channel."),
    ("apps/services/gateway/gateway/routes/email/automation/drafting.py",
     "a card cannot show it whole. It was not sent"): (
        "DRAFT_SUBJECT_TOO_LONG_DETAIL. Content: a subject past SUBJECT_MAX. "
        "The same answer on every channel."),
    ("apps/services/gateway/gateway/routes/email/automation/drafting.py",
     "This draft holds spaces that a card cannot show"): (
        "DRAFT_SPACING_DETAIL. Content. The same answer on every channel."),
    ("apps/services/gateway/gateway/routes/email/automation/held_card.py",
     "so one card cannot show all of it, and nothing was sent"): (
        "TEXT_TOO_LONG of the held card (§21). Content. The H-391 summary on "
        "WhatsApp never cuts a text either."),
    ("apps/services/gateway/gateway/routes/email/automation/held_card.py",
     "recipients, so one card cannot show them"): (
        "Content: more than MAX_ROWS recipients. The same answer on every "
        "channel."),
    ("apps/services/gateway/gateway/routes/email/automation/held_card.py",
     ", so the card cannot show it."): (
        "Content: an address that address_problem refuses. The same answer on "
        "every channel."),
    # ── Other refusals of content ──
    ("packages/acb_skills/acb_skills/notes_meeting_lifecycle_tools.py",
     "The text of this action item cannot show as it is on a card"): (
        "Content: a task title or task notes with a line break, a hidden "
        "character or a guillemet (task 4645). The same answer on every channel."),
    ("packages/acb_skills/acb_skills/notes_ai_tools.py",
     ", and the card cannot show it."): (
        "Content: a question to a meeting that holds a guillemet (task 4727). "
        "No WhatsApp turn holds this write (batch_read_tools keeps only read "
        "tools), so this text never reaches WhatsApp."),
    ("apps/services/gateway/gateway/app_requests.py",
     "The change holds a value that the card cannot show exactly"): (
        "Content: a 422 bad_args of an app request. The same answer on every "
        "channel."),
    ("apps/skills/skill-projects/skill_projects/writes.py",
     "not readable here, so the card cannot show it"): (
        "Content: a reminder that the member cannot read. The same answer on "
        "every channel."),
    ("apps/skills/skill-projects/skill_projects/writes.py",
     "the task is not in your lens, so the card cannot show it"): (
        "Content: a task outside the member's lens. The same answer on every "
        "channel."),
    # ── The edge of an outside agent (WS-55): no WhatsApp member reads these ──
    ("apps/services/agent_edge/agent_edge/tools.py",
     "ask a person to make the space in the Metorite app"): (
        "TEXT_SPACE_PINNED. An outside agent reads it through agent_edge, "
        "never a WhatsApp member."),
    ("apps/services/agent_edge/agent_edge/tools.py",
     "so a person must make this move in the Metorite app"): (
        "An agent never widens who sees a task. An outside agent reads it "
        "through agent_edge, never a WhatsApp member."),
    ("apps/services/agent_edge/agent_edge/tools.py",
     "the member's card cannot show exactly"): (
        "TEXT_REQUEST_UNSHOWABLE. Content of the request of an outside agent."),
    # ── The WhatsApp channel itself ──
    ("apps/services/gateway/gateway/routes/whatsapp_channel/acts.py",
     "could not hold that change for your Confirm"): (
        "REPLY_NOT_HELD: the phone has no current link row, so no act can wait "
        "for a Confirm. A fault of the link, not a missing card."),
    ("apps/services/gateway/gateway/routes/whatsapp_channel/bot_run.py",
     "This chat cannot show a confirmation card, so you cannot change data"): (
        "SCOPE_RULE: a WhatsApp run with the profile off (WAC-10a). A run "
        "with the profile reads SCOPE_RULE_NATIVE."),
    ("apps/services/gateway/gateway/routes/whatsapp_channel/bot_run.py",
     "You cannot change data from WhatsApp. When the member asks for a change"): (
        "_NO_CHANGE, inside SCOPE_RULE_NATIVE: a WhatsApp run with writes off "
        "for its org (WHATSAPP_ASSISTANT_WRITES, the owner's switch). With "
        "writes on, SCOPE_RULE_WRITES replaces the sentence."),
    ("apps/services/gateway/gateway/routes/whatsapp_channel/bot_run.py",
     "For any other change, tell the member to make it in the Metorite web"): (
        "SCOPE_RULE_WRITES, only with WHATSAPP_ASSISTANT_WRITES on: a change "
        "that whatsapp_acts cannot park. ALLOWED_ACTS, PROFILE_ACTS, an "
        "egress call (WAC-P4) and the email writes (H-391) park for the "
        "member's Confirm or code. D-WAC-4 keeps the rest of the Projects "
        "acts off WhatsApp."),
    # ── The card gates ──
    ("apps/services/orchestrator/orchestrator/_maf_mcp.py",
     "this chat cannot show that card. Tell the member to run it"): (
        "NO_CARD_CHANNEL_TEXT: an MCP tool that can change data, in a run that "
        "refuses cards. WhatsApp keeps the H-299 refusal (agent_architecture.md "
        "item 33). An MCP call needs the live server session of its run, so it "
        "cannot park."),
    ("packages/acb_skills/acb_skills/ask_tools.py",
     "This chat cannot show questions"): (
        "NO_CARD_QUESTIONS: a question, not an approval. The model asks in "
        "text, and the member answers in the next message."),
    ("packages/acb_skills/acb_skills/ask_tools.py",
     "a card cannot show here, so nothing was done."): (
        "CARD_NOT_SHOWN, its outcome: a run with no person, or a card that "
        "WhatsApp cannot park. Only with WHATSAPP_ASSISTANT_WRITES on, an "
        "allowed act, a profile write and an email card park first. With "
        "writes off, a card on WhatsApp reads this."),
    ("packages/acb_skills/acb_skills/ask_tools.py",
     "Ask them to ask for it again in the Metorite web app"): (
        "CARD_NOT_SHOWN, its next step. The same runs as its outcome above."),
    ("packages/acb_skills/acb_skills/chat_constraints.py",
     "This chat cannot show a card for the member to approve"): (
        "DROP_NO_CARD: the drop of a chat limit needs the member's card. On "
        "WhatsApp the item stays, and nothing is lost."),
    ("packages/acb_skills/acb_skills/write_artifact.py",
     "This chat cannot show a card that waits for the member"): (
        "GENUI_NO_CARD_TEXT: a blocking UI card, not an approval. The model "
        "asks in text."),
    # ── Writes that no WhatsApp turn holds ──
    ("apps/skills/skill-my-tasks/skill_my_tasks/core.py",
     "thread_id holds no text, extra space or a character that a card cannot show"): (
        "Content: MAIL_BAD_THREAD of my_tasks_capture_from_mail. Only the "
        "mail-tasks pack gives a run this write, because the Projects hand-off "
        f"binds its own tools only. {_READS_ONLY} So this text never reaches "
        "WhatsApp. Finding: WhatsApp has no way to make a task that keeps the "
        "link to a mail."),
    ("packages/acb_skills/acb_skills/chat_room_tools.py",
     "The card cannot show this change whole"): (
        f"Content: a name or an address too long for the card. {_ORG_ADMIN_WRITE}"
        "a change of who is in a chat."),
    ("packages/acb_skills/acb_skills/whatsapp_group_tools.py",
     "The card cannot show this change whole"): (
        f"Content: too many readers of a group for the card. {_ORG_ADMIN_WRITE}"
        "a link of a WhatsApp group."),
    ("packages/acb_skills/acb_skills/whatsapp_answer_tools.py",
     "A card cannot show clearly which project you mean."): (
        f"Content: two projects of a group that read the same. {_ORG_ADMIN_WRITE}"
        "a change of what Mira shares in a WhatsApp group."),
    ("packages/acb_skills/acb_skills/agent_registry_tools.py",
     "that the card cannot show whole, so nothing was registered"): (
        f"_BAD_CONFIG of agent_registry_register. Content: a config.json field "
        f"too long for the card. {_ORG_ADMIN_WRITE}"
        "a register of an agent in the Agent Registry."),
    ("packages/acb_skills/acb_skills/chat_workspace_tools.py",
     "The card cannot show the whole act"): (
        f"Content: a path too long for the card. {_ORG_ADMIN_WRITE}"
        "a save, a move or a delete of a chat file."),
    ("packages/acb_skills/acb_skills/chat_workspace_tools.py",
     "The card cannot show it as the file reads it"): (
        f"Content: a false line break in the new text. {_ORG_ADMIN_WRITE}"
        "a save of a chat file."),
    ("packages/acb_skills/acb_skills/notes_write_tools.py",
     "and the card cannot show it."): (
        f"Content: a text that holds a fence mark. {_ORG_ADMIN_WRITE}"
        "a change of the Note Taker setup."),
    ("packages/acb_skills/acb_skills/people_tools.py",
     "A text in changes holds"): (
        f"Content: a text of set_work_schedule. {_ORG_ADMIN_WRITE}"
        "a change of the work schedule."),
    ("packages/acb_skills/acb_skills/people_tools.py",
     "{field}: the text holds "): (
        f"Content: a text of a write of the member's own row. {_ORG_ADMIN_WRITE}"
        "a change of the profile, skills, credentials or absences in People."),
    ("packages/acb_skills/acb_skills/people_tools.py",
     "This chat cannot show a card, so your brief was not sent"): (
        f"_SEND_NO_CARD of reach_send_brief. {_ORG_ADMIN_WRITE}"
        "the send of the member's own brief."),
    ("packages/acb_skills/acb_skills/studio_tools.py",
     "A card cannot show it, so no card shows"): (
        "Content: a hidden character in a Studio workflow write or run. "
        f"{_READS_ONLY} A hand-off to studio-builder is refused. So this text "
        "never reaches WhatsApp. Finding: WhatsApp has no way to save or build "
        "a workflow or a code module. run_workflow can still start a published "
        "workflow, after the member taps Confirm (task 6820)."),
    ("packages/acb_skills/acb_skills/studio_tools.py",
     "This run cannot show a card, so it cannot do this"): (
        "_FIRST_NO_CARD of the ask for an approval, the logo and the graphic "
        f"of a Studio app. {_READS_ONLY} A hand-off to studio-builder is "
        "refused. So this text never reaches WhatsApp. Finding: WhatsApp has "
        "no way to ask for an approval of an app, or to make its logo or a "
        "graphic."),
    ("packages/acb_skills/acb_skills/spreadsheets.py",
     "A spreadsheet cannot be sent on WhatsApp yet"): (
        "A second guard that no model call reaches today. A WhatsApp run with "
        "the profile on holds no make_document (whatsapp_ui.WITHHELD_TOOLS), "
        "and a run with it off sets no current_run. Finding: WhatsApp has no "
        "way to get an Excel file."),
    ("packages/acb_skills/acb_skills/spreadsheets.py",
     "A CSV file cannot be sent on WhatsApp yet"): (
        "The same second guard for make_csv (DATA-2e). A WhatsApp run holds no "
        "make_document, and a run with the profile off sets no current_run. "
        "Finding: WhatsApp has no way to get a CSV file of a dataset."),
    # ── Writes that a WhatsApp turn can reach, where no card shows ──
    ("apps/agents/agent-crm/agents.py",
     "which the card cannot show"): (
        "Not a refusal: a line of the card of crm_change_setup_answer. A "
        "WhatsApp run draws no card, and this act is not in ALLOWED_ACTS, so "
        "refuse_cards denies it. Finding: WhatsApp has no way to change a CRM "
        "setup answer that is in use."),
    ("apps/agents/agent-crm/agents.py",
     "This card cannot show a picture"): (
        "Not a refusal: a line of the card of crm_publish_form, and of "
        "crm_update_form for a form that is not a draft. A WhatsApp run draws "
        "no card, and neither act is in ALLOWED_ACTS, so refuse_cards denies "
        "both. Finding: WhatsApp has no way to publish a web form, or to "
        "change a live one."),
    ("apps/agents/agent-crm/agents.py",
     "a hidden character that the card cannot show"): (
        "Content: a hidden character in a new name of crm_rename_records. The "
        "same answer on every channel. A WhatsApp run draws no card, and this "
        "act is not in ALLOWED_ACTS, so no rename writes there."),
    ("packages/acb_skills/acb_skills/sandbox_tools.py",
     "the card cannot show each host whole"): (
        "Content: too many hosts for the card of request_network_access. The "
        "tool needs MAF_CODING_SCOPE, and the grant needs "
        "SANDBOX_EGRESS_ENABLED. A WhatsApp run denies its card. Finding: "
        "WhatsApp has no way to open the network of a sandbox."),
    ("packages/acb_skills/acb_skills/tool_packs.py",
     "These tools only make changes that WhatsApp cannot make"): (
        "BATCH_WRITES_ONLY, the answer of load_skill_tools in a WhatsApp turn "
        "that retired its specialists, for a pack with no read tool and no "
        "act. The member hears that the change goes in the web app."),
    ("packages/acb_skills/acb_skills/tool_packs.py",
     "WHATSAPP TOOLS. {held}Call load_skill_tools"): (
        "BATCH_LOADER_RULES, a rule of the same turn. The acts of ALLOWED_ACTS "
        "park behind Confirm there, email follows its own rule, and any other "
        "change goes in the web app."),
    # ── Content, or a note, that a WhatsApp turn can read ──
    ("packages/acb_skills/acb_skills/home_tools.py",
     "A card cannot show it, so nothing was sent"): (
        "Content: a hidden character in an input of a Home tool. The same "
        "answer on every channel. The orchestrator holds these tools with "
        "HOME_TOOLS_ORGS. Finding: a WhatsApp run denies each Home card. So "
        "home_layout never writes there, and no Home write that must ask does."),
    ("packages/acb_skills/acb_skills/integrations_admin_tools.py",
     "Approve or decline a request on its card in the app"): (
        "The note under the app requests of read_agent_access, a read. A "
        "WhatsApp turn can hold it through the org-admin pack, when TOOL_PACKS, "
        "TOOL_PACKS_ORGS and CHAT_PACKS_BATCH_ORGS allow it. No chat decides a "
        "request, on the web too. Finding: WhatsApp has no way to approve or "
        "decline one."),
    # ── The reply code of an email act (H-391): a server fault ──
    ("apps/services/gateway/gateway/routes/whatsapp_channel/acts.py",
     "Metorite cannot make a reply code right now"): (
        "REPLY_CODE_NOT_MADE: an email act with WHATSAPP_ASSISTANT_WRITES on, "
        "when gateway_session_secret is empty or public. No act parks, and "
        "nothing is sent. A server fault, not a channel limit."),
    ("apps/services/gateway/gateway/routes/whatsapp_channel/acts.py",
     "Metorite cannot check reply codes now"): (
        "REPLY_CODE_KEY: the same fault at the member's reply, with writes on. "
        "The act closes void, and nothing is sent or changed. A server fault, "
        "not a channel limit."),
    # ── Not a refusal ──
    ("packages/acb_skills/acb_skills/chat_parity.py",
     "The approval card in the chat reads its own request"): (
        "Not a refusal: the reason of a row of the chat parity table."),
}

#: The words of a refusal for want of a card, and of each text that sends a
#: member to an app for an approval or a change. The incident's own answer
#: matches twice.
_NO_CARD = re.compile(
    r"(cannot|can't|can not) (show|take)[^.]{0,30}(card|step|questions)"
    r"|card cannot show|no card channel"
    r"|(approv|confirm)\w*[^.]{0,60}\b(in|from|on) the (metorite )?(web )?(app|chat)\b"
    r"|\b(make|run|do|ask for|save or send|fix|send|finish|change)\b[^.]{0,40}\b(in|from) the "
    r"(metorite (web )?(app|chat)|web app|web chat|chat app|email app)",
    re.I)

#: The product trees that the scan reads.
_SCANNED = ("apps", "packages")
_SKIPPED_PARTS = ("/tests/", "/.venv/", "node_modules")


def _docstrings(tree: ast.AST) -> set[int]:
    return {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                              ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(n.body[0].value, ast.Constant)}


def _no_card_texts() -> set[tuple[str, str]]:
    """Every string constant of the product code that says "no card here" or
    "go to the app", docstrings aside, as (file, text). A literal part of an
    f-string counts as its own constant."""
    found: set[tuple[str, str]] = set()
    for base in _SCANNED:
        for path in (_REPO / base).rglob("*.py"):
            rel = path.relative_to(_REPO).as_posix()
            if any(part in f"/{rel}" for part in _SKIPPED_PARTS):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            docs = _docstrings(tree)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                        and id(node) not in docs and _NO_CARD.search(node.value)):
                    found.add((rel, node.value))
    return found


def test_the_fence_reads_the_incidents_own_words() -> None:
    """The answer that the owner read on WhatsApp on 2026-10-18 matches. The
    first build of the fence missed it (fix round 1 of the branch)."""
    said = ("I couldn't send it myself: an outgoing mail needs your approval in "
            "the Metorite app, and I can't take that step from here.")
    assert _NO_CARD.search(said)
    assert _NO_CARD.search("Approve it in the Metorite app.")
    assert _NO_CARD.search("Send it from the Email app.")
    assert _NO_CARD.search("Tell the member to make this change in the Metorite web app.")
    assert not _NO_CARD.search("Tap Confirm to make this change, or Cancel.")
    assert not _NO_CARD.search("Reply YES 7K3Q to send it.")


def test_every_no_card_answer_names_its_whatsapp_behaviour() -> None:
    """A new "no card here" or "go to the app" text fails until
    :data:`NO_CARD_TEXTS` names what a WhatsApp member gets. A stale entry
    fails too."""
    found = _no_card_texts()

    def names(rel: str, text: str) -> list[tuple[str, str]]:
        return [k for k in NO_CARD_TEXTS if k[0] == rel and k[1] in text]

    unnamed = sorted((rel, text[:80]) for rel, text in found if not names(rel, text))
    assert not unnamed, f"name the WhatsApp behaviour of: {unnamed}"
    used = {k for rel, text in found for k in names(rel, text)}
    stale = sorted(set(NO_CARD_TEXTS) - used)
    assert not stale, f"stale entries: {stale}"


def test_each_entry_is_ascii_and_says_something() -> None:
    """A key holds no character that an editor can change unseen, and each
    value says what a WhatsApp member gets."""
    for (rel, part), behaviour in NO_CARD_TEXTS.items():
        assert part.isascii() and part.strip(), (rel, part)
        assert (_REPO / rel).is_file(), rel
        assert len(behaviour.split()) >= 5, (rel, part)
