"""A refused AI chat says why, and its reference finds the log line (task 6818).

Hermetic. It drives the real path of a chat call: a Router 403 goes through the
gateway's ``/v1`` handler, the real OpenAI SDK raises on it, and
``run_error_event`` names the failure. The two log lines are rendered by
structlog as on the box, and ``deploy/gcp/ops_logs.py`` reads them.

The first test ties three lists together: the texts of the Console, the codes of
``acb_llm.run_errors`` and the slugs of ``ops_logs.REFUSALS``.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import httpx
import openai
import pytest
import structlog
from acb_auth import console_resolve
from acb_common.settings import get_settings
from acb_llm import routed, run_errors
from agent_framework.exceptions import ChatClientException
from customer_console.lifecycle import STATES
from gateway.routes import v1_compat

ROOT = Path(__file__).resolve().parents[2]
CONSOLE_AUTH = ROOT / "apps/services/customer_console/customer_console/auth.py"

_spec = importlib.util.spec_from_file_location("ops_logs_6818", ROOT / "deploy/gcp/ops_logs.py")
assert _spec and _spec.loader
ops_logs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ops_logs)

MEMBER = "priya.nair@example.com"
ORG = "6f1c2b9e-4d1a-4c55-9f0e-1a2b3c4d5e6f"
RUN = "3f9c2a1b-77aa-4bbb-8ccc-dddddddddddd"
WORDS = "the salary of Priya is 4200"

#: Each cause: the status, the body of the Console, the code on the card, and
#: the slug that ``ops_logs`` prints.
CAUSES = [
    (403, {"detail": "this member holds no aroh seat; take one first"}, "no_seat", "app_unseated"),
    (403, {"detail": "organization is suspended"}, "org_suspended", "org_suspended"),
    (403, {"detail": "organization is cancelled"}, "org_suspended", "org_cancelled"),
    (403, {"detail": "no organization for this member"}, "no_org", "no_org"),
    (403, {"detail": {"reason": "run_ceiling_exceeded", "run_id": RUN}},
     "answer_cap", "run_ceiling_exceeded"),
    (403, {"detail": {"reason": "build_cap_exceeded"}}, "credit_cap", "build_cap_exceeded"),
    (402, {"detail": {"reason": "insufficient_credits"}}, "credits", "insufficient_credits"),
    # The key of the box is at fault. The log names it, and the card stays general.
    (403, {"detail": f"deployment key lacks the 'serve' capability {WORDS}"},
     "permission", "key_capability"),
    (403, {"detail": "a deployment key must send a PROVEN member; an unsigned X-CC-Member"},
     "permission", "member_unproven"),
    # Text that we do not know never reaches a line.
    (400, {"error": {"reason": "salary"}}, "model_refused", "other"),
    (403, {"detail": f"{MEMBER} of {ORG} is blocked"}, "permission", "other"),
    (400, {"detail": f"provider said: '{WORDS}' {MEMBER}"}, "model_refused", "other"),
    (400, {"detail": f"organization is suspended {WORDS}"}, "model_refused", "other"),
    (403, {"detail": {"reason": MEMBER}}, "permission", "other"),
]


class _Sink:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def msg(self, message: str) -> None:
        self.lines.append(message)

    info = warning = error = msg


@pytest.fixture(params=["console", "json"])
def lines(request, monkeypatch) -> list[str]:
    """The journal lines of the three loggers, in the two forms of the box."""
    sink = _Sink()
    renderer = (structlog.dev.ConsoleRenderer(colors=True) if request.param == "console"
                else structlog.processors.JSONRenderer())
    log = structlog.wrap_logger(sink, processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"), renderer,
    ])
    for module in (v1_compat, routed, run_errors):
        monkeypatch.setattr(module, "_log", log)
    return sink.lines


@pytest.fixture
def router(monkeypatch):
    """A Console that refuses each call with ``answer``."""
    answer: dict[str, Any] = {}

    def client(timeout: Any = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _r: httpx.Response(answer["status"], json=answer["body"])))

    monkeypatch.setenv("ROUTER_SERVING_ENABLED", "1")
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", "https://console.invalid")
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "_".join(["cc", "live", "a" * 8, "b" * 24]))
    get_settings.cache_clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", client)
    yield answer
    get_settings.cache_clear()


class _Request:
    def __init__(self, body: dict[str, Any], headers: dict[str, str]) -> None:
        self._body, self.headers = body, httpx.Headers(headers)

    async def json(self) -> dict[str, Any]:
        return self._body


async def _refused_chat(*, stream: bool, run_id: str | None = RUN,
                        model: str = "tier-balanced") -> ChatClientException:
    """One model call of a run: the SDK, the ``/v1`` handler, the Router."""
    async def door(request: httpx.Request) -> httpx.Response:
        got = await v1_compat._handle_chat_completions(
            _Request(json.loads(request.content), dict(request.headers)))
        return httpx.Response(got.status_code, content=got.body,
                              headers={"content-type": "application/json"})

    sdk = openai.AsyncOpenAI(
        api_key="local", base_url="http://gateway.invalid/v1", max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(door)))
    headers = {"X-CC-Member": MEMBER, **({"X-CC-Run": run_id} if run_id else {})}
    with pytest.raises(openai.APIStatusError) as exc:
        await sdk.chat.completions.create(
            model=model, messages=[{"role": "user", "content": WORDS}],
            stream=stream, extra_headers=headers)
    # The agent framework wraps the SDK error, so the member path does too.
    wrapped = ChatClientException("service failed", inner_exception=exc.value)
    wrapped.__cause__ = exc.value
    return wrapped


@pytest.mark.parametrize("stream", [True, False], ids=["streamed", "buffered"])
@pytest.mark.parametrize(("status", "body", "code", "slug"), CAUSES)
async def test_the_card_the_refusal_line_and_the_run_error_line_agree(
        router, lines, stream, status, body, code, slug) -> None:
    """Mutations: drop ``ref`` from ``_log_router_refusal``, log the body in
    place of ``known_refusal``, or drop a row of ``_REFUSAL_TEXTS`` -> red."""
    router.update(status=status, body=body)
    event = run_errors.run_error_event(await _refused_chat(stream=stream), run_id=RUN)

    assert (event["code"], event["ref"]) == (code, "3f9c2a1b")
    raw = "\n".join(lines)
    for private in (MEMBER, "priya", "Priya", ORG, "salary"):
        assert private not in raw

    kept = [k for k in map(ops_logs.parse, lines) if k]
    refusals = [k for k in kept if " acb_llm.router_refused " in k]
    errors = [k for k in kept if " run_error " in k]
    assert len(refusals) == len(errors) == 1
    assert f"refusal={slug}" in refusals[0].split()
    assert f"router_status={status}" in refusals[0].split()
    assert f"code={code}" in errors[0].split()
    for line in (refusals[0], errors[0]):
        assert f"ref={event['ref']}" in line.split()
    if stream:
        (relay,) = [k for k in kept if " v1.router_stream_refused " in k]
        assert {f"ref={event['ref']}", f"status={status}"} <= set(relay.split())
    # Nothing in the form of an address or of an id leaves the box.
    assert not re.search(r"@|[0-9a-f]{8}-[0-9a-f]{4}-", "\n".join(kept))


async def test_a_chosen_run_id_gives_one_safe_ref_on_each_line(router, lines) -> None:
    """A caller can choose ``req.run_id``. The lines still agree, and the ref
    holds no piece of the id."""
    router.update(status=403, body=CAUSES[0][1])
    event = run_errors.run_error_event(
        await _refused_chat(stream=True, run_id="facade01.jo"), run_id="facade01.jo")
    assert event["ref"] != "facade01"
    kept = [k for k in map(ops_logs.parse, lines) if k]
    assert len(kept) == 3
    assert all(f"ref={event['ref']}" in k.split() for k in kept)


async def test_no_run_id_writes_no_ref_and_a_model_name_never_shows(router, lines) -> None:
    """No run id: a ref made up here would find nothing. A caller also chooses
    the model name, so a name that is no tier becomes ``other``."""
    router.update(status=400, body={"detail": "unknown tier"})
    await _refused_chat(stream=True, run_id=None, model=MEMBER)
    raw = re.sub(r"\x1b\[[0-9;]*m", "", "\n".join(lines))
    assert "router_refused" in raw and "ref=" not in raw and '"ref"' not in raw
    assert MEMBER not in raw


# ── The three lists ─────────────────────────────────────────────────────────


def _console_403_texts() -> list[str]:
    """Each 403 text that ``_caller_for_member`` can raise, with its values."""
    tree = ast.parse(CONSOLE_AUTH.read_text(encoding="utf-8"))
    door = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef) and n.name == "_caller_for_member")
    closed = [s for s, caps in STATES.items() if not caps.can_use_ai]
    out: list[str] = []
    for call in ast.walk(door):
        if not (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "HTTPException"):
            continue
        args = {k.arg: k.value for k in call.keywords}
        if ast.literal_eval(args["status_code"]) != 403:
            continue
        source = compile(ast.Expression(args["detail"]), "auth.py", "eval")
        out += sorted({eval(source, {"app": "aroh", "org_status": s}) for s in closed})
    return out


def test_the_console_texts_the_codes_and_the_slugs_agree() -> None:
    """Mutation: reword one 403 of ``customer_console.auth._caller_for_member``,
    or drop its prefix from ``ops_logs.REFUSALS``, and this fails."""
    seen = {}
    for text in _console_403_texts():
        body = {"detail": text}
        err = openai.PermissionDeniedError(
            "x", response=httpx.Response(403, request=httpx.Request("POST", "http://x")), body=body)
        logged = run_errors.known_refusal(403, body)
        assert text.startswith(logged)
        seen[text] = (run_errors.classify_run_error(err), ops_logs.refusal_slug(logged))
        assert ops_logs.refusal_slug(logged) == ops_logs.refusal_slug(text)
    assert seen == {
        "no organization for this member": ("no_org", "no_org"),
        "organization is cancelled": ("org_suspended", "org_cancelled"),
        "organization is deleted": ("org_suspended", "org_deleted"),
        "organization is suspended": ("org_suspended", "org_suspended"),
        "this member holds no aroh seat; take one first": ("no_seat", "app_unseated"),
    }


def test_each_log_only_text_starts_a_real_403_of_the_console() -> None:
    """Mutation: reword the PROVEN text in ``customer_console.auth``, or add a
    text that the Console sends with another status, and this fails."""
    starts = []
    for call in ast.walk(ast.parse(CONSOLE_AUTH.read_text(encoding="utf-8"))):
        if not (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "HTTPException"):
            continue
        args = {k.arg: k.value for k in call.keywords}
        if getattr(args.get("status_code"), "value", None) != 403:
            continue
        detail = args.get("detail")
        first = detail.values[0] if isinstance(detail, ast.JoinedStr) else detail
        starts.append(str(getattr(first, "value", "")))
    for text in run_errors._LOG_ONLY_TEXTS:
        assert any(s.startswith(text) for s in starts), text
        assert ops_logs.refusal_slug(text) != "other"


def test_the_console_logs_the_no_organization_refusal_with_no_name() -> None:
    """The R8 suite ``test_router_deployment_arm.py`` runs the door. This one
    needs no database: the line stands right before its raise, its fields hold
    the key prefix only, and ``ops_logs`` lets the name leave."""
    src = CONSOLE_AUTH.read_text(encoding="utf-8")
    line = '_log.warning("deployment_key.no_organization", extra={"key_prefix": prefix})'
    assert src.count("deployment_key.no_organization") == 1
    after = src[src.index(line) + len(line):].lstrip()
    assert after.startswith('raise HTTPException(status_code=403, detail="no organization for this member")')
    assert ops_logs.parse("deployment_key.no_organization") == (
        "- console.warning name=deployment_key.no_organization")
