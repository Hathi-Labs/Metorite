"""CRM-FORMS S5 A (task 4938): the forms host of the brand, and the local host.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"S5 build notes". Code: ``acb_common/brand.py`` (``forms_host``,
``forms_base_url``), ``acb_common/settings.py`` (``forms_public_base_url``)
and ``scripts/dev_up.sh`` (``gateway_env``).

Fences (R7):

1. Each brand has its forms host, and both ``brand.ts`` copies hold it.
   Mutation: drop ``forms_host`` from one copy. The copy test fails.
2. ``forms_base_url()`` gives the override with no final slash, else
   ``https://<forms_host>``, else ``""``. It never reads
   ``public_api_base_url``. Mutation: read ``public_api_base_url``. The
   test of the API host fails.
3. The local gateway gets ``FORMS_PUBLIC_BASE_URL`` on its own port, and a
   session secret that the fill token accepts. The secret comes from the
   random token of the stack, and the repo holds no value of it. Mutation:
   drop the secret line. The ``ft`` test fails.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_common import brand as brand_mod
from acb_common.brand import BRANDS, brand_for, forms_base_url

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev_up.sh"
BODY = SCRIPT.read_text(encoding="utf-8")
COPIES = [
    ROOT / "workbench" / "control_plane" / "src" / "lib" / "brand.ts",
    ROOT / "workbench" / "operator_console" / "src" / "lib" / "brand.ts",
]


def _settings(monkeypatch, **values) -> None:
    fake = SimpleNamespace(forms_public_base_url="", public_api_base_url="", brand="metorite")
    for k, v in values.items():
        setattr(fake, k, v)
    import acb_common.settings as settings_mod

    monkeypatch.setattr(settings_mod, "get_settings", lambda: fake)


# ── 1. The brand table ──────────────────────────────────────────────────────


def test_each_brand_has_its_forms_host():
    assert BRANDS["metorite"].forms_host == "forms.metorite.com"
    assert BRANDS["aroh"].forms_host == "forms.aroh.si"
    assert "metorite" not in BRANDS["aroh"].forms_host


@pytest.mark.parametrize("path", COPIES, ids=lambda p: p.parent.parent.parent.name)
def test_each_frontend_copy_holds_the_forms_host(path):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"// BRANDS-TABLE-START\n.*?= (\{.*?\n\});\n// BRANDS-TABLE-END", text, re.S)
    assert m, path
    table = json.loads(m.group(1))
    for key, b in BRANDS.items():
        assert table[key]["forms_host"] == b.forms_host
    assert re.search(r"^\s*forms_host: string;", text, re.M)


# ── 2. The one reader ───────────────────────────────────────────────────────


def test_the_default_is_https_and_the_metorite_host(monkeypatch):
    _settings(monkeypatch)
    assert forms_base_url() == "https://forms.metorite.com"


def test_the_brand_of_the_process_picks_the_host(monkeypatch):
    _settings(monkeypatch, brand="aroh")
    assert forms_base_url() == "https://forms.aroh.si"
    assert forms_base_url(brand_for("aroh")) == "https://forms.aroh.si"


@pytest.mark.parametrize("raw", ["http://localhost:8400", "http://localhost:8400/",
                                 "  http://localhost:8400//  "])
def test_the_override_wins_with_no_final_slash(monkeypatch, raw):
    _settings(monkeypatch, forms_public_base_url=raw)
    assert forms_base_url() == "http://localhost:8400"
    assert forms_base_url(brand_for("aroh")) == "http://localhost:8400"


def test_a_brand_with_no_host_gives_empty(monkeypatch):
    _settings(monkeypatch)
    assert forms_base_url(dataclasses.replace(BRANDS["aroh"], forms_host="")) == ""


def test_the_api_host_is_never_the_forms_host(monkeypatch):
    _settings(monkeypatch, public_api_base_url="https://api.example.test")
    assert forms_base_url() == "https://forms.metorite.com"


def test_the_setting_reads_its_env_name(monkeypatch):
    from acb_common.settings import Settings

    monkeypatch.delenv("FORMS_PUBLIC_BASE_URL", raising=False)
    assert Settings(_env_file=None).forms_public_base_url == ""  # type: ignore[call-arg]
    monkeypatch.setenv("FORMS_PUBLIC_BASE_URL", "https://forms.box.test/")
    assert Settings(_env_file=None).forms_public_base_url == "https://forms.box.test/"  # type: ignore[call-arg]


def test_the_brand_module_has_one_reader_of_the_setting():
    src = Path(brand_mod.__file__).read_text(encoding="utf-8")
    assert src.count("forms_public_base_url") == 2  # the docstring and the read
    assert "public_api_base_url\"" not in src


# ── 3. The local stack ──────────────────────────────────────────────────────

_BASH = None if os.name == "nt" else shutil.which("bash")
needs_bash = pytest.mark.skipif(_BASH is None, reason="needs bash")


def _gateway_env(repo: Path) -> dict[str, dict[str, str]]:
    env = {**os.environ, "DEV_UP_REPO": repo.as_posix(),
           "PROD_COPY_DIR": (repo / "no-copies").as_posix()}
    for name in ("DEV_UP_FLAGS_HOST", "DEV_UP_TOOL_PACKS", "DEV_UP_TOOL_BUILD",
                 "DEV_UP_DEMO_ORG_ID", "DEV_UP_DOOR_UPSTREAM", "DEV_UP_ORGS_ON"):
        env.pop(name, None)
    res = subprocess.run([_BASH, SCRIPT.as_posix(), "--print-env"], capture_output=True,
                         text=True, encoding="utf-8", timeout=60, env=env)
    assert res.returncode == 0, res.stderr
    out: dict[str, dict[str, str]] = {}
    section = ""
    for line in res.stdout.splitlines():
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            out[section] = {}
        elif "=" in line and section:
            k, v = line.split("=", 1)
            out[section][k] = v
    return out


@needs_bash
def test_the_local_gateway_serves_forms_on_its_own_port(tmp_path):
    env = _gateway_env(tmp_path)
    gw = env["gateway"]
    port = gw["GATEWAY_URL"].rsplit(":", 1)[1]
    assert gw["FORMS_PUBLIC_BASE_URL"] == f"http://localhost:{port}"
    assert "FORMS_PUBLIC_BASE_URL" not in env["web"]
    assert "GATEWAY_SESSION_SECRET" not in env["web"]


@needs_bash
def test_the_local_secret_comes_from_the_stack_token(tmp_path):
    state = tmp_path / ".dev_up"
    state.mkdir()
    token = "dev-0123456789abcdef0123456789abcdef"
    (state / "state").write_text(f"SLOT=7\nNAME=metorite-dev-x\nTOKEN={token}\nDATA=demo\n",
                                 encoding="utf-8")
    gw = _gateway_env(tmp_path)["gateway"]
    assert gw["GATEWAY_SESSION_SECRET"] == f"dev-session-{token}"
    assert gw["FORMS_PUBLIC_BASE_URL"] == "http://localhost:8407"


def test_the_repo_holds_no_value_of_the_local_secret():
    lines = [ln for ln in BODY.splitlines() if "GATEWAY_SESSION_SECRET=" in ln]
    assert lines == ['    "GATEWAY_SESSION_SECRET=dev-session-$TOKEN"'], lines
    # TOKEN is random for each stack, and the state folder is not committed.
    assert 'TOKEN="dev-$(head -c 16 /dev/urandom' in BODY
    assert ".dev_up/" in (ROOT / ".gitignore").read_text(encoding="utf-8")


@needs_bash
def test_the_fill_token_takes_the_local_secret(tmp_path, monkeypatch):
    """Without the line, the gateway reads the public default, and each local
    form post answers too_fast."""
    from acb_auth.member_proof import PUBLIC_DEFAULT_SECRETS, _usable
    from acb_common import get_settings
    from gateway.routes.crm import public_form

    secret = _gateway_env(tmp_path)["gateway"]["GATEWAY_SESSION_SECRET"]
    assert _usable(secret) and secret not in PUBLIC_DEFAULT_SECRETS
    monkeypatch.setattr(get_settings(), "gateway_session_secret", secret, raising=False)
    ft = public_form.issue_ft("door-1", now=1_800_000_000.0)
    assert ft
    assert public_form.check_ft("door-1", ft, now=1_800_000_010.0) is None
