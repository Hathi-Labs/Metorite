"""Measure the link of a local connector under load (WS-LNK LNK-4a, task 4954).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.5, "Measured
(LNK-3b)", and row (i) of §3.8.12. This script repeats that measure in one
command, so a slice that changes the door or the transport can measure again.

Usage::

    docker run -d --rm --name lnk-load-redis -p 127.0.0.1:6391:6379 redis:7
    ACB_ENV=dev uv run python scripts/link_load.py --connectors 500 --concurrent-calls 20 \\
        --redis-url redis://127.0.0.1:6391/0
    docker stop lnk-load-redis

The script starts three processes on this machine, and stops them at the end:

1. The real edge app under uvicorn, with the production timers of the door.
   A dict replaces the credential store, so no database is needed. The flag
   ``LINK_CONNECTOR_ORGS`` names one made-up org.
2. ``--connectors`` fake programs. Each one polls the door, answers each
   item at once, and polls again.
3. This process: the real ``LinkTransport`` of the gateway, through the real
   tenant wrapper. It runs ``--rounds`` rounds of ``--concurrent-calls``
   calls at once, and then 20 connects at once. A connect is the
   ``initialize``, the ``notifications/initialized`` notice and ``tools/list``.

It prints one JSON object: the count of "Too many connections" errors in the
edge and in this process, the p50 and p95 of one call, the failed calls, and
the p50, p95 and count over 10 s of the 20 connects.

The script floods its Redis, so it refuses three things. It refuses a URL
whose host is not ``127.0.0.1`` or ``localhost``, or that names no port or
port 6379, the default of a real Redis. It runs only when ``ACB_ENV`` is
``dev``, in the environment and in each ``.env`` that it finds. An unset
``ACB_ENV`` reads as ``prod`` in ``Settings``, so the script refuses it too.
Set ``ACB_ENV=dev`` before the command. Each child gets a minimal
environment, with ``REDIS_URL`` set to the checked URL, and runs in a new
empty folder, so no ``.env`` reaches it. On exit, on SIGTERM and on SIGINT,
the script stops the process group of each child. Each process reaches Redis
only through ``acb_common.tenant_redis`` (R5). Exit codes: 0 done, 1 the
measure failed, 2 bad arguments.
"""
from __future__ import annotations

import argparse
import asyncio
import atexit
import contextlib
import inspect
import json
import os
import random
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
_REPO = Path(__file__).resolve().parents[1]
#: The namespace of the made-up org and connections. Each run takes a new org.
_NS = uuid.UUID("6c1f8a52-4f0e-4c4b-9a59-1b7a3d1c4e01")
POLL_BODY = {"tally": "up", "version": "0.1.0", "copy_at": None}
CONNECT_LIMIT_S = 10.0
CONNECTS = 20


#: The default port of Redis. A real Redis listens here, so the script refuses it.
DEFAULT_REDIS_PORT = 6379
#: The only values of ``ACB_ENV`` that the script runs with. ``Settings.acb_env``
#: takes ``dev``, ``staging`` or ``prod``, and an unset value reads as ``prod``.
#: So ``dev`` is the one value of a development box.
ALLOWED_ENVS = frozenset({"dev"})
#: The variables that a child takes from this process. Nothing else passes.
CHILD_PASS = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")


