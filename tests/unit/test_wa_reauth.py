"""WS-20 WA-C4a — a number whose token Meta refuses, without a database.

Spec: ``project-docs/specs/whatsapp_message_manager.md`` §12.4.2. Task 664.
The R8 half is ``test_wa_reauth_r8.py``. No test here calls an outside service.

R7 fences named here:

* ``wa-reauth-classifier``: a 4xx of Graph with code 190, and nothing else.
* ``wa-reauth-words``: the words of §12.4.2, and no text of Meta.
* ``wa-reauth-callers``: each module that builds a stored driver is on a fixed
  list, and it gives the error of a call to ``reauth.note_refusal``.
* ``wa-reauth-one-writer``: only ``reauth.py`` writes the state, only the two
  connect statements clear it, and only ``failure.py`` compares the code.
* ``wa-reauth-ciphertext``: the real key store never gives one ciphertext
  twice. The race guard depends on it.
"""
from __future__ import annotations

import ast
import json
import re
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.whatsapp", reason="gateway not installed")

import httpx
import structlog
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.whatsapp import reauth
from gateway.routes.whatsapp.transport import accounts
from sqlalchemy.exc import DBAPIError
from whatsapp_ingestion.providers.base import AccountRef, MediaFetchError
from whatsapp_ingestion.providers.cloud_api import WhatsAppCloudProvider
from whatsapp_ingestion.providers.failure import (
    TokenRefusal,
    graph_error_numbers,
    send_failure,
    token_refusal,
)

_ROOT = Path(__file__).resolve().parents[2]
_ROUTES = _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes"
_ORG = "11111111-1111-4111-8111-111111111111"
_META_TEXT = "METATEXT session has expired"


def _http(status: int, body: Any = None, *, text: str | None = None) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://graph.facebook.com/v21.0/1/messages")
    response = (httpx.Response(status, text=text) if text is not None
                else httpx.Response(status, json=body))
    return httpx.HTTPStatusError("x", request=request, response=response)


def _err(code: Any, subcode: Any = None, type_: str = "OAuthException") -> dict:
    out: dict = {"message": _META_TEXT, "type": type_, "code": code}
    if subcode is not None:
        out["error_subcode"] = subcode
    return {"error": out}


# ── wa-reauth-classifier ────────────────────────────────────────────────────


@pytest.mark.parametrize("status", [400, 401, 403])
@pytest.mark.parametrize("subcode", [458, 460, 463, 467, 12345, None])
def test_code_190_with_any_subcode_is_a_refused_token(status, subcode):
    assert token_refusal(_http(status, _err(190, subcode))) == TokenRefusal(190, subcode)


@pytest.mark.parametrize("exc", [
    *[_http(400, _err(code)) for code in (10, 200, 4, 80007, 100, 131047, 131026, "190", None)],
    _http(400, _err(True)), _http(400, _err(190.0 + 0.5)),
    _http(401, text="not json"), _http(401, _err(0)), _http(429, _err(4)),
    _http(429, text=""), _http(500, _err(190)), _http(503, _err(190)),
    _http(400, []), _http(400, {"error": "190"}), _http(400, {"code": 190}),
    httpx.ReadTimeout("t"), httpx.ConnectError("c"), RuntimeError("190"), None,
    MediaFetchError("http_error"), MediaFetchError("http_error", meta_code=10),
])
def test_each_other_failure_is_no_refused_token(exc):
    assert token_refusal(exc) is None


def test_a_subcode_that_is_a_text_never_leaves_the_module():
    assert token_refusal(_http(400, _err(190, _META_TEXT))) == TokenRefusal(190, None)
    assert graph_error_numbers(object()) == (None, None)


def test_the_send_classification_did_not_change():
    assert send_failure(_http(400, _err(190))) == "send_refused"
    assert send_failure(_http(429, _err(4))) == "send_retry"
    assert send_failure(_http(500, _err(190))) == "send_unsure"


