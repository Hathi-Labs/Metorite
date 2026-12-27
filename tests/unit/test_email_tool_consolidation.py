"""Consolidated email-assistant tools: the generalized tools must dispatch to
the right endpoint per their mode/kind arg, and the old behaviours must still be
reachable (so the consolidation is behaviour-preserving, just fewer tools).

Also asserts the registered tool surface shrank and no longer exposes the merged
names, while the old helper functions (search_emails / find_urgent /
suggest_unsubscribes) stay importable. The gateway route that called them is
gone (WS-17 EM-G11f3). The agent still calls suggest_unsubscribes.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_AGENT = (
    Path(__file__).resolve().parents[2]
    / "apps" / "agents" / "agent-email-assistant" / "agents.py"
)


def _load():
    spec = importlib.util.spec_from_file_location("ea_consolidation", _AGENT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


agents = _load()


@pytest.fixture(autouse=True)
def _open_run() -> None:
    """An open run, as the executor binds for each chat turn. With no run
    context, a rule tool holds its outward part, because H-236 fails closed.
    The held run has its own fence: ``test_no_egress_tool_audit.py``."""
    from acb_skills.write_artifact import bind_artifact_context

    bind_artifact_context(no_egress=False)


@pytest.fixture()
def calls(monkeypatch):
    """Record every gateway call the tool makes, returning canned data."""
    rec: dict[str, list] = {"get": [], "post": [], "patch": [], "delete": []}

    async def fake_get(path, params=None):
        rec["get"].append((path, params or {}))
        # EM-G11c1 fix round 1: a card reads the row it names first.
        if path == "/email/accounts":
            return [{"id": "acc", "email_address": "me@x.com",
                     "provider": "gmail"}]
        if path == "/email/rules/history":
            return {"history": [{"id": "e1", "rule_name": "Bank",
                                 "subject": "Hi", "actions": ["ARCHIVE"]}]}
        if path == "/email/rules":
            return {"rules": [{"id": "r1", "name": "Bank", "enabled": True,
                               "actions": []}]}
        if path.endswith("/full-body"):
            return {"subject": "S", "from": "a@b.com", "body_text": "FULL BODY"}
        if path.startswith("/email/messages/"):
            return {"from_address": {"name": "A", "email": "a@b.com"},
                    "subject": "Hi", "body_text": "body", "to_addresses": [],
                    "cc_addresses": [], "attachments": []}
        if path == "/email/knowledge":
            return {"entries": [{"id": "k1", "title": "Old", "content": "c"}]}
        if path == "/email/priority":
            return {"emails": [{"message_id": "p1", "from": "X",
                                "subject": "Imp", "reason": "unread"}]}
        if path == "/email/reply-zero":
            return {"threads": [{"message_id": "n1", "from": "Y", "subject": "NR"}]}
        if path == "/email/messages":  # find_urgent query path
            return {"emails": [], "total": 0}
        if path == "/email/digest":
            return {"sections": [{"title": "To reply", "count": 2,
                                  "items": [{"subject": "One"}, {"subject": "Two"}]}]}
        if path == "/email/learned-patterns":
            return {"patterns": [{"id": "lp1", "pattern": "short replies"}]}
        if path == "/email/rules/patterns":
            return {"patterns": [{"id": "rp1", "pattern_type": "from",
                                  "value": "x", "rule_name": "R"}]}
        return {}

    async def fake_post(path, body):
        rec["post"].append((path, body))
        if path == "/email/sync":
            return {}
        if "resync" in path:
            return {"messages_synced": 42}
        if path.endswith("/approve"):
            return {"actions": ["ARCHIVE"]}
        if path.endswith("/undo"):
            return {"reversed": ["ARCHIVE"]}
        if path == "/email/digest/send":
            return {"to": "me@x.com"}
        return {"id": "new1"}

    async def fake_patch(path, body):
        rec["patch"].append((path, body))
        return {}

    async def fake_delete(path):
        rec["delete"].append(path)
        return {}

    monkeypatch.setattr(agents, "_get", fake_get)
    monkeypatch.setattr(agents, "_post", fake_post)
    monkeypatch.setattr(agents, "_patch", fake_patch)
    monkeypatch.setattr(agents, "_delete", fake_delete)

    # EM-G11c1: each write tool asks a card first. These tests check the
    # dispatch, so the member says yes, in a live chat. A test that checks a
    # "no" patches the card again.
    async def yes(**kw):
        return True

    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", yes)
    monkeypatch.setattr("acb_skills.ask_tools.confirmation_channel_open",
                        lambda: True)
    return rec


# ── Registered surface ───────────────────────────────────────────────────────

def test_surface_shrank_and_merged_names_gone() -> None:
    tools = agents._register_agent_tools()
    # 41 after the consolidation pass, +1 for auto_categorize_inbox (the
    # uncategorized-inbox sweep — categorize_senders only re-projects existing
    # rule labels and cannot categorize mail the rules never reached), +1 for
    # read_email_attachment (WS-17 EM-T11, the text of a file of a mail),
    # +1 for query_insights (WS-17 EM-T14c, the facts of Insights), +1 for
    # forward_email (2026-10-09, a mail and its files to new people).
    # 46 since ``compose_reply`` (EM-CR, 2026-10-20), the reply card. 50
    # since the chat assistant tools (owner, 2026-10-20): edit_draft,
    # snooze_email, find_contact and bulk_manage_inbox. Each has a route of
    # the Email app that the chat could not reach, and none merges into an
    # existing tool without a mode switch the model gets wrong.
    # 53 since send later (H-375): schedule_send, list_scheduled_sends and
    # cancel_scheduled_send. A schedule is its own act with its own card.
    # Chat parity wave 1 (owner, 2026-10-23, §22) adds copy_rules (a copy
    # between two mailboxes is its own act with its own card) and
    # rule_guidance (the classifier guidance and the policies), and
    # voice_profile (a store that feeds drafts, withheld in a held run), and
    # update_account (the name, colour, pool, default and disconnect).
    # 58 since apply_settings_to_mailboxes (multi-inbox chat wave): one card
    # for one settings change in several mailboxes.
    assert len(tools) == 58
    for gone in ("search_emails", "get_important_emails", "find_urgent",
                 "find_needs_reply", "get_full_body_email", "update_rule_state",
                 "approve_execution", "reject_execution", "undo_execution",
                 "get_digest", "send_digest", "resync_account", "add_knowledge",
                 "update_knowledge", "list_learned_patterns", "list_rule_patterns",
                 "delete_learned_pattern", "delete_rule_pattern",
                 # aggressive pass
                 "send_reply", "get_sender_categories", "suggest_unsubscribes",
                 "list_cold_senders", "keep_newsletter", "set_cold_sender",
                 # final pass
                 "get_unread_count", "move_to_folder", "reset_rules",
                 "run_rules_now", "process_past_emails",
                 # cleanup pass
                 "apply_labels", "import_artifact"):
        assert gone not in tools
    for new in ("find_priority", "resolve_execution", "digest", "save_knowledge",
                "list_patterns", "forget_pattern", "set_sender_status", "run_rules",
                "read_email_attachment", "query_insights"):
        assert new in tools
    # Quick-action helpers stay importable even though they're unregistered.
    assert callable(agents.search_emails) and callable(agents.find_urgent)
    assert callable(agents.suggest_unsubscribes)  # the agent calls it


# ── run_rules(scope) + install_default_rules(reset) + manage_inbox(move) ──────

async def test_run_rules_scope_dispatch(calls) -> None:
    await agents.run_rules("acc", scope="new")
    assert calls["post"][-1][0] == "/email/rules/run"
    await agents.run_rules("acc", scope="past", days=14)
    assert calls["post"][-1][0] == "/email/rules/process-past"


async def test_install_default_rules_reset(calls) -> None:
    await agents.install_default_rules("acc")
    assert "install-presets" in calls["post"][-1][0]
    await agents.install_default_rules("acc", reset=True)
    assert "reset" in calls["post"][-1][0]


async def test_manage_inbox_move_uses_patch(calls) -> None:
    # No account_id: each message acts in its own mailbox (EM-T8e-2).
    await agents.manage_inbox("archive", ["m1"])
    assert calls["post"][-1][0] == "/email/messages/bulk"
    out = await agents.manage_inbox("move", ["m1", "m2"], folder="Archive")
    # move goes through per-message PATCH, not the bulk endpoint.
    assert any(p[0] == "/email/messages/m1" for p in calls["patch"])
    assert "Moved" in out
    # move without a folder is rejected.
    assert "folder" in await agents.manage_inbox("move", ["m1"])


async def test_manage_inbox_label_absorbs_apply_labels(calls) -> None:
    out = await agents.manage_inbox(
        "label", ["m1", "m2"], add_labels=["Finance"], remove_labels=["FYI"])
    # label goes through per-message PATCH carrying add/remove labels.
    patched = [p for p in calls["patch"] if p[0] == "/email/messages/m1"]
    assert patched and patched[-1][1].get("add_labels") == ["Finance"]
    assert patched[-1][1].get("remove_labels") == ["FYI"]
    assert "Updated labels" in out
    # label with nothing to change is rejected.
    assert "add_labels" in await agents.manage_inbox("label", ["m1"])


# ── send_email absorbing send_reply ──────────────────────────────────────────

async def test_send_email_reply_derives_recipient_and_subject(calls, monkeypatch) -> None:
    async def yes(**kw):
        return True
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", yes)
    out = await agents.send_email("acc", body="Thanks!", reply_to_email_id="m1")
    # Derived to/subject from the original (fake_get returns from a@b.com / "Hi").
    sent = [c for c in calls["post"] if c[0] == "/email/send"][-1][1]
    assert sent["to"] == ["a@b.com"]
    assert sent["subject"] == "Re: Hi"
    assert sent["reply_to_message_id"] == "m1"
    assert "Replied to" in out


async def test_send_email_new_requires_recipient(calls, monkeypatch) -> None:
    async def yes(**kw):
        return True
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", yes)
    out = await agents.send_email("acc", body="Hi", subject="S")
    assert "No recipient" in out  # no `to` and no reply target


# ── list_senders(view) + set_sender_status ───────────────────────────────────

async def test_list_senders_view_dispatch(calls) -> None:
    await agents.list_senders("acc", view="top")
    assert calls["get"][-1][0] == "/email/senders"
    await agents.list_senders("acc", view="categories")
    assert calls["get"][-1][0] == "/email/senders/categories"
    await agents.list_senders("acc", view="cold")
    assert calls["get"][-1][0] == "/email/cold-senders"
    await agents.list_senders("acc", view="unsubscribe")
    assert calls["get"][-1][0] == "/email/senders"  # suggest_unsubscribes path


async def test_set_sender_status_dispatch(calls) -> None:
    await agents.set_sender_status("acc", "x@y.com", "cold")
    assert calls["post"][-1][0] == "/email/cold-senders"
    assert calls["post"][-1][1]["status"] == "AI_LABELED_COLD"
    await agents.set_sender_status("acc", "x@y.com", "not_cold")
    assert calls["post"][-1][1]["status"] == "USER_REJECTED_COLD"
    await agents.set_sender_status("acc", "x@y.com", "keep")
    assert calls["post"][-1][0] == "/email/newsletters"
    bad = await agents.set_sender_status("acc", "x@y.com", "weird")
    assert "cold" in bad


# ── find_priority ────────────────────────────────────────────────────────────

async def test_find_priority_dispatch(calls) -> None:
    await agents.find_priority("acc", kind="important")
    assert calls["get"][-1][0] == "/email/priority"
    await agents.find_priority("acc", kind="needs_reply")
    assert calls["get"][-1][0] == "/email/reply-zero"
    await agents.find_priority("acc", kind="urgent")
    assert calls["get"][-1][0] == "/email/messages"
    # Unknown kind falls back to needs-reply.
    await agents.find_priority("acc", kind="weird")
    assert calls["get"][-1][0] == "/email/reply-zero"


# ── read_email(full=…) ───────────────────────────────────────────────────────

async def test_read_email_full_hits_fullbody(calls) -> None:
    out = await agents.read_email("m1", full=True)
    assert calls["get"][-1][0] == "/email/messages/m1/full-body"
    assert "FULL BODY" in out
    await agents.read_email("m1")
    assert calls["get"][-1][0] == "/email/messages/m1"


# ── update_rule(enabled=…) ───────────────────────────────────────────────────

async def test_update_rule_toggle(calls) -> None:
    out = await agents.update_rule("acc", "r1", enabled=False)
    assert calls["patch"][-1][1]["enabled"] is False
    assert "disabled" in out


# ── resolve_execution ────────────────────────────────────────────────────────

async def test_resolve_execution_decisions(calls) -> None:
    await agents.resolve_execution("e1", "approve")
    assert calls["post"][-1][0].endswith("/approve")
    await agents.resolve_execution("e1", "undo")
    assert calls["post"][-1][0].endswith("/undo")
    bad = await agents.resolve_execution("e1", "nope")
    assert "approve" in bad


# ── digest ───────────────────────────────────────────────────────────────────

async def test_digest_preview_is_formatted_not_json(calls, monkeypatch) -> None:
    async def yes(**kw):
        return True
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", yes)
    out = await agents.digest("acc", period="day")
    assert calls["get"][-1][0] == "/email/digest"
    assert "To reply" in out and "{" not in out  # readable bullets, not raw JSON
    sent = await agents.digest("acc", send=True)
    assert calls["post"][-1][0] == "/email/digest/send"
    assert "sent" in sent


async def test_digest_send_is_gated_and_fails_closed(calls, monkeypatch) -> None:
    """send=True emails the mailbox — a confirmation card the user must approve.
    With no interactive stream (non-interactive default deny) it must NOT send."""
    async def no(**kw):
        return False
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", no)
    out = await agents.digest("acc", send=True)
    assert out.startswith(("Declined:", "Not shown:"))  # HRD-7: the one table
    assert not any(c[0] == "/email/digest/send" for c in calls["post"])


# ── sync_account ─────────────────────────────────────────────────────────────

async def test_sync_account_incremental_vs_full(calls, monkeypatch) -> None:
    async def yes(**kw):
        return True
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", yes)
    await agents.sync_account("acc")
    assert calls["post"][-1][0] == "/email/sync"
    await agents.sync_account("acc", full=True)
    assert calls["post"][-1][0].endswith("/resync?purge=false")


_LINES = ["This deletes the stored mail since 27 November 2026.",
          "Your drafts stay.", "Insights uses AI credits."]


@pytest.mark.parametrize("full", [False, True])
@pytest.mark.parametrize("answer", [True, False])
async def test_a_hard_resync_runs_only_after_its_card(
    calls, monkeypatch, full, answer,
) -> None:
    """EM-T6h (task 6919): the card shows the words of the gateway, and a
    declined card sends nothing."""
    cards: list[dict] = []

    async def _card(**kw):
        cards.append(kw)
        return answer

    async def _plan(path, params=None):
        assert path == "/email/accounts/acc/hard-resync"
        return {"allowed": True, "reason": None, "lines": _LINES}
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", _card)
    monkeypatch.setattr(agents, "_get", _plan)
    before = list(calls["post"])
    out = await agents.sync_account("acc", full=full, purge=True)
    assert len(cards) == 1 and all(line in cards[0]["detail"] for line in _LINES)
    sent = [c[0] for c in calls["post"][len(before):]]
    if answer:
        assert sent == ["/email/accounts/acc/resync?purge=true"]
        assert out.startswith("Hard resync started.")
    else:
        assert sent == [] and "Nothing was deleted" in out


async def test_a_refused_hard_resync_shows_its_reason_and_no_card(
    calls, monkeypatch,
) -> None:
    async def _card(**kw):
        raise AssertionError("a card for an act that cannot run")

    async def _plan(path, params=None):
        return {"allowed": False, "reason": "Sync is off.", "lines": _LINES}
    monkeypatch.setattr("acb_skills.ask_tools.request_confirmation", _card)
    monkeypatch.setattr(agents, "_get", _plan)
    before = list(calls["post"])
    assert await agents.sync_account("acc", purge=True) == "Sync is off."
    assert calls["post"] == before


# ── save_knowledge ───────────────────────────────────────────────────────────

async def test_save_knowledge_add_vs_update(calls) -> None:
    # title and content are keyword-only since EM-T8e-2 made account_id
    # optional, so the tool schema still marks both as required.
    await agents.save_knowledge("acc", title="T", content="C")  # add → POST
    assert calls["post"][-1][0] == "/email/knowledge"
    await agents.save_knowledge(
        "acc", title="T2", content="C2", knowledge_id="k1")  # edit → PATCH
    assert calls["patch"][-1][0] == "/email/knowledge/k1"


# ── list_patterns / forget_pattern ───────────────────────────────────────────

async def test_patterns_by_kind(calls) -> None:
    await agents.list_patterns("acc", kind="draft")
    assert calls["get"][-1][0] == "/email/learned-patterns"
    await agents.list_patterns("acc", kind="rule")
    assert calls["get"][-1][0] == "/email/rules/patterns"
    await agents.forget_pattern("lp1", kind="draft")
    assert calls["delete"][-1] == "/email/learned-patterns/lp1"
    await agents.forget_pattern("rp1", kind="rule")
    assert calls["delete"][-1] == "/email/rules/patterns/rp1"
