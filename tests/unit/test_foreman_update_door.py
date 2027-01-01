"""APP-4b (task 7340): the update files of the Foreman on the agent edge.

Spec: ``project-docs/specs/metorite_forge.md`` §22.5, U7 to U11.

The real edge app answers. The hint in the answer of a sync uses the ``door``
of ``test_foreman_door.py``.

**The mutations (R7).** ``U`` is ``agent_edge/foreman_update.py``.

* M1. ``acb_auth.foreman_update.dist_dir`` ignores the flag.
  ``test_the_flag_off_is_404_and_gives_no_hint``.
* M2. ``U`` ``latest`` lets an error out, or a bad version.
  ``test_a_bad_update_file_never_costs_the_orders``.
* M3. ``foreman_door`` passes a ``latest`` of the gateway.
  ``test_a_latest_of_the_gateway_never_goes_down``.
* M4. ``connector_download.fixed_file`` follows a link or drops the cap.
  ``test_a_link_a_folder_and_a_file_over_its_cap_are_404``.
* M5. ``scripts/foreman_release.mjs`` gives a file another name, or other bytes.
  ``test_the_door_serves_a_release_of_the_tool_that_a_machine_takes``.

Run::

    uv run pytest tests/unit/test_foreman_update_door.py -v
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
from acb_common import env_guard, get_settings
from acb_common.settings import Settings
from agent_edge import foreman_update as fu
from agent_edge.app import create_app

from tests.unit.test_foreman_door import GOOD, call, door  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "apps/connectors/foreman/src/selfupdate/check.mjs"
MANIFEST = json.dumps({"product": "foreman", "version": "0.12.3"}).encode()
#: path -> (file name, bytes, content type)
FILES = {
    "/foreman/update": ("update.json", MANIFEST, "application/json"),
    "/foreman/update.sig": ("update.json.sig", bytes(range(64)), "application/octet-stream"),
    "/foreman/update/engine": ("engine.json", b'{"files":{}}', "application/json"),
    "/foreman/update/app-win32-x64": ("app-win32-x64.exe", b"MZ" + bytes(5000),
                                      "application/octet-stream"),
}
PATHS = list(FILES)


@pytest.fixture
def dist(tmp_path: Path, monkeypatch) -> Path:
    for name, body, _ in FILES.values():
        (tmp_path / name).write_bytes(body)
    for name, value in (("foreman_dist_dir", str(tmp_path)), ("foreman_update_on", True),
                        ("agent_access_enabled", True)):
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    return tmp_path


async def _get(path: str, method: str = "GET") -> httpx.Response:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()),
                                 base_url="http://edge.test") as client:
        return await client.request(method, path)


def test_off_by_default_and_owner_names() -> None:
    assert Settings.model_fields["foreman_update_on"].default is False
    assert Settings.model_fields["foreman_dist_dir"].default == ""
    assert {"FOREMAN_UPDATE_ON", "FOREMAN_DIST_DIR"} <= set(env_guard.PLATFORM_ENV_NAMES)


def test_the_example_env_file_loads(monkeypatch) -> None:
    """A person copies it to ``.env``. An empty flag stops each service at its
    start, because an empty text is no legal value of a flag."""
    for name in ("FOREMAN_UPDATE_ON", "FOREMAN_DIST_DIR"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=REPO / ".env.example")
    assert settings.foreman_update_on is False and settings.foreman_dist_dir == ""


@pytest.mark.parametrize("path", PATHS)
async def test_each_file_leaves_byte_for_byte_with_no_sign_in(dist, path) -> None:
    _, body, kind = FILES[path]
    r = await _get(path)
    assert r.status_code == 200 and r.content == body
    assert r.headers["content-type"].startswith(kind)
    assert r.headers["cache-control"] == "no-cache" and "set-cookie" not in r.headers


async def test_the_flag_off_is_404_and_gives_no_hint(dist, monkeypatch) -> None:
    assert fu.latest() == {"latest": "0.12.3"}
    monkeypatch.setattr(get_settings(), "foreman_update_on", False, raising=False)
    assert [(await _get(p)).status_code for p in PATHS] == [404] * 4
    assert fu.latest() == {}


@pytest.mark.parametrize("folder", ["", "  ", "/no/such/folder"])
async def test_no_folder_is_404_and_gives_no_hint(dist, monkeypatch, folder) -> None:
    monkeypatch.setattr(get_settings(), "foreman_dist_dir", folder, raising=False)
    assert [(await _get(p)).status_code for p in PATHS] == [404] * 4
    assert fu.latest() == {}


async def test_the_edge_gate_answers_first(dist, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_access_enabled", False, raising=False)
    assert [(await _get(p)).status_code for p in PATHS] == [404] * 4


@pytest.mark.parametrize("path", PATHS)
async def test_a_link_a_folder_and_a_file_over_its_cap_are_404(
        dist, monkeypatch, tmp_path_factory, path) -> None:
    target = dist / FILES[path][0]
    monkeypatch.setattr(fu, "MAX_FILE_BYTES", 6000)
    target.write_bytes(b" " * (fu.MAX_MANIFEST_BYTES + 1))
    assert (await _get(path)).status_code == 404
    target.unlink()
    assert (await _get(path)).status_code == 404
    target.mkdir()
    assert (await _get(path)).status_code == 404
    target.rmdir()
    outside = tmp_path_factory.mktemp("outside") / "secret"
    outside.write_bytes(b"{}")
    try:
        target.symlink_to(outside)
    except OSError:
        pytest.skip("no symlink on this host")
    assert (await _get(path)).status_code == 404


async def test_no_part_of_a_request_picks_a_file(dist) -> None:
    (dist / "secret.txt").write_bytes(b"secret")
    for path in ("/foreman/update/secret.txt", "/foreman/update/..%2fsecret.txt",
                 "/foreman/update/engine%2f..%2fsecret.txt", "/foreman/update/update.json",
                 "/foreman/update/app-linux-x64"):
        assert (await _get(path)).status_code == 404, path
    assert (await _get("/foreman/update?file=secret.txt")).content == MANIFEST


def test_the_app_mounts_four_get_routes() -> None:
    routes = {r.path: r.methods for r in create_app().routes
              if r.path.startswith("/foreman/update")}
    assert routes == {path: {"GET"} for path in PATHS}


def test_the_caps_and_the_version_are_those_of_the_check() -> None:
    """A file that the server gives and the Foreman refuses is a dead update."""
    text = CHECK.read_text(encoding="utf-8")

    def number(name: str) -> int:
        found = re.search(rf"const {name} = ([0-9 *]+);", text)
        assert found, name
        out = 1
        for part in found.group(1).split("*"):
            out *= int(part)
        return out

    assert number("MAX_MANIFEST_BYTES") == fu.MAX_MANIFEST_BYTES
    assert number("MAX_FILE_BYTES") == fu.MAX_FILE_BYTES
    assert number("SIGNATURE_BYTES") == fu.SIGNATURE_BYTES
    assert r"const VERSION = /^(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})$/;" in text


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
async def test_the_door_serves_a_release_of_the_tool_that_a_machine_takes(dist, tmp_path_factory) -> None:
    """APP-5a (task 7455): the placed files leave through the real routes, and the
    real check of a machine takes what left. The key lives in the first process only."""
    program = REPO / "apps/connectors/foreman/test/fixtures/release-folder.mjs"

    def node(*args: str) -> str:
        done = subprocess.run(["node", str(program), *args], capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    key = node("place", str(dist))
    assert sorted(p.name for p in dist.iterdir()) == sorted(name for name, _, _ in FILES.values())
    got = tmp_path_factory.mktemp("machine")
    for path, (name, _, _) in FILES.items():
        r = await _get(path)
        assert r.status_code == 200, path
        (got / name).write_bytes(r.content)
    assert node("check", str(got), key) == "good"
    assert fu.latest() == {"latest": json.loads((got / "update.json").read_bytes())["version"]}


# ── U9: the hint in the answer of a sync ────────────────────────────────────


async def test_a_good_sync_holds_the_latest_version(door, dist) -> None:  # noqa: F811
    r = await call()
    assert (r.status_code, r.json()) == (200, {**GOOD, "latest": "0.12.3"})


@pytest.mark.parametrize("body", [
    b"", b"{", b"[]", b"null", b"\xff\xfe", b"[" * 100_000, b"{}",
    b'{"version": "0.12.3"}', b'{"product": "tally-bridge", "version": "0.12.3"}',
    b'{"product": "foreman", "version": 5}', b'{"product": "foreman", "version": "0.12"}', b'{"product": "foreman", "version": "0.12.3\\n"}',
    b'{"product": "foreman", "version": "01.2.3"}', '{"product": "foreman", "version": "\u0660.1.2"}'.encode(),
    b'{"product": "foreman", "version": "<script>"}', b'{"product": "foreman", "version": ["0.1.2"]}'],
    ids=range(16))  # a body of 100 KB is too long for a test id
async def test_a_bad_update_file_never_costs_the_orders(door, dist, body) -> None:  # noqa: F811
    (dist / "update.json").write_bytes(body)
    r = await call()
    assert (r.status_code, r.json()) == (200, GOOD)


async def test_a_latest_of_the_gateway_never_goes_down(door, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "foreman_update_on", False, raising=False)
    door.answer = httpx.Response(200, json={**GOOD, "latest": "9.9.9"})
    assert (await call()).json() == GOOD


async def test_a_refused_sync_holds_no_version(door, dist) -> None:  # noqa: F811
    assert "latest" not in (await call(None)).json()
    door.answer = httpx.Response(403, json={"detail": "box_only"})
    assert (await call()).json() == {"error": "box_only"}
