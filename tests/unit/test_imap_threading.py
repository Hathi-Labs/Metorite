"""IMAP threading, the parse and the key rule (task 5648, §25, D-EM-76).

The R8 proof of the insert rule, the late parent and the re-thread job is
``test_imap_threading_r8.py``. This file needs no database.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_common.settings import Settings, get_settings
from email_ingestion import imap_threads as it
from email_ingestion.providers.imap import (
    _fetch_thread_headers,
    _parse_imap_raw_message,
)

ROOT = Path(__file__).resolve().parents[2]
ORG = "11111111-1111-1111-1111-111111111111"


def _mail(mid: str, refs: str = "", irt: str = "") -> str:
    head = f"Message-ID: {mid}\r\nSubject: Re: Q\r\nFrom: a@b.example\r\n"
    if refs:
        head += f"References: {refs}\r\n"
    if irt:
        head += f"In-Reply-To: {irt}\r\n"
    return head + "\r\nhello"


def test_the_parse_keeps_references_then_in_reply_to_in_order() -> None:
    m = _parse_imap_raw_message(
        _mail("<C@x>", "<A@X>\r\n <B@x>", "<B@x>"), "9", [], "")
    assert m.thread_refs == ["<A@X>", "<B@x>"]
    assert m.internet_message_id == "<C@x>"
    assert m.thread_id == "<C@x>"  # the id of before, until persist decides


def test_a_mail_with_no_reference_has_an_empty_list() -> None:
    m = _parse_imap_raw_message(_mail("<A@x>"), "1", [], "")
    assert m.thread_refs == []


def test_reference_ids_drop_repeats_and_cap_the_list() -> None:
    assert it.reference_ids("<a@x> <b@x> <a@x>", "<b@x>") == ["<a@x>", "<b@x>"]
    many = " ".join(f"<m{i}@x>" for i in range(80))
    got = it.reference_ids(many, "")
    assert len(got) == it.MAX_REFS
    assert got[0] == "<m0@x>" and got[-1] == "<m79@x>"


def test_the_key_is_normalised() -> None:
    assert it.thread_key(" <AbC@X.example> ") == "abc@x.example"
    assert it.own_ref("<A@x> (comment)") == "<A@x>"
    assert it.own_ref("bare@x") == "<bare@x>"
    assert it.own_ref("") is None
    assert it.own_key("<C@x>", ["<A@x>", "<B@x>"]) == "a@x"
    assert it.own_key("<C@x>", []) == "c@x"
    assert it.own_key(None, []) is None


def _row(rid: str, own: str, refs: list[str], day: int, thread: str) -> SimpleNamespace:
    return SimpleNamespace(id=rid, internet_message_id=own, thread_refs=refs,
                           received_at=day, thread_id=thread)


def test_a_conversation_with_a_late_parent_plans_one_thread() -> None:
    """An original, a reply, a reply to the reply, and a middle mail whose
    reply named only it. Every row ends in the thread of the root."""
    rows = [
        _row("1", "<A@x>", [], 1, "<A@x>"),
        _row("2", "<B@x>", ["<A@x>"], 2, "<B@x>"),
        _row("3", "<C@x>", ["<A@x>", "<B@x>"], 3, "<C@x>"),
        _row("4", "<D@x>", ["<C@x>"], 4, "<D@x>"),  # a client that cut References
        _row("5", "<Z@x>", [], 5, "<Z@x>"),  # another conversation
    ]
    plan = it.plan_threads(rows)
    keys = {r.id: plan.get(r.id, r.thread_id) for r in rows}
    assert {keys[i] for i in "1234"} == {"a@x"}
    assert keys["5"] == "z@x"
    # A second plan over the moved rows changes nothing.
    moved = [_row(r.id, r.internet_message_id, r.thread_refs, r.received_at,
                  keys[r.id]) for r in rows]
    assert it.plan_threads(moved) == {}


def test_the_key_of_a_group_is_that_of_its_oldest_mail() -> None:
    """The root was never stored: the key is the first reference of the
    oldest mail, as the insert rule gives a new reply."""
    rows = [_row("2", "<B@x>", ["<A@x>"], 2, "<B@x>"),
            _row("3", "<C@x>", ["<A@x>", "<B@x>"], 3, "<C@x>")]
    plan = it.plan_threads(rows)
    assert plan == {"2": "a@x", "3": "a@x"}


class _FakeImap:
    """One FETCH answer, with the UID after the literal for one mail."""

    def __init__(self) -> None:
        self.selected: list[tuple[str, bool]] = []

    def select(self, box: str, readonly: bool = False):
        self.selected.append((box, readonly))
        return "OK", [b"2"]

    def uid(self, cmd: str, uids: str, items: str):
        assert cmd == "FETCH" and "BODY.PEEK[HEADER.FIELDS" in items
        return "OK", [
            (b"1 (UID 7 BODY[HEADER.FIELDS (MESSAGE-ID)] {40}",
             b"Message-ID: <B@x>\r\nReferences: <A@x>\r\n\r\n"),
            b")",
            (b"2 (BODY[HEADER.FIELDS (MESSAGE-ID)] {20}",
             b"Message-ID: <Q@x>\r\n\r\n"),
            b" UID 8)",
            (b"3 (UID 99 BODY[HEADER.FIELDS (MESSAGE-ID)] {20}",
             b"Message-ID: <W@x>\r\n\r\n"),
            b")",
        ]


def test_the_header_read_peeks_and_maps_each_uid() -> None:
    imap = _FakeImap()
    got = _fetch_thread_headers(imap, {"INBOX": {"7": "7", "8": "8"}})
    assert imap.selected == [("INBOX", True)]
    assert got == {"7": ("<B@x>", ["<A@x>"]), "8": ("<Q@x>", [])}


def test_the_flag_default_is_empty_and_off(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings.model_fields["email_imap_threading_orgs"].default == ""
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "")
    assert it.imap_threading_on(ORG) is False
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", ORG.upper())
    assert it.imap_threading_on(ORG) is True
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "*")
    assert it.imap_threading_on(ORG) is True


def test_a_fault_reads_off(monkeypatch: pytest.MonkeyPatch) -> None:
    import acb_common

    def _boom() -> None:
        raise RuntimeError("settings fault")

    monkeypatch.setattr(acb_common, "get_settings", _boom)
    assert it.imap_threading_on(ORG) is False


def test_the_flag_reloads_and_stays_operator_only() -> None:
    from acb_common.env_guard import is_platform_env
    from gateway import flag_reload as fr

    assert fr.reloadable("EMAIL_IMAP_THREADING_ORGS")
    assert is_platform_env("EMAIL_IMAP_THREADING_ORGS")
    doc = (ROOT / "docs" / "flag_reload.md").read_text(encoding="utf-8")
    assert "`EMAIL_IMAP_THREADING_ORGS`" in doc and "imap_threading_on" in doc
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "\nEMAIL_IMAP_THREADING_ORGS=\n" in example


def test_one_reader_of_the_setting() -> None:
    hits = []
    for base in (ROOT / "packages", ROOT / "apps"):
        for p in base.rglob("*.py"):
            if ".venv" in p.parts:
                continue
            if "email_imap_threading_orgs" in p.read_text(encoding="utf-8", errors="replace"):
                hits.append(p.relative_to(ROOT).as_posix())
    assert sorted(hits) == [
        "apps/services/email_ingestion/email_ingestion/imap_threads.py",
        "packages/acb_common/acb_common/flag_registry.py",
    ]


def test_only_imap_sets_thread_refs() -> None:
    """Outlook and Gmail keep their provider thread (rule 4)."""
    providers = ROOT / "apps/services/email_ingestion/email_ingestion/providers"
    for p in providers.glob("*.py"):
        src = p.read_text(encoding="utf-8")
        if p.name in ("imap.py", "base.py"):
            continue
        assert "thread_refs" not in src, p.name


def test_the_script_is_a_dry_run_by_default_and_refuses_outside_the_flag() -> None:
    src = (ROOT / "scripts" / "rethread_imap_mail.py").read_text(encoding="utf-8")
    assert '"--apply", action="store_true"' in src
    assert "imap_threading_on(org)" in src
    assert "ignore" not in src.lower()


# ── Review P1: a reply names the mail it answers, never the thread key ──────


def _provider(answer: dict | Exception):
    from email_ingestion.providers.imap import IMAPProvider

    p = IMAPProvider.__new__(IMAPProvider)

    async def _fetch(pids):
        if isinstance(answer, Exception):
            raise answer
        return answer

    p.fetch_thread_headers = _fetch
    return p


async def test_a_reply_takes_the_headers_of_the_answered_mail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "*")
    p = _provider({"17": ("<CAKx+AbC@mail.example>", ["<Root@x>", "<Mid@x>"])})
    irt, refs = await p._reply_headers("17", "root@x")
    assert irt == "<CAKx+AbC@mail.example>"  # the case of the server
    assert refs == "<Root@x> <Mid@x> <CAKx+AbC@mail.example>"


async def test_a_failed_read_falls_back_to_the_rule_of_task_4965() -> None:
    p = _provider(RuntimeError("server down"))
    assert await p._reply_headers("17", "<A@x>") == ("<A@x>", "<A@x>")
    assert await p._reply_headers("17", None) == (None, None)
    # A draft names its parent by its last reference (drafting.py).
    assert await p._reply_headers("<P@X>", "root@x") == ("<P@X>", "<P@X>")


async def test_the_draft_send_names_the_parent_not_the_key() -> None:
    from gateway.routes.email.automation import drafting

    src = (ROOT / "apps/services/gateway/gateway/routes/email/automation/"
           "drafting.py").read_text(encoding="utf-8")
    assert 'drow.thread_refs[-1] if getattr(drow, "thread_refs", None)' in src
    # Verify D3: the IMAP draft update names the parent of the old draft.
    # EM-T4a-4 slice 4b: both update paths name it through ``_last_ref``.
    assert "return refs[-1] if isinstance(refs, list) and refs else None" in src
    assert "reply_to_message_id=await parent()," in src
    assert drafting._last_ref(["<root@x>", "<P@x>"]) == "<P@x>"
    assert drafting._last_ref(None) is None and drafting._last_ref([]) is None


@pytest.mark.parametrize(("stored", "parent"), [
    (["<root@x>", "<P@x>"], "<P@x>"), ([], None), (None, None), (OSError("gone"), None)])
async def test_the_update_with_a_session_names_the_stored_parent(
    monkeypatch: pytest.MonkeyPatch, stored: object, parent: str | None,
) -> None:
    """``_update_provider_draft`` (the reply drafts) reads the parent of the old
    draft when the provider has no update. A failed read never stops the save.
    Mutation: pass a ``parent`` that answers None."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from gateway.routes.email.automation import drafting

    db = SimpleNamespace(execute=AsyncMock(
        side_effect=stored if isinstance(stored, Exception) else None,
        return_value=SimpleNamespace(scalar_one_or_none=lambda: stored)))
    provider = SimpleNamespace(
        update_draft=AsyncMock(side_effect=NotImplementedError),
        create_draft=AsyncMock(return_value="draft-Drafts"), trash_message=AsyncMock())
    moved = AsyncMock()
    monkeypatch.setattr(drafting, "_move_local_draft", moved)
    got = await drafting._update_provider_draft(
        db, provider, "acc", "local-1", "old-id", to=["ravi@acme.example"], subject="Re: Q",
        body="Hi", thread_id="root@x", cc=[], bcc=[], attachments=None)
    assert got == "draft-Drafts"
    [call] = provider.create_draft.await_args_list
    assert call.kwargs["reply_to_message_id"] == parent
    [read] = db.execute.await_args_list
    assert "thread_refs" in str(read.args[0]) and read.args[1] == {"id": "local-1", "aid": "acc"}
    moved.assert_awaited_once_with(db, "acc", "local-1", "draft-Drafts")


