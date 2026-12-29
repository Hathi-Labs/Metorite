"""CRM-FORMS S13c (task 5350): the job that sends the queued thank-you mail.

Spec: ``project-docs/specs/crm_conversational.md`` "S13 build notes" B1 to B9
and "S13c build notes" N1 to N8. Code: ``gateway/routes/crm/form_mail_job.py``,
the SQL in ``gateway/routes/crm/form_mail.py``, and the helper
``gateway/routes/email/transport/send.py::send_plain_as_owner``.

This file runs with no database. The R8 half is
``test_crm_thank_you_send_r8.py``.

1. The static fences (R7). The helper loads the mailbox with the owner and
   never with None. No module outside ``routes/email/transport``
   calls ``send_message`` for the queue. ``main.py`` starts the job with no
   condition, and a tick checks the flag first. The job never reads the
   consent record, and it opens no engine and no ``get_db``.
2. The flag off gives zero provider calls, and the same tick with the flag on
   calls the send. This is the guard that keeps a mail from a real person.
3. The helper: a sign-in failure raises ``PlainSendNotStarted``, a raise of
   the send goes up as it is, and a send is plain text to one address.
4. The outcomes of the job: a pause holds the row, a raise after the send
   call fails it with ``send_unknown``.
5. The body: only ``{org}`` and ``{form}`` fill in, in one pass, and the
   footer names the org and holds the link. The back-off of N3.
"""

from __future__ import annotations

import ast
import inspect
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import get_settings

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_JOB = _GATEWAY / "routes" / "crm" / "form_mail_job.py"
_SEND = _GATEWAY / "routes" / "email" / "transport" / "send.py"
_MAIN = _GATEWAY / "main.py"

ORG = "11111111-1111-1111-1111-111111111111"


def _py_files() -> list[Path]:
    return sorted(p for p in _GATEWAY.rglob("*.py") if "__pycache__" not in p.parts)


def _func(path: Path, name: str) -> ast.AsyncFunctionDef | ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} is not in {path}")


def _calls(node: ast.AST, name: str) -> list[ast.Call]:
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            called = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if called == name:
                out.append(n)
    return out


# ── 1. The static fences ────────────────────────────────────────────────────


def test_the_helper_loads_the_mailbox_with_the_owner_and_never_none() -> None:
    """EM-T4a-4 slice 4a: the owner goes to the one loader, and the unscoped
    loader and ``provider_session`` are gone. Mutation: load with
    ``_provider_for_account_any``, or give None."""
    fn = _func(_SEND, "send_plain_as_owner")
    calls = _calls(fn, "_provider_for_account")
    assert len(calls) == 1
    user = calls[0].args[2]
    assert isinstance(user, ast.Name) and user.id == "owner", ast.dump(user)
    assert not any(isinstance(a, ast.Constant) and a.value is None for a in calls[0].args)
    assert not _calls(fn, "_provider_for_account_any") and not _calls(fn, "provider_session")
    assert "db" not in {a.arg for a in fn.args.args}, "the caller gives no session"
    sends = _calls(fn, "send_message")
    assert len(sends) == 1
    kw = {k.arg: k.value for k in sends[0].keywords}
    assert isinstance(kw["body_html"], ast.Constant) and kw["body_html"].value is None
    assert isinstance(kw["to"], ast.List) and len(kw["to"].elts) == 1
    assert set(kw) == {"to", "subject", "body_text", "body_html"}, "no cc, bcc or file"


def test_only_the_transport_sends_for_the_queue() -> None:
    """No module outside ``routes/email/transport`` calls ``send_message``
    for the queue, and the job is the one caller of the helper."""
    for path in (_JOB, _GATEWAY / "routes" / "crm" / "form_mail.py"):
        assert not _calls(ast.parse(path.read_text(encoding="utf-8")), "send_message"), path
    def uses(path: Path) -> bool:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports = any(isinstance(n, ast.ImportFrom) and any(
            a.name == "send_plain_as_owner" for a in n.names) for n in ast.walk(tree))
        return imports or bool(_calls(tree, "send_plain_as_owner"))

    callers = {p.relative_to(_GATEWAY).as_posix() for p in _py_files()
               if p != _SEND and uses(p)}
    assert callers == {"routes/crm/form_mail_job.py"}
    src = _JOB.read_text(encoding="utf-8")
    assert "send_email" not in src, "send_email adds a signature and HTML (N4)"
    assert "provider_session" not in src and "build_provider" not in src


