"""OPC-PK-2c (task 7294): the sign-in with a code and a passkey, as settings.

Spec: ``project-docs/specs/operator_passkey_signin.md`` §5.4, §13.3 and
done-whens 53 to 56 and 58. The named sign-in has its own file,
``test_aroh_operator_signin_settings.py``.

The rules (R7):

1. Each value goes from ``AROH_OPERATOR_*`` through the VM metadata into the env
   files. The Customer Console accepts each value that the two scripts accept.
2. 🔴 The way in stays. No metadata renders the named sign-in on with the
   passphrase fallback blank, and the staff secret is in each rendered app env.
3. With a part missing, the render keeps the passkey sign-in off. It prints one
   line that names each part and no value.
   A read that fails stops the render, so the live release stays.
4. The way back is two words: passkey off and identity off.
5. ⚠️ Ships dark. No ``.conf`` sets a key.
"""
from __future__ import annotations

import itertools
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from customer_console.operator_mail import _is_one_address
from customer_console.operator_passkey_config import SigninNotConfigured, code_secret, signin_config

from tests.unit import test_aroh_metorite_parity as par
from tests.unit.test_aroh_operator_signin_settings import (
    ALL_ON,
    APP_TPL,
    CONSOLE_TPL,
    GCP,
    HOSTINGER,
    PASSKEY_DARK,
    _between,
    _files,
    _infra,
    _meta,
    _metadata,
    needs_bash,
)
from tests.unit.test_aroh_self_signup import _env_of, _read, needs_bash4

#: A complete config, with no Google part and a first admin of another domain.
RESEND = {
    "PASSKEY_SIGNIN": "on", "IDENTITY": "on", "PASSPHRASE_FALLBACK": "on",
    "ADMISSION_MODE": "registry", "SIGNIN_BRAND_NAME": "Example & Co. Operator",
    "MAIL_TRANSPORT": "resend", "MAIL_FROM": "signin@mail.example.test",
    "BOOTSTRAP_EMAIL": "first@other.example",
}
SMTP = {**RESEND, "MAIL_TRANSPORT": "smtp", "MAIL_SMTP_HOST": "relay.example.test", "MAIL_SMTP_PORT": "587"}
GOOGLE = {k: ALL_ON[k] for k in ("TOKEN_SOURCE", "SIGNIN_PROVIDER", "GOOGLE_HD", "STAFF_DOMAINS")}
#: The secret of the harness is shorter than 32 characters, so each run gives one.
CODE = "c" * 40
MAIL_KEY = "fake-resend-api-key"

NEW = {f"OPERATOR_{k}" for k in PASSKEY_DARK}
IN_CONSOLE = NEW | {"OPERATOR_CONSOLE_ORIGIN", "OPERATOR_CODE_SECRET", "OPERATOR_MAIL_RESEND_KEY",
                    "OPERATOR_ALLOW_EMAIL_OTP", "OPERATOR_ADMISSION_MODE", "OPERATOR_BOOTSTRAP_EMAIL"}
IN_APP = {"OPERATOR_PASSKEY_SIGNIN", "OPERATOR_IDENTITY_ENABLED", "OPERATOR_CONSOLE_ORIGIN",
          "OPERATOR_PASSPHRASE_FALLBACK"}

Env = dict[str, str]
Run = Callable[..., tuple[subprocess.CompletedProcess[str], Env, Env]]


def _hand(settings: dict[str, str]) -> dict[str, str]:
    """The metadata of *settings* with no check, as a person writes it by hand."""
    return {_meta(k): v for k, v in settings.items()}


