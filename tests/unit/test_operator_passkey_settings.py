"""SET: the settings of the operator sign-in (OPC-PK-1b, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §5, threat T24 and
done-whens 6, 7, 85 and 105. A wrong setting answers 503 and names the setting,
and no answer holds a value. With the setting off, nothing of the Console
changes.

No case needs a database: each refusal comes before the first read.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from customer_console import operator_mail, operator_passkey_config
from customer_console.operator_passkey_config import (
    SigninNotConfigured,
    signin_config,
    signin_word,
)
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]
CODE = "/operators/signin/code"
VERIFY = "/operators/signin/code/verify"
PASSKEY = [f"/operators/signin/passkey/{name}" for name in (
    "register/options", "register/verify", "options", "verify")]  # OPC-PK-2a-i
OLD = "/operators/session"
#: Routes 7 to 9 (OPC-PK-2a-ii). They are behind the door of the staff.
_ID = "00000000-0000-0000-0000-000000000000"
STAFF = [("GET", "/operators/me/passkeys"), ("DELETE", f"/operators/me/passkeys/{_ID}"),
         ("POST", f"/operators/{_ID}/passkeys/reset")]

#: No key here is real, and no case sends a mail.
RESEND = {
    "OPERATOR_PASSKEY_SIGNIN": "on",
    "OPERATOR_ADMISSION_MODE": "registry",
    "OPERATOR_CONSOLE_ORIGIN": "https://operator.example.test",
    "OPERATOR_SIGNIN_BRAND_NAME": "Example Brand",
    "OPERATOR_CODE_SECRET": "s" * 32,
    "OPERATOR_MAIL_TRANSPORT": "resend",
    "OPERATOR_MAIL_FROM": "login@example.test",
    "OPERATOR_MAIL_RESEND_KEY": "k" * 30,
}
SMTP = {k: v for k, v in RESEND.items() if k != "OPERATOR_MAIL_RESEND_KEY"} | {
    "OPERATOR_MAIL_TRANSPORT": "smtp",
    "OPERATOR_MAIL_SMTP_HOST": "relay.example.test",
    "OPERATOR_MAIL_SMTP_PORT": "587",
}
#: Each name of §5.1 that the Console reads, and each old one beside it.
_NAMES = {*RESEND, *SMTP, "OPERATOR_ALLOW_EMAIL_OTP", "OPERATOR_BOOTSTRAP_EMAIL"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    for name in _NAMES:
        monkeypatch.delenv(name, raising=False)
    from customer_console.main import app

    return TestClient(app)


def _set(monkeypatch, env: dict[str, str]) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def _calls(client) -> list:
    """The nine routes and the old one, each with a body that is correct. Five of
    them need a ticket or a session too, and the settings come first."""
    who = {"email": "a@example.test", "flow": "f"}
    return [
        client.post(CODE, json=who),
        client.post(VERIFY, json={**who, "code": "123456"}),
        *(client.post(path, json={"flow": "f", "credential": {}}) for path in PASSKEY),
        *(client.request(method, path, json={"reason": "r"}) for method, path in STAFF),
        client.post(OLD, json={"access_token": "a-token"}),
    ]


# ── The parts ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("env", [RESEND, SMTP], ids=["resend", "smtp"])
def test_a_complete_set_is_a_config(env) -> None:
    config = signin_config(env)
    assert config.origin == "https://operator.example.test"
    assert config.mail.transport == env["OPERATOR_MAIL_TRANSPORT"]
    assert config.mail.sender == "login@example.test"
    assert config.mail.brand_name == config.brand_name == "Example Brand"
    assert config.bootstrap_email is None
    assert signin_config({**env, "OPERATOR_BOOTSTRAP_EMAIL": " A@B.example "}).bootstrap_email == (
        "a@b.example")
    assert RESEND["OPERATOR_CODE_SECRET"] not in repr(config) and "k" * 30 not in repr(config)


def test_the_port_is_a_number_before_the_mail_config_gets_it() -> None:
    port = signin_config(SMTP).mail.smtp_port
    assert port == 587 and type(port) is int


def test_each_field_of_the_mail_config_has_the_name_of_its_setting() -> None:
    fields = set(operator_mail.MailConfig.__dataclass_fields__)
    assert set(operator_passkey_config._MAIL_FIELD_ENV) == fields
    raised = set(re.findall(r'MailNotConfigured\("(\w+)"\)', inspect.getsource(operator_mail)))
    assert raised - {"config"} <= fields and len(raised) > 5


@pytest.mark.parametrize(("origin", "host"), [
    ("https://operator.aroh.si", "operator.aroh.si"),
    ("https://operator.metorite.com", "operator.metorite.com"),
    ("https://operator.example.test:8443", "operator.example.test"),
    ("https://operator.203-0-113-7.sslip.example", "operator.203-0-113-7.sslip.example"),
    ("http://localhost:3002", "localhost"),
    ("https://localhost", "localhost"),
])
def test_the_rp_id_is_the_host_of_the_origin(origin, host) -> None:
    config = signin_config({**RESEND, "OPERATOR_CONSOLE_ORIGIN": origin})
    assert (config.origin, config.rp_id) == (origin, host)


#: A setting, and a value that is wrong for it. An empty value is "not set".
WRONG = [
    ("OPERATOR_ADMISSION_MODE", ""), ("OPERATOR_ADMISSION_MODE", "directory"),
    ("OPERATOR_ADMISSION_MODE", "regsitry"),
    ("OPERATOR_CONSOLE_ORIGIN", ""),
    ("OPERATOR_CONSOLE_ORIGIN", "http://operator.example.test"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://operator.example.test/"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://operator.example.test/login"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://operator.example.test?a=1"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://a:b@operator.example.test"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://Operator.example.test"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://operator.example.test:443"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://operator.example.test:port"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://203.0.113.7"),
    ("OPERATOR_CONSOLE_ORIGIN", "https://[2001:db8::1]"),
    ("OPERATOR_CONSOLE_ORIGIN", "http://localhost.example.test"),
    ("OPERATOR_CONSOLE_ORIGIN", "operator.example.test"),
    ("OPERATOR_SIGNIN_BRAND_NAME", ""), ("OPERATOR_SIGNIN_BRAND_NAME", "a\nb"),
    ("OPERATOR_CODE_SECRET", ""), ("OPERATOR_CODE_SECRET", "s" * 31),
    ("OPERATOR_CODE_SECRET", "s" * 31 + " "),
    ("OPERATOR_MAIL_TRANSPORT", ""), ("OPERATOR_MAIL_TRANSPORT", "sendgrid"),
    ("OPERATOR_MAIL_FROM", ""), ("OPERATOR_MAIL_FROM", "a@b.example, c@d.example"),
    ("OPERATOR_MAIL_FROM", "Name <a@b.example>"),
    ("OPERATOR_MAIL_RESEND_KEY", ""), ("OPERATOR_MAIL_RESEND_KEY", "k" * 20 + "\n"),
    ("OPERATOR_MAIL_SMTP_HOST", ""), ("OPERATOR_MAIL_SMTP_HOST", "two hosts"),
    ("OPERATOR_MAIL_SMTP_PORT", ""), ("OPERATOR_MAIL_SMTP_PORT", "smtp"),
    ("OPERATOR_MAIL_SMTP_PORT", "0"), ("OPERATOR_MAIL_SMTP_PORT", "70000"),
    ("OPERATOR_MAIL_SMTP_PORT", "-25"), ("OPERATOR_MAIL_SMTP_PORT", "5" * 5000),
    ("OPERATOR_ALLOW_EMAIL_OTP", "1"), ("OPERATOR_ALLOW_EMAIL_OTP", "true"),
]


@pytest.mark.parametrize(("name", "value"), WRONG)
def test_each_missing_part_answers_503_and_names_it(client, monkeypatch, name, value) -> None:
    """On the nine routes AND on the old one. No body holds a value."""
    env = SMTP if "SMTP" in name else RESEND
    _set(monkeypatch, {**env, name: value})
    for r in _calls(client):
        assert r.status_code == 503, (r.url, r.text)
        assert r.json()["detail"].startswith(f"{name} has no value, or a wrong value")
        held = [v for v in (*env.values(), value) if len(v) > 6]
        assert not [v for v in held if v in r.text]


def test_no_503_body_holds_a_value(client, monkeypatch) -> None:
    """The word of the setting itself is a value too."""
    _set(monkeypatch, {**RESEND, "OPERATOR_PASSKEY_SIGNIN": "wrong-word-9"})
    bodies = {r.text for r in _calls(client)}
    assert bodies == {'{"detail":"OPERATOR_PASSKEY_SIGNIN has no value, or a wrong value. '
                      'The sign-in is not configured"}'}


@pytest.mark.parametrize("word", ["1", "true", "yes", "onn", "offf", "none"])
def test_an_unknown_value_answers_503(client, monkeypatch, word) -> None:
    assert signin_word({"OPERATOR_PASSKEY_SIGNIN": word}) == "wrong"
    _set(monkeypatch, {**RESEND, "OPERATOR_PASSKEY_SIGNIN": word})
    for r in _calls(client):
        assert r.status_code == 503 and "OPERATOR_PASSKEY_SIGNIN" in r.text


def test_a_503_comes_before_the_body_and_before_a_limit(client, monkeypatch) -> None:
    from customer_console import operator_code

    _set(monkeypatch, {**RESEND, "OPERATOR_CODE_SECRET": ""})
    for _ in range(30):
        assert client.post(CODE, json={}).status_code == 503
    assert not operator_code._calls["code"]


def test_the_console_does_not_read_the_settings_of_the_old_sign_in(monkeypatch) -> None:
    old = ("OPERATOR_STAFF_DOMAINS", "OPERATOR_GOOGLE_HD", "OPERATOR_SIGNIN_PROVIDER",
           "OPERATOR_TOKEN_SOURCE")
    assert signin_config({**RESEND, **dict.fromkeys(old, "nonsense")}) == signin_config(RESEND)
    for name in old:
        monkeypatch.setenv(name, "nonsense")
    signin_config({**RESEND})


def test_the_config_raises_with_the_setting_off() -> None:
    with pytest.raises(SigninNotConfigured, match="OPERATOR_PASSKEY_SIGNIN"):
        signin_config({**RESEND, "OPERATOR_PASSKEY_SIGNIN": "off"})


# ── The setting off ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("word", [None, "", "off", " OFF "])
def test_with_the_setting_off_the_new_routes_do_not_exist(client, monkeypatch, word) -> None:
    """Each method and each body gets the answer of a path that nobody declared."""
    if word is not None:
        monkeypatch.setenv("OPERATOR_PASSKEY_SIGNIN", word)
    assert signin_word() == "off"
    for method in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        for path in (CODE, VERIFY, *PASSKEY, *(p for _, p in STAFF)):
            nothing = path.replace("signin", "nothing").replace("passkeys", "nothing")
            for body in ({"json": {"email": "a@b.example", "flow": "f"}}, {"content": b"not json"}):
                here = client.request(method, path, **body)
                nowhere = client.request(method, nothing, **body)
                assert here.status_code == 404
                assert (here.content, here.headers) == (nowhere.content, nowhere.headers)


#: Each route under ``/operators`` that no slice of OPC-PK made, in the order of
#: the file. The two of ``scope`` and ``named-usage`` came with task 7018.
_OPERATOR_ROUTES = [
    ("POST", "/operators/session"), ("DELETE", "/operators/session"),
    ("GET", "/operators/session"), ("POST", "/operators/elevate"),
    ("GET", "/operators/elevate"), ("DELETE", "/operators/elevate"),
    ("GET", "/operators"), ("POST", "/operators"),
    ("PATCH", "/operators/{operator_id}"), ("PATCH", "/operators/{operator_id}/scope"),
    ("PATCH", "/operators/{operator_id}/named-usage"), ("DELETE", "/operators/{operator_id}"),
]


def test_the_three_slices_add_nine_routes_and_take_none(client) -> None:
    from customer_console.main import _PasskeySigninRoute

    ours = [r for r in client.app.routes if isinstance(r, _PasskeySigninRoute)]
    assert [(sorted(r.methods), r.path) for r in ours] == [
        *((["POST"], path) for path in (CODE, VERIFY, *PASSKEY)),
        (["GET"], "/operators/me/passkeys"), (["DELETE"], "/operators/me/passkeys/{passkey_id}"),
        (["POST"], "/operators/{operator_id}/passkeys/reset")]
    left = [(method, r.path) for r in client.app.routes if r not in ours
            for method in sorted(getattr(r, "methods", None) or ())
            if getattr(r, "path", "").startswith("/operators")]
    assert left == _OPERATOR_ROUTES
    # `/signins/unrouted` (task 711) is a list for staff, and no way to sign in.
    assert [p for p in client.app.openapi()["paths"] if "signin" in p] == ["/signins/unrouted"]
    assert not [p for p in client.app.openapi()["paths"] if "passkeys" in p]


@pytest.mark.parametrize("word", [None, "off"])
def test_with_the_setting_off_the_old_route_answers_as_before(client, monkeypatch, word) -> None:
    """It asks the token source of the box, and gives its 401 and its 503."""
    from customer_console import operator_signin

    if word:
        monkeypatch.setenv("OPERATOR_PASSKEY_SIGNIN", word)
    asked = []

    def refuses(token):
        asked.append(token)
        raise operator_signin.SigninRejected("not a platform operator")

    monkeypatch.setattr(operator_signin, "verify_signin_token", refuses)
    r = client.post(OLD, json={"access_token": "a-token"})
    assert (r.status_code, r.json()) == (401, {"detail": "not a platform operator"})
    assert asked == ["a-token"]
    monkeypatch.undo()
    monkeypatch.delenv("OPERATOR_PASSKEY_SIGNIN", raising=False)
    monkeypatch.delenv("OPERATOR_TOKEN_SOURCE", raising=False)
    monkeypatch.delenv("OPERATOR_SUPABASE_URL", raising=False)
    r = client.post(OLD, json={"access_token": "a-token"})
    assert r.status_code == 503 and "OPERATOR_SUPABASE_URL" in r.text


# ── Who can reach the Console (§8.3) ────────────────────────────────────────


@pytest.mark.parametrize("path", [
    "deploy/hostinger/acb-customer-console.service", "deploy/gcp/release.sh"])
def test_the_console_unit_binds_the_loopback_address(path) -> None:
    """The client header counts from a loopback peer, so nobody else may connect."""
    text = (_ROOT / path).read_text(encoding="utf-8")
    starts = [ln for ln in text.splitlines()
              if "customer_console.main:app" in ln and not ln.lstrip().startswith("#")]
    assert starts, "nothing starts the Console here"
    for line in starts:
        assert re.findall(r"--host[ =](\S+)", line) == ["127.0.0.1"], line
