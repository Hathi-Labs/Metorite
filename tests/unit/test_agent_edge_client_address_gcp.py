"""WS-55 EA-7a (task 7198): the client address of the agent edge on Google Cloud.

Spec: ``project-docs/specs/external_agent_access.md`` §15, row EA-7a. The edge
counts ``request.client.host``. uvicorn takes it from ``X-Forwarded-For`` for a
loopback peer only, and Caddy writes that header. So the address is right while
no file of the box widens the trusted proxies.

``tests/unit/test_agent_oauth_limit.py`` holds the behaviour and the Hostinger
half.
"""
from __future__ import annotations

from pathlib import Path

_GCP = Path(__file__).resolve().parents[2] / "deploy" / "gcp"


def _read(*parts: str) -> str:
    return _GCP.joinpath(*parts).read_text(encoding="utf-8")


def test_the_caddy_template_trusts_no_proxy() -> None:
    caddy = _read("caddy", "Caddyfile.template")
    assert "trusted_proxies" not in caddy
    _, _, rest = caddy.partition("\nmcp.{{BASE}} {\n")
    site, _, _ = rest.partition("\n}\n")
    assert "reverse_proxy 127.0.0.1:8091 {" in site
    # Caddy keeps its default X-Forwarded-For, the peer that it saw.
    assert "header_up" not in site


def test_no_edge_file_changes_the_trusted_proxy_of_uvicorn() -> None:
    drop_ins = sorted((_GCP / "units" / "acb-agent-edge.service.d").glob("*.conf"))
    assert drop_ins
    texts = [_read("env", "agent_edge.env.template"),
             *(p.read_text(encoding="utf-8") for p in drop_ins)]
    for text in texts:
        assert "FORWARDED_ALLOW_IPS" not in text
        assert "--forwarded-allow-ips" not in text
        assert "--no-proxy-headers" not in text
        assert "ExecStart=" not in text