def test_thread_refs_is_not_counted_by_the_storage_meter() -> None:
    from email_ingestion import storage

    assert "thread_refs" in storage.MESSAGE_DERIVED_COLUMNS
    assert "thread_refs" not in storage.MESSAGE_COLUMNS


# ── Review P2s of 2026-12-10 ────────────────────────────────────────────────


async def test_with_the_flag_off_a_reply_reads_no_header_and_keeps_task_4965(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Dark: with the flag off, a thread_id is still the parent's own
    Message-ID. Mutation: drop ``imap_threading_on()`` from
    ``_reply_headers`` -> red (the UID read answers <Other@x>)."""
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "")
    p = _provider({"17": ("<Other@x>", [])})
    assert await p._reply_headers("17", "<A@x>") == ("<A@x>", "<A@x>")


async def test_a_reused_uid_that_answers_another_mail_keeps_task_4965(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review P2 (2026-12-17): after a folder rebuild the UID names another
    mail. Its headers are not of the conversation, so they never go out.
    Mutation: drop the ``known`` check -> red."""
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "*")
    p = _provider({"17": ("<Other@y>", ["<Elsewhere@y>"])})
    assert await p._reply_headers("17", "<A@x>") == ("<A@x>", "<A@x>")
    assert await p._reply_headers("17", None) == (None, None)