@pytest.fixture(scope="module")
def run(tmp_path_factory) -> Run:
    """The real render of both files, as one script that takes its metadata and
    its secrets from the environment of each run."""
    work = tmp_path_factory.mktemp("render")
    render = GCP / "render_env.sh"
    pre = (
        'md_key() { local k="${1#instance/attributes/}"; k="MD_${k//-/_}"; printf \'%s\' "${!k:-}"; }\n'
        # The REAL load, over a fetch that answers with the HTTP code of the run.
        # `503x2` answers 503 for the first 2 reads and 200 after them.
        'err_file="$AROH_RUN/err"; rm -f "$AROH_RUN"/reads.*\nsleep() { :; }\n'
        'fetch() {\n  local v http\n  case "$1" in\n'
        '    operator-code-secret) v="${CODE_SECRET:-}"; http="${CODE_HTTP:-404}" ;;\n'
        '    resend-api-key) v="${MAIL_KEY:-}"; http="${MAIL_HTTP:-404}" ;;\n'
        '    *) v="fake-$1"; http=200 ;;\n  esac\n'
        '  printf . >> "$AROH_RUN/reads.$1"\n'
        '  case "$http" in *x*) if [ "$(wc -c < "$AROH_RUN/reads.$1")" -gt "${http#*x}" ]; then http=200; else http="${http%x*}"; fi ;; esac\n'
        '  [ "$http" = 200 ] || { printf \'%s\' "$http" > "$err_file"; return 3; }\n'
        '  printf \'%s\' "$v"\n}\n'
        + _between(render, "load() {", "\n}\n") + "\n}\n"
        + _between(render, "# The named sign-in of the operator console (OPC-ID-1",
                   "# CRM and Knowledge (task 5936)"))
    r, out = par._render_with(work, "", "", pre=pre)
    assert r.returncode == 0, r.stderr
    # Drop the two files of the customer app, and render the two of the operator.
    script = work / "render.sh"
    keep = [ln for ln in _read(script).splitlines() if not ln.startswith('render "$GCP_DIR/env/')]
    calls = [ln for ln in _read(render).splitlines()
             if ln.startswith(('render "$GCP_DIR/env/customer_console.env.template"',
                               'render "$GCP_DIR/env/operator_console.env.local.template"'))]
    assert len(calls) == 2
    script.write_text("\n".join(keep + calls) + "\n", encoding="utf-8", newline="\n")
    files = _files(out)
    for path in files:
        path.parent.mkdir(parents=True)

    def go(meta: dict[str, str], code: str = CODE, mail_key: str = MAIL_KEY, again: bool = False,
           code_http: str = "", mail_http: str = ""):
        """A blank secret answers 404, as a store with no such secret does."""
        if not again:
            for path in files:
                path.unlink(missing_ok=True)
        env = {**os.environ, "PARITY": "", "DECIDE": "", "CODE_SECRET": code, "MAIL_KEY": mail_key,
               "CODE_HTTP": code_http or ("200" if code else "404"),
               "MAIL_HTTP": mail_http or ("200" if mail_key else "404"),
               **{"MD_" + k.replace("-", "_"): v for k, v in meta.items()}}
        r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                           encoding="utf-8", env=env, timeout=60, check=False)
        console, app = (_env_of(p) if p.exists() else {} for p in files)
        return r, console, app

    return go


def _passkey_lines(stderr: str) -> list[str]:
    return [ln for ln in stderr.splitlines() if "aroh-operator-passkey-signin" in ln]


# ── A complete config ────────────────────────────────────────────────────────

@needs_bash4
@pytest.mark.parametrize("google", [{}, GOOGLE], ids=["no google part", "google parts left"])
@pytest.mark.parametrize("settings", [RESEND, SMTP], ids=["resend", "smtp"])
def test_a_complete_config_is_one_that_the_console_accepts(run: Run, settings, google) -> None:
    """Through the real checks and metadata of infra.sh, then the real render."""
    meta = _metadata({**settings, **google})
    r, console, app = run(meta)
    assert r.returncode == 0, r.stderr
    config = signin_config(console)
    assert config.origin == "https://operator.example.test" == app["OPERATOR_CONSOLE_ORIGIN"]
    assert config.brand_name == "Example & Co. Operator"
    assert config.code_secret == CODE.encode()
    assert config.bootstrap_email == "first@other.example"
    assert (config.mail.transport, config.mail.sender) == (settings["MAIL_TRANSPORT"], "signin@mail.example.test")
    if settings is SMTP:
        assert (config.mail.smtp_host, config.mail.smtp_port) == ("relay.example.test", 587)
        assert console["OPERATOR_MAIL_RESEND_KEY"] == ""
    else:
        assert config.mail.resend_key == MAIL_KEY
    assert app["OPERATOR_PASSKEY_SIGNIN"] == console["OPERATOR_PASSKEY_SIGNIN"] == "on"
    assert app["OPERATOR_IDENTITY_ENABLED"] == app["OPERATOR_PASSPHRASE_FALLBACK"] == "1"
    # The Google check and its note do not run.
    assert "!!" not in r.stderr and "Google" not in r.stderr
    assert run(meta, again=True)[1:] == (console, app), "a second release changes a value"


