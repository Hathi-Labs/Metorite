"""EM-T4a-4 slice 7a (task 599): the two previews of the mail rules hold no
database session while the model answers, and Undo holds none at the mail
provider (``email_app_master_plan.md`` §10.4.6).

A real database (R8): it needs ``TENANT_LADDER_DATABASE_URL``, and a skip is not
a pass. Every name and address is made up.

Mutations (R7). Each one turns the named tests red:

* Put an ask, or the ``signed_in_provider`` block, inside the session above it:
  ``no_session``.
* Drop the second read of ``undo_execution``: ``the_id_and_the_status_of_now``.
* Drop ``folder IS NOT DISTINCT FROM :was``: ``a_move_by_the_member_wins``.
* Store the new id with the status, after the label call: ``a_lost_label_call``.
* Drop a ``once_more``: ``one_busy_moment``.
* Drop the note of ``_before_labels``: ``the_label_learner``.
* Ask the rules that run beside another first: ``a_rule_that_files``.

Run: ``uv run pytest tests/unit/test_email_rule_routes_no_session_r8.py -q``
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("asyncpg")

import httpx
from acb_common import get_settings
from acb_common.db import tenant_session
from acb_llm import key_store
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import HTTPException
from gateway.routes.email.automation import engine, runner
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit import _miq_mail_files as h
from tests.unit.test_email_attachment_no_session_r8 import (  # noqa: F401
    _idle,
    _token,
    box,
    post,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

DOWN = httpx.ConnectError("the provider is down")
NEW_ID = "pm-after-the-move"


class _Store(h.Store):
    def decrypt(self, value: str) -> str:
        return value.removeprefix("sealed:")


class _Box:
    """The mail provider and the model. Each step fails when a session is open."""

    def __init__(self, w: Any) -> None:
        self.w, self.steps = w, []
        self.signs_in: Any = True
        self.errors: dict[str, Exception] = {}
        #: What to do while the provider holds a step.
        self.during: dict[str, Any] = {}

    def _step(self, name: str, what: Any = None) -> None:
        _idle(self.w, name)
        self.steps.append(name if what is None else (name, what))
        if name in self.during:
            self.during.pop(name)()
        if name in self.errors:
            raise self.errors[name]

    async def authenticate(self) -> bool:
        self._step("sign-in")
        if isinstance(self.signs_in, Exception):
            raise self.signs_in
        return self.signs_in

    async def move_to_folder(self, pmid: str, folder: str) -> str:
        assert folder == "inbox"
        self._step("move", pmid)
        return NEW_ID

    async def set_labels(self, pmid: str, *, add: list[str], remove: list[str]) -> None:
        assert (add, remove) == ([], ["Newsletter"])
        self._step("labels", pmid)

    async def close_open_connection(self) -> None:
        return None

    def credentials_dirty(self) -> bool:
        return self.w.mail.credentials_dirty()

    def export_credentials(self) -> dict[str, str]:
        return self.w.mail.export_credentials()


@pytest.fixture
def w(post, monkeypatch):  # noqa: F811 — the fixture of slice 3
    """A mailbox with one inbox mail, and one mail that a rule archived and
    labelled."""
    w = post
    w.sender, w.faults, w.asked = _Box(w), [], []
    #: The names of the rules that the model picks.
    w.fits = {"Orders"}
    real = runner._tenant_session

    @asynccontextmanager
    async def _counted(*a: Any, **kw: Any):
        if w.faults:
            raise w.faults.pop(0)
        async with real(*a, **kw) as db:
            w.mail.open_sessions += 1
            try:
                yield db
            finally:
                w.mail.open_sessions -= 1

    def _pick(rules: list[dict[str, Any]]) -> list[int]:
        _idle(w, "model")
        w.asked.append([r["name"] for r in rules])
        if isinstance(w.fits, Exception):
            raise w.fits
        return [i for i, r in enumerate(rules) if r["name"] in w.fits]

    async def _one(_email: Any, rules: Any, **_kw: Any) -> Any:
        got = _pick(rules)
        return {"index": got[0], "reason": "It fits."} if got else None

    async def _many(_email: Any, rules: Any, **_kw: Any) -> Any:
        return [{"index": i, "reason": "It fits.", "primary": False} for i in _pick(rules)]

    monkeypatch.setattr(runner, "_tenant_session", _counted)
    monkeypatch.setattr(runner, "_instantiate_provider", lambda *_a: w.sender)
    monkeypatch.setattr(key_store, "get_key_store", _Store)
    monkeypatch.setattr(engine, "_llm_pick_rule", _one)
    monkeypatch.setattr(engine, "_llm_pick_rules", _many)
    h.seed(w.p, "UPDATE email_accounts SET credentials_encrypted = :c "
           "WHERE id = CAST(:a AS uuid)", a=w.aid, c=_Store().encrypt("{}"))
    w.rule = _rule(w, "Orders", "LABEL", "Newsletter")
    w.gone = h.mail(w.p, w.org, w.aid, folder="archive")
    h.seed(w.p, "UPDATE email_messages SET categories = '{Newsletter,Tips}' "
           "WHERE id = CAST(:m AS uuid)", m=w.gone)
    w.run = _ran(w, ["ARCHIVE", "LABEL"])
    return w


def _rule(w: Any, name: str, act: str, label: str | None = None) -> str:
    rid = str(h.seed(
        w.p, "INSERT INTO email_rules (account_id, name, instructions, enabled, "
        "organization_id) VALUES (CAST(:a AS uuid), :n, 'An order of a customer', "
        "true, CAST(:o AS uuid)) RETURNING id", a=w.aid, n=name, o=w.org))
    h.seed(w.p, "INSERT INTO email_actions (rule_id, type, label, organization_id) "
           "VALUES (CAST(:r AS uuid), :t, :l, CAST(:o AS uuid))",
           r=rid, t=act, l=label, o=w.org)
    return rid


def _ran(w: Any, acts: list[str]) -> str:
    return str(h.seed(
        w.p, "INSERT INTO email_executed_rules (account_id, rule_id, message_id, "
        "provider_message_id, actions_taken, status, organization_id) VALUES "
        "(CAST(:a AS uuid), CAST(:r AS uuid), CAST(:m AS uuid), 'pm-old', "
        "CAST(:t AS jsonb), 'APPLIED', CAST(:o AS uuid)) RETURNING id",
        a=w.aid, r=w.rule, m=w.gone, t=json.dumps(acts), o=w.org))


def _status(w: Any) -> str:
    return h.rows(w.p, "SELECT status FROM email_executed_rules "
                  "WHERE id = CAST(:e AS uuid)", e=w.run)[0][0]


def _mail(w: Any) -> tuple[str, str, list[str]]:
    [row] = h.rows(w.p, "SELECT folder, provider_message_id, categories "
                   "FROM email_messages WHERE id = CAST(:m AS uuid)", m=w.gone)
    return row[0], row[1], sorted(row[2])


def _set(w: Any, **cols: Any) -> None:
    names = ", ".join(f"{c} = :{c}" for c in cols)
    h.seed(w.p, f"UPDATE email_messages SET {names} WHERE id = CAST(:m AS uuid)",
           m=w.gone, **cols)


async def _one_mail(w: Any, who: Any) -> Any:
    return await runner.test_rules(
        runner.RuleTestRequest(account_id=w.aid, email_id=w.mid), user=who)


async def _pasted(w: Any, who: Any) -> Any:
    return await runner.test_rules(runner.RuleTestRequest(
        account_id=w.aid, subject="An order", from_email="a@shop.example",
        body="Ten chairs."), user=who)


async def _recent(w: Any, who: Any) -> Any:
    return await runner.test_rules_recent(
        runner.RuleTestRecentRequest(account_id=w.aid), user=who)


async def _undo(w: Any, who: Any) -> Any:
    return await runner.undo_execution(w.run, user=who)


PREVIEWS = {"one": _one_mail, "pasted": _pasted, "recent": _recent}
ACTS = {**PREVIEWS, "undo": _undo}
UNDONE = {"status": "UNDONE",
          "reversed": ["restored to inbox", "removed label(s): Newsletter"]}


async def _run(w: Any, name: str, *, who: str | None = None, org: str | None = None) -> Any:
    async with h.as_app(w.p, org or w.org):
        return await ACTS[name](w, h.user(who or w.owner, org or w.org))


def _named(name: str, got: Any) -> Any:
    """The name of the rule that a preview gives, or None."""
    one = got["results"][0] if name == "recent" else got
    assert one["matched"] is bool(one["rule"])
    return one["rule"]["name"] if one["rule"] else None


@pytest.mark.parametrize("name", ACTS)
async def test_r8_no_session_is_open_at_the_provider_or_the_model(w, name) -> None:
    w.mail.dirty = True
    was = _mail(w)[1]
    got = await _run(w, name)
    if name == "undo":
        assert got == UNDONE and _status(w) == "UNDONE"
        assert w.sender.steps == ["sign-in", ("move", was), ("labels", NEW_ID)]
        assert _mail(w) == ("inbox", NEW_ID, ["Tips"])
        assert "rotated" in _token(w)
    else:
        assert _named(name, got) == "Orders" and w.asked == [["Orders"]]
        assert w.sender.steps == [] and _status(w) == "APPLIED"


async def test_r8_the_answers_of_the_previews_keep_their_shape(w) -> None:
    one, recent = await _run(w, "one"), await _run(w, "recent")
    assert (one["matched"], one["reason"]) == (True, "It fits.")
    assert one["rule"] == {"id": w.rule, "name": "Orders"}
    assert [(a["type"], a["label"]) for a in one["actions"]] == [("LABEL", "Newsletter")]
    assert recent == {"results": [{
        "email_id": w.mid, "subject": "Our order", "from": "Acme", "matched": True,
        "rule": {"id": w.rule, "name": "Orders"}, "reason": "It fits.",
        "actions": ["LABEL"]}]}


@pytest.mark.parametrize("name", ACTS)
async def test_r8_the_fence_can_fail(w, name) -> None:
    """The companion: with a session of the caller open, each route stops."""
    async with h.as_app(w.p, w.org), tenant_session() as db:
        await db.execute(text("SELECT 1"))
        with pytest.raises(AssertionError, match="connections are out across the"):
            await ACTS[name](w, h.user(w.owner, w.org))
    assert w.asked == [] and w.sender.steps == []


@pytest.mark.parametrize("name", PREVIEWS)
async def test_r8_a_rule_that_files_wins_over_one_that_runs_beside(w, name) -> None:
    """A rule that only tells is asked second, and a preview names it when no
    other rule fits (task 6997)."""
    _rule(w, "Tell me", "NOTIFY_ME")
    w.fits = {"Orders", "Tell me"}
    assert _named(name, await _run(w, name)) == "Orders"
    assert w.asked == [["Orders"]]
    w.fits, w.asked = {"Tell me"}, []
    assert _named(name, await _run(w, name)) == "Tell me"
    assert w.asked == [["Orders"], ["Tell me"]]
    w.fits = set()
    assert _named(name, await _run(w, name)) is None


@pytest.mark.parametrize("name", PREVIEWS)
async def test_r8_a_model_with_no_answer_is_no_verdict(w, name) -> None:
    w.fits = engine.LLMUnavailable("no answer")
    got = await _run(w, name)
    assert _named(name, got) is None
    assert name == "recent" or "temporarily unavailable" in got["reason"]


@pytest.mark.parametrize("name", ACTS)
async def test_r8_a_foreign_mailbox_is_404_and_asks_nobody(w, name) -> None:
    """Another member of the organization, and the same address in another
    organization."""
    for who, org in ((f"noah{h.SUFFIX}", w.org), (w.owner, w.p.org_b)):
        with pytest.raises(HTTPException) as err:
            await _run(w, name, who=who, org=org)
        assert err.value.status_code == 404
    assert w.sender.steps == [] and w.asked == [] and _status(w) == "APPLIED"


async def test_r8_a_refused_sign_in_undoes_nothing(w) -> None:
    w.sender.signs_in, w.mail.dirty = False, True
    with pytest.raises(HTTPException) as err:
        await _run(w, "undo")
    assert (err.value.status_code, err.value.detail) == (502, "Provider auth failed")
    w.sender.signs_in = ProviderSignInUnchecked("microsoft", "token", "no answer")
    with pytest.raises(ProviderSignInUnchecked):
        await _run(w, "undo")
    assert _status(w) == "APPLIED" and "rotated" in _token(w)


async def test_r8_a_failed_move_keeps_the_run_and_stores_the_token(w) -> None:
    w.sender.errors["move"], w.mail.dirty, was = DOWN, True, _mail(w)
    with pytest.raises(httpx.ConnectError):
        await _run(w, "undo")
    assert _status(w) == "APPLIED" and _mail(w) == was and "rotated" in _token(w)


async def test_r8_undo_takes_the_id_and_the_status_of_now(w) -> None:
    """A sync stored a new id during the sign-in, and then a second undo came
    first."""
    w.sender.during["sign-in"] = lambda: _set(w, provider_message_id="pm-now")
    await _run(w, "undo")
    assert w.sender.steps[1] == ("move", "pm-now")
    w.run = _ran(w, ["ARCHIVE", "LABEL"])
    w.sender.steps.clear()
    w.sender.during["sign-in"] = lambda: h.seed(
        w.p, "UPDATE email_executed_rules SET status = 'UNDONE' "
        "WHERE id = CAST(:e AS uuid)", e=w.run)
    with pytest.raises(HTTPException) as err:
        await _run(w, "undo")
    assert err.value.status_code == 400 and w.sender.steps == ["sign-in"]


async def test_r8_a_move_by_the_member_wins(w) -> None:
    w.sender.during["move"] = lambda: _set(w, folder="trash")
    assert await _run(w, "undo") == UNDONE
    assert _mail(w)[0] == "trash"


@pytest.mark.parametrize("step", ["move", "labels"])
async def test_r8_the_mail_row_is_free_during_a_call(w, step) -> None:
    """Before, the row of the mail stayed locked during the label call."""
    w.sender.during[step] = lambda: h.seed(
        w.p, "SET LOCAL lock_timeout = '2s'; UPDATE email_messages SET is_flagged = "
        "true WHERE id = CAST('" + w.gone + "' AS uuid)")
    assert await _run(w, "undo") == UNDONE


async def test_r8_a_lost_label_call_keeps_the_place_and_the_label(w) -> None:
    """A refused push keeps the label here. The new id of the mail is stored
    already when the label call starts."""
    seen: list[Any] = []
    w.sender.during["labels"] = lambda: seen.append(_mail(w)[:2])
    w.sender.errors["labels"] = DOWN
    got = await _run(w, "undo")
    assert got == {"status": "UNDONE", "reversed": ["restored to inbox"]}
    assert seen == [("inbox", NEW_ID)]
    assert _mail(w) == ("inbox", NEW_ID, ["Newsletter", "Tips"])


@pytest.mark.parametrize("acts", [["LABEL"], ["ARCHIVE", "LABEL"]], ids=["label", "both"])
async def test_r8_the_label_learner_has_its_note_before_the_push(w, acts) -> None:
    """A sync can read the mail right after the push. With no note it takes the
    removal for an act of the member, and the rule then skips the sender."""
    w.patch.setattr(get_settings(), "email_own_label_orgs", w.org)
    w.run, seen = _ran(w, acts), []

    def _notes() -> list[tuple[str, bool]]:
        return [tuple(r) for r in h.rows(
            w.p, "SELECT label, removed FROM email_own_label_changes "
            "WHERE account_id = CAST(:a AS uuid)", a=w.aid)]

    def _a_sync_ends_it() -> None:
        seen.extend(_notes())
        h.seed(w.p, "DELETE FROM email_own_label_changes "
               "WHERE account_id = CAST(:a AS uuid)", a=w.aid)

    w.sender.during["labels"] = _a_sync_ends_it
    await _run(w, "undo")
    assert seen == [("newsletter", True)]
    assert _notes() == [], "a second note would hide an act of the member"
    assert _mail(w)[2] == ["Tips"]


@pytest.mark.parametrize("step", ["move", "labels"])
async def test_r8_one_busy_moment_after_a_call_loses_nothing(w, step) -> None:
    w.sender.during[step] = lambda: w.faults.append(PoolTimeout("QueuePool limit"))
    assert await _run(w, "undo") == UNDONE
    assert w.faults == [] and _status(w) == "UNDONE"
    assert _mail(w) == ("inbox", NEW_ID, ["Tips"]) and len(w.sender.steps) == 3


async def test_r8_a_mail_that_we_no_longer_hold_is_undone_by_its_old_id(w) -> None:
    h.seed(w.p, "DELETE FROM email_messages WHERE id = CAST(:m AS uuid)", m=w.gone)
    assert await _run(w, "undo") == UNDONE
    assert w.sender.steps[1] == ("move", "pm-old") and _status(w) == "UNDONE"
