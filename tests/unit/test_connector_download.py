"""LNK-5: the download door of the program, on the agent edge.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.13 and the LNK-5 row.
Three public GET routes serve the update file, its detached signature and the
installer. They read three fixed file names in one folder, ``CONNECTOR_DIST_DIR``.
They take no path from the request. They answer 404 while ``LINK_DOWNLOAD_ON``
is off or a file is missing. The gateway tells the console the state of the flag.

Run::

    uv run pytest tests/unit/test_connector_download.py -v
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_common import get_settings

REPO = Path(__file__).resolve().parents[2]
EDGE = REPO / "apps/services/agent_edge/agent_edge"
PATHS = {
    "manifest": "/connectors/download/manifest",
    "signature": "/connectors/download/manifest.sig",
    "installer": "/connectors/download/installer",
    "installer_macos": "/connectors/download/installer-macos",
}
BODIES = {
    "manifest": b'{"size":3,"version":"0.2.0"}',
    "signature": bytes(range(64)),
    "installer": b"MZ" + b"\x00" * 5000,
    "installer_macos": b"xar!" + b"\x01" * 5000,
}


@pytest.fixture
def dist(tmp_path: Path, monkeypatch) -> Path:
    from agent_edge import connector_download as cd

    (tmp_path / cd.MANIFEST_FILE).write_bytes(BODIES["manifest"])
    (tmp_path / cd.SIGNATURE_FILE).write_bytes(BODIES["signature"])
    (tmp_path / cd.INSTALLER_FILE).write_bytes(BODIES["installer"])
    (tmp_path / cd.INSTALLER_MACOS_FILE).write_bytes(BODIES["installer_macos"])
    settings = get_settings()
    monkeypatch.setattr(settings, "connector_dist_dir", str(tmp_path), raising=False)
    monkeypatch.setattr(settings, "link_download_on", True, raising=False)
    monkeypatch.setattr(settings, "link_download_macos_on", True, raising=False)
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    return tmp_path


async def _get(path: str, method: str = "GET") -> httpx.Response:
    from agent_edge.app import create_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        return await client.request(method, path)


# ── The flag and the setting ────────────────────────────────────────────────


def test_the_flag_and_the_folder_are_off_by_default_and_platform_names() -> None:
    from acb_common import env_guard
    from acb_common.settings import Settings

    assert Settings.model_fields["link_download_on"].default is False
    assert Settings.model_fields["connector_dist_dir"].default == ""
    assert "LINK_DOWNLOAD_ON" in env_guard.PLATFORM_ENV_NAMES
    assert "CONNECTOR_DIST_DIR" in env_guard.PLATFORM_ENV_NAMES
    assert Settings.model_fields["link_download_macos_on"].default is False
    assert "LINK_DOWNLOAD_MACOS_ON" in env_guard.PLATFORM_ENV_NAMES


@pytest.mark.parametrize(("base", "mac", "want"), [
    (False, False, False), (True, False, False), (False, True, False), (True, True, True)])
def test_the_macos_flag_counts_only_with_the_base_flag(monkeypatch, base, mac, want) -> None:
    from acb_auth import connector_download as reader

    monkeypatch.setattr(get_settings(), "link_download_on", base, raising=False)
    monkeypatch.setattr(get_settings(), "link_download_macos_on", mac, raising=False)
    assert reader.download_macos_on() is want


async def test_the_macos_route_is_404_when_only_its_flag_is_off(dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "link_download_macos_on", False, raising=False)
    assert (await _get(PATHS["installer_macos"])).status_code == 404
    for kind in ("manifest", "signature", "installer"):
        assert (await _get(PATHS[kind])).status_code == 200


def test_the_one_reader_of_the_flag(monkeypatch) -> None:
    from acb_auth import connector_download as reader

    monkeypatch.setattr(get_settings(), "link_download_on", False, raising=False)
    assert reader.download_on() is False
    monkeypatch.setattr(get_settings(), "link_download_on", True, raising=False)
    assert reader.download_on() is True


# ── The routes ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", list(PATHS))
async def test_a_file_is_served_to_anyone_with_no_sign_in(kind: str, dist) -> None:
    res = await _get(PATHS[kind])
    assert res.status_code == 200
    assert res.content == BODIES[kind]
    assert "set-cookie" not in res.headers


async def test_the_manifest_bytes_leave_exactly_as_they_were_written(dist) -> None:
    res = await _get(PATHS["manifest"])
    assert res.content == BODIES["manifest"]
    assert res.headers["content-type"].startswith("application/json")
    assert "no-cache" in res.headers["cache-control"] or "no-store" in res.headers["cache-control"]


@pytest.mark.parametrize("kind", ["installer", "installer_macos"])
async def test_the_installer_is_a_download(kind: str, dist) -> None:
    res = await _get(PATHS[kind])
    assert res.headers["content-type"].startswith("application/octet-stream")
    assert "attachment" in res.headers.get("content-disposition", "")
    assert res.headers["content-length"] == str(len(BODIES[kind]))


@pytest.mark.parametrize("kind", list(PATHS))
async def test_the_flag_off_answers_404_with_the_files_there(kind: str, dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "link_download_on", False, raising=False)
    assert (await _get(PATHS[kind])).status_code == 404


@pytest.mark.parametrize("kind", list(PATHS))
async def test_no_folder_setting_answers_404(kind: str, dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "connector_dist_dir", "", raising=False)
    assert (await _get(PATHS[kind])).status_code == 404


@pytest.mark.parametrize("kind", list(PATHS))
async def test_a_missing_file_answers_404(kind: str, dist, monkeypatch, tmp_path_factory) -> None:
    monkeypatch.setattr(get_settings(), "connector_dist_dir",
                        str(tmp_path_factory.mktemp("empty")), raising=False)
    assert (await _get(PATHS[kind])).status_code == 404


async def test_a_folder_that_does_not_exist_answers_404(dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "connector_dist_dir", str(dist / "nope"), raising=False)
    assert (await _get(PATHS["manifest"])).status_code == 404


@pytest.mark.parametrize("kind", list(PATHS))
async def test_the_edge_gate_still_answers_first(kind: str, dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_access_enabled", False, raising=False)
    assert (await _get(PATHS[kind])).status_code == 404


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
@pytest.mark.parametrize("kind", list(PATHS))
async def test_only_get_is_served(method: str, kind: str, dist) -> None:
    assert (await _get(PATHS[kind], method)).status_code in (404, 405)


async def test_a_path_from_the_request_reaches_no_file(dist, tmp_path_factory) -> None:
    outside = tmp_path_factory.mktemp("outside")
    (outside / "secret.txt").write_bytes(b"secret")
    for path in (
        "/connectors/download/../../etc/passwd",
        "/connectors/download/%2e%2e%2fsecret.txt",
        "/connectors/download/..%2f..%2fetc%2fpasswd",
        "/connectors/download/update.json",
        "/connectors/download/installer%2f..%2fmanifest",
        "/connectors/download/installer.exe",
        "/connectors/download/",
        f"/connectors/download/{outside}/secret.txt",
    ):
        res = await _get(path)
        assert res.status_code in (404, 405) and b"secret" not in res.content, path


async def test_a_query_never_picks_a_file(dist) -> None:
    res = await _get(PATHS["manifest"] + "?file=../../etc/passwd&name=installer")
    assert res.content == BODIES["manifest"]


async def test_a_link_that_leaves_the_folder_is_not_served(dist, tmp_path_factory) -> None:
    from agent_edge import connector_download as cd

    outside = tmp_path_factory.mktemp("outside") / "other.bin"
    outside.write_bytes(b"other")
    target = dist / cd.MANIFEST_FILE
    target.unlink()
    try:
        target.symlink_to(outside)
    except OSError:
        pytest.skip("no symlink on this host")
    assert (await _get(PATHS["manifest"])).status_code == 404


async def test_a_manifest_over_its_cap_is_not_served(dist) -> None:
    from agent_edge import connector_download as cd

    (dist / cd.MANIFEST_FILE).write_bytes(b"x" * (cd.MAX_SMALL_BYTES + 1))
    assert (await _get(PATHS["manifest"])).status_code == 404


async def test_a_directory_in_place_of_a_file_is_not_served(dist) -> None:
    from agent_edge import connector_download as cd

    (dist / cd.INSTALLER_FILE).unlink()
    (dist / cd.INSTALLER_FILE).mkdir()
    assert (await _get(PATHS["installer"])).status_code == 404


# ── The source ──────────────────────────────────────────────────────────────


def test_the_module_has_fixed_paths_and_names_no_tenant() -> None:
    text = (EDGE / "connector_download.py").read_text(encoding="utf-8")
    assert "{" not in "".join(
        line for line in text.splitlines() if line.strip().startswith(("PATH", "MANIFEST_PATH",
                                                                         "SIGNATURE_PATH", "INSTALLER_PATH")))
    for word in ("organization", "org_id", "tenant", "get_current_user", "path_params", "query_params"):
        assert word not in text, word


async def test_the_macos_package_has_its_own_file_name(dist) -> None:
    res = await _get(PATHS["installer_macos"])
    assert "tally-bridge-setup.pkg" in res.headers["content-disposition"]


async def test_the_macos_route_needs_its_own_file(dist) -> None:
    from agent_edge import connector_download as cd

    (dist / cd.INSTALLER_MACOS_FILE).unlink()
    assert (await _get(PATHS["installer_macos"])).status_code == 404
    assert (await _get(PATHS["installer"])).status_code == 200


def test_the_app_mounts_the_four_get_routes() -> None:
    from agent_edge.app import create_app

    routes = {r.path: r.methods for r in create_app().routes if r.path.startswith("/connectors/download")}
    assert set(routes) == set(PATHS.values())
    assert all(m == {"GET"} for m in routes.values())


# ── The signal of the console ───────────────────────────────────────────────


def test_the_connections_read_says_whether_the_download_is_on(monkeypatch) -> None:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import integrations_connections as m

    async def _rows(_org: str, _user: Any) -> tuple[list[Any], list[str]]:
        return [], []

    monkeypatch.setattr(m, "build_rows", _rows)
    app = FastAPI()
    app.include_router(m.router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="member@example.test", role=UserRole.EMPLOYEE,
        access=build_access(["admin:members:read", "feature:integrations"]),
        organization_id="00000000-0000-0000-0000-000000000001",
    )
    client = TestClient(app, raise_server_exceptions=False)
    monkeypatch.setattr(get_settings(), "link_download_on", False, raising=False)
    assert client.get("/integrations/connections").json()["link_download"] is False
    monkeypatch.setattr(get_settings(), "link_download_on", True, raising=False)
    assert client.get("/integrations/connections").json()["link_download"] is True
    monkeypatch.setattr(get_settings(), "link_download_macos_on", False, raising=False)
    assert client.get("/integrations/connections").json()["link_download_macos"] is False
    monkeypatch.setattr(get_settings(), "link_download_macos_on", True, raising=False)
    assert client.get("/integrations/connections").json()["link_download_macos"] is True