@needs_bash4
def test_a_blank_first_admin_is_legal_and_gets_a_note(run: Run) -> None:
    meta = _metadata({**RESEND, "BOOTSTRAP_EMAIL": ""})
    r, console, _ = run(meta)
    assert signin_config(console).bootstrap_email is None
    assert "nobody can start an empty staff list" in r.stderr
    assert "nobody can start" not in run(_metadata(RESEND))[0].stderr


# ── Nothing set ──────────────────────────────────────────────────────────────

@needs_bash4
@pytest.mark.parametrize("old", [{}, ALL_ON], ids=["dark", "google on"])
def test_with_the_new_keys_not_set_no_older_line_moves(run: Run, old) -> None:
    meta = {k: v for k, v in _metadata(old).items() if k not in _hand(PASSKEY_DARK)}
    r, console, app = run(meta)
    assert r.returncode == 0 and "!!" not in r.stderr, r.stderr
    # `configure` writes `off` and `none`, and they render as no key does.
    assert run({**meta, **_hand(PASSKEY_DARK)})[1:] == (console, app)
    assert {console[n] for n in NEW} == {""} and app["OPERATOR_PASSKEY_SIGNIN"] == ""
    assert console["OPERATOR_MAIL_RESEND_KEY"] == console["OPERATOR_ALLOW_EMAIL_OTP"] == ""
    # A deactivation needs the code secret with the sign-in off too.
    assert code_secret(console) == CODE.encode()
    with pytest.raises(SigninNotConfigured):
        signin_config(console)
    # With the passkey sign-in on, only its own lines and the shared keys change.
    lit = run({**meta, **_metadata({**old, **RESEND})})[1:]
    for env, other in zip((console, app), lit, strict=True):
        assert list(env) == list(other)
        moved = {n for n in env if env[n] != other[n]}
        assert moved <= NEW | {f"OPERATOR_{k}" for k in RESEND} | {
            "OPERATOR_IDENTITY_ENABLED", "OPERATOR_MAIL_RESEND_KEY"}


# ── The table: a part is missing in the metadata ─────────────────────────────

#: (settings over a complete config, code secret, mail key, the part that the line names)
MISSING = [
    (RESEND, {"PASSPHRASE_FALLBACK": "off"}, CODE, MAIL_KEY, "the passphrase fallback on"),
    (RESEND, {"PASSPHRASE_FALLBACK": "none"}, CODE, MAIL_KEY, "the passphrase fallback on"),
    (RESEND, {"IDENTITY": "off"}, CODE, MAIL_KEY, "the named sign-in on"),
    (RESEND, {"ADMISSION_MODE": "none"}, CODE, MAIL_KEY, "the admission mode registry"),
    (RESEND, {"ADMISSION_MODE": "directory"}, CODE, MAIL_KEY, "the admission mode registry"),
    (RESEND, {"SIGNIN_BRAND_NAME": "none"}, CODE, MAIL_KEY, "the brand name"),
    (RESEND, {"MAIL_FROM": "none"}, CODE, MAIL_KEY, "the sender address"),
    (RESEND, {"MAIL_TRANSPORT": "none"}, CODE, MAIL_KEY, "the mail transport"),
    (SMTP, {"MAIL_SMTP_HOST": "none"}, CODE, MAIL_KEY, "the SMTP host"),
    (SMTP, {"MAIL_SMTP_PORT": "none"}, CODE, MAIL_KEY, "the SMTP port"),
    (RESEND, {}, CODE, "", "the secret aroh-prod-resend-api-key"),
    (RESEND, {}, "", MAIL_KEY, "the secret aroh-prod-operator-code-secret with 32 characters or more"),
    (RESEND, {}, "c" * 31, MAIL_KEY, "the secret aroh-prod-operator-code-secret with 32 characters or more"),
]


