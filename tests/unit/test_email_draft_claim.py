"""The claim of a draft send, with no database (EM-T4a-4 slice 5, task 599).

The behaviour runs on a real Postgres in ``test_email_draft_send_no_session_r8``.
This file holds the structure, the rule that tells a refused send from an
unknown one, and the words that a member and the assistant read.

Mutations (R7). Move a provider call into a ``_tenant_session`` block of
``send_draft_endpoint``: ``no_block``. Call the route inside a session:
``no_caller``. Answer True for a dropped connection: ``proof``. Drop a branch of
``_why`` or of ``_send_refusal``: ``words``.
"""
from __future__ import annotations

import ast
import asyncio
import smtplib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from email_ingestion.providers.base import (
    ProviderDidNotAnswer,
    ProviderMailTooLarge,
    ProviderTooSlow,
)
from fastapi import HTTPException
from gateway.routes.email.automation import draft_claim, drafting, send_later
from gateway.routes.email.transport.send import SEND_MAX_S

from tests.unit import _held_card_fakes as F

_GATEWAY = Path(drafting.__file__).parents[3]


def _functions(path: Path) -> list[Any]:
    return [n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]


def _names(node: ast.AST) -> set[str]:
    """Each name that a call under *node* calls."""
    return {getattr(c.func, "attr", None) or getattr(c.func, "id", "")
            for c in ast.walk(node) if isinstance(c, ast.Call)}


def _sessions(fn: ast.AST) -> list[ast.AsyncWith]:
    return [n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)
            and any("_tenant_session" in _names(i.context_expr) for i in n.items)]


#: A call that waits for the mail provider.
_PROVIDER = {"signed_in_provider", "provider_session", "authenticate", "update_draft",
             "send_draft", "send_message", "trash_checked", "_send_new_and_trash",
             "_live_draft_row", "_check_chat_send", "_check_provider_recipients",
             "_signed_parts", "_gmail_signed_html", "_provider_draft_html",
             "start_sending", "_commit_draft_move"}


def test_no_block_of_the_send_holds_a_provider_call() -> None:
    """Each ``_tenant_session`` block of the route is short, and the sign-in
    block comes after the one of the checks."""
    [fn] = [f for f in _functions(Path(drafting.__file__)) if f.name == "send_draft_endpoint"]
    blocks = _sessions(fn)
    assert len(blocks) == 2
    for block in blocks:
        assert not _names(block) & _PROVIDER, f"line {block.lineno}"
    assert "claim_draft_send" in _names(blocks[0])
    assert {"send_draft", "update_draft", "start_sending"} <= _names(fn) & _PROVIDER


def test_no_caller_sends_a_draft_inside_a_session() -> None:
    """A caller that holds a session would hold it across the provider again."""
    callers = []
    for path in sorted(_GATEWAY.rglob("*.py")):
        if "send_draft_endpoint" not in path.read_text(encoding="utf-8"):
            continue
        for fn in _functions(path):
            if fn.name == "send_draft_endpoint" or "send_draft_endpoint" not in _names(fn):
                continue
            callers.append(fn.name)
            held = [n for n in ast.walk(fn) if isinstance(n, ast.AsyncWith)
                    and any({"_tenant_session", "tenant_session"} & _names(i.context_expr)
                            for i in n.items)]
            assert not any("send_draft_endpoint" in _names(b) for b in held), path
    assert len(callers) >= 3, callers


def test_a_claim_lives_longer_than_the_longest_send() -> None:
    """Else a second send takes over while the first one still runs."""
    assert draft_claim.CLAIM_LIVE_S >= SEND_MAX_S + 60


def _status(code: int) -> httpx.HTTPStatusError:
    asked = httpx.Request("POST", "https://mail.example/send")
    return httpx.HTTPStatusError(
        str(code), request=asked, response=httpx.Response(code, request=asked))


@pytest.mark.parametrize(("exc", "started", "sure"), [
    (_status(400), None, True), (_status(404), None, True), (_status(429), None, True),
    (_status(408), None, False), (_status(500), None, False), (_status(503), None, False),
    (HTTPException(status_code=409), None, True),
    (HTTPException(status_code=413), None, True),
    (HTTPException(status_code=504), None, True),
    (HTTPException(status_code=502), None, False),
    (ProviderDidNotAnswer("Gmail", "send"), None, False),
    (httpx.ReadTimeout("slow"), None, False),
    (smtplib.SMTPDataError(554, b"no"), True, True),
    (smtplib.SMTPRecipientsRefused({}), True, True),
    (smtplib.SMTPDataError(250, b"ok"), True, False),
    (smtplib.SMTPServerDisconnected("closed"), True, False),
    (smtplib.SMTPServerDisconnected("closed"), False, True),
    (ProviderTooSlow(), True, True), (ProviderMailTooLarge(1, None), True, True),
    (ValueError("Missing SMTP configuration: smtp_host"), False, True),
    (TimeoutError(), True, False), (RuntimeError("a bug"), True, False),
    (RuntimeError("a bug"), None, False),
], ids=lambda v: type(v).__name__ if isinstance(v, BaseException) else str(v))
def test_the_proof_that_no_mail_went(exc: Exception, started: bool | None, sure: bool) -> None:
    provider = SimpleNamespace() if started is None else SimpleNamespace(mail_started=started)
    assert draft_claim.nothing_went(exc, provider) is sure


def test_the_words_of_both_refusals_name_the_send() -> None:
    """A schedule and the assistant never say that the draft changed."""
    for detail in (draft_claim.DRAFT_SENDING_DETAIL, draft_claim.DRAFT_UNSURE_DETAIL):
        why = send_later._why(HTTPException(status_code=409, detail=detail))
        assert "Check Sent" in why and "changed" not in why
    ea = F.load_email_agent("ea_draft_claim")
    assert draft_claim.DRAFT_UNSURE_DETAIL.startswith(ea._DRAFT_UNSURE_PREFIX)
    exc = ea.GatewayError("Gateway 409", 409, detail=draft_claim.DRAFT_UNSURE_DETAIL)
    for version in ("", "v1"):
        said = asyncio.run(ea._send_refusal("d-1", {}, version, exc))
        assert said == ea._DRAFT_UNSURE and "check Sent" in said
