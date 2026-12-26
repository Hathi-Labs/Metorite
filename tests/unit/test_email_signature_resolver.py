"""WS-17 SG-2 — one resolver gives each reader its signature (D-EM-64, D-EM-66).

Spec: ``project-docs/specs/email_app_master_plan.md`` §23.3.3, §23.5 and
§23.7 (rows 2, 3 and 4).

* **Rule 7.** A mailbox with no row resolves to the stored ``custom`` bytes
  unchanged. With ``EMAIL_SIGNATURE_TEMPLATES_ORGS`` off, the resolver runs
  the one query of main and never reads ``email_signature_settings``, so each
  reader sends the bytes of main.
* **The source scan.** No code outside ``signature.py`` selects ``signature``
  from ``email_assistant_settings``. Each reader of §23.3.3 reaches the
  resolver with its kind. Each caller of ``strip_signature_text`` gets its
  signature from the resolver.
* **One signature.** A reply that a draft path wrote and that the send then
  signs carries exactly one signature, for each ``reply_mode``. A change of
  mode between the draft and the send gives one signature too (§23.9).
* **One reader of the flag.** Only ``signature.templates_on`` reads
  ``EMAIL_SIGNATURE_TEMPLATES_ORGS`` (§23.5).

⚠️ Limit of the scan (R7): it reads string literals, and a ``+`` of two
literals. A column name that the code builds at run time passes it.

No database. ``test_email_signature_settings_r8.py`` runs the SQL against a
real Postgres (R8).
"""
from __future__ import annotations

import ast
import itertools
import json
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import draft_body, signature_preview, signature_render
from gateway.routes.email import signature as sig
from gateway.routes.email.automation import assistant as assistant_mod
from gateway.routes.email.automation import drafting
from gateway.routes.email.automation import reply_card as rc
from gateway.routes.email.signature import (
    append_signature_text,
    build_signed_bodies,
    signature_text,
    strip_signature_text,
)
from gateway.routes.email.transport import send as send_mod
from gateway.routes.email.transport.send import SendEmailRequest
from pydantic import ValidationError

from tests.unit._draft_send_lock import draft_lock_answer

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps/services/gateway/gateway"
_EMAIL = _GATEWAY / "routes/email"
_SIGNATURE_PY = _EMAIL / "signature.py"
_ACC = "0b6f8d1e-1c4a-4f7e-9a51-3d2c1b0a9e88"
_ME = UserContext(email="jane@sg2.test", role=UserRole.EMPLOYEE)
_FIELDS = {"name": "Jane Doe", "title": "Head of Sales", "company": "Acme Works",
           "phone": "+91 98450 12345", "accent": "#1a73e8"}
_REPLY = "Hi Kim,\n\nThe quote stands.\n\nOn Mon, 9 Nov 2026, Kim wrote:\n> Is the quote fixed?"

#: Stored values of ``email_assistant_settings.signature``: none, NULL, empty,
#: text, HTML, a line-end space, and text that is not ASCII.
_STORED = [None, "\x00NULL", "", "Jane", "<p>Jane <b>Doe</b></p><p>Acme</p>",
           "-- \nJane Doe\nAcme", "Jāné — Ācme ✓"]


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_signature_templates_orgs", value,
                        raising=False)


class _Result:
    def __init__(self, row: Any) -> None:
        self._row = row

    def fetchone(self) -> Any:
        return self._row

    def fetchall(self) -> list[Any]:
        return [self._row] if self._row is not None else []


class _Db:
    """A session that answers the two signature reads and records each SQL.

    ``stored`` None is no settings row, and ``"\\x00NULL"`` is a row whose
    signature is NULL. ``settings`` is the ``email_signature_settings`` row."""

    def __init__(self, stored: str | None = None, settings: Any = None,
                 draft: Any = None) -> None:
        self.stored = stored
        self.settings = settings
        #: The draft row that ``/drafts/send`` and the seals read (SG-5a).
        self.draft = draft
        self.sql: list[str] = []

    async def execute(self, statement: Any, params: Any = None) -> _Result:
        sql = " ".join(str(statement).split())
        self.sql.append(sql)
        if (lock := draft_lock_answer(statement)) is not None:
            return lock
        if sql.startswith("DELETE"):
            return _Result(None)
        if "FROM email_messages" in sql:
            return _Result(self.draft)
        if "FROM email_signature_settings" in sql:
            return _Result(self.settings)
        if "FROM email_assistant_settings" in sql:
            if self.stored is None:
                return _Result(None)
            value = None if self.stored == "\x00NULL" else self.stored
            return _Result(SimpleNamespace(
                signature=value, about="", personal_instructions="",
                writing_style="", learned_writing_style=""))
        return _Result(None)


def _main_bytes(stored: str | None) -> str:
    """What main read: ``(row.signature if row else "") or ""``."""
    if stored is None:
        return ""
    return ("" if stored == "\x00NULL" else stored) or ""


def _template(reply_mode: str = "full", layout: str = "classic", mode: str = "template",
              fields: Any = None) -> SimpleNamespace:
    return SimpleNamespace(mode=mode, layout=layout, reply_mode=reply_mode,
                           fields=_FIELDS if fields is None else fields)


# ── 1. Rule 7: no row resolves to the stored bytes unchanged ────────────────


@pytest.mark.parametrize("stored", _STORED)
@pytest.mark.parametrize("kind", sig.SIGNATURE_KINDS)
async def test_no_row_resolves_to_the_stored_bytes_unchanged(
    monkeypatch: pytest.MonkeyPatch, stored: str | None, kind: str,
) -> None:
    for value in ("", "*"):
        _flag(monkeypatch, value)
        db = _Db(stored)
        assert await sig.resolve_signature(db, _ACC, kind) == _main_bytes(stored)
        forms = await sig.signature_forms(db, _ACC)
        assert forms.for_body(kind, _REPLY) == _main_bytes(stored)
        assert forms.stored == forms.of(kind) == _main_bytes(stored)
        assert forms.rendered is False


@pytest.mark.parametrize("settings", [None, _template(), _template("none"),
                                      _template(mode="company")])
async def test_with_the_flag_off_the_resolver_runs_the_one_query_of_main(
    monkeypatch: pytest.MonkeyPatch, settings: Any,
) -> None:
    """Even a template row gives the stored bytes while the flag is off, and
    the new table is never read."""
    _flag(monkeypatch, "")
    for kind in sig.SIGNATURE_KINDS:
        db = _Db("<p>Jane</p>", settings)
        assert await sig.resolve_signature(db, _ACC, kind) == "<p>Jane</p>"
        assert db.sql == [sig.STORED_SIGNATURE_SQL], db.sql
        db = _Db("<p>Jane</p>", settings)
        assert (await sig.signature_forms(db, _ACC)).for_body(kind, "") == "<p>Jane</p>"
        assert db.sql == [sig.STORED_SIGNATURE_SQL]


def test_the_stored_read_is_the_sql_of_main() -> None:
    """The send, the forward and the draft paths ran this exact text on main."""
    assert sig.STORED_SIGNATURE_SQL == (
        "SELECT signature FROM email_assistant_settings WHERE account_id = :aid")


async def test_a_flag_for_another_org_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    other = "7d0c9a33-0000-4000-8000-000000000001"
    mine = "7d0c9a33-0000-4000-8000-000000000002"
    _flag(monkeypatch, other)
    assert sig.templates_on(mine) is False
    assert sig.templates_on(other) is True
    assert sig.templates_on(None) is False  # no bound tenant under a list
    _flag(monkeypatch, f" {other.upper()} , {mine} ")
    assert sig.templates_on(mine) is True
    _flag(monkeypatch, "*")
    assert sig.templates_on(mine) is True
    _flag(monkeypatch, "")
    assert sig.templates_on(mine) is False


# ── 2. The modes, with the flag on ──────────────────────────────────────────


async def test_a_template_row_renders_the_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    _flag(monkeypatch, "*")
    db = _Db("<p>Old</p>", _template())
    full = signature_render.render("classic", _FIELDS)[0]
    assert await sig.resolve_signature(db, _ACC, "new") == full
    assert await sig.resolve_signature(db, _ACC, "reply") == full
    forms = await sig.signature_forms(db, _ACC)
    assert forms.stored == "<p>Old</p>"


@pytest.mark.parametrize(("reply_mode", "want"), [
    ("full", "classic"), ("short", "compact"), ("none", None)])
async def test_reply_mode_applies_to_a_reply_and_a_forward(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str, want: str | None,
) -> None:
    _flag(monkeypatch, "*")
    db = _Db("", _template(reply_mode))
    expected = signature_render.render(want, _FIELDS)[0] if want else ""
    for kind in ("reply", "forward"):
        assert await sig.resolve_signature(db, _ACC, kind) == expected
    assert await sig.resolve_signature(db, _ACC, "new") == (
        signature_render.render("classic", _FIELDS)[0])


async def test_reply_mode_none_on_a_custom_row_drops_the_reply_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "*")
    db = _Db("Jane", _template("none", mode="custom", layout=None))
    assert await sig.resolve_signature(db, _ACC, "reply") == ""
    assert await sig.resolve_signature(db, _ACC, "new") == "Jane"
    db = _Db("Jane", _template("short", mode="custom", layout=None))
    assert await sig.resolve_signature(db, _ACC, "reply") == "Jane"  # no fields


@pytest.mark.parametrize("row", [
    _template(mode="company"),          # SG-4 builds the company branch
    _template(layout="fancy"),          # a layout that does not render
    _template(fields="not json"),       # fields that do not parse
    _template(fields={"name": "  "}),   # no field to show
    _template(mode="custom", layout=None),
])
async def test_a_row_that_cannot_render_gives_the_stored_bytes(
    monkeypatch: pytest.MonkeyPatch, row: Any,
) -> None:
    _flag(monkeypatch, "*")
    db = _Db("<p>Jane</p>", row)
    for kind in sig.SIGNATURE_KINDS:
        assert await sig.resolve_signature(db, _ACC, kind) == "<p>Jane</p>"


async def test_an_unknown_kind_is_refused() -> None:
    for kind in ("draft", "", "NEW"):
        with pytest.raises(ValueError):
            await sig.resolve_signature(_Db("x"), _ACC, kind)
        with pytest.raises(ValueError):
            sig.SignatureForms(stored="x", full="x").of(kind)


# ── 3. One signature: a reply, drafted and sent ─────────────────────────────


async def _send(monkeypatch: pytest.MonkeyPatch, db: _Db, body: str,
                reply_to: str | None, kind: str | None = None) -> dict[str, Any]:
    """One ``POST /email/send`` through the real route, with a fake session,
    a fake reply target and a fake provider. Answers the send kwargs."""
    sent: dict[str, Any] = {}

    class _Provider:
        async def send_message(self, **kw: Any) -> str:
            sent.update(kw)
            return "msg-1"

    @asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield db

    @asynccontextmanager
    async def _provider_session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield SimpleNamespace(provider=_Provider())

    async def _target(_db: Any, _aid: str, reply: str | None, _owner: str) -> Any:
        return ("pm-1", "thread-1") if reply else (None, None)

    monkeypatch.setattr(send_mod, "_tenant_session", _session)
    monkeypatch.setattr(send_mod, "provider_session", _provider_session)
    monkeypatch.setattr(send_mod, "_reply_target", _target)
    await send_mod.send_email(SendEmailRequest(
        account_id=_ACC, to=["kim@client.test"], subject="Re: Quote", body_text=body,
        reply_to_message_id=reply_to, kind=kind), BackgroundTasks(), user=_ME)
    return sent


async def _drafted(db: _Db, body: str, kind: str | None = None) -> str:
    """The body that a draft path writes (``upsert_draft``, ``save_draft``)."""
    return drafting._signed_draft(await drafting._account_forms(db, _ACC), body, kind)


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
async def test_a_reply_drafted_and_sent_carries_one_signature(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    _flag(monkeypatch, "*")
    db = _Db("", _template(reply_mode))
    body = await _drafted(db, _REPLY)
    assert body.count("Jane Doe") == 1
    sent = await _send(monkeypatch, db, body, "local-1")
    assert sent["body_text"].count("Jane Doe") == 1, sent["body_text"]
    assert sent["body_html"].count("Jane Doe") == 1, sent["body_html"]
    assert sent["body_html"].count('role="presentation"') == 1
    # The signature sits under the new text and above the quote.
    text = sent["body_text"]
    assert text.index("The quote stands.") < text.index("Jane Doe") < text.index("Kim wrote:")


@pytest.mark.parametrize("stored", ["Jane", "<p>Jane <b>Doe</b></p>", "-- \nJane Doe"])
async def test_a_custom_reply_drafted_and_sent_carries_one_signature(
    monkeypatch: pytest.MonkeyPatch, stored: str,
) -> None:
    _flag(monkeypatch, "")
    db = _Db(stored)
    body = await _drafted(db, _REPLY)
    sent = await _send(monkeypatch, db, body, "local-1")
    sig_text = signature_text(stored)
    assert sent["body_text"].count(sig_text) == 1
    assert (sent["body_text"], sent["body_html"]) == build_signed_bodies(stored, body, None)


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
@pytest.mark.parametrize("reply_to", [None, "local-1"])
async def test_a_mode_change_between_draft_and_send_gives_one_signature(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str, reply_to: str | None,
) -> None:
    """§23.9. A draft written while the mailbox was ``custom`` holds the stored
    signature. The mode then changes to ``template`` before the send. The send
    keeps the signature of the draft, and adds no second one."""
    _flag(monkeypatch, "*")
    db = _Db("<p>Ravi Kumar</p><p>Acme</p>")
    body = await _drafted(db, _REPLY)
    assert body.count("Ravi Kumar") == 1
    db.settings = _template(reply_mode)
    sent = await _send(monkeypatch, db, body, reply_to)
    for part in (sent["body_text"], sent["body_html"]):
        assert part.count("Ravi Kumar") == 1, part
        assert "Jane Doe" not in part, part


@pytest.mark.parametrize("stored", _STORED)
@pytest.mark.parametrize("reply_to", [None, "local-1"])
@pytest.mark.parametrize("signed", [False, True])
async def test_rule_7_the_send_gives_the_bytes_of_main(
    monkeypatch: pytest.MonkeyPatch, stored: str | None, reply_to: str | None, signed: bool,
) -> None:
    """With no row and the flag off, ``POST /email/send`` sends exactly what
    ``build_signed_bodies`` of the stored value gives, as on main."""
    _flag(monkeypatch, "")
    body = append_signature_text(_main_bytes(stored), _REPLY) if signed else _REPLY
    db = _Db(stored)
    sent = await _send(monkeypatch, db, body, reply_to)
    assert (sent["body_text"], sent["body_html"]) == build_signed_bodies(
        _main_bytes(stored), body, None)
    assert db.sql == [sig.STORED_SIGNATURE_SQL]


@pytest.mark.parametrize("stored", _STORED)
async def test_rule_7_each_draft_reader_gets_the_bytes_of_main(
    monkeypatch: pytest.MonkeyPatch, stored: str | None,
) -> None:
    _flag(monkeypatch, "")

    async def _no_profile(*_a: Any, **_k: Any) -> str:
        return ""

    from gateway.routes.email.automation import voice_profile

    monkeypatch.setattr(voice_profile, "load_voice_profile_block", _no_profile)
    forms = await drafting._account_forms(_Db(stored), _ACC)
    _, got = await assistant_mod._load_assistant_about(_Db(stored), _ACC)
    assert got == forms
    for kind in (None, *sig.SIGNATURE_KINDS):
        assert drafting.draft_form(forms, _REPLY, kind) == _main_bytes(stored)
    for kind in sig.SIGNATURE_KINDS:
        assert forms.of(kind) == _main_bytes(stored)


async def test_the_reply_card_reads_the_reply_form(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reply card asks for ``reply``. Rule 7: with the flag off it holds
    the stored bytes. With reply_mode none it holds none, and says nothing."""
    row = SimpleNamespace(
        id="m-1", account_id=_ACC, provider_message_id="p1", thread_id="t1",
        subject="Quote", from_address={"email": "kim@client.test"}, to_addresses=[],
        cc_addresses=[], received_at=None, snippet="", body_text="", folder="inbox",
        provider="gmail", internet_message_id=None)
    me = SimpleNamespace(address="jane@sg2.test", label="Work",
                         self_addresses=frozenset({"jane@sg2.test"}))
    holder: dict[str, _Db] = {}

    @asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield holder["db"]

    async def _row(*_a: Any) -> Any:
        return row

    async def _self(*_a: Any) -> Any:
        return me

    async def _reply_to(*_a: Any) -> list[str]:
        return []

    monkeypatch.setattr(rc, "_tenant_session", _session)
    monkeypatch.setattr(rc, "_reply_row", _row)
    monkeypatch.setattr(rc, "resolve_self", _self)
    monkeypatch.setattr(rc, "_read_reply_to", _reply_to)
    _flag(monkeypatch, "")
    holder["db"] = _Db("<p>Jane</p>", _template("none"))
    mail = await rc._load_mail("m-1", "jane@sg2.test")
    assert mail.signature == "<p>Jane</p>"
    assert any("signature" in n for n in mail.notices())
    _flag(monkeypatch, "*")
    holder["db"] = _Db("<p>Jane</p>", _template("none"))
    mail = await rc._load_mail("m-1", "jane@sg2.test")
    assert mail.signature == ""
    assert not any("signature" in n for n in mail.notices())


# ── 4. The source scan ──────────────────────────────────────────────────────


def _literals(tree: ast.AST) -> list[tuple[int, str]]:
    """Each string literal, and each ``+`` of string literals, with its line."""
    out: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append((node.lineno, node.value))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            parts: list[str] = []
            stack: list[ast.AST] = [node]
            while stack:
                cur = stack.pop()
                if isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Add):
                    stack += [cur.right, cur.left]
                elif isinstance(cur, ast.Constant) and isinstance(cur.value, str):
                    parts.append(cur.value)
                else:
                    parts = []
                    break
            if parts:
                out.append((node.lineno, "".join(parts)))
    return out


_SELECT = re.compile(r"\bSELECT\b", re.IGNORECASE)
_TABLE = re.compile(r"\bemail_assistant_settings\b", re.IGNORECASE)
#: ``signature`` as a column: bare or with an alias, never ``signature_text``.
_COLUMN = re.compile(r"(?<![\w])(?:\w+\.)?signature\b(?!_)", re.IGNORECASE)
_STAR = re.compile(r"\bSELECT\s+(?:\w+\.)?\*", re.IGNORECASE)


def selects_the_signature(sql: str) -> bool:
    """True when ``sql`` selects ``signature`` from ``email_assistant_settings``,
    as a column or through ``*``."""
    flat = " ".join(sql.split())
    if not (_TABLE.search(flat) and _SELECT.search(flat)):
        return False
    return bool(_COLUMN.search(flat) or _STAR.search(flat))


def raw_signature_reads(source: str) -> list[int]:
    return sorted({line for line, s in _literals(ast.parse(source)) if selects_the_signature(s)})


def _product_files() -> list[Path]:
    roots = (_ROOT / "apps", _ROOT / "packages", _ROOT / "scripts")
    return sorted(p for root in roots for p in root.rglob("*.py")
                  if "node_modules" not in p.parts and ".venv" not in p.parts)


def test_no_code_outside_signature_py_selects_the_signature() -> None:
    found = {}
    for path in _product_files():
        if path == _SIGNATURE_PY:
            continue
        lines = raw_signature_reads(path.read_text(encoding="utf-8-sig"))
        if lines:
            found[path.relative_to(_ROOT).as_posix()] = lines
    assert not found, (
        "A reader selects email_assistant_settings.signature outside "
        f"routes/email/signature.py: {found}. Call resolve_signature (D-EM-66).")


def test_signature_py_holds_the_one_read() -> None:
    assert raw_signature_reads(_SIGNATURE_PY.read_text(encoding="utf-8")) != []


@pytest.mark.parametrize("source", [
    'X = "SELECT signature FROM email_assistant_settings WHERE account_id = :aid"\n',
    'X = ("SELECT about, signature, auto_run "\n     "FROM email_assistant_settings")\n',
    'X = "(SELECT s.signature FROM email_assistant_settings s WHERE s.account_id = 1)"\n',
    'X = "SELECT * FROM email_assistant_settings"\n',
    'X = "SELECT signature " + "FROM email_assistant_settings"\n',
    'X = """SELECT eas.signature\n  FROM email_accounts ea\n'
    '  JOIN email_assistant_settings eas ON eas.account_id = ea.id"""\n',
])
def test_the_scan_sees_a_raw_read(source: str) -> None:
    assert raw_signature_reads(source) == [1]