def test_main_starts_the_job_with_no_condition_and_stops_it() -> None:
    src = _MAIN.read_text(encoding="utf-8")
    start = src.index("from gateway.routes.crm.form_mail_job import start_form_mail_loop")
    stop = src.index("from gateway.routes.crm.form_mail_job import stop_form_mail_loop")
    assert start < stop
    block = src[src.rindex("try:", 0, start):start]
    assert block.strip() == "try:", "no if around the start (gateway AGENTS.md rule 1)"
    fn = _func(_JOB, "start_form_mail_loop")
    names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
    assert "flags" not in names and "get_settings" not in names


def test_a_tick_checks_the_flag_before_it_reads_anything() -> None:
    tick = _func(_JOB, "run_tick")
    first = next(s for s in tick.body if not isinstance(s, ast.Expr))
    assert isinstance(first, ast.If) and "_any_org_listed" in ast.unparse(first.test)
    assert isinstance(first.body[0], ast.Return)
    loop = next(s for s in tick.body if isinstance(s, ast.AsyncFor | ast.For))
    checks = [ast.unparse(s) for s in loop.body if isinstance(s, ast.If)]
    assert any("forms_mail_allowed(org)" in c for c in checks)
    body = "\n".join(ast.unparse(s) for s in loop.body)
    assert body.index("forms_mail_allowed") < body.index("bind_tenant")
    org = _func(_JOB, "_run_org")
    first = next(s for s in org.body if not isinstance(s, ast.Expr))
    assert isinstance(first, ast.If) and "forms_mail_allowed(org)" in ast.unparse(first.test)


def test_the_job_never_reads_the_consent_record_and_opens_no_engine() -> None:
    src = _JOB.read_text(encoding="utf-8")
    code = src.split('"""', 2)[2]
    for word in ("crm_consents", "confirmed_at", "get_db", "create_async_engine",
                 "get_redis", "tenant_redis", "_tenant_session"):
        assert word not in code, word
    assert "from acb_common.db import bind_tenant, release_tenant, tenant_session" in code


def test_the_job_reuses_the_member_logic_of_send_later() -> None:
    fn = _func(_JOB, "_owner_ok")
    assert "send_later._member" in ast.unparse(fn)
    assert "resolve_access" not in _JOB.read_text(encoding="utf-8")


def test_the_new_test_files_are_fenced() -> None:
    import json

    data = json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))
    assert "tests/unit/test_crm_thank_you_send.py" in data["python"]["safety"]
    assert "tests/unit/test_crm_thank_you_send_r8.py" in data["r8"]["must_run"]


# ── 2. The guard that keeps a mail from a real person ───────────────────────


def _dark_and_lit(monkeypatch, value: str) -> None:
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_forms_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_forms_mail_orgs", value, raising=False)


async def test_the_flag_off_gives_zero_provider_calls_and_on_gives_one(monkeypatch) -> None:
    """Mutation: drop the flag checks of the tick, and the dark tick sends."""
    from gateway.routes.crm import form_mail_job as job
    from gateway.routes.email.transport import send as transport

    reads: list[str] = []
    sent: list[tuple[str, ...]] = []
    rows = {"n": 0}

    async def orgs() -> list[str]:
        reads.append("orgs")
        return [ORG]

    async def nothing(org: str) -> Any:
        reads.append("sweep")
        return False

    async def prepare(org: str) -> Any:
        reads.append("claim")
        rows["n"] += 1
        if rows["n"] > 1:
            return None
        return job._Ready(row_id="r1", attempts=1, owner="owner@shop.test",
                          account_id="a1", to="asha@shop.test", subject="S", body="B")

    async def ok(org: str, ready: Any) -> None:
        return None

    async def send(owner, account, to, subject, body) -> str:
        sent.append((owner, to))
        return "m1"

    async def done(*a: Any, **k: Any) -> None:
        return None

    @asynccontextmanager
    async def session(org: str):
        yield SimpleNamespace()

    monkeypatch.setattr(job, "_orgs", orgs)
    monkeypatch.setattr(job, "_sweep", nothing)
    monkeypatch.setattr(job, "_mirror", nothing)
    monkeypatch.setattr(job, "_prepare", prepare)
    monkeypatch.setattr(job, "_owner_ok", ok)
    monkeypatch.setattr(job, "_finish", done)
    monkeypatch.setattr(job, "_hold", done)
    monkeypatch.setattr(job, "tenant_session", session)
    monkeypatch.setattr(transport, "send_plain_as_owner", send)

    _dark_and_lit(monkeypatch, "")
    assert await job.run_tick() == {}
    assert sent == [] and reads == [], "a dark tick reads nothing and sends nothing"
    # Another org on the list does not open this org.
    _dark_and_lit(monkeypatch, "22222222-2222-2222-2222-222222222222")
    assert await job.run_tick() == {}
    assert sent == [] and "claim" not in reads
    # The same setup with the flag on calls the send once.
    _dark_and_lit(monkeypatch, ORG)
    assert await job.run_tick() == {ORG: 1}
    assert sent == [("owner@shop.test", "asha@shop.test")]


