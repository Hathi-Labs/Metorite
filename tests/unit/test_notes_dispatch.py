"""Action-item dispatch — the routing rules that must never guess.

The dispatcher sends real emails and creates real tasks from meeting
transcripts, so the safety-critical parts are pure and tested directly:
recipient resolution (a wrong guess emails a real, wrong person) and the
kind gate that decides which system an item goes to.
"""
from __future__ import annotations

import pytest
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


# ── Task 4829: a regenerate holds a repeat email ─────────────────────────────


def test_the_held_token_never_changes() -> None:
    """Rows in the database carry this token, and every gate tests it. A
    change of the string would free each held row, so a second mail could
    go. The token holds no LIKE wildcard. A row that the first build held
    (the old text, no token) stays held."""
    from gateway.routes.notes import actions

    assert actions.HELD_TOKEN == "[held:duplicate] "
    assert "%" not in actions.HELD_TOKEN and "_" not in actions.HELD_TOKEN
    assert actions.HELD_MARKER.startswith(actions.HELD_TOKEN)
    assert actions.is_held(actions.HELD_MARKER)
    assert actions.is_held(actions.HELD_TOKEN + "any later text")
    assert actions.is_held(actions._HELD_LEGACY_TEXT)
    assert not actions.is_held(actions.DUPLICATE_ITEM)
    assert not actions.is_held("provider said no") and not actions.is_held(None)
    assert actions.shown_error(actions.HELD_MARKER) == actions.DUPLICATE_ITEM
    assert actions.HELD_PARAMS == {"held_like": "[held:duplicate] %",
                                   "held_old": actions._HELD_LEGACY_TEXT}


def test_no_acted_email_holds_nothing() -> None:
    """The first generate: two emails to one person both stay sendable."""
    assert dispatch.hold_email("Sarah", _ATTENDEES, "me@x.com", None) is False
    assert dispatch.hold_email("nobody", _ATTENDEES, "me@x.com", None) is False


def test_an_acted_recipient_holds_each_new_email_to_it() -> None:
    acted = dispatch.ActedEmails(frozenset({"sarah@acme.com"}), False)
    # Any words, any language: the rule reads no text.
    assert dispatch.hold_email("Sarah", _ATTENDEES, "me@x.com", acted)
    assert dispatch.hold_email("SARAH@acme.com", _ATTENDEES, "me@x.com", acted)
    # Another known attendee, or the owner, is a normal draft.
    assert not dispatch.hold_email("Rahul", _ATTENDEES, "me@x.com", acted)
    assert not dispatch.hold_email("me@x.com", _ATTENDEES, "me@x.com", acted)


def test_an_unknown_or_look_alike_recipient_is_held_after_an_act() -> None:
    acted = dispatch.ActedEmails(frozenset({"sarah@acme.com"}), False)
    assert dispatch.hold_email("someone from finance", _ATTENDEES, None, acted)
    assert dispatch.hold_email(None, _ATTENDEES, None, acted)
    assert dispatch.hold_email("ops@evil.test", _ATTENDEES, None, acted)
    assert dispatch.hold_email("\u212arahul@fracktal.in", _ATTENDEES, None, acted)
    assert not dispatch.hold_email("Rahul", _ATTENDEES, None, acted)


def test_the_claim_never_takes_a_held_row() -> None:
    sql = " ".join(dispatch._CLAIM_SQL.split())
    assert "AND NOT (dispatch_error IS NOT NULL AND (dispatch_error LIKE " \
        ":held_like OR dispatch_error = :held_old))" in sql
    assert "'acted_to', CAST(:to AS text)" in sql, (
        "the claim must store the address of the act")
    assert "'acted_known', CAST(:known AS boolean)" in sql


def test_an_act_with_no_address_holds_every_email() -> None:
    acted = dispatch.ActedEmails(frozenset({"sarah@acme.com"}), True)
    assert dispatch.hold_email("Rahul", _ATTENDEES, None, acted)
    assert dispatch.hold_email("me@x.com", _ATTENDEES, "me@x.com", acted)


