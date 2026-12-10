"""CRM-FORMS S5 (task 4938): the forms host of the brand, the local host and the Caddy sites.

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
4. S5 B: the forms site of ``deploy/hostinger/caddy/Caddyfile`` and of
   ``deploy/gcp/caddy/Caddyfile.template`` sends only three door forms to the
   gateway. It matches the RAW request target, because Caddy sends the raw
   target upstream. It strips the cookie, ``Authorization`` and each identity
   header of the api site, and strips ``Set-Cookie``. Mutation: drop a strip
   line, or match the cleaned path. The pin of the site fails.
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


# ── 4. The Caddy sites (S5 B) ───────────────────────────────────────────────
# Spec: the "S5 build notes", part B, rules 1 to 4. Mutation: drop one strip
# line, or widen the matcher, or remove the catch-all 404. The pin of the
# site lines fails.

CADDY_PROD = ROOT / "deploy" / "hostinger" / "caddy" / "Caddyfile"
CADDY_GCP = ROOT / "deploy" / "gcp" / "caddy" / "Caddyfile.template"
CADDY_STAGING = ROOT / "deploy" / "hostinger" / "caddy" / "Caddyfile.staging"

# The site lines, comments and blanks dropped, whitespace folded.
#: The one allowlist line. It reads ``{http.request.orig_uri}``, the target as
#: the client sent it (path and query), never the cleaned path.
PAGE_RE = r"^/f/([A-Za-z0-9_-]{43}|embed[.]js)([?].*)?$"
SUBMIT_RE = r"^/f/[A-Za-z0-9_-]{43}/submit([?].*)?$"
NOTFORM = (
    '@notform expression `!((({method} == "GET" || {method} == "HEAD") && '
    f'{{http.request.orig_uri}}.matches("{PAGE_RE}")) || '
    f'({{method}} == "POST" && {{http.request.orig_uri}}.matches("{SUBMIT_RE}")))`'
)
FORMS_SITE = [
    NOTFORM,
    "respond @notform 404",
    "encode zstd gzip",
    "reverse_proxy 127.0.0.1:8080 {",
    "header_up X-Real-IP {remote_host}",
    "header_up -Cookie",
    "header_up -Authorization",
    "header_up -X-User-Email",
    "header_up -X-User-Role",
    "header_up -X-Actor-Via",
    "header_up -X-Agent-Connection",
    "header_up -X-Agent-Timestamp",
    "header_up -X-Agent-Signature",
    "header_down -Set-Cookie",
    "lb_try_duration 30s",
    "lb_try_interval 250ms",
    "}",
]


def _caddy_site(path: Path, host: str) -> list[str]:
    """The lines of one top-level site block, comments and blanks dropped."""
    out: list[str] = []
    depth = 0
    inside = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = " ".join(re.split(r"(?:^|\s)#", raw, maxsplit=1)[0].split())
        if not line:
            continue
        if depth == 0 and line == f"{host} {{":
            inside, depth = True, 1
            continue
        depth += line.count("{") - line.count("}")
        if inside:
            if depth == 0:
                return out
            out.append(line)
    raise AssertionError(f"{path.name} has no site {host}")


def _proxy_strips(lines: list[str]) -> set[str]:
    return {ln.split("-", 1)[1] for ln in lines if ln.startswith("header_up -")}


def test_the_production_forms_site_holds_the_pinned_lines():
    assert BRANDS["metorite"].forms_host == "forms.metorite.com"
    assert _caddy_site(CADDY_PROD, "forms.metorite.com") == FORMS_SITE


def test_the_gcp_forms_site_is_the_same_site_on_its_own_host():
    assert BRANDS["aroh"].forms_host.split(".", 1)[0] == "forms"
    assert _caddy_site(CADDY_GCP, "forms.{{BASE}}") == ["{{TLS}}", *FORMS_SITE]


def test_the_forms_site_strips_every_identity_header_of_the_api_site():
    """Rule 2. A new strip on the api site must reach the forms site too."""
    for path, host in ((CADDY_PROD, "api.metorite.com"), (CADDY_GCP, "api.{{BASE}}")):
        api = _proxy_strips(_caddy_site(path, host))
        assert api, host
        assert api | {"Cookie", "Authorization"} == _proxy_strips(FORMS_SITE)


TOKEN = "aB3_-" * 8 + "xyz"  # 43 characters of the token set

# Each request that must get 404, with the RAW target as the client sends it.
# The live check of 2026-12-05 (caddy 2.11.4, a stub upstream on loopback,
# curl --path-as-is) gave 404 for each one, and the stub saw none of them.
# The old rule (`not path_regexp ^/f/[^/]` on the cleaned path) let the
# DELETE through to the stub as /settings/llm/enabled-models/../../../../f/abc.
REFUSED = [
    ("GET", "/x/../f/abc"), ("GET", "/internal/../f/abc"),
    ("GET", "/a/%2e%2e/f/abc"), ("GET", "/a/..%2ff/abc"),
    ("GET", f"/x/../f/{TOKEN}"), ("GET", f"/internal/../f/{TOKEN}"),
    ("GET", f"/a/%2e%2e/f/{TOKEN}"), ("GET", f"/a/..%2ff/{TOKEN}"),
    ("DELETE", "/settings/llm/enabled-models/../../../../f/abc"),
    ("GET", "/settings/llm/enabled-models/../../../../f/abc"),
    ("GET", "/"), ("GET", "/health"), ("GET", "/f/"), ("GET", "/f"),
    ("GET", "/F/abc"), ("GET", f"/F/{TOKEN}"), ("GET", "/f/../health"),
    ("GET", "/f/%2e%2e/health"), ("GET", "/f/..%2fhealth"), ("GET", "//f/../health"),
    ("GET", "/f/abc"), ("GET", f"/f/{TOKEN}/"), ("GET", f"/f/{TOKEN}x"),
    ("GET", f"/f/{TOKEN};x"), ("GET", f"/f/{TOKEN}/../../health"),
    ("GET", f"/f/{TOKEN}/%2e%2e/%2e%2e/health"), ("GET", f"/f/{TOKEN}%2fsubmit"),
    ("GET", "/f/%61" + TOKEN[1:]), ("GET", f"/f/{TOKEN}/submit/../../../internal/x"),
    ("GET", "/f/embed.js/../../health"), ("GET", "/f/embed%2ejs"), ("GET", "/f/EMBED.JS"),
    ("GET", f"/f/{TOKEN}/submit"), ("POST", f"/f/{TOKEN}"), ("POST", "/f/embed.js"),
    ("DELETE", f"/f/{TOKEN}"), ("PUT", f"/f/{TOKEN}/submit"),
    ("PATCH", f"/f/{TOKEN}/submit"), ("OPTIONS", f"/f/{TOKEN}"),
    ("GET", f"http://forms.metorite.com/x/../f/{TOKEN}"),
]
# Each request that must reach the gateway, with its query.
PASSED = [
    ("GET", f"/f/{TOKEN}"), ("HEAD", f"/f/{TOKEN}"),
    ("GET", f"/f/{TOKEN}?tag=spring&embed=1&utm_source=x"),
    ("POST", f"/f/{TOKEN}/submit"), ("POST", f"/f/{TOKEN}/submit?tag=spring"),
    ("GET", "/f/embed.js"), ("HEAD", "/f/embed.js"), ("GET", "/f/embed.js?v=2"),
]


def _passes(method: str, target: str) -> bool:
    """The CEL line of NOTFORM, in Python. Go's RE2 and `re` agree on it."""
    page = method in ("GET", "HEAD") and re.search(PAGE_RE, target) is not None
    submit = method == "POST" and re.search(SUBMIT_RE, target) is not None
    return page or submit