async def test_a_flip_off_during_the_tick_sends_nothing(monkeypatch) -> None:
    from gateway.routes.crm import form_mail_job as job
    from gateway.routes.email.transport import send as transport

    held: list[str] = []

    async def ok(org: str, ready: Any) -> None:
        _dark_and_lit(monkeypatch, "")
        return None

    async def send(*a: Any) -> str:
        raise AssertionError("no send while the flag is off")

    async def hold(org: str, ready: Any, code: str) -> None:
        held.append(code)

    _dark_and_lit(monkeypatch, "*")
    monkeypatch.setattr(job, "_owner_ok", ok)
    monkeypatch.setattr(job, "_hold", hold)
    monkeypatch.setattr(transport, "send_plain_as_owner", send)
    ready = job._Ready(row_id="r1", attempts=1, owner="o@shop.test", account_id="a1",
                       to="asha@shop.test", subject="S", body="B")
    assert await job._send(ORG, ready) == "mail_off"
    assert held == ["mail_off"]


# ── 3. The helper ───────────────────────────────────────────────────────────


class _Provider:
    def __init__(self, fail: BaseException | None = None,
                 auth: bool | BaseException = True) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail, self.auth = fail, auth

    async def authenticate(self) -> bool:
        if isinstance(self.auth, BaseException):
            raise self.auth
        return self.auth

    def credentials_dirty(self) -> bool:
        return False

    async def send_message(self, **kw: Any) -> str:
        self.calls.append(kw)
        if self.fail is not None:
            raise self.fail
        return "provider-id-1"


def _session(monkeypatch, provider: _Provider, *, load: BaseException | None = None,
             seen: list[Any] | None = None) -> None:
    """A fake loader behind the real ``signed_in_provider``."""
    from gateway.routes.email.transport import send as transport

    @asynccontextmanager
    async def session():
        yield SimpleNamespace()

    async def loader(_db, account_id, user_email):
        if seen is not None:
            seen.append((account_id, user_email))
        if load is not None:
            raise load
        return provider, None, "owner@shop.test"

    monkeypatch.setattr(transport, "_tenant_session", session)
    monkeypatch.setattr(transport, "_provider_for_account", loader)


async def test_the_helper_sends_plain_text_to_one_address_as_the_owner(monkeypatch) -> None:
    from gateway.routes.email.transport.send import send_plain_as_owner

    provider, seen = _Provider(), []
    _session(monkeypatch, provider, seen=seen)
    got = await send_plain_as_owner("owner@shop.test", "a1", "asha@shop.test",
                                    "Thanks", "Body")
    assert got == "provider-id-1" and seen == [("a1", "owner@shop.test")]
    assert provider.calls == [{"to": ["asha@shop.test"], "subject": "Thanks",
                               "body_text": "Body", "body_html": None}]
    for owner in ("", "  ", None):
        with pytest.raises(ValueError):
            await send_plain_as_owner(owner, "a1", "asha@shop.test", "T", "B")


async def test_a_failure_before_the_send_call_is_not_started(monkeypatch) -> None:
    from email_ingestion.providers.base import ProviderSignInUnchecked
    from fastapi import HTTPException
    from gateway.routes.email.transport.send import PlainSendNotStarted, send_plain_as_owner

    unchecked = ProviderSignInUnchecked("gmail", "token", "timeout")
    missing = HTTPException(status_code=404, detail="Account not found")
    for load, auth, code in ((None, False, "sign_in_failed"),
                             (None, unchecked, "sign_in_failed"),
                             (OSError("no database"), True, "sign_in_failed"),
                             (missing, True, "mailbox_not_found")):
        provider = _Provider(auth=auth)
        _session(monkeypatch, provider, load=load)
        with pytest.raises(PlainSendNotStarted) as err:
            await send_plain_as_owner("o@shop.test", "a1", "asha@shop.test", "T", "B")
        assert err.value.code == code and provider.calls == []


