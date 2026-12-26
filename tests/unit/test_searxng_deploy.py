"""WEB-5 (web_research.md section 5.1, task 1263): the SearXNG container.

The fence of the deploy files. It reads the files as text and YAML, and it
starts no container.

1. The service has its own profile ``searxng``, never ``core``.
2. Its one published port is the loopback literal ``127.0.0.1:8888:8080``.
3. The image is the official one, pinned to a dated tag and a digest. No
   ``:latest`` and no placeholder.
4. The settings turn the JSON format on and the limiter off, and keep the six
   engines of WEB-Q4 only. Google is off.
5. No file holds a secret value. ``SEARXNG_SECRET`` is only in the
   ``${SEARXNG_SECRET:-}`` form.
6. The root copy holds the settings, and root.env and the secrets drop name
   ``SEARXNG_SECRET``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[2]
COMPOSE = REPO / "infra/docker-compose.yml"
SETTINGS = REPO / "apps/services/searxng/settings.yml"
ROOT_LIB = REPO / "deploy/hostinger/root_lib_files.txt"
ROOT_ENV_NAMES = REPO / "deploy/hostinger/root_env_names.txt"
MANIFEST = REPO / "deploy/secrets/manifest.json"

SIX_ENGINES = ["duckduckgo", "brave", "bing", "wikipedia", "arxiv", "mojeek"]
IMAGE_PIN = re.compile(
    r"searxng/searxng:(\d{4}\.\d{1,2}\.\d{1,2}-[0-9a-f]{7,})@sha256:[0-9a-f]{64}"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _service() -> dict[str, Any]:
    return yaml.safe_load(_read(COMPOSE))["services"]["searxng"]


def _settings() -> dict[str, Any]:
    return yaml.safe_load(_read(SETTINGS))


def test_the_service_has_its_own_profile_and_not_core() -> None:
    svc = _service()
    assert svc["profiles"] == ["searxng"]
    for name, other in yaml.safe_load(_read(COMPOSE))["services"].items():
        if "core" in (other or {}).get("profiles", []):
            assert name != "searxng"


def test_the_one_port_is_the_loopback_literal() -> None:
    assert _service()["ports"] == ["127.0.0.1:8888:8080"]


def test_the_image_is_the_official_one_with_a_dated_tag_and_a_digest() -> None:
    image = _service()["image"]
    assert IMAGE_PIN.fullmatch(image), image
    assert ":latest" not in image
    assert not re.search(r"(?i)placeholder|todo|fixme|x{4,}|<", image), image
    assert "build" not in _service(), "the image is unmodified, so no build"


def test_the_block_drops_caps_and_new_privileges() -> None:
    svc = _service()
    assert svc["cap_drop"] == ["ALL"]
    assert set(svc.get("cap_add", [])) <= {"CHOWN", "SETGID", "SETUID"}
    assert svc["security_opt"] == ["no-new-privileges:true"]
    assert "privileged" not in svc and "network_mode" not in svc
    assert "extra_hosts" not in svc
    assert svc["volumes"] == [
        "./../apps/services/searxng/settings.yml:/etc/searxng/settings.yml:ro"
    ]


def test_the_network_holds_no_other_service() -> None:
    compose = yaml.safe_load(_read(COMPOSE))
    assert compose["services"]["searxng"]["networks"] == ["searxng_net"]
    for name, svc in compose["services"].items():
        if name != "searxng":
            assert "searxng_net" not in (svc or {}).get("networks", []), name


def test_the_secret_is_only_in_the_empty_default_form() -> None:
    assert _service()["environment"] == {"SEARXNG_SECRET": "${SEARXNG_SECRET:-}"}
    text = _read(COMPOSE)
    forms = re.findall(r"\$\{SEARXNG_SECRET[^}]*\}", text)
    assert forms and set(forms) == {"${SEARXNG_SECRET:-}"}, forms


def test_the_settings_turn_json_on_and_the_limiter_off() -> None:
    s = _settings()
    assert "json" in s["search"]["formats"]
    assert s["server"]["limiter"] is False
    assert s["server"]["public_instance"] is False
    assert s["server"]["image_proxy"] is False
    assert s["general"]["enable_metrics"] is False


def test_the_settings_keep_the_six_engines_and_no_google() -> None:
    s = _settings()
    assert s["use_default_settings"]["engines"]["keep_only"] == SIX_ENGINES
    assert "engines" not in s, "a second engine list could turn one on again"
    assert "google" not in _read(SETTINGS).lower()


def test_no_file_holds_a_secret_value() -> None:
    s = _settings()
    assert "secret_key" not in s.get("server", {})
    assert not re.search(r"(?m)^\s*secret_key\s*:", _read(SETTINGS))
    for path in (COMPOSE, SETTINGS):
        assert not re.search(r"SEARXNG_SECRET\s*[:=]\s*[\"']?[A-Za-z0-9]{8,}", _read(path)), path


def test_the_root_copy_holds_the_settings() -> None:
    lines = [ln.split() for ln in _read(ROOT_LIB).splitlines() if ln and not ln.startswith("#")]
    assert ["apps/services/searxng", "apps/services/searxng"] in lines


def test_root_env_and_the_secrets_drop_name_the_secret() -> None:
    names = [ln.strip() for ln in _read(ROOT_ENV_NAMES).splitlines()]
    assert "SEARXNG_SECRET" in names
    app = next(e for e in json.loads(_read(MANIFEST))["entries"] if e["name"] == "app-env")
    assert "SEARXNG_SECRET" in app["allowed_keys"]
    # The manifest holds the NAME only: a list item, or a validator key.
    for m in re.finditer(r'"SEARXNG_SECRET"\s*(\S)', _read(MANIFEST)):
        assert m.group(1) in {",", "]", ":"}, m.group(0)
    assert not re.search(r'"SEARXNG_SECRET"\s*:\s*"', _read(MANIFEST))


def test_the_fence_can_fail() -> None:
    """The mutations of the PR, run here on text so each stays red."""
    assert not IMAGE_PIN.fullmatch("searxng/searxng:latest")
    assert not IMAGE_PIN.fullmatch("searxng/searxng:2026.12.1-21ec6283b")
    good = _service()["ports"][0]
    assert good.startswith("127.0.0.1:")
    assert good not in {"0.0.0.0:8888:8080", "8888:8080"}
