"""TC-3a: a text that says "this chat read mail" names the team chat too (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §7.3 item 3. A chat that read a
team chat holds the same tools off as a chat that read mail. So each text that
gives mail as the reason goes through ``egress.in_words_of_mark``, or the model
tells the member that the chat read an email that it never read.

This file finds each such text in the source, so a NEW one is red until it
takes the words or says here why it does not. It lists Python files with a
glob, so it is a file of its own. ``test_team_chats_guards.py`` reads the texts
of ``egress`` through the functions that give them.

It COUNTS the places that give each text. One place of a text with the words
does not cover a second place with none.

Mutations, each red here (R7): give one of the :data:`WORDED` texts back as it
is, also at one of its places only; drop its phrase from
``egress._TEAM_CHAT_WORDS``; add a text "This chat read mail, so ..." to another
module.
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

#: The calls that give a text its words.
WRAPPERS = {"in_words_of_mark", "_in_words", "_in_words_of_mark"}

#: Each text that takes the words, outside ``egress``, and HOW MANY places give
#: it. The key is the file and the name that holds the text: a constant, or the
#: function that holds it inline. Each place must be inside a call of
#: :data:`WRAPPERS`, so one place with no words is red, and so is a new place.
WORDED = {
    # The removal, the load of older mail, and the Hard resync (EM-T6h).
    (EMAIL_AGENT, "_OLDER_HELD"): 3,
    (EMAIL_AGENT, "_HELD_REPLY_CC_REFUSED"): 1,
    (EMAIL_AGENT, "_held_settings"): 1,
    (EMAIL_AGENT, "edit_draft"): 1,
    (DATASETS, "MAIL_REFUSED"): 1,
    (GATE, "UNTRUSTED_ANSWER_REFUSED"): 1,
    (MY_TASKS, "MAIL_HELD_AI"): 1,
    (SKILLS + "chat_room_tools.py", "_HELD"): 1,
    (SKILLS + "chat_room_tools.py", "_TARGET_MARKED"): 6,
    (SKILLS + "studio_plan_card.py", "approve_line"): 1,
    (SKILLS + "studio_tools.py", "PLAN_APPROVE_HELD"): 1,
    (SKILLS + "studio_tools.py", "_SMUGGLED"): 1,
    (SKILLS + "studio_tools.py", "_PUBLISH_HELD_WONT_FIT"): 1,
    (SKILLS + "studio_tools.py", "_LIVE_SAVE_NOTE"): 1,
    (SKILLS + "whatsapp_acts.py", "EGRESS_PARKED_TEXT"): 1,
}

#: Two tables of texts by a reason code. ``server_brief.reason_line`` is their
#: one reader, and ``test_team_chats_guards.py`` reads the texts through it.
BY_READER = {
    (SKILLS + "server_brief.py", "REASON_TEXT"),
    (SKILLS + "server_brief.py", "PERM1_REASON_TEXT"),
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
    assert set(found) == set(WORDED) | BY_READER | set(STAYS)


def _places(source: str, name: str) -> tuple[int, int]:
    """How many places of *source* give the text *name*: with the words, and
    without. A constant is given where the code reads it, and an inline text of
    the function *name* is given where it stands."""
    tree = ast.parse(source)
    inline = next((n for n in ast.walk(tree)
                   if isinstance(n, _FUNCTIONS) and n.name == name), None)
    found = [0, 0]

    def given(node: ast.AST) -> bool:
        if inline is not None:
            text = _text(node)
            return text is not None and bool(_REASON.search(" ".join(text.split())))
        return isinstance(getattr(node, "ctx", None), ast.Load) and (
            getattr(node, "id", None) == name or getattr(node, "attr", None) == name)

    def visit(node: ast.AST, worded: bool) -> None:
        if given(node):
            found[0 if worded else 1] += 1
            return
        func = getattr(node, "func", None)
        inside = worded or (isinstance(node, ast.Call) and WRAPPERS & {
            getattr(func, "id", None), getattr(func, "attr", None)} != set())
        for child in ast.iter_child_nodes(node):
            visit(child, inside)

    visit(inline if inline is not None else tree, False)
    return found[0], found[1]


@pytest.mark.parametrize("key", sorted(WORDED), ids=lambda k: f"{Path(k[0]).stem}.{k[1]}")
def test_each_place_gives_the_words(found, key) -> None:
    source = (ROOT / key[0]).read_text(encoding="utf-8-sig")
    assert _places(source, key[1]) == (WORDED[key], 0), (
        f"{key[1]}: the places with the words, and the places with none")
    # No other file gives it: a text with the words here and none there is red.
    assert not [other for other, name in found if name == key[1] and other != key[0]]


@pytest.mark.parametrize("key", sorted(WORDED), ids=lambda k: f"{Path(k[0]).stem}.{k[1]}")
def test_the_words_change_each_text(found, key, monkeypatch) -> None:
    monkeypatch.setattr(egress, "mark_source", lambda _ctx=None: egress.MARK_SOURCE_TEAM_CHAT)
    for text in found[key]:
        worded = egress.in_words_of_mark(text)
        assert "team chat" in worded, worded
        assert not _REASON.search(" ".join(worded.split())), worded


def test_the_count_sees_a_place_with_no_words() -> None:
    """Non-vacuity."""
    two = ("T = 'This chat read mail, so no.'\n"
           "def a():\n    return _refusal(_in_words(T), x=1)\n"
           "def b():\n    return _refusal(T)\n")
    assert _places(two, "T") == (1, 1)
    inline = ("def a(x):\n    if x:\n        return in_words_of_mark('This chat read mail.')\n"
              "    return 'This chat read mail.'\n")
    assert _places(inline, "a") == (1, 1)
    assert _places("import m\nm._in_words(m.T)\nm.T.format(1)\n", "T") == (1, 1)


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
