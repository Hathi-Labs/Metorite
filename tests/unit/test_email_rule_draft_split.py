"""The rules job writes a reply draft with no database session open.

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 4b, the reply draft" (EM-T4a-3,
task 6488, item 1). Before PR 4b, one block held the body fetch, the embedding,
the files, the model and ``create_draft``. It held the try-lock of the paired
mailboxes too. A claim row now takes the place of that lock.

R7 fences:

* ``email-rule-draft-no-session-across-io``. Each of those calls sees zero open
  blocks. A companion plants the call in a block.
* ``email-rule-draft-one-per-pair`` (R8). Two mailboxes of one member make one
  draft for one mail, in each order, and against a caller that keeps one block.

A draft is never made twice, and a draft that got no connection is not lost:
``test_no_refusal_loses_or_repeats_the_draft`` refuses each block in turn.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_rule_draft_split.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable, Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from email_ingestion.providers.base import ProviderFileRefused
from gateway.routes.email import core
from gateway.routes.email.automation import actions as actions_mod
from gateway.routes.email.automation import draft_files as files_mod
from gateway.routes.email.automation import drafting as drafting_mod
from gateway.routes.email.automation import replyzero as replyzero_mod
from gateway.routes.email.automation import rule_run as run_mod
from gateway.routes.email.automation import runner as runner_mod
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from tests.unit.test_email_automation_tenancy import (
    _b1_row,
    _patch_providers,
    decide_env,  # noqa: F401  (a fixture)
)
from tests.unit.test_email_duplicates import (
    _account,
    _ai_draft,
    _as_member,
    _assert_non_priv,
    _draft_run,
    _drafts,
    _exists,
    _imid,
    _mail,
    _purge,
    _while_holding,
)
from tests.unit.test_email_rule_run_split import (
    _DC_ACC,
    _ERRORS,
    _LABEL,
    _assert_no_session_across_an_act,
    _audit,
    _Box,
    _job,
    _marks,
    _raises,
    _rule,
    _seed_rule,
    _Stop,
    world,  # noqa: F401  (a fixture)
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_AI = {"type": "REPLY"}
_TEMPLATE = {"type": "REPLY", "content": "Thanks, we have it."}
_SKIP = "email.draft_skipped_other_mailbox"
_FULL = "The full body of the mail."


# ── hermetic ────────────────────────────────────────────────────────────────


@pytest.fixture()
def ai(world, monkeypatch) -> SimpleNamespace:  # noqa: F811
    """The rules job with one AI reply draft on a paired mail. The row holds a
    snippet only, so the body comes from the mail server. Each leaf that is no
    database read goes through ``act``. ``seen`` is what the drafter got."""
    w = world.w
    w.paired = True
    world.seen, world.body, world.answer = [], _FULL, "Dear Billing,\n\nWe have it."
    world.trace = []

    async def act(name: str) -> None:
        world.acts.append((name, w.state["open"]))
        world.trace.append((name, w.state["opens"]))
        if name in world.on:
            await world.on[name]()

    def leaf(name: str, value: Any = None) -> Callable[..., Awaitable[Any]]:
        async def _leaf(*_a: Any, **_kw: Any) -> Any:
            await act(name)
            return value
        return _leaf

    async def body(_pmid: str) -> Any:
        await act("body")
        return SimpleNamespace(body_text=world.body, body_html=None)

    async def drafter(email: dict, *_a: Any, **_kw: Any) -> str:
        world.seen.append(dict(email))
        await act("model")
        return world.answer

    world.box.get_message_body = body
    world.box.get_draft_recipients = AsyncMock(return_value={})
    target = SimpleNamespace(**{**vars(_b1_row()), "body_text": "",
                                "snippet": "snip", "account_id": _DC_ACC,
                                "body_html": None, "stored_bytes": 0})
    # Each read answers what the DATABASE step before it left.
    monkeypatch.setattr(drafting_mod, "_reply_target", AsyncMock(return_value=target))
    monkeypatch.setattr(core, "_hydrate_row", AsyncMock(return_value=target))
    monkeypatch.setattr(core, "_provider_for_message", AsyncMock(
        return_value=(world.box, "pm-b1", _DC_ACC, None)))
    monkeypatch.setattr(core, "_store_hydrated_body", AsyncMock())
    monkeypatch.setattr(drafting_mod, "resolve_self", AsyncMock(
        return_value=SimpleNamespace(address="box@t4a2.test", label="Box",
                                     self_addresses=frozenset())))
    monkeypatch.setattr(drafting_mod, "resolve_org_domains", AsyncMock(
        return_value=frozenset()))
    for name, value in (("_attachment_summaries", {"m-b1": "a.pdf"}),
                        ("_fetch_thread_context", "THREAD"),
                        ("_fetch_sender_reply_examples", "EXAMPLES"),
                        ("_fetch_reply_memories", "MEMORIES"),
                        ("_read_sent_fewshot", "FEWSHOT")):
        monkeypatch.setattr(drafting_mod, name, AsyncMock(return_value=value))
    monkeypatch.setattr(drafting_mod, "_embed_for_fewshot", leaf("embed", [0.1]))
    monkeypatch.setattr(files_mod, "_list_files", AsyncMock(return_value=[
        SimpleNamespace(id="f-1", filename="a.pdf", mime_type="application/pdf",
                        size_bytes=9000)]))
    monkeypatch.setattr(files_mod, "_read_text", leaf(
        "file", SimpleNamespace(text="Total 42", kind="pdf", truncated=False)))
    monkeypatch.setattr(actions_mod, "_agent_draft_reply", drafter)
    # A tenant is bound in the real job, and the file read needs it.
    monkeypatch.setattr("acb_common.db.current_tenant", lambda: str(uuid.uuid4()))
    trash = world.box.trash_message

    async def _trash(pmid: str) -> str | None:
        if pmid == "pm-old":  # the old draft, and not the mail
            await world.box._call("trash-draft")
            return None
        return await trash(pmid)

    world.box.trash_message = _trash
    world.rules = [_rule(_AI)]
    return world


def _old_draft(w: Any, *, body: str = "Old text.") -> None:
    """An AI draft in the thread. It reads as unchanged with the same text."""
    w.data["old_draft"] = SimpleNamespace(
        id="old-1", provider_message_id="pm-old", internet_message_id=None,
        body_text=body)
    w.data["record"] = ("t-b1", "Old text.")


async def test_no_part_of_the_draft_holds_a_session(ai) -> None:
    """R7 fence ``email-rule-draft-no-session-across-io``."""
    _old_draft(ai.w)
    ai.rules = [_rule({**_AI, "subject": "{{subject}}"}, _LABEL)]
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert not [c for c in caps if c["log_level"] != "info"], caps
    assert [a[0] for a in ai.acts] == [
        "template", "body", "embed", "file", "model", "project"]
    assert ai.box.names() == ["trash-draft", "draft", "labels"]
    _assert_no_session_across_an_act(ai)
    w = ai.w
    assert (len(w.drafts), w.claim, w.old_draft, w.record[0]) == (1, None, None, "t-b1")
    assert _audit(ai) == [("r-1", "APPLIED", ["REPLY", "LABEL"])]


async def test_each_model_leaf_of_the_real_drafter_sees_no_session(
    ai, monkeypatch,
) -> None:
    """The drafter itself is real here. Its memory reads, its consult question
    and its draft call go to the leaves that the fixture watches."""
    real = drafting_mod._agent_draft_reply
    monkeypatch.setattr(actions_mod, "_agent_draft_reply", real)
    import acb_skills.memory_tools as memory_mod

    async def remember(*_a: Any, **_kw: Any) -> str:
        ai.acts.append(("memory", ai.w.state["open"]))
        return ""

    monkeypatch.setattr(memory_mod, "remember", remember)
    monkeypatch.setattr(drafting_mod, "_spawn_background", lambda coro, **_k: coro.close())
    await _job()
    names = [a[0] for a in ai.acts]
    assert names.count("memory") == 2 and "ask" in names, names
    _assert_no_session_across_an_act(ai)
    assert ai.box.names() == ["draft"]


async def test_the_fence_can_fail(ai) -> None:
    """The plant is the shape before PR 4b: the caller gives its block."""
    async with runner_mod._tenant_session() as db:
        await actions_mod._apply_rule_actions(
            db, ai.box, "m-b1", "pm-b1", [_AI], {"from": "x@y.test"},
            account_id=_DC_ACC, user_email="o@t4a2.test")
    assert ("model", 1) in ai.acts and ai.box.calls[-1][2] == 1
    with pytest.raises(AssertionError, match="a session was open during"):
        _assert_no_session_across_an_act(ai)


async def test_the_drafter_gets_the_context_of_the_one_block_form(ai) -> None:
    email = {"from": "billing@vendor-b1.test", "subject": "Invoice 42",
             "body": "Your invoice is attached.", "thread_id": "t-b1"}
    async with runner_mod._tenant_session() as db:
        await actions_mod._apply_rule_actions(
            db, ai.box, "m-b1", "pm-b1", [_AI], email, account_id=_DC_ACC,
            user_email="o@t4a2.test")
    ai.w.data["drafts"].clear()
    await _job()
    one_block, split = ai.seen
    assert set(split) == set(one_block)
    for key in set(one_block) - {"_files"}:
        assert split[key] == one_block[key], key
    assert split["_files"].texts == one_block["_files"].texts == [
        ("a.pdf", "Total 42", False)]
    assert (split["body"], split["sent_examples"], split["thread"]) == (
        _FULL, "FEWSHOT", "THREAD")


@pytest.mark.parametrize("end", ["no-draft", "no-to", "refused", "create"])
async def test_a_run_with_no_draft_drops_its_claim(ai, monkeypatch, end) -> None:
    """The first three keep the old draft too."""
    _old_draft(ai.w)
    claims: list[Any] = []

    async def _note() -> None:
        claims.append(ai.w.claim)

    ai.on["body"] = _note
    if end == "no-draft":
        ai.answer = "NO_DRAFT"
    elif end == "no-to":
        monkeypatch.setattr(runner_mod, "email_dict_from_row", lambda *_a, **_k: {
            "from": "", "subject": "Invoice 42", "body": "x", "thread_id": "t-b1"})
    elif end == "refused":
        ai.on["body"] = _raises(ProviderFileRefused("gone", "The mailbox moved it."))
    else:
        ai.box.on["draft"] = _raises(RuntimeError("the server said no"))
    await _job()
    w = ai.w
    assert (w.claim, w.drafts, w.stamped) == (None, [], True)
    if end != "refused":
        assert claims and claims[0], "no claim was held during the fetch"
    assert (w.old_draft is None) == (end == "create")
    errors = [e["error"] for e in json.loads(w.log[0]["aerr"])]
    assert errors == {"no-draft": [], "no-to": [], "refused": [errors and errors[0]],
                      "create": ["the server said no"]}[end]
    if end == "refused":
        assert "The mailbox moved it." in errors[0] and "model" not in dict(ai.acts)


async def test_a_draft_that_the_member_edits_during_the_model_call_stays(ai) -> None:
    _old_draft(ai.w)

    async def _edit() -> None:
        _old_draft(ai.w, body="The words of the member.")

    ai.on["model"] = _edit
    await _job()
    assert ai.box.names() == [] and ai.w.claim is None
    assert ai.w.old_draft.body_text == "The words of the member."


async def test_a_draft_that_the_member_starts_during_the_model_call_stays(ai) -> None:
    async def _write() -> None:
        _old_draft(ai.w, body="The words of the member.")

    ai.on["model"] = _write
    await _job()
    assert ai.box.names() == [] and ai.w.old_draft is not None


async def test_a_claim_that_another_run_took_saves_no_draft(ai) -> None:
    async def _taken() -> None:
        ai.w.data["claim"] = "the other run"

    ai.on["model"] = _taken
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert [c["reason"] for c in caps if c["event"] == _SKIP] == ["busy"]
    assert ai.box.names() == [] and ai.w.claim == "the other run"


async def test_a_mail_with_no_pair_takes_no_claim(ai) -> None:
    ai.w.paired = False
    seen: list[Any] = []

    async def _look() -> None:
        seen.append(ai.w.claim)

    ai.on["model"] = _look
    ai.box.on["draft"] = _look
    await _job()
    assert seen == [None, None] and len(ai.w.drafts) == 1


def _after(ai: SimpleNamespace, leaf: str) -> Callable[[], bool]:
    return lambda: leaf in ai.box.names()


@pytest.mark.parametrize("error", list(_ERRORS.values()), ids=list(_ERRORS))
async def test_a_draft_block_with_no_connection_keeps_the_claim(ai, error) -> None:
    """The provider holds the draft. The pair cannot see it, so the claim holds
    the pair off. History says what is true: the draft is there."""
    left = [2]

    def _fail(_w: Any, _n: int) -> Exception | None:
        if left[0] and _after(ai, "draft")():
            left[0] -= 1
            return error
        return None

    ai.w.fail = _fail
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert left == [0] and ai.w.claim and ai.w.drafts == []
    assert len([c for c in caps if c["event"] == "email.rule_draft_copy_lost"]) == 1
    assert _audit(ai) == [("r-1", "APPLIED", ["REPLY"])]
    assert json.loads(ai.w.log[0]["aerr"]) == [] and ai.w.stamped


#: The blocks of the job from the mark to the draft block, by their order. The
#: run opens nine: the settings, the claim, the context, the body, the list of
#: the files, the reads after the body, the confirm, the old draft and the
#: draft block.
_BLOCKS = range(1, 10)


def _refuse_block(ai: SimpleNamespace, nth: int, how: str, error: Exception,
                  hit: list[int]) -> None:
    """Refuse the *nth* block after the mark: it never opens, or it closes at
    the end of its body. It is refused at both tries."""
    first: list[int] = []

    def _this(w: Any) -> bool:
        if not first and _marks(ai):
            first.append(w.state["opens"])
        tries = 2 if how == "never opens" else 1
        n = w.state["opens"] - first[0] - nth + 1 if first else -1
        if 0 <= n < tries:
            hit.append(n)
            return True
        return False

    if how == "never opens":
        ai.w.fail = lambda w, _n: error if _this(w) else None
    else:
        ai.w.fail_end = lambda w: error if _this(w) else None


@pytest.mark.parametrize("how", ["never opens", "closes at the end"])
@pytest.mark.parametrize("nth", _BLOCKS)
async def test_no_refusal_loses_or_repeats_the_draft(ai, nth, how) -> None:
    """Each block of the draft in turn gets no connection. After the next cycle
    there is ONE draft at the provider. The claim is gone, or the provider holds
    the draft with no local copy. History never shows the words of the
    database."""
    _old_draft(ai.w)
    ai.rules = [_rule(_AI, _LABEL)]
    hit: list[int] = []
    _refuse_block(ai, nth, how, _ERRORS["pooler"], hit)
    await _job()
    assert hit, "the plant refused no block"
    waits = not ai.w.stamped
    if waits:
        assert ai.box.names().count("draft") == 0
        assert (_marks(ai), ai.w.claim, ai.w.log) == ([], None, [])
    ai.w.fail, ai.w.fail_end = (lambda _w, _n: None), (lambda _w: None)
    await _job()
    assert ai.box.names().count("draft") == 1
    assert ai.w.stamped and (ai.w.claim is None or ai.w.drafts == [])
    assert _audit(ai) == [("r-1", "APPLIED", ["REPLY", "LABEL"])]
    assert "MAXCONN" not in json.dumps(ai.w.log, default=str)


async def test_the_blocks_of_the_draft_are_the_nine_of_the_test_above(ai) -> None:
    """A block that a later change adds must join the test above."""
    _old_draft(ai.w)
    ai.rules = [_rule(_AI)]
    opens: list[int] = []
    ai.box.on["draft"] = AsyncMock(side_effect=lambda: opens.append(
        ai.w.state["opens"]))
    marked: list[int] = []

    def _fail(w: Any, n: int) -> None:
        if not marked and _marks(ai):
            marked.append(n)

    ai.w.fail = _fail
    await _job()
    # The draft block is the one after ``create_draft``.
    assert opens[0] - marked[0] + 2 == len(_BLOCKS)


async def test_a_database_error_before_the_draft_reaches_no_history(ai) -> None:
    """An error that is no missing connection fails the act, in our words."""
    left = [1]

    def _end(_w: Any) -> Exception | None:
        if left[0] and "model" in dict(ai.acts):
            left[0] -= 1
            return ProgrammingError("UPDATE secret_table", {}, Exception("secret"))
        return None

    ai.w.fail_end = _end
    await _job()
    [error] = json.loads(ai.w.log[0]["aerr"])
    assert error == {"type": "REPLY", "error": run_mod.NO_DATABASE}
    assert (ai.w.claim, ai.box.names(), ai.w.stamped) == (None, [], True)


async def test_a_mark_and_a_claim_go_together_or_stay_together(ai) -> None:
    """The known limit: no block can take them back. No later run drafts, and
    the claim ends by itself."""
    left = [4]

    def _fail(_w: Any, _n: int) -> Exception | None:
        if left[0] and "model" in dict(ai.acts):
            left[0] -= 1
            return _ERRORS["pooler"]
        return None

    ai.w.fail = _fail
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert left == [0] and _marks(ai) == ["REPLY"] and ai.w.claim
    assert [c for c in caps if c["event"] == "email.rule_act_lost"]
    await _job()
    assert ai.box.names() == [] and ai.w.stamped


# ── R8 ──────────────────────────────────────────────────────────────────────


@pytest.fixture()
def pair(promoted, app_engine, monkeypatch) -> Iterator[SimpleNamespace]:  # noqa: F811
    """One mail in two paired mailboxes, A and B, of a member of org B. E is a
    separate mailbox. Each one has a mail server of its own, by the name of its
    provider. The drafter is a fake, and ``on_model`` runs inside its call."""
    _assert_non_priv(app_engine)
    p, tag = promoted, uuid.uuid4().hex[:8]
    f = SimpleNamespace(p=p, admin=p.admin_engine, org=p.org_b, tag=tag,
                        member=f"member-{tag}@t8g3.test", on_model=None,
                        box={}, acc={}, mid={}, thread={}, rule={}, asked=[])
    for name, kind, pooled in (("a", "microsoft", True), ("b", "gmail", True),
                               ("e", "imap", False)):
        f.acc[name] = _account(f.admin, org=f.org, owner=f.member,
                               provider=kind, pooled=pooled)
        f.thread[name] = f"split-{name}-{tag}"
        f.mid[name] = _mail(f.admin, org=f.org, account_id=f.acc[name],
                            imid=_imid(f, "split"), thread=f.thread[name])
        f.box[name] = f.box[kind] = _Box(f"pm-{name}")
        f.rule[name] = _seed_rule(p, f.acc[name], name, _AI)
    _patch_providers(monkeypatch, None)
    monkeypatch.setattr(runner_mod, "_instantiate_provider",
                        lambda kind, _creds: f.box[kind])
    monkeypatch.setattr(replyzero_mod, "project_and_reconcile", AsyncMock())

    async def drafter(*_a: Any, **_kw: Any) -> str:
        f.asked.append(1)
        if f.on_model is not None:
            hook, f.on_model = f.on_model, None
            await hook()
        return "Dear Ravi,\n\nWe have it."

    monkeypatch.setattr(actions_mod, "_agent_draft_reply", drafter)
    try:
        yield f
    finally:
        _purge(f.admin, f"%-{tag}@t8g3.test")


async def _run(f: SimpleNamespace, monkeypatch: Any, name: str) -> None:
    """The rules job of one mailbox. The match is the rule of that mailbox."""
    monkeypatch.setattr(runner_mod, "ask_rule_match",
                        AsyncMock(return_value=[f.rule[name]]))
    await runner_mod._run_rules_job(f.acc[name], 50, False, f.member)


def _made(f: SimpleNamespace, *names: str) -> int:
    return sum(f.box[n].names().count("draft") for n in names or ("a", "b"))


def _claims(f: SimpleNamespace, *, org: str | None = None) -> list[Any]:
    """The claims, as the owner, or as the role of the app in *org*."""
    sql = ("SELECT account_id::text AS box, thread_id, organization_id::text AS org "
           "FROM email_ai_drafts WHERE thread_id LIKE 'claim:%' AND account_id = "
           "ANY(CAST(:a AS uuid[]))")
    q = {"a": list(f.acc.values())}
    if org is None:
        with f.admin.connect() as c:
            return list(c.execute(text(sql), q))
    from sqlalchemy import create_engine
    eng = create_engine(f.p.app_url)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
            return list(c.execute(text(sql), q))
    finally:
        eng.dispose()


def _age_claim(f: SimpleNamespace, minutes: int) -> None:
    with f.admin.begin() as c:
        done = c.execute(text(
            "UPDATE email_ai_drafts SET created_at = now() - make_interval(mins => :m) "
            "WHERE thread_id LIKE 'claim:%' AND account_id = ANY(CAST(:a AS uuid[]))"),
            {"m": minutes, "a": list(f.acc.values())})
        assert done.rowcount == 1


def _unstamp(f: SimpleNamespace, name: str) -> None:
    with f.admin.begin() as c:
        c.execute(text("UPDATE email_messages SET rules_processed_at = NULL "
                       "WHERE id = CAST(:m AS uuid)"), {"m": f.mid[name]})


def _reasons(caps: list[dict]) -> list[str]:
    return [c["reason"] for c in caps if c.get("event") == _SKIP]


_ORDERS = pytest.mark.parametrize(("first", "second"), [("a", "b"), ("b", "a")])


@_DB_GATE
class TestTheReplyDraftOnPostgres:
    """As the non-owner role ``acb_app_h3rls`` under FORCE RLS."""

    @_ORDERS
    @pytest.mark.parametrize("where", ["model", "create"])
    async def test_two_paired_mailboxes_make_one_draft(
        self, pair, monkeypatch, first, second, where,
    ) -> None:
        """R7 fence ``email-rule-draft-one-per-pair``. The job of the second
        mailbox runs from start to end inside a call of the first one."""
        f = pair

        async def _other() -> None:
            await _run(f, monkeypatch, second)
            assert _made(f, second) == 0 and len(_claims(f)) == 1

        if where == "model":
            f.on_model = _other
        else:
            f.box[first].on["draft"] = _other
        async with _as_member(f.p, f.org):
            with structlog.testing.capture_logs() as caps:
                await _run(f, monkeypatch, first)
        assert (_made(f, first), _made(f, second), len(f.asked)) == (1, 0, 1)
        assert _reasons(caps) == ["busy"] and _claims(f) == []
        assert _drafts(f.admin, f.acc[first]) == 1
        assert _drafts(f.admin, f.acc[second]) == 0

    async def test_two_jobs_that_start_together_make_one_draft(
        self, pair, monkeypatch,
    ) -> None:
        """Both jobs reach the claim block at one time, eight times over."""
        f = pair
        monkeypatch.setattr(runner_mod, "ask_rule_match", AsyncMock(
            return_value=[f.rule["a"]]))
        async with _as_member(f.p, f.org):
            for n in range(1, 9):
                await asyncio.wait_for(asyncio.gather(*(
                    runner_mod._run_rules_job(f.acc[x], 50, False, f.member)
                    for x in ("a", "b"))), 60)
                assert _made(f) == n and _claims(f) == []
                with f.admin.begin() as c:
                    c.execute(text(
                        "DELETE FROM email_messages WHERE folder = 'drafts' "
                        "AND account_id = ANY(CAST(:a AS uuid[]))"),
                        {"a": list(f.acc.values())})
                _unstamp(f, "a")
                _unstamp(f, "b")

    async def test_the_second_mailbox_sees_the_draft_of_the_first(
        self, pair, monkeypatch,
    ) -> None:
        f = pair
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "a")
            with structlog.testing.capture_logs() as caps:
                await _run(f, monkeypatch, "b")
        assert (_made(f), _reasons(caps), _claims(f)) == (1, ["answered"], [])

    @_ORDERS
    async def test_a_caller_with_one_block_reads_the_claim(
        self, pair, monkeypatch, first, second,
    ) -> None:
        f, inner = pair, {}

        async def _other() -> None:
            inner["done"], inner["prov"] = await _draft_run(
                f, f.acc[second], f.mid[second], f.thread[second])

        f.box[first].on["draft"] = _other
        async with _as_member(f.p, f.org):
            with structlog.testing.capture_logs() as caps:
                await _run(f, monkeypatch, first)
        assert inner["done"] == [] and _made(f, first) == 1
        inner["prov"].create_draft.assert_not_awaited()
        assert _reasons(caps) == ["busy"]

    @_ORDERS
    async def test_the_split_run_meets_the_lock_of_one_block(
        self, pair, monkeypatch, first, second,
    ) -> None:
        f = pair

        async def _other() -> None:
            await _run(f, monkeypatch, second)

        async with _as_member(f.p, f.org):
            with structlog.testing.capture_logs() as caps:
                done, _ = await _while_holding(
                    f, f.acc[first], f.mid[first], f.thread[first], _other)
        assert done == ["DRAFT_EMAIL"] and (_made(f), f.asked) == (0, [])
        assert _reasons(caps) == ["busy"] and _claims(f) == []

    async def test_a_stop_holds_the_pair_off_for_fifteen_minutes(
        self, pair, monkeypatch,
    ) -> None:
        f = pair
        f.box["a"].on["draft"] = _raises(_Stop())
        async with _as_member(f.p, f.org):
            with pytest.raises(_Stop):
                await _run(f, monkeypatch, "a")
            f.box["a"].on.clear()
            assert (_made(f, "a"), len(_claims(f))) == (1, 1)
            _age_claim(f, 14)
            with structlog.testing.capture_logs() as caps:
                await _run(f, monkeypatch, "b")
            assert (_made(f, "b"), _reasons(caps)) == (0, ["busy"])
            # The mark keeps the same mailbox off, with a claim or without one.
            await _run(f, monkeypatch, "a")
            assert _made(f, "a") == 1
            _age_claim(f, 16)
            _unstamp(f, "b")
            await _run(f, monkeypatch, "b")
        assert _made(f, "b") == 1 and _claims(f) == []

    async def test_a_claim_that_ended_is_taken_again_when_it_is_free(
        self, pair, monkeypatch,
    ) -> None:
        f = pair

        async def _slow() -> None:
            _age_claim(f, 20)

        f.on_model = _slow
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "a")
        assert _made(f, "a") == 1 and _claims(f) == []

    async def test_a_claim_that_ended_loses_to_a_run_that_drafts_now(
        self, pair, monkeypatch,
    ) -> None:
        """The model took too long. A caller with one block holds the lock by
        then, so the late run must not trust its old row."""
        f = pair
        holds, go = asyncio.Event(), asyncio.Event()

        async def _hold() -> None:
            holds.set()
            await asyncio.wait_for(go.wait(), 30)

        async def _slow() -> None:
            _age_claim(f, 20)
            f.task = asyncio.create_task(_while_holding(
                f, f.acc["b"], f.mid["b"], f.thread["b"], _hold))
            await asyncio.wait_for(holds.wait(), 30)

        f.on_model = _slow
        async with _as_member(f.p, f.org):
            with structlog.testing.capture_logs() as caps:
                await _run(f, monkeypatch, "a")
            go.set()
            done, _ = await f.task
        assert done == ["DRAFT_EMAIL"] and _made(f, "a") == 0
        assert _reasons(caps) == ["busy"]

    async def test_a_late_run_never_deletes_the_claim_of_another(
        self, pair, monkeypatch,
    ) -> None:
        f = pair

        async def _taken() -> None:
            with f.admin.begin() as c:
                c.execute(text(
                    "UPDATE email_ai_drafts SET draft_text = 'other' "
                    "WHERE thread_id LIKE 'claim:%'"))

        f.on_model = _taken
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "a")
        assert _made(f, "a") == 0 and len(_claims(f)) == 1

    async def test_no_pair_takes_no_claim(self, pair, monkeypatch) -> None:
        """A separate mailbox, and a mail with no Message-ID. The paired mail
        shows that the count can see a claim."""
        f, seen = pair, {}

        def _count(name: str) -> Callable[[], Awaitable[None]]:
            async def _hook() -> None:
                seen[name] = len(_claims(f))
            return _hook

        async with _as_member(f.p, f.org):
            for name in ("e", "a", "b"):
                if name == "b":
                    with f.admin.begin() as c:
                        c.execute(text("UPDATE email_messages SET internet_message_id"
                                       " = '' WHERE id = CAST(:m AS uuid)"),
                                  {"m": f.mid["b"]})
                f.box[name].on["draft"] = _count(name)
                await _run(f, monkeypatch, name)
        assert seen == {"e": 0, "a": 1, "b": 0} and _made(f, "a", "b", "e") == 3

    async def test_the_claim_and_the_draft_land_in_b(self, pair, monkeypatch) -> None:
        """Org A reads neither, and the claim holds no words of the mail. The
        same member has the same mail in a pair of org A, and drafts there."""
        f, seen = pair, {}
        other = [_account(f.admin, org=f.p.org_a, owner=f.member) for _ in range(2)]
        mid = _mail(f.admin, org=f.p.org_a, account_id=other[0],
                    imid=_imid(f, "split"), thread="t-org-a")

        async def _look() -> None:
            [seen["row"]] = _claims(f)
            seen["b"], seen["a"] = (len(_claims(f, org=o))
                                    for o in (f.org, f.p.org_a))
            seen["other"], _ = await _draft_run(
                f, other[0], mid, "t-org-a", org=f.p.org_a)

        f.on_model = _look
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "b")
        row = seen["row"]
        assert (row.org, row.box) == (f.org, min(f.acc["a"], f.acc["b"]))
        assert row.thread_id.startswith("claim:") and "split" not in row.thread_id
        assert (seen["b"], seen["a"], seen["other"]) == (1, 0, ["DRAFT_EMAIL"])
        with f.admin.connect() as c:
            orgs = c.execute(text(
                "SELECT DISTINCT organization_id::text FROM email_messages "
                "WHERE folder = 'drafts' AND account_id = CAST(:a AS uuid)"),
                {"a": f.acc["b"]}).scalars().all()
        assert orgs == [f.org]

    async def test_no_session_is_idle_in_transaction_during_the_model(
        self, pair, monkeypatch,
    ) -> None:
        """The demo of the rung, on the server itself."""
        f, seen = pair, []

        async def _look() -> None:
            with f.admin.connect() as c:
                seen.append(c.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE usename = :u "
                    "AND datname = current_database() "
                    "AND state LIKE 'idle in transaction%'"),
                    {"u": f.p.app_url.username}).scalar_one())

        f.on_model = _look
        f.box["a"].on["draft"] = _look
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "a")
            async with core._tenant_session() as db:
                await db.execute(text("SELECT 1"))
                await _look()
        assert seen == [0, 0, 1], "the last one shows that the read can see it"

    @pytest.mark.parametrize("edited", [False, True])
    async def test_the_old_draft_goes_unless_the_member_changed_it(
        self, pair, monkeypatch, edited,
    ) -> None:
        f, words = pair, f"Old AI draft {pair.tag}."
        old = _mail(f.admin, org=f.org, account_id=f.acc["a"], imid=None,
                    folder="drafts", thread=f.thread["a"], minutes_ago=90, body=words)
        _ai_draft(f.admin, org=f.org, account_id=f.acc["a"],
                  thread=f.thread["a"], body=words)
        trashed: list[str] = []

        async def _trash(pmid: str) -> None:
            trashed.append(pmid)

        f.box["a"].trash_message = _trash

        async def _edit() -> None:
            with f.admin.begin() as c:
                c.execute(text("UPDATE email_messages SET body_text = 'Mine' "
                               "WHERE id = CAST(:m AS uuid)"), {"m": old})

        f.on_model = _edit if edited else None
        async with _as_member(f.p, f.org):
            await _run(f, monkeypatch, "a")
        assert _exists(f.admin, old) == edited
        assert (len(trashed), _made(f, "a")) == ((0, 0) if edited else (1, 1))
        assert _drafts(f.admin, f.acc["a"]) == 1 and _claims(f) == []
