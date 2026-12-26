"""Task 6868: the GitHub App of Aroh (``aroh.si``), from the manifest to the VM.

Spec: ``project-docs/specs/github_integration.md`` §13.2, §14.1 and §15. The
runbook is ``deploy/gcp/GITHUB_APP.md``. The tests run the REAL ``render_env.sh``
and the REAL ``infra.sh``, on a copy of ``deploy/gcp`` with fake ``curl``,
``gcloud``, ``sudo`` and ``psql``. Nothing reaches Google, GitHub or a VM. They
fence (R7):

1. The Aroh manifest names Aroh hosts only, and asks for §13.2.
2. No secret, a part of the six, or a bad key keeps the feature OFF, and the
   render still succeeds. No value reaches the output.
3. Six good secrets give each setting, and the key file with mode 0640. Only a
   404 of the key secret removes that file, because all releases share it.
4. ``*`` and a typo are refused. Only the word ``all`` opens every org.
5. ``infra.sh github-app`` sends each value on stdin only, refuses an App of
   another host, and writes nothing in a refusal.
6. The Metorite manifests keep each byte.
7. The proxy sends the webhook and the callback to the right port.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
ORG_A = "11111111-2222-3333-4444-555555555555"
ORG_B = "99999999-2222-3333-4444-555555555555"
BASE = "aroh.si"

# Fake values, built at run time so that no literal reaches the secret scan.
PLAIN = {
    "github-app-id": "4" * 7,
    "github-app-slug": "aroh-" + "slug" * 2,
    "github-app-client-id": "Iv23." + "li" * 7,
    "github-app-client-secret": "c5" * 20,
    "github-app-webhook-secret": "e7" * 20,
}
SETTING = {
    "github-app-id": "GITHUB_APP_ID",
    "github-app-slug": "GITHUB_APP_SLUG",
    "github-app-client-id": "GITHUB_APP_CLIENT_ID",
    "github-app-client-secret": "GITHUB_APP_CLIENT_SECRET",
    "github-app-webhook-secret": "GITHUB_APP_WEBHOOK_SECRET",
}
KEY_ID = "github-app-private-key"


def _pem(kind: str = "rsa", pkcs8: bool = False) -> str:
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    key: Any = (rsa.generate_private_key(public_exponent=65537, key_size=2048)
                if kind == "rsa" else ec.generate_private_key(ec.SECP256R1()))
    form = ser.PrivateFormat.PKCS8 if pkcs8 else ser.PrivateFormat.TraditionalOpenSSL
    return key.private_bytes(ser.Encoding.PEM, form, ser.NoEncryption()).decode()


PEM = _pem()
OTHER_PEM = _pem()


def _bad_pems() -> dict[str, str]:
    head, tail = "-----BEGIN RSA PRIV" + "ATE KEY-----", "-----END RSA PRIV" + "ATE KEY-----"
    lines = PEM.splitlines()
    return {
        "text": "not a key",
        "junk-body": f"{head}\n{'QUJD' * 16}\n{tail}\n",
        "cut": "\n".join([*lines[:6], tail]) + "\n",
        "elliptic": _pem("ec", pkcs8=True),
        "text-before": "a note\n" + PEM,
    }


BAD_PEMS = _bad_pems()


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _exe(p: Path, text: str) -> None:
    p.write_text(text, encoding="utf-8", newline="\n")
    p.chmod(0o755)


def _bash_has_maps() -> bool:
    if shutil.which("bash") is None or shutil.which("openssl") is None:
        return False
    r = subprocess.run(["bash", "-c", "declare -A m=()"], capture_output=True, timeout=10)
    return r.returncode == 0


needs_bash4 = pytest.mark.skipif(not _bash_has_maps(), reason="needs bash 4 or later, and openssl")


def _assert_no_leak(text: str, *pems: str) -> None:
    for name, value in PLAIN.items():
        assert value not in text, name
    for pem in (PEM, *pems):
        for line in pem.splitlines():
            if len(line) > 12 and not line.startswith("-----"):
                assert line not in text, "a line of the private key is in the output"


def _script() -> Any:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import github_app_manifest
    finally:
        sys.path.pop(0)
    return github_app_manifest


CONVERSION = {
    "id": 123456, "slug": "s", "client_id": "Iv23.client",
    "client_secret": "cs", "webhook_secret": "ws",
}
REDIRECT = "http://127.0.0.1:5555/redirect"
PERMISSIONS = {  # §13.2
    "metadata": "read", "pull_requests": "read", "checks": "read", "statuses": "read",
    "members": "read", "issues": "write", "vulnerability_alerts": "read",
}


# ── 1. The manifest of Aroh ──────────────────────────────────────────────────


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (str(k), *_strings(v))]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def test_the_aroh_manifest_names_aroh_hosts_only() -> None:
    script = _script()
    env = script.ENVIRONMENTS["aroh"]
    manifest = script.build_manifest(env, REDIRECT)
    texts = [*_strings(manifest), script.env_lines(env, CONVERSION), env.file_stem]
    hosts = {h for t in texts for h in re.findall(r"https?://([^/:\s\"']+)", t)}
    assert hosts == {BASE, f"app.{BASE}", f"api.{BASE}", "127.0.0.1"}
    assert not [t for t in texts if "metorite" in t.lower()]
    # The hosts are those that the deploy of aroh-prod serves.
    base = re.findall(r"^AROH_BASE_HOST=(\S+)$", _read(GCP / "gcp.prod.conf"), re.M)
    assert base == [BASE]
    assert manifest["name"] == "Aroh"
    assert manifest["url"] == f"https://{base[0]}"
    assert manifest["hook_attributes"] == {"url": f"https://api.{base[0]}/webhooks/github", "active": True}
    assert manifest["callback_urls"] == [f"https://app.{base[0]}/api/integrations/github/callback"]
    assert manifest["public"] is True
    assert manifest["default_permissions"] == PERMISSIONS
    assert manifest["default_events"] == ["pull_request", "check_suite", "check_run", "status", "issues"]


def test_the_aroh_description_is_true_to_the_write_permission() -> None:
    """Issues is ``write``, so "It writes nothing" is false for this App."""
    text = _script().ENVIRONMENTS["aroh"].description
    assert "Aroh" in text and "comment on an issue" in text
    # `members` and `vulnerability_alerts` are read permissions of §13.2.
    assert "organization members and security alerts" in text
    assert "writes nothing to GitHub" not in text


def test_the_aroh_env_file_names_the_key_path_of_the_render_and_its_own_push() -> None:
    script = _script()
    text = script.env_lines(script.ENVIRONMENTS["aroh"], CONVERSION)
    assert "GITHUB_APP_PRIVATE_KEY_PATH=/etc/aroh/github-app.pem\n" in text
    assert "APP_PUBLIC_URL=https://app.aroh.si\n" in text
    assert "GITHUB_APP_ENABLED=false\n" in text
    assert "scripts/secrets.sh" not in text and "infra.sh github-app" in text
    # The render writes the file at that path.
    assert "AROH_ETC=/etc/aroh\n" in _read(GCP / "lib.sh")
    assert 'gh_pem="$AROH_ETC/github-app.pem"' in _read(GCP / "render_env.sh")


_METORITE = {
    "staging": ("Metorite (staging)", "https://dev.metorite.com", "https://api.dev.metorite.com",
                "https://dev.metorite.com", "false"),
    "production": ("Metorite", "https://metorite.com", "https://api.metorite.com",
                   "https://app.metorite.com", "true"),
}


@pytest.mark.parametrize("env_key", ["staging", "production"])
def test_the_metorite_output_keeps_each_byte(env_key: str) -> None:
    """The text of both, as main gave it before task 6868 (order included)."""
    script = _script()
    env = script.ENVIRONMENTS[env_key]
    name, home, api, app, public = _METORITE[env_key]
    assert json.dumps(script.build_manifest(env, REDIRECT)) == (
        f'{{"name": "{name}", "url": "{home}", "description": "Metorite reads the state of pull '
        'requests and checks, so a task shows its pull request. It writes nothing to GitHub.", '
        f'"hook_attributes": {{"url": "{api}/webhooks/github", "active": true}}, '
        '"redirect_url": "http://127.0.0.1:5555/redirect", '
        f'"callback_urls": ["{app}/api/integrations/github/callback"], "public": {public}, '
        '"request_oauth_on_install": true, "setup_on_update": false, "default_permissions": '
        '{"metadata": "read", "pull_requests": "read", "checks": "read", "statuses": "read", '
        '"members": "read", "issues": "write", "vulnerability_alerts": "read"}, "default_events": '
        '["pull_request", "check_suite", "check_run", "status", "issues"]}'
    )
    assert script.env_lines(env, CONVERSION) == (
        f"# The {name} GitHub App. Written by scripts/github_app_manifest.py.\n"
        "# Push it with scripts/secrets.sh. Never commit this file.\n"
        "GITHUB_APP_ENABLED=false\nGITHUB_APP_ID=123456\nGITHUB_APP_SLUG=s\n"
        "GITHUB_APP_CLIENT_ID=Iv23.client\nGITHUB_APP_CLIENT_SECRET=cs\n"
        "GITHUB_APP_WEBHOOK_SECRET=ws\n"
        "GITHUB_APP_PRIVATE_KEY_PATH=/opt/acb/github-app.pem\n"
        f"APP_PUBLIC_URL={app}\n"
    )


def test_no_entry_of_the_metorite_secrets_manifest_is_for_aroh() -> None:
    assert "aroh" not in _read(ROOT / "deploy" / "secrets" / "manifest.json").lower()


# ── The real render, on a fake VM ────────────────────────────────────────────

# The metadata server and Secret Manager, from files. A secret that is not of
# the GitHub App always has a value. <name>.code is an HTTP code to answer.
_CURL = r"""#!/bin/bash
out=/dev/stdout; w=""; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift 2 ;;
    -w) w=1; shift 2 ;;
    -K) cat > /dev/null; shift 2 ;;
    -H|-m) shift 2 ;;
    -*) shift ;;
    *) url="$1"; shift ;;
  esac
