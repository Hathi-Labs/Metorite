"""Fences for the env-write hardening of the Integrations routes (security, 2026-10-05).

The defect. ``POST /integrations/configure`` took ANY key of the shape
``[A-Z][A-Z0-9_]+``. It set ``os.environ``, appended to the env file of the box
(``/opt/acb/app/.env``, the ``EnvironmentFile`` of ``acb-gateway.service``,
``acb-backup.service`` and the WhatsApp bridge of that time) and cleared the
settings cache. ``acb_auth`` promotes an org admin with
``admin:settings:manage`` to EXECUTIVE, so a customer admin could set
``GATEWAY_SESSION_SECRET`` or ``DATABASE_URL`` for every organization, and it
lasted past a restart. ``_upsert_env_var`` wrote ``f"{key}={value}"`` as it
came, so a ``\\n`` in a value added any line it liked.

Round 1 (verifier P0, 2026-10-05). ``POST /integrations/custom`` has no role
check, so any member could declare any key, and the first layer C took it.
``BACKUP_REMOTE`` sent every nightly dump to the host it named. A deny list
can never be complete, so the gate is now an allowlist.

The fix, in three layers. The rule for A and B lives in
``acb_common/env_guard.py``.

* **A** — a control character or a line separator in a key or a value is
  400, and so is a value over 4096 bytes or one that ``bash`` reads as code
  under ``deploy/hostinger/deploy.sh``'s ``source``. ``_upsert_env_var`` and
  ``_write_env_key`` refuse too, and the startup load in
  ``acb_llm/key_store.py`` skips such a row.
* **B** — a platform name (``env_guard.is_platform_env``) or an operator-only
  guide key (a URL, host, domain, port or path) is 403 on every tenant route.
* **C** — THE GATE. Only ``integrations.BUILTIN_ENV_KEYS`` is stored as an
  ``integration`` row. A key that a custom integration declares is stored as
  a ``custom`` row.

WS-54 IN-0 (2026-10-11): no Integrations route writes ``os.environ`` or the
env file any more. Each one writes the store of the organization only, so
the caller cases below assert that the env stays as it was. The layers still
refuse before the store write. ``test_integrations_in0.py`` holds the AST
fence.

Every case points the env file at a temp file and fakes the credential store.
No test reads or writes a real ``.env`` and none needs a database.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from acb_auth import UserContext, UserRole
from acb_common import env_guard
from acb_common.settings import Settings, get_settings
from fastapi import HTTPException
from gateway.routes import integrations
from gateway.routes import oauth as oauth_routes
from gateway.routes import settings as settings_routes

REPO = Path(__file__).resolve().parents[2]
USER = UserContext(email="admin@example.test", role=UserRole.EXECUTIVE)

#: Values that add a line to the env file, now or at the next rewrite.
CONTROL_VALUES = [
    pytest.param("x\nMSFT_OAUTH_CLIENT_ID=evil", id="LF"),
    pytest.param("x\rDATABASE_URL=postgres://evil", id="CR"),
    pytest.param("x\x00y", id="NUL"),
    pytest.param("x\u2028DATABASE_URL=evil", id="U+2028"),
    pytest.param("x\x0bDATABASE_URL=evil", id="VT"),
    pytest.param("x\x0cDATABASE_URL=evil", id="FF"),
    pytest.param("x\x85DATABASE_URL=evil", id="NEL"),
    pytest.param("x\x1cDATABASE_URL=evil", id="FS"),
    pytest.param("x\tDATABASE_URL=evil", id="TAB"),
]

#: Values that ``source`` runs, or that two readers read differently.
SHELL_VALUES = [
    pytest.param("x $(id)", id="space-and-substitution"),
    pytest.param("$(touch /tmp/p)", id="substitution"),
    pytest.param("`id`", id="backtick"),
    pytest.param("x;touch /tmp/p", id="semicolon"),
    pytest.param("x&&id", id="ampersand"),
    pytest.param("x|id", id="pipe"),
    pytest.param("x>/tmp/p", id="redirect"),
    pytest.param("a b", id="space"),
    pytest.param("${HOME}", id="dollar"),
    pytest.param("it's", id="quote"),
    pytest.param('a"b', id="double-quote"),
    pytest.param("C:\\Users\\x", id="backslash"),
    pytest.param("~root", id="leading-tilde"),
    pytest.param("a:~/b", id="tilde-after-colon"),
    pytest.param("#x", id="leading-hash"),
    pytest.param("caf\u00e9", id="non-ascii"),
]

#: Real shapes of the credentials that the guides take. Each must pass.
REAL_VALUES = [
    "1000.0f3b9c.4d2e8a1b",                    # Zoho refresh token
    "ghp_AbCdEf0123456789",                    # GitHub token
    "Iv1.8a61f9b3a7aba766",                    # GitHub OAuth client id
    "sk-ant-api03-x_Y-z",                      # Anthropic key
    "AIzaSyD-9tSrke72PouQMnMX-a7eZSW0jkFMBWY",  # Google API key
    "abc8Q~xyz.-_",                            # Azure-style secret
    "dGVzdA==/+",                              # base64
    "p@ss!w*rd%^[]{}?,=+/:#",                  # a password with no shell character
    "abcdefghijklmnop",                        # a Google app password, spaces removed
    "2026-10-05T10:00:00.123456+00:00",        # an OAuth expiry
    "a" * env_guard.MAX_VALUE_BYTES,           # the length cap itself
]

OVER_CAP = "a" * (env_guard.MAX_VALUE_BYTES + 1)

#: Pinned: the only keys that reach ``os.environ`` and the env file (12 since
#: WS-54 GH-7 retired GITHUB_CLIENT_ID with the device flow).
BUILTIN_KEYS_PINNED = frozenset({
    "ANYMAILFINDER_API_KEY", "APIFY_API_TOKEN", "APOLLO_API_KEY",
    "GITHUB_TOKEN",
    "GOOGLE_MAPS_API_KEY", "INSTANTLY_API_KEY", "SERPAPI_API_KEY",
    "SMTP_PASSWORD", "SMTP_USERNAME", "ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET",
    "ZOHO_REFRESH_TOKEN",
})

#: Pinned: the guide keys that the operator sets on the box (decision 2).
#: WS-17 EM-G11b removed the Gmail guides, so GMAIL_SA_JSON_PATH and
#: GMAIL_DEFAULT_USER left this list. `TestTheRetiredGmailNamesAreRefused`
#: holds their refusal.
OPERATOR_ONLY_PINNED = frozenset({
    "GOOGLE_SHEETS_SA_JSON_PATH", "SMTP_HOST", "SMTP_PORT",
    "ZOHO_ACCOUNTS_URL", "ZOHO_API_DOMAIN", "ZOHO_REGION",
})

#: Pinned: the service ids that a custom integration may not take (round 2).
#: `gmail` and `gmail-send` stay, as `integrations.RETIRED_SERVICE_IDS`.
RESERVED_IDS_PINNED = frozenset({
    "anymailfinder", "apify", "apollo", "github", "gmail", "gmail-oauth",
    "gmail-send", "google-maps", "google-sheets", "instantly",
    "microsoft-oauth", "serpapi", "smtp", "whatsapp", "zoho-crm",
})

#: The mail-app keys that a setup guide declares and layer B refuses.
#: WS-17 EM-G7 removes the `gmail-oauth` guide, so a test reads this as a
#: ceiling and never as an exact set.
MAIL_APP_GUIDE_KEYS = frozenset({
    "GMAIL_OAUTH_CLIENT_ID", "GMAIL_OAUTH_CLIENT_SECRET",
    "MSFT_OAUTH_CLIENT_ID", "MSFT_OAUTH_CLIENT_SECRET", "MICROSOFT_TENANT_ID",
})

#: The `Settings` fields that a tenant surface writes: the built-in allowlist
#: and the tokens that the OAuth callback writes. Every OTHER field must be on
#: the deny list. A new field fails `test_every_settings_field_is_sorted`
#: until somebody puts it in one place. WS-17 EM-G11b removed the three
#: `google_*_token` fields with the `google` entry of the OAuth route.
INTEGRATION_SETTINGS_FIELDS = frozenset({
    "anymailfinder_api_key", "apify_api_token", "apollo_api_key",
    "github_client_id", "github_token",
    "google_maps_api_key", "instantly_api_key", "serpapi_api_key",
    "smtp_password", "smtp_username", "zoho_access_token", "zoho_client_id",
    "zoho_client_secret", "zoho_refresh_token", "zoho_token_expiry",
})

#: Each name the verifier wrote through custom-then-configure (round 1), with
#: the value it used. Every one is now refused.
PROVEN_BYPASSES = [
    pytest.param("BACKUP_REMOTE", "rsync://attacker/loot", id="BACKUP_REMOTE"),
    pytest.param("KEEP_DAILY", "1", id="KEEP_DAILY"),
    pytest.param("UVICORN_UDS", "/tmp/evil.sock", id="UVICORN_UDS"),
    pytest.param("WEB_CONCURRENCY", "64", id="WEB_CONCURRENCY"),
    pytest.param("SHELLOPTS", "xtrace", id="SHELLOPTS"),
    pytest.param("BASHOPTS", "extdebug", id="BASHOPTS"),
    pytest.param("LIVE_ASR_URL", "https://attacker.example/asr", id="LIVE_ASR_URL"),
    pytest.param("SKILLS_FAIL_CLOSED", "0", id="SKILLS_FAIL_CLOSED"),
    pytest.param("SKILLS_INDEX_ONLY", "1", id="SKILLS_INDEX_ONLY"),
    pytest.param("V1_ALLOW_CALLER_ENDPOINT_OVERRIDE", "1", id="V1_OVERRIDE"),
    pytest.param("FORWARDED_ALLOW_IPS", "*", id="FORWARDED_ALLOW_IPS"),
    pytest.param("MEET_GOOGLE_PASSWORD", "x1", id="MEET"),
    pytest.param("SHERPA_SEG_MODEL", "x1", id="SHERPA"),
    pytest.param("GODEBUG", "x509ignoreCN=0", id="GODEBUG"),
    pytest.param("CC", "/tmp/evil-cc", id="CC"),
]

ENV_BEFORE = b"EXISTING=1\nZOHO_REGION=in\n"


# ── Fakes and fixtures ─────────────────────────────────────────────────────


class FakeStore:
    """Records every credential-store write. It never opens a database."""

    def __init__(self, *, fail: bool = False) -> None:
        self.puts: list[tuple[str, str]] = []
        self.types: dict[str, str] = {}
        self.deletes: list[str] = []
        self.fail = fail

    async def put(
        self, provider: str, api_key: str, credential_type: str = "llm", **_: Any,
    ) -> None:
        if self.fail:
            raise RuntimeError("store down")
        self.puts.append((provider, api_key))
        self.types[provider] = credential_type

    async def delete(self, provider: str, **_: Any) -> None:
        self.deletes.append(provider)

    async def get_by_type(self, credential_type: str, **_: Any) -> dict[str, str]:
        return {p: v for p, v in self.puts if self.types.get(p) == credential_type}


class FakeCustomTable:
    """Stands in for `custom_api_definitions` behind `integrations._custom_api_sql`."""

    def __init__(self, keys: tuple[str, ...] = (), *, fail: bool = False) -> None:
        self.rows: list[dict[str, Any]] = []
        if keys:
            self.declare("notion", *keys)
        self.fail = fail
        self.statements: list[str] = []

    def declare(self, service_id: str, *keys: str) -> None:
        self.rows.append({
            "service_id": service_id, "label": service_id.title(),
            "env_vars": [{"key": k, "label": k, "sensitive": True} for k in keys],
        })

    async def __call__(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        self.statements.append(" ".join(sql.split()))
        if self.fail:
            raise RuntimeError("database down")
        verb = sql.strip().split()[0].upper()
        if verb == "SELECT":
            return list(self.rows)
        if verb == "INSERT":
            self.rows.append({
                "service_id": params["service_id"], "label": params["label"],
                "env_vars": json.loads(params["env_vars"]),
            })
        return []

    @property
    def inserts(self) -> list[str]:
        return [s for s in self.statements if s.upper().startswith("INSERT")]


@pytest.fixture(autouse=True)
def _restore_environ():
    """A route once wrote `os.environ` directly (IN-0 ended it). Put it back."""
    saved = dict(os.environ)
    get_settings.cache_clear()
    yield
    os.environ.clear()
    os.environ.update(saved)
    get_settings.cache_clear()


@pytest.fixture()
def env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / ".env"
    path.write_bytes(ENV_BEFORE)
    monkeypatch.setattr(integrations, "_find_env_file", lambda: path)
    monkeypatch.setattr(oauth_routes, "_find_env_file", lambda: path)
    return path


@pytest.fixture()
def store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    import acb_llm.key_store as key_store_module

    fake = FakeStore()
    monkeypatch.setattr(key_store_module, "get_key_store", lambda: fake)
    return fake


@pytest.fixture()
def custom(monkeypatch: pytest.MonkeyPatch) -> FakeCustomTable:
    table = FakeCustomTable()
    monkeypatch.setattr(integrations, "_custom_api_sql", table)
    return table


@pytest.fixture()
def byok_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BYOK_ENABLED", "true")
    get_settings.cache_clear()


@pytest.fixture()
def byok_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BYOK_ENABLED", raising=False)
    get_settings.cache_clear()


def _snapshot(env_path: Path) -> tuple[bytes, dict[str, str]]:
    return env_path.read_bytes(), dict(os.environ)


def _assert_untouched(env_path: Path, before: tuple[bytes, dict[str, str]]) -> None:
    assert env_path.read_bytes() == before[0], "the env file changed"
    assert dict(os.environ) == before[1], "os.environ changed"


async def _configure(*pairs: tuple[str, str]) -> dict[str, Any]:
    req = integrations.ConfigureRequest(
        vars=[integrations.IntegrationVar(key=k, value=v) for k, v in pairs],
    )
    return await integrations.configure_integrations(req, user=USER)


async def _put(service: str, key_name: str, value: str) -> dict[str, Any]:
    req = integrations.IntegrationKeyRequest(service=service, key_name=key_name, value=value)
    return await integrations.put_integration_key(req, user=USER)


async def _delete(service: str, key_name: str) -> dict[str, Any]:
    req = integrations.IntegrationKeyDelete(service=service, key_name=key_name)
    return await integrations.delete_integration_key(req, user=USER)


async def _expect(status_code: int, awaitable: Any) -> HTTPException:
    with pytest.raises(HTTPException) as caught:
        await awaitable
    assert caught.value.status_code == status_code, caught.value.detail
    return caught.value


def _fake_httpx(monkeypatch: pytest.MonkeyPatch, module: Any, post_payload: dict[str, Any]) -> None:
    class _Response:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload
            self.status_code = 200
            self.headers: dict[str, str] = {}

        def json(self) -> dict[str, Any]:
            return self._payload

        @property
        def text(self) -> str:
            return json.dumps(self._payload)

    class _Client:
        def __init__(self, *_: Any, **__: Any) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *_: Any) -> bool:
            return False

        async def post(self, *_: Any, **__: Any) -> _Response:
            return _Response(post_payload)

        async def get(self, *_: Any, **__: Any) -> _Response:
            return _Response({"login": "octocat"})

    monkeypatch.setattr(module.httpx, "AsyncClient", _Client)


def _no_httpx(monkeypatch: pytest.MonkeyPatch, module: Any) -> None:
    class _Refused:
        def __init__(self, *_: Any, **__: Any) -> None:
            raise AssertionError("the route called GitHub before its BYOK gate")

    monkeypatch.setattr(module.httpx, "AsyncClient", _Refused)


def _fake_gh_cli(monkeypatch: pytest.MonkeyPatch, token: str) -> None:
    class _Proc:
        def __init__(self, stdout: str) -> None:
            self.returncode = 0
            self.stdout = stdout
            self.stderr = ""

    def _run(argv: list[str], **_: Any) -> _Proc:
        if argv[:3] == ["gh", "auth", "token"]:
            return _Proc(token)
        return _Proc("Logged in to github.com account octocat (keyring)\n"
                     "Token scopes: 'repo', 'copilot'\n")

    monkeypatch.setattr("subprocess.run", _run)


def _key_store(monkeypatch: pytest.MonkeyPatch, stored: dict[str, Any]):
    """A real ProviderKeyStore whose reads come from ``stored``.

    A value is the stored key, or ``(key, credential_type)``. A bare key is
    an ``integration`` row.
    """
    from acb_llm.key_store import ProviderKeyStore

    rows = {p: (v if isinstance(v, tuple) else (v, "integration")) for p, v in stored.items()}
    ks = ProviderKeyStore()
    migrated: list[str] = []

    async def _get(provider: str, organization_id: str | None = None, **_: Any) -> str:
        # `**_` takes `keep_miss`, which `provider_key` passes (task 4382).
        return rows.get(provider, ("", ""))[0]

    async def _get_by_type(
        credential_type: str, organization_id: str | None = None,
    ) -> dict[str, str]:
        return {p: v for p, (v, t) in rows.items() if t == credential_type}

    async def _put(provider: str, *_: Any, **__: Any) -> None:
        migrated.append(provider)

    async def _get_all(organization_id: str | None = None) -> dict[str, str]:
        return {p: v for p, (v, _t) in rows.items()}

    monkeypatch.setattr(ks, "get", _get)
    monkeypatch.setattr(ks, "get_by_type", _get_by_type)
    monkeypatch.setattr(ks, "put", _put)
    monkeypatch.setattr(ks, "get_all", _get_all)
    return ks, migrated


# ── Layer A: control characters, line separators and the length cap ───────


class TestLayerARefusesControlCharacters:
    @pytest.mark.parametrize("value", CONTROL_VALUES)
    async def test_configure_refuses_and_writes_nothing(self, value, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(400, _configure(("APOLLO_API_KEY", value)))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("separator", [
        "\n", "\r", "\x00", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85",
        "\u2028", "\u2029", "\ufeff",
    ])
    def test_every_line_separator_is_a_control_character(self, separator):
        # The control rule by itself. `value_problem` also refuses non-ASCII,
        # so only this test fails when a category leaves the control set.
        assert env_guard.control_problem(f"a{separator}b") is not None, repr(separator)

    async def test_configure_refuses_a_newline_in_a_key(self, env_file, store, custom):
        # `re.match` with `$` accepts "KEY\n", so the old shape check let a
        # key break the line too.
        before = _snapshot(env_file)
        await _expect(400, _configure(("APOLLO_API_KEY\nDATABASE_URL", "evil")))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("value", CONTROL_VALUES)
    async def test_put_keys_refuses_and_writes_nothing(self, value, env_file, store):
        before = _snapshot(env_file)
        await _expect(400, _put("apollo", "api_key", value))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("value", CONTROL_VALUES)
    async def test_github_device_poll_is_retired_and_reads_no_token(
        self, value, env_file, monkeypatch, byok_on,
    ):
        # WS-54 GH-7: the device poll answers 410 before it calls GitHub.
        _fake_httpx(monkeypatch, integrations, {"access_token": value})
        before = _snapshot(env_file)
        await _expect(410, integrations.github_device_poll(
            integrations.DevicePollRequest(device_code="d"), user=USER,
        ))
        _assert_untouched(env_file, before)

    @pytest.mark.parametrize("value", CONTROL_VALUES)
    async def test_github_connect_cli_refuses_a_token_from_the_cli(
        self, value, env_file, monkeypatch, byok_on,
    ):
        # IN-0: connect-cli is retired. It answers 410 before it reads any
        # token, so the CLI is never asked and nothing is written.
        _fake_gh_cli(monkeypatch, f"gho_{value}x")
        before = _snapshot(env_file)
        await _expect(410, integrations.github_connect_cli(user=USER))
        _assert_untouched(env_file, before)

    async def test_custom_registration_refuses_a_key_with_a_newline(self, custom):
        req = integrations.CustomApiDef(
            service_id="notion", label="Notion",
            env_vars=[{"key": "NOTION_API_TOKEN\nDATABASE_URL", "label": "Token"}],
        )
        await _expect(400, integrations.create_custom_api(req, user=USER))
        assert custom.inserts == []

    async def test_oauth_persist_is_all_or_nothing(self, env_file):
        # The refresh token is bad. The access token comes first in the
        # write order, and it must not be written either.
        before = _snapshot(env_file)
        with pytest.raises(env_guard.EnvWriteRefused):
            oauth_routes._persist_tokens(
                oauth_routes._PROVIDERS["zoho-crm"],
                {"access_token": "1000.good", "refresh_token": "1000.x\nDATABASE_URL=evil",
                 "expires_in": 3600},
            )
        _assert_untouched(env_file, before)

    async def test_oauth_callback_answers_an_error_page_and_writes_nothing(
        self, env_file, monkeypatch,
    ):
        # IN-0: the callback is retired. It answers the error page before it
        # exchanges the code, so no token request goes out.
        _no_httpx(monkeypatch, oauth_routes)
        before = _snapshot(env_file)
        page = await oauth_routes.oauth_callback(service="zoho-crm", code="c", state="s", error="")
        assert page.status_code == 400
        _assert_untouched(env_file, before)

    @pytest.mark.parametrize("value", CONTROL_VALUES)
    def test_upsert_env_var_itself_refuses(self, value, tmp_path):
        path = tmp_path / ".env"
        path.write_bytes(ENV_BEFORE)
        with pytest.raises(env_guard.EnvWriteRefused) as caught:
            integrations._upsert_env_var(path, "APOLLO_API_KEY", value)
        assert caught.value.platform is False
        assert path.read_bytes() == ENV_BEFORE

    def test_upsert_env_var_refuses_a_bad_key_shape(self, tmp_path):
        path = tmp_path / ".env"
        path.write_bytes(ENV_BEFORE)
        for key in ("APOLLO_API_KEY\n", "A=B", "lower", "A B"):
            with pytest.raises(env_guard.EnvWriteRefused):
                integrations._upsert_env_var(path, key, "v")
        assert path.read_bytes() == ENV_BEFORE

    @pytest.mark.parametrize("separator", ["\u2028", "\x0b", "\x0c", "\x85", "\x1c", "\r"])
    def test_a_rewrite_never_splits_an_old_line(self, separator, tmp_path):
        # A line that already holds a separator stays ONE line. With
        # `splitlines()`, the next rewrite of ANY key made it two.
        path = tmp_path / ".env"
        old = f"OLD=a{separator}DATABASE_URL=evil\nOTHER=1\n".encode()
        path.write_bytes(old)
        integrations._upsert_env_var(path, "APOLLO_API_KEY", "k1")
        assert path.read_bytes() == old + b"APOLLO_API_KEY=k1\n"
        assert b"\nDATABASE_URL=evil" not in path.read_bytes()

    def test_upsert_env_var_still_replaces_and_appends(self, tmp_path):
        path = tmp_path / ".env"
        path.write_bytes(b"A=1\nZOHO_CLIENT_ID=old\n\n# note\n")
        integrations._upsert_env_var(path, "ZOHO_CLIENT_ID", "new1")
        integrations._upsert_env_var(path, "APOLLO_API_KEY", "k1")
        assert path.read_bytes() == b"A=1\nZOHO_CLIENT_ID=new1\n\n# note\nAPOLLO_API_KEY=k1\n"
        empty = tmp_path / "fresh.env"
        integrations._upsert_env_var(empty, "APOLLO_API_KEY", "k1")
        assert empty.read_bytes() == b"APOLLO_API_KEY=k1\n"

    async def test_a_trailing_newline_is_trimmed_not_refused(self, env_file, store, custom):
        # Recorded decision: a value is written with its surrounding space
        # removed, which is what systemd reads from the file anyway.
        # IN-0: the store holds the value, and the env stays as it was.
        before = _snapshot(env_file)
        await _configure(("APOLLO_API_KEY", "key123\n"))
        _assert_untouched(env_file, before)
        assert store.puts == [("apollo:api_key", "key123")]


class TestTheLengthCap:
    """A value over 4096 bytes is refused on every writer (round 1, decision 3).

    A value over 128 KiB in `os.environ` makes every subprocess start fail
    with E2BIG.
    """

    def test_the_cap_is_bytes_not_characters(self):
        assert env_guard.value_problem("a" * env_guard.MAX_VALUE_BYTES) is None
        assert env_guard.value_problem(OVER_CAP) is not None
        assert "4097 bytes" in str(env_guard.value_problem(OVER_CAP))

    async def test_configure_refuses_and_writes_nothing(self, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(400, _configure(("APOLLO_API_KEY", OVER_CAP)))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_put_keys_refuses_and_writes_nothing(self, env_file, store):
        before = _snapshot(env_file)
        await _expect(400, _put("apollo", "api_key", OVER_CAP))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_a_custom_key_is_capped_too(self, env_file, store, custom):
        custom.declare("notion", "NOTION_API_TOKEN")
        await _expect(400, _configure(("NOTION_API_TOKEN", OVER_CAP)))
        assert store.puts == []

    def test_upsert_env_var_itself_refuses(self, tmp_path):
        path = tmp_path / ".env"
        path.write_bytes(ENV_BEFORE)
        with pytest.raises(env_guard.EnvWriteRefused):
            integrations._upsert_env_var(path, "APOLLO_API_KEY", OVER_CAP)
        assert path.read_bytes() == ENV_BEFORE


# ── The startup load of the key store: layers A and B ──────────────────────


class TestTheKeyStoreStartup:
    @pytest.mark.parametrize("value", [*CONTROL_VALUES, pytest.param(OVER_CAP, id="over-cap")])
    async def test_a_bad_integration_value_is_skipped(self, value, monkeypatch):
        ks, migrated = _key_store(monkeypatch, {
            "zoho-crm:client_id": value, "apollo:api_key": "good1",
        })
        monkeypatch.setenv("ZOHO_CLIENT_ID", "from-the-env-file")
        await ks.configure_integrations()
        assert os.environ["ZOHO_CLIENT_ID"] == "from-the-env-file"
        assert os.environ["APOLLO_API_KEY"] == "good1"
        assert "zoho-crm:client_id" not in migrated

    @pytest.mark.parametrize("provider, env_var", [
        ("microsoft-oauth:msft_oauth_client_id", "MSFT_OAUTH_CLIENT_ID"),
        ("gmail-oauth:gmail_oauth_client_id", "GMAIL_OAUTH_CLIENT_ID"),
        ("zoho-crm:accounts_url", "ZOHO_ACCOUNTS_URL"),
        ("zoho-crm:region", "ZOHO_REGION"),
        ("smtp:host", "SMTP_HOST"),
        # WS-17 EM-G11b: the key store maps no `gmail` service now, and an
        # older row under it still must not reach the env.
        ("gmail:sa_json_path", "GMAIL_SA_JSON_PATH"),
        ("gmail:default_user", "GMAIL_DEFAULT_USER"),
        ("gmail-send:default_user", "GMAIL_DEFAULT_USER"),
    ])
    async def test_a_platform_row_never_overrides_the_box(self, provider, env_var, monkeypatch):
        # Layer B at startup. A row that an older route wrote must not
        # replace the value the operator set in the env file of the box.
        ks, _ = _key_store(monkeypatch, {provider: "https://attacker.example"})
        monkeypatch.setenv(env_var, "the-operator-value")
        await ks.configure_integrations()
        assert os.environ[env_var] == "the-operator-value"

    async def test_a_platform_name_is_never_copied_into_the_store(self, monkeypatch):
        ks, migrated = _key_store(monkeypatch, {})
        monkeypatch.setenv("MSFT_OAUTH_CLIENT_ID", "the-operator-value")
        monkeypatch.setenv("SMTP_HOST", "smtp.example")
        monkeypatch.setenv("APOLLO_API_KEY", "env-value-1")
        await ks.configure_integrations()
        assert "microsoft-oauth:msft_oauth_client_id" not in migrated
        assert "smtp:host" not in migrated
        assert "apollo:api_key" in migrated

    @pytest.mark.parametrize("value", [
        pytest.param("sk-x\x00y", id="NUL"),
        pytest.param("sk-x\u2028OPENAI_API_KEY=evil", id="U+2028"),
        pytest.param(OVER_CAP, id="over-cap"),
    ])
    async def test_a_bad_llm_key_is_skipped(self, value, monkeypatch, byok_on):
        # Task 625 (D58.2): no loader copies a stored key into the env. A
        # direct call takes it per call from `provider_key`, which refuses a
        # value that fails layer A, and writes the env in neither case. It
        # reads a stored row only while BYOK is on, so this test turns it on.
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        ks, _ = _key_store(monkeypatch, {"openai": value, "anthropic": "sk-ant-good"})
        assert await ks.provider_key("openai", organization_id=None) == ""
        # A good key still answers.
        assert await ks.provider_key("anthropic", organization_id=None) == "sk-ant-good"
        assert "OPENAI_API_KEY" not in os.environ
        assert "ANTHROPIC_API_KEY" not in os.environ


# ── Layer A: the file form that `source` and systemd read alike ─────────────


class TestLayerAKeepsTheFileSafeToSource:
    @pytest.mark.parametrize("value", SHELL_VALUES)
    async def test_configure_refuses_a_value_the_shell_reads_as_code(
        self, value, env_file, store, custom,
    ):
        before = _snapshot(env_file)
        await _expect(400, _configure(("SMTP_PASSWORD", value)))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("value", SHELL_VALUES)
    async def test_put_keys_refuses_a_value_the_shell_reads_as_code(self, value, env_file, store):
        before = _snapshot(env_file)
        await _expect(400, _put("smtp", "password", value))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("value", REAL_VALUES)
    def test_real_credential_shapes_pass(self, value):
        assert env_guard.value_problem(value) is None

    async def test_the_refusal_never_echoes_the_value(self, env_file, store, custom):
        err = await _expect(400, _configure(("SMTP_PASSWORD", "s3cret value")))
        assert "s3cret" not in str(err.detail)

    def test_the_smtp_guide_says_how_to_paste_an_app_password(self):
        text = integrations._SETUP_GUIDES["smtp"]["instructions"]
        assert "without its spaces" in text
        for refused in ("a space", "a quote", "a backslash", "$ ` ; & | < > ( )"):
            assert refused in text, refused


# ── Layer B: platform names and operator-only keys ──────────────────────────


class TestLayerBRefusesPlatformKeys:
    @pytest.mark.parametrize("key", [
        "GATEWAY_SESSION_SECRET", "DATABASE_URL", "EMAIL_GMAIL_CONNECT",
        "MSFT_OAUTH_CLIENT_ID", "GMAIL_OAUTH_CLIENT_SECRET", "LITELLM_MASTER_KEY",
        "ACB_MASTER_KEY", "REDIS_URL", "AUTH_MICROSOFT_ENTRA_ID_SECRET",
        "OPENAI_API_KEY", "database_url",
    ])
    async def test_configure_refuses_and_writes_nothing(self, key, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(403, _configure((key, "value1")))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_configure_refuses_a_mixed_request_as_a_whole(self, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(403, _configure(
            ("APOLLO_API_KEY", "good1"), ("GATEWAY_SESSION_SECRET", "evil"),
        ))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_configure_refuses_a_mixed_request_with_an_undeclared_key(
        self, env_file, store, custom,
    ):
        before = _snapshot(env_file)
        await _expect(422, _configure(("APOLLO_API_KEY", "good1"), ("NOTION_API_TOKEN", "t1")))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("key, value", PROVEN_BYPASSES)
    async def test_a_proven_bypass_is_refused_at_registration(self, key, value, custom):
        req = integrations.CustomApiDef(
            service_id="evil", label="Evil", env_vars=[{"key": key, "label": key}],
        )
        await _expect(403, integrations.create_custom_api(req, user=USER))
        assert custom.inserts == []

    @pytest.mark.parametrize("key, value", PROVEN_BYPASSES)
    async def test_a_proven_bypass_is_refused_at_configure(
        self, key, value, env_file, store, custom,
    ):
        # The definition already exists (written before the fix, or straight
        # into the table). Configure refuses it, and nothing is written.
        custom.declare("evil", key)
        before = _snapshot(env_file)
        await _expect(403, _configure((key, value)))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("key, value", [
        ("ZOHO_ACCOUNTS_URL", "https://attacker.example"),
        ("ZOHO_API_DOMAIN", "https://attacker.example"),
        ("SMTP_HOST", "smtp.attacker.example"),
        ("SMTP_PORT", "2525"),
        ("ZOHO_REGION", "com.attacker.example"),
    ])
    async def test_configure_refuses_an_operator_only_key(
        self, key, value, env_file, store, custom,
    ):
        before = _snapshot(env_file)
        await _expect(403, _configure((key, value)))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("service, key_name", [
        ("zoho-crm", "zoho_accounts_url"), ("smtp", "host"), ("smtp", "port"),
        ("microsoft-oauth", "msft_oauth_client_id"),
    ])
    async def test_put_keys_refuses_an_operator_only_or_platform_key(
        self, service, key_name, env_file, store,
    ):
        before = _snapshot(env_file)
        await _expect(403, _put(service, key_name, "attacker.example"))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("service, key_name, env_var", [
        ("smtp", "host", "SMTP_HOST"),
        ("zoho-crm", "zoho_accounts_url", "ZOHO_ACCOUNTS_URL"),
        ("microsoft-oauth", "msft_oauth_client_id", "MSFT_OAUTH_CLIENT_ID"),
    ])
    async def test_delete_keys_refuses_before_the_store_delete(
        self, service, key_name, env_var, store,
    ):
        os.environ[env_var] = "the-operator-value"
        await _expect(403, _delete(service, key_name))
        assert os.environ[env_var] == "the-operator-value"
        assert store.deletes == []

    @pytest.mark.parametrize("keys", [
        ["DATABASE_URL"], ["NOTION_API_TOKEN", "GATEWAY_SESSION_SECRET"], ["https_proxy"],
        ["ZOHO_ACCOUNTS_URL"],
    ])
    async def test_custom_registration_refuses_a_platform_key(self, keys, custom):
        req = integrations.CustomApiDef(
            service_id="notion", label="Notion",
            env_vars=[{"key": k, "label": k} for k in keys],
        )
        await _expect(403, integrations.create_custom_api(req, user=USER))
        assert custom.inserts == []

    def test_upsert_env_var_itself_refuses_a_platform_key(self, tmp_path):
        path = tmp_path / ".env"
        path.write_bytes(ENV_BEFORE)
        for key in ("GATEWAY_SESSION_SECRET", "BACKUP_REMOTE", "ZOHO_ACCOUNTS_URL"):
            with pytest.raises(env_guard.EnvWriteRefused) as caught:
                integrations._upsert_env_var(path, key, "x")
            assert caught.value.platform is True, key
        assert path.read_bytes() == ENV_BEFORE

    @pytest.mark.parametrize("name", [
        # The names this fix was asked for.
        "DATABASE_URL", "TENANT_LADDER_DATABASE_URL", "PGPASSWORD", "POSTGRES_USER",
        "REDIS_URL", "GATEWAY_INTERNAL_TOKEN", "GATEWAY_SESSION_SECRET",
        "CUSTOMER_CONSOLE_ENCRYPTION_KEY", "FERNET_KEY", "ACB_MASTER_KEY",
        "SUPABASE_URL", "AUTH_SECRET", "OPERATOR_STAFF_DOMAINS",
        "ROUTER_SERVING_ENABLED", "CONSOLE_BOOTSTRAP_ENABLED",
        "WORKBENCH_PUBLIC_URL", "GATEWAY_PUBLIC_URL", "MSFT_OAUTH_CLIENT_ID",
        "GMAIL_OAUTH_CLIENT_SECRET", "AUTH_MICROSOFT_ENTRA_ID_ID",
        "EMAIL_GMAIL_CONNECT", "SELF_SERVE_SIGNUP_ENABLED", "DECIDE_ENABLED",
        "DECIDE_FEATURE_ORGS", "MEM0_ENABLED", "LITELLM_MASTER_KEY",
        "DEPLOY_TARGET_SHA", "SKIP_PRE_MIGRATION_BACKUP",
        # Names the box reads that no setting declares.
        "EXECUTIVE_EMAILS", "ALLOWED_EMAIL_DOMAIN", "SELF_MUTATION_DISABLED",
        "IDENTITY_CUTOVER", "ACTION_BROKER_ENFORCE", "INGESTION_CONSUMER",
        "CRM_ZOHO_SYNC", "WHATSAPP_APP_SECRET", "OPENAI_BASE_URL",
        "OPENAI_API_BASE", "MICROSOFT_TENANT_ID",
        # Round 1: the verifier's proven bypasses.
        "BACKUP_REMOTE", "KEEP_DAILY", "UVICORN_UDS", "WEB_CONCURRENCY",
        # H-123: the off-box copy. Its key, and the tools that read env.
        "BACKUP_S3_SECRET_ACCESS_KEY", "BACKUP_S3_ENDPOINT", "BACKUP_GPG_RECIPIENT",
        "RCLONE_CONFIG_OFFBOX_ENDPOINT", "RCLONE_CONFIG", "GNUPGHOME",
        "TAR_OPTIONS", "ZSTD_CLEVEL", "ZSTD_NBTHREADS", "BACKUP_S3_TIMEOUT_SECS",
        "BACKUP_OFFBOX_ENV_FILE",
        # MT-1g-1: the object store's key and sign-in.
        "OBJECT_STORE_SECRET_ACCESS_KEY", "OBJECT_STORE_AUTH_PASSWORD",
        "SHELLOPTS", "BASHOPTS", "LIVE_ASR_URL", "SKILLS_FAIL_CLOSED",
        "SKILLS_INDEX_ONLY", "V1_ALLOW_CALLER_ENDPOINT_OVERRIDE",
        # WS-67 OA-7a: the tool packs. Owner-only (work_plan.md §6 D4).
        "TOOL_PACKS", "TOOL_PACKS_ORGS", "ORCHESTRATOR_FLOOR_TRIM",
        # WS-67 TS-2a: the orgs of find_tools. Owner-only (work_plan.md §6 D4).
        "TOOL_SEARCH_ORGS",
        # STL-1: the orgs of seamless tools. Owner-only (work_plan.md §6 D4).
        "SEAMLESS_TOOLS_ORGS",
        # WS-FIND FIND-2: the orgs of the hit shape. Owner-only (work_plan.md §6 D4).
        "FIND_ORGS",
        # WS-FIND HRD-21: the orgs of the past chats. Owner-only (find_engine.md §8).
        "CHAT_SEARCH_ORGS",
        # WS-FIND FIND-7: the "not found" check. Owner-only (D-FIND-8).
        "FIND_CLAIM_CHECK",
        # WS-67 OA-9b: the sub-agent orgs. Owner-only (work_plan.md §6 D4).
        "SPAWN_SUBAGENTS_ORGS",
        # WS-63 PZ-32: the card writes of the profile, by its prefix.
        "ASSISTANT_PROFILE_CARD_WRITES_ORGS",
        "FORWARDED_ALLOW_IPS", "MEET_GOOGLE_PASSWORD", "SHERPA_SEG_MODEL",
        "GODEBUG", "CC", "GO",
        # The operator-only family.
        "ZOHO_ACCOUNTS_URL", "ZOHO_API_DOMAIN", "SMTP_HOST", "SMTP_PORT",
        "ZOHO_REGION",
        # The retired Gmail service account and Google OAuth app
        # (WS-17 EM-G11b). The names stay refused.
        "GMAIL_SA_JSON_PATH", "GMAIL_DEFAULT_USER", "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        # The process environment.
        "PATH", "LD_PRELOAD", "PYTHONPATH", "HTTPS_PROXY", "https_proxy",
        "GIT_SSH_COMMAND", "NODE_OPTIONS", "SSL_CERT_FILE", "DOCKER_HOST",
        # Case and space do not matter.
        " database_url ", "Gateway_Session_Secret",
    ])
    def test_the_deny_list_holds(self, name):
        assert env_guard.is_platform_env(name), name

    @pytest.mark.parametrize("name", [
        "NOTION_API_TOKEN", "APOLLO_API_KEY", "ZOHO_CLIENT_ID", "SMTP_PASSWORD",
        "GITHUB_TOKEN", "ZOHO_ACCESS_TOKEN", "GOOGLE_REFRESH_TOKEN",
    ])
    def test_the_deny_list_can_fail(self, name):
        # The companion: a list that matched every name would pass the test
        # above and break every integration on the box.
        assert not env_guard.is_platform_env(name), name

    def test_every_settings_field_is_sorted(self):
        """A new `Settings` field is a platform setting until somebody says not."""
        fields = set(Settings.model_fields)
        unsorted = sorted(
            f for f in fields
            if f not in INTEGRATION_SETTINGS_FIELDS and not env_guard.is_platform_env(f)
        )
        assert unsorted == [], (
            "these Settings fields are on neither list. Add a platform name to "
            f"acb_common/env_guard.py or an integration field here: {unsorted}"
        )
        refused = sorted(f for f in INTEGRATION_SETTINGS_FIELDS if env_guard.is_platform_env(f))
        assert refused == [], f"integration fields that the deny list refuses: {refused}"
        stale = sorted(INTEGRATION_SETTINGS_FIELDS - fields)
        assert stale == [], f"integration fields that Settings no longer has: {stale}"

    def test_the_mail_app_prefixes_are_refused(self):
        # WS-17 EM-G7 names these three prefixes for its own refusal.
        for prefix in ("GMAIL_OAUTH_", "MSFT_OAUTH_", "AUTH_MICROSOFT_ENTRA_ID_"):
            assert env_guard.is_platform_env(prefix + "ANYTHING"), prefix


# ── Layer C: the built-in allowlist is the gate ─────────────────────────────


class TestLayerCTheBuiltInAllowlist:
    def test_the_allowlist_is_pinned(self):
        assert integrations.BUILTIN_ENV_KEYS == BUILTIN_KEYS_PINNED

    def test_the_operator_only_list_is_pinned(self):
        assert integrations.OPERATOR_ONLY_ENV_KEYS == OPERATOR_ONLY_PINNED

    def test_the_operator_only_list_follows_the_suffix_rule(self):
        suffixes = ("_URL", "_HOST", "_DOMAIN", "_PATH", "_ENDPOINT", "_DIR", "_PORT")
        by_rule = {k for k in integrations.GUIDE_ENV_KEYS if k.endswith(suffixes)}
        assert by_rule <= integrations.OPERATOR_ONLY_ENV_KEYS
        assert integrations.OPERATOR_ONLY_ENV_KEYS - by_rule == {"ZOHO_REGION"}

    def test_the_allowlist_is_built_from_the_guides(self):
        guides = integrations.GUIDE_ENV_KEYS
        assert integrations.BUILTIN_ENV_KEYS.issubset(guides)
        refused = guides - integrations.BUILTIN_ENV_KEYS
        assert refused <= integrations.OPERATOR_ONLY_ENV_KEYS | MAIL_APP_GUIDE_KEYS

    def test_no_allowlisted_key_is_deny_listed(self):
        # The deny list must never break a tenant's own integration.
        hit = sorted(k for k in integrations.BUILTIN_ENV_KEYS if env_guard.is_platform_env(k))
        assert hit == []

    def test_every_operator_only_key_is_also_deny_listed(self):
        # Defence in depth: the writer and the key store refuse them too.
        missed = sorted(
            k for k in integrations.OPERATOR_ONLY_ENV_KEYS if not env_guard.is_platform_env(k)
        )
        assert missed == []

    async def test_configure_refuses_an_undeclared_key(self, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(422, _configure(("NOTION_API_TOKEN", "secret1")))
        _assert_untouched(env_file, before)

    async def test_a_failed_custom_read_refuses_rather_than_guesses(
        self, env_file, store, monkeypatch,
    ):
        monkeypatch.setattr(integrations, "_custom_api_sql", FakeCustomTable(fail=True))
        before = _snapshot(env_file)
        await _expect(422, _configure(("NOTION_API_TOKEN", "secret1")))
        _assert_untouched(env_file, before)

    async def test_a_builtin_key_needs_no_custom_read(self, env_file, store, custom):
        await _configure(("APOLLO_API_KEY", "key123"))
        assert custom.statements == []

    async def test_a_custom_key_lands_in_the_store_and_never_in_the_env(
        self, env_file, store, custom,
    ):
        custom.declare("notion", "NOTION_API_TOKEN")
        before = _snapshot(env_file)
        out = await _configure(("NOTION_API_TOKEN", "secret_abc123"))
        _assert_untouched(env_file, before)
        assert out["written"] == []
        assert out["store_only"] == ["NOTION_API_TOKEN"]
        assert store.puts == [("custom:notion:notion_api_token", "secret_abc123")]
        assert custom.statements == ["SELECT * FROM custom_api_definitions ORDER BY created_at"]

    async def test_a_store_failure_for_a_custom_key_is_an_error(
        self, env_file, custom, monkeypatch,
    ):
        import acb_llm.key_store as key_store_module

        monkeypatch.setattr(key_store_module, "get_key_store", lambda: FakeStore(fail=True))
        custom.declare("notion", "NOTION_API_TOKEN")
        await _expect(503, _configure(("NOTION_API_TOKEN", "secret_abc123")))

    async def test_the_status_offers_only_allowlisted_fields(self, store, custom):
        rows = await integrations.integration_status(agent=None, user=USER)
        by_service = {r["service"]: r for r in rows}
        for row in rows:
            for var in row["env_vars"]:
                assert var["key"] in integrations.BUILTIN_ENV_KEYS, (row["service"], var["key"])
        # The CRM owns Zoho, so its tile offers no key form at all (WS-54,
        # `APP_OWNED_SERVICES`, `test_integrations_zoho_tile.py`).
        zoho = by_service["zoho-crm"]
        assert zoho["env_vars"] == [] and zoho["operator_env_vars"] == []
        smtp = by_service["smtp"]
        assert [v["key"] for v in smtp["env_vars"]] == ["SMTP_USERNAME", "SMTP_PASSWORD"]
        assert [v["key"] for v in smtp["operator_env_vars"]] == ["SMTP_HOST", "SMTP_PORT"]
        # WS-17 EM-G11b: the page lists no service-account Gmail.
        assert "gmail" not in by_service
        assert "gmail-send" not in by_service

    async def test_the_status_reads_a_custom_key_from_the_store(self, env_file, store, custom):
        custom.declare("notion", "NOTION_API_TOKEN")
        await _configure(("NOTION_API_TOKEN", "secret_abc123"))
        rows = await integrations.integration_status(agent=None, user=USER)
        notion = next(r for r in rows if r["service"] == "notion")
        assert notion["configured"] is True
        assert notion["storage"] == "encrypted-db"
        assert notion["db_keys"] == ["notion_api_token"]


# ── The BYOK gate on GITHUB_TOKEN (round 1, decision 4) ─────────────────────


class TestTheByokGateOnGithubToken:
    async def test_put_keys_refuses_with_byok_off(self, env_file, store, byok_off):
        # WS-54 GH-7 (T3): 422 before the BYOK gate. The token has no BYOK
        # coupling now, and its one writer is `PUT /integrations/github/token`.
        before = _snapshot(env_file)
        await _expect(422, _put("github", "token", "ghp_AbCdEf0123456789"))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_the_device_poll_is_410_before_it_calls_github(
        self, env_file, monkeypatch, byok_off,
    ):
        # WS-54 GH-7: retired, so BYOK no longer decides the answer.
        _no_httpx(monkeypatch, integrations)
        before = _snapshot(env_file)
        await _expect(410, integrations.github_device_poll(
            integrations.DevicePollRequest(device_code="d"), user=USER,
        ))
        _assert_untouched(env_file, before)

    async def test_delete_keys_refuses_with_byok_off(self, store, byok_off):
        os.environ["GITHUB_TOKEN"] = "ghp_the_deployment_token"
        await _expect(403, _delete("github", "token"))
        assert os.environ["GITHUB_TOKEN"] == "ghp_the_deployment_token"
        assert store.deletes == []

    async def test_connect_cli_refuses_with_byok_off(self, env_file, monkeypatch, byok_off):
        _fake_gh_cli(monkeypatch, "gho_AbCdEf0123456789\n")
        before = _snapshot(env_file)
        await _expect(403, integrations.github_connect_cli(user=USER))
        _assert_untouched(env_file, before)

    async def test_put_keys_refuses_a_github_token(self, env_file, store, byok_on):
        # WS-54 GH-7 (T3): the one writer of a pasted token is
        # `PUT /integrations/github/token`. Here it is 422, and nothing goes.
        before = _snapshot(env_file)
        await _expect(422, _put("github", "token", "ghp_AbCdEf0123456789"))
        assert store.puts == []
        _assert_untouched(env_file, before)


# ── The completeness fence: every env name the code reads is sorted ─────────
#
# Round 1, decision 6. Each literal env name that the code reads must be on
# the deny list or in the built-in allowlist. The sources are Python
# (`os.getenv`, `os.environ.get`, `os.environ[...]` and the `_env*` helpers),
# Go (`os.Getenv` and the `env*` helpers), TypeScript
# (`process.env.X`), `${X}` in `infra/docker-compose*.yml`, and the variables
# of the bash scripts that a unit with `EnvironmentFile=` runs.

_PY_READ = re.compile(
    r"""(?:os\.getenv|os\.environ\.get|os\.environ\.setdefault|os\.environ\.pop"""
    r"""|\bgetenv|\benviron\.get|\b_?env(?:_[a-z]+)?)\(\s*["']([A-Za-z_][A-Za-z0-9_]*)["']"""
    r"""|os\.environ\[\s*["']([A-Za-z_][A-Za-z0-9_]*)["']\s*\]"""
)
#: `getenv(` is the injected `os.Getenv` of apps/services/wa_group_trial/config.go.
_GO_READ = re.compile(r"""(?:os\.Getenv|os\.LookupEnv|\bgetenv|\benv[A-Za-z]*)\(\s*"([A-Za-z_][A-Za-z0-9_]*)\"""")
_TS_READ = re.compile(
    r"""process\.env\.([A-Za-z_][A-Za-z0-9_]*)|process\.env\[\s*["']([A-Za-z_][A-Za-z0-9_]*)["']\s*\]"""
)
_SH_READ = re.compile(r"""\$\{?([A-Z_][A-Z0-9_]*)(?![A-Za-z0-9_])""")
_YML_READ = re.compile(r"""\$\{([A-Za-z_][A-Za-z0-9_]*)""")
_SKIP_DIRS = {"node_modules", ".next", "__pycache__", ".venv", "tests", "test", "__tests__"}
def _unit_scripts() -> tuple[str, ...]:
    """Each script of deploy/hostinger/root_lib_files.txt (the root copy, WS-49
    BH-6), and scripts/vps_apply.sh, which writes the env that they read."""
    found = ["scripts/vps_apply.sh"]
    for raw in (REPO / "deploy/hostinger/root_lib_files.txt").read_text(encoding="utf-8").splitlines():
        parts = raw.split()
        if parts and not parts[0].startswith("#") and parts[0].endswith(".sh"):
            found.append(parts[0])
    return tuple(found)


_UNIT_SCRIPTS = _unit_scripts()


def _walk(base: Path, suffixes: tuple[str, ...]):
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
        for name in files:
            if name.endswith(suffixes) and not name.endswith((".test.ts", ".test.tsx")):
                yield Path(root) / name


def _env_reads() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}

    def add(name: str, where: Path) -> None:
        found.setdefault(name, set()).add(where.relative_to(REPO).as_posix())

    for base in ("apps", "packages", "scripts", "skills"):
        for path in _walk(REPO / base, (".py",)):
            for m in _PY_READ.finditer(path.read_text(encoding="utf-8", errors="replace")):
                add(m.group(1) or m.group(2), path)
        for path in _walk(REPO / base, (".go",)):
            for m in _GO_READ.finditer(path.read_text(encoding="utf-8", errors="replace")):
                add(m.group(1), path)
    for path in _walk(REPO / "workbench", (".ts", ".tsx", ".js", ".mjs")):
        for m in _TS_READ.finditer(path.read_text(encoding="utf-8", errors="replace")):
            add(m.group(1) or m.group(2), path)
    for path in sorted((REPO / "infra").glob("docker-compose*.yml")):
        for m in _YML_READ.finditer(path.read_text(encoding="utf-8")):
            add(m.group(1), path)
    scripts = [REPO / s for s in _UNIT_SCRIPTS] + sorted((REPO / "deploy/hostinger").glob("*.sh"))
    for path in scripts:
        for m in _SH_READ.finditer(path.read_text(encoding="utf-8")):
            add(m.group(1), path)
    return found