@needs_bash4
@pytest.mark.parametrize("google", [False, True])
@pytest.mark.parametrize(("base", "change", "code", "key", "part"), MISSING)
def test_a_part_missing_keeps_the_sign_in_off_with_one_line(run: Run, base, change, code, key, part, google) -> None:
    settings = {**base, **(GOOGLE if google else {}), **change}
    r, console, app = run(_hand(settings), code=code, mail_key=key)
    assert r.returncode == 0, r.stderr
    [line] = _passkey_lines(r.stderr)
    assert line == ("NOTE !! aroh-operator-passkey-signin is on, but it needs: "
                    f"{part}. The passkey sign-in stays off.")
    assert app["OPERATOR_PASSKEY_SIGNIN"] == console["OPERATOR_PASSKEY_SIGNIN"] == ""
    assert console["OPERATOR_MAIL_RESEND_KEY"] == ""
    assert app["OPERATOR_CONSOLE_STAFF_SECRET"]
    # The check of the named sign-in then runs as before.
    named = google and not {"PASSPHRASE_FALLBACK", "IDENTITY"} & set(change)
    assert app["OPERATOR_IDENTITY_ENABLED"] == ("1" if named else "")


SECRETS = [("code_http", "operator-code-secret"), ("mail_http", "resend-api-key")]


@needs_bash4
@pytest.mark.parametrize("http", ["503", "000", "429"])
@pytest.mark.parametrize(("which", "name"), SECRETS)
def test_a_failed_read_stops_the_render_and_writes_no_file(run: Run, which: str, name: str, http: str) -> None:
    """One bad answer of the store must not turn a live sign-in off."""
    r, console, app = run(_metadata(RESEND), **{which: http})
    assert r.returncode != 0 and not console and not app
    assert f"FAIL Secret Manager gave no clear answer for aroh-prod-{name} (HTTP {http}). Run it again." in r.stderr
    # With the sign-in off, the same answer renders as a missing secret does.
    off = _metadata({**RESEND, "PASSKEY_SIGNIN": "off", "IDENTITY": "off"})
    r, console, app = run(off, **{which: http})
    assert r.returncode == 0, r.stderr
    assert (console, app) == run(off, **{which: "404"})[1:]
    assert app["OPERATOR_CONSOLE_STAFF_SECRET"] and not _passkey_lines(r.stderr)


@needs_bash4
@pytest.mark.parametrize(("which", "name"), SECRETS)
def test_a_read_that_works_on_a_later_try_keeps_the_sign_in_on(run: Run, which: str, name: str) -> None:
    good = run(_metadata(RESEND))[1:]
    r, console, app = run(_metadata(RESEND), **{which: "503x2"})
    assert r.returncode == 0 and not _passkey_lines(r.stderr), r.stderr
    assert (console, app) == good and app["OPERATOR_PASSKEY_SIGNIN"] == "on"
    # The third failed read stops it, with the name of the secret.
    r, console, app = run(_metadata(RESEND), **{which: "503x3"})
    assert r.returncode != 0 and not console and not app and f"aroh-prod-{name} (HTTP 503)" in r.stderr


@needs_bash4
@pytest.mark.parametrize("http", ["400", "403", "404"])
@pytest.mark.parametrize(("which", "name"), SECRETS)
def test_a_secret_that_is_not_there_keeps_the_sign_in_off(run: Run, which: str, name: str, http: str) -> None:
    r, console, app = run(_metadata(RESEND), **{which: http})
    assert r.returncode == 0, r.stderr
    [line] = _passkey_lines(r.stderr)
    assert f"the secret aroh-prod-{name}" in line
    assert console["OPERATOR_PASSKEY_SIGNIN"] == app["OPERATOR_IDENTITY_ENABLED"] == ""
    assert app["OPERATOR_CONSOLE_STAFF_SECRET"]


@needs_bash4
@pytest.mark.parametrize("bad", ["+", "/", "="])
def test_a_code_secret_with_a_bad_character_stops_the_render(run: Run, bad: str) -> None:
    value = "c" * 40 + bad
    r, console, app = run(_metadata(RESEND), code=value)
    assert r.returncode != 0 and not console and not app
    assert "FAIL the secret aroh-prod-operator-code-secret holds a character that is not allowed" in r.stderr
    assert "cccc" not in r.stderr + r.stdout


@needs_bash4
def test_the_one_line_names_each_part_and_no_value(run: Run) -> None:
    settings = {"PASSKEY_SIGNIN": "on", "MAIL_TRANSPORT": "smtp", "MAIL_SMTP_HOST": "relay.example.test",
                "BOOTSTRAP_EMAIL": "first@other.example", "MAIL_FROM": "signin@mail.example.test"}
    r, _, _ = run(_hand(settings), code="short-secret")
    [line] = _passkey_lines(r.stderr)
    for part in ("the named sign-in on", "the passphrase fallback on", "the admission mode registry",
                 "the brand name", "the SMTP port", "aroh-prod-operator-code-secret"):
        assert part in line
    for value in ("relay.example.test", "first@", "signin@", "short-secret"):
        assert value not in r.stderr