def test_only_the_form_paths_reach_the_gateway():
    """Rule 1. Each request that is not a door form gets 404 before the proxy."""
    site = FORMS_SITE
    assert [ln for ln in site if ln.startswith("reverse_proxy")] == ["reverse_proxy 127.0.0.1:8080 {"]
    assert site.index("respond @notform 404") < site.index("reverse_proxy 127.0.0.1:8080 {")
    for method, target in REFUSED:
        assert not _passes(method, target), (method, target)
    for method, target in PASSED:
        assert _passes(method, target), (method, target)


def test_the_matcher_reads_the_raw_target_not_the_cleaned_path():
    """The review P1. `path` and `path_regexp` match a cleaned, decoded copy,
    and Caddy sends the raw target upstream. Only the raw target is safe."""
    line = NOTFORM
    assert line.count("{http.request.orig_uri}.matches(") == 2
    for cleaned in ("path_regexp", "{path}", "{http.request.uri.path}",
                    "{http.request.orig_uri.path}", "{uri}"):
        assert cleaned not in line, cleaned
    for regexp in (PAGE_RE, SUBMIT_RE):
        assert regexp.startswith("^/f/") and regexp.endswith("([?].*)?$")
        # No "." outside [.], and no "%", so a dot segment or an escape fails.
        assert "%" not in regexp and "." not in regexp.replace("[.]", "").replace(".*", "")


def test_the_token_set_is_the_set_of_the_door():
    """The site and ``public_door.TOKEN_RE`` hold the same 43-character set.
    Mutation: change the length or the set in one place. This test fails."""
    from gateway.public_door import TOKEN_RE, mint_token

    assert TOKEN_RE.pattern == r"\A[A-Za-z0-9_-]{43}\Z"
    for regexp in (PAGE_RE, SUBMIT_RE):
        assert "[A-Za-z0-9_-]{43}" in regexp
    for _ in range(20):
        tok = mint_token()
        assert _passes("GET", f"/f/{tok}") and _passes("POST", f"/f/{tok}/submit")


def test_the_door_serves_only_the_methods_the_site_lets_through():
    """GET for the page, GET and HEAD for the embed script (S6), POST for the
    submit. No route of the door needs OPTIONS: the form posts to its own
    origin. A new route fails here until the site's allowlist passes it."""
    from gateway.routes import public_door as door_routes

    got = {(r.path, frozenset(r.methods)) for r in door_routes.router.routes}
    assert got == {("/f/embed.js", frozenset({"GET", "HEAD"})),
                   ("/f/{token}", frozenset({"GET"})),
                   ("/f/{token}/submit", frozenset({"POST"}))}


def test_the_staging_caddyfile_has_no_forms_site():
    assert "forms." not in CADDY_STAGING.read_text(encoding="utf-8")


def test_the_gcp_stack_sets_its_own_forms_address():
    """Rule 4. The test VM gives its own forms host, not the brand host."""
    env = (ROOT / "deploy" / "gcp" / "env" / "app.env.template").read_text(encoding="utf-8")
    assert re.search(r"^FORMS_PUBLIC_BASE_URL=\{\{var:FORMS_URL\}\}$", env, re.M)
    render = (ROOT / "deploy" / "gcp" / "render_env.sh").read_text(encoding="utf-8")
    assert '  [FORMS_URL]="https://forms.$base"' in render.splitlines()
