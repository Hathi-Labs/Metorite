"""Unit tests for Phase 7 — learning from the user's draft edits."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from gateway.routes import email as m

from tests.unit._email_fakes import bind_db


def test_normalize_text_collapses_whitespace_and_case() -> None:
    assert m._normalize_text("  Hi   THERE\n\n") == "hi there"


async def test_learn_from_sent_stores_memories_when_edited() -> None:
    # One row satisfies every query the function makes (draft, inbound, user).
    row = SimpleNamespace(
        draft_text="Hi,\n\nThanks for reaching out. Best regards, Vijay Varada",
        from_address={"email": "alice@acme.com"},
        body_text="Original incoming message", snippet="",
        user_id="u@example.com")
    res = MagicMock()
    res.fetchone.return_value = row
    db = AsyncMock()
    db.execute.return_value = res
    memories = AsyncMock(return_value=[
        {"content": "Keep sign-offs to my first name.", "kind": "PREFERENCE",
         "scope": "GLOBAL", "topic": ""},
    ])
    with patch.object(m.automation.drafting, "_tenant_session", bind_db(db)), \
            patch.object(m.automation.drafting, "_llm_extract_reply_memories",
                         memories):
        await m._learn_from_sent("acc-1", "t1", "Hi,\n\nThanks. Best, Vijay")
    memories.assert_awaited()
    # delete-commit + insert-commit
    assert db.commit.await_count == 2


async def test_learn_skips_llm_when_unchanged() -> None:
    draft_row = SimpleNamespace(draft_text="Hi there, thanks!")
    res = MagicMock()
    res.fetchone.return_value = draft_row
    db = AsyncMock()
    db.execute.return_value = res
    llm = AsyncMock()
    with patch.object(m.automation.drafting, "_tenant_session", bind_db(db)), \
            patch.object(m.automation.drafting, "_llm_extract_reply_memories", llm):
        # Same text (modulo whitespace) → nothing to learn.
        await m._learn_from_sent("acc-1", "t1", "Hi there,   thanks!")
    llm.assert_not_awaited()


async def test_learn_skips_llm_when_only_quote_was_appended() -> None:
    # The composer sends the drafted body + the quoted chain concatenated. That
    # is NOT an edit — stripping the quote must make it equal the stored draft so
    # no extraction fires (and the correspondent's quoted prose never leaks into
    # learned preferences).
    draft_row = SimpleNamespace(draft_text="Hi Alice,\n\nSounds good — Friday works.")
    res = MagicMock()
    res.fetchone.return_value = draft_row
    db = AsyncMock()
    db.execute.return_value = res
    llm = AsyncMock()
    sent = (
        "Hi Alice,\n\nSounds good — Friday works.\n\n"
        "On Mon, 21 Jul 2026, Alice <alice@acme.com> wrote:\n"
        "> Are you free Friday to review the quote?\n"
    )
    with patch.object(m.automation.drafting, "_tenant_session", bind_db(db)), \
            patch.object(m.automation.drafting, "_llm_extract_reply_memories", llm):
        await m._learn_from_sent("acc-1", "t1", sent)
    llm.assert_not_awaited()


_NAME = "Ravi Kumar"


async def _learned_from(drafted: str, sent: str) -> list[tuple[str, str]]:
    """``(original, sent)`` of each call to the model, for a mailbox whose
    signature is only a name."""
    res = MagicMock()
    res.fetchone.return_value = SimpleNamespace(
        draft_text=drafted, from_address={"email": "lee@example.com"},
        body_text="Hi", snippet="", user_id="u@example.com")
    db = AsyncMock()
    db.execute.return_value = res
    llm = AsyncMock(return_value=[])
    drafting = m.automation.drafting
    forms = drafting.SignatureForms(_NAME, _NAME)
    with patch.object(drafting, "_tenant_session", bind_db(db)), \
            patch.object(drafting, "_account_forms", AsyncMock(return_value=forms)), \
            patch.object(drafting, "_llm_extract_reply_memories", llm):
        await m._learn_from_sent("acc-1", "t1", sent)
    return [(c.args[1], c.args[2]) for c in llm.await_args_list]


@pytest.mark.parametrize("drafted,sent", [
    (f"Hi,\n\nso {_NAME} will call.", f"Hi,\n\nso {_NAME}\nwill call."),
    (f"Hi,\n\nso {_NAME}\nwill call.", f"Hi,\n\nso {_NAME} will call."),
    (f"so {_NAME} will call.\n\n{_NAME}", f"so {_NAME}\nwill call.\n\n{_NAME}"),
], ids=["sent-wraps", "draft-wraps", "signed"])
async def test_learn_skips_a_line_break_around_the_signature_name(
        drafted: str, sent: str) -> None:
    """A line end straight after the name makes it read as a signature in one
    text only. The member changed no word, so nothing is learned (task 6661)."""
    assert await _learned_from(drafted, sent) == []


async def test_learn_gives_the_model_the_text_with_its_line_breaks() -> None:
    """A real edit still teaches, and the model never reads the folded text."""
    assert await _learned_from(
        f"Hi,\n\nSee you soon.\n\n{_NAME}", f"Hi,\n\nSee you\non Friday.\n\n{_NAME}",
    ) == [("Hi,\n\nSee you soon.", "Hi,\n\nSee you\non Friday.")]


async def test_learn_noop_when_no_stored_draft() -> None:
    res = MagicMock()
    res.fetchone.return_value = None
    db = AsyncMock()
    db.execute.return_value = res
    llm = AsyncMock()
    with patch.object(m.automation.drafting, "_tenant_session", bind_db(db)), \
            patch.object(m.automation.drafting, "_llm_extract_reply_memories", llm):
        await m._learn_from_sent("acc-1", "t1", "anything")
    llm.assert_not_awaited()


async def test_store_ai_draft_upserts() -> None:
    db = AsyncMock()
    await m._store_ai_draft(db, "acc-1", "t1", "Draft body")
    db.execute.assert_awaited_once()
    db.commit.assert_awaited_once()


async def test_store_ai_draft_skips_empty() -> None:
    db = AsyncMock()
    await m._store_ai_draft(db, "acc-1", "", "body")   # no thread id
    await m._store_ai_draft(db, "acc-1", "t1", "   ")  # blank body
    db.execute.assert_not_awaited()


_BOX = "0a0a0a0a-0000-4000-8000-00000000000a"


async def _mem0_writes(*memories: tuple[str, str], sender: str = "ann@acme.com",
                       topic: str = "pricing") -> list[tuple[str, str]]:
    """``(key, text)`` of each write to Mem0, after one sent reply taught the
    ``(scope, content)`` pairs."""
    res = MagicMock()
    res.fetchone.return_value = SimpleNamespace(
        draft_text="Dear Ann, thank you.", from_address={"email": sender},
        body_text="Hi", snippet="", user_id="u@example.com")
    db = AsyncMock()
    db.execute.return_value = res
    write = AsyncMock()
    drafting = m.automation.drafting
    with patch.object(drafting, "_tenant_session", bind_db(db)), \
            patch.object(drafting, "_account_forms",
                         AsyncMock(return_value=drafting._NO_FORMS)), \
            patch.object(drafting, "_maybe_refresh_learned_style", AsyncMock()) as style, \
            patch.object(drafting, "_llm_extract_reply_memories", AsyncMock(return_value=[
                {"content": c, "kind": "FACT", "scope": s, "topic": topic}
                for s, c in memories])), \
            patch("acb_memory.add_memories_background", write):
        await m._learn_from_sent(_BOX, "t1", "Hi Ann, the old price holds.")
    # Each memory is in the table, and the run came to its end.
    assert sum("INSERT INTO email_learned_patterns" in str(c.args[0])
               for c in db.execute.await_args_list) == len(memories)
    style.assert_awaited_once()
    return [(c.args[0], c.args[1][0]["content"]) for c in write.await_args_list]


@pytest.mark.parametrize("scope", ["SENDER", "DOMAIN", "TOPIC"])
async def test_a_scoped_memory_never_goes_to_mem0(scope: str) -> None:
    """Task 6903. Mem0 holds no scope, and the drafter finds its text by meaning
    for any sender. So "offer the old price" for Ann would reach Dana."""
    assert await _mem0_writes((scope, "Offer the old price.")) == []


async def test_only_the_first_global_memory_goes_to_mem0() -> None:
    """Mutation: write the first memory of any scope → Ann's price → red."""
    assert await _mem0_writes(
        ("SENDER", "Offer the old price."), ("GLOBAL", "Sign off with Vijay."),
        ("GLOBAL", "Keep it short."),
    ) == [(m.automation.drafting.email_memory_scope("u@example.com", _BOX),
           "Email reply preference: Sign off with Vijay.")]


@pytest.mark.parametrize(("scope", "sender", "topic", "resolved"), [
    # At a free mail host a DOMAIN memory stays with its one person.
    ("DOMAIN", "ann@gmail.com", "", "SENDER"),
    # With no target the RESOLVED scope is GLOBAL, whatever the model said.
    ("DOMAIN", "", "", "GLOBAL"),
    ("SENDER", "", "", "GLOBAL"),
    ("TOPIC", "ann@acme.com", "", "GLOBAL"),
])
async def test_the_resolved_scope_decides_the_mem0_write(
        scope: str, sender: str, topic: str, resolved: str) -> None:
    assert m.automation.drafting._resolve_memory_scope(
        scope, topic, sender, sender.rpartition("@")[2])[0] == resolved
    writes = await _mem0_writes((scope, "Keep it short."), sender=sender, topic=topic)
    assert [text for _key, text in writes] == (
        ["Email reply preference: Keep it short."] if resolved == "GLOBAL" else [])