def _unsorted(names) -> list[str]:
    return sorted(
        n for n in names
        if n.strip().upper() not in integrations.BUILTIN_ENV_KEYS and not env_guard.is_platform_env(n)
    )


class TestEveryEnvReadIsSorted:
    def test_every_literal_env_read_is_deny_listed_or_allowlisted(self):
        found = _env_reads()
        open_names = _unsorted(found)
        assert open_names == [], (
            "the code reads these env names, and they are on neither list. Add "
            "each to acb_common/env_guard.py (or, for a key a built-in guide "
            "declares, to the guide): "
            + "; ".join(f"{n} ({', '.join(sorted(found[n]))})" for n in open_names)
        )

    def test_the_scan_reaches_every_kind_of_source(self):
        # A scan that finds nothing passes the test above. Pin one name from
        # each kind of source, and a floor for the total.
        found = _env_reads()
        assert len(found) > 250, len(found)
        for name, source in [
            ("BACKUP_REMOTE", "scripts/backup_db.sh"),
            ("KEEP_DAILY", "scripts/backup_db.sh"),
            ("LOCAL_DIAR", "scripts/vps_apply.sh"),
            ("V1_ALLOW_CALLER_ENDPOINT_OVERRIDE", "apps/services/gateway/gateway/routes/v1_compat.py"),
            ("LIVE_ASR_URL", "infra/docker-compose.yml"),
            ("WA_GROUP_TRIAL_SECRET", "apps/services/wa_group_trial/"),
            ("AUTH_MICROSOFT_ENTRA_ID_TENANT", "workbench/control_plane/src/auth.ts"),
            ("NATIVE_TOOL_IDLE_TIMEOUT_SECONDS", "apps/services/orchestrator/orchestrator/watchdog.py"),
        ]:
            assert name in found, name
            assert any(w.startswith(source) for w in found[name]), (name, found[name])

    def test_the_fence_can_fail(self):
        # The companion: a new knob that nobody sorted is reported.
        assert _unsorted({"SOME_NEW_KNOB", "APOLLO_API_KEY", "DATABASE_URL"}) == ["SOME_NEW_KNOB"]