def _provider(handler: Any, monkeypatch: pytest.MonkeyPatch) -> WhatsAppCloudProvider:
    monkeypatch.setattr(WhatsAppCloudProvider, "_media_transport", httpx.MockTransport(handler))
    return WhatsAppCloudProvider({"access_token": "EAAG-t", "phone_number_id": "1"})


async def test_only_the_graph_step_of_a_media_fetch_names_the_code(monkeypatch):
    provider = _provider(lambda r: httpx.Response(400, json=_err(190, 463)), monkeypatch)
    with pytest.raises(MediaFetchError) as graph:
        await provider.resolve_media("7")
    assert (graph.value.reason, str(graph.value)) == ("http_error", "http_error")
    assert (graph.value.meta_code, graph.value.meta_subcode) == (190, 463)
    # The same body from the media host is no answer of Graph.
    with pytest.raises(MediaFetchError) as media:
        await provider.fetch_media_url("https://lookaside.fbsbx.com/m", max_bytes=9)
    assert (media.value.reason, media.value.meta_code) == ("http_error", None)


# ── The flag and the outcomes ───────────────────────────────────────────────


@pytest.mark.parametrize(("value", "org", "on"), [
    ("", _ORG, False), ("*", _ORG, True), (_ORG.upper(), _ORG, True),
    (f" x , {_ORG} ", _ORG, True), ("other", _ORG, False), ("*", "", False), ("*", None, False),
])
def test_the_flag(monkeypatch, value, org, on):
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", value, raising=False)
    assert reauth.reauth_enabled(org) is on


def _ref() -> AccountRef:
    return AccountRef(account_id="a1", organization_id=_ORG, ciphertext="CIPHERTEXT")