def test_the_same_hint_as_an_act_is_held_by_exact_equality_only() -> None:
    acted = dispatch.ActedEmails(frozenset({"sarah@acme.com"}), False,
                                 frozenset({"rahul"}))
    assert dispatch.hold_email(" RAHUL ", _ATTENDEES, None, acted)
    # No other compare of text: another hint to a known attendee sends.
    assert not dispatch.hold_email("Rahul Mehta", _ATTENDEES, None, acted)


# ── NOTES_AUTO_DISPATCH_ORGS: the one reader (task 4778 slice B2) ────────────


@pytest.mark.parametrize(
    ("raw", "org", "want"),
    [("", "org-1", False), ("org-1", "org-1", True), ("ORG-2, org-1", "org-1", True),
     ("org-2", "org-1", False), ("*", "org-1", True), ("*", "", False),
     ("*", None, False), ("org-1", "ORG-1", True), (" , ", "org-1", False)],
)
def test_the_auto_dispatch_flag_reader(monkeypatch, raw, org, want) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "notes_auto_dispatch_orgs", raw)
    assert dispatch.auto_dispatch_allowed(org) is want


def test_the_auto_dispatch_flag_is_empty_by_default() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["notes_auto_dispatch_orgs"].default == ""


# ── settings.load_strict: a failed read never gives the defaults (B2) ────────


class _Result:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _Db:
    def __init__(self, row=None, error: Exception | None = None):
        self.row, self.error = row, error

    async def execute(self, *_a, **_kw):
        if self.error is not None:
            raise self.error
        return _Result(self.row)


async def test_load_strict_gives_the_defaults_only_for_a_missing_row() -> None:
    from gateway.routes.notes import settings as notes_settings

    got = await notes_settings.load_strict("me@x.com", _Db(row=None))
    assert (got.auto_dispatch_tasks, got.auto_dispatch_emails,
            got.auto_dispatch_docs) == (True, True, True)


async def test_load_strict_raises_on_a_read_error() -> None:
    from gateway.routes.notes import settings as notes_settings

    with pytest.raises(RuntimeError):
        await notes_settings.load_strict(
            "me@x.com", _Db(error=RuntimeError("statement timeout")))
    # `load` keeps its contract: it never raises.
    got = await notes_settings.load(
        "me@x.com", _Db(error=RuntimeError("statement timeout")))
    assert got.auto_dispatch_tasks is True


async def test_load_strict_raises_on_a_bad_row_and_an_empty_owner() -> None:
    from types import SimpleNamespace

    from gateway.routes.notes import settings as notes_settings

    bad = SimpleNamespace(
        template_instructions=[1], instructions="", copilot_default_on=False,
        copilot_sensitivity="normal", default_template=None, bot_name=None,
        live_transcription="auto", auto_dispatch_tasks=False,
        auto_dispatch_emails=False, auto_dispatch_docs=False)
    with pytest.raises(AttributeError):
        await notes_settings.load_strict("me@x.com", _Db(row=bad))
    with pytest.raises(ValueError):
        await notes_settings.load_strict("  ", _Db(row=None))


# ── Task 566 S5: no tenant, no act ──────────────────────────────────────────

@pytest.mark.parametrize("kind", ["task", "email", "document"])
async def test_a_dispatch_with_no_bound_tenant_acts_on_nothing(monkeypatch, kind):
    """The unbound path is gone. The claim comes first, and it needs a tenant."""
    from types import SimpleNamespace

    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    acted: list[str] = []

    def _never(name):
        async def _act(*_a, **_k):
            acted.append(name)
        return _act

    for step in ("_create_task_from_action", "_dispatch_email", "_dispatch_document"):
        monkeypatch.setattr(dispatch, step, _never(step))
    monkeypatch.setattr(dispatch, "_audit", _never_audit)
    action = SimpleNamespace(id="a1", meeting_id="m1", kind=kind, payload={})
    meeting = SimpleNamespace(owner_email="a@example.test", attendees=[])

    token = bind_tenant("00000000-0000-4000-8000-000000000001")
    try:
        clear_tenant()
        ref, error = await dispatch._dispatch(action, meeting, "a@example.test")
    finally:
        release_tenant(token)
    assert ref is None and error.startswith("TenantUnbound")
    assert acted == []


async def _never_audit(*_a, **_k) -> None:
    """The audit row of the refusal is not under test here."""