def test_the_thread_key_of_a_mail_never_holds_a_nul() -> None:
    """Review P2 (2026-12-17): persist takes ``own`` from the cleaned
    params, never from the raw Message-ID."""
    src = (ROOT / "apps/services/email_ingestion/email_ingestion/persist.py"
           ).read_text(encoding="utf-8")
    assert 'own = imap_threads.own_ref(params["internet_message_id"])' in src
    assert "own = imap_threads.own_ref(imid)" not in src


class _RefusingImap(_FakeImap):
    def __init__(self, said: bytes) -> None:
        super().__init__()
        self.said = said

    def select(self, box: str, readonly: bool = False):
        self.selected.append((box, readonly))
        return "NO", [self.said]


def test_a_short_select_refusal_raises_so_the_rows_stay_unread() -> None:
    """Mutation: let a [UNAVAILABLE] SELECT fall to ``continue`` -> red, and
    ``store_refs`` would write '{}' for each mail of the folder for good."""
    with pytest.raises(RuntimeError, match="SELECT"):
        _fetch_thread_headers(_RefusingImap(b"[UNAVAILABLE] try later"), {"INBOX": {"7": "7"}})


def test_a_folder_that_is_gone_is_skipped() -> None:
    got = _fetch_thread_headers(_RefusingImap(b"[NONEXISTENT] no such folder"), {"Old": {"7": "7"}})
    assert got == {}