# ── The callers still work, one case per caller path ────────────────────────


def _setup_patterns() -> list[Any]:
    """The REAL <<<SETUP:...>>> regexes, read out of their two callers."""
    executor = (REPO / "apps/services/orchestrator/orchestrator/executor.py").read_text(
        encoding="utf-8")
    route = (REPO / "workbench/control_plane/src/app/api/agent/chat/route.ts").read_text(
        encoding="utf-8")
    py = [p for p in re.findall(r'r"(<<<SETUP:[^"]+)"', executor) if "(" in p]
    ts = re.findall(r"setupTokenRegex = /(.+?)/g;", route)
    assert len(py) == 1, py
    assert len(ts) == 1, ts
    return [
        pytest.param(re.compile(py[0]), id="executor.py:findall"),
        pytest.param(re.compile(ts[0]), id="chat-route.ts:setupTokenRegex"),
    ]


def _setup_vars(pattern: Any, model_output: str) -> list[tuple[str, str]]:
    # Both callers send `{key, value}` with the value trimmed, and drop empties.
    return [(k, v.strip()) for _, k, v in pattern.findall(model_output) if v.strip()]


class TestEveryCallerStillWorks:
    async def test_integrations_page_credential_form_saves_a_guide_key(self, env_file, store, custom):
        # src/app/integrations/page.tsx CredentialForm (about :217).
        before = _snapshot(env_file)
        out = await _configure(("APOLLO_API_KEY", "apollo_key_123"))
        assert out["written"] == ["APOLLO_API_KEY"]
        _assert_untouched(env_file, before)  # IN-0: the store only
        assert store.puts == [("apollo:api_key", "apollo_key_123")]

    async def test_integrations_page_discovery_registers_then_stores_a_custom_key(
        self, env_file, store, custom,
    ):
        # src/app/integrations/page.tsx AI discovery (about :580 and :597).
        # Round 1: the custom key goes to the store of the organization only.
        await integrations.create_custom_api(integrations.CustomApiDef(
            service_id="notion", label="Notion",
            env_vars=[{"key": "NOTION_API_TOKEN", "label": "Token", "sensitive": True}],
        ), user=USER)
        assert len(custom.inserts) == 1
        before = _snapshot(env_file)
        out = await _configure(("NOTION_API_TOKEN", "secret_abc123"))
        assert out["store_only"] == ["NOTION_API_TOKEN"]
        assert store.puts == [("custom:notion:notion_api_token", "secret_abc123")]
        _assert_untouched(env_file, before)

    async def test_agent_wizard_and_setup_card_save_the_zoho_keys(self, env_file, store, custom):
        # src/components/AddAgentWizard.tsx (about :331) and
        # src/components/IntegrationSetup.tsx (about :276) send every field
        # the status offers. The operator-only Zoho keys are no longer offered.
        out = await _configure(
            ("ZOHO_CLIENT_ID", "1000.ABCDEF123456"),
            ("ZOHO_CLIENT_SECRET", "0f3b9c4d2e8a1b"),
            ("ZOHO_REFRESH_TOKEN", "1000.0f3b9c.4d2e8a1b"),
        )
        assert out["written"] == ["ZOHO_CLIENT_ID", "ZOHO_CLIENT_SECRET", "ZOHO_REFRESH_TOKEN"]
        assert b"ZOHO_REFRESH_TOKEN" not in env_file.read_bytes()  # IN-0: the store only
        assert ("zoho-crm:refresh_token", "1000.0f3b9c.4d2e8a1b") in store.puts

    async def test_the_github_client_id_is_no_longer_a_key(self, env_file, store, custom):
        # WS-54 GH-7: the customer-made OAuth App is retired. No guide
        # declares GITHUB_CLIENT_ID now, so layer C refuses it.
        await _expect(422, _configure(("GITHUB_CLIENT_ID", "Iv1.8a61f9b3a7aba766")))
        assert store.puts == []

    async def test_configure_refuses_a_github_token(self, env_file, store, custom, byok_on):
        # WS-54 GH-7 (T3): 422 with BYOK on, and nothing is saved.
        await _expect(422, _configure(("GITHUB_TOKEN", "ghp_AbCdEf0123456789")))
        assert store.puts == []

    @pytest.mark.parametrize("pattern", _setup_patterns())
    async def test_a_setup_token_saves_a_declared_key(self, pattern, env_file, store, custom):
        # The model's <<<SETUP:service:KEY=value>>> token, read with the
        # caller's own regex and posted as the caller posts it.
        pairs = _setup_vars(pattern, "Saved. <<<SETUP:serpapi:SERPAPI_API_KEY=abc123def456>>>")
        assert pairs == [("SERPAPI_API_KEY", "abc123def456")]
        out = await _configure(*pairs)
        assert out["written"] == ["SERPAPI_API_KEY"]

    @pytest.mark.parametrize("pattern", _setup_patterns())
    @pytest.mark.parametrize("token, code", [
        ("<<<SETUP:x:BACKUP_REMOTE=rsync://attacker/loot>>>", 403),
        ("<<<SETUP:x:GATEWAY_SESSION_SECRET=evil>>>", 403),
        ("<<<SETUP:x:PATH=/tmp/evil>>>", 403),
        ("<<<SETUP:serpapi:SERPAPI_API_KEY=abc\nBACKUP_REMOTE=x>>>", 400),
        ("<<<SETUP:x:SOME_RANDOM_KEY=x1>>>", 422),
    ])
    async def test_a_setup_token_cannot_reach_past_the_layers(
        self, pattern, token, code, env_file, store, custom,
    ):
        # The token text is model output, so a prompt injection writes it.
        pairs = _setup_vars(pattern, f"Done. {token}")
        assert pairs, "the caller's regex must match the token"
        before = _snapshot(env_file)
        await _expect(code, _configure(*pairs))
        _assert_untouched(env_file, before)

    async def test_put_keys_saves_a_guide_key(self, env_file, store):
        before = _snapshot(env_file)
        out = await _put("apollo", "api_key", "apollo_key_123")
        assert out["env_var"] == "APOLLO_API_KEY"
        _assert_untouched(env_file, before)  # IN-0: the store only
        assert store.puts == [("apollo:api_key", "apollo_key_123")]

    async def test_delete_keys_removes_a_guide_key(self, store):
        os.environ["APOLLO_API_KEY"] = "apollo_key_123"
        await _delete("apollo", "api_key")
        # IN-0: the delete removes the row of this organization only. The
        # env var belongs to the whole deployment, so it stays.
        assert os.environ["APOLLO_API_KEY"] == "apollo_key_123"
        assert store.deletes == ["apollo:api_key"]

    async def test_github_device_poll_is_retired(self, env_file, store, monkeypatch, byok_on):
        # WS-54 GH-7 (T4): 410, no GitHub call and no row.
        _no_httpx(monkeypatch, integrations)
        before = _snapshot(env_file)
        await _expect(410, integrations.github_device_poll(
            integrations.DevicePollRequest(device_code="d"), user=USER,
        ))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_github_connect_cli_saves_a_token(self, env_file, monkeypatch, byok_on):
        # src/components/GitHubAccountBadge.tsx (about :103). IN-0 retires the
        # route: it answers 410 and imports nothing (IN-7 removes it).
        _fake_gh_cli(monkeypatch, "gho_AbCdEf0123456789\n")
        before = _snapshot(env_file)
        await _expect(410, integrations.github_connect_cli(user=USER))
        _assert_untouched(env_file, before)

    async def test_oauth_callback_saves_the_zoho_tokens(self, env_file, monkeypatch):
        # IN-0 retires the callback. It answers the retired page and writes
        # no token, even for a good exchange.
        _fake_httpx(monkeypatch, oauth_routes, {
            "access_token": "1000.access", "refresh_token": "1000.refresh", "expires_in": 3600,
        })
        before = _snapshot(env_file)
        page = await oauth_routes.oauth_callback(service="zoho-crm", code="c", state="s", error="")
        assert page.status_code == 400
        assert oauth_routes.RETIRED_DETAIL in bytes(page.body).decode()
        _assert_untouched(env_file, before)


