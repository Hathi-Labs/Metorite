"""Ask the assistant the ten demo prompts, and check each answer.

    uv run python -m scripts.demo_seed.aroh_mfg.check_ai [--local] [--only <id>] [--json]

Steps: the S0 guard (``guard.check_env``, then ``guard.check_db``), exactly
as ``run.py`` runs it. A refusal exits 1 before any gateway call. Then each
prompt of ``prompts.json`` goes to the member chat door of the gateway,
``POST /agent/run/stream`` (``apps/services/gateway/gateway/routes/agent.py``),
as the OWNER, on a new thread. That is the call the web chat makes
(``workbench/control_plane/src/app/api/agent/chat/route.ts``).

The answer is the AG-UI SSE stream: the ``delta`` of each
``TEXT_MESSAGE_CONTENT`` event, up to ``RUN_FINISHED``. A prompt passes when
the answer names each expected entity (case-insensitive). It fails on a
``RUN_ERROR``, on a stream that ends early, on the deadline, and on a card that
asks the member to confirm or answer (a tool approval). The script never
answers a card and never approves anything. It closes the stream and moves on.

Every name comes from ``world.py`` at run time, so a rename there cannot drift.
Exit 0 only when every prompt passes. No AI key is read here: the gateway owns
the model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import guard, world
from .ctx import DEFAULT_TOKEN, Api, dsn_from, gateway_from

PROMPTS_PATH = Path(__file__).with_name("prompts.json")

#: The member chat door (routes/agent.py ``run_agent_stream_endpoint``).
STREAM_PATH = "/agent/run/stream"
#: The web chat's name for the default assistant (route.ts ``resolvedAgentName``).
AGENT = "orchestrator"
DEFAULT_DEADLINE_S = 180.0

APPS = frozenset({"email", "crm", "projects", "knowledge", "approvals", "chat"})
MODES = frozenset({"read", "draft"})

#: The card events that wait for the member (orchestrator ``pending_ask.KIND_BY_EVENT``).
CARD_EVENTS = frozenset({
    "user_input_requested", "elicitation_requested", "confirmation_requested",
})

#: Words that ask the AI to act. No prompt may hold one (``unsafe_words``).
ACT_WORDS = frozenset({
    "send", "sends", "sent", "forward", "approve", "approved", "reject", "decline",
    "pay", "paid", "payment", "transfer", "delete", "remove", "update", "change",
    "create", "assign", "schedule", "book", "notify", "remind", "message", "post",
    "cancel", "close", "accept", "submit", "email", "mail", "whatsapp",
})


# ── World references ─────────────────────────────────────────────────────

def _approval(ref: str) -> world.ApprovalTarget:
    for story in world.STORYLINES:
        for a in story.approvals:
            if a.ref == ref:
                return a
    raise KeyError(ref)


#: kind -> (lookup, default attribute)
_KINDS: dict[str, tuple[Callable[[str], Any], str]] = {
    "customer": (world.customer, "short"),
    "supplier": (world.supplier, "short"),
    "person": (world.person, "name"),
    "contact": (world.contact, "name"),
    "deal": (world.deal, "key"),
    "product": (world.product, "sku"),
    "project": (world.project, "name"),
    "approval": (_approval, "ref"),
}


class BadReference(ValueError):
    """A prompt names something that world.py does not hold."""


def resolve(ref: Mapping[str, Any]) -> str:
    """The display string of one world reference.

    ``{"customer": "nilgiri"}`` gives the first word of the name, "Nilgiri".
    ``attr`` picks another attribute ("short" and "first" are the first word
    of ``name``). ``part`` must be a substring of that attribute, and is the
    result.
    """
    kinds = [k for k in ref if k in _KINDS]
    extra = set(ref) - set(_KINDS) - {"attr", "part"}
    if len(kinds) != 1 or extra:
        raise BadReference(f"a reference names one kind of {sorted(_KINDS)}: {dict(ref)}")
    kind = kinds[0]
    lookup, default = _KINDS[kind]
    try:
        obj = lookup(str(ref[kind]))
    except KeyError as exc:
        raise BadReference(f"world.py has no {kind} {ref[kind]!r}") from exc
    attr = str(ref.get("attr") or default)
    if attr in ("short", "first"):
        value = str(obj.name).split()[0]
    else:
        value = getattr(obj, attr, None)
        if not isinstance(value, str):
            raise BadReference(f"{kind} {ref[kind]!r} has no text attribute {attr!r}")
    part = ref.get("part")
    if part is not None:
        if not part or str(part) not in value:
            raise BadReference(f"{part!r} is not part of {kind} {ref[kind]!r}.{attr}")
        return str(part)
    if not value.strip():
        raise BadReference(f"{kind} {ref[kind]!r}.{attr} is empty")
    return value


# ── Prompts ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Prompt:
    id: str
    app: str
    mode: str
    text: str  # with every slot filled
    expect: tuple[str, ...]


def unsafe_words(text: str) -> list[str]:
    """The words of ``text`` that ask the AI to act."""
    words = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    return sorted({w for w in words if w in ACT_WORDS})


def build_prompt(entry: Mapping[str, Any]) -> Prompt:
    pid = str(entry["id"])
    app, mode = str(entry["app"]), str(entry.get("mode", "read"))
    if app not in APPS:
        raise ValueError(f"{pid}: app {app!r} is not one of {sorted(APPS)}")
    if mode not in MODES:
        raise ValueError(f"{pid}: mode {mode!r} is not one of {sorted(MODES)}")
    slots = {k: resolve(v) for k, v in (entry.get("slots") or {}).items()}
    try:
        text = str(entry["prompt"]).format(**slots)
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"{pid}: a slot of the prompt does not resolve: {exc}") from exc
    expect = tuple(resolve(r) for r in entry.get("expect") or ())
    if not expect:
        raise ValueError(f"{pid}: no expected entity")
    bad = unsafe_words(text)
    if bad:
        raise ValueError(f"{pid}: the prompt asks the AI to act: {bad}")
    if mode == "draft" and "draft" not in text.lower():
        raise ValueError(f"{pid}: a draft prompt must say 'draft'")
    return Prompt(pid, app, mode, text, expect)


def load_prompts(path: Path = PROMPTS_PATH) -> list[Prompt]:
    data = json.loads(path.read_text(encoding="utf-8"))
    prompts = [build_prompt(e) for e in data["prompts"]]
    ids = [p.id for p in prompts]
    if len(set(ids)) != len(ids):
        raise ValueError(f"duplicate prompt ids: {ids}")
    return prompts


# ── One question, one answer ─────────────────────────────────────────────

@dataclass
class Result:
    id: str
    ok: bool
    missing: list[str] = field(default_factory=list)
    reason: str = ""
    answer: str = ""
    seconds: float = 0.0


def sse_events(lines: Iterable[str]) -> Iterable[dict[str, Any]]:
    """The JSON events of an SSE stream. A frame that is not JSON is skipped."""
    data: list[str] = []
    for raw in lines:
        line = raw.rstrip("\r")
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
            continue
        if line == "" and data:
            try:
                evt = json.loads("\n".join(data))
            except json.JSONDecodeError:
                evt = None
            data = []
            if isinstance(evt, dict):
                yield evt
    if data:
        try:
            evt = json.loads("\n".join(data))
        except json.JSONDecodeError:
            return
        if isinstance(evt, dict):
            yield evt


def timed_lines(lines: Iterable[str], clock: Callable[[], float],
                end: float) -> Iterable[str]:
    """The raw lines, with the clock read on each one.

    A stream of pings, or of frames that are not JSON, yields no event. So
    the total deadline must be checked here and not only per event.
    """
    for raw in lines:
        if clock() > end:
            raise TimeoutError
        yield raw


def is_card(evt: Mapping[str, Any]) -> bool:
    """True when the event waits for the member: a tool approval or a question."""
    if evt.get("type") != "CUSTOM":
        return False
    name = evt.get("name")
    if name in CARD_EVENTS:
        return True
    value = evt.get("value")
    # A blocking generative UI card carries a request id (executor _is_hitl_event).
    return name == "generative_ui" and isinstance(value, Mapping) and "request_id" in value


def missing_entities(answer: str, expect: Sequence[str]) -> list[str]:
    low = answer.lower()
    return [e for e in expect if e.lower() not in low]


def ask(api: Any, prompt: Prompt, deadline_s: float = DEFAULT_DEADLINE_S,
        clock: Callable[[], float] = time.monotonic) -> Result:
    """Send one prompt as the OWNER on a new thread, and read the answer.

    Never raises for a bad answer: the result says why it failed.
    """
    started = clock()
    body = {
        "agent": AGENT,
        "payload": {"mode": "chat", "message": prompt.text, "messages": []},
        "thread_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
    }
    parts: list[str] = []

    def done(ok: bool, reason: str = "", missing: Sequence[str] = ()) -> Result:
        return Result(prompt.id, ok, list(missing), reason, "".join(parts),
                      round(clock() - started, 1))

    try:
        with api.http.stream("POST", STREAM_PATH, json=body,
                             headers=api.headers(world.OWNER.email),
                             timeout=deadline_s) as resp:
            if resp.status_code != 200:
                resp.read()
                return done(False, f"HTTP {resp.status_code}: {resp.text[:200]}")
            finished = False
            lines = timed_lines(resp.iter_lines(), clock, started + deadline_s)
            for evt in sse_events(lines):
                if clock() - started > deadline_s:
                    return done(False, f"timeout after {deadline_s:.0f}s")
                kind = evt.get("type")
                if kind == "TEXT_MESSAGE_CONTENT":
                    parts.append(str(evt.get("delta") or ""))
                elif is_card(evt):
                    # Never answer it. Closing the stream leaves the card unanswered.
                    return done(False, f"the answer asks to approve or answer a card "
                                       f"({evt.get('name')}); not approved")
                elif kind == "RUN_ERROR":
                    return done(False, f"run error: {str(evt.get('message') or '')[:200]}")
                elif kind == "RUN_FINISHED":
                    finished = True
                    break
            if not finished:
                if clock() - started > deadline_s:
                    return done(False, f"timeout after {deadline_s:.0f}s")
                return done(False, "the stream ended before RUN_FINISHED")
    except Exception as exc:  # one prompt's failure is a FAIL line
        if isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__:
            return done(False, f"timeout after {deadline_s:.0f}s")
        return done(False, f"{type(exc).__name__}: {exc}")
    missing = missing_entities("".join(parts), prompt.expect)
    if missing:
        return done(False, "the answer does not name every entity", missing)
    return done(True)


# ── Entry point ──────────────────────────────────────────────────────────

def parse_args(argv: Sequence[str] | None = None,
               ids: Sequence[str] = ()) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Check the Kaveri demo prompts.")
    p.add_argument("--local", action="store_true",
                   help="allow a scripts/dev_up.sh stack (no AROH_DEMO_STACK)")
    p.add_argument("--only", action="append", choices=list(ids) or None,
                   help="ask only this prompt id (repeatable)")
    p.add_argument("--json", action="store_true", help="print the results as JSON")
    p.add_argument("--deadline", type=float, default=DEFAULT_DEADLINE_S,
                   help="seconds to wait for each answer")
    return p.parse_args(argv)


def run(args: argparse.Namespace, env: Mapping[str, str],
        prompts: Sequence[Prompt] | None = None,
        open_conn: Callable[[str], Any] | None = None,
        api_factory: Callable[[str, str], Any] = Api,
        health: Callable[[str], Mapping[str, Any]] = guard.fetch_health,
        clock: Callable[[], float] = time.monotonic) -> list[Result]:
    """The guard, then each prompt. Raises GuardRefused before any gateway call."""
    guard.check_env(env, args.local, health)
    if open_conn is None:
        import psycopg

        def open_conn(dsn: str) -> Any:
            return psycopg.connect(dsn, autocommit=True)

    conn = open_conn(dsn_from(env))
    try:
        guard.check_db(conn)
    finally:
        closer = getattr(conn, "close", None)
        if closer:
            closer()
    prompts = list(prompts if prompts is not None else load_prompts())
    if args.only:
        prompts = [p for p in prompts if p.id in set(args.only)]
    api = api_factory(gateway_from(env), env.get("DEMO_GATEWAY_TOKEN", DEFAULT_TOKEN))
    try:
        return [ask(api, p, args.deadline, clock) for p in prompts]
    finally:
        http = getattr(api, "http", None)
        closer = getattr(http, "close", None)
        if closer:
            closer()


def report(results: Sequence[Result], as_json: bool,
           out: Callable[[str], None] = print) -> int:
    passed = sum(1 for r in results if r.ok)
    if as_json:
        out(json.dumps({"results": [asdict(r) for r in results],
                        "passed": passed, "total": len(results)}, indent=2))
    else:
        for r in results:
            line = f"{'PASS' if r.ok else 'FAIL'} {r.id} ({r.seconds}s)"
            if r.missing:
                line += f" missing: {', '.join(r.missing)}"
            if r.reason:
                line += f" - {r.reason}"
            out(line)
        out(f"{passed}/{len(results)} passed")
    return 0 if results and passed == len(results) else 1


def main(argv: Sequence[str] | None = None) -> int:
    try:
        prompts = load_prompts()
    except Exception as exc:
        print(f"FAILED: prompts.json: {exc}", file=sys.stderr)
        return 1
    args = parse_args(argv, [p.id for p in prompts])
    try:
        results = run(args, os.environ, prompts)
    except guard.GuardRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return report(results, args.json)


if __name__ == "__main__":
    sys.exit(main())