@pytest.mark.parametrize("source", [
    'X = "SELECT about, auto_run FROM email_assistant_settings"\n',
    'X = "INSERT INTO email_assistant_settings (account_id, signature) VALUES (1, 2)"\n',
    'X = "SELECT signature_text FROM email_assistant_settings"\n',
    'X = "SELECT signature FROM email_signature_settings"\n',
])
def test_the_scan_passes_a_read_of_another_column(source: str) -> None:
    assert raw_signature_reads(source) == []


#: Each reader of §23.3.3: its file, its function, the resolver call it makes,
#: and the kinds it passes. SG-5a: a send takes ``signature_forms`` and
#: ``for_body``. SG-5b: a draft send takes ``draft_form`` with the kind of the
#: row, and each seal takes ``held_form``.
READERS: dict[tuple[str, str], tuple[str, frozenset[str]]] = {
    ("routes/email/transport/send.py", "send_email"):
        ("signature_forms", frozenset({"reply", "new"})),
    ("routes/email/transport/forward.py", "forward_email"):
        ("signature_forms", frozenset({"forward"})),
    ("routes/notes/dispatch.py", "_dispatch_email"):
        ("resolve_signature", frozenset({"new"})),
    ("routes/email/automation/drafting.py", "_account_forms"):
        ("signature_forms", frozenset()),
    ("routes/email/automation/drafting.py", "draft_form"):
        ("for_body", frozenset({"new"})),
    ("routes/email/automation/drafting.py", "send_draft_endpoint"):
        ("draft_form", frozenset()),
    ("routes/email/automation/drafting.py", "held_form"):
        ("for_body", frozenset({"new"})),
    ("routes/email/automation/drafting.py", "draft_seal"):
        ("held_form", frozenset()),
    ("routes/email/automation/drafting.py", "draft_reply_smart"):
        ("_signed_draft", frozenset({"reply"})),
    ("routes/email/automation/drafting.py", "save_draft"):
        ("_signed_draft", frozenset({"reply"})),
    ("routes/email/automation/actions.py", "_reply_draft"):
        ("_signed_draft", frozenset({"reply"})),
    ("routes/email/automation/actions.py", "_apply_rule_actions"):
        ("_signed_draft", frozenset({"forward"})),
    ("routes/email/automation/followups.py", "_read_scan"):
        ("_load_assistant_about", frozenset({"new"})),
    ("routes/email/automation/assistant.py", "_load_assistant_about"):
        ("signature_forms", frozenset()),
    ("routes/email/automation/assistant.py", "get_assistant_settings"):
        ("signature_forms", frozenset({"new", "reply", "forward"})),
    ("routes/email/automation/assistant.py", "put_assistant_settings"):
        ("signature_forms", frozenset({"new", "reply", "forward"})),
    ("routes/email/automation/reply_card.py", "_load_mail"):
        ("resolve_signature", frozenset({"reply"})),
    ("routes/email/automation/held_card.py", "seal_of"):
        ("held_form", frozenset()),
}


def _functions(path: Path) -> dict[str, ast.AST]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    return {n.name: n for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def _calls(fn: ast.AST) -> list[ast.Call]:
    return [n for n in ast.walk(fn) if isinstance(n, ast.Call)]


def _name(call: ast.Call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _kinds(fn: ast.AST, resolver: str) -> set[str]:
    """The kinds that ``fn`` passes to the resolver, to ``.of(...)`` or to
    ``.for_body(...)``."""
    out: set[str] = set()
    for call in _calls(fn):
        if _name(call) in (resolver, "of", "for_body"):
            for arg in call.args:
                out |= {n.value for n in ast.walk(arg) if isinstance(n, ast.Constant)
                        and n.value in sig.SIGNATURE_KINDS}
    return out


@pytest.mark.parametrize("reader", list(READERS), ids=lambda r: f"{r[0]}::{r[1]}")
def test_each_reader_reaches_the_resolver_with_its_kind(reader: tuple[str, str]) -> None:
    rel, name = reader
    resolver, kinds = READERS[reader]
    fn = _functions(_GATEWAY / rel)[name]
    assert resolver in {_name(c) for c in _calls(fn)}, (rel, name, resolver)
    assert _kinds(fn, resolver) == kinds, (rel, name)


def test_the_two_wrappers_call_the_resolver() -> None:
    """``_account_forms`` and ``_load_assistant_about`` feed each draft
    path, the follow-ups, the rule actions and the compose step."""
    drafting_fns = _functions(_EMAIL / "automation/drafting.py")
    assistant_fns = _functions(_EMAIL / "automation/assistant.py")
    assert "signature_forms" in {_name(c) for c in _calls(drafting_fns["_account_forms"])}
    assert "signature_forms" in {
        _name(c) for c in _calls(assistant_fns["_load_assistant_about"])}


#: Each function that calls ``strip_signature_text``, and how its signature
#: reaches it: a call of a resolver-backed function, or a parameter whose
#: callers are such functions. A new caller fails until it is added here.
STRIP_CALLERS: dict[str, str] = {
    "_learn_from_sent": "calls _account_forms",
    "_compose_assist_run": "step.signature, from _ComposeStep.block_1",
    "_compose_draft": "a parameter of _compose_assist_run",
    "_fold_draft": "a parameter of _fold_own and draft_text_seal",
}
#: The names that give a resolved signature.
_SOURCES = frozenset({"resolve_signature", "signature_forms"})


def _scan_defs() -> list[tuple[str, ast.AST]]:
    out: list[tuple[str, ast.AST]] = []
    for path in [*sorted(_EMAIL.rglob("*.py")), *sorted((_GATEWAY / "routes/notes").rglob("*.py"))]:
        if path == _SIGNATURE_PY:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        out += [(n.name, n) for n in tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return out


def _sourced_names(defs: list[tuple[str, ast.AST]]) -> set[str]:
    """Each top-level def that calls a source, to a fixed point."""
    names = set(_SOURCES)
    while True:
        more = {name for name, node in defs
                if name not in names and {_name(c) for c in _calls(node)} & names}
        if not more:
            return names
        names |= more


def _is_sourced(name: str, defs: list[tuple[str, ast.AST]], sourced: set[str],
                seen: frozenset[str] = frozenset()) -> bool:
    if name in sourced:
        return True
    callers = [n for n, node in defs if n != name and name in {_name(c) for c in _calls(node)}]
    if not callers or name in seen:
        return False
    return all(_is_sourced(c, defs, sourced, seen | {name}) for c in callers)


def test_each_strip_caller_takes_the_resolved_signature() -> None:
    defs = _scan_defs()
    callers = {name for name, node in defs
               if "strip_signature_text" in {_name(c) for c in _calls(node)}}
    assert callers == set(STRIP_CALLERS), (
        "The callers of strip_signature_text changed. The draft write and the "
        "send must strip the form that the resolver gives (§23.3.3). Add the "
        f"new caller to STRIP_CALLERS with its source: {sorted(callers)}")
    sourced = _sourced_names(defs)
    assert "_ComposeStep" in sourced and "_account_forms" in sourced
    for name in STRIP_CALLERS:
        assert _is_sourced(name, defs, sourced), name


def test_the_strip_scan_can_go_red() -> None:
    defs = [(n.name, n) for n in ast.parse(
        "def reader(db):\n    return strip_signature_text(raw(db), 'x')\n"
        "def raw(db):\n    return db.execute('x')\n").body]
    assert _is_sourced("reader", defs, _sourced_names(defs)) is False


_FLAG = "email_signature_templates_orgs"
#: The settings field declares the flag, and the env guard names it. Neither reads it.
_FLAG_DECLARED = (
    _ROOT / "packages/acb_common/acb_common/settings.py",
    _ROOT / "packages/acb_common/acb_common/flag_registry.py",
    _ROOT / "packages/acb_common/acb_common/env_guard.py",
)


def flag_reads(source: str, flag: str = _FLAG) -> list[int]:
    """The lines that name the flag in code: a string, an attribute or a name.
    A docstring only describes the flag, so it is not a read."""
    tree = ast.parse(source)
    docs: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)):
            docs.add(id(body[0].value))
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) not in docs and flag in node.value.lower():
                lines.add(node.lineno)
        elif ((isinstance(node, ast.Attribute) and node.attr.lower() == flag)
              or (isinstance(node, ast.Name) and node.id.lower() == flag)):
            lines.add(node.lineno)
    return sorted(lines)


@pytest.mark.parametrize(("flag", "reader"), [
    (_FLAG, "templates_on"),
    ("email_signature_earlier_custom_orgs", "earlier_custom_on"),
])
def test_templates_on_is_the_one_reader_of_the_flag(flag: str, reader: str) -> None:
    """§23.5 (R7). A second reader could disagree with ``templates_on`` on the
    parse, the ``*`` or the bound tenant, and switch one reader on alone."""
    found = {}
    for path in _product_files():
        if path == _SIGNATURE_PY or path in _FLAG_DECLARED:
            continue
        lines = flag_reads(path.read_text(encoding="utf-8-sig"), flag)
        if lines:
            found[path.relative_to(_ROOT).as_posix()] = lines
    assert not found, (
        f"Code outside signature.{reader} reads {flag.upper()}: {found}. "
        f"Call {reader}().")
    source = _SIGNATURE_PY.read_text(encoding="utf-8")
    fn = next(n for n in ast.walk(ast.parse(source))
              if isinstance(n, ast.FunctionDef) and n.name == reader)
    reads = flag_reads(source, flag)
    assert reads, f"{reader} no longer reads the flag"
    assert all(fn.lineno <= line <= (fn.end_lineno or fn.lineno) for line in reads), reads


@pytest.mark.parametrize(("source", "want"), [
    ("X = get_settings().email_signature_templates_orgs\n", [1]),
    ("import os\nX = os.environ['EMAIL_SIGNATURE_TEMPLATES_ORGS']\n", [2]),
    ("X = getattr(s, 'email_signature_templates_orgs', '')\n", [1]),
    ('"""EMAIL_SIGNATURE_TEMPLATES_ORGS gates the layouts."""\n', []),
    ('def f():\n    """Reads EMAIL_SIGNATURE_TEMPLATES_ORGS."""\n    return 1\n', []),
])
def test_the_flag_scan_can_go_red(source: str, want: list[int]) -> None:
    assert flag_reads(source) == want


# ── 5. The preview route ────────────────────────────────────────────────────


async def test_the_preview_is_dark_while_the_flag_is_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "")
    req = signature_preview.SignaturePreviewRequest(layout="classic", fields=_FIELDS)
    with pytest.raises(HTTPException) as caught:
        await signature_preview.preview_signature(req, user=_ME)
    assert caught.value.status_code == 404


