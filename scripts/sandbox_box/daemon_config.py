#!/usr/bin/env python3
"""Merge the settings of the sandbox box into /etc/docker/daemon.json (task 5057).

It reads the current JSON, adds the keys of the chosen parts, and prints the
result. It never drops a key that it does not own, so the `runtimes.runsc`
entry of `runsc install` stays.

    daemon_config.py [--file PATH] [--hardening] [--slice] [--tls ADDR]
    daemon_config.py [--file PATH] --verify

--hardening   live-restore, icc off, no userland proxy, no-new-privileges,
              bounded logs
--slice       every container under metorite-sandbox.slice (cgroup-parent)
--verify      exit 0 when the file holds every hardening key and the
              default runtime is runc (or unset), else 1

The default runtime stays runc: see docker_daemon.sh for why.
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
}


def private_v4(addr: str) -> str:
    ip = ipaddress.IPv4Address(addr)
    cgnat = ipaddress.IPv4Network("100.64.0.0/10")
    if not (ip.is_private or ip in cgnat) or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError(f"{addr} is not a private IPv4 address of a host")
    return str(ip)


def merge(current: dict, *, hardening: bool, tls: str | None, slice_: bool = False) -> dict:
    out = dict(current)
    if hardening:
        out.update(HARDENING)
    if slice_:
        out["cgroup-parent"] = SLICE
    elif out.get("cgroup-parent") == SLICE:
        # The script owns this key: a failed probe takes it out again.
        del out["cgroup-parent"]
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
    ap.add_argument("--hardening", action="store_true")
    ap.add_argument("--slice", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--tls", metavar="ADDR")
    args = ap.parse_args(argv)
    path = Path(args.file)
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if args.verify:
        hardened = all(current.get(k) == v for k, v in HARDENING.items())
        runc = current.get("default-runtime", "runc") == "runc"
        return 0 if hardened and runc else 1
    try:
        merged = merge(current, hardening=args.hardening, tls=args.tls, slice_=args.slice)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 4
    print(json.dumps(merged, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