async def test_a_raise_after_the_send_call_starts_goes_up_as_it_is(monkeypatch) -> None:
    from email_ingestion.providers.base import ProviderDidNotAnswer
    from gateway.routes.email.transport.send import PlainSendNotStarted, send_plain_as_owner

    provider = _Provider(fail=ProviderDidNotAnswer("gmail", "send"))
    _session(monkeypatch, provider)
    with pytest.raises(ProviderDidNotAnswer):
        await send_plain_as_owner("o@shop.test", "a1", "asha@shop.test", "T", "B")
    assert len(provider.calls) == 1
    assert not issubclass(ProviderDidNotAnswer, PlainSendNotStarted)


# ── 4. The outcomes of the job ──────────────────────────────────────────────


def _ready(job: Any) -> Any:
    return job._Ready(row_id="r1", attempts=2, owner="o@shop.test", account_id="a1",
                      to="asha@shop.test", subject="S", body="B")


async def _outcome(monkeypatch, *, send: Any, owner: str | None = None) -> tuple[str, list]:
    from gateway.routes.crm import form_mail_job as job
    from gateway.routes.email.transport import send as transport

    log: list[tuple[str, ...]] = []

    async def ok(org: str, ready: Any) -> str | None:
        return owner

    async def hold(org: str, ready: Any, code: str) -> None:
        log.append(("hold", code))

    async def finish(org: str, row_id: str, status: str, code: str | None) -> None:
        log.append(("finish", status, code))

    @asynccontextmanager
    async def session(org: str):
        yield SimpleNamespace()

    _dark_and_lit(monkeypatch, "*")
    monkeypatch.setattr(job, "_owner_ok", ok)
    monkeypatch.setattr(job, "_hold", hold)
    monkeypatch.setattr(job, "_finish", finish)
    monkeypatch.setattr(job, "tenant_session", session)
    monkeypatch.setattr(transport, "send_plain_as_owner", send)
    return await job._send(ORG, _ready(job)), log


async def test_a_sign_in_failure_holds_the_row(monkeypatch) -> None:
    from gateway.routes.email.transport.send import PlainSendNotStarted

    async def send(*a: Any) -> str:
        raise PlainSendNotStarted("sign_in_failed")

    got, log = await _outcome(monkeypatch, send=send)
    assert got == "sign_in_failed" and log == [("hold", "sign_in_failed")]


async def test_a_raise_after_the_send_fails_the_row_and_never_holds(monkeypatch) -> None:
    async def send(*a: Any) -> str:
        raise TimeoutError("the provider did not answer")

    got, log = await _outcome(monkeypatch, send=send)
    assert got == "send_unknown" and log == [("finish", "failed", "send_unknown")]


async def test_a_send_ends_the_row_sent(monkeypatch) -> None:
    async def send(*a: Any) -> str:
        return "m1"

    got, log = await _outcome(monkeypatch, send=send)
    assert got == "sent" and log == [("finish", "sent", None)]


async def test_an_inactive_owner_ends_and_a_read_failure_holds(monkeypatch) -> None:
    async def send(*a: Any) -> str:
        raise AssertionError("no send")

    got, log = await _outcome(monkeypatch, send=send, owner="owner_inactive")
    assert got == "owner_inactive" and log == [("finish", "failed", "owner_inactive")]
    got, log = await _outcome(monkeypatch, send=send, owner="read_failed")
    assert got == "read_failed" and log == [("hold", "read_failed")]


async def test_the_owner_check_is_the_member_logic_of_send_later(monkeypatch) -> None:
    from acb_auth import access as acc
    from acb_auth.permissions import EffectiveAccess
    from gateway.routes.crm import form_mail_job as job

    state = {"active": True, "home": ORG, "down": False}

    async def access(email: str, **kw: Any) -> Any:
        if state["down"]:
            raise acc.IdentityUnavailable("pool")
        return EffectiveAccess(is_active=state["active"])

    async def ident(email: str) -> Any:
        return "u1", state["home"]

    monkeypatch.setattr(acc, "resolve_access", access)
    monkeypatch.setattr(acc, "resolve_identity", ident)
    monkeypatch.setattr(acc, "role_read_failed", lambda: False)
    monkeypatch.setattr(acc, "identity_read_failed", lambda: False)
    ready = _ready(job)
    assert await job._owner_ok(ORG, ready) is None
    state["active"] = False
    assert await job._owner_ok(ORG, ready) == "owner_inactive"
    state.update(active=True, home="22222222-2222-2222-2222-222222222222")
    assert await job._owner_ok(ORG, ready) == "owner_inactive"
    state["down"] = True
    assert await job._owner_ok(ORG, ready) == "read_failed"