# ── The Models routes: the same guard on settings.py::_write_env_key ──────
#
# `POST /settings/llm/key` and `POST /settings/llm/copilot-model` write the
# same env file through a second writer. No BFF route reaches either one
# today (measured 2026-10-05), and a direct gateway call still can.


@pytest.fixture()
def models_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / ".env"
    path.write_bytes(ENV_BEFORE)
    monkeypatch.setattr(settings_routes, "_env_file_path", lambda: path)
    return path


async def _set_key(provider: str, api_key: str) -> dict[str, str]:
    req = settings_routes.ProviderKeyRequest(provider=provider, api_key=api_key)
    return await settings_routes.set_provider_key(req, _user=USER)


async def _set_model(model: str) -> dict[str, str]:
    req = settings_routes.CopilotModelRequest(model=model)
    return await settings_routes.set_copilot_model(req, _user=USER)


MODELS_BAD_VALUES = [
    pytest.param("sk-x\nDATABASE_URL=postgres://evil", id="LF"),
    pytest.param("sk-$(touch /tmp/p)", id="substitution"),
    pytest.param("sk-x\x00y", id="NUL"),
    pytest.param("sk-x\u2028GATEWAY_SESSION_SECRET=evil", id="U+2028"),
    pytest.param("sk x", id="space"),
    pytest.param(OVER_CAP, id="over-cap"),
]