@needs_bash4
@pytest.mark.parametrize(("passkey", "identity", "ways"), [
    ("on", "on", {"passkey", "google", "passphrase"}), ("on", "off", {"passphrase"}),
    ("off", "on", {"google", "passphrase"}), ("off", "off", {"passphrase"})])
def test_no_metadata_takes_the_way_in_from_the_staff(run: Run, passkey: str, identity: str, ways: set[str]) -> None:
    """A sweep over the words and the missing parts. 🔴 The one rule: the named
    sign-in is never on with the passphrase fallback blank."""
    seen = set()
    parts = [({}, CODE, MAIL_KEY), ({"MAIL_FROM": "none"}, CODE, MAIL_KEY), ({}, "", MAIL_KEY), ({}, CODE, "")]
    for fallback, admission, google, (change, code, key) in itertools.product(
            ("on", "off"), ("registry", "directory"), (True, False), parts):
        settings = {**RESEND, **(GOOGLE if google else {}), "PASSKEY_SIGNIN": passkey, "IDENTITY": identity,
                    "PASSPHRASE_FALLBACK": fallback, "ADMISSION_MODE": admission, **change}
        r, console, app = run(_hand(settings), code=code, mail_key=key)
        assert r.returncode == 0, (settings, r.stderr)
        assert app["OPERATOR_CONSOLE_STAFF_SECRET"], settings
        named = app["OPERATOR_IDENTITY_ENABLED"] == "1"
        assert not named or app["OPERATOR_PASSPHRASE_FALLBACK"] == "1", settings
        assert app["OPERATOR_PASSKEY_SIGNIN"] == console["OPERATOR_PASSKEY_SIGNIN"], settings
        if app["OPERATOR_PASSKEY_SIGNIN"]:
            # On in the files means complete: the Console never answers 503 here.
            assert named and signin_config(console)
        seen.add("passkey" if app["OPERATOR_PASSKEY_SIGNIN"] else "google" if named else "passphrase")
    assert seen == ways


@needs_bash4
def test_the_super_admin_stays_off_and_the_scope_passes(run: Run) -> None:
    r, console, _ = run({**_metadata(RESEND), "aroh-operator-super-admin": "on",
                         "aroh-operator-customer-scope": "report"})
    assert console["OPERATOR_SUPER_ADMIN"] == "" and console["OPERATOR_CUSTOMER_SCOPE"] == "report"
    assert "aroh-operator-super-admin is on" in r.stderr


# ── infra.sh: what `on` needs, and the way back ──────────────────────────────

NEEDS = [
    (RESEND, "IDENTITY", "off"), (RESEND, "IDENTITY", ""), (RESEND, "PASSPHRASE_FALLBACK", "off"),
    (RESEND, "PASSPHRASE_FALLBACK", ""), (RESEND, "ADMISSION_MODE", ""), (RESEND, "ADMISSION_MODE", "directory"),
    (RESEND, "SIGNIN_BRAND_NAME", ""), (RESEND, "SIGNIN_BRAND_NAME", "none"), (RESEND, "MAIL_FROM", ""),
    (RESEND, "MAIL_TRANSPORT", ""), (SMTP, "MAIL_SMTP_HOST", ""), (SMTP, "MAIL_SMTP_PORT", ""),
]


@needs_bash
@pytest.mark.parametrize(("base", "key", "value"), NEEDS)
def test_infra_refuses_on_with_a_part_missing(base, key: str, value: str) -> None:
    want = f"AROH_OPERATOR_{key}" + {"IDENTITY": "=on", "PASSPHRASE_FALLBACK": "=on",
                                     "ADMISSION_MODE": "=registry"}.get(key, "")
    code, out = _infra({**base, key: value})
    assert code != 0
    assert out == f"FAIL AROH_OPERATOR_PASSKEY_SIGNIN=on needs: {want}\n"