done
code=404
case "$url" in
  http://metadata.google.internal/*)
    f="$FAKE/md/${url#*computeMetadata/v1/}"
    if [ -f "$f" ]; then code=200; cat "$f" > "$out"; fi ;;
  https://secretmanager.googleapis.com/*)
    n="${url#*/secrets/}"; n="${n%%/*}"; f="$FAKE/secrets/$n"
    printf '%s\n' "$n" >> "$FAKE/reads"
    if [ -f "$f.code" ]; then code="$(head -1 "$f.code")"; sed -i 1d "$f.code"; [ -s "$f.code" ] || rm -f "$f.code"
    elif [ -f "$f" ]; then code=200; v="$(base64 -w0 < "$f")"
    else case "$n" in *github-app-*) ;; *) code=200; v="$(printf 'v-%s' "$n" | base64 -w0)" ;; esac; fi
    [ "$code" != 200 ] || printf '{"payload":{"data":"%s"}}' "$v" > "$out" ;;
esac
[ -z "$w" ] || { printf '%s' "$code"; exit 0; }
[ "$code" = 200 ] || exit 22
"""
_INSTALL = r"""#!/bin/bash
printf 'install %s\n' "$*" >> "$FAKE/acts"
a=()
while [ $# -gt 0 ]; do case "$1" in -o|-g) shift 2 ;; *) a+=("$1"); shift ;; esac; done
exec /usr/bin/install "${a[@]}"
"""


class Vm:
    """The root clone, the app folder, the metadata and the secrets of one VM."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.fake, self.etc, self.app = tmp / "fake", tmp / "etc-aroh", tmp / "app"
        self.gcp = tmp / "src" / "deploy" / "gcp"
        shutil.copytree(GCP, self.gcp, ignore=shutil.ignore_patterns("*.md", "__pycache__"))
        lib = _read(self.gcp / "lib.sh")
        for old, new in {
            "SRC=/usr/local/lib/aroh/src\n": f"SRC={tmp / 'src'}\n",
            "APP_LINK=/opt/acb/app\n": f"APP_LINK={self.app}\n",
            "AROH_ETC=/etc/aroh\n": f"AROH_ETC={self.etc}\n",
            "AROH_RUN=/run/aroh\n": f"AROH_RUN={tmp / 'run'}\n",
        }.items():
            assert lib.count(old) == 1, old
            lib = lib.replace(old, new)
        (self.gcp / "lib.sh").write_text(lib, encoding="utf-8", newline="\n")
        for d in ("apps/services/customer_console", "apps/services/agent_edge",
                  "workbench/control_plane", "workbench/operator_console", ".git"):
            (self.app / d).mkdir(parents=True)
        (tmp / "src" / ".git").mkdir()
        (self.fake / "secrets").mkdir(parents=True)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        _exe(self.bin / "curl", _CURL)
        _exe(self.bin / "install", _INSTALL)
        _exe(self.bin / "id", '#!/bin/bash\n[ "$1" = -u ] && echo 0\n')
        _exe(self.bin / "stat", '#!/bin/bash\necho 0\n')
        _exe(self.bin / "sudo", '#!/bin/bash\nshift 3\nexec "$@"\n')
        _exe(self.bin / "psql", "#!/bin/bash\ncat > /dev/null\necho 0\n")
        _exe(self.bin / "sleep", '#!/bin/bash\nprintf \'sleep %s\\n\' "$*" >> "$FAKE/acts"\n')
        self.meta("instance/name", "aroh-prod-1")
        self.meta("project/project-id", "aroh-prod")
        self.meta("instance/service-accounts/default/token", json.dumps({"access_token": "t"}))
        for key, value in {"aroh-secret-prefix": "aroh-prod", "aroh-base-host": BASE, "aroh-seed": "none",
                           "aroh-sql-host": "10.44.0.10", "aroh-deployment-label": "aroh-prod"}.items():
            self.meta(f"instance/attributes/{key}", value)
        self.secret("sql-server-ca", "-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----\n")

    def meta(self, path: str, value: str) -> None:
        f = self.fake / "md" / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(value, encoding="utf-8")

    def switch(self, state: str, orgs: str = "none") -> None:
        self.meta("instance/attributes/aroh-github-app", state)
        self.meta("instance/attributes/aroh-github-app-orgs", orgs)

    def secret(self, sid: str, value: str) -> None:
        (self.fake / "secrets" / f"aroh-prod-{sid}").write_text(value, encoding="utf-8")

    def six(self, pem: str = PEM) -> None:
        for sid, value in PLAIN.items():
            self.secret(sid, value)
        self.secret(KEY_ID, pem)

    def render(self) -> subprocess.CompletedProcess[str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("AROH_")}
        env.update(PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", FAKE=str(self.fake))
        return subprocess.run(["bash", str(self.gcp / "render_env.sh")], capture_output=True, text=True,
                              encoding="utf-8", env=env, timeout=120)

    @property
    def key(self) -> Path:
        return self.etc / "github-app.pem"

    def env(self, rel: str = ".env") -> dict[str, str]:
        rows = [ln.split("=", 1) for ln in _read(self.app / rel).splitlines() if re.match(r"[A-Z][A-Z0-9_]*=", ln)]
        assert len(rows) == len({k for k, _ in rows}), "a name is in the env two times"
        return dict(rows)

    def assert_off(self, r: subprocess.CompletedProcess[str]) -> None:
        assert r.returncode == 0, r.stderr
        env = self.env()
        assert env["GITHUB_APP_ENABLED"] == "false"
        for name in (*SETTING.values(), "GITHUB_APP_PRIVATE_KEY_PATH"):
            assert env[name] == "", name
        assert not (self.etc / "github-app.pem.tmp").exists()
        _assert_no_leak(r.stdout + r.stderr + _read(self.app / ".env"))


@pytest.fixture
def vm(tmp_path: Path) -> Vm:
    return Vm(tmp_path)


@needs_bash4
def test_a_render_with_no_github_secret_is_off_and_goes_on(vm: Vm) -> None:
    """The normal state today, with no new metadata key either."""
    r = vm.render()
    vm.assert_off(r)
    assert not vm.key.exists()
    assert vm.env()["GITHUB_APP_ORGS"] == ""
    said = [ln.strip() for ln in r.stdout.splitlines() if "GitHub App" in ln]
    assert said == ["the GitHub App is off: no github-app-* secret exists"]
    assert "Env files done" in r.stdout


@needs_bash4
def test_the_key_on_with_no_secret_stays_off(vm: Vm) -> None:
    vm.switch("on", "all")
    r = vm.render()
    vm.assert_off(r)
    assert not vm.key.exists()
    assert "aroh-github-app is on, but the GitHub App stays off" in r.stdout


@needs_bash4
@pytest.mark.parametrize("state", ["off", "on"])
def test_six_good_secrets_render_each_setting_and_the_key_file(vm: Vm, state: str) -> None:
    from cryptography.hazmat.primitives import serialization

    vm.six()
    vm.switch(state, ORG_A)
    r = vm.render()
    assert r.returncode == 0, r.stderr
    env = vm.env()
    assert env["GITHUB_APP_ENABLED"] == ("true" if state == "on" else "false")
    for sid, name in SETTING.items():
        assert env[name] == PLAIN[sid], name
    assert env["GITHUB_APP_ORGS"] == ORG_A
    assert env["GITHUB_APP_PRIVATE_KEY_PATH"] == str(vm.key)
    assert _read(vm.key) == PEM
    serialization.load_pem_private_key(vm.key.read_bytes(), password=None)  # as the gateway reads it
    assert stat.S_IMODE(vm.key.stat().st_mode) == 0o640
    # Root owns it, and the mode is there before the bytes: the file starts empty.
    assert f"install -m 0640 -o root -g acb /dev/null {vm.key}.tmp" in _read(vm.fake / "acts").splitlines()
    assert not (vm.etc / "github-app.pem.tmp").exists()
    _assert_no_leak(r.stdout + r.stderr)
    # The key is in the key file only.
    for path in vm.app.rglob("*"):
        if path.is_file():
            assert PEM.splitlines()[1] not in _read(path), path


@needs_bash4
def test_the_task_link_host_is_the_host_of_this_stack(vm: Vm) -> None:
    """With no line, the gateway takes https://app.metorite.com (settings.py)."""
    assert vm.render().returncode == 0
    assert vm.env()["APP_PUBLIC_URL"] == f"https://app.{BASE}"
    assert vm.env("apps/services/agent_edge/.env")["APP_PUBLIC_URL"] == f"https://app.{BASE}"


@needs_bash4
@pytest.mark.parametrize("gone", [*PLAIN, KEY_ID])
def test_a_part_of_the_six_is_off_and_only_a_deleted_key_goes(vm: Vm, gone: str) -> None:
    """The live .env may still name the key file, so a 404 of a setting keeps it."""
    vm.six()
    vm.switch("on", "all")
    assert vm.render().returncode == 0
    assert vm.key.exists() and vm.env()["GITHUB_APP_ENABLED"] == "true"
    (vm.fake / "secrets" / f"aroh-prod-{gone}").unlink()
    r = vm.render()
    vm.assert_off(r)
    if gone == KEY_ID:
        assert not vm.key.exists()
    else:
        assert _read(vm.key) == PEM
    # Only the missing id is named.
    assert f"missing or bad: aroh-prod-{gone}(HTTP 404)" in r.stdout
    assert r.stdout.count("aroh-prod-github-app-") == 1


@needs_bash4
@pytest.mark.parametrize("bad", sorted(BAD_PEMS))
def test_a_bad_key_is_off_and_keeps_the_old_key(vm: Vm, bad: str) -> None:
    vm.six()
    vm.switch("on", "all")
    assert vm.render().returncode == 0
    vm.secret(KEY_ID, BAD_PEMS[bad])
    r = vm.render()
    vm.assert_off(r)
    assert _read(vm.key) == PEM
    assert stat.S_IMODE(vm.key.stat().st_mode) == 0o640
    assert "aroh-prod-github-app-private-key(not an RSA private key)" in r.stdout
    _assert_no_leak(r.stdout + r.stderr, BAD_PEMS[bad])


@needs_bash4
@pytest.mark.parametrize("sid", ["github-app-slug", KEY_ID])
@pytest.mark.parametrize("code", ["403", "503"])
def test_a_secret_that_nobody_could_read_keeps_the_old_key(vm: Vm, sid: str, code: str) -> None:
    vm.six()
    vm.switch("on", "all")
    assert vm.render().returncode == 0
    (vm.fake / "secrets" / f"aroh-prod-{sid}.code").write_text(f"{code}\n" * 3, encoding="utf-8")
    r = vm.render()
    vm.assert_off(r)
    assert f"aroh-prod-{sid}(HTTP {code})" in r.stdout
    assert _read(vm.key) == PEM


@needs_bash4
def test_a_value_with_a_bad_character_never_stops_the_deploy(vm: Vm) -> None:
    vm.six()
    vm.switch("on", "all")
    vm.secret("github-app-client-secret", PLAIN["github-app-client-secret"] + " $(id)")
    r = vm.render()
    vm.assert_off(r)
    assert "aroh-prod-github-app-client-secret(bad value)" in r.stdout


@needs_bash4
def test_a_key_file_that_cannot_be_written_never_stops_the_deploy(vm: Vm) -> None:
    vm.six()
    vm.switch("on", "all")
    refuse = '#!/bin/bash\ncase "$*" in *github-app.pem*) exit 1 ;; esac\n'
    _exe(vm.bin / "install", _INSTALL.replace("#!/bin/bash\n", refuse))
    r = vm.render()
    vm.assert_off(r)
    assert not vm.key.exists()
    assert "could not write" in r.stdout


@needs_bash4
def test_a_blip_of_secret_manager_is_tried_again(vm: Vm) -> None:
    vm.six()
    vm.switch("on", "all")
    code = vm.fake / "secrets" / "aroh-prod-github-app-slug.code"
    code.write_text("503\n000\n", encoding="utf-8")
    r = vm.render()
    assert r.returncode == 0, r.stderr
    assert vm.env()["GITHUB_APP_ENABLED"] == "true"
    # Three failures: off in this render, and the key that the live release may
    # still read stays. The deploy goes on.
    code.write_text("503\n503\n503\n", encoding="utf-8")
    r = vm.render()
    vm.assert_off(r)
    assert "aroh-prod-github-app-slug(HTTP 503)" in r.stdout
    assert _read(vm.key) == PEM


@needs_bash4
@pytest.mark.parametrize(
    ("orgs", "want"),
    [("all", "*"), ("none", ""), ("", ""), (ORG_A, ORG_A), (f"{ORG_A};{ORG_B}", f"{ORG_A},{ORG_B}")],
)
def test_the_org_list_of_the_metadata_reaches_the_env(vm: Vm, orgs: str, want: str) -> None:
    vm.six()
    vm.switch("on", orgs)
    r = vm.render()
    assert r.returncode == 0, r.stderr
    assert vm.env()["GITHUB_APP_ORGS"] == want
    assert vm.env()["GITHUB_APP_ENABLED"] == "true"
    assert ("names no org: every org stays off" in r.stdout) is (want == "")


@needs_bash4
@pytest.mark.parametrize("orgs", ["*", "not-an-org", f"{ORG_A};*", "ALL", f"all;{ORG_A}"])
def test_the_render_refuses_a_star_and_a_typo(vm: Vm, orgs: str) -> None:
    vm.six()
    vm.switch("on", orgs)
    r = vm.render()
    assert r.returncode != 0
    assert "aroh-github-app-orgs holds" in r.stderr
    assert not (vm.app / ".env").exists()


@needs_bash4
def test_the_render_refuses_another_switch_word(vm: Vm) -> None:
    vm.switch("yes")
    r = vm.render()
    assert r.returncode != 0 and "aroh-github-app must be on or off" in r.stderr


@needs_bash4
def test_infra_flags_shows_the_two_names_and_no_value(vm: Vm) -> None:
    vm.six()
    vm.switch("on", f"{ORG_A};{ORG_B}")
    assert vm.render().returncode == 0

    def flags() -> str:
        r = subprocess.run([sys.executable, "-I", str(GCP / "ops_flags.py"), str(vm.app / ".env")],
                           capture_output=True, text=True, encoding="utf-8", timeout=30)
        assert r.returncode == 0, r.stderr
        return r.stdout

    out = flags()
    rows = [ln for ln in out.splitlines() if "GITHUB" in ln]
    # Exactly the two: no other setting name of the App prints.
    assert rows == ["GITHUB_APP_ENABLED on", "GITHUB_APP_ORGS n=2"]
    _assert_no_leak(out)
    assert ORG_A not in out and str(vm.key) not in out
    vm.switch("off", "none")
    assert vm.render().returncode == 0
    assert [ln for ln in flags().splitlines() if "GITHUB" in ln] == ["GITHUB_APP_ENABLED off", "GITHUB_APP_ORGS off"]


def test_the_sandbox_of_the_gateway_leaves_the_key_file_readable() -> None:
    """The unit and the candidate of a release hide /etc/acb, not /etc/aroh."""
    texts = [_read(p) for p in (ROOT / "deploy/hostinger/acb-gateway.service.d").glob("*.conf")]
    texts += [_read(ROOT / "deploy/hostinger/acb-gateway.service"), _read(GCP / "release.sh")]
    hidden = [ln for t in texts for ln in t.splitlines() if re.search(r"(InaccessiblePaths|TemporaryFileSystem)=", ln)]
    assert len(hidden) >= 2
    assert not [ln for ln in hidden if re.search(r"(^|[\s=-])(/etc/aroh|/etc)([\s\"]|$)", ln)]


def test_no_overlay_writes_the_org_list() -> None:
    """An overlay line wins over the template, so it would open each org."""
    from scripts import aroh_parity_snapshot as snapshot

    assert snapshot.classify("GITHUB_APP_ORGS", "*")[0] == "skip"
    for overlay in (GCP / "parity").glob("*.env"):
        code = [ln for ln in _read(overlay).splitlines() if not ln.startswith("#")]
        assert not [ln for ln in code if ln.startswith(("GITHUB_APP_", "APP_PUBLIC_URL="))], overlay.name


# ── infra.sh, with a fake gcloud ─────────────────────────────────────────────

# Secrets are folders with one file for each version. Each call logs its
# arguments and its environment, so a value in either one is found.
_GCLOUD = r"""#!/bin/bash
printf '%s\n' "$*" >> "$FAKE/argv"
env >> "$FAKE/env"
s="$FAKE/store"
case "$1 $2 $3" in
  "config get-value account") echo person ;;
  "sql instances list") echo x ;;
  "secrets list "*) [ -z "${LIST_FAILS:-}" ] || exit 1; ls "$s" ;;
  "secrets create "*) mkdir "$s/$3" ;;
  "secrets versions list") ls "$s/$4" | tail -1 ;;
  "secrets versions access")
    [ -z "${ACCESS_FAILS:-}" ] || exit 1
    for a in "$@"; do case "$a" in --secret=*) n="${a#--secret=}" ;; esac; done
    cat "$s/$n/$(ls "$s/$n" | tail -1)" ;;
  "secrets versions add")
    case " $* " in *" --data-file=- "*) ;; *) exit 9 ;; esac
    [ "$4" != "${ADD_FAILS:-}" ] || exit 1
    cat > "$s/$4/$(( $(ls "$s/$4" | wc -l) + 1 ))"
    printf '%s\n' "$4" >> "$FAKE/adds" ;;
  *) echo "unexpected: $*" >&2; exit 1 ;;
esac
"""


class Mac:
    """The machine of the person who registered the App."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.fake = tmp, tmp / "fake"
        (self.fake / "store").mkdir(parents=True)
        self.drop = tmp / "home" / ".metorite" / "secrets"
        self.drop.mkdir(parents=True)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        _exe(self.bin / "gcloud", _GCLOUD)
        _exe(self.bin / "mktemp", '#!/bin/bash\necho "$*" >> "$FAKE/mktemp"\nexec /usr/bin/mktemp "$@"\n')
        self.files()

    def files(self, pem: str = PEM, **over: str) -> None:
        """The two files as scripts/github_app_manifest.py writes them."""
        script = _script()
        text = script.env_lines(script.ENVIRONMENTS["aroh"], {
            "id": PLAIN["github-app-id"], "slug": PLAIN["github-app-slug"],
            "client_id": PLAIN["github-app-client-id"], "client_secret": PLAIN["github-app-client-secret"],
            "webhook_secret": PLAIN["github-app-webhook-secret"],
        })
        for key, value in over.items():
            text = re.sub(rf"^{key}=.*$", f"{key}={value}", text, flags=re.M)
        (self.drop / "github-app-aroh.env").write_text(text, encoding="utf-8")
        (self.drop / "github-app-aroh.pem").write_text(pem, encoding="utf-8")

    def run(self, *words: str, conf: str = "gcp.prod.conf", trace: bool = False,
            **env: str) -> subprocess.CompletedProcess[str]:
        full = {k: v for k, v in os.environ.items() if not k.startswith("AROH_")}
        full.update(HOME=str(self.tmp / "home"), FAKE=str(self.fake), AROH_CONF=conf,
                    PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", **env)
        r = subprocess.run(["bash", *(["-x"] if trace else []), str(GCP / "infra.sh"), "github-app", *words],
                           capture_output=True, text=True, encoding="utf-8", env=full, timeout=60)
        _assert_no_leak(r.stdout + r.stderr + self.log("argv") + self.log("env"))
        return r

    def log(self, name: str) -> str:
        f = self.fake / name
        return _read(f) if f.exists() else ""

    def store(self) -> dict[str, list[str]]:
        return {d.name: [_read(v) for v in sorted(d.iterdir())] for d in sorted((self.fake / "store").iterdir())}

    def wrote(self) -> bool:
        return bool(self.log("adds")) or "secrets create" in self.log("argv")


@pytest.fixture
def mac(tmp_path: Path) -> Mac:
    return Mac(tmp_path)


WANT = {f"aroh-prod-{k}": [v] for k, v in {**PLAIN, KEY_ID: PEM}.items()}


@needs_bash4
@pytest.mark.parametrize("trace", [False, True])
def test_github_app_puts_the_six_values_on_stdin_only(mac: Mac, trace: bool) -> None:
    r = mac.run(trace=trace)
    assert r.returncode == 0, r.stderr
    assert mac.store() == WANT  # exact bytes, with no added newline
    argv = mac.log("argv")
    assert argv.count("--project=aroh-prod") == len(argv.splitlines()) - 1  # all but `config get-value`
    assert argv.count("--replication-policy=user-managed --locations=asia-south1 --labels=app=aroh,env=prod") == 6
    assert "iam" not in argv
    # A second run keeps each value and writes nothing.
    before = mac.log("adds")
    r = mac.run()
    assert r.returncode == 0 and r.stdout.count("has this value, kept") == 6
    assert mac.log("adds") == before


@needs_bash4
@pytest.mark.parametrize("url", ["https://app.metorite.com", "https://dev.metorite.com", "https://app.aroh.si.evil.example", ""])
def test_github_app_refuses_an_app_of_another_host(mac: Mac, url: str) -> None:
    mac.files(APP_PUBLIC_URL=url)
    r = mac.run("replace")
    assert r.returncode != 0
    assert "is not https://app.aroh.si" in r.stderr and "Nothing was written" in r.stderr
    assert mac.log("argv") == ""  # it stops before the first call


@needs_bash4
def test_github_app_refuses_the_test_stack(mac: Mac) -> None:
    r = mac.run(conf="gcp.conf")
    assert r.returncode != 0
    assert "Use AROH_CONF=gcp.prod.conf" in r.stderr
    assert mac.log("argv") == ""


@needs_bash4
def test_another_value_stops_the_command_before_any_write(mac: Mac) -> None:
    """One other value and five missing ones: the five are not written either."""
    old = mac.fake / "store" / "aroh-prod-github-app-webhook-secret"
    old.mkdir()
    (old / "1").write_text("a1" * 20, encoding="utf-8")
    r = mac.run()
    assert r.returncode != 0
    assert "hold another value: aroh-prod-github-app-webhook-secret." in r.stderr
    assert "github-app replace" in r.stderr
    assert "a1" * 20 not in r.stdout + r.stderr
    assert not mac.wrote()
    r = mac.run("replace")
    assert r.returncode == 0, r.stderr
    assert mac.store() == {**WANT, old.name: ["a1" * 20, PLAIN["github-app-webhook-secret"]]}


@needs_bash4
def test_a_rotated_key_needs_the_word_replace(mac: Mac) -> None:
    assert mac.run().returncode == 0
    mac.files(pem=OTHER_PEM)
    before = mac.log("adds")
    r = mac.run()
    assert r.returncode != 0 and "aroh-prod-github-app-private-key" in r.stderr
    assert mac.log("adds") == before
    _assert_no_leak(r.stdout + r.stderr, OTHER_PEM)
    r = mac.run("replace")
    assert r.returncode == 0, r.stderr
    # Only the key gets a new version.
    assert mac.log("adds")[len(before):].split() == ["aroh-prod-github-app-private-key"]
    assert mac.store()["aroh-prod-github-app-private-key"] == [PEM, OTHER_PEM]


@needs_bash4
@pytest.mark.parametrize("fails", ["LIST_FAILS", "ACCESS_FAILS"])
def test_an_unclear_answer_writes_nothing(mac: Mac, fails: str) -> None:
    """A read that fails must not read as "missing" or as "the same"."""
    d = mac.fake / "store" / "aroh-prod-github-app-id"
    d.mkdir()
    (d / "1").write_text("9", encoding="utf-8")
    r = mac.run("replace", **{fails: "1"})
    assert r.returncode != 0 and "Nothing was written" in r.stderr
    assert not mac.wrote()


@needs_bash4
def test_a_write_that_fails_half_way_goes_on_the_next_time(mac: Mac) -> None:
    r = mac.run(ADD_FAILS="aroh-prod-github-app-client-id")
    assert r.returncode != 0
    assert "could not write aroh-prod-github-app-client-id. Run the same command again" in r.stderr
    r = mac.run()
    assert r.returncode == 0, r.stderr
    assert mac.store() == WANT


@needs_bash4
@pytest.mark.parametrize("key", list(SETTING.values()))
@pytest.mark.parametrize("value", ["", "two words", "$(id)"])
def test_github_app_refuses_an_empty_or_bad_setting(mac: Mac, key: str, value: str) -> None:
    mac.files(**{key: value})
    r = mac.run()
    assert r.returncode != 0
    assert f"{key} in " in r.stderr and "Nothing was written" in r.stderr
    assert mac.log("argv") == ""


@needs_bash4
@pytest.mark.parametrize("bad", sorted(BAD_PEMS))
def test_github_app_refuses_a_bad_key(mac: Mac, bad: str) -> None:
    mac.files(pem=BAD_PEMS[bad])
    r = mac.run()
    assert r.returncode != 0 and "is not an RSA private key" in r.stderr
    assert mac.log("argv") == ""
    _assert_no_leak(r.stdout + r.stderr, BAD_PEMS[bad])


@needs_bash4
@pytest.mark.parametrize("name", ["github-app-aroh.env", "github-app-aroh.pem"])
def test_github_app_needs_both_files(mac: Mac, name: str) -> None:
    (mac.drop / name).unlink()
    r = mac.run()
    assert r.returncode != 0 and f"{name} is missing" in r.stderr
    assert mac.log("argv") == ""


def test_the_env_file_is_data_and_no_role_is_given() -> None:
    infra = _read(GCP / "infra.sh")
    body = infra[infra.index("\ngithub_app() {"):infra.index("# ── dbuser:")]
    code = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))
    assert re.findall(r'^\s*\. (\S+)', code, re.M) == ['"$here/envfile.sh"']
    assert "add-iam-policy-binding" not in code
    # bash 3.2 writes a temp file for a here-string: only the list of names.
    assert re.findall(r"<<<? *(\S+)", code) == ['"$names";']


@needs_bash4
def test_no_value_goes_to_a_temp_file(mac: Mac) -> None:
    """A temp file outlives a command that stops, and nobody deletes it."""
    temp = mac.tmp / "tmpdir"
    temp.mkdir()
    for words in ((), ("replace",)):
        r = mac.run(*words, TMPDIR=str(temp))
        assert r.returncode == 0, r.stderr
    assert mac.log("mktemp") == "" and not list(temp.iterdir())
    # A file that the command writes and removes again leaves no trace, so the
    # text is checked too: each redirect goes to /dev/null or to a stream.
    infra, envfile = _read(GCP / "infra.sh"), _read(GCP / "envfile.sh")
    check = envfile[envfile.index("\nrsa_private_key_ok() {"):]
    for body in (infra[infra.index("\ngithub_app() {"):infra.index("# ── dbuser:")], check[:check.index("\n}\n")]):
        code = "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))
        code = re.sub(r"<[a-z]+>", "", code)  # a placeholder in a message
        targets = re.findall(r">[>|]?\s*([^\s;)]+)", code)
        assert set(targets) <= {"/dev/null", "&1", "&2"}, targets
        assert "/dev/null" in targets  # the reader finds the redirects
        assert not re.search(r"\b(mktemp|tee|dd|cp|install|mv)\b", code)


def _plan(tmp: Path, conf: str, *lines: str) -> subprocess.CompletedProcess[str]:
    """``infra.sh plan`` on a copy of deploy/gcp whose CONF ends with LINES."""
    gcp = tmp / "infra"
    shutil.copytree(GCP, gcp, ignore=shutil.ignore_patterns("*.md", "__pycache__"))
    with (gcp / conf).open("a", encoding="utf-8", newline="\n") as f:
        f.write("\n" + "\n".join(lines) + "\n")
    bindir = tmp / "plan-bin"
    bindir.mkdir()
    _exe(bindir / "gcloud", "#!/bin/bash\nexit 1\n")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf}
    return subprocess.run(["bash", str(gcp / "infra.sh"), "plan"], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)


@needs_bash4
@pytest.mark.parametrize("conf", ["gcp.conf", "gcp.prod.conf"])
def test_both_stacks_ship_off_and_always_write_the_two_keys(tmp_path: Path, conf: str) -> None:
    r = _plan(tmp_path, conf)
    assert r.returncode == 0, r.stderr
    assert re.search(r"aroh-github-app=off[,\\]", r.stdout)
    assert re.search(r"aroh-github-app-orgs=none[,\\]", r.stdout)


@needs_bash4
@pytest.mark.parametrize("orgs", ["all", ORG_A, f"{ORG_A};{ORG_B}"])
def test_infra_writes_the_org_list(tmp_path: Path, orgs: str) -> None:
    r = _plan(tmp_path, "gcp.prod.conf", "AROH_GITHUB_APP=on", f"AROH_GITHUB_APP_ORGS='{orgs}'")
    assert r.returncode == 0, r.stderr
    out = r.stdout.replace("\\", "")
    assert "aroh-github-app=on," in out and f"aroh-github-app-orgs={orgs}," in out


@needs_bash4
@pytest.mark.parametrize("orgs", ["*", "not-an-org", f"{ORG_A};*", f"all;{ORG_A}", f"{ORG_A},{ORG_B}"])
def test_infra_refuses_a_star_a_typo_and_a_comma(tmp_path: Path, orgs: str) -> None:
    r = _plan(tmp_path, "gcp.prod.conf", f"AROH_GITHUB_APP_ORGS='{orgs}'")
    assert r.returncode != 0
    assert "AROH_GITHUB_APP_ORGS holds" in r.stderr or "holds a comma" in r.stderr


@needs_bash4
def test_infra_refuses_another_switch_word(tmp_path: Path) -> None:
    r = _plan(tmp_path, "gcp.prod.conf", "AROH_GITHUB_APP=yes")
    assert r.returncode != 0 and "AROH_GITHUB_APP must be on or off" in r.stderr


# ── The proxy ────────────────────────────────────────────────────────────────


def _site(host: str) -> str:
    text = _read(GCP / "caddy" / "Caddyfile.template")
    start = text.index(f"\n{host}.{{{{BASE}}}} {{\n")
    body = text[start:text.index("\n}\n", start)]
    return "\n".join(ln for ln in body.splitlines() if not ln.lstrip().startswith("#"))


def _upstream(host: str, path: str) -> str:
    """The first upstream of *path*, or the answer of a matcher that takes it.
    An unknown matcher or route fails: the test then says nothing."""
    site = _site(host)
    matchers = dict(re.findall(r"^\s*@(\w+) path (\S+)$", site, re.M))
    assert len(matchers) == len(re.findall(r"^\s*@\w+ ", site, re.M)), "a matcher that this test cannot read"
    assert not re.search(r"^\s*(handle|handle_path|route|redir|rewrite|uri) ", site.split("handle_errors")[0], re.M)
    for name, status in re.findall(r"^\s*respond @(\w+) (\d+)$", site, re.M):
        if re.fullmatch(re.escape(matchers[name]).replace(r"\*", ".*"), path):
            return status
    (first,) = re.findall(r"^\s*reverse_proxy (127\.0\.0\.1:\d+)", site, re.M)
    return first


def test_the_webhook_and_the_callback_reach_their_ports() -> None:
    manifest = _script().build_manifest(_script().ENVIRONMENTS["aroh"], REDIRECT)
    for url, port in ((manifest["hook_attributes"]["url"], 8080), (manifest["callback_urls"][0], 3001)):
        host, path = re.fullmatch(rf"https://(\w+)\.{re.escape(BASE)}(/.*)", url).groups()
        assert _upstream(host, path) == f"127.0.0.1:{port}", url
    assert _upstream("api", "/internal/x") == "404"  # the matcher reader works
    # The two ends exist.
    assert 'ROUTE = "/webhooks/github"' in _read(ROOT / "apps/services/gateway/gateway/routes/github/webhook.py")
    assert (ROOT / "workbench/control_plane/src/app/api/integrations/github/callback/route.ts").is_file()


def test_the_proxy_keeps_the_signature_header() -> None:
    """The gateway checks X-Hub-Signature-256 over the raw body."""
    gone = re.findall(r"^\s*header_up -(\S+)", _site("api"), re.M)
    assert "X-User-Email" in gone  # the reader finds the lines
    for header in ("X-Hub-Signature-256", "X-GitHub-Event", "X-GitHub-Delivery"):
        assert not [g for g in gone if re.fullmatch(re.escape(g).replace(r"\*", ".*"), header, re.I)], header
    assert not re.search(r"^\s*(request_header|request_body)\b", _site("api"), re.M)