def local_redis_url(url: str) -> bool:
    """True when *url* is a ``redis://`` URL of this machine with an explicit
    port that is not :data:`DEFAULT_REDIS_PORT`."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "redis" and (parts.hostname or "") in LOCAL_HOSTS
            and port is not None and port != DEFAULT_REDIS_PORT)


def _dotenv_value(path: Path, name: str) -> str | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    value = None
    for line in lines:
        key, sep, raw = line.strip().removeprefix("export ").partition("=")
        if sep and key.strip() == name:
            value = raw.strip().strip("'\"")
    return value


def environment_refusal(environ: dict[str, str] | None = None,
                        folders: tuple[Path, ...] | None = None) -> str | None:
    """The reason to refuse, or ``None`` when ``ACB_ENV`` allows the run.

    The script reads ``ACB_ENV`` in the environment and in each ``.env`` of
    *folders* (the cwd and the repo root). Each value that it finds must be
    in :data:`ALLOWED_ENVS`. When it finds no value, ``Settings`` reads
    ``prod``, so the script refuses that too."""
    env = os.environ if environ is None else environ
    seen = [env.get("ACB_ENV")]
    for folder in folders if folders is not None else (Path.cwd(), _REPO):
        seen.append(_dotenv_value(folder / ".env", "ACB_ENV"))
    found = [v.strip().lower() for v in seen if v is not None]
    if not found:
        return "ACB_ENV is not set, and Settings reads that as prod"
    bad = [v for v in found if v not in ALLOWED_ENVS]
    if bad:
        return f"ACB_ENV is {bad[0]!r}, and only dev is allowed"
    return None


def connection_id(org: str, index: int) -> str:
    return str(uuid.uuid5(_NS, f"{org}:conn:{index}"))


def credential(index: int) -> str:
    """A link credential of the right shape: ``mlc_`` and 43 characters."""
    return "mlc_" + f"load{index:039d}"


def _env(local_redis: str, org: str) -> dict[str, str]:
    """The minimal environment of a child: a few plain variables, and the
    checked URL, the edge flag, the org flag and ``ACB_ENV=dev``."""
    env = {k: os.environ[k] for k in CHILD_PASS if k in os.environ}
    env.update({"REDIS_URL": local_redis, "AGENT_ACCESS_ENABLED": "true",
                "LINK_CONNECTOR_ORGS": org, "ACB_ENV": "dev"})
    return env


class Errors:
    """The Redis errors of one process, counted in the tenant wrapper."""

    def __init__(self) -> None:
        self.too_many = 0
        self.other: dict[str, int] = {}

    def install(self) -> None:
        """Wrap each command of ``TenantRedis`` so a failure counts. The
        wrapper stays the only way to Redis."""
        from acb_common.tenant_redis import TenantRedis

        for name, fn in list(vars(TenantRedis).items()):
            if name.startswith("_") or not inspect.iscoroutinefunction(fn):
                continue
            setattr(TenantRedis, name, self._wrap(fn))

    def _wrap(self, fn: Any) -> Any:
        async def _counted(*args: Any, **kwargs: Any) -> Any:
            try:
                return await fn(*args, **kwargs)
            except Exception as exc:
                if "Too many connections" in str(exc):
                    self.too_many += 1
                else:
                    kind = type(exc).__name__
                    self.other[kind] = self.other.get(kind, 0) + 1
                raise
        return _counted

    def as_dict(self) -> dict[str, Any]:
        return {"too_many_connections": self.too_many, "other_errors": dict(self.other)}


class Lag:
    """The lag of the event loop of one process: a 100 ms sleep that wakes
    late means that the process had no CPU, or that a task held the loop."""

    def __init__(self) -> None:
        self.most = 0.0
        self.over_1_s = 0

    async def watch(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            at = loop.time()
            await asyncio.sleep(0.1)
            late = loop.time() - at - 0.1
            self.most = max(self.most, late)
            self.over_1_s += int(late > 1.0)

    def as_dict(self) -> dict[str, Any]:
        return {"loop_lag_max_s": round(self.most, 3), "loop_lag_over_1_s": self.over_1_s}


async def _write_stats(path: Path, stats: Any) -> None:
    while True:
        path.write_text(json.dumps(stats()), encoding="utf-8")
        await asyncio.sleep(1.0)


# ── Role 1: the edge ────────────────────────────────────────────────────────


def run_edge(args: argparse.Namespace) -> int:
    import uvicorn
    from acb_auth import connector_pairing as pairing

    creds = {credential(i): pairing.LinkCredential(
        credential_id=str(uuid.uuid5(_NS, f"{args.org}:cred:{i}")),
        organization_id=args.org, connection_id=connection_id(args.org, i),
        name=f"load-{i}", status="connected") for i in range(args.connectors)}

    async def _lookup(raw: object) -> Any:
        return creds.get(str(raw))

    async def _touch(_credential_id: str, *, every_s: int = 3600) -> bool:
        return True

    pairing.lookup_link_credential = _lookup  # type: ignore[assignment]
    pairing.touch_link_credential = _touch  # type: ignore[assignment]
    errors = Errors()
    errors.install()
    from agent_edge.app import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=args.port,
                                           log_level="warning", access_log=False,
                                           timeout_keep_alive=60))

    lag = Lag()

    def _stats() -> dict[str, Any]:
        return {**errors.as_dict(), **lag.as_dict()}

    async def _main() -> None:
        stats = asyncio.create_task(_write_stats(Path(args.stats), _stats))
        watch = asyncio.create_task(lag.watch())
        try:
            await server.serve()
        finally:
            stats.cancel()
            watch.cancel()
            Path(args.stats).write_text(json.dumps(_stats()), encoding="utf-8")

    asyncio.run(_main())
    return 0


# ── Role 2: the programs ────────────────────────────────────────────────────


def _rpc_answer(body: str) -> tuple[int, str]:
    """The answer of a stateless MCP server that answers at once."""
    try:
        msg = json.loads(body)
    except ValueError:
        return 400, ""
    if "id" not in msg:
        return 202, ""
    method = msg.get("method")
    if method == "initialize":
        version = (msg.get("params") or {}).get("protocolVersion", "2025-06-18")
        result: dict[str, Any] = {"protocolVersion": version, "capabilities": {"tools": {}},
                                  "serverInfo": {"name": "load", "version": "0.1.0"}}
    elif method == "tools/list":
        result = {"tools": [{"name": "echo", "description": "Echo.",
                             "inputSchema": {"type": "object"}}]}
    else:
        result = {"content": [{"type": "text", "text": "ok"}]}
    return 200, json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result})


def run_programs(args: argparse.Namespace) -> int:
    import httpx
    from acb_auth import connector_link as link

    stats: dict[str, Any] = {"polls": 0, "answered_polls": 0, "items": 0, "replies": 0,
                             "poll_status": {}, "reply_status": {}, "errors": {}}

    def _count(table: str, key: Any) -> None:
        stats[table][str(key)] = stats[table].get(str(key), 0) + 1

    async def _reply(client: httpx.AsyncClient, auth: dict[str, str], item: Any) -> None:
        status, body = _rpc_answer(item["body"])
        try:
            res = await client.post("/connectors/link/reply", headers=auth, json={
                "id": item["id"], "status": status,
                "headers": {"content-type": "application/json"}, "body": body})
            _count("reply_status", res.status_code)
            stats["replies"] += 1
        except Exception as exc:  # a measure counts, it never stops
            _count("errors", type(exc).__name__)

    ages: list[float] = []
    replies: set[asyncio.Task[None]] = set()

    async def _program(index: int) -> None:
        # Each program has its own client, as each real program does.
        async with httpx.AsyncClient(base_url=args.edge_url,
                                     timeout=httpx.Timeout(60.0)) as client:
            await _polls(client, index)

    async def _polls(client: httpx.AsyncClient, index: int) -> None:
        auth = {"authorization": f"Bearer {credential(index)}"}
        await asyncio.sleep(random.uniform(0, args.spread_s))
        while True:
            stats["polls"] += 1
            try:
                res = await client.post("/connectors/link/poll", headers=auth, json=POLL_BODY)
            except Exception as exc:
                _count("errors", type(exc).__name__)
                await asyncio.sleep(1.0)
                continue
            _count("poll_status", res.status_code)
            if res.status_code != 200:
                await asyncio.sleep(1.0)
                continue
            items = res.json().get("requests", [])
            if items:
                stats["answered_polls"] += 1
                stats["items"] += len(items)
            for item in items:
                left = float(item.get("deadline_s", link.DEADLINE_S))
                ages.append(float(link.DEADLINE_S) - left)
                task = asyncio.create_task(_reply(client, auth, item))
                replies.add(task)  # keep a reference, so the loop never drops it
                task.add_done_callback(replies.discard)

    def _all() -> dict[str, Any]:
        # The age of an item when the door handed it out: the wait in the queue.
        return {**stats, **lag.as_dict(), "item_age_p50_s": _pct(ages, 0.50),
                "item_age_p95_s": _pct(ages, 0.95),
                "item_age_max_s": round(max(ages), 3) if ages else None}

    lag = Lag()

    async def _main() -> None:
        watch = asyncio.create_task(lag.watch())
        writer = asyncio.create_task(_write_stats(Path(args.stats), _all))
        await asyncio.gather(*(_program(i) for i in range(args.connectors)))
        writer.cancel()
        watch.cancel()

    asyncio.run(_main())
    return 0


# ── Role 3: the caller, and the run ─────────────────────────────────────────


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 3)


async def _wait_port(port: int, limit_s: float) -> None:
    end = time.monotonic() + limit_s
    while time.monotonic() < end:
        try:
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.close()
            return
        except OSError:
            await asyncio.sleep(0.2)
    raise RuntimeError("the edge did not start")


async def _wait_health(org: str, count: int, limit_s: float) -> int:
    """Wait until each program wrote its health key. Gives the count seen."""
    from acb_auth import connector_link as link
    from gateway.connections.link_transport import redis_slots

    async def _one(i: int) -> bool:
        async with redis_slots():
            try:
                return await link.read_health(org, connection_id(org, i)) is not None
            except Exception:
                return False

    end = time.monotonic() + limit_s
    seen = 0
    while time.monotonic() < end:
        seen = sum(await asyncio.gather(*(_one(i) for i in range(count))))
        if seen >= count:
            break
        await asyncio.sleep(1.0)
    return seen


async def _post(client: Any, url: str, rid: int | None, method: str) -> Any:
    msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if rid is not None:
        msg["id"] = rid
    if method == "initialize":
        msg["params"] = {"protocolVersion": "2025-06-18", "capabilities": {},
                         "clientInfo": {"name": "link-load", "version": "0.1.0"}}
    return await client.post(url, json=msg, headers={
        "accept": "application/json, text/event-stream",
        "mcp-protocol-version": "2025-06-18"})


async def _measure(args: argparse.Namespace, org: str) -> dict[str, Any]:
    from gateway.connections.link_transport import LINK_URL, link_client

    calls: list[float] = []
    failed: dict[str, int] = {}

    async def _call(index: int) -> None:
        client = link_client(org, connection_id(org, index))
        started = time.monotonic()
        try:
            res = await _post(client, LINK_URL, 1, "tools/call")
            if res.status_code != 200:
                failed[f"status_{res.status_code}"] = failed.get(f"status_{res.status_code}", 0) + 1
            else:
                calls.append(time.monotonic() - started)
        except Exception as exc:
            failed[type(exc).__name__] = failed.get(type(exc).__name__, 0) + 1
        finally:
            await client.aclose()

    for _ in range(args.rounds):
        picked = random.sample(range(args.connectors), min(args.concurrent_calls,
                                                           args.connectors))
        await asyncio.gather(*(_call(i) for i in picked))
        await asyncio.sleep(args.pause_s)

    connects: list[float] = []
    connect_failed = 0
    steps: dict[str, list[float]] = {"initialize": [], "notice": [], "tools_list": []}

    async def _connect(index: int) -> None:
        nonlocal connect_failed
        client = link_client(org, connection_id(org, index))
        started = time.monotonic()
        try:
            first = await _post(client, LINK_URL, 1, "initialize")
            steps["initialize"].append(time.monotonic() - started)
            at = time.monotonic()
            notice = await _post(client, LINK_URL, None, "notifications/initialized")
            steps["notice"].append(time.monotonic() - at)
            at = time.monotonic()
            tools = await _post(client, LINK_URL, 2, "tools/list")
            steps["tools_list"].append(time.monotonic() - at)
            if (first.status_code, tools.status_code) != (200, 200) or notice.status_code >= 300:
                connect_failed += 1
            connects.append(time.monotonic() - started)
        except Exception:
            connect_failed += 1
            connects.append(time.monotonic() - started)
        finally:
            await client.aclose()

    picked = random.sample(range(args.connectors), min(CONNECTS, args.connectors))
    await asyncio.gather(*(_connect(i) for i in picked))
    return {
        "calls": {"count": args.rounds * min(args.concurrent_calls, args.connectors),
                  "ok": len(calls), "failed": failed,
                  "p50_s": _pct(calls, 0.50), "p95_s": _pct(calls, 0.95),
                  "mean_s": round(statistics.fmean(calls), 3) if calls else None},
        "connects": {"count": len(picked), "failed": connect_failed,
                     "p50_s": _pct(connects, 0.50), "p95_s": _pct(connects, 0.95),
                     "over_10_s": sum(1 for c in connects if c > CONNECT_LIMIT_S),
                     "step_p50_s": {k: _pct(v, 0.50) for k, v in steps.items()}},
    }


def _spawn(role: str, args: argparse.Namespace, org: str, work: Path,
           extra: list[str]) -> subprocess.Popen[bytes]:
    log = (work / f"{role}.log").open("wb")
    cmd = [sys.executable, str(Path(__file__).resolve()), "--role", role,
           "--connectors", str(args.connectors), "--redis-url", args.local_redis,
           "--org", org, "--stats", str(work / f"{role}.json"), *extra]
    return subprocess.Popen(cmd, env=_env(args.local_redis, org), cwd=work, stdout=log,
                            stderr=subprocess.STDOUT, start_new_session=True)


def _read(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stop_children(children: list[subprocess.Popen[bytes]]) -> None:
    """Stop each child and its whole process group. Each child starts its own
    session, so its group id is its own PID. SIGTERM first, so the edge
    writes its stats, then SIGKILL after 15 s. A signal goes to a group only
    while its leader is not reaped yet."""
    for child in children:
        if child.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGTERM)
    for child in children:
        try:
            child.wait(timeout=15)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait(timeout=5)
    # No signal goes to a group after its leader is reaped, because the
    # system can give that id to another process.


def _on_signal(signum: int, _frame: Any) -> None:
    """SIGTERM or SIGINT: leave through the ``finally`` of :func:`run_main`,
    which stops the children."""
    raise SystemExit(128 + signum)


def run_main(args: argparse.Namespace) -> int:
    org = str(uuid.uuid4())
    work = Path(tempfile.mkdtemp(prefix="link_load_"))
    os.chdir(work)  # the settings of this process read no .env either
    os.environ.update(_env(args.local_redis, org))
    errors = Errors()
    errors.install()
    port = args.edge_port or _free_port()
    children: list[subprocess.Popen[bytes]] = []
    atexit.register(stop_children, children)  # a last net, after the finally
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    result: dict[str, Any] = {"connectors": args.connectors,
                              "concurrent_calls": args.concurrent_calls, "work_dir": str(work)}
    try:
        children.append(_spawn("edge", args, org, work, ["--port", str(port)]))

        async def _run() -> None:
            await _wait_port(port, 60)
            children.append(_spawn("programs", args, org, work,
                                   ["--edge-url", f"http://127.0.0.1:{port}",
                                    "--spread-s", str(args.spread_s)]))
            result["programs_seen"] = await _wait_health(org, args.connectors,
                                                         args.spread_s + 60)
            await asyncio.sleep(args.settle_s)
            result.update(await _measure(args, org))

        asyncio.run(_run())
        time.sleep(1.5)  # the children write their stats once each second
    except Exception as exc:
        result["failed"] = type(exc).__name__
    finally:
        stop_children(children)
    edge = _read(work / "edge.json")
    programs = _read(work / "programs.json")
    result["too_many_connections"] = {"edge": edge.get("too_many_connections"),
                                      "caller": errors.too_many}
    result["other_redis_errors"] = {"edge": edge.get("other_errors"),
                                    "caller": dict(errors.other)}
    result["edge_loop_lag"] = {k: edge.get(k) for k in ("loop_lag_max_s", "loop_lag_over_1_s")}
    result["box_load_at_end"] = os.getloadavg()[0]
    result["programs"] = programs
    print(json.dumps(result, indent=2))
    return 1 if "failed" in result else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--connectors", type=int, required=True)
    ap.add_argument("--concurrent-calls", type=int, default=20)
    # The script builds no Redis client. The URL goes to REDIS_URL of each
    # process, and the tenant wrapper reads it from there (R5).
    ap.add_argument("--redis-url", dest="local_redis", required=True)
    ap.add_argument("--rounds", type=int, default=10,
                    help="rounds of --concurrent-calls calls at once")
    ap.add_argument("--pause-s", type=float, default=1.0, help="the pause between rounds")
    ap.add_argument("--spread-s", type=float, default=5.0,
                    help="the programs start their first poll inside this time")
    ap.add_argument("--settle-s", type=float, default=30.0,
                    help="the wait with no call after every program polled")
    ap.add_argument("--edge-port", type=int, default=0)
    ap.add_argument("--role", choices=("main", "edge", "programs"), default="main",
                    help=argparse.SUPPRESS)
    ap.add_argument("--org", help=argparse.SUPPRESS)
    ap.add_argument("--stats", help=argparse.SUPPRESS)
    ap.add_argument("--port", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--edge-url", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if not local_redis_url(args.local_redis):
        print("refused: --redis-url must be redis://127.0.0.1:<port> or "
              "redis://localhost:<port>, with a port that is not 6379", file=sys.stderr)
        return 2
    refusal = environment_refusal() if args.role == "main" else None
    if refusal is not None:
        print(f"refused: {refusal}. Run the measure on a dev box with ACB_ENV=dev",
              file=sys.stderr)
        return 2
    if args.connectors < 1 or args.concurrent_calls < 1 or args.rounds < 1:
        print("refused: the counts must be 1 or more", file=sys.stderr)
        return 2
    if args.role == "edge":
        return run_edge(args)
    if args.role == "programs":
        return run_programs(args)
    return run_main(args)


if __name__ == "__main__":
    sys.exit(main())
