#!/usr/bin/env python3
"""Merge the settings of the sandbox box into /etc/docker/daemon.json (task 5057).

It reads the current JSON, adds the keys of the chosen parts, and prints the
result. It never drops a key that it does not own, so the `runtimes.runsc`
entry of `runsc install` stays.

    daemon_config.py [--file PATH] [--runtime] [--hardening] [--tls ADDR]

--runtime     default-runtime runsc (needs runtimes.runsc already registered)
--hardening   live-restore, icc off, no userland proxy, no-new-privileges,
              bounded logs, and every container under metorite-sandbox.slice
--tls ADDR    dockerd listens on the unix socket and on tcp://ADDR:2376 only,
              with TLS and a client certificate. ADDR must be a private IPv4.

Fence: tests/unit/test_sandbox_box_scripts.py.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import sys
from pathlib import Path

TLS_DIR = "/etc/docker/tls"
TLS_PORT = 2376
SLICE = "metorite-sandbox.slice"

HARDENING = {
    "live-restore": True,
    "icc": False,
    "userland-proxy": False,
    "no-new-privileges": True,
    "log-driver": "local",
    "log-opts": {"max-size": "10m", "max-file": "3"},
    "cgroup-parent": SLICE,
}


def private_v4(addr: str) -> str:
    ip = ipaddress.IPv4Address(addr)
    cgnat = ipaddress.IPv4Network("100.64.0.0/10")
    if not (ip.is_private or ip in cgnat) or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError(f"{addr} is not a private IPv4 address of a host")
    return str(ip)


def merge(current: dict, *, runtime: bool, hardening: bool, tls: str | None) -> dict:
    out = dict(current)
    if runtime:
        if "runsc" not in (out.get("runtimes") or {}):
            raise ValueError("runsc is not registered in runtimes: run `runsc install` first")
        out["default-runtime"] = "runsc"
    if hardening:
        out.update(HARDENING)
    if tls is not None:
        addr = private_v4(tls)
        out.update({
            "tls": True,
            "tlsverify": True,
            "tlscacert": f"{TLS_DIR}/ca.pem",
            "tlscert": f"{TLS_DIR}/server-cert.pem",
            "tlskey": f"{TLS_DIR}/server-key.pem",
            "hosts": ["unix:///var/run/docker.sock", f"tcp://{addr}:{TLS_PORT}"],
        })
    for host in out.get("hosts", []):
        if host.startswith("tcp://") and not out.get("tlsverify"):
            raise ValueError("a tcp host without tlsverify is refused")
        if host.startswith("tcp://0.0.0.0") or host.startswith("tcp://[::]"):
            raise ValueError("a tcp host on every address is refused")
        if host.startswith("tcp://") and host.rsplit(":", 1)[-1] == "2375":
            raise ValueError("port 2375 (plain TCP) is refused")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="/etc/docker/daemon.json")
    ap.add_argument("--runtime", action="store_true")
    ap.add_argument("--hardening", action="store_true")
    ap.add_argument("--tls", metavar="ADDR")
    args = ap.parse_args(argv)
    path = Path(args.file)
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    try:
        merged = merge(current, runtime=args.runtime, hardening=args.hardening, tls=args.tls)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 4
    print(json.dumps(merged, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