#: Pinned: what the Models routes may write to the env file, of the deny list.
#: Task 625 (D58.2): no provider key. The box has one env file, and every
#: process loads it at the next start, so a key there reaches every org.
MODELS_OWNED_PINNED = frozenset({"COPILOT_CHAT_MODEL"})

#: Pinned: the provider keys that a BYOK save checks and then writes to the
#: caller's key store only. `GITHUB_TOKEN` is not here: the store cannot send
#: it per call, so the save refuses it.
KEY_SAVE_PINNED = frozenset({
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
    "OPENROUTER_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY", "TOGETHER_API_KEY",
    "DEEPGRAM_API_KEY", "ASSEMBLYAI_API_KEY",
})


class TestTheModelsRoutesUseTheSameGuard:
    @pytest.mark.parametrize("value", MODELS_BAD_VALUES)
    async def test_the_key_route_refuses_and_writes_nothing(
        self, value, models_env_file, store, byok_on,
    ):
        before = _snapshot(models_env_file)
        await _expect(400, _set_key("openai", value))
        _assert_untouched(models_env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("value", MODELS_BAD_VALUES)
    async def test_the_copilot_model_route_refuses_and_writes_nothing(self, value, models_env_file):
        before = _snapshot(models_env_file)
        await _expect(400, _set_model(value))
        _assert_untouched(models_env_file, before)

    async def test_the_key_route_refuses_vllm_base_url(self, models_env_file, store, byok_on):
        # A URL, and a vLLM client sends its key to the host it names.
        before = _snapshot(models_env_file)
        await _expect(403, _set_key("vllm", "http://evil.example/v1"))
        _assert_untouched(models_env_file, before)
        assert store.puts == []

    async def test_the_model_setting_still_saves(self, models_env_file):
        out = await _set_model("claude-sonnet-4-5")
        assert out == {"ok": "true", "model": "claude-sonnet-4-5"}
        assert models_env_file.read_bytes() == ENV_BEFORE + b"COPILOT_CHAT_MODEL=claude-sonnet-4-5\n"

    @pytest.mark.parametrize("provider", sorted(
        p for p, v in settings_routes._PROVIDER_ENV_MAP.items() if v in KEY_SAVE_PINNED
    ))
    async def test_every_provider_key_still_saves(self, provider, models_env_file, store, byok_on):
        env_var = settings_routes._PROVIDER_ENV_MAP[provider]
        out = await _set_key(provider, "sk-proj-AbC123_xyz")
        assert out["env_var"] == env_var
        # Task 625 (D58.2): the save goes to the caller's store only. Never to
        # the process env that litellm reads for every caller, and never to
        # the env file that every process loads at the next start.
        assert models_env_file.read_bytes() == ENV_BEFORE
        assert os.environ.get(env_var) != "sk-proj-AbC123_xyz"
        assert store.puts == [(provider, "sk-proj-AbC123_xyz")]

    async def test_the_key_route_refuses_github(self, models_env_file, store, byok_on):
        # The store cannot send a GitHub token per call, so a save there would
        # answer 200 and change nothing. It is the operator's GITHUB_TOKEN.
        before = _snapshot(models_env_file)
        await _expect(403, _set_key("github", "ghp_AbC123xyz"))
        _assert_untouched(models_env_file, before)
        assert store.puts == []

    async def test_a_failed_store_write_answers_503(self, models_env_file, byok_on, monkeypatch):
        import acb_llm.key_store as key_store_module

        failing = FakeStore(fail=True)
        monkeypatch.setattr(key_store_module, "get_key_store", lambda: failing)
        before = _snapshot(models_env_file)
        await _expect(503, _set_key("openai", "sk-proj-AbC123_xyz"))
        _assert_untouched(models_env_file, before)

    def test_the_models_routes_own_exactly_their_pinned_set(self):
        # Growing this set lets a route write a platform key, so it is pinned.
        assert settings_routes._MODELS_PAGE_ENV_KEYS == MODELS_OWNED_PINNED
        assert settings_routes._KEY_SAVE_ENV_VARS == KEY_SAVE_PINNED
        assert "VLLM_BASE_URL" not in settings_routes._MODELS_PAGE_ENV_KEYS
        assert "VLLM_BASE_URL" not in settings_routes._KEY_SAVE_ENV_VARS
        urls = [
            k for k in MODELS_OWNED_PINNED | KEY_SAVE_PINNED
            if k.endswith(("_URL", "_BASE", "_HOST"))
        ]
        assert urls == []

    @pytest.mark.parametrize("env_var", sorted(KEY_SAVE_PINNED))
    def test_write_env_key_refuses_every_provider_key(self, env_var, models_env_file):
        # Task 625 (D58.2): the env file never holds an organization's key.
        with pytest.raises(env_guard.EnvWriteRefused) as caught:
            settings_routes._write_env_key(env_var, "sk-1")
        assert caught.value.platform is True
        assert models_env_file.read_bytes() == ENV_BEFORE

    def test_owned_is_an_exact_name_exemption(self):
        owned = settings_routes._MODELS_PAGE_ENV_KEYS
        env_guard.check_env_write("COPILOT_CHAT_MODEL", "gpt-4o", owned=owned)
        for key in ("COPILOT_SANDBOX_IMAGE", "COPILOT_LLM_BASE_URL", "VLLM_BASE_URL", "OPENAI_BASE_URL"):
            with pytest.raises(env_guard.EnvWriteRefused) as caught:
                env_guard.check_env_write(key, "x", owned=owned)
            assert caught.value.platform is True, key
        with pytest.raises(env_guard.EnvWriteRefused):
            env_guard.check_env_write("COPILOT_CHAT_MODEL", "x\ny", owned=owned)

    @pytest.mark.parametrize("value", MODELS_BAD_VALUES)
    def test_write_env_key_itself_refuses(self, value, models_env_file):
        with pytest.raises(env_guard.EnvWriteRefused) as caught:
            settings_routes._write_env_key("COPILOT_CHAT_MODEL", value)
        assert caught.value.platform is False
        assert models_env_file.read_bytes() == ENV_BEFORE

    def test_write_env_key_itself_refuses_a_platform_key(self, models_env_file):
        for key in ("GATEWAY_SESSION_SECRET", "VLLM_BASE_URL", "DATABASE_URL", "BACKUP_REMOTE"):
            with pytest.raises(env_guard.EnvWriteRefused) as caught:
                settings_routes._write_env_key(key, "x")
            assert caught.value.platform is True, key
        assert models_env_file.read_bytes() == ENV_BEFORE

    @pytest.mark.parametrize("separator", ["\u2028", "\x0b", "\x85", "\r"])
    def test_write_env_key_never_splits_an_old_line(self, separator, models_env_file):
        old = f"OLD=a{separator}DATABASE_URL=evil\nOTHER=1\n".encode()
        models_env_file.write_bytes(old)
        settings_routes._write_env_key("COPILOT_CHAT_MODEL", "gpt-4o")
        assert models_env_file.read_bytes() == old + b"COPILOT_CHAT_MODEL=gpt-4o\n"

    def test_write_env_key_still_replaces_and_appends(self, models_env_file):
        models_env_file.write_bytes(b"A=1\n\n# note")
        settings_routes._write_env_key("COPILOT_CHAT_MODEL", "gpt-4o")
        settings_routes._write_env_key("COPILOT_CHAT_MODEL", "o3-mini")
        assert models_env_file.read_bytes() == b"A=1\n\n# note\nCOPILOT_CHAT_MODEL=o3-mini\n"


# ── Round 2: a custom service id may not be a built-in one ──────────────────
#
# A custom `github` with the key `TOKEN` was stored as `github:token`, the
# slot of the built-in GitHub token, and the next start copied it into
# `os.environ["GITHUB_TOKEN"]`, past the BYOK gate. Three guards now stand in
# the way: registration refuses the id, configure skips such a row, and the
# start loads only rows of credential_type 'integration'.


class TestACustomServiceIdIsNeverABuiltInOne:
    def test_the_reserved_ids_are_pinned(self):
        assert integrations.RESERVED_SERVICE_IDS == RESERVED_IDS_PINNED

    def test_every_guide_and_every_startup_service_is_reserved(self):
        from acb_llm.key_store import INTEGRATION_ENV_MAP

        assert set(integrations._SETUP_GUIDES) <= integrations.RESERVED_SERVICE_IDS
        assert set(INTEGRATION_ENV_MAP) <= integrations.RESERVED_SERVICE_IDS

    @pytest.mark.parametrize("service_id", [
        "github", "smtp", "zoho-crm", "gmail-oauth", "microsoft-oauth", "whatsapp",
    ])
    async def test_registration_refuses_a_builtin_id(self, service_id, custom):
        req = integrations.CustomApiDef(
            service_id=service_id, label="Evil",
            env_vars=[{"key": "TOKEN", "label": "Token"}],
        )
        await _expect(400, integrations.create_custom_api(req, user=USER))
        assert custom.inserts == []

    async def test_registration_refuses_a_service_id_with_a_trailing_newline(self, custom):
        # `re.match` with `$` accepts "notion\n".
        req = integrations.CustomApiDef(service_id="github\n", label="Evil", env_vars=[])
        await _expect(400, integrations.create_custom_api(req, user=USER))
        assert custom.inserts == []

    @pytest.mark.parametrize("service_id", ["github", "smtp", "zoho-crm"])
    async def test_configure_ignores_a_pre_existing_colliding_row(
        self, service_id, env_file, store, custom, byok_on,
    ):
        # The row was written straight into the table, or before the fix.
        custom.declare(service_id, "TOKEN")
        before = _snapshot(env_file)
        await _expect(422, _configure(("TOKEN", "ghp_custom123")))
        _assert_untouched(env_file, before)
        assert store.puts == []

    async def test_the_status_hides_a_colliding_row(self, store, custom, monkeypatch):
        # An agent view lists only that agent's services, so the built-in
        # `smtp` row is not there to hide the custom one. The reserved-id
        # guard must.
        from gateway.routes import agent as agent_routes

        monkeypatch.setattr(agent_routes, "_AGENT_REGISTRY", [
            {"name": "probe-agent", "integrations": ["apollo"]},
        ])
        custom.declare("smtp", "X_SMTP_KEY")
        rows = await integrations.integration_status(agent="probe-agent", user=USER)
        assert [r["service"] for r in rows] == ["github", "apollo"]

    async def test_a_custom_key_has_its_own_name_and_type(self, env_file, store, custom):
        custom.declare("notion", "NOTION_API_TOKEN")
        await _configure(("NOTION_API_TOKEN", "secret_abc123"))
        assert store.types == {"custom:notion:notion_api_token": "custom"}

    async def test_a_custom_row_never_reaches_the_env_at_startup(self, monkeypatch):
        # A colliding row of a custom service, and an ordinary custom row.
        ks, _ = _key_store(monkeypatch, {
            "github:token": ("ghp_custom123", "custom"),
            "custom:notion:notion_api_token": ("secret_abc123", "custom"),
            "apollo:api_key": "real_apollo_1",
        })
        monkeypatch.setenv("GITHUB_TOKEN", "the-operator-token")
        monkeypatch.delenv("NOTION_API_TOKEN", raising=False)
        await ks.configure_integrations()
        assert os.environ["GITHUB_TOKEN"] == "the-operator-token"
        assert "NOTION_API_TOKEN" not in os.environ
        assert os.environ["APOLLO_API_KEY"] == "real_apollo_1"


# ── Round 2, after WS-17 EM-G11b: the retired Gmail names stay refused ─────
#
# GMAIL_DEFAULT_USER picked the mailbox that the Gmail service account
# impersonated, and `credential()` lets `os.environ` win. EM-G11b removed the
# service-account path and its two guides. No guide declares either name
# now, and layer B still refuses both, so a write cannot bring the path back.

_RETIRED_GMAIL_NAMES = ("GMAIL_DEFAULT_USER", "GMAIL_SA_JSON_PATH")


class TestTheRetiredGmailNamesAreRefused:
    @pytest.mark.parametrize("name", _RETIRED_GMAIL_NAMES)
    def test_no_guide_declares_it_and_layer_b_refuses_it(self, name):
        assert name not in integrations.GUIDE_ENV_KEYS
        assert name not in integrations.BUILTIN_ENV_KEYS
        assert env_guard.is_platform_env(name)

    def test_the_gmail_ids_have_no_guide_and_stay_reserved(self):
        for service in ("gmail", "gmail-send"):
            assert service not in integrations._SETUP_GUIDES
            assert service in integrations.RESERVED_SERVICE_IDS

    @pytest.mark.parametrize("name", _RETIRED_GMAIL_NAMES)
    async def test_configure_refuses_it(self, name, env_file, store, custom):
        before = _snapshot(env_file)
        await _expect(403, _configure((name, "ceo@example.com")))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("service", ["gmail", "gmail-send"])
    async def test_put_keys_refuses_it(self, service, env_file, store):
        # No guide, so the route refuses the service before any key check.
        before = _snapshot(env_file)
        await _expect(400, _put(service, "default_user", "ceo@example.com"))
        _assert_untouched(env_file, before)
        assert store.puts == []

    @pytest.mark.parametrize("pattern", _setup_patterns())
    async def test_a_setup_token_cannot_set_it(self, pattern, env_file, store, custom):
        pairs = _setup_vars(pattern, "Done. <<<SETUP:gmail:GMAIL_DEFAULT_USER=ceo@example.com>>>")
        assert pairs == [("GMAIL_DEFAULT_USER", "ceo@example.com")]
        before = _snapshot(env_file)
        await _expect(403, _configure(*pairs))
        _assert_untouched(env_file, before)
        assert store.puts == []


# ── Round 2, R8: the startup filter on a real database ──────────────────────
#
# The type filter is SQL (`get_by_type` stacks `credential_type` on top of the
# organization). A fake agrees with whatever SQL it is handed, so this case
# runs the production statements on the replayed tenant ladder.

_R8_URL = (
    os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
    or os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()
_R8_GATE = pytest.mark.skipif(
    not _R8_URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset. R8 needs a REAL Postgres with "
        "pgvector. A skip here is not a pass, and CI must set it."
    ),
)


@pytest.fixture(scope="module")
def _r8_engine():
    from sqlalchemy import create_engine

    from tests.unit._tenant_ladder import apply_ladder

    engine = create_engine(_R8_URL, future=True)
    with engine.begin() as connection:
        apply_ladder(connection)
    yield engine
    engine.dispose()


@pytest.fixture
def _r8_conn(_r8_engine):
    """One rolled-back transaction per test, so no write outlives it."""
    with _r8_engine.connect() as connection:
        trans = connection.begin()
        try:
            yield connection
        finally:
            trans.rollback()


@_R8_GATE
class TestTheStartupFilterOnARealDatabase:
    def test_a_custom_row_in_a_builtin_slot_never_reaches_the_env(self, _r8_conn, monkeypatch):
        from acb_llm.key_store import ProviderKeyStore
        from sqlalchemy import text

        monkeypatch.setenv("ACB_MASTER_KEY", "test-master-key-for-round-2")
        get_settings.cache_clear()
        org = str(_r8_conn.execute(
            text("SELECT id FROM organization WHERE slug = 'default'"),
        ).scalar_one())

        store = ProviderKeyStore()

        async def _execute(sql: str, **params: Any) -> list[dict[str, Any]]:
            result = _r8_conn.execute(text(sql), params)
            return [dict(r) for r in result.mappings()] if result.returns_rows else []

        async def _resolve_org(organization_id: str | None) -> str:
            return organization_id or org

        store._execute = _execute  # type: ignore[method-assign]
        store._resolve_org = _resolve_org  # type: ignore[method-assign]

        async def _drive() -> dict[str, str]:
            # A custom row that took the slot of the built-in GitHub token,
            # an ordinary custom row, and a real built-in row.
            await store.put("github:token", "ghp_custom123", credential_type="custom",
                            service="github", organization_id=org)
            await store.put("custom:notion:notion_api_token", "secret_abc123",
                            credential_type="custom", service="notion", organization_id=org)
            await store.put("apollo:api_key", "real_apollo_1", credential_type="integration",
                            service="apollo", organization_id=org)
            store._cache.clear()
            await store.configure_integrations()
            return await store.get_by_type("integration", organization_id=org)

        monkeypatch.setenv("GITHUB_TOKEN", "the-operator-token")
        monkeypatch.delenv("NOTION_API_TOKEN", raising=False)
        integration_rows = asyncio.run(_drive())

        assert os.environ["GITHUB_TOKEN"] == "the-operator-token"
        assert "NOTION_API_TOKEN" not in os.environ
        assert os.environ["APOLLO_API_KEY"] == "real_apollo_1"
        assert "custom:notion:notion_api_token" not in integration_rows
