"""The edge app: the public half of the authorization server (WS-55 EA-2a).

Spec ``project-docs/specs/external_agent_access.md`` §5.1, §5.5 and §15 EA-2a.

Routes, all under the issuer ``https://mcp.metorite.com``:

* ``GET /.well-known/oauth-authorization-server`` — RFC 8414.
* ``GET /.well-known/oauth-protected-resource`` — RFC 9728. The same
  document also answers at the path-suffixed address of the resource
  (``/.well-known/oauth-protected-resource/mcp``), which RFC 9728 §3.1 names.
* ``POST /oauth/token`` and ``POST /oauth/revoke`` — :mod:`agent_edge.token_endpoint`.
* ``POST /mcp`` — the MCP endpoint (EA-3b-1), :mod:`agent_edge.mcp`.
* ``POST /mcp/readonly`` — the same endpoint with the read scopes only (SW-34b).
* ``POST /connectors/pair/start`` and ``POST /connectors/pair/poll`` — the
  pairing of a local connector (WS-LNK LNK-2), :mod:`agent_edge.connector_pairing`.
  Each answers 404 while ``LINK_CONNECTOR_ORGS`` is empty, behind the gate below.
* ``POST /connectors/link/poll``, ``/connectors/link/reply`` and
  ``/connectors/link/revoke`` — the link door of a local connector (WS-LNK
  LNK-3a), :mod:`agent_edge.connector_link`. Each takes the link credential
  as a bearer, and each answers 404 while ``LINK_CONNECTOR_ORGS`` is empty.
* ``GET /connectors/download/manifest``, ``/manifest.sig`` and ``/installer`` — the
  download door of the program (WS-LNK LNK-5), :mod:`agent_edge.connector_download`.
  Public, GET only, and each answers 404 while ``LINK_DOWNLOAD_ON`` is off.
* ``POST /files/upload`` — the file of an ``attach_task_file`` link (FORGE-W6),
  :mod:`agent_edge.file_upload`. The link is the bearer, and the route answers
  404 while ``MCP_FILE_UPLOAD_ORGS`` is empty.
* ``POST /files/studio-app`` — the zip of a Studio app of a ``studio_push`` or a
  ``studio_check`` link (STU-CAP-2 slice B1), :mod:`agent_edge.studio_app_upload`.
  The link is the bearer, and the route answers 404 while
  ``STUDIO_LARGE_PUSH_ORGS`` is empty.
* ``GET /files/studio-app`` — a Studio app as one zip, for a ``studio_pull`` link
  (STU-CAP-2 slice B2), :mod:`agent_edge.studio_app_download`. The link is the
  bearer, and the route answers 404 while ``STUDIO_LARGE_PUSH_ORGS`` is empty.
* ``GET /files/studio`` — one file of a backup of a Studio app (STU-MCP S3a-2),
  :mod:`agent_edge.studio_file_download`. The link is the bearer, and the route
  answers 404 while ``STUDIO_DATA_HANDOVER_ORGS`` is empty.
* ``POST /foreman/sync`` — the call of a Foreman (FORGE-4b),
  :mod:`agent_edge.foreman_door`. A ``box:runner`` token is the bearer. It
  answers 404 for an organization off ``AGENT_BOX_HEALTH_ORGS``.
* ``GET /foreman/map`` — the read of the Foreman screen (FORGE-W12a),
  :mod:`agent_edge.foreman_map_door`. A ``box:runner`` token is the bearer.
  It answers 404 while a flag of the map or of the machines is off.
* ``POST /foreman/log`` — the work log of the sessions of a machine (SRV-5a),
  :mod:`agent_edge.foreman_log_door`. A ``box:runner`` token is the bearer.
  It answers 404 while ``FORGE_LOG_ORGS`` leaves the organization out.
* ``GET /foreman/update``, ``/foreman/update.sig``, ``/foreman/update/engine``
  and ``/foreman/update/app-win32-x64`` — the update files of the Foreman
  (APP-4b), :mod:`agent_edge.foreman_update`. Public, GET only, and each
  answers 404 while ``FOREMAN_UPDATE_ON`` is off.

⚠️ **The flag.** While ``agent_access_enabled`` is false, EVERY request
answers 404 and does nothing else: every path, every method, ``OPTIONS`` and
``HEAD`` included. :class:`EdgeGate` is an ASGI middleware that runs BEFORE
routing (fix round 1). A route dependency ran after routing, so a wrong method
answered 405 with an ``Allow`` header, and that told a stranger the feature
exists.

⚠️ **No token in a URL.** A request that carries ``access_token`` in its query
is refused on every path (MCP authorization, "token in a query string").
:class:`EdgeGate` checks that too.

This unit is not deployed in EA-2a. EA-10 writes its unit file and its Caddy
block. Run it locally with ``uvicorn agent_edge.app:app``.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from acb_auth import agent_oauth
from acb_auth.secret_check import check_startup_secrets
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from agent_edge import (
    connector_download,
    connector_link,
    connector_pairing,
    file_upload,
    foreman_door,
    foreman_log_door,
    foreman_map_door,
    foreman_update,
    mcp,
    metadata,
    studio_app_download,
    studio_app_upload,
    studio_file_download,
    token_endpoint,
)

#: The discovery documents may be cached for a short time.
_METADATA_HEADERS = {"Cache-Control": "public, max-age=300"}


class EdgeGate:
    """An ASGI middleware that answers before routing.

    Flag off: 404 ``{"detail": "Not Found"}`` for any HTTP request, and a
    close for any websocket. Flag on: 400 ``invalid_request`` for a query that
    names ``access_token``. Every other request goes on to the app.
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        kind = scope.get("type")
        if kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        if not agent_oauth.enabled():
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await JSONResponse({"detail": "Not Found"}, status_code=404)(
                scope, receive, send)
            return
        query = scope.get("query_string", b"").decode("latin-1")
        if any(k == "access_token" for k, _ in parse_qsl(query, keep_blank_values=True)):
            refusal = token_endpoint.OAuthError(
                "invalid_request", "a token in the URL is refused")
            await token_endpoint.error_response(refusal)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def _resource_metadata_paths() -> list[str]:
    base = "/.well-known/oauth-protected-resource"
    path = urlsplit(agent_oauth.resource()).path.rstrip("/")
    return [base, f"{base}{path}"] if path else [base]


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Check the secrets of the edge at start (task 574, WS-2d, BO-8).

    Shadow (the default) logs each empty or public secret by name. Enforce
    refuses the start. Fence: tests/unit/test_secret_startup_check.py.
    """
    check_startup_secrets("agent_edge")
    yield


def create_app() -> FastAPI:
    """Build the edge app. The routes read Settings on each request."""
    app = FastAPI(
        title="Metorite agent edge",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.add_middleware(EdgeGate)

    @app.exception_handler(token_endpoint.OAuthError)
    async def _oauth_error(_request: Request, exc: token_endpoint.OAuthError) -> JSONResponse:
        return token_endpoint.error_response(exc)

    @app.get("/.well-known/oauth-authorization-server")
    async def authorization_server() -> JSONResponse:
        return JSONResponse(
            metadata.authorization_server_metadata(), headers=_METADATA_HEADERS)

    async def protected_resource() -> JSONResponse:
        return JSONResponse(
            metadata.protected_resource_metadata(), headers=_METADATA_HEADERS)

    for path in _resource_metadata_paths():
        app.add_api_route(path, protected_resource, methods=["GET"])

    app.add_api_route("/oauth/token", token_endpoint.token, methods=["POST"])
    app.add_api_route("/oauth/revoke", token_endpoint.revoke, methods=["POST"])
    # EA-3b-1. The route takes every method, so the endpoint runs the checks
    # of spec §9.6 in their order (the key before the method) and the router
    # never answers a 405 first.
    app.add_api_route(mcp.path(), mcp.endpoint, methods=mcp.ROUTE_METHODS)
    # SW-34b: the read-only door. The same token, with its scopes narrowed to
    # the read scopes. Fence: tests/unit/test_mcp_edge_readonly.py.
    app.add_api_route(mcp.readonly_path(), mcp.readonly_endpoint,
                      methods=mcp.ROUTE_METHODS)
    # WS-LNK LNK-2: the pairing of a local connector (integrations_console.md
    # §3.8.4). No bearer: the program has no credential yet. Fence:
    # tests/unit/test_connector_pairing.py.
    app.add_api_route(connector_pairing.START_PATH, connector_pairing.start, methods=["POST"])
    app.add_api_route(connector_pairing.POLL_PATH, connector_pairing.poll, methods=["POST"])
    # WS-LNK LNK-3a: the link door (integrations_console.md §3.8.5, D1). The
    # bearer is the link credential of the pairing. Fences:
    # tests/unit/test_connector_link_door.py, test_connector_link_r8.py.
    app.add_api_route(connector_link.POLL_PATH, connector_link.poll, methods=["POST"])
    app.add_api_route(connector_link.REPLY_PATH, connector_link.reply, methods=["POST"])
    app.add_api_route(connector_link.REVOKE_PATH, connector_link.revoke, methods=["POST"])
    # WS-LNK LNK-5: the download door of the program. Public, GET only, three
    # fixed files of one folder. Each answers 404 while LINK_DOWNLOAD_ON is off.
    # Fence: tests/unit/test_connector_download.py.
    app.add_api_route(connector_download.MANIFEST_PATH, connector_download.manifest, methods=["GET"])
    app.add_api_route(connector_download.SIGNATURE_PATH, connector_download.signature, methods=["GET"])
    app.add_api_route(connector_download.INSTALLER_PATH, connector_download.installer, methods=["GET"])
    app.add_api_route(connector_download.INSTALLER_MACOS_PATH, connector_download.installer_macos, methods=["GET"])
    # FORGE-W6: the file of an attach_task_file link. The bearer is the link.
    # Fences: tests/unit/test_mcp_edge_file_upload.py and its R8 half.
    app.add_api_route(file_upload.PATH, file_upload.upload, methods=["POST"])
    # STU-CAP-2 slice B1: the zip of a Studio app. The bearer is the link.
    # Fences: tests/unit/test_mcp_edge_studio_app_upload.py and
    # tests/unit/test_studio_app_upload_r8.py.
    app.add_api_route(studio_app_upload.PATH, studio_app_upload.upload, methods=["POST"])
    # STU-CAP-2 slice B2: a Studio app as one zip. The bearer is the link.
    # Fences: tests/unit/test_mcp_edge_studio_app_download.py and
    # tests/unit/test_studio_app_download_r8.py.
    app.add_api_route(studio_app_download.PATH, studio_app_download.download, methods=["GET"])
    # STU-MCP S3a-2: one file of a backup of a Studio app. The bearer is the
    # link. Fence: tests/unit/test_mcp_edge_studio_export.py.
    app.add_api_route(studio_file_download.PATH, studio_file_download.download, methods=["GET"])
    # FORGE-4b: the call of a Foreman (metorite_forge.md §14.2). Fences:
    # tests/unit/test_foreman_door.py and its R8 half.
    app.add_api_route(foreman_door.PATH, foreman_door.sync, methods=["POST"])
    # FORGE-W12a: the read of the Foreman screen, the map and the machines.
    # Fences: tests/unit/test_foreman_map_door.py and its R8 half.
    app.add_api_route(foreman_map_door.PATH, foreman_map_door.read, methods=["GET"])
    # SRV-5a: the work log of the sessions of a machine. Fences:
    # tests/unit/test_foreman_log_wire.py and tests/unit/test_forge_log_r8.py.
    app.add_api_route(foreman_log_door.PATH, foreman_log_door.log, methods=["POST"])
    # APP-4b: the update files of the Foreman. Public, GET only, four fixed
    # files of one folder. Fence: tests/unit/test_foreman_update_door.py.
    app.add_api_route(foreman_update.MANIFEST_PATH, foreman_update.manifest, methods=["GET"])
    app.add_api_route(foreman_update.SIGNATURE_PATH, foreman_update.signature, methods=["GET"])
    app.add_api_route(foreman_update.ENGINE_PATH, foreman_update.engine, methods=["GET"])
    app.add_api_route(foreman_update.APP_WINDOWS_PATH, foreman_update.app_windows, methods=["GET"])
    return app


app = create_app()