# ── 5. The body and the back-off ────────────────────────────────────────────


def test_the_body_fills_org_and_form_once_and_adds_the_footer() -> None:
    from gateway.routes.crm import form_mail as fm

    block = {"subject": "Thanks from {org}", "body": "We got {form}.\nBye from {org}."}
    url = "https://forms.test/f/" + "t" * 43 + "?u=" + "u" * 43
    subject, body = fm.render_mail(block, "Shop\r\nBcc: x@evil.test", "Contact {org}", url)
    assert subject == "Thanks from Shop Bcc: x@evil.test"
    assert "\n" not in subject and "\r" not in subject
    assert body.startswith("We got Contact {org}.\nBye from Shop Bcc: x@evil.test.")
    assert url in body and body.count("Shop Bcc: x@evil.test") >= 3
    assert "<" not in body and "{" not in body.replace("Contact {org}", "")
    _s, empty = fm.render_mail(block, "", "F", url)
    assert "the sender" in empty


@pytest.mark.parametrize(("attempts", "minutes"), [
    (0, 1), (1, 2), (2, 4), (5, 32), (8, 256), (9, 360), (40, 360)])
def test_the_back_off_doubles_to_six_hours(attempts: int, minutes: int) -> None:
    from gateway.routes.crm import form_mail as fm

    assert fm.backoff_minutes(attempts) == minutes


def test_a_row_ends_only_sent_or_failed() -> None:
    import asyncio

    from gateway.routes.crm import form_mail as fm

    with pytest.raises(ValueError):
        asyncio.run(fm.finish(object(), ORG, "r1", "dropped", None))


def test_the_job_is_one_module_with_a_stop_flag() -> None:
    from gateway.routes.crm import form_mail_job as job

    assert inspect.iscoroutinefunction(job.start_form_mail_loop)
    assert inspect.iscoroutinefunction(job.stop_form_mail_loop)
    assert "gateway.routes.crm.form_mail_job" in __import__(
        "tests.unit._stop_flags", fromlist=["MODULES"]).MODULES


# ── One address, one spelling (S13c review, task 5350) ───────────────────────

_ODD_SPELLINGS = ["<v@x.test>", '"v"@x.test', "a,v@x.test", "a;v@x.test", "v@x.test>",
                  "(c)v@x.test", "[v]@x.test", "v:w@x.test", "v\\w@x.test"]


@pytest.mark.parametrize("odd", _ODD_SPELLINGS)
def test_an_odd_spelling_of_an_address_is_not_an_address(odd: str) -> None:
    """The opt-out list hashes the normalized text. A spelling that a mail
    header reads as the same person must not get its own hash. Mutation: drop
    the forbidden set in ``normalize_address`` -> red."""
    from gateway import mail_suppression as ms
    from gateway.routes.crm import form_mail_job

    with pytest.raises(ms.AddressInvalid):
        ms.normalize_address(odd)
    assert form_mail_job.bare_address(odd) is None


def test_a_plain_address_goes_through_in_one_spelling() -> None:
    from gateway.routes.crm import form_mail_job

    assert form_mail_job.bare_address("  Asha@Shop.TEST ") == "asha@shop.test"
    assert form_mail_job.bare_address("o'brien+a@shop.test") == "o'brien+a@shop.test"
    assert form_mail_job.bare_address("not an address") is None


def test_the_claim_takes_one_row_with_skip_locked() -> None:
    """Two workers must not take one row. Mutation: drop ``FOR UPDATE SKIP
    LOCKED`` or ``LIMIT 1`` from the claim -> red."""
    from gateway.routes.crm import form_mail

    sql = " ".join(form_mail._CLAIM_SQL.split())
    assert "FOR UPDATE SKIP LOCKED" in sql
    assert "LIMIT 1" in sql
    assert "status = 'queued'" in sql