async def test_one_mailbox_that_fails_does_not_stop_the_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutation: drop the try around ``run_mailbox`` in ``run_org`` -> red."""
    import contextlib
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "rethread_imap_mail", ROOT / "scripts" / "rethread_imap_mail.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(get_settings(), "email_imap_threading_orgs", "*")

    class _Rows:
        def fetchall(self):
            return [SimpleNamespace(id="a1"), SimpleNamespace(id="a2")]

    class _Db:
        async def execute(self, *_a, **_k):
            return _Rows()

    @contextlib.asynccontextmanager
    async def _session(_org):
        yield _Db()

    import acb_common.db as db_mod
    monkeypatch.setattr(db_mod, "tenant_session", _session)
    seen: list[str] = []

    async def _run_mailbox(org, aid, **_k):
        seen.append(aid)
        if aid == "a1":
            raise mod.MailboxUnreachable("login refused")
        return {"read": 3}

    monkeypatch.setattr(mod, "run_mailbox", _run_mailbox)
    out = await mod.run_org(ORG, apply=True, max_mails=10)
    assert seen == ["a1", "a2"]
    assert "error=MailboxUnreachable skipped=1 cause='login refused'" in out["lines"][0]
    assert "read=3" in out["lines"][1]


def test_a_lasting_refusal_code_skips_the_folder() -> None:
    """[LIMIT] can last. Mutation: add it to ``_TRANSIENT_SELECT`` -> red."""
    assert _fetch_thread_headers(_RefusingImap(b"[LIMIT] too many"), {"Shared": {"7": "7"}}) == {}

