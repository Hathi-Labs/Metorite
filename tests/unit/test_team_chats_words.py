"""TC-3a: a text that says "this chat read mail" names the team chat too (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §7.3 item 3. A chat that read a
team chat holds the same tools off as a chat that read mail. So each text that
gives mail as the reason goes through ``egress.in_words_of_mark``, or the model
tells the member that the chat read an email that it never read.

This file finds each such text in the source, so a NEW one is red until it
takes the words or says here why it does not. It lists Python files with a
glob, so it is a file of its own. ``test_team_chats_guards.py`` reads the texts
of ``egress`` through the functions that give them.

Mutations, each red here (R7): give one of the :data:`WORDED` texts back as it
is; drop its phrase from ``egress._TEAM_CHAT_WORDS``; add a text "This chat
read mail, so ..." to another module.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from acb_skills import egress

ROOT = Path(__file__).resolve().parents[2]

#: "this chat read email", "that chat reads any email", and their forms.
_REASON = re.compile(
    r"\b(?:this|that) (?:chat|conversation) (?:read|reads|holds)\b[^.,]{0,70}"
    r"\b(?:e?mails?|outside senders)\b", re.I)

EMAIL_AGENT = "apps/agents/agent-email-assistant/agents.py"
DATASETS = "apps/services/gateway/gateway/datasets/store.py"
GATE = "apps/services/orchestrator/orchestrator/_tool_injection.py"
MY_TASKS = "apps/skills/skill-my-tasks/skill_my_tasks/core.py"
SKILLS = "packages/acb_skills/acb_skills/"

#: Each text that takes the words, outside ``egress``, and the call that gives
#: them. The key is the file and the name that holds the text.
WORDED = {
    (EMAIL_AGENT, "_OLDER_HELD"): "_in_words_of_mark(_OLDER_HELD)",
    (EMAIL_AGENT, "_HELD_REPLY_CC_REFUSED"): "_in_words_of_mark(_HELD_REPLY_CC_REFUSED)",
    (EMAIL_AGENT, "_held_settings"): "_in_words_of_mark(\n",
    (EMAIL_AGENT, "edit_draft"): "_in_words_of_mark(\n",
    (DATASETS, "MAIL_REFUSED"): "in_words_of_mark(MAIL_REFUSED)",
    (GATE, "UNTRUSTED_ANSWER_REFUSED"): "in_words_of_mark(UNTRUSTED_ANSWER_REFUSED)",
    (MY_TASKS, "MAIL_HELD_AI"): "in_words_of_mark(MAIL_HELD_AI)",
    (SKILLS + "chat_room_tools.py", "_HELD"): "_in_words(_HELD)",
    (SKILLS + "chat_room_tools.py", "_TARGET_MARKED"): "_in_words(_TARGET_MARKED, cid)",
    (SKILLS + "server_brief.py", "REASON_TEXT"): "in_words_of_mark(text)",
    (SKILLS + "server_brief.py", "PERM1_REASON_TEXT"): "in_words_of_mark(text)",
    (SKILLS + "studio_plan_card.py", "approve_line"): "in_words_of_mark(\n",
    (SKILLS + "studio_tools.py", "PLAN_APPROVE_HELD"): "_in_words(PLAN_APPROVE_HELD)",
    (SKILLS + "studio_tools.py", "_SMUGGLED"): "_in_words(_SMUGGLED)",
    (SKILLS + "studio_tools.py", "_PUBLISH_HELD_WONT_FIT"): "_in_words(_PUBLISH_HELD_WONT_FIT)",
    (SKILLS + "studio_tools.py", "_LIVE_SAVE_NOTE"): "_in_words(_LIVE_SAVE_NOTE)",
    (SKILLS + "whatsapp_acts.py", "EGRESS_PARKED_TEXT"): "in_words_of_mark(EGRESS_PARKED_TEXT)",
}

#: Each text that stays, and why.
STAYS = {
    ("apps/services/gateway/gateway/routes/email/automation/reply_card.py",
     "HELD_BCC_REFUSED"): "a route of the gateway, which holds no run and no mark",
    ("apps/services/gateway/gateway/routes/email/automation/reply_card.py",
     "HELD_DRAFT_BCC_NOTICE"): "a route of the gateway, which holds no run and no mark",
    (SKILLS + "ask_tools.py", "SKIP_HELD_AFTER_MAIL"): "a run that holds an email pack",
}

_FUNCTIONS = ast.FunctionDef | ast.AsyncFunctionDef


def _text(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "{}"
                       for v in node.values)
    return None


def _reasons(source: str) -> dict[str, list[str]]:
    """Each text of *source* that gives mail as the reason, by the function or
    the module constant that holds it. A docstring is no text."""
    tree = ast.parse(source)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.ClassDef | _FUNCTIONS)
            and n.body and isinstance(n.body[0], ast.Expr)}
    found: dict[str, list[str]] = {}

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = name
            if isinstance(child, _FUNCTIONS):
                inner = child.name
            elif not name and isinstance(child, ast.Assign):
                inner = ast.unparse(child.targets[0])
            elif not name and isinstance(child, ast.AnnAssign):
                inner = ast.unparse(child.target)
            text = None if id(child) in docs else _text(child)
            if text is not None and _REASON.search(" ".join(text.split())):
                found.setdefault(inner, []).append(text)
            visit(child, inner)

    visit(tree, "")
    return found


@pytest.fixture(scope="module")
def found() -> dict[tuple[str, str], list[str]]:
    out: dict[tuple[str, str], list[str]] = {}
    for top in ("apps", "packages"):
        for path in sorted((ROOT / top).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel == SKILLS + "egress.py":
                continue
            source = path.read_text(encoding="utf-8-sig", errors="replace")
            if _REASON.search(" ".join(source.replace('"', "").split())):
                out.update({(rel, name): v for name, v in _reasons(source).items()})
    return out


def test_each_text_is_known(found) -> None:
    """A new name here: give its text through ``egress.in_words_of_mark``, with
    its phrase in ``egress._TEAM_CHAT_WORDS``, and add it to :data:`WORDED`."""
    assert set(found) == set(WORDED) | set(STAYS)


@pytest.mark.parametrize("key", sorted(WORDED), ids=lambda k: f"{Path(k[0]).stem}.{k[1]}")
def test_each_text_takes_the_words(found, key, monkeypatch) -> None:
    source = (ROOT / key[0]).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    assert WORDED[key] in source, f"{key[1]} is given with no words"
    monkeypatch.setattr(egress, "mark_source", lambda _ctx=None: egress.MARK_SOURCE_TEAM_CHAT)
    texts = [t for t in found[key] if "because this chat reads mail" not in t
             and not t.startswith("This message reads mail")]  # the run holds an email pack
    assert texts, key
    for text in texts:
        worded = egress.in_words_of_mark(text)
        assert "team chat" in worded, worded
        assert not _REASON.search(" ".join(worded.split())), worded


def test_the_finder_sees_the_texts_that_it_must() -> None:
    """Non-vacuity."""
    for text in ("This chat read outside mail, so a save shows a card.",
                 "Nothing changed. This chat read email from outside senders.",
                 "before that chat reads any email", "This chat holds text from email, and"):
        assert _REASON.search(text), text
    for text in ("This chat read the messages of a team chat, so a save shows a card.",
                 "This chat read text from outside, so I cannot change your profile.",
                 "Send the email from this chat."):
        assert not _REASON.search(text), text