async def test_a_driver_with_a_token_that_is_not_stored_never_marks(monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", "*", raising=False)

    def _no_session(*_a: Any) -> Any:
        raise AssertionError("a token that is not stored opened a session")

    monkeypatch.setattr(reauth, "tenant_session", _no_session)
    driver = WhatsAppCloudProvider({"access_token": "EAAG-t", "phone_number_id": "1"})
    assert driver.account_ref is None
    exc = _http(400, _err(190))
    for source in (driver, None, object()):
        assert await reauth.note_refusal(exc, source) == reauth.NOT_REFUSED
        assert reauth.is_refusal(exc, source) is False


async def test_a_database_fault_never_raises_and_logs_the_class_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_reauth_orgs", "*", raising=False)

    def _down(*_a: Any) -> Any:
        raise RuntimeError("params: CIPHERTEXT")

    monkeypatch.setattr(reauth, "tenant_session", _down)
    with structlog.testing.capture_logs() as events:
        out = await reauth.note_refusal(_http(400, _err(190, 463)), _ref())
    assert out == reauth.MARK_FAILED
    assert events == [{
        "event": "whatsapp.reauth.refused", "log_level": "error", "outcome": "mark_failed",
        "error_class": "RuntimeError", "account_id": "a1", "meta_code": 190,
        "meta_subcode": 463}]


def test_the_account_ref_never_shows_the_ciphertext():
    assert "CIPHERTEXT" not in repr(_ref()) and "CIPHERTEXT" not in str(_ref())


# ── wa-reauth-words ─────────────────────────────────────────────────────────


def test_the_words_are_the_words_of_the_spec():
    spec = (_ROOT / "project-docs" / "specs" / "whatsapp_message_manager.md").read_text(
        encoding="utf-8")
    for words in (reauth.WORDS_SEND, reauth.WORDS_SEND_STALE, reauth.WORDS_CALL,
                  reauth.WORDS_NEW_TOKEN, reauth.WORDS_UNREADABLE):
        assert f'"{words}"' in spec, words
    assert reauth.NumberNeedsReauth().detail == reauth.WORDS_CALL


# ── wa-reauth-callers, wa-reauth-one-writer ─────────────────────────────────

#: Each module that builds a driver from a stored token. A new one must give
#: the error of a driver call to `reauth.note_refusal`, after its session
#: closed. Then add it here.
_CALLERS = {
    "whatsapp/automation/outbound.py", "whatsapp/automation/transcription.py",
    "whatsapp/org_media.py", "whatsapp/org_send.py", "whatsapp/transport/send.py",
    "whatsapp_channel/readback.py",
}


def _sources() -> dict[str, str]:
    return {p.relative_to(_ROUTES).as_posix(): p.read_text(encoding="utf-8")
            for pkg in ("whatsapp", "whatsapp_channel") for p in (_ROUTES / pkg).rglob("*.py")}


def _calls(source: str) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            f = node.func
            out.add(f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", ""))
    return out


def test_each_module_that_builds_a_stored_driver_notes_a_refusal():
    calls = {name: _calls(src) for name, src in _sources().items()}
    users = {name for name, c in calls.items() if "_provider_for_account" in c}
    assert users == _CALLERS
    for name in users:
        assert "note_refusal" in calls[name], f"{name} drops a refused token"


def test_each_module_that_reads_a_stored_token_is_known():
    """A second read of the ciphertext would skip the gate of ``core``."""
    readers = {name for name, src in _sources().items() if ".decrypt(" in src}
    assert readers == {"whatsapp/core.py"}
    # Task 7466: the one reader is ``core.read_sign_in``. Each caller asks for the state first.
    users = {name for name, src in _sources().items() if "read_sign_in" in _calls(src)}
    assert users == {"whatsapp/core.py", "whatsapp/transport/connect.py"}
    for name in users:
        src = _sources()[name]
        gate, read = src.index("reauth.is_held(row)"), src.index("creds = read_sign_in(row")
        assert gate < read, f"{name} decrypts before it asks for the state"


def test_only_reauth_writes_the_state_and_only_two_statements_clear_it():
    apps = _ROOT / "apps"
    holders = {p.relative_to(apps).as_posix() for p in apps.rglob("*.py")
               if ".venv" not in p.parts and "node_modules" not in p.parts
               and "wa_accounts" in (src := p.read_text(encoding="utf-8"))
               and re.search(r"""["']reauth_needed["']""", src)}
    assert holders <= {"services/gateway/gateway/routes/whatsapp/reauth.py"}
    writers = {name for name, src in _sources().items() if "REAUTH_NEEDED" in src}
    assert writers == {"whatsapp/reauth.py", "whatsapp/org_media.py",
                       "whatsapp/transport/accounts.py"}
    assert "UPDATE wa_accounts" not in _sources()["whatsapp/org_media.py"]
    clears = [name for name, value in vars(accounts).items()
              if isinstance(value, str) and "UPDATE wa_accounts" in value
              and "reauth_needed" in value]
    assert sorted(clears) == ["_RECONNECT_SQL", "_REVERIFY_SQL"]
    assert "credentials_encrypted = :used" in reauth._MARK_SQL
    assert "provider = 'cloud_api'" in reauth._MARK_SQL


def test_only_failure_compares_the_code_of_meta():
    pkg = _ROOT / "apps" / "services" / "whatsapp_ingestion" / "whatsapp_ingestion"
    files = {p.as_posix(): p.read_text(encoding="utf-8")
             for base in (pkg, _ROUTES / "whatsapp", _ROUTES / "whatsapp_channel",
                          _ROUTES.parent / "reach") for p in base.rglob("*.py")}
    hits = {name.rsplit("/", 1)[1] for name, src in files.items()
            for node in ast.walk(ast.parse(src))
            if isinstance(node, ast.Constant) and node.value in (190, "190")
            and not isinstance(node.value, bool)}
    assert hits == {"failure.py"}


# ── wa-reauth-ciphertext ────────────────────────────────────────────────────


def test_the_real_key_store_never_gives_one_ciphertext_twice(monkeypatch):
    from acb_llm.key_store import ProviderKeyStore

    monkeypatch.setattr(get_settings(), "acb_master_key", "wac4-master", raising=False)
    store = ProviderKeyStore()
    blob = json.dumps({"access_token": "EAAG-t"})
    first, second = store.encrypt(blob), store.encrypt(blob)
    assert first != second and store.decrypt(first) == store.decrypt(second) == blob


# ── A failed save shows no ciphertext (A13) ─────────────────────────────────


class _LeakyDb:
    """Answers each read, then refuses the write as asyncpg and Postgres do:
    the parameters, the refused value and the DETAIL all hold the ciphertext."""

    def __init__(self, sqlstate: str, *, found: bool) -> None:
        self.sqlstate = sqlstate
        self.row = SimpleNamespace(id="a1", waba_id="w1") if found else None

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        if "creds" not in params:
            return SimpleNamespace(fetchone=lambda: self.row, scalar=lambda: 0)
        orig = Exception(f"invalid input: {params['creds']!r} DETAIL: ({params['creds']})")
        orig.sqlstate = self.sqlstate  # type: ignore[attr-defined]
        raise DBAPIError(str(stmt), params, orig)


_CRED = {"access_token": "EAAG-unit-token"}


async def _save_member_new(db: Any) -> Any:
    return await accounts.persist_account(
        db, user_id="m@x.test", phone_number="1", phone_number_id="7", waba_id="w1",
        display_name="n", credentials=_CRED, webhook_verify_token=None, verified_profile={})


async def _save_member_again(db: Any) -> Any:
    return await accounts.reconnect_member_account(
        db, user_id="m@x.test", phone_number_id="7", waba_id="w1", credentials=_CRED)


async def _save_company_again(db: Any) -> Any:
    return await accounts.reverify_org_account(
        db, phone_number_id="7", waba_id="w1", credentials=_CRED)


@pytest.mark.parametrize(("sqlstate", "status"), [
    ("22021", 500), ("23514", 500), ("40P01", 500), ("23505", 409)])
@pytest.mark.parametrize(("save", "found"), [
    (_save_member_new, False), (_save_member_again, True), (_save_company_again, True)])
async def test_a_failed_save_shows_no_ciphertext(monkeypatch, save, found, sqlstate, status):
    """uvicorn logs the traceback of an error that leaves the route. So the
    error of the database must not leave, not even as a cause or a context."""
    cipher = "gAAAA-unit-cipher-" + "x" * 80
    monkeypatch.setattr(accounts, "_encrypt_credentials", lambda *a, **k: cipher)
    with structlog.testing.capture_logs() as logs, pytest.raises(HTTPException) as err:
        await save(_LeakyDb(sqlstate, found=found))
    assert err.value.status_code == status
    assert err.value.__cause__ is None and err.value.__context__ is None
    shown = "".join(traceback.format_exception(err.value)) + repr(logs) + str(err.value.detail)
    assert cipher[:18] not in shown and "EAAG" not in shown
    assert [x.get("sqlstate") for x in logs] == ([] if status == 409 else [sqlstate])


async def test_a_save_that_the_database_cuts_off_asks_for_a_new_try(monkeypatch):
    """SQLSTATE 57P01 of asyncpg: the server ended the connection. The answer
    is 503 with a ``Retry-After``, and ``/health`` hears of it."""
    from acb_common import db_busy

    marks: list[int] = []
    monkeypatch.setattr(db_busy, "mark", lambda: marks.append(1))
    monkeypatch.setattr(accounts, "_encrypt_credentials", lambda *a, **k: "cipher")
    # `is_db_unavailable` reads a SQLSTATE only from an error of a driver.
    driver_error = type("AdminShutdownError", (Exception,), {
        "__module__": "asyncpg.exceptions", "sqlstate": "57P01"})

    class _CutDb(_LeakyDb):
        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            if "creds" not in params:
                return await super().execute(stmt, params)
            raise DBAPIError(str(stmt), params, driver_error("terminating connection"))

    with structlog.testing.capture_logs() as logs, pytest.raises(HTTPException) as err:
        await _save_member_again(_CutDb("57P01", found=True))
    assert (err.value.status_code, err.value.headers) == (503, {"Retry-After": "3"})
    assert err.value.detail == "The number was not saved. Try again in a moment."
    assert err.value.__cause__ is None and err.value.__context__ is None
    assert marks == [1] and [x["sqlstate"] for x in logs] == ["57P01"]


#: An UPDATE that sets the column, and an INSERT that names it. A SELECT and a
#: match in a WHERE are no write.
_SETS_CIPHERTEXT = re.compile(
    r"\bUPDATE\s+wa_accounts\b(?:(?!\bWHERE\b).)*?\bcredentials_encrypted\s*=(?!=)"
    r"|\bINSERT\s+INTO\s+wa_accounts\b[^)]*\bcredentials_encrypted\b", re.S | re.I)


def _text_of(node: ast.AST) -> str | None:
    """The text of a string in the code. A value inside an f-string is `?`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(str(v.value) if isinstance(v, ast.Constant) else "?" for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _text_of(node.left), _text_of(node.right)
        return None if left is None and right is None else (left or "?") + (right or "?")
    return None


def _ciphertext_writes(tree: ast.Module) -> list[tuple[str, bool]]:
    """Each SQL text that writes the column, with True when its only use is
    the SQL of a ``_save_token`` call: in place, or through a constant."""
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}

    def saved(node: ast.AST) -> bool:
        call = parent.get(node)
        return (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "_save_token"
                and len(call.args) > 1 and call.args[1] is node)

    out: list[tuple[str, bool]] = []
    for node in ast.walk(tree):
        body = _text_of(node)
        up = parent.get(node)
        if body is None or not _SETS_CIPHERTEXT.search(body) or _text_of(up) is not None:
            continue
        name = up.targets[0].id if (isinstance(up, ast.Assign)
                                    and isinstance(up.targets[0], ast.Name)) else None
        if name is None:
            out.append((f"line {node.lineno}", saved(node)))
            continue
        uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == name
                and isinstance(n.ctx, ast.Load)]
        out.append((name, bool(uses) and all(saved(u) for u in uses)))
    return out


def test_each_write_of_a_ciphertext_goes_through_the_one_save():
    """A new write of ``credentials_encrypted`` that runs by itself fails here,
    whatever the names of its parameters are."""
    root = Path(accounts.__file__).parents[1]
    writes = {path.relative_to(root).as_posix(): found for path in sorted(root.rglob("*.py"))
              if (found := _ciphertext_writes(ast.parse(path.read_text(encoding="utf-8"))))}
    assert set(writes) == {"transport/accounts.py"}
    found = writes["transport/accounts.py"]
    assert len(found) == 3 and {"_REVERIFY_SQL", "_RECONNECT_SQL"} < {name for name, _ in found}
    assert [name for name, ok in found if not ok] == [], "a write skips `_save_token`"


@pytest.mark.parametrize(("code", "want"), [
    ('db.execute(text("UPDATE wa_accounts SET credentials_encrypted = :c WHERE id = :i"), p)',
     [False]),
    ('db.execute(text(f"UPDATE wa_accounts SET a = 1, credentials_encrypted = :{x}"), p)', [False]),
    ('db.execute(text("INSERT INTO wa_accounts (id, credentials_encrypted) VALUES (:i, :c)"), p)',
     [False]),
    ('S = "UPDATE wa_accounts SET credentials_encrypted=:c"\n_save_token(db, S, p)\nrun(S)',
     [False]),
    ('S = "UPDATE wa_accounts SET credentials_encrypted=:c"\n_save_token(db, S, p)', [True]),
    ('text("UPDATE wa_accounts SET a = 1 WHERE credentials_encrypted = :used")', []),
    ('text("SELECT credentials_encrypted FROM wa_accounts")', []),
])
def test_the_scan_of_the_writes_sees_each_shape(code, want):
    assert [ok for _, ok in _ciphertext_writes(ast.parse(code))] == want
