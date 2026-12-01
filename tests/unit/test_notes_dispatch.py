"""Action-item dispatch — the routing rules that must never guess.

The dispatcher sends real emails and creates real tasks from meeting
transcripts, so the safety-critical parts are pure and tested directly:
recipient resolution (a wrong guess emails a real, wrong person) and the
kind gate that decides which system an item goes to.
"""
from __future__ import annotations

from gateway.routes.notes import dispatch


# ── Recipient resolution: send only when unambiguous ─────────────────────────

_ATTENDEES = [
    {"name": "Sarah Chen", "email": "sarah@acme.com"},
    {"name": "Rahul Mehta", "email": "rahul@fracktal.in"},
    {"name": "No Email Listed"},
]


def test_literal_address_passes_through() -> None:
    assert dispatch.resolve_recipient("ops@acme.com", []) == "ops@acme.com"


def test_first_name_resolves_to_the_single_matching_attendee() -> None:
    assert dispatch.resolve_recipient("Sarah", _ATTENDEES) == "sarah@acme.com"
    assert dispatch.resolve_recipient("sarah", _ATTENDEES) == "sarah@acme.com"


def test_full_name_resolves() -> None:
    assert dispatch.resolve_recipient("Sarah Chen", _ATTENDEES) == "sarah@acme.com"


def test_ambiguous_or_unknown_names_refuse() -> None:
    """The core guarantee: no match and multi-match both mean 'do not send'."""
    two_sarahs = _ATTENDEES + [{"name": "Sarah Lopez", "email": "sl@x.com"}]
    assert dispatch.resolve_recipient("Sarah", two_sarahs) is None
    assert dispatch.resolve_recipient("someone from finance", _ATTENDEES) is None
    assert dispatch.resolve_recipient("", _ATTENDEES) is None
    assert dispatch.resolve_recipient(None, _ATTENDEES) is None


def test_attendee_without_address_never_matches() -> None:
    assert dispatch.resolve_recipient("No Email Listed", _ATTENDEES) is None


def test_malformed_literal_is_not_an_address() -> None:
    assert dispatch.resolve_recipient("sarah@", _ATTENDEES) is None
    assert dispatch.resolve_recipient("@acme.com", _ATTENDEES) is None


# ── Task 4778: a send goes only to an attendee or to the owner ──────────────

OWNER = "me@fracktal.in"


def test_a_model_written_literal_address_is_not_sendable() -> None:
    got = dispatch.check_recipient("ops@evil.test", _ATTENDEES, OWNER)
    assert got == dispatch.RecipientCheck("ops@evil.test", False)


def test_an_attendee_address_or_name_is_sendable() -> None:
    assert dispatch.check_recipient("SARAH@acme.com", _ATTENDEES, OWNER).sendable
    got = dispatch.check_recipient("Rahul", _ATTENDEES, OWNER)
    assert got == dispatch.RecipientCheck("rahul@fracktal.in", True)


def test_a_match_sends_to_the_stored_address() -> None:
    """Review round 1: the send goes to the stored text, not the model's."""
    got = dispatch.check_recipient("SARAH@ACME.COM", _ATTENDEES, OWNER)
    assert got == dispatch.RecipientCheck("sarah@acme.com", True)


def test_a_unicode_look_alike_is_not_sendable() -> None:
    """``casefold`` made ``straße`` equal ``strasse`` and U+212A equal ``k``."""
    people = [{"name": "Bob", "email": "bob@strasse.test"},
              {"name": "Kim", "email": "kim@acme.test"}]
    for written in ("bob@straße.test", "\u212aim@acme.test", "BOB@STRAẞE.TEST"):
        got = dispatch.check_recipient(written, people, OWNER)
        assert got == dispatch.RecipientCheck(written, False), written
    exact = [{"name": "Jo", "email": "jö@acme.test"}]
    assert dispatch.check_recipient("jö@acme.test", exact, OWNER).sendable
    assert not dispatch.check_recipient("JÖ@acme.test", exact, OWNER).sendable


def test_the_owners_own_address_is_sendable() -> None:
    assert dispatch.check_recipient(" Me@Fracktal.in ", [], OWNER).sendable


def test_no_address_is_not_sendable() -> None:
    assert dispatch.check_recipient("someone from finance", _ATTENDEES, OWNER) == (
        dispatch.RecipientCheck(None, False))
    assert not dispatch.check_recipient("x@y.z", None, None).sendable
    assert not dispatch.check_recipient("x@y.z", [{"email": ""}], "").sendable


def test_the_send_branch_reads_the_check() -> None:
    """The one send call of the notes dispatch needs ``check.sendable``."""
    import inspect

    src = inspect.getsource(dispatch._dispatch_email)
    assert "if recipient and check.sendable and draft and not draft_only:" in src
    assert src.count("send_message(") == 1


# ── Task 4778: the claim ─────────────────────────────────────────────────────


def test_the_claim_is_one_conditional_update() -> None:
    sql = " ".join(dispatch._CLAIM_SQL.split())
    assert sql.startswith("UPDATE action_item SET dispatch_ref = :claim")
    assert "status = 'draft'" in sql and "dispatch_ref IS NULL" in sql
    assert "kind <> 'email'" in sql, "a stale email claim must never be taken again"
    assert sql.endswith("RETURNING id")


def test_regenerate_keeps_a_claimed_draft() -> None:
    """A regenerate that deletes a claimed row lets a new row act again."""
    import inspect

    from gateway.routes.notes import summaries

    src = " ".join(inspect.getsource(summaries).split())
    assert ('"DELETE FROM action_item WHERE meeting_id=:id " '
            '"AND status=\'draft\' AND resulting_task_id IS NULL " '
            '"AND dispatch_ref IS NULL"') in src


# ── Document slugs ───────────────────────────────────────────────────────────

def test_slugify_is_filesystem_safe_and_bounded() -> None:
    assert dispatch.slugify("Q3 Pricing Proposal — Acme!") == "q3-pricing-proposal-acme"
    assert dispatch.slugify("") == "untitled"
    assert len(dispatch.slugify("x" * 500)) <= 60


# ── Kinds ────────────────────────────────────────────────────────────────────

def test_kinds_are_the_three_dispatchable_systems() -> None:
    assert dispatch.KINDS == ("task", "email", "document")


def test_auto_confidence_gate_matches_bulk_approve() -> None:
    """Auto-dispatch inherits the same 0.8 bar the approve-all button set —
    lowering it silently would auto-send lower-quality extractions."""
    assert dispatch.MIN_AUTO_CONFIDENCE == 0.8