async def test_the_preview_renders_with_the_renderer_of_the_send(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _flag(monkeypatch, "*")
    for layout in signature_render.LAYOUTS:
        req = signature_preview.SignaturePreviewRequest(layout=layout, fields=_FIELDS)
        out = await signature_preview.preview_signature(req, user=_ME)
        html, text = signature_render.render(layout, _FIELDS)
        assert out == {"layout": layout, "html": html, "text": text}


def test_the_preview_refuses_a_bad_body() -> None:
    with pytest.raises(ValidationError):
        signature_preview.SignaturePreviewRequest(layout="fancy", fields={})
    with pytest.raises(ValidationError):
        signature_preview.SignaturePreviewRequest(layout="classic", fields={}, account_id="x")
    with pytest.raises(ValidationError):
        signature_preview.SignaturePreviewRequest(
            layout="classic", fields={"legal": "x" * (signature_preview.MAX_FIELDS_BYTES + 1)})


def test_the_preview_is_a_gated_member_route_that_writes_nothing() -> None:
    from gateway.main import PUBLIC_ROUTES
    from gateway.routes.email.core import router

    [route] = [r for r in router.routes
               if getattr(r, "path", "") == "/email/signature/preview"]
    assert route.methods == {"POST"}
    assert "/email/signature/preview" not in PUBLIC_ROUTES
    source = Path(signature_preview.__file__).read_text(encoding="utf-8")
    for word in ("execute(", "_tenant_session", "get_db", "INSERT", "UPDATE"):
        assert word not in source, word


# ── 6. SG-5a: the quote rule and one form for each send (§23.3.6) ───────────
#
# Each test of this section drives a real route. The two defects of the SG-5
# audit went red on main (decisions 2 and 3, done-when a and b):
#
# * A reply whose quote holds an earlier compact reply got the table INSIDE
#   the quote, because ``for_body`` found the compact form there.
# * A body that holds the compact form, sent by ``/email/drafts/send`` as
#   ``new``, carried the name two times.

_DRAFT = "0d0d0d0d-0000-4000-8000-0000000005a0"
_FULL_TEXT = signature_render.render("classic", _FIELDS)[1]
_SHORT_TEXT = signature_render.render(signature_render.SHORT_LAYOUT, _FIELDS)[1]
_LAYOUT_TABLE = 'role="presentation"'
_NEW_TEXT = "Hi Kim,\n\nThe quote stands."
_MARKER = "On Mon, 9 Nov 2026, Kim wrote:"
#: The quote of a thread whose earlier reply carried the compact form. The
#: compact form is one line, so it still matches behind the ``> `` mark.
_QUOTE_WITH_COMPACT = f"{_MARKER}\n> Is the quote fixed?\n>\n> {_SHORT_TEXT}"
#: An Outlook quote with no ``>`` mark. The full form matches inside it.
_OUTLOOK_QUOTE = ("From: Kim <kim@client.test>\nSent: Monday, 9 November 2026\n"
                  f"To: Jane\nSubject: Quote\n\nIs the quote fixed?\n\n{_FULL_TEXT}")


def _draft_row(body: str, kind: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        provider_message_id="pm-d", subject="Re: Quote",
        to_addresses=[{"email": "kim@client.test"}], cc_addresses=[], bcc_addresses=[],
        body_text=body, thread_id=None, draft_kind=kind)


async def _send_draft(monkeypatch: pytest.MonkeyPatch, db: _Db, body: str,
                      expect: Any = None, kind: str | None = None) -> dict[str, Any]:
    """One ``POST /email/drafts/send`` through the real route, with a fake
    session and a fake provider. Answers the kwargs of the signing update.
    ``kind`` is the ``draft_kind`` of the row."""
    sent: dict[str, Any] = {}

    class _Provider:
        async def update_draft(self, pmid: str, **kw: Any) -> str:
            sent.update(kw)
            return pmid

        async def send_draft(self, pmid: str) -> None:
            sent["sent"] = pmid

        async def get_message_body(self, _pmid: str) -> Any:
            return SimpleNamespace(body_text=body, body_html="")

        async def get_draft_recipients(self, _pmid: str) -> dict[str, list[str]]:
            return {"to": ["kim@client.test"], "cc": [], "bcc": []}

    @asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield db

    @asynccontextmanager
    async def _provider_session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield SimpleNamespace(provider=_Provider())

    async def _owner(*_a: Any, **_k: Any) -> None:
        return None

    db.draft = _draft_row(body, kind)
    monkeypatch.setattr(drafting, "_tenant_session", _session)
    monkeypatch.setattr(drafting, "provider_session", _provider_session)
    monkeypatch.setattr(drafting, "_assert_account_owner", _owner)
    await drafting.send_draft_endpoint(drafting.DraftSendRequest(
        account_id=_ACC, draft_id=_DRAFT, expect=expect), BackgroundTasks(), user=_ME)
    return sent


def _one_table_above(html: str, marker: str) -> None:
    assert html.count(_LAYOUT_TABLE) == 1, html
    assert html.index(_LAYOUT_TABLE) < html.index(marker), html


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_a_compact_reply_in_the_quote_keeps_the_table_above_the_quote(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """Defect 1 of the audit (done-when a). A draft path wrote the full form
    above the quote, and the quote holds an earlier compact reply."""
    _flag(monkeypatch, "*")
    body = f"{_NEW_TEXT}\n\n{_FULL_TEXT}\n\n{_QUOTE_WITH_COMPACT}"
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1")
    _one_table_above(sent["body_html"], "Kim wrote:")
    text = sent["body_text"]
    # One form above the quote, and the quote stays as it was.
    assert text.split(_MARKER)[0].count("Jane Doe") == 1, text
    assert text.endswith(_QUOTE_WITH_COMPACT), text


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_a_compact_draft_above_a_compact_quote_is_kept_once(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """Done-when a for ``/drafts/send``: the new text holds the compact form,
    and so does the quote."""
    _flag(monkeypatch, "*")
    body = f"{_NEW_TEXT}\n\n{_SHORT_TEXT}\n\n{_QUOTE_WITH_COMPACT}"
    sent = await _send_draft(monkeypatch, _Db("", _template(reply_mode)), body)
    _one_table_above(sent["body_html"], "Kim wrote:")
    assert sent["body_text"].split(_MARKER)[0].count("Jane Doe") == 1, sent["body_text"]
    assert sent["sent"] == "pm-d"


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
async def test_sg5a_a_compact_body_sent_as_new_carries_the_name_once(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """Defect 2 of the audit. A body that holds the compact form goes out as
    ``new`` through ``/email/drafts/send`` and through ``/email/send``."""
    _flag(monkeypatch, "*")
    body = f"Hi Kim,\n\nThe plan is attached.\n\n{_SHORT_TEXT}"
    drafted = await _send_draft(monkeypatch, _Db("", _template(reply_mode)), body)
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, None)
    for out in (drafted, sent):
        assert out["body_text"].count("Jane Doe") == 1, out["body_text"]
        assert out["body_html"].count("Jane Doe") == 1, out["body_html"]
        assert out["body_html"].count(_LAYOUT_TABLE) == 1


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_a_form_only_in_the_quote_gets_the_signature_above_it(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """Done-when b. The quote holds a form and the new text holds none, so
    the send adds ``of(kind)`` above the quote."""
    _flag(monkeypatch, "*")
    forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)
    body = f"{_NEW_TEXT}\n\n{_QUOTE_WITH_COMPACT}"
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1")
    _one_table_above(sent["body_html"], "Kim wrote:")
    above = sent["body_text"].split(_MARKER)[0]
    assert signature_text(forms.of("reply")) in above, sent["body_text"]
    # /drafts/send asks for ``new``. The Outlook quote holds the full form.
    body = f"{_NEW_TEXT}\n\n{_OUTLOOK_QUOTE}"
    sent = await _send_draft(monkeypatch, _Db("", _template(reply_mode)), body)
    _one_table_above(sent["body_html"], "From: Kim")
    assert _FULL_TEXT in sent["body_text"].split("From: Kim")[0], sent["body_text"]


# ── 7. SG-5a rule 7: the bytes of main are pinned (done-when c and e) ───────
#
# The flag is off, or it is on with no row or a ``custom`` row. Each send, the
# draft backstop and the seal give the bytes that main gave. Each golden below
# was taken from main at ``f7550b128``, before the SG-5a change. A compare with
# ``build_signed_bodies`` would move with the code, so the goldens are literal.

#: A stored signature of one line. It still matches behind the ``> `` mark,
#: so main finds it in the quote and adds no second one.
_STORED_LINE = "Ravi Kumar | Acme Ltd"
_QUOTE_WITH_STORED = f"{_MARKER}\n> Is the quote fixed?\n>\n> {_STORED_LINE}"
#: Done-when c: a stored signature with a line of five underscores, as its
#: first line and as a middle line. ``split_quoted_text`` reads that line as
#: the start of a quote.
_UNDERSCORE_FIRST = "_____\nRavi Kumar\nAcme Ltd"
_UNDERSCORE_MIDDLE = "Ravi Kumar\n_____\nAcme Ltd"

#: ``(flag, row)`` of each rule 7 case.
_RULE_7_CASES: dict[str, tuple[str, Any]] = {
    "flag-off-template-row": ("", _template("short")),
    "flag-on-no-row": ("*", None),
    "flag-on-custom-row": ("*", _template("short", mode="custom", layout=None)),
}


async def _backstop(monkeypatch: pytest.MonkeyPatch, db: _Db, body: str) -> str:
    """The text that ``PUT /email/drafts`` gives the provider for a new draft:
    the body after the signature backstop."""
    made: dict[str, Any] = {}

    class _Provider:
        async def create_draft(self, **kw: Any) -> str:
            made.update(kw)
            return "pm-new"

    @asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield db

    @asynccontextmanager
    async def _provider_session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield SimpleNamespace(provider=_Provider(), owner_email=_ME.email)

    async def _nothing(*_a: Any, **_k: Any) -> Any:
        return None

    async def _local(*_a: Any, **_k: Any) -> str:
        return "d-1"

    async def _saved(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {}

    monkeypatch.setattr(drafting, "_tenant_session", _session)
    monkeypatch.setattr(drafting, "provider_session", _provider_session)
    monkeypatch.setattr(drafting, "_assert_account_owner", _nothing)
    monkeypatch.setattr(drafting, "_upsert_local_draft", _local)
    monkeypatch.setattr(drafting, "_fetch_message_dict", _saved)
    monkeypatch.setattr(drafting, "_is_gmail", lambda _p: False)
    await drafting.upsert_draft(drafting.DraftUpsertRequest(
        account_id=_ACC, to=["kim@client.test"], subject="Re: Quote", body=body), _ME)
    return made["body_text"]


async def _seal(monkeypatch: pytest.MonkeyPatch, db: _Db, body: str) -> str:
    """The ``text_digest`` of ``GET /email/drafts/seal`` for a draft of ``body``."""
    from gateway.routes.email import account_ref

    class _Provider:
        async def get_message_body(self, _pmid: str) -> Any:
            return SimpleNamespace(body_text=body, body_html="")

    @asynccontextmanager
    async def _session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield db

    @asynccontextmanager
    async def _provider_session(*_a: Any, **_k: Any) -> AsyncIterator[Any]:
        yield SimpleNamespace(provider=_Provider())

    async def _nothing(*_a: Any, **_k: Any) -> Any:
        return None

    async def _account(_db: Any, value: str, *_a: Any, **_k: Any) -> str:
        return value

    db.draft = _draft_row(body)
    monkeypatch.setattr(drafting, "_tenant_session", _session)
    monkeypatch.setattr(drafting, "provider_session", _provider_session)
    monkeypatch.setattr(drafting, "_assert_account_owner", _nothing)
    monkeypatch.setattr(account_ref, "resolve_account_filter", _account)
    out = await drafting.draft_seal(account_id=_ACC, draft_id=_DRAFT, user=_ME)
    return out["text_digest"]


async def _main_paths(monkeypatch: pytest.MonkeyPatch, case: str, stored: str,
                      body: str) -> dict[str, Any]:
    """What each path gives for ``body``, under one rule 7 case."""
    flag, row = _RULE_7_CASES[case]
    _flag(monkeypatch, flag)
    out: dict[str, Any] = {}
    for name, reply_to in (("send_reply", "local-1"), ("send_new", None)):
        db = _Db(stored, row)
        sent = await _send(monkeypatch, db, body, reply_to)
        out[name] = (sent["body_text"], sent["body_html"])
        if not flag:
            assert db.sql == [sig.STORED_SIGNATURE_SQL], db.sql
    sent = await _send_draft(monkeypatch, _Db(stored, row), body)
    out["drafts_send"] = (sent["body_text"], sent["body_html"])
    out["backstop"] = await _backstop(monkeypatch, _Db(stored, row), body)
    out["seal"] = await _seal(monkeypatch, _Db(stored, row), body)
    return out


#: The SG-5a rule 7 bodies: ``(stored signature, body)``.
_PINNED_BODIES: dict[str, tuple[str, str]] = {
    "stored-only-in-the-quote": (_STORED_LINE, f"{_NEW_TEXT}\n\n{_QUOTE_WITH_STORED}"),
    "underscore-first-above-a-quote": (
        _UNDERSCORE_FIRST, f"{_NEW_TEXT}\n\n{_UNDERSCORE_FIRST}\n\n{_QUOTE_WITH_STORED}"),
    "underscore-middle-above-a-quote": (
        _UNDERSCORE_MIDDLE, f"{_NEW_TEXT}\n\n{_UNDERSCORE_MIDDLE}\n\n{_QUOTE_WITH_STORED}"),
}

#: Main's HTML part of each send, and main's seal digest, for each body of
#: :data:`_PINNED_BODIES`. Main sent each text unchanged, and its backstop
#: gave each body unchanged. Main swapped the stored signature INSIDE the quote
#: of ``stored-only-in-the-quote``. A ``custom`` form keeps that (decision 3).
_MAIN_GOLDEN: dict[str, tuple[str, str]] = {
    "stored-only-in-the-quote": (
        "Hi Kim,<br><br>The quote stands.<br><br>On Mon, 9 Nov 2026, Kim wrote:<br>"
        "&gt; Is the quote fixed?<br>&gt;<br>&gt; <br><br>Ravi Kumar | Acme Ltd",
        "536faffad6595a4f77ee42f897f06e3d579738234c8dfdcb4327dc5564b1f771"),
    "underscore-first-above-a-quote": (
        "Hi Kim,<br><br>The quote stands.<br><br>_____<br>Ravi Kumar<br>Acme Ltd<br><br>"
        "On Mon, 9 Nov 2026, Kim wrote:<br>&gt; Is the quote fixed?<br>&gt;<br>"
        "&gt; Ravi Kumar | Acme Ltd",
        "55b36ba341d1e8fe1e9a24fe12bcdc21653ccb0c85dee06438210063f47dea58"),
    "underscore-middle-above-a-quote": (
        "Hi Kim,<br><br>The quote stands.<br><br>Ravi Kumar<br>_____<br>Acme Ltd<br><br>"
        "On Mon, 9 Nov 2026, Kim wrote:<br>&gt; Is the quote fixed?<br>&gt;<br>"
        "&gt; Ravi Kumar | Acme Ltd",
        "55b36ba341d1e8fe1e9a24fe12bcdc21653ccb0c85dee06438210063f47dea58"),
}


@pytest.mark.parametrize("body_name", list(_PINNED_BODIES))
@pytest.mark.parametrize("case", list(_RULE_7_CASES))
async def test_sg5a_rule_7_each_path_gives_the_bytes_of_main(
    monkeypatch: pytest.MonkeyPatch, case: str, body_name: str,
) -> None:
    """Done-when e, and c for a ``custom`` mailbox. With the flag off, only
    ``STORED_SIGNATURE_SQL`` runs (``_main_paths`` checks it)."""
    stored, body = _PINNED_BODIES[body_name]
    html, seal = _MAIN_GOLDEN[body_name]
    out = await _main_paths(monkeypatch, case, stored, body)
    for path in ("send_reply", "send_new", "drafts_send"):
        assert out[path] == (body, html), (path, out[path])
    assert out["backstop"] == body
    assert out["seal"] == seal


@pytest.mark.parametrize("stored", [_UNDERSCORE_FIRST, _UNDERSCORE_MIDDLE],
                         ids=["first-line", "middle-line"])
async def test_sg5a_a_stored_form_with_an_underscore_line_is_found_once(
    monkeypatch: pytest.MonkeyPatch, stored: str,
) -> None:
    """Done-when c with a ``template`` row: the draft was written in ``custom``
    mode, and the mode changed before the send. ``split_quoted_text`` cuts at
    the underscore line, but the form starts above the quote, so it counts."""
    _flag(monkeypatch, "*")
    body = f"{_NEW_TEXT}\n\n{stored}\n\n{_QUOTE_WITH_STORED}"
    sent = await _send(monkeypatch, _Db(stored, _template("short")), body, "local-1")
    drafted = await _send_draft(monkeypatch, _Db(stored, _template("short")), body)
    for out in (sent, drafted):
        assert out["body_text"] == body
        assert out["body_html"].count("Ravi Kumar<br>") == 1, out["body_html"]
        assert "Jane Doe" not in out["body_html"]
        assert out["body_html"].index("Acme Ltd") < out["body_html"].index("Kim wrote:")


# ── 8. SG-5a: the one quote rule and the one form of the seals ──────────────


@pytest.mark.parametrize(("body", "want"), [
    ("Hi\n\nRavi Kumar\n\nOn Mon, Kim wrote:\n> q", True),        # above the quote
    ("Hi\n\nOn Mon, Kim wrote:\n> Ravi Kumar", False),            # only in the quote
    ("Hi\n\nRavi Kumar\n\nOn Mon, Kim wrote:\n> Ravi Kumar", True),  # first match above
    ("Hi\n\nNo form here.", False),
    ("Hi\n\nRavi Kumar", True),                                   # no quote at all
])
def test_sg5a_held_above_quote_reads_the_first_match(body: str, want: bool) -> None:
    assert sig.held_above_quote("Ravi Kumar", body) is want
    # With ``quoted_thread`` False the whole body is new text (task 3605).
    assert sig.held_above_quote("Ravi Kumar", body, quoted_thread=False) is (
        "Ravi Kumar" in body)


def test_sg5a_a_form_that_starts_with_the_quote_marker_counts() -> None:
    """Done-when c. ``split_quoted_text`` cuts at the underscore line, so the
    quote starts exactly where the form starts. That match counts."""
    body = f"{_NEW_TEXT}\n\n{_UNDERSCORE_FIRST}\n\n{_QUOTE_WITH_STORED}"
    assert sig.held_above_quote(_UNDERSCORE_FIRST, body) is True
    assert sig.held_above_quote(_UNDERSCORE_MIDDLE, f"{_NEW_TEXT}\n\n{_UNDERSCORE_MIDDLE}")


def test_sg5a_only_a_rendered_form_takes_the_quote_rule() -> None:
    """Decision 3. The same body and forms: a ``custom`` mailbox keeps the
    search of main and finds the form in the quote. A rendered one does not."""
    body = f"{_NEW_TEXT}\n\n{_QUOTE_WITH_COMPACT}"
    custom = sig.SignatureForms(stored="", full=_FULL_TEXT, short=_SHORT_TEXT,
                                reply_mode="short")
    rendered = sig.SignatureForms(stored="", full=_FULL_TEXT, short=_SHORT_TEXT,
                                  reply_mode="short", rendered=True)
    assert custom.for_body("reply", body) == _SHORT_TEXT
    assert rendered.for_body("reply", body) == _SHORT_TEXT
    assert build_signed_bodies(_SHORT_TEXT, body)[0] == body  # main: held in the quote
    signed = build_signed_bodies(_SHORT_TEXT, body, above_quote=True)[0]
    assert signed.index(_SHORT_TEXT) < signed.index(_MARKER)
    # A compact body sent as ``new``: only the rendered search finds it.
    compact = f"Hi Kim,\n\n{_SHORT_TEXT}"
    assert custom.for_body("new", compact) == _FULL_TEXT
    assert rendered.for_body("new", compact) == _SHORT_TEXT


#: The three seals of a draft (decision 9): the send and its seal check, the
#: seal route of the card, and the seal of the held card.
_SEALS = (
    ("routes/email/automation/drafting.py", "send_draft_endpoint"),
    ("routes/email/automation/drafting.py", "draft_seal"),
    ("routes/email/automation/held_card.py", "seal_of"),
)


@pytest.mark.parametrize("seal", _SEALS, ids=lambda s: s[1])
def test_sg5a_the_three_seals_take_one_form(seal: tuple[str, str]) -> None:
    """Each seal takes its form from ``held_form``, and no seal picks a form
    of its own. Otherwise a chat-card send of a compact reply answers 409."""
    rel, name = seal
    called = {_name(c) for c in _calls(_functions(_GATEWAY / rel)[name])}
    assert "held_form" in called, (rel, name)
    # Task 6608: the rule of the digests that a card holds already.
    for call in _calls(_functions(_GATEWAY / rel)[name]):
        if _name(call) == "held_form":
            assert any(k.arg == "seal" and getattr(k.value, "value", None) is True
                       for k in call.keywords), (rel, name)
    assert not called & {"of", "for_body", "resolve_signature"}, (rel, name, called)


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
async def test_sg5a_the_backstop_signs_above_a_quote_that_holds_the_form(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """The backstop of ``PUT /email/drafts`` uses the quote rule too. A new
    text with no form, above an Outlook quote that holds the full form, gets
    the form above the quote. On main the draft kept no signature of its own."""
    _flag(monkeypatch, "*")
    body = f"{_NEW_TEXT}\n\n{_OUTLOOK_QUOTE}"
    drafted = await _backstop(monkeypatch, _Db("", _template(reply_mode)), body)
    assert _FULL_TEXT in drafted.split("From: Kim")[0], drafted
    # A body that holds the compact form above the quote keeps it, once.
    body = f"{_NEW_TEXT}\n\n{_SHORT_TEXT}\n\n{_QUOTE_WITH_COMPACT}"
    drafted = await _backstop(monkeypatch, _Db("", _template(reply_mode)), body)
    assert drafted == body


def test_sg5a_each_strip_drops_the_form_that_its_text_holds() -> None:
    """``_fold_own`` folds each text less its own form. A draft that holds the
    compact form and its record that holds the full form fold the same, so
    the chat finds its own draft again."""
    forms = sig.SignatureForms(stored="", full=_FULL_TEXT, short=_SHORT_TEXT,
                               reply_mode="short", rendered=True)
    bare = drafting._fold_own(forms, _NEW_TEXT)
    assert drafting._fold_own(forms, f"{_NEW_TEXT}\n\n{_SHORT_TEXT}") == bare
    assert drafting._fold_own(forms, f"{_NEW_TEXT}\n\n{_FULL_TEXT}") == bare


# ── 9. SG-5a review round 2: the trailing quote, and the frozen bytes of main ─
#
# P1 of the review on ``494fcec11``: a quote mark ABOVE the seeded form made
# the form read as quoted, so the send added a second form. The quote is now
# the trailing quote block (``quoting.trailing_quote_start``). A ``>`` block
# quotes only itself, and a From and Sent block quotes to the end only when no
# ``>`` block trails it. A Forwarded line, an Original Message line, a line of
# underscores and a bare "On ... wrote:" still quote to the end (the limit of
# a pasted forward, §23.3.6). P3: a quote at line 0 is a quote too.

_TRAIL = f"{_MARKER}\n> Is the quote fixed?"
#: The member answers two points of the mail between its quoted lines.
_INLINE = "Hi Kim,\n\n> Is the quote fixed?\n\nYes, it is.\n\n> And the date?\n\nMonday."
#: The member pastes a mail header and its text above the form.
_FROM_SENT = ("Hi Kim,\n\nRavi wrote this to me:\n\nFrom: Ravi <ravi@acme.test>\n"
              "Sent: Monday, 9 November 2026\nTo: Jane\nSubject: Specs\n\n"
              "The specs are fine.")
#: The member pastes a forwarded mail above the form.
_PASTED_FWD = ("Hi Kim,\n\nSee the mail of Ravi:\n\n---------- Forwarded message ---------\n"
               "From: Ravi <ravi@acme.test>\nDate: Mon, 9 Nov 2026\nSubject: Specs\n\n"
               "The specs are fine.")

#: ``(name, body)`` of each P1 input. Each one holds one form, under a quote
#: mark, above the trailing quote or with no trailing quote.
_P1_BODIES: dict[str, str] = {
    "inline-answer-above-a-quote": f"{_INLINE}\n\n{{form}}\n\n{_TRAIL}",
    "inline-answer-no-trailing-quote": f"{_INLINE}\n\n{{form}}",
    "inline-answer-at-line-0": "> Is the quote fixed?\n\nYes, it is.\n\n{form}",
    "from-sent-block-above-a-quote": f"{_FROM_SENT}\n\n{{form}}\n\n{_TRAIL}",
}


def _count(out: dict[str, Any]) -> tuple[int, int, int]:
    return (out["body_text"].count("Jane Doe"), out["body_html"].count("Jane Doe"),
            out["body_html"].count(_LAYOUT_TABLE))


@pytest.mark.parametrize("reply_mode", ["full", "short"])
@pytest.mark.parametrize("form", ["full", "short"])
@pytest.mark.parametrize("name", list(_P1_BODIES))
async def test_sg5a_a_quote_mark_above_the_form_gives_one_signature(
    monkeypatch: pytest.MonkeyPatch, name: str, form: str, reply_mode: str,
) -> None:
    """P1 (done-when a). Each body holds one form under a quote mark. The
    send keeps it, through ``/email/send`` (a reply and new mail) and through
    ``/email/drafts/send``. Before the fix each one carried "Jane Doe" two
    times."""
    _flag(monkeypatch, "*")
    body = _P1_BODIES[name].format(form=_FULL_TEXT if form == "full" else _SHORT_TEXT)
    outs = [await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1"),
            await _send(monkeypatch, _Db("", _template(reply_mode)), body, None),
            await _send_draft(monkeypatch, _Db("", _template(reply_mode)), body)]
    for out in outs:
        assert out["body_text"] == body
        assert _count(out) == (1, 1, 1), out["body_html"]
    assert await _backstop(monkeypatch, _Db("", _template(reply_mode)), body) == body


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_an_inline_answer_with_no_form_is_signed_above_the_trailing_quote(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """The send signs where the rule says that the quote starts. The form goes
    under the last answer and above the trailing quote, not between "Hi Kim"
    and the first quoted line."""
    _flag(monkeypatch, "*")
    body = f"{_INLINE}\n\n{_TRAIL}"
    forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)
    want = signature_text(forms.of("reply"))
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1")
    assert sent["body_text"] == f"{_INLINE}\n\n{want}\n\n{_TRAIL}", sent["body_text"]
    _one_table_above(sent["body_html"], "Kim wrote:")
    assert sent["body_html"].index("Monday.") < sent["body_html"].index(_LAYOUT_TABLE)


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_a_pasted_forward_above_the_form_is_the_known_limit(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """The limit of §23.3.6. A Forwarded line quotes to the end, so the form
    under a pasted forward reads as part of the forward. The send adds
    ``of(kind)`` above the Forwarded line. The same rule keeps done-when b for
    a forward of a mail that holds the form and ends in a ``>`` quote."""
    _flag(monkeypatch, "*")
    forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)
    want = signature_text(forms.of("reply"))
    body = f"{_PASTED_FWD}\n\n{_FULL_TEXT}\n\n{_TRAIL}"
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1")
    head, _, tail = sent["body_text"].partition("---------- Forwarded message")
    assert head == "Hi Kim,\n\nSee the mail of Ravi:\n\n" + want + "\n\n", head
    assert tail.count("Jane Doe") == 1
    # Done-when b: a forward of a mail that holds the form, with no new form.
    body = f"{_PASTED_FWD}\n\n{_SHORT_TEXT}\n\n{_TRAIL}"
    assert not sig.held_above_quote(_SHORT_TEXT, body)
    assert forms.for_body("reply", body) == forms.of("reply")


@pytest.mark.parametrize("body", [
    f"{_QUOTE_WITH_COMPACT}",
    f"---------- Forwarded message ---------\nFrom: Jane\n\n{_SHORT_TEXT}\n\nThe plan.",
    f"> Is the quote fixed?\n>\n> {_SHORT_TEXT}",
], ids=["on-wrote", "forwarded", "bare-marks"])
async def test_sg5a_a_form_in_a_quote_at_line_0_never_counts(
    monkeypatch: pytest.MonkeyPatch, body: str,
) -> None:
    """P3. The body is a quote from line 0, and the quote holds the compact
    form. The form never counts, so the send adds one after the quote, as main
    signs a bare quote. The table is never put inside a quoted line. Review
    round 3: a form that CLOSES a quote from line 0 on lines of its own counts
    (section 10), so the forwarded body here holds the form above its text."""
    _flag(monkeypatch, "*")
    assert sig.held_above_quote(_SHORT_TEXT, body) is False
    sent = await _send_draft(monkeypatch, _Db("", _template("short")), body)
    assert sent["body_text"] == f"{body}\n\n{_FULL_TEXT}", sent["body_text"]
    html = sent["body_html"]
    assert html.count(_LAYOUT_TABLE) == 1, html
    assert html.index(_LAYOUT_TABLE) > html.index("The plan." if "plan" in body else "fixed?")
    assert "&gt; <br><br><table" not in html, html


@pytest.mark.parametrize(("body", "want"), [
    (f"{_INLINE}\n\nRavi Kumar\n\n{_TRAIL}", True),          # an inline answer
    (f"{_FROM_SENT}\n\nRavi Kumar\n\n{_TRAIL}", True),       # a pasted header
    (f"{_PASTED_FWD}\n\nRavi Kumar\n\n{_TRAIL}", False),     # the limit
    (f"{_TRAIL}\n> Ravi Kumar", False),                      # P3: a quote at line 0
    (f"Hi\n\n{_OUTLOOK_QUOTE}\n\nRavi Kumar", False),        # an Outlook quote to the end
    ("Hi\n\nOn Mon, Kim wrote:\nRavi Kumar", False),         # a bare "wrote:" quotes to the end
    ("Ravi Kumar\n\n> q\n\nanswer", True),
])
def test_sg5a_the_quote_is_the_trailing_quote_block(body: str, want: bool) -> None:
    assert sig.held_above_quote("Ravi Kumar", body) is want


# The frozen code of main at ``092093d0d``, the oracle of rule 7. A ``custom``
# form, and a send with ``above_quote`` False, must give these bytes.


def _main_build_signed_bodies(
    signature: str, body_text: str, body_html: str | None = None, *,
    quoted_thread: bool = True,
) -> tuple[str, str | None]:
    from gateway.routes.email.quoting import split_quoted_html, split_quoted_text
    from gateway.routes.email.signature import _text_to_html, signature_html

    s = (signature or "").strip()
    if not s:
        return body_text, body_html
    sig_text, sig_html = signature_text(s), signature_html(s)
    body_text = body_text or ""
    if sig_text and sig_text in body_text:
        if body_html and body_html.strip():
            return body_text, body_html
        idx = body_text.find(sig_text)
        pre = body_text[:idx].rstrip("\n")
        post = body_text[idx + len(sig_text):].strip("\n")
        out_html = f"{_text_to_html(pre)}<br><br>{sig_html}" if pre else sig_html
        if post:
            out_html += f"<br><br>{_text_to_html(post)}"
        return body_text, out_html
    main_text, quoted_text = (split_quoted_text(body_text) if quoted_thread
                              else (body_text, ""))
    out_text = f"{main_text.rstrip()}\n\n{sig_text}" if main_text.strip() else sig_text
    if quoted_text:
        out_text = f"{out_text}\n\n{quoted_text}"
    if body_html and body_html.strip():
        main_html, quoted_html = (split_quoted_html(body_html) if quoted_thread
                                  else (body_html, ""))
        out_html = f"{main_html}<br><br>{sig_html}{quoted_html}"
    else:
        out_html = f"{_text_to_html(main_text)}<br><br>{sig_html}"
        if quoted_text:
            out_html += f"<br><br>{_text_to_html(quoted_text)}"
    return out_text, out_html


def _main_for_body(forms: sig.SignatureForms, kind: str, body_text: str | None) -> str:
    def held(s: str) -> bool:
        t = signature_text(s)
        return bool(t) and t in (body_text or "")

    signature = forms.of(kind)
    if held(signature):
        return signature
    for other in (forms.full, forms.stored):
        if other != signature and held(other):
            return other
    return signature


def _corpus() -> list[str]:
    """Bodies with each quote shape, and each place of a form."""
    forms = [_STORED_LINE, _UNDERSCORE_FIRST, _UNDERSCORE_MIDDLE, _FULL_TEXT, _SHORT_TEXT, ""]
    news = ["", "Hi Kim,\n\nThe quote stands.", _INLINE, _FROM_SENT, _PASTED_FWD,
            "> Is it fixed?\n\nYes."]
    quotes = ["", _TRAIL, _QUOTE_WITH_COMPACT, _QUOTE_WITH_STORED, _OUTLOOK_QUOTE,
              f"---------- Forwarded message ---------\nFrom: Kim\n\nq\n\n{_FULL_TEXT}",
              "-----Original Message-----\nFrom: Kim\n\nq", "_____\nFrom: Kim\nSent: Mon\n\nq"]
    bodies = []
    for new in news:
        for form in forms:
            for quote in quotes:
                parts = [p for p in (new, form, quote) if p]
                bodies.append("\n\n".join(parts))
                bodies.append("\n\n".join(reversed(parts)))
    return bodies


@pytest.mark.parametrize("stored", [_STORED_LINE, _UNDERSCORE_FIRST, "<p>Ravi <b>Kumar</b></p>",
                                    _FULL_TEXT, "", "-- \nRavi Kumar"])
def test_sg5a_a_custom_form_gives_the_frozen_bytes_of_main(stored: str) -> None:
    """Rule 7 over a corpus (P1 of the review: keep the equivalence). A form
    with ``rendered`` False, and a send with ``above_quote`` False, give the
    bytes of the frozen code of main for each body, kind and quote mode."""
    shapes = [sig.SignatureForms(stored=stored, full=stored),
              sig.SignatureForms(stored=stored, full=stored, reply_mode="none"),
              sig.SignatureForms(stored=stored, full=_FULL_TEXT, short=_SHORT_TEXT,
                                 reply_mode="short")]
    html_parts = [None, "<p>Hi</p><div class=\"gmail_quote\">q</div>"]
    checked = 0
    for body in _corpus():
        for forms in shapes:
            for kind in sig.SIGNATURE_KINDS:
                signature = forms.for_body(kind, body)
                assert signature == _main_for_body(forms, kind, body), (kind, body)
                for html in html_parts:
                    for quoted in (True, False):
                        assert build_signed_bodies(
                            signature, body, html, quoted_thread=quoted,
                        ) == _main_build_signed_bodies(
                            signature, body, html, quoted_thread=quoted), body
                        checked += 1
    assert checked > 4000


# ── 10. SG-5a review round 3: a form under a quote at line 0 ────────────────
#
# P1 of the review on ``7c0a7f9ad``. A body with no new text starts with a
# quote that runs to the end. A writer that signs as main does adds the form
# at the END of such a body, inside that quote. The next save or send then
# added a second form. A form that closes such a body on lines of its own now
# counts (``signature.held_above_quote``).

#: Bodies that are only a quote from line 0 that runs to the end.
_LINE_0_QUOTES: dict[str, str] = {
    "forwarded": ("---------- Forwarded message ----------\nFrom: Ravi <ravi@acme.test>\n"
                  "Subject: Specs\n\nThe specs are fine."),
    "outlook": ("From: Bob <bob@acme.test>\nSent: Monday, 9 November 2026\nTo: Jane\n"
                "Subject: Specs\n\nThe specs are fine."),
    "underscores": "________________________________\nFrom: Bob\nSent: Monday\n\nThe specs are fine.",
}


async def _rule_forward(quote: str, forms: sig.SignatureForms) -> str:
    """The body that a rule FORWARD with no content writes, through the real
    action (``actions._apply_rule_actions``)."""
    from unittest.mock import AsyncMock, patch

    from gateway.routes.email.automation import actions

    made: dict[str, Any] = {}

    class _Provider:
        async def create_draft(self, **kw: Any) -> str:
            made.update(kw)
            return "pm-rule"

    body = quote.split("\n\n", 1)[1]
    with patch.object(actions, "_skip_for_paired_mailbox", AsyncMock(return_value=False)):
        done = await actions._apply_rule_actions(
            AsyncMock(), _Provider(), "msg-1", "pm-parent",
            [{"type": "FORWARD", "content": "", "to_address": "geo@acme.test"}],
            email={"from": "Ravi <ravi@acme.test>", "subject": "Specs", "body": body},
            forms=forms)
    assert done == ["FORWARD"], done
    return made["body_text"]


@pytest.mark.parametrize("reply_mode", ["full", "short"])
@pytest.mark.parametrize("writer", ["backstop", "rule-forward"])
@pytest.mark.parametrize("name", list(_LINE_0_QUOTES))
async def test_sg5a_a_form_under_a_quote_at_line_0_is_kept_once(
    monkeypatch: pytest.MonkeyPatch, name: str, writer: str, reply_mode: str,
) -> None:
    """P1 of review round 3. A writer signs a body that is only a quote from
    line 0. Two more saves through the backstop, then each send, keep one
    form in the text and one in the HTML."""
    _flag(monkeypatch, "*")
    quote = _LINE_0_QUOTES[name]
    if writer == "backstop":
        body = await _backstop(monkeypatch, _Db("", _template(reply_mode)), quote)
    else:
        forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)
        if name == "forwarded":
            body = await _rule_forward(quote, forms)
        else:
            body = append_signature_text(forms.of("new"), quote)  # main's call
    assert body.count("Jane Doe") == 1, body
    for _ in range(2):
        again = await _backstop(monkeypatch, _Db("", _template(reply_mode)), body)
        assert again == body, again
    outs = [await _send_draft(monkeypatch, _Db("", _template(reply_mode)), body),
            await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1"),
            await _send(monkeypatch, _Db("", _template(reply_mode)), body, None)]
    for out in outs:
        assert out["body_text"] == body
        assert _count(out) == (1, 1, 1), out["body_html"]
    # The seal and the send agree on the form (decision 9).
    assert await _seal(monkeypatch, _Db("", _template(reply_mode)), body)


@pytest.mark.parametrize("name", list(_LINE_0_QUOTES))
def test_sg5a_a_form_inside_the_text_of_a_line_0_quote_still_never_counts(name: str) -> None:
    """The round 3 rule is narrow. A form that does not close the body, or
    that sits on a quoted ``>`` line, still reads as part of the quote."""
    quote = _LINE_0_QUOTES[name]
    inside = quote.replace("The specs are fine.", f"{_SHORT_TEXT}\n\nThe specs are fine.")
    assert sig.held_above_quote(_SHORT_TEXT, inside) is False
    assert sig.held_above_quote(_SHORT_TEXT, f"{quote}\n\n{_SHORT_TEXT}") is True
    assert sig.held_above_quote(_SHORT_TEXT, f"{quote}\n\n{_SHORT_TEXT}\n\n") is True
    # A ``>`` quote at line 0: the form behind ``> `` stays quoted.
    assert sig.held_above_quote(_SHORT_TEXT, f"{_TRAIL}\n> {_SHORT_TEXT}") is False


@pytest.mark.parametrize("reply_mode", ["full", "short"])
async def test_sg5a_an_outlook_quote_over_a_quote_block_is_signed_under_the_new_text(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str,
) -> None:
    """Review round 3 note. An Outlook From and Sent quote holds a literal
    ``>`` block, and the body holds no form. The send adds the form under the
    new text and above the From line, where main signs."""
    _flag(monkeypatch, "*")
    body = (f"{_NEW_TEXT}\n\nFrom: Kim <kim@client.test>\nSent: Monday\nTo: Jane\n"
            f"Subject: Quote\n\nIs the quote fixed?\n\n{_TRAIL}")
    forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)
    want = signature_text(forms.of("reply"))
    sent = await _send(monkeypatch, _Db("", _template(reply_mode)), body, "local-1")
    assert sent["body_text"].startswith(f"{_NEW_TEXT}\n\n{want}\n\nFrom: Kim"), sent["body_text"]
    _one_table_above(sent["body_html"], "From: Kim")
    # The next save sees that form, and adds no second one.
    assert await _backstop(monkeypatch, _Db("", _template(reply_mode)),
                           sent["body_text"]) == sent["body_text"]


#: The shapes of the known limit of §23.3.6 (owner decision, 2026-11-29). Each
#: one quotes to the end from line 0. A ``>`` quote is not one of them.
_LIMIT_QUOTES: dict[str, str] = {
    **_LINE_0_QUOTES,
    "bare-wrote": "On Mon, 9 Nov 2026, Bob wrote:\nThe specs are fine.",
}


@pytest.mark.parametrize("name", list(_LIMIT_QUOTES))
async def test_sg5a_known_limit_a_note_over_a_bare_signed_quote_gives_two_forms(
    monkeypatch: pytest.MonkeyPatch, name: str,
) -> None:
    """KNOWN LIMIT, pinned on purpose (§23.3.6 "SG-5a known limits"). Flip
    this test when a task fixes the limit, before ``EMAIL_SIGNATURE_TEMPLATES_ORGS``
    holds any org.

    A writer signs a body with no new text at its END (here the backstop of
    ``PUT /email/drafts``). The member then types a note above it. The form at
    the end now sits under new text, inside the quote, so it no longer counts.
    The next save and the send each add a second form above the quote. This
    test asserts the two forms of today. The ``>`` shape keeps one form."""
    _flag(monkeypatch, "*")
    signed = await _backstop(monkeypatch, _Db("", _template("short")), _LIMIT_QUOTES[name])
    assert signed.count("Jane Doe") == 1, signed
    noted = f"Geo, see below.\n\n{signed}"
    saved = await _backstop(monkeypatch, _Db("", _template("short")), noted)
    assert saved.count("Jane Doe") == 2, saved
    sent = await _send_draft(monkeypatch, _Db("", _template("short")), noted)
    assert sent["body_text"].count("Jane Doe") == 2, sent["body_text"]
    # The ``>`` shape is fine: the form under a ``>`` block is new text.
    quote = f"{_TRAIL}\n> Sure."
    signed = await _backstop(monkeypatch, _Db("", _template("short")), quote)
    noted = f"Geo, see below.\n\n{signed}"
    assert await _backstop(monkeypatch, _Db("", _template("short")), noted) == noted


# ── 11. SG-5b part 2: each draft writer and the send use the kind ───────────
#
# Decision 1: a reply carries one signature in ``full`` and ``short`` mode, and
# none in ``none`` mode. The form comes from the ``draft_kind`` of the row.

#: ``reply_mode`` -> the text that a reply or a forward carries.
_WANT = {"full": _FULL_TEXT, "short": _SHORT_TEXT, "none": ""}


def _signed(body: str, form: str) -> str:
    """``body`` with ``form`` under the new text and above the ``On`` quote."""
    head, mark, tail = body.partition(f"\n\n{_MARKER}")
    return f"{head}\n\n{form}{mark}{tail}" if form else body


@pytest.mark.parametrize("body", [_NEW_TEXT, f"{_NEW_TEXT}\n\n{_TRAIL}",
                                  f"{_NEW_TEXT}\n\n{_QUOTE_WITH_COMPACT}"],
                         ids=["no-quote", "quote", "compact-quote"])
@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
@pytest.mark.parametrize("kind", [None, *sig.SIGNATURE_KINDS])
async def test_sg5b_a_writer_and_the_send_give_the_form_of_the_kind(
    monkeypatch: pytest.MonkeyPatch, kind: str | None, reply_mode: str, body: str,
) -> None:
    """Done-when a and b. A write gives the form once, above the quote. A
    second write adds nothing. The send of the signed draft, and the send of a
    draft with no form (the agreed text of a reply card), give the same text.
    NULL reads as ``new`` (decision 7)."""
    _flag(monkeypatch, "*")
    form = _WANT[reply_mode] if kind in ("reply", "forward") else _FULL_TEXT
    want = _signed(body, form)

    def db() -> _Db:
        return _Db("", _template(reply_mode))

    drafted = await _drafted(db(), body, kind)
    assert drafted == want
    assert await _drafted(db(), drafted, kind) == want
    for stored in (drafted, body):
        sent = await _send_draft(monkeypatch, db(), stored, kind=kind)
        assert sent["sent"] == "pm-d"
        if form:
            assert sent["body_text"] == want
            _one_table_above(sent["body_html"] + "|", "Kim wrote:" if "wrote:" in body else "|")
        else:  # the draft goes as it is, with no write
            assert set(sent) == {"sent"}


@pytest.mark.parametrize("held", ["full", "short", "stored"])
@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
@pytest.mark.parametrize("kind", ["reply", "forward"])
async def test_sg5b_a_form_that_the_draft_holds_stays_and_gets_no_second_one(
    monkeypatch: pytest.MonkeyPatch, kind: str, reply_mode: str, held: str,
) -> None:
    """An old draft holds the full form, or the stored one from before the
    layout. The save and the send keep it, once, in each mode."""
    _flag(monkeypatch, "*")
    stored = "<p>Jane Doe at Contoso</p>"
    form = {"full": _FULL_TEXT, "short": _SHORT_TEXT, "stored": "Jane Doe at Contoso"}[held]
    body = _signed(f"{_NEW_TEXT}\n\n{_TRAIL}", form)
    assert await _drafted(_Db(stored, _template(reply_mode)), body, kind) == body
    sent = await _send_draft(monkeypatch, _Db(stored, _template(reply_mode)), body, kind=kind)
    assert sent["body_text"] == body
    assert sent["body_html"].count("Jane Doe") == 1, sent["body_html"]


def test_sg5b_a_full_form_that_starts_with_the_compact_one_stays_whole() -> None:
    """A name and an address: the compact text is the first line of the full
    one. A reply that holds the full form keeps it, so the HTML swap takes the
    whole of it. A reply that holds the compact form keeps that one."""
    fields = {"name": "Jane Doe", "email": "jane@contoso.test"}
    full, short = (signature_render.render(layout, fields)[0]
                   for layout in ("classic", signature_render.SHORT_LAYOUT))
    assert signature_text(short) in signature_text(full)
    forms = sig.SignatureForms(stored="", full=full, short=short, reply_mode="short",
                               rendered=True)
    assert forms.for_body("reply", f"{_NEW_TEXT}\n\n{signature_text(full)}") == full
    assert forms.for_body("reply", f"{_NEW_TEXT}\n\n{signature_text(short)}") == short
    assert forms.for_body("reply", _NEW_TEXT) == short


#: The digest of a card that main drew (``89e977b598``) for each body below,
#: with the ``new`` form. Taken from main, so a card drawn before the deploy
#: and sent after it goes.
_CARD_BODIES: dict[str, str] = {
    "full": f"{_NEW_TEXT}\n\n{_FULL_TEXT}",
    "compact": f"{_NEW_TEXT}\n\n{_SHORT_TEXT}",
    "unsigned": _NEW_TEXT,
    # The case where a digest of the ``reply`` form differs: the new text has
    # no form, and the quote holds the full one of an earlier mail.
    "unsigned-over-a-signed-quote": f"{_NEW_TEXT}\n\n{_OUTLOOK_QUOTE}",
}
_PLAIN_SEAL = "9500702587040efbcfcb39e8391b79d69623cd2dcedfac2616b9ba91d214c6a3"
_MAIN_CARD_SEALS: dict[str, str] = {
    "full": _PLAIN_SEAL,
    "compact": _PLAIN_SEAL,
    "unsigned": _PLAIN_SEAL,
    "unsigned-over-a-signed-quote":
        "0a244cd4e37a672cc1ac3bfe55eaed8f3603d739df63b7cc9f3547ed2168144c",
}


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
@pytest.mark.parametrize("kind", [None, *sig.SIGNATURE_KINDS])
@pytest.mark.parametrize("name", list(_CARD_BODIES))
async def test_sg5b_a_card_send_goes_and_a_card_from_before_the_deploy_too(
    monkeypatch: pytest.MonkeyPatch, name: str, kind: str | None, reply_mode: str,
) -> None:
    """Decision 9. The card and the send give one digest, the one of main, for
    each kind and mode. So a card, or a schedule, from before the deploy or
    from before a change of ``reply_mode`` sends, and never answers 409."""
    _flag(monkeypatch, "*")
    body = _CARD_BODIES[name]
    digest = await _seal(monkeypatch, _Db("", _template(reply_mode)), body)
    assert digest == _MAIN_CARD_SEALS[name]
    sent = await _send_draft(
        monkeypatch, _Db("", _template(reply_mode)), body, kind=kind,
        expect=drafting.DraftExpect(to=["kim@client.test"], text_digest=digest))
    assert sent["sent"] == "pm-d"
    # Another text still answers 409, and nothing goes.
    with pytest.raises(HTTPException) as caught:
        await _send_draft(
            monkeypatch, _Db("", _template(reply_mode)), body + " More.", kind=kind,
            expect=drafting.DraftExpect(to=["kim@client.test"], text_digest=digest))
    assert caught.value.status_code == 409


@pytest.mark.parametrize("mode", ["custom", "company"])
@pytest.mark.parametrize("kind", ["reply", "forward"])
async def test_sg5b_none_on_a_custom_row_drops_the_signature_in_each_reply_path(
    monkeypatch: pytest.MonkeyPatch, kind: str, mode: str,
) -> None:
    """Answer b: the choice of the member holds. New mail keeps it."""
    _flag(monkeypatch, "*")

    def db() -> _Db:
        return _Db(_STORED_LINE, _template("none", mode=mode, layout=None))

    assert await _drafted(db(), _NEW_TEXT, kind) == _NEW_TEXT
    assert set(await _send_draft(monkeypatch, db(), _NEW_TEXT, kind=kind)) == {"sent"}
    assert await _drafted(db(), _NEW_TEXT, "new") == f"{_NEW_TEXT}\n\n{_STORED_LINE}"
    sent = await _send_draft(monkeypatch, db(), _NEW_TEXT, kind="new")
    assert sent["body_text"] == f"{_NEW_TEXT}\n\n{_STORED_LINE}"


@pytest.mark.parametrize("stored", ["", _STORED_LINE, _UNDERSCORE_FIRST, "-- \nRavi Kumar",
                                    "<p>Ravi <b>Kumar</b></p>"])
@pytest.mark.parametrize("case", [*_RULE_7_CASES, "flag-on-custom-full"])
async def test_sg5b_rule_7_each_kind_writes_and_sends_the_bytes_of_main(
    monkeypatch: pytest.MonkeyPatch, case: str, stored: str,
) -> None:
    """Done-when d. No row, the flag off, or a ``custom`` row in ``full`` or
    ``short``: each kind writes and sends what the frozen code of main gives."""
    flag, row = _RULE_7_CASES.get(case, ("*", _template("full", mode="custom", layout=None)))
    _flag(monkeypatch, flag)
    db = _Db(stored, row)
    forms = await drafting._account_forms(db, _ACC)
    if not flag:
        assert db.sql == [sig.STORED_SIGNATURE_SQL]
    for body in _corpus():
        want = _main_build_signed_bodies(stored, body)
        assert drafting.held_form(forms, body) == stored
        for kind in (None, *sig.SIGNATURE_KINDS):
            form = drafting.draft_form(forms, body, kind)
            assert form == stored
            assert drafting._signed_draft(forms, body, kind) == want[0]
            assert build_signed_bodies(form, body, above_quote=forms.rendered) == want


async def test_sg5b_the_composer_strip_finds_the_compact_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A member opens a compact draft and asks the AI for a new text. The step
    takes the form that the text holds, so the text less that form is empty,
    and the result gets one signature and not two."""
    _flag(monkeypatch, "*")
    forms = await sig.signature_forms(_Db("", _template("short")), _ACC)

    async def _about(*_a: Any, **_k: Any) -> Any:
        return "", forms

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(drafting, "_load_assistant_about", _about)
    monkeypatch.setattr(drafting, "_assert_account_owner", _nothing)
    monkeypatch.setattr(drafting, "_emit_activity", _nothing)
    for body, want in ((_SHORT_TEXT, forms.short), (_FULL_TEXT, forms.full), ("", forms.full)):
        req = drafting.ComposeAssistRequest(account_id=_ACC, body=body)
        step = drafting._ComposeStep(req)
        await step.block_1(_Db(), req, _ME.email, None)
        assert step.signature == want
        assert sig.strip_signature_text(step.signature, body) == ""


# ── SG-5c: the composer names the kind (§23.3.6 decision 6 and answer e) ────


@pytest.mark.parametrize("mode", ["new", "reply", "forward"])
@pytest.mark.parametrize("kind", [None, *sig.SIGNATURE_KINDS])
@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
async def test_sg5c_draft_with_ai_gives_the_form_of_the_kind(
    monkeypatch: pytest.MonkeyPatch, reply_mode: str, kind: str | None, mode: str,
) -> None:
    """The kind picks the signature of the result, and ``mode`` never does: a
    reply from another mailbox is new mail (decision 8). No kind is new mail,
    as an old browser tab and the chat send it. The words of the member get one
    signature, and none in ``none`` mode."""
    _flag(monkeypatch, "*")
    forms = await sig.signature_forms(_Db("", _template(reply_mode)), _ACC)

    async def _about(*_a: Any, **_k: Any) -> Any:
        return "", forms

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    async def _model(**kw: Any) -> str:
        assert "Jane Doe" not in kw["current_body"]
        return "Hi Kim, the quote stands."

    monkeypatch.setattr(drafting, "_load_assistant_about", _about)
    monkeypatch.setattr(drafting, "_assert_account_owner", _nothing)
    monkeypatch.setattr(drafting, "_emit_activity", _nothing)
    monkeypatch.setattr(drafting, "_llm_compose_assist", _model)
    want = signature_text(forms.of(kind or "new"))
    assert bool(want) == (reply_mode != "none" or kind in (None, "new"))
    for body in ("", "the quote stands", f"the quote stands\n\n{want}"):
        req = drafting.ComposeAssistRequest(account_id=_ACC, body=body, kind=kind, mode=mode)
        step = drafting._ComposeStep(req)
        await step.block_1(_Db(), req, _ME.email, None)
        result, _thread = await drafting._compose_draft(
            req, _ME.email or "", None, "", step.signature or "", sender="", model="m",
            on_activity=None, on_delta=None)
        assert result["draft"] == "\n\n".join(
            p for p in ("Hi Kim, the quote stands.", want) if p)


@pytest.mark.parametrize("reply_mode", sig.REPLY_MODES)
async def test_sg5c_a_send_signs_by_the_kind_that_the_composer_names(
        monkeypatch: pytest.MonkeyPatch, reply_mode: str) -> None:
    """The full composer sends a forward through ``/email/send``. In ``none``
    mode its box shows no signature, so the mail carries none. A named kind
    wins over the reply target, and no kind reads as before."""
    _flag(monkeypatch, "*")
    db = _Db("", _template(reply_mode))
    forms = await sig.signature_forms(db, _ACC)
    for kind, reply_to, want in (("forward", None, "forward"), ("reply", None, "reply"),
                                 ("new", "local-1", "new"), (None, "local-1", "reply"),
                                 (None, None, "new")):
        sent = await _send(monkeypatch, db, "Hi.", reply_to, kind)
        form = signature_text(forms.of(want))
        assert sent["body_text"] == "\n\n".join(p for p in ("Hi.", form) if p), kind


@pytest.mark.parametrize("kind", [None, *sig.SIGNATURE_KINDS])
async def test_sg5c_with_the_flag_off_the_kind_changes_no_byte(
        monkeypatch: pytest.MonkeyPatch, kind: str | None) -> None:
    _flag(monkeypatch, "")
    db = _Db("<p>Jane <b>Doe</b></p>", _template("none"))
    sent = await _send(monkeypatch, db, _REPLY, None, kind)
    assert (sent["body_text"], sent["body_html"]) == build_signed_bodies(
        "<p>Jane <b>Doe</b></p>", _REPLY, None)
    req = drafting.ComposeAssistRequest(account_id=_ACC, kind=kind)
    forms = await sig.signature_forms(db, _ACC)
    assert drafting.draft_form(forms, "", req.kind) == "<p>Jane <b>Doe</b></p>"


def test_sg5c_another_kind_is_refused() -> None:
    with pytest.raises(ValidationError):
        drafting.ComposeAssistRequest(account_id=_ACC, kind="reply_all")
    with pytest.raises(ValidationError):
        SendEmailRequest(account_id=_ACC, to=[], subject="", body_text="", kind="reply_all")


@pytest.mark.parametrize(("mode", "reads"), [("full", 0), ("short", 1), ("none", 1)])
async def test_sg5b_the_put_reads_the_row_only_when_the_kind_changes_the_form(
        mode: str, reads: int) -> None:
    """With the flag off or no row, ``reply_mode`` is ``full``. The PUT then
    runs the statements of main and no other. A kind of the request reads
    nothing in any mode."""
    db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
        fetchone=lambda: SimpleNamespace(draft_kind="reply"))))
    forms = sig.SignatureForms("", "", reply_mode=mode)
    req = drafting.DraftUpsertRequest(account_id="a", draft_id="d", body="Hi.")
    assert await drafting._put_sign_kind(db, req, forms) == ("reply" if reads else None)
    assert db.execute.await_count == reads
    named = req.model_copy(update={"kind": "new"})
    assert await drafting._put_sign_kind(db, named, forms) == "new"
    assert db.execute.await_count == reads


@pytest.mark.parametrize("mode", ["full", "short", "none"])
def test_sg5b_the_stored_draft_compare_drops_each_form(mode: str) -> None:
    """``_live_is_stored_draft`` and the chat record compare texts with
    ``_fold_own``. A draft that differs only by its form is the same draft, so
    a card draft that the send signed never reads as edited by the member."""
    forms = sig.SignatureForms(stored="", full=_FULL_TEXT, short=_SHORT_TEXT,
                               reply_mode=mode, rendered=True)
    bare = drafting._fold_own(forms, "Hi Ravi.")
    assert bare
    for form in (_FULL_TEXT, _SHORT_TEXT):
        assert drafting._fold_own(forms, f"Hi Ravi.\n\n{form}") == bare
    assert drafting._fold_own(forms, f"Hi Lee.\n\n{_SHORT_TEXT}") != bare


#: One table for the server and the composer. ``signature.test.ts`` reads it too.
_CASES = json.loads(
    (Path(__file__).resolve().parents[2] / "workbench" / "control_plane" / "src" / "app"
     / "email" / "lib" / "signatureCases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("row", _CASES, ids=[r["id"] for r in _CASES])
def test_sg5b_the_composer_opens_with_the_text_that_the_server_signs(
        monkeypatch: pytest.MonkeyPatch, row: dict) -> None:
    """``openingBody`` of the Email app must answer "is this signed?" as
    ``_signed_draft`` does. Else the box shows a second signature, or it hides
    one that the server adds."""
    old = tuple(row.get("earlier", ()))
    if "htmls" in row:
        # The resolver names these texts of the pasted signatures of the row.
        _flag(monkeypatch, "*")
        _pasted_flag(monkeypatch, "*")
        found = sig._with_earlier(sig.SignatureForms(row["pasted"], row["pasted"]),
                                  [{"html": h} for h in row["htmls"]]).earlier
        assert tuple(signature_text(f) for f in found) == old
    # The resolver gives a form of one line only when the renderer joined it.
    assert all("\n" in form or signature_render._SEP in form for form in old)
    boxes = {"pasted": sig.SignatureForms(row["pasted"], row["pasted"], earlier=old)}
    for mode in ("full", "short", "none"):
        boxes[mode] = sig.SignatureForms(
            "", row["full"], row["short"], mode, rendered=True, earlier=old)
    for name, forms in boxes.items():
        for kind, key in (("reply", "kept"), ("forward", "kept"), ("new", "fresh")):
            want = row["opens"].get(f"{name} {key}", row["text"])
            assert drafting._signed_draft(forms, row["text"], kind) == want, (name, key)
            assert drafting._signed_draft(forms, want, kind) == want, (name, key)


# ── 12. Task 6608: a name inside a sentence is not a signature ──────────────

_NAME = "Ravi Kumar"
_CARD = f"{_NAME}\nravi@example.com"
_CALL = f"{_NAME} will call you at five."
_WROTE = "On Mon, Lee wrote:\nHi."
#: A pasted name, and a layout whose compact form is only a name.
_NAME_BOXES = {
    "pasted": sig.SignatureForms(_NAME, _NAME),
    "pasted none": sig.SignatureForms(_NAME, _NAME, reply_mode="none"),
    **{mode: sig.SignatureForms("", _CARD, _NAME, mode, rendered=True)
       for mode in sig.REPLY_MODES},
}


@pytest.mark.parametrize("quote", ["", _WROTE], ids=["alone", "quote"])
@pytest.mark.parametrize("kind", ["new", "reply"])
@pytest.mark.parametrize("box", list(_NAME_BOXES))
def test_6608_a_sentence_goes_out_unchanged_with_one_signature(
        box: str, kind: str, quote: str) -> None:
    """The text and the HTML hold the sentence as the member wrote it, and one
    signature under it and above the quote. ``none`` gives a reply none."""
    forms = _NAME_BOXES[box]
    body = "\n\n".join(p for p in (_CALL, quote) if p)
    form = forms.for_body(kind, body)
    assert form == forms.of(kind)
    want = "\n\n".join(p for p in (_CALL, form, quote) if p)
    text_, html = build_signed_bodies(form, body, above_quote=forms.rendered)
    assert text_ == want
    if form:
        assert html == want.replace("\n", "<br>")
    # The next save, and a send of the signed text, add no second one.
    assert drafting._signed_draft(forms, text_, kind) == text_
    again = build_signed_bodies(forms.for_body(kind, text_), text_, above_quote=forms.rendered)
    assert again == (text_, html if form else None)
    # An HTML part of the caller gets the signature too.
    if form and not quote:
        assert build_signed_bodies(form, body, f"<p>{_CALL}</p>")[1] == (
            f"<p>{_CALL}</p><br><br>" + form.replace("\n", "<br>"))


@pytest.mark.parametrize("line", [
    f"Thanks, {_NAME}", f"Cheers {_NAME}", f"-- {_NAME}", f"{_NAME} (mobile)", f"{_NAME}.",
    f"{_NAME} Acme Ltd +91 98450 12345", f"{_NAME} \u0915\u0932", f"{_NAME} \u7530\u4e2d",
    f"{_NAME} \u01c5", f"{_NAME} ravi@example.com", f"{_NAME} www.example.com",
    f"{_NAME} contoso.com", f"{_NAME} mobile: +91 98450", f"{_NAME} tel:+91", f"{_NAME} m/98450",
    f"{_NAME} ravi@localhost", f"{_NAME} m +91 98", f"{_NAME} tel. +91 98",
    f"{_NAME} mobile : 98", f"{_NAME} m 98450 12345", f"{_NAME} t 020 7946 0000",
    f"{_NAME} t (020) 7946-0000", f"{_NAME} t 0.2.0.7.9.4", f"{_NAME} +91 98450 12345", f"{_NAME} 98450 12345", f"{_NAME}\t", f"{_NAME}\r",
    f"Please ask {_NAME}.",  # a named limit, as on main
    f"{_NAME}'s team will call.",  # a named limit, as on main
    f"{_NAME} Singh will call.",  # a named limit, as on main
])
def test_6608_a_signed_line_stays_signed(line: str) -> None:
    """Two signatures are worse than none, so each other match counts, also
    under a sentence that holds the name. The HTML swap takes that match."""
    for body in (f"Hi.\n\n{line}", f"{_CALL}\n\n{line}"):
        for box, forms in _NAME_BOXES.items():
            text_, html = build_signed_bodies(
                forms.for_body("new", body), body, above_quote=forms.rendered)
            assert text_ == body, box
            assert _CALL not in body or _CALL in (html or ""), box


def test_6608_a_form_of_two_lines_counts_before_a_word() -> None:
    body = "Hi.\n\nRavi Kumar\nAcme in Pune"
    forms = sig.SignatureForms("Ravi Kumar\nAcme", "Ravi Kumar\nAcme")
    assert drafting._signed_draft(forms, body, "new") == body


@pytest.mark.parametrize("rest", [
    "will.", "will...", "will, a.b", "will write to ravi@example.com", "from Contoso: Pune",
    "will\n@home", "calls\u00a0at 5:30", "will\r\nx.y", "will_.call you.",
    "has 3 questions", "will call at 5", "paid 12345 rupees", "will call +91 98450 12345",
    "will\n+91 98450 12345", "has 3 of 98450 parts",
])
def test_6608_only_the_next_word_can_be_a_contact_word(rest: str) -> None:
    """A dot at the end of a word is no inner dot, and a contact word later on
    the line, or on the next line, does not make the sentence a contact line."""
    for box in ("pasted", "full"):
        forms, body = _NAME_BOXES[box], f"{_NAME} {rest}"
        assert drafting._signed_draft(forms, body, "new") == f"{body}\n\n{forms.full}"
        html = f"<p>{body.replace(chr(10), '<br>')}</p>"
        assert sig.sign_html(_NAME, html) != html
    contact = f"<p>{_NAME} <a href='mailto:ravi@example.com'>ravi@example.com</a></p>"
    assert sig.sign_html(_NAME, contact) == contact
    contact = f"<p>{_NAME} m <a href='tel:+9198450'>98450&nbsp;12345</a></p>"
    assert sig.sign_html(_NAME, contact) == contact


def test_6608_a_live_text_and_a_reflowed_name_take_the_rule() -> None:
    """``spaced`` reads other white space in the name (task 6469)."""
    for forms in _NAME_BOXES.values():
        for name in (_NAME, "Ravi  Kumar"):
            body = f"{name} will call you.\n\n{name}"
            form = forms.for_body("new", body, spaced=True)
            assert build_signed_bodies(
                form, body, above_quote=forms.rendered, spaced=True)[0] == body
            alone = f"{name} will call you."
            assert drafting._signed_draft(forms, alone, "new", spaced=True) == (
                f"{alone}\n\n{forms.full}")
        # The name in the sentence hides no other spacing of the signature.
        mixed = f"{_CALL}\n\nRavi  Kumar"
        assert drafting._signed_draft(forms, mixed, "new", spaced=True) == mixed
        # A name on its own line of the quote does not sign the new text.
        quoted = f"{_WROTE}\nRavi  Kumar"
        assert drafting._signed_draft(
            forms, f"Ravi  Kumar will call.\n\n{quoted}", "new", spaced=True) == (
            f"Ravi  Kumar will call.\n\n{forms.full}\n\n{quoted}")


def test_6608_the_html_of_a_gmail_draft_takes_the_rule() -> None:
    """``sign_html`` keeps the HTML of a Gmail draft, and a name in a sentence
    does not sign it. The text half of the same mail is signed."""
    for signature in (_NAME, f"<b>{_NAME}</b>"):
        for html in (f"<div>{_CALL}</div>", f"<p><b>{_NAME}</b>&nbsp;will call.</p>"):
            signed = sig.sign_html(signature, html)
            assert signed == f"{html}<br><br>{sig.signature_html(signature)}"
            assert sig.sign_html(signature, signed) == signed
        for html in (f"<div>Thanks, {_NAME}</div>", f"<div>{_CALL}</div><div>{_NAME}</div>",
                     f"<div>{_NAME}</div><div>Acme</div>", f"<p>{_NAME} (mobile)</p>"):
            assert sig.sign_html(signature, html) == html
    # The start of a block and a table cell end the line, as a reader sees it.
    for html in (f"<div>Thanks,<br>{_NAME} <div>founder, Acme</div></div>",
                 f"<table><tr><td>{_NAME}</td> <td>sales lead</td></tr></table>",
                 f"<table><tr><th>{_NAME}</th> <TD style='x'>sales lead</TD></tr></table>",
                 # No block closes after the name here, so only the next tag ends the line.
                 f"<table><caption>{_NAME}</caption> <th>sales lead</th></table>",
                 f"<table><caption>{_NAME}</caption> <TD>sales lead</TD></table>",
                 f"<div>{_NAME} <DIV>founder</DIV></div>",
                 f"<div>{_NAME} <p>founder</p></div>", f"<div>{_NAME} <hr/>founder</div>"):
        assert sig.sign_html(_NAME, html) == html
    for html in (f"<div>{_NAME} <b>will</b> call.</div>", f"<div>{_NAME} <time>today</time></div>"):
        assert sig.sign_html(_NAME, html) != html
    # A picture has no text, and a form of two lines counts as before.
    logo = '<img src="https://example.com/l.png">'
    assert sig.sign_html(logo, f"<p>Hi {logo} there</p>") == f"<p>Hi {logo} there</p>"
    assert sig.sign_html(f"{_NAME}<br>Acme", f"<p>{_NAME}<br>Acme India</p>") == (
        f"<p>{_NAME}<br>Acme India</p>")


def test_6608_a_strip_leaves_the_sentence_and_takes_the_signature() -> None:
    """The AI bar, the learning and the compare of drafts read the words of the
    member. A signed and an unsigned copy of one draft fold the same."""
    signed = f"{_CALL}\n\n{_NAME}"
    assert sig.strip_signature_text(_NAME, signed) == _CALL
    assert sig.strip_signature_text(_NAME, _CALL) == _CALL
    for forms in _NAME_BOXES.values():
        assert drafting._fold_own(forms, signed) == drafting._fold_own(forms, _CALL)
        # Another text of the member stays another text. Main read these two as
        # one, because it took the name of the sentence out.
        gone = f"will call you at five.\n\n{_NAME}"
        assert drafting._fold_own(forms, gone) != drafting._fold_own(forms, _CALL)


def test_6608_only_a_compare_folds_the_white_space_first() -> None:
    """A seal of main does not find a form that a line end splits. A digest
    that did would refuse the old card."""
    split = "Please ask Ravi\nKumar."
    assert drafting._fold_draft(_NAME, split) == "please ask ."
    assert drafting._fold_draft(_NAME, split, seal=True) == "please ask ravi kumar."


def test_6661_a_compare_leaves_a_form_of_two_lines_in_the_text() -> None:
    """The compare squashes a form of one line only. A form of two lines,
    squashed, would take the same words out of a sentence of the member."""
    forms = sig.SignatureForms("Ravi Kumar\nAcme", "Ravi Kumar\nAcme")
    assert drafting._fold_own(forms, "Please ask Ravi Kumar Acme.") == (
        "please ask ravi kumar acme.")
    assert drafting._fold_own(forms, "Hi.\n\nRavi Kumar\nAcme") == "hi."


@pytest.mark.parametrize("sentence", ["so {} will call you at five.", "{} will call you."])
def test_6608_a_wrapped_copy_of_a_draft_folds_the_same(sentence: str) -> None:
    """The live HTML of Outlook wraps a line straight after the name."""
    flat, wrapped = sentence.format(_NAME), sentence.format(f"{_NAME}\n").replace("\n ", "\n")
    for forms in _NAME_BOXES.values():
        folds = {drafting._fold_own(forms, f"Hi,\n\n{text_}{end}")
                 for text_ in (flat, wrapped, sentence.format("Ravi\nKumar"))
                 for end in ("", f"\n\n{_NAME}")}
        assert folds == {f"hi, {flat.lower()}"}


async def test_6608_draft_with_ai_gives_a_sentence_the_full_form(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a seal counts the name in a sentence. The step of "Draft with AI"
    takes the form of new mail for it, and the strip keeps each word."""
    forms = _NAME_BOXES["short"]

    async def _about(*_a: Any, **_k: Any) -> Any:
        return "", forms

    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(drafting, "_load_assistant_about", _about)
    monkeypatch.setattr(drafting, "_assert_account_owner", _nothing)
    monkeypatch.setattr(drafting, "_emit_activity", _nothing)
    for body, want in ((_CALL, _CARD), (f"{_CALL}\n\n{_NAME}", _NAME)):
        req = drafting.ComposeAssistRequest(account_id=_ACC, body=body)
        step = drafting._ComposeStep(req)
        await step.block_1(_Db(), req, _ME.email, None)
        assert step.signature == want
        assert sig.strip_signature_text(step.signature, body) == _CALL


def test_6608_only_a_small_letter_after_the_name_differs_from_main() -> None:
    """A random compare of the pasted form with the frozen code of main."""
    import random
    import re

    rnd = random.Random(6608)
    parts = [_NAME, _NAME, f"{_NAME} calls", f"{_NAME} calls", "will", "will.", "\u00e9vite",
             " ravi@example.com", " contoso.com", " tel:", " and/or", " m +91",
             " m 98450 12345", " has 3",
             "Acme", "\u0915\u0932", "Thanks,", "Cheers", " ", " ", "\u00a0", "\n", "\n\n",
             "\r\n", ".", "(mobile)", "98450", "--", "\n\n> ", f"\n\n{_WROTE}\n"]
    forms, differ = _NAME_BOXES["pasted"], 0
    for _ in range(6000):
        body = "".join(rnd.choice(parts) for _ in range(rnd.randint(1, 9)))
        main = _main_build_signed_bodies(_NAME, body)
        now = build_signed_bodies(forms.for_body("reply", body), body)
        assert drafting._signed_draft(forms, now[0], "reply") == now[0], body
        if now == main:
            continue
        differ += 1
        goes_on = (r"[ \u00a0]+(?=[a-z\u00e9])"
                   r"(?![^ \u00a0\r\n]*(?:[@:/]|[^\W_]\.[^\W_]))"
                   r"(?![^ \u00a0\r\n]+[ \u00a0]+(?:[+:]|\(?\d(?:[ \u00a0.()-]*\d){5}))")
        assert re.search(_NAME + goes_on, body), body
        if now[0] != body:  # signed now: no match of the form counted
            assert not re.search(f"{_NAME}(?!{goes_on})", body), body
    assert differ > 100


#: Digests that main (``ee325eb1d6``) gave, one for each text. ``draft_text_seal``
#: gave the same one for a pasted name and for the layout in each mode.
_NAME_SEALS = {
    _CALL: "dc015c75b0c95223ccf74b633a1d04c6475f941d00b0156ca5347d3b5630e53d",
    f"{_CALL}\n\n{_NAME}": "e66ca37704c7bb86ea8826df57c0bddb8c6d4e432fb9ee969e7c70a4a8b2722f",
    f"{_CALL}\n\n{_WROTE}": "16d7ab2a881bef57e3d0f2843391abc6acc4e57cdd76f53827d55ac51c2d14ee",
}


@pytest.mark.parametrize("box", list(_NAME_BOXES))
@pytest.mark.parametrize("body", list(_NAME_SEALS), ids=["sentence", "signed", "quote"])
async def test_6608_a_card_of_main_sends_the_approved_words_and_one_signature(
        monkeypatch: pytest.MonkeyPatch, body: str, box: str) -> None:
    """The digest of a card or a schedule from before the release does not
    change. The approved words go whole, and an unsigned text gets the
    signature that each unsigned draft gets."""
    _flag(monkeypatch, "*")
    forms, digest = _NAME_BOXES[box], _NAME_SEALS[body]

    async def _forms(*_a: Any, **_k: Any) -> sig.SignatureForms:
        return forms

    monkeypatch.setattr(drafting, "_account_forms", _forms)
    monkeypatch.setattr(drafting, "signature_forms", _forms)
    monkeypatch.setattr(sig, "signature_forms", _forms)
    assert await _seal(monkeypatch, _Db(), body) == digest
    sent = await _send_draft(monkeypatch, _Db(), body, kind="new", expect=drafting.DraftExpect(
        to=["kim@client.test"], text_digest=digest))
    assert sent["sent"] == "pm-d"
    assert sent["body_text"] == drafting._signed_draft(forms, body, "new")
    assert sent["body_text"].startswith(_CALL)
    assert sent["body_html"].startswith(f"{_CALL}<br><br>{_NAME}")
    with pytest.raises(HTTPException) as caught:
        await _send_draft(monkeypatch, _Db(), body.replace("five", "six"), kind="new",
                          expect=drafting.DraftExpect(to=["kim@client.test"],
                                                      text_digest=digest))
    assert caught.value.status_code == 409


async def test_6608_the_send_route_signs_a_sentence_that_holds_the_name(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """``POST /email/send`` with a pasted name, for new mail and for a reply."""
    for reply_to in (None, "m-1"):
        sent = await _send(monkeypatch, _Db(_NAME), _CALL, reply_to)
        assert sent["body_text"] == f"{_CALL}\n\n{_NAME}"
        assert sent["body_html"] == f"{_CALL}<br><br>{_NAME}"


# ── 13. SG-3d: a text from before an edit of the signature ──────────────────

_OLD = {"layout": "classic", "fields": _FIELDS}
_NEW = {**_FIELDS, "title": "Director"}
_OLD_HTML = signature_render.render("classic", _FIELDS)[0]
_OLD_FULL, _OLD_SHORT = (signature_text(signature_render.render(x, _FIELDS)[0])
                         for x in ("classic", "compact"))
_NEW_FULL = signature_text(signature_render.render("classic", _NEW)[0])


#: A pasted signature with the text of ``_OLD_FULL``.
_PASTED = ('<table><tr><td><b>Jane Doe</b></td></tr><tr><td>Head of Sales</td></tr><tr><td>'
           'Acme Works</td></tr><tr><td><a href="tel:+919845012345">+91 98450 12345</a></td></tr>'
           '</table><img src="https://img.acme.test/logo.png" alt="">')


def _pasted_flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "email_signature_earlier_custom_orgs", value,
                        raising=False)


def _edited(reply_mode: str = "full", mode: str = "template", **over: Any) -> SimpleNamespace:
    row = _template(reply_mode, fields=_NEW, mode=mode)
    row.earlier_renders = [_OLD]
    for key, value in over.items():
        setattr(row, key, value)
    return row


async def _forms(monkeypatch: pytest.MonkeyPatch, row: Any, stored: str = "") -> sig.SignatureForms:
    _flag(monkeypatch, "*")
    return await sig.signature_forms(_Db(stored, row), _ACC)


@pytest.mark.parametrize("old", [_OLD_FULL, _OLD_SHORT], ids=["full", "short"])
@pytest.mark.parametrize("kind", sig.SIGNATURE_KINDS)
@pytest.mark.parametrize("row", [_edited(), _edited("short"), _edited("none"),
                                 _edited(mode="custom"), _edited("none", mode="custom")],
                         ids=["full", "short", "none", "custom", "custom-none"])
async def test_sg3d_a_send_keeps_the_old_signature_and_adds_none(
        monkeypatch: pytest.MonkeyPatch, row: Any, kind: str, old: str) -> None:
    """The recipient gets the text that the window shows, once, and its own
    HTML once, above the quote."""
    _flag(monkeypatch, "*")
    body = f"Hi Kim.\n\n{old}\n\nOn Mon, Kim wrote:\n> Hi."
    sent = await _send(monkeypatch, _Db("<p>Jane, by hand</p>", row), body, None, kind)
    assert sent["body_text"] == body
    assert sent["body_html"].count('role="presentation"') == 1
    assert "Director" not in sent["body_html"] and "by hand" not in sent["body_html"]
    assert sent["body_html"].index('role="presentation"') < sent["body_html"].index("Kim wrote")
    # A Markdown mail of the chat holds no quote.
    signed = f"Hi Kim.\n\n{old}"
    forms = await _forms(monkeypatch, row)
    held = forms.for_body(kind, signed, quoted_thread=False)
    assert signature_text(held) == old
    assert build_signed_bodies(held, signed, None, quoted_thread=False,
                               above_quote=forms.rendered)[0] == signed


_HEADER = "Von: Jane\nGesendet: Montag\nAn: Kim\nBetreff: Angebot"
#: What a mail client can put above a quote with no ``>`` marks.
_QUOTE_HEADERS = {
    "german": _HEADER,
    "german-three-lines": "Von: Jane\nGesendet: Montag\nBetreff: Angebot",
    "greek": "\u0391\u03c0\u03cc: Jane\n\u03a0\u03c1\u03bf\u03c2: Kim",
    "hindi": "\u092a\u094d\u0930\u0947\u0937\u0915: Jane\n\u0935\u093f\u0937\u092f: Quote",
    "arabic": "\u200f\u0645\u0646: Jane\n\u200f\u0625\u0644\u0649: Kim",
    "hebrew": "\u05de\u05d0\u05ea: Jane\n\u05d0\u05dc: Kim",
    "vietnamese": "T\u1eeb: Jane\n\u0110\u1ebfn: Kim",
    "indonesian": "Dari: Jane\nKepada: Kim",
    "romanian": "De la: Jane\nC\u0103tre: Kim",
    "ukrainian": "\u0412\u0456\u0434: Jane\n\u041a\u043e\u043c\u0443: Kim",
    "wide-colons": "\u5bc4\u4ef6\u4eba\uff1aJane\n\u4e3b\u65e8\uff1aQuote",
    "bold": "*Von:* Jane\n*An:* Kim",
    "long-label": "The person who sent this mail to you on that day: Jane\nThe day it went out: Monday",
    "no-space": "Von:Jane\nAn:Kim",
    "blank-lines": "Von: Jane\n\nAn: Kim",
    "wrapped-address": "Von: Jane\n <jane@acme.test>\nGesendet: Montag\nAn: Kim",
    "french": "Le lun. 3 mars 2026, Jane a \u00e9crit\u00a0:",
    "german-wrote": "Am 3. M\u00e4rz 2026 schrieb Jane <jane@acme.test>:",
    "wrapped-wrote": "Am 3. M\u00e4rz 2026 um 10:00 Uhr schrieb Jane\nvon Acme Works:",
    "address-only": "Jane <jane@acme.test> a \u00e9crit :",
    "arabic-digits": "\u0643\u062a\u0628\u062a Jane \u0641\u064a \u0663 \u0645\u0627\u0631\u0633:",
    "divider": "-----Mensaje original-----",
    "stars": "***** Mensaje original *****",
    "spaced-stars": "* * *",
    # A mark of direction stands after the colon, and no digit is ASCII.
    "hebrew-mark": "\u202b\u05d1-3 \u05de\u05d0\u05ea \u202aJane\u202c:\u202c",
    "left-to-right-mark": "3 mars 2026 skrev Jane:\u200e",
    "wrapped-two-times": ("Am Montag, dem 1. Dezember 2026,\nhat der sehr geehrte Herr Jane Doe\n"
                          "folgendes geschrieben:"),
    # No colon at the end: an address, or three numbers close together.
    "khmer": "\u1793\u17c5 1 2026 Jane <jane@acme.test> \u1794\u17b6\u1793\u179f\u179a\u179f\u17c1\u179a\u17d6",
    "address-no-colon": "On Mon, Jane <jane@acme.test> wrote",
    "one-label-address": "De: Jane <jane@acme.test>",
    "groupwise": ">>> Jane Doe 01/12/2026 10:00 >>>",
    "three-lines": "Jane Doe, 1 Dec\n\nto me\n10:30 AM",
    "gmail-web": "Jane Doe\nTue, Dec 1, 10:30 AM (3 days ago)\nto me",
    "outlook-web": "Jane Doe\nTue 12/1 10:30 AM",
    "short-year": "Jane Doe, 1 Dec 26 10:30",
    "japanese": "2026\u5e7412\u67081\u65e5 10\u664230\u5206 Jane Doe",
    "korean": "2026\ub144 12\uc6d4 1\uc77c \uc624\ud6c4 3\uc2dc 30\ubd84, Jane",
    "hour-only": "Jane Doe, 1 Dec 2026 10 AM",
    "no-clock-mark": "Jane Doe, 1 Dec 2026 1030 hrs",
    "french-hour": "Jane Doe, 1 d\u00e9cembre \u00e0 10 h 30",
    "thai-year": "Jane Doe 1 \u0e18\u0e31\u0e19\u0e27\u0e32\u0e04\u0e21 2569 10:30",
    "slashes": "Jane, 12/1/2026 9 AM",
    # The price: these are no header, and the old form does not count either.
    "price-order": "Order 12 is 4 chairs and 2 tables.",
    "price-date": "It was 1.12.2026.",
    "price-phone": "Call +91 98450 12345.",
    "arabic-date-and-clock": (
        "\u0661 \u062f\u064a\u0633\u0645\u0628\u0631 \u0662\u0660\u0662\u0666 "
        "\u0661\u0660:\u0663\u0660 Jane"),
    "hindi-date-and-clock": "Jane \u0966\u0967/\u0967\u0968/\u0968\u0966\u0968\u096c \u0967\u0966:\u0969\u0966",
}
#: Lines that look like a header and are none, or hold a part of a sign.
_NO_HEADERS = ["Call at 10:30.", "We start on 3 March 2026.", "Ask @kim.",
               "10:30 is late.\nYes.\nWell,\nit is 2026.",
               "We met at 10.\nYes.\nWell,\nI wrote this:", "On 3 March\n\nI wrote this:",
               "--", "* one\n* two", "**Good news**, all is well."]


@pytest.mark.parametrize("body", [
    "Hi.",
    f"Hi.\n\nOn Mon, Jane wrote:\n> Hallo.\n> {_OLD_SHORT}",
    f"Hi.\n\nOn Mon, Jane wrote:\n{_OLD_FULL}",
    f"---------- Forwarded message ----------\nFrom: Jane\n\nHi.\n\n{_OLD_FULL}",
    f"I wrote this:\n\n{_OLD_FULL}\n\nDoes it still hold?",
    f"I wrote {_OLD_FULL}",
    f"Thanks,\n{_OLD_FULL}",
    f"> {_OLD_SHORT}\n\nYes.",
    f"Yes\ufeff.\n\n{_OLD_FULL}",
    *(f"My reply.\n\n{header}\n\nOld words.\n\n{_OLD_FULL}"
      for header in _QUOTE_HEADERS.values()),
], ids=["none", "in-quote", "bare-quote", "forward", "words-after", "in-a-line",
        "no-blank-line", "quoted-line", "odd-space", *_QUOTE_HEADERS])
@pytest.mark.parametrize("mode", ["template", "custom"])
async def test_sg3d_a_wrong_match_never_drops_the_signature_of_now(
        monkeypatch: pytest.MonkeyPatch, mode: str, body: str) -> None:
    """In doubt an old form does not count. The mail then goes as before SG-3d.
    A draft that holds an address, or three numbers close together, is such a
    doubt. That is the price."""
    _flag(monkeypatch, "*")
    db = _Db("Jane, by hand", _edited(mode=mode))
    sent = await _send(monkeypatch, db, body, None)
    now = _NEW_FULL if mode == "template" else "Jane, by hand"
    assert sent["body_text"].count(now) == 1
    before = await _send(monkeypatch, _Db("Jane, by hand", _edited(
        mode=mode, earlier_renders=None)), body, None)
    assert (sent["body_text"], sent["body_html"]) == (before["body_text"], before["body_html"])


def test_sg3d_the_digits_of_each_script_are_numbers() -> None:
    zeros = "0\u0660\u06f0\u0966\u09e6\u0a66\u0ae6\u0b66\u0be6\u0c66\u0ce6\u0d66\u0e50\u0ed0\u0f20\u1040\u17e0\uff10"
    for zero in map(ord, zeros):
        for n in range(8):
            assert sig._can_hold_a_quote(" ".join(chr(zero + n + k) for k in range(3))), hex(zero)
        assert not sig._can_hold_a_quote(f"{chr(zero)}{chr(zero + 1)} {chr(zero + 9)}")


@pytest.mark.parametrize("fields", [
    {"name": "Ravi Kumar"},
    # The full form has more lines, and the compact form is only the name.
    {"name": "Ravi Kumar", "email": "ravi@acme.test", "website": "https://acme.test"},
], ids=["name", "name-email-website"])
async def test_sg3d_a_form_with_only_a_name_never_counts(
        monkeypatch: pytest.MonkeyPatch, fields: dict[str, str]) -> None:
    """A member ends a text with a name too, so a name is no sure signature.
    The cost: an old draft with only that name gets the new signature under it."""
    row = _edited(earlier_renders=[{"layout": "classic", "fields": fields}])
    forms = await _forms(monkeypatch, row)
    assert all("\n" in signature_text(f) for f in forms.earlier)
    assert len(forms.earlier) == len(fields) // 3
    for body in ("Thanks,\nRavi Kumar", "The man to ask is\nRavi Kumar", "Hi.\n\nRavi Kumar",
                 "Attendees:\nAsha Rao\nRavi Kumar", "Please ask Ravi Kumar",
                 "Thanks, Ravi Kumar", "Ravi Kumar will call.", "Ravi Kumar\nLee Park"):
        assert drafting._signed_draft(forms, body, "new") == f"{body}\n\n{_NEW_FULL}"
        assert not sig.html_holds_a_form(forms, f"<div>{body.replace(chr(10), '<br>')}</div>")


_TWO = {"name": "Ravi Kumar", "title": "Lead"}


@pytest.mark.parametrize("fields", [_TWO, _FIELDS], ids=["two", "four"])
@pytest.mark.parametrize("kind", ["reply", "forward"])
@pytest.mark.parametrize("mode", ["template", "custom"])
async def test_sg3d_a_compact_form_of_two_fields_counts(
        monkeypatch: pytest.MonkeyPatch, mode: str, kind: str, fields: dict[str, str]) -> None:
    """The renderer put its separator between the fields, so no member types
    that line by accident. Each other condition holds for it too."""
    old = {"layout": "classic", "fields": fields}
    form, short = signature_render.render("compact", fields)
    forms = await _forms(monkeypatch, _edited("short", mode=mode, earlier_renders=[old]),
                         "Jane, by hand")
    assert "\n" not in short and short in [signature_text(f) for f in forms.earlier]
    for tail in ("", "\n\nOn Mon, Kim wrote:\n> Hi."):
        body = f"Hi.\n\n{short}{tail}"
        held = forms.for_body(kind, body)
        text_, html = build_signed_bodies(held, body, None, above_quote=forms.rendered)
        assert (text_, html.count(form)) == (body, 1)
        assert strip_signature_text(held, body) == f"Hi.{tail}"
        assert signature_text(forms.for_body(kind, body, spaced=True)) == short
    assert sig.html_holds_a_form(forms, f"Hi.<br><br>{form}")
    now = signature_text(forms.of(kind))
    for body in (f"Thanks,\n{short}", f"Ask {short}", f"{short} will call.", f"Hi.\n\n{short}\n\nPS",
                 f"{_HEADER}\n\nHi.\n\n{short}", f"Yes\ufeff.\n\n{short}"):
        assert drafting._signed_draft(forms, body, kind) == f"{body}\n\n{now}"


@pytest.mark.parametrize("layout", ["classic", "compact", "minimal"])
async def test_sg3d_a_name_that_holds_the_separator_is_one_field(
        monkeypatch: pytest.MonkeyPatch, layout: str) -> None:
    name = f"Ravi{signature_render._SEP}Kumar"
    forms = await _forms(monkeypatch, _edited(
        earlier_renders=[{"layout": layout, "fields": {"name": name}}]))
    assert forms.earlier == ()
    assert drafting._signed_draft(forms, f"Hi.\n\n{name}", "new") == (
        f"Hi.\n\n{name}\n\n{_NEW_FULL}")


def test_sg3d_the_renderer_says_where_it_joined_two_values(monkeypatch: pytest.MonkeyPatch) -> None:
    joins = signature_render.joins_values
    assert joins("compact", _TWO) and not joins("compact", {"name": "Ravi", "email": "a@b.test"})
    assert joins("classic", {"phone": "+91 98450 12345", "email": "a@b.test"})
    assert not joins("classic", _TWO) and joins("minimal", {"title": "Lead", "company": "Contoso"})
    # A later line with one value changes nothing.
    assert joins("classic", {"phone": "+91 98450 12345", "email": "a@b.test", "website": "b.test"})
    # A value that goes out for the size limit joins nothing.
    links = {"name": "Ravi", "links": [{"label": x, "url": f"https://{x}.test"} for x in "ab"]}
    assert joins("classic", links)
    monkeypatch.setattr(signature_render, "MAX_HTML_BYTES",
                        len(signature_render.render("classic", {"name": "Ravi"})[0]))
    assert signature_render.render("classic", links)[1] == "Ravi"
    assert not joins("classic", links)


async def test_sg3d_an_attribution_above_the_last_quote_block_is_a_part_of_it(
        monkeypatch: pytest.MonkeyPatch) -> None:
    forms = await _forms(monkeypatch, _edited())
    for line in ("Le lun. 3 mars 2026, Kim a \u00e9crit :",
                 "Am 3. M\u00e4rz 2026 schrieb Kim\nvon Acme:",
                 "Am Montag, dem 1.\nhat Kim <kim@acme.test>\ngeschrieben:",
                 "\u200f\u0663 \u0645\u0627\u0631\u0633 Kim:\u200f"):
        # The marks go for the test of a line, and not from the count of the text.
        for word in ("Yes.", "Yes." + "\u200e" * 9):
            body = f"{word}\n\n{_OLD_FULL}\n\n{line}\n> Hi."
            assert drafting._signed_draft(forms, body, "reply") == body
        # The digits of the attribution stand in the signature: a doubt.
        glued = f"Yes.\n\n{_OLD_FULL}\nKim a \u00e9crit :\n> Hi."
        assert _NEW_FULL in drafting._signed_draft(forms, glued, "reply")


async def test_sg3d_the_last_copy_is_the_signature(monkeypatch: pytest.MonkeyPatch) -> None:
    """The HTML swap and the strips take the copy that ends the new text."""
    # A phone number in the first copy is a sign of a quote, so it has none.
    fields = {k: _FIELDS[k] for k in ("name", "title", "company")}
    earlier = [{"layout": "classic", "fields": fields}]
    old = signature_render.render("classic", fields)[1]
    for row, stored in ((_edited(earlier_renders=earlier), ""),
                        (_edited(mode="custom", earlier_renders=earlier), "Jane, by hand")):
        forms = await _forms(monkeypatch, row, stored)
        body = f"I wrote last week:\n\n{old}\n\nIt still holds.\n\n{old}"
        held = forms.for_body("new", body)
        text_, html = build_signed_bodies(held, body, None, above_quote=forms.rendered)
        assert text_ == body
        assert html.count('role="presentation"') == 1
        assert html.index("It still holds") < html.index('role="presentation"')
        assert strip_signature_text(held, body) == (
            f"I wrote last week:\n\n{old}\n\nIt still holds.")
        assert drafting.held_form(forms, body) == held


@pytest.mark.parametrize("layout", ["classic", "compact"])
async def test_sg3d_each_writer_puts_a_blank_line_above_the_signature(
        monkeypatch: pytest.MonkeyPatch, layout: str) -> None:
    """The rule asks for that line, so a draft of each writer counts. The text
    can come back from Gmail or Outlook as HTML."""
    old = signature_render.render(layout, _FIELDS)[0]
    before = sig.SignatureForms("", old, rendered=True)
    after = await _forms(monkeypatch, _edited())
    quote = "On Mon, Kim wrote:\n> Hi."
    for new in ("Hi Kim.", "Hi Kim.\nYes.\n", "Hi Kim.\n\n\n", ""):
        for tail in ("", quote):
            body = "\n\n".join(p for p in (new, tail) if p)
            for kind in sig.SIGNATURE_KINDS:
                text_ = drafting._signed_draft(before, body, kind)
                assert drafting._signed_draft(after, text_, kind) == text_
            # The note of a forward, a send, and the HTML that a provider keeps.
            text_, html = build_signed_bodies(old, body, None, above_quote=True)
            assert drafting._signed_draft(after, text_, "forward") == text_
            exchange = '<div class="PlainText">' + text_.replace("\n", "<br>\n") + "</div>"
            for live in (html, exchange):
                read = draft_body.live_html_text(live)
                assert signature_text(after.for_body("reply", read, spaced=True)) == (
                    signature_text(old))
            if not tail:
                assert sig.html_holds_a_form(after, html)


def _sg3d_texts() -> Iterator[tuple[str, str]]:
    """Texts from parts that a mail can hold, in many orders. The second value
    is the old form when it ends the new text under a blank line and no sign of a quote header is above, or
    ``""``. A first copy of the old form holds a phone number of three groups,
    and that is a sign too."""
    plain = ["", "Hi.", "Thanks,", "I wrote last week:", "> Hi.", _OLD_FULL,
             _OLD_SHORT, "Ravi Kumar", "On Mon, Kim wrote:\n> Hi.", *_NO_HEADERS]
    quotes = ["", "On Mon, Kim wrote:\n> Hi.", f"On Mon, Kim wrote:\n{_OLD_FULL}",
              f"{_HEADER}\n\nHi.\n\n{_OLD_SHORT}"]
    for first, second, form, gap, last in itertools.product(
            [*plain, *_QUOTE_HEADERS.values()], ["", "Old words."],
            [_OLD_FULL, _OLD_SHORT, "Ravi Kumar"], ["\n\n", "\n", " "],
            [*quotes, "Still true?", "PS: yes."]):
        start = "\n\n".join(p for p in (first, second) if p)
        body = "\n\n".join(p for p in (start + gap + form, last) if p)
        yield body, form if (
            form in (_OLD_FULL, _OLD_SHORT) and last in quotes and first in plain
            and first not in (_OLD_FULL, _OLD_SHORT) and (gap == "\n\n" or not start)) else ""


@pytest.mark.parametrize("kind", ["new", "reply"])
@pytest.mark.parametrize("mode", ["template", "custom"])
@pytest.mark.parametrize("pasted", [False, True], ids=["layout", "pasted"])
async def test_sg3d_a_text_that_main_signs_is_signed_or_ends_with_the_old_form(
        monkeypatch: pytest.MonkeyPatch, mode: str, kind: str, pasted: bool) -> None:
    """The forms with no earlier one sign as main. A pasted old form (SG-3e)
    has one text, and a pasted name never counts."""
    _pasted_flag(monkeypatch, "*")
    old = [_OLD, {"layout": "classic", "fields": {"name": "Ravi Kumar"}}]
    if pasted:
        # The last one is a part of some texts, and it holds no contact fact.
        old = [{"html": _PASTED}, {"html": "Old words.<br><br>Ravi Kumar"}, {"html": _OLD_SHORT}]
    head = await _forms(monkeypatch, _edited(mode=mode, earlier_renders=old), "Jane, by hand")
    main, kept = replace(head, earlier=()), 0
    for body, shows_the_old_form in _sg3d_texts():
        want = drafting._signed_draft(main, body, kind)
        got = drafting._signed_draft(head, body, kind)
        if pasted and shows_the_old_form != _OLD_FULL:
            assert got == want, body
        elif got != want:
            assert got == body and shows_the_old_form, body
            kept += 1
        else:
            # No plain draft pays for the doubts.
            assert not shows_the_old_form or want == body, body
    assert kept > 50


async def test_sg3d_a_form_of_now_wins_unless_it_is_a_part_of_the_old_one(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # The member took lines away, so the text of now starts the old text.
    part = {k: _FIELDS[k] for k in ("name", "title")}
    forms = await _forms(monkeypatch, _edited(fields=part))
    body = f"Hi.\n\n{_OLD_FULL}"
    assert signature_text(forms.full) in _OLD_FULL
    assert forms.for_body("new", body) == _OLD_HTML
    # Each other text of now stays the one that counts.
    forms = await _forms(monkeypatch, _edited())
    both = f"Hi.\n\n{_NEW_FULL}\n\n{_OLD_FULL}"
    assert signature_text(forms.for_body("new", both)) == _NEW_FULL


async def test_sg3d_the_readers_of_a_text_know_the_old_signature(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The strips, the seals and the HTML of a Gmail draft."""
    forms = await _forms(monkeypatch, _edited())
    signed = f"Hi.\n\n{_OLD_FULL}"
    for seal in (True, False):
        assert drafting._fold_draft(
            drafting.held_form(forms, signed, seal=seal), signed, seal=seal) == drafting._fold_draft(
                "", "Hi.", seal=seal)
    # The live text of Outlook has a blank line inside the signature. Only a
    # live read looks for the words, as with a form of now.
    wide = f"Hi.\n\n{_OLD_FULL.replace(chr(10), chr(10) * 2)}"
    assert forms.for_body("new", wide) == forms.full
    assert signature_text(forms.for_body("new", wide, spaced=True)) == _OLD_FULL
    held = forms.for_body("new", wide, spaced=True)
    assert build_signed_bodies(held, wide, None, above_quote=forms.rendered,
                               spaced=True)[0] == wide
    assert strip_signature_text(held, wide, spaced=True) == "Hi."
    # Gmail wrote the text part again, and its HTML still holds the old form.
    assert sig.html_holds_a_form(forms, f"<div>Hi.</div><br>{_OLD_HTML}")
    quote = f'<div class="gmail_quote">On Mon, Jane wrote:{_OLD_HTML}</div>'
    for html in ("<div>Hi.</div>", f"<div>Hi.</div>{quote}",
                 f"<div>I wrote:</div><br>{_OLD_HTML}<div>Still true?</div>",
                 f"<div>Hi.</div>{_OLD_HTML}",
                 f"<div>Von: Jane</div><div>An: Kim</div><br>{_OLD_HTML}",
                 f"<p>Von: Jane<div>An: Kim</div></p><br>{_OLD_HTML}"):
        assert not sig.html_holds_a_form(forms, html)


async def test_sg3d_the_old_form_in_a_quote_never_takes_the_html(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A ``custom`` mailbox now, and a live text of Outlook. The new text holds
    the old form with other line ends, and the quote holds its exact bytes."""
    forms = await _forms(monkeypatch, _edited(mode="custom"), "Jane, by hand")
    wide = _OLD_FULL.replace("\n", "\n\n")
    body = f"Hi.\n\n{wide}\n\nOn Mon, Jane wrote:\n{_OLD_FULL}"
    held = forms.for_body("new", body, spaced=True)
    assert signature_text(held) == _OLD_FULL
    text_, html = build_signed_bodies(
        held, body, None, above_quote=forms.rendered, spaced=True)
    assert text_ == body
    assert html.index('role="presentation"') < html.index("Jane wrote")


async def test_sg3d_the_forms_of_a_row(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both forms of each entry, the longest first, and none that is of now.
    A list that does not read gives none, so a send never fails on it."""
    forms = await _forms(monkeypatch, _edited())
    assert [signature_text(f) for f in forms.earlier] == sorted(
        (_OLD_FULL, _OLD_SHORT), key=len, reverse=True)
    more = {"layout": "minimal", "fields": {**_FIELDS, "company": "Contoso Limited"}}
    two = await _forms(monkeypatch, _edited(earlier_renders=[_OLD, more]))
    seen = [signature_text(f) for f in two.earlier]
    assert len(seen) == 4 and seen == sorted(seen, key=len, reverse=True)
    assert not set(forms.earlier) & set(forms.held())
    as_text = await _forms(monkeypatch, _edited(earlier_renders=json.dumps([_OLD])))
    assert as_text == forms
    for bad in (None, [], "x", {}, ["x"], [{"layout": "gone", "fields": {}}],
                [{"html": "<p>x</p>"}], [{"layout": "classic", "fields": {}}],
                [{"layout": "classic", "fields": _NEW}]):
        assert (await _forms(monkeypatch, _edited(earlier_renders=bad))).earlier == ()
    # The mode ``custom`` keeps the signature that the member pasted.
    custom = await _forms(monkeypatch, _edited(mode="custom"), "Jane, by hand")
    assert (custom.full, custom.rendered) == ("Jane, by hand", False)
    assert custom.earlier == forms.earlier


async def test_sg3d_with_the_flag_off_and_with_no_row_nothing_changes(
        monkeypatch: pytest.MonkeyPatch) -> None:
    body = f"Hi.\n\n{_OLD_FULL}"
    for flag, row in (("", _edited()), ("*", None)):
        _flag(monkeypatch, flag)
        sent = await _send(monkeypatch, _Db("<p>Jane</p>", row), body, None)
        assert (sent["body_text"], sent["body_html"]) == build_signed_bodies(
            "<p>Jane</p>", body, None)


# ── 14. SG-3e: a text from before an edit of a PASTED signature ─────────────

_TENANT, _ELSE = (f"{n * 8}-1111-4111-8111-111111111111" for n in "12")


@pytest.mark.parametrize("kind", sig.SIGNATURE_KINDS)
@pytest.mark.parametrize("mode", ["custom", "template"])
async def test_sg3e_a_send_keeps_the_old_pasted_signature_and_its_html(
        monkeypatch: pytest.MonkeyPatch, mode: str, kind: str) -> None:
    assert signature_text(_PASTED) == _OLD_FULL
    _flag(monkeypatch, "*")
    body = f"Hi Kim.\n\n{_OLD_FULL}\n\nOn Mon, Kim wrote:\n> Hi."
    row = _edited(mode=mode, earlier_renders=[{"html": _PASTED}])
    signed = {}
    for value in ("", "*"):
        _pasted_flag(monkeypatch, value)
        signed[value] = await _send(monkeypatch, _Db("<p>Jane, by hand</p>", row), body, None, kind)
    assert signed["*"]["body_text"] == body
    assert signed["*"]["body_html"].count(_PASTED) == 1
    assert "by hand" not in signed["*"]["body_html"] and "Director" not in signed["*"]["body_html"]
    assert signed["*"]["body_html"].index(_PASTED) < signed["*"]["body_html"].index("Kim wrote")
    # Off, the mail is the one of a row that holds no pasted entry.
    none = _edited(mode=mode, earlier_renders=None)
    want = await _send(monkeypatch, _Db("<p>Jane, by hand</p>", none), body, None, kind)
    assert signed[""] == want and want["body_text"] != body


@pytest.mark.parametrize(("templates", "custom", "on"), [
    ("*", "*", True), ("*", _TENANT, True), ("", "*", False), ("*", "", False),
    ("*", _ELSE, False), (_ELSE, "*", False),
])
async def test_sg3e_the_flag_needs_the_flag_of_the_layouts_too(
        monkeypatch: pytest.MonkeyPatch, templates: str, custom: str, on: bool) -> None:
    _flag(monkeypatch, templates)
    _pasted_flag(monkeypatch, custom)
    token = bind_tenant(_TENANT)
    try:
        assert sig.earlier_custom_on() is on
        db = _Db("New", _edited(mode="custom", earlier_renders=[{"html": _PASTED}]))
        assert (await sig.signature_forms(db, _ACC)).earlier == ((_PASTED,) if on else ())
        # The flag adds no query.
        assert len(db.sql) == (2 if templates == "*" else 1)
    finally:
        release_tenant(token)


async def test_sg3e_an_old_entry_gets_the_clean_of_a_save(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A signature from before SG-1 was never cleaned."""
    _pasted_flag(monkeypatch, "*")
    bad = ('<p onclick="x()">Jane Doe</p><script>steal()</script><p>Lead 98450 1'
           '<img src="http://img.acme.test/a.png"><a href="javascript:x()">Site</a></p>')
    forms = await _forms(monkeypatch, _edited(mode="custom", earlier_renders=[{"html": bad}]))
    [old] = forms.earlier
    assert old == sig.clean_signature_html(bad) != bad
    for word in ("onclick", "script", "http:", "javascript"):
        assert word not in old
    # Plain text stays, and the send escapes it.
    forms = await _forms(monkeypatch, _edited(
        mode="custom", earlier_renders=[{"html": "Jane & Co\nLead 98450 1"}]))
    assert forms.earlier == ("Jane & Co\nLead 98450 1",)


@pytest.mark.parametrize("entry", [
    {"html": None}, {"html": 3}, {"html": ""}, {"html": "<b>Jane Doe</b>"}, {"html": "Jane | Lead"},
    {"html": f"Jane{signature_render._SEP}Lead"}, {"html": '<img src="https://x.test/a.png">'},
    # The text of the signature of now finds the signature of now.
    {"html": "<i>New</i><br>Lead 98450 1"},
    # No contact fact in the text: a member types these lines too.
    {"html": "<p>Best regards,</p><p>Ravi Kumar</p>"},
    {"html": '<img src="https://x.test/7.png">Best regards,<br>Ravi Kumar'},
    {"html": 'Ravi Kumar<br><a href="https://contoso.com/7">My site</a>'},
    {"html": "Ravi Kumar<br>Lead"}, {"html": "Dr. Ravi Kumar, Ph.D.<br>Lead, etc."},
])
async def test_sg3e_an_entry_that_never_counts(
        monkeypatch: pytest.MonkeyPatch, entry: dict[str, Any]) -> None:
    _pasted_flag(monkeypatch, "*")
    row = _edited(mode="custom", earlier_renders=[entry])
    assert (await _forms(monkeypatch, row, "New<br>Lead 98450 1")).earlier == ()


@pytest.mark.parametrize("line", [
    "98450 1", "9-8.4(5)0/+1", "+91\u00a098450\t12345", "\u0967\u0968\u0969\u0967\u0968\u0969",
    "98450\u201112345", "98\u201045\u201301\u201223", "24.12.2026", "ravi@contoso", "@ravi", "www.contoso", "WWW.CONTOSO", "(www.contoso.com)",
    "HTTPS://CONTOSO", "See http://x-y.co.in, please",
])
async def test_sg3e_a_contact_fact_in_the_text_makes_an_old_one_count(
        monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    _pasted_flag(monkeypatch, "*")
    form = f"Ravi Kumar<br>{line}"
    row = _edited(mode="custom", earlier_renders=[{"html": form}])
    forms = await _forms(monkeypatch, row, "New")
    assert forms.earlier == (form,)
    body = f"Yes.\n\nRavi Kumar\n{line}"
    assert drafting._signed_draft(forms, body, "reply") == body


@pytest.mark.parametrize("line", [
    "v.kumar", "Dt.sales", "Dr.med", "m.tech", "contoso.com", "mail.contoso.com/ravi",
    "Acme 360", "Ravi 24x7", "98450", "98450<br>12345", "9845x0123", "98,45,01", "awww.nice",
    "www.", "http://", "https",
])
async def test_sg3e_a_line_that_a_member_also_types_is_no_contact_fact(
        monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    _pasted_flag(monkeypatch, "*")
    row = _edited(mode="custom", earlier_renders=[{"html": f"Best regards,<br>{line}"}])
    forms = await _forms(monkeypatch, row, "New")
    assert forms.earlier == ()
    body = "Yes.\n\nBest regards,\n" + line.replace("<br>", "\n")
    assert drafting._signed_draft(forms, body, "reply") == f"{body}\n\nNew"


async def test_sg3e_a_markup_that_does_not_parse_never_stops_a_send(
        monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_html: str) -> str:
        raise AssertionError("bad markup")

    _pasted_flag(monkeypatch, "*")
    monkeypatch.setattr(sig, "clean_signature_html", broken)
    row = _edited(mode="custom", earlier_renders=[{"html": _PASTED}])
    assert (await _forms(monkeypatch, row, "New")).earlier == ()


def test_sg3e_each_writer_of_the_pasted_signature_calls_the_seam() -> None:
    """A file with SQL that sets ``email_assistant_settings.signature`` calls
    ``keep_pasted``. Else an old draft gets a second signature.
    The scan reads string literals, as the fence of the settings table does."""
    writes = re.compile(r"(?:INSERT INTO email_assistant_settings \([^)]*\bsignature\b"
                        r"|UPDATE email_assistant_settings\b.*\bsignature =)")
    found = []
    for path in _product_files():
        source = path.read_text(encoding="utf-8-sig")
        if "email_assistant_settings" in source and any(
                isinstance(n, ast.Constant) and isinstance(n.value, str)
                and writes.search(" ".join(n.value.split())) for n in ast.walk(ast.parse(source))):
            found.append(path.name)
            assert "await keep_pasted(" in source, path
    assert found == ["assistant.py"]