@needs_bash
def test_infra_needs_no_host_for_resend_and_takes_any_first_admin() -> None:
    assert _infra(RESEND)[0] == _infra(SMTP)[0] == 0
    assert _infra({**RESEND, **GOOGLE})[0] == 0, "a first admin off the staff domains"


WAY_BACK = "To go back from the passkey sign-in, set AROH_OPERATOR_IDENTITY=off too"


@needs_bash4
@pytest.mark.parametrize("settings", [RESEND, SMTP, {**RESEND, **GOOGLE}], ids=["resend", "smtp", "google left"])
def test_the_way_back_is_two_words(run: Run, settings) -> None:
    back = {**settings, "PASSKEY_SIGNIN": "off", "IDENTITY": "off"}
    _, console, app = run(_metadata(back))
    assert app["OPERATOR_PASSKEY_SIGNIN"] == console["OPERATOR_PASSKEY_SIGNIN"] == ""
    assert app["OPERATOR_IDENTITY_ENABLED"] == "" and app["OPERATOR_CONSOLE_STAFF_SECRET"]


@needs_bash4
@pytest.mark.parametrize("change", [
    {}, {"BOOTSTRAP_EMAIL": ""}, {"BOOTSTRAP_EMAIL": "", "TOKEN_SOURCE": "google", "SIGNIN_PROVIDER": "google"}])
def test_one_word_alone_is_refused_with_the_second_word_and_the_render_is_safe(run: Run, change) -> None:
    one = {**RESEND, **change, "PASSKEY_SIGNIN": "off"}
    code, out = _infra(one)
    assert code != 0 and WAY_BACK in out
    # By hand in the metadata, the render gives the passphrase door.
    r, _, app = run(_hand(one))
    assert r.returncode == 0 and "The named sign-in stays off" in r.stderr
    assert app["OPERATOR_IDENTITY_ENABLED"] == app["OPERATOR_PASSKEY_SIGNIN"] == ""


@needs_bash4
def test_one_word_alone_with_the_google_parts_left(run: Run) -> None:
    """The first admin has another domain, so infra.sh refuses it and names the
    second word. By hand, Google stays on, and the passphrase works beside it."""
    one = {**RESEND, **GOOGLE, "PASSKEY_SIGNIN": "off"}
    code, out = _infra(one)
    assert code != 0 and "is not on a domain of AROH_OPERATOR_STAFF_DOMAINS" in out and WAY_BACK in out
    r, _, app = run(_hand(one))
    assert r.returncode == 0 and app["OPERATOR_PASSKEY_SIGNIN"] == ""
    assert app["OPERATOR_IDENTITY_ENABLED"] == app["OPERATOR_PASSPHRASE_FALLBACK"] == "1"


# ── The patterns: infra.sh, render_env.sh and the Console agree ──────────────

LABEL = "a" * 63
LONG_DOMAIN = ".".join([LABEL] * 3 + ["b" * 61])  # 253 characters
GOOD = [
    ("SIGNIN_BRAND_NAME", v) for v in ("A", "Example", "Example & Co.", "A-b_c d.", "9 Lives", "x" * 64)
] + [
    (key, v) for key in ("MAIL_FROM", "BOOTSTRAP_EMAIL") for v in
    ("a@x.si", "a.b+c_d%e-f@mail.x-y.example", "a" * 64 + "@x.si", f"a@{LABEL}.si", f"a@{LONG_DOMAIN}")
] + [
    ("MAIL_SMTP_HOST", v) for v in ("localhost", "127.0.0.1", "relay.example.test", LONG_DOMAIN)
] + [("MAIL_SMTP_PORT", v) for v in ("1", "25", "465", "587", "9999", "10000", "59999", "65535")]
BAD = [
    ("PASSKEY_SIGNIN", v) for v in ("1", "ON", "yes", "on ")
] + [
    ("MAIL_TRANSPORT", v) for v in ("sendgrid", "SMTP", "resend smtp")
] + [
    ("SIGNIN_BRAND_NAME", v) for v in (" A", "A ", "A-", ".A", "A,B", 'A"B', "A$B", "A#B", "A/B", "A\tB", "=?A", "Café",
                                      "x" * 65)
] + [
    (key, v) for key in ("MAIL_FROM", "BOOTSTRAP_EMAIL") for v in
    (".a@x.si", "a.@x.si", "a..b@x.si", "a@-x.si", "a@x-.si", "a@x", "a@x..si", "a@x.si.", "A@x.si", "é@x.si",
     "a@x.si;b@x.si", "a@b@x.si", "A <a@x.si>", "@x.si", "a@", "a" * 65 + "@x.si", f"a@{LABEL}a.si",
     f"a@{LONG_DOMAIN}b")
] + [
    ("MAIL_SMTP_HOST", v) for v in ("relay", "Relay.example", "-a.example", "a_b.example", "a.example:25", "::1",
                                    f"{LABEL}a.example", LONG_DOMAIN + "b")
] + [("MAIL_SMTP_PORT", v) for v in ("0", "025", "65536", "70000", "99999", "100000", "-1", "smtp", "25 ")]


