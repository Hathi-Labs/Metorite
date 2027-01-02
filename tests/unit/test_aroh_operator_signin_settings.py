"""OPC-ID-1 (task 6968): the named sign-in of the operator console, as settings.

``render_env.sh`` writes both env files again at each Aroh release. So a value
that is not in the deploy config goes away, and a flip by hand does not last.

The rules (R7):

1. Each sign-in value goes from ``AROH_OPERATOR_*`` through the VM metadata into
   the Customer Console env, the console app env, or both. A second render
   keeps it.
2. ⚠️ Ships dark. With no key, each value renders blank and no other line moves.
   No ``.conf`` in the repo sets one of these keys.
3. 🔴 The lock-out fence. ``infra.sh`` refuses the flag with a part missing, and
   the render keeps the flag off for a key that a person wrote by hand.
4. Both Hostinger examples name each value, and hold none.
5. The brand gives settings only. No sign-in code reads the brand.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.unit import test_aroh_metorite_parity as par
from tests.unit.test_aroh_self_signup import _env_of, _read, needs_bash4

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
HOSTINGER = ROOT / "deploy" / "hostinger"
CONSOLE_TPL = GCP / "env" / "customer_console.env.template"
APP_TPL = GCP / "env" / "operator_console.env.local.template"
needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

#: setting -> (a value, the env name, the rendered value, in the Console, in the app)
SETTINGS: dict[str, tuple[str, str, str, bool, bool]] = {
    "IDENTITY": ("on", "OPERATOR_IDENTITY_ENABLED", "1", False, True),
    "PASSPHRASE_FALLBACK": ("on", "OPERATOR_PASSPHRASE_FALLBACK", "1", False, True),
    "TOKEN_SOURCE": ("google", "OPERATOR_TOKEN_SOURCE", "google", True, True),
    "SIGNIN_PROVIDER": ("google", "OPERATOR_SIGNIN_PROVIDER", "google", True, True),
    "ADMISSION_MODE": ("directory", "OPERATOR_ADMISSION_MODE", "directory", True, False),
    "GOOGLE_HD": ("staff.example", "OPERATOR_GOOGLE_HD", "staff.example", True, True),
    "STAFF_DOMAINS": ("staff.example;two.example", "OPERATOR_STAFF_DOMAINS",
                      "staff.example,two.example", True, False),
    "BOOTSTRAP_EMAIL": ("first@staff.example", "OPERATOR_BOOTSTRAP_EMAIL",
                        "first@staff.example", True, False),
}
#: OPC-PK-2c: `off` and `none` for the passkey sign-in, which has its own file,
#: test_aroh_operator_passkey_settings.py.
PASSKEY_DARK = {
    "PASSKEY_SIGNIN": "off", "SIGNIN_BRAND_NAME": "none", "MAIL_TRANSPORT": "none",
    "MAIL_FROM": "none", "MAIL_SMTP_HOST": "none", "MAIL_SMTP_PORT": "none"}
ALL_ON = {k: v[0] for k, v in SETTINGS.items()}
IN_CONSOLE = {v[1] for v in SETTINGS.values() if v[3]}
IN_APP = {v[1] for v in SETTINGS.values() if v[4]}


def _meta(setting: str) -> str:
    return "aroh-operator-" + setting.lower().replace("_", "-")


def _between(path: Path, start: str, end: str) -> str:
    text = _read(path)
    at = text.index(start)
    return text[at:text.index(end, at)]


# ── infra.sh: the settings, the checks, the metadata ────────────────────────

def _infra(settings: dict[str, str]) -> tuple[int, str]:
    """Run the real defaults, checks and metadata lines on *settings*."""
    infra = GCP / "infra.sh"
    script = (
        "set -euo pipefail\n"
        "fail() { printf 'FAIL %s\\n' \"$*\"; exit 1; }\n"
        + "".join(f"AROH_OPERATOR_{k}='{v}'\n" for k, v in settings.items())
        + _between(infra, 'AROH_OPERATOR_IDENTITY="${AROH_OPERATOR_IDENTITY:-}"', "# The deployment-key arm (task 5999)")
        + _between(infra, 'case "$AROH_OPERATOR_IDENTITY" in', '\ncmd="${1:-plan}"')
        + "\nm=x\n"
        + _between(infra, '  m="$m,aroh-operator-identity=', '  [ -z "$AROH_ACB_ENV" ]')
        + "\nprintf '%s' \"$m\"\n"
    )
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                       encoding="utf-8", timeout=30, check=False)
    return r.returncode, r.stdout + r.stderr


def _metadata(settings: dict[str, str]) -> dict[str, str]:
    code, out = _infra(settings)
    assert code == 0, out
    # gcloud --metadata splits on "," so this split is the one it makes.
    return dict(part.split("=", 1) for part in out.split(",")[1:])


@needs_bash
def test_infra_writes_each_key_even_when_nothing_is_set() -> None:
    """`configure` never removes a key, so an old value needs an explicit off."""
    dark = {_meta(k): v for k, v in PASSKEY_DARK.items()}
    assert _metadata({}) == dark | {
        _meta(k): "off" if k in {"IDENTITY", "PASSPHRASE_FALLBACK"} else "none" for k in SETTINGS}
    assert _metadata(ALL_ON) == dark | {_meta(k): v for k, v in ALL_ON.items()}


BAD = [
    ("IDENTITY", "1"), ("PASSPHRASE_FALLBACK", "yes"), ("TOKEN_SOURCE", "auth0"),
    ("SIGNIN_PROVIDER", "email"), ("ADMISSION_MODE", "regsitry"),
    ("GOOGLE_HD", "*"), ("GOOGLE_HD", "a.example;b.example"), ("GOOGLE_HD", "Staff.example"),
    ("STAFF_DOMAINS", ";"), ("STAFF_DOMAINS", "a.example b.example"), ("STAFF_DOMAINS", "@a.example"),
    ("STAFF_DOMAINS", "a.example;"), ("BOOTSTRAP_EMAIL", "nobody"),
]
#: setting -> the end of the one message that its own check prints.
REFUSAL = {
    "IDENTITY": "must be on or off",
    "PASSPHRASE_FALLBACK": "must be on or off",
    "TOKEN_SOURCE": "must be google or supabase",
    "SIGNIN_PROVIDER": "must be google or azure",
    "ADMISSION_MODE": "must be directory or registry",
    "GOOGLE_HD": "is not one domain",
    "STAFF_DOMAINS": "is not a list of domains separated by ';'",
    "BOOTSTRAP_EMAIL": "is not a lower-case address",
}


@needs_bash
@pytest.mark.parametrize(("key", "value"), BAD)
def test_infra_refuses_a_bad_value(key: str, value: str) -> None:
    """Each case sets ONE key, so no other check can hide a missing one."""
    code, out = _infra({key: value})
    assert code != 0, f"infra.sh takes AROH_OPERATOR_{key}={value}"
    assert f"FAIL AROH_OPERATOR_{key} {REFUSAL[key]}\n" in out


def test_the_comma_guard_reads_the_three_free_values() -> None:
    guard = _between(GCP / "infra.sh", 'for v in "$AROH_ORG_NAME"', "; do")
    for k in ("GOOGLE_HD", "STAFF_DOMAINS", "BOOTSTRAP_EMAIL"):
        assert f'"$AROH_OPERATOR_{k}"' in guard


MISSING_PART = [
    ("PASSPHRASE_FALLBACK", ""), ("PASSPHRASE_FALLBACK", "off"), ("TOKEN_SOURCE", ""),
    ("TOKEN_SOURCE", "supabase"), ("SIGNIN_PROVIDER", ""), ("SIGNIN_PROVIDER", "azure"),
    ("GOOGLE_HD", ""), ("STAFF_DOMAINS", ""),
]


@needs_bash
@pytest.mark.parametrize(("key", "value"), MISSING_PART)
def test_infra_refuses_the_flag_with_a_part_missing(key: str, value: str) -> None:
    settings = {**ALL_ON, "BOOTSTRAP_EMAIL": "", key: value}
    code, out = _infra(settings)
    assert code != 0
    assert "AROH_OPERATOR_IDENTITY=on needs" in out
    # The same set with the flag off is a legal step before the flip.
    assert _infra({**settings, "IDENTITY": "off"})[0] == 0


@needs_bash
def test_infra_refuses_a_first_admin_off_the_staff_domains() -> None:
    code, out = _infra({**ALL_ON, "BOOTSTRAP_EMAIL": "first@other.example"})
    assert code != 0
    assert "is not on a domain of" in out


# ── render_env.sh: the real render of both files ─────────────────────────────

def _render(tmp_path: Path, meta: dict[str, str], *,
            unreadable: str = "") -> tuple[subprocess.CompletedProcess[str], Path]:
    """Render both files with the real code, TWICE, over the same targets."""
    tmp_path.mkdir(exist_ok=True)
    render = GCP / "render_env.sh"
    arms = "".join(f"instance/attributes/{k}) printf '%s' '{v}' ;; " for k, v in meta.items())
    pre = (f"md_key() {{ case \"$1\" in {arms}*) printf '' ;; esac; }}\n"
           f"cache[{unreadable}]=\n" if unreadable else
           f"md_key() {{ case \"$1\" in {arms}*) printf '' ;; esac; }}\n")
    pre += _between(render, "# The named sign-in of the operator console (OPC-ID-1",
                    "# CRM and Knowledge (task 5936)")
    r, out = par._render_with(tmp_path, "", "", pre=pre)
    if r.returncode != 0:
        return r, out
    calls = [ln for ln in _read(render).splitlines()
             if ln.startswith(('render "$GCP_DIR/env/customer_console.env.template"',
                               'render "$GCP_DIR/env/operator_console.env.local.template"'))]
    assert len(calls) == 2
    (out / "apps" / "services" / "customer_console").mkdir(parents=True)
    (out / "workbench" / "operator_console").mkdir(parents=True)
    script = tmp_path / "render.sh"
    script.write_text(_read(script) + "\n".join(calls) + "\n", encoding="utf-8", newline="\n")
    seen = []
    for _ in range(2):
        r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PARITY": "", "DECIDE": ""}, timeout=60, check=False)
        assert r.returncode == 0, r.stderr
        seen.append([_read(p) for p in _files(out)])
    assert seen[0] == seen[1], "a second release changes the files"
    return r, out


def _files(out: Path) -> tuple[Path, Path]:
    return (out / "apps" / "services" / "customer_console" / ".env",
            out / "workbench" / "operator_console" / ".env.local")


@needs_bash4
def test_set_values_reach_both_files_and_a_second_release_keeps_them(tmp_path: Path) -> None:
    """The metadata comes from the real infra.sh lines, so the key names agree."""
    r, out = _render(tmp_path, _metadata(ALL_ON))
    assert r.returncode == 0, r.stderr
    console, app = (_env_of(p) for p in _files(out))
    for _, name, want, in_console, in_app in SETTINGS.values():
        assert console.get(name) == (want if in_console else None), name
        assert app.get(name) == (want if in_app else None), name
    # The values that rendered before this slice are still there.
    assert console["OPERATOR_GOOGLE_CLIENT_ID"] == app["OPERATOR_GOOGLE_CLIENT_ID"] == "fake-operator-google-id"
    assert app["OPERATOR_GOOGLE_CLIENT_SECRET"] == "fake-operator-google-secret"
    assert app["OPERATOR_CONSOLE_ORIGIN"] == "https://operator.example.test"
    assert "!!" not in r.stderr


@needs_bash4
@pytest.mark.parametrize("meta", ["no key", "configure with nothing set"])
def test_with_nothing_set_each_value_is_blank_and_no_other_line_moves(tmp_path: Path, meta: str) -> None:
    r, out = _render(tmp_path / "dark", {} if meta == "no key" else _metadata({}))
    assert r.returncode == 0, r.stderr
    _, lit = _render(tmp_path / "lit", _metadata(ALL_ON))
    for dark, on, names in zip(_files(out), _files(lit), (IN_CONSOLE, IN_APP), strict=True):
        env = _env_of(dark)
        assert {n: env[n] for n in names} == dict.fromkeys(names, "")

        def rest(p: Path, names: set[str] = names) -> list[str]:
            return [ln for ln in _read(p).splitlines() if ln.split("=", 1)[0] not in names]

        assert rest(dark) == rest(on)


@needs_bash4
@pytest.mark.parametrize(("key", "value"), [b for b in BAD if b[0] not in {"IDENTITY", "PASSPHRASE_FALLBACK"}]
                         + [("IDENTITY", "ON"), ("PASSPHRASE_FALLBACK", "1")])
def test_the_render_stops_on_a_bad_value(tmp_path: Path, key: str, value: str) -> None:
    r, _ = _render(tmp_path, {**_metadata(ALL_ON), _meta(key): value})
    assert r.returncode != 0
    assert f"{_meta(key)} holds a value that is not allowed" in r.stderr


@needs_bash4
@pytest.mark.parametrize(("key", "value"), [m for m in MISSING_PART if m[1]] + [
    ("GOOGLE_HD", "none"), ("STAFF_DOMAINS", "none"), ("TOKEN_SOURCE", "none")])
def test_a_key_written_by_hand_cannot_lock_the_console(tmp_path: Path, key: str, value: str) -> None:
    r, out = _render(tmp_path, {**_metadata(ALL_ON), _meta(key): value})
    assert r.returncode == 0, r.stderr
    app = _env_of(_files(out)[1])
    assert app["OPERATOR_IDENTITY_ENABLED"] == ""
    assert app["OPERATOR_CONSOLE_STAFF_SECRET"]
    assert "The named sign-in stays off" in r.stderr


@needs_bash4
def test_an_unreadable_google_secret_is_loud_and_leaves_the_way_back(tmp_path: Path) -> None:
    r, out = _render(tmp_path, _metadata(ALL_ON), unreadable="operator-google-secret")
    app = _env_of(_files(out)[1])
    assert app["OPERATOR_GOOGLE_CLIENT_SECRET"] == ""
    assert app["OPERATOR_PASSPHRASE_FALLBACK"] == "1"
    assert "operator-google-secret is not readable" in r.stderr


def test_no_conf_in_the_repo_sets_a_key() -> None:
    confs = list(GCP.glob("*.conf"))
    assert {p.name for p in confs} >= {"gcp.conf", "gcp.prod.conf"}
    for conf in confs:
        # The Clean start page is no sign-in key, and only production has it on
        # (test_aroh_operator_clean_start_setting.py pins that).
        allowed = {"AROH_OPERATOR_ORG_ALIASES"}
        if conf.name == "gcp.prod.conf":
            allowed.add("AROH_OPERATOR_CLEAN_START")
        keys = [k for k in _env_of(conf) if k.startswith("AROH_OPERATOR_") and k not in allowed]
        assert not keys, f"{conf.name} sets {keys}: the flip is an owner step"


# ── The Hostinger examples ───────────────────────────────────────────────────

@pytest.mark.parametrize(("name", "tpl", "names"), [
    ("customer_console.env.example", CONSOLE_TPL, IN_CONSOLE | {"OPERATOR_GOOGLE_CLIENT_ID"}),
    ("operator_console.env.example", APP_TPL,
     IN_APP | {"OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET", "OPERATOR_CONSOLE_ORIGIN"}),
])
def test_the_hostinger_example_names_each_value_and_holds_none(name: str, tpl: Path, names: set[str]) -> None:
    env = _env_of(HOSTINGER / name)
    operator = {k: v for k, v in env.items() if k.startswith("OPERATOR_")}
    assert names <= set(operator)
    assert names <= set(_env_of(tpl)), "the Aroh template lacks a name of the example"
    assert not [k for k, v in operator.items() if v], "an example holds a value"
    # A name of the other program would do nothing here, and its reader would think it does.
    other = (IN_APP - IN_CONSOLE) if "customer" in name else (IN_CONSOLE - IN_APP)
    assert not other & set(operator)


# ── One code path (operator_signin_and_record.md §3.2) ───────────────────────

def test_no_signin_code_reads_the_brand() -> None:
    """The brand gives settings only. The login page takes WORDS from the brand,
    and ``parity.test.ts`` lists it. So this names the code that decides."""
    app = ROOT / "workbench" / "operator_console" / "src"
    files = list((ROOT / "apps" / "services" / "customer_console" / "customer_console").rglob("*.py"))
    files += [app / "lib" / f"{n}.ts" for n in
              ("identity", "googleSignin", "otp", "passkeySignin", "route", "session", "sessionCookie",
               "signinPost", "staff", "webauthn", "whoami")]
    files += [app / "proxy.ts", *(app / "app" / "api" / "operator" / "signin").rglob("route.ts")]
    files += [app / "app" / "api" / "operator" / p / "route.ts"
              for p in ("session", "google/start", "google/callback")]
    assert len(files) > 40
    brand = re.compile(
        r"""["'](NEXT_PUBLIC_)?BRAND["']|env\.(NEXT_PUBLIC_)?BRAND\b|["'][^"'\n]*/brand["']"""
        r"""|\bbrand\s+import\b|\bimport\s+brand\b|[=!]==?\s*["'](aroh|metorite)["']""")
    assert brand.search('os.environ.get("BRAND")')
    assert brand.search("from acb_common.brand import brand")
    readers = [f"{p.relative_to(ROOT)}: {m.group(0)}" for p in files if (m := brand.search(_read(p)))]
    assert not readers