@needs_bash4
@pytest.mark.parametrize(("key", "value"), GOOD)
def test_a_value_that_the_scripts_accept_works_on_the_console(run: Run, key: str, value: str) -> None:
    base = SMTP if "SMTP" in key else RESEND
    r, console, _ = run(_metadata({**base, key: value}))
    assert r.returncode == 0, r.stderr
    assert console[f"OPERATOR_{key}"] == value
    config = signin_config(console)
    if key == "BOOTSTRAP_EMAIL":
        # The Console sends the first mail to it.
        assert config.bootstrap_email == value and _is_one_address(value)


@needs_bash4
@pytest.mark.parametrize(("key", "value", "locale"), [
    (*b, loc) for b in BAD for loc in ("C.UTF-8", "en_US.UTF-8") if loc == "C.UTF-8" or not b[1].isascii()])
def test_both_scripts_refuse_a_bad_value(run: Run, monkeypatch, key: str, value: str, locale: str) -> None:
    """In the locale of a laptop too, where a-z can take an accented letter."""
    monkeypatch.setenv("LC_ALL", locale)
    code, out = _infra({key: value})
    assert code != 0 and out.startswith(f"FAIL AROH_OPERATOR_{key} "), out
    r, console, app = run(_hand({**SMTP, key: value}))
    assert r.returncode != 0 and not console and not app
    assert f"{_meta(key)} holds a value that is not allowed" in r.stderr


# ── The files ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("tpl", "example", "names"), [
    (CONSOLE_TPL, "customer_console.env.example", IN_CONSOLE), (APP_TPL, "operator_console.env.example", IN_APP)])
def test_each_file_names_each_value_and_the_example_holds_none(tpl: Path, example: str, names: set[str]) -> None:
    template, env = _env_of(tpl), _env_of(HOSTINGER / example)
    assert names <= set(template) and names <= set(env)
    assert not [n for n in names if env[n]], "an example holds a value"
    # The app would do nothing with a name of the Console.
    assert names is IN_CONSOLE or not (IN_CONSOLE - IN_APP - {"OPERATOR_ALLOW_EMAIL_OTP"}) & set(env)


def test_the_two_secrets_come_from_the_store() -> None:
    template = _env_of(CONSOLE_TPL)
    assert template["OPERATOR_CODE_SECRET"] == "{{secret?:operator-code-secret}}"
    assert template["OPERATOR_MAIL_RESEND_KEY"] == "{{var:OPERATOR_MAIL_RESEND_KEY}}"
    assert template["OPERATOR_ALLOW_EMAIL_OTP"] == ""
    listed = _between(GCP / "infra.sh", "SECRETS=(", "\n)")
    # A person adds the code secret, and no new mail secret exists.
    assert re.findall(r'"(operator-code-secret:\w+)"', listed) == ["operator-code-secret:operator"]
    assert re.findall(r'"([\w-]*(?:resend|mail)[\w-]*):', listed) == ["resend-api-key", "gmail-oauth-id",
                                                                    "gmail-oauth-secret"]


def test_the_comma_guard_reads_the_two_free_values() -> None:
    guard = _between(GCP / "infra.sh", 'for v in "$AROH_ORG_NAME"', "; do")
    assert '"$AROH_OPERATOR_SIGNIN_BRAND_NAME" "$AROH_OPERATOR_MAIL_FROM"' in guard


def test_no_conf_sets_a_key() -> None:
    confs = list(GCP.glob("*.conf"))
    assert len(confs) >= 2
    for conf in confs:
        text = _read(conf)
        assert not [k for k in PASSKEY_DARK if f"AROH_OPERATOR_{k}" in text], conf.name
