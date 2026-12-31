"""Task 7226: the ``mcp.call`` line of a local connector, and the ops read of it.

The ops log read of Aroh (``deploy/gcp/infra.sh logs``) printed no ``mcp.call`` line,
because ``mcp.call`` was not on the list of ``deploy/gcp/ops_logs.py``. The rules:

1. Each tool call prints one line: the tool, the outcome, the ms, the rows and
   "more". ``test_the_line_of_a_cut_answer_prints``.
2. A refusal prints its reason code. The code comes from the real sentence of the
   program. ``test_each_refusal_of_business_central_has_its_code``,
   ``test_each_refusal_of_tallyprime_has_its_code`` and
   ``test_each_fixed_sentence_of_the_program_has_its_code``.
3. No argument, no row text, no server name and no organization leaves the box.
   ``test_no_customer_text_leaves``.
4. The lists on the box and in the orchestrator stay equal, and hold each tool of
   the program. ``test_the_lists_of_the_box_match``.
5. The line and the daily count of task 7239 read the same call, and neither
   changes the reason of the other. ``test_the_line_and_the_daily_count_agree``.

The gate tests drive the real gate. Hermetic: no SQL runs here (R8 binds nothing).
"""
from __future__ import annotations

import ast
import contextlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "apps" / "connectors" / "tally_bridge"
GCP = ROOT / "deploy" / "gcp"
sys.path.insert(0, str(PROGRAM))
sys.path.insert(0, str(GCP))
# No .pyc file in deploy/gcp: the deploy fences read every file there as text.
_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
import ops_logs  # noqa: E402

sys.dont_write_bytecode = _bytecode

from acb_common.db import clear_tenant  # noqa: E402
from orchestrator import _connector_facts as facts  # noqa: E402
from orchestrator import _maf_mcp  # noqa: E402
from tally_bridge.bc.reader import errors as bc_errors  # noqa: E402
from tally_bridge.bc.tools.guard import bc_errors as bc_error_map  # noqa: E402
from tally_bridge.tools import base  # noqa: E402
from tally_bridge.tools.common import tally_errors  # noqa: E402

#: Text that a customer could put in an answer or an argument. SYNTHETIC.
PARTY = "SYNTHETIC Kay's Stores & Co"
DOCUMENT = "SYN-SO-10442"


@pytest.fixture(autouse=True)
def _clean():
    clear_tenant()
    structlog.contextvars.clear_contextvars()
    yield
    clear_tenant()
    structlog.contextvars.clear_contextvars()


def _text(body: dict[str, Any]) -> list[Any]:
    from agent_framework import Content

    return [Content.from_text(json.dumps(body, separators=(",", ":")))]


# ── The facts of an answer ──────────────────────────────────────────────────


@pytest.mark.parametrize(("body", "want"), [
    ({"rows": [{"number": DOCUMENT}], "count": 92, "more": True}, {"rows": 92, "more": True}),
    ({"rows": [], "count": 0, "more": False}, {"rows": 0, "more": False}),
    ({"entries": [], "row_count": 40, "truncated": True}, {"rows": 40, "more": True}),
    # Another type gives no fact, so no text can come out as one.
    ({"count": PARTY, "more": PARTY}, {}),
    ({"count": True, "more": 1}, {}),
    ({"count": -4}, {}),
    ({"count": 10**9 - 1}, {"rows": 10**9 - 1}),
    ({"count": 10**9}, {}),
    ({"net": "10.00"}, {}),
])
def test_the_facts_are_a_count_and_a_word(body: dict[str, Any], want: dict[str, Any]) -> None:
    assert facts.answer_facts(_text(body)) == want
    assert facts.answer_facts(json.dumps(body)) == want


@pytest.mark.parametrize("result", [None, "", "plain words", "{not json", "[1,2]", 7, [], [1, 2],
                                    '{"count": 3}' + " " * facts.ANSWER_CHARS_MAX])
def test_an_answer_of_another_shape_gives_no_fact(result: Any) -> None:
    assert facts.answer_facts(result) == {}


# ── The code of a refusal ───────────────────────────────────────────────────


def _said(work: Any) -> str:
    with pytest.raises(base.Refusal) as caught:
        work()
    return str(caught.value)


def _settings(*companies: str) -> Any:
    return SimpleNamespace(allowed_companies=companies, call_deadline_s=25.0,
                           bc_url="https://bc.example.test/BC")


def test_the_input_refusals_have_their_codes() -> None:
    """The sentences come from the program itself, never from a copy here."""
    got = {
        "range_too_long": _said(lambda: base.day_range("2026-01-01", "2026-12-28", 92)),
        "range_reversed": _said(lambda: base.day_range("2026-12-28", "2026-12-01", 92)),
        "bad_date": _said(lambda: base.day("28/12/2026", "from_date")),
        "text_too_long": _said(lambda: base.short("x" * 101)),
        "no_company_allowed": _said(lambda: base.pick_company(_settings(), None)),
        "company_not_named": _said(lambda: base.pick_company(_settings("A", PARTY), None)),
        "company_not_allowed": _said(lambda: base.pick_company(_settings("A"), PARTY)),
        "too_large": base.TOO_LARGE,
    }
    assert {want: facts.refusal_code(said) for want, said in got.items()} == {k: k for k in got}


def test_each_refusal_of_business_central_has_its_code() -> None:
    """Each error of the reader keeps the code that the program itself logs."""
    table = bc_error_map(_settings("A"), "bc_gl_entries")
    seen = set()
    for name in dir(bc_errors):
        kind = getattr(bc_errors, name)
        if not (isinstance(kind, type) and issubclass(kind, bc_errors.BcError)):
            continue
        exc = kind("")
        say = next(say for kinds, say in table.items() if isinstance(exc, kinds))
        code, sentence = say(exc)
        assert facts.refusal_code(sentence) == code, sentence
        seen.add(code)
    assert seen == set(bc_errors.CODES)


def test_each_refusal_of_tallyprime_has_its_code() -> None:
    """The same for the reader of TallyPrime, from its real map of errors."""
    seen = set()
    for kinds, say in tally_errors(_settings("A"), "ledger_statement", PARTY).items():
        for kind in kinds if isinstance(kinds, tuple) else (kinds,):
            code, sentence = say(kind("x"))
            assert facts.refusal_code(sentence) == code, sentence
            seen.add(code)
    assert seen == {"tally_down", "timeout", "not_found", "tally_refused", "unreadable"}


def _sentences() -> list[tuple[str, str]]:
    """Each ``Refusal(...)`` and ``refuse(...)`` of the program with a fixed start,
    each value in it as a sample. A new sentence with no rule fails the next test."""
    samples = {"field": "from_date", "len(found)": "3", "days": "120", "max_days": "92",
               "limit": "77", "wait": "9", "TEXT_LIMIT": "100",
               "LIST_LIMIT": "50", "FIND_LIMIT": "50", "len(out)": "21", "MAX_ACCOUNTS": "20",
               "words": "sales order"}
    consts = {"NONE_ALLOWED": base.NONE_ALLOWED, "TOO_LARGE": base.TOO_LARGE}
    from tally_bridge.bc.tools import server as bc_server

    consts["NEEDS_API"] = bc_server.NEEDS_API
    consts["BLANK"] = bc_server.BLANK
    out: list[tuple[str, str]] = []
    for path in sorted((PROGRAM / "tally_bridge").rglob("tools/*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("Refusal", "refuse", "InputError", "ToolError") and node.args):
                continue
            arg = node.args[0]
            where = f"{path.name}:{node.lineno}"
            if isinstance(arg, ast.Constant):
                out.append((where, str(arg.value)))
            elif isinstance(arg, ast.JoinedStr):
                parts = []
                for piece in arg.values:
                    if isinstance(piece, ast.Constant):
                        parts.append(str(piece.value))
                    else:
                        name = ast.unparse(piece.value)
                        parts.append(samples.get(name, "2026-04-01" if "iso" in name else PARTY))
                out.append((where, "".join(parts)))
            elif isinstance(arg, ast.Name) and arg.id.isupper():
                out.append((where, consts[arg.id]))  # a KeyError: add the new constant above
    return out


#: The start of each sentence that the program can send, and its code.
CODE_OF: tuple[tuple[str, str], ...] = (
    ("An input ", "bad_input"), ("Give ", "bad_input"), ("Check the", "bad_input"),
    ("That is 21 accounts", "bad_input"), ("Name the number of", "bad_input"),
    ("The type is", "bad_input"), ("With type gl", "bad_input"), ("The accounts input", "bad_input"),
    ("That cursor", "bad_input"), ("Set side", "bad_input"), ("That is not a Tally", "bad_input"),
    ("Write from_date", "bad_date"), ("The limit is 77", "bad_limit"), ("Keep ", "text_too_long"),
    ("The end date", "range_reversed"), ("The range is", "range_too_long"),
    ("No company is allowed", "no_company_allowed"), ("Name the company.", "company_not_named"),
    ("The company 'SYNTHETIC Kay's Stores & Co' is not allowed", "company_not_allowed"),
    ("The company 'SYNTHETIC Kay's Stores & Co' has no ledger", "not_found"),
    ("No voucher matches", "not_found"), ("Business Central has no sales order", "not_found"),
    ("Business Central has no company", "company_missing"),
    ("More than one sales order", "many_match"), ("3 vouchers have", "many_match"),
    ("This tool needs Business Central 17", "needs_bc_17"),
    ("The answer is too large", "too_large"), ("The bridge takes 77", "rate_limited"),
    ("The bridge failed", "bridge_failed"), ("The books of '", "before_books"),
    ("TallyPrime is not running, and the local copy", "copy_too_old"),
    ("TallyPrime is closed.", "tally_closed"),
)


def test_each_fixed_sentence_of_the_program_has_its_code() -> None:
    """A new sentence of the program needs a line in :data:`CODE_OF`."""
    found = _sentences()
    assert len(found) >= 20, found
    for where, said in found:
        want = [code for start, code in CODE_OF if said.startswith(start)]
        assert want == [facts.refusal_code(said)], (where, said)
    unused = [start for start, _code in CODE_OF if not any(said.startswith(start) for _w, said in found)]
    assert unused == []


@pytest.mark.parametrize("said", ["", None, f"No idea about {PARTY}", f"{PARTY}: The range is 120 days."])
def test_an_unknown_sentence_is_other(said: Any) -> None:
    assert facts.refusal_code(said) == facts.OTHER


# ── The line of the gate ────────────────────────────────────────────────────


def _gate(remote: str, *, link: bool = True) -> tuple[Any, Any]:
    from agent_framework import FunctionTool

    fn = FunctionTool(
        name=f"books_{remote}", func=lambda **_k: "ran", description="d",
        additional_properties={"_mcp_is_tool": True, "_mcp_remote_name": remote})
    server = SimpleNamespace(
        name="books", _functions=[fn],
        _ws8c_tool_meta={remote: _maf_mcp.ToolMeta(hints={"readOnlyHint": True}, description="")},
        **({_maf_mcp._LINK_KEY: True} if link else {}))
    return _maf_mcp.McpPermissionGate(tools=[server], member_present=True), server


async def _line(answer: Any, *, remote: str = "bc_sales_documents", link: bool = True,
                status: int | None = None) -> dict[str, Any]:
    """The ``mcp.call`` line of one call, through the real gate and the real wrap of
    ``call_tool``. *answer* is what the server gave, or the error that it raised. The
    status hook of the client saw *status* in the call."""
    gate, server = _gate(remote, link=link)
    codes: list[int] = []
    setattr(server, _maf_mcp._CODES_KEY, codes)
    ctx = SimpleNamespace(function=server._functions[0],
                          arguments={"customer": PARTY, "from_date": "2026-12-28"}, result=None)

    async def remote_call(_self: Any, _name: str, **_kwargs: Any) -> Any:
        if status is not None:
            codes.append(status)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    call_tool = _maf_mcp._noting_answer(remote_call)

    async def call_next() -> None:
        ctx.result = await call_tool(server, remote)

    # The gate may raise a timeout again, after the line.
    with structlog.testing.capture_logs() as logs, contextlib.suppress(TimeoutError):
        await gate.process(ctx, call_next)
    (line,) = [x for x in logs if x["event"] == "mcp.call"]
    return line


CUT = {"company": PARTY, "rows": [{"number": DOCUMENT, "customer_name": PARTY}], "count": 92, "more": True}


async def test_the_gate_logs_the_rows_and_the_more_word() -> None:
    line = await _line(_text(CUT))
    assert (line["outcome"], line["rows"], line["more"]) == ("ok", 92, True)
    assert "code" not in line
    assert PARTY not in repr(line) and DOCUMENT not in repr(line)


async def test_the_gate_logs_the_code_of_a_refusal() -> None:
    from agent_framework.exceptions import ToolExecutionException

    said = _said(lambda: base.day_range("2026-01-01", "2026-12-28", 92))
    line = await _line(ToolExecutionException(said))
    assert (line["outcome"], line["code"]) == ("error", "range_too_long")
    assert "rows" not in line and "more" not in line


@pytest.mark.parametrize("status", [None, 429])
async def test_a_call_with_no_answer_has_no_code(status: int | None) -> None:
    """Nothing came back, so the program refused nothing. With a 429 the gate answers
    the call itself. Without one it raises the timeout again."""
    line = await _line(TimeoutError("The range is 361 days. Ask for 92 days or less."), status=status)
    assert line["outcome"] == "timeout" and not {"rows", "more", "code"} & set(line)


async def test_the_facts_of_a_call_end_with_it() -> None:
    await _line(_text(CUT))
    assert _maf_mcp._ANSWER_FACTS.get() is None


async def test_a_fault_of_the_reader_never_fails_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_result: Any) -> dict[str, Any]:
        raise ValueError(PARTY)

    monkeypatch.setattr(_maf_mcp, "answer_facts", broken)
    line = await _line(_text(CUT))
    assert line["outcome"] == "ok" and not {"rows", "more"} & set(line)


def _refused(sentence: str) -> BaseException:
    from agent_framework.exceptions import ToolExecutionException

    return ToolExecutionException(sentence)


@pytest.mark.parametrize(("answer", "facts_of_line", "counted"), [
    (_text(CUT), {"rows": 92, "more": True}, "cut"),
    (_text({**CUT, "more": False}), {"rows": 92, "more": False}, "ok"),
    # A list that stopped at the limit of the model is a part, and a whole answer.
    (_text({**CUT, "cut_by": "limit"}), {"rows": 92, "more": True}, "ok"),
    (_refused("The range is 361 days. Ask for 92 days or less."),
     {"code": "range_too_long"}, "other_error"),
    (_refused("The bridge takes 60 calls a minute. Try again in 5 seconds."),
     {"code": "rate_limited"}, "busy"),
])
async def test_the_line_and_the_daily_count_agree(
        monkeypatch: pytest.MonkeyPatch, answer: Any, facts_of_line: dict[str, Any],
        counted: str) -> None:
    """The gate gives both from one call. The code of the line is no key of the
    count, and the kind of the count is no word of the line."""
    from acb_common import connector_health
    from acb_common.tenant_redis import organization_scope
    from acb_skills import egress

    keys: list[str] = []

    async def _count(_org: str, key: str) -> bool:
        keys.append(key)
        return True

    async def _marked(**_kwargs: Any) -> bool:
        return True

    async def _nothing(*_args: Any) -> None:
        return None

    monkeypatch.setattr(connector_health, "enabled", lambda _org: True)
    monkeypatch.setattr(connector_health, "count", _count)
    monkeypatch.setattr(egress, "mark_untrusted_answer", _marked)
    monkeypatch.setattr(_maf_mcp, "count_mcp_call", _nothing)
    monkeypatch.setattr(_maf_mcp, "note_server_answer", _nothing)
    with organization_scope("00000000-0000-0000-0000-0000000000a1"):
        line = await _line(answer)
    assert {k: line[k] for k in ("rows", "more", "code") if k in line} == facts_of_line
    assert not {"health", "answered", "no_call", "link", "failure"} & set(line)
    assert keys == [counted]


async def test_a_url_server_keeps_its_line_as_before() -> None:
    from agent_framework.exceptions import ToolExecutionException

    line = await _line(_text(CUT), link=False)
    assert not {"rows", "more", "code"} & set(line)
    # The same for a refusal: the sentences are those of our own program only.
    said = _said(lambda: base.day_range("2026-01-01", "2026-12-28", 92))
    line = await _line(ToolExecutionException(said), link=False)
    assert line["outcome"] == "error" and not {"rows", "more", "code"} & set(line)


def test_the_tool_of_a_run_takes_its_call_through_the_wrap() -> None:
    """The tests above wrap the call themselves. This one reads the real class."""
    tree = ast.parse(Path(_maf_mcp.__file__).read_text(encoding="utf-8"))
    (cls,) = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "RunScopedMCPTool"]
    calls = [ast.unparse(n.value) for n in cls.body if isinstance(n, ast.Assign)
             and ast.unparse(n.targets[0]) == "call_tool"]
    assert calls == ["_noting_answer(MCPStreamableHTTPTool.call_tool)"]


# ── The ops read on the box ─────────────────────────────────────────────────


def _console(line: dict[str, Any]) -> str:
    """The line as the console renderer of the gateway writes it."""
    fields = {k: v for k, v in line.items() if k != "log_level"}
    return structlog.dev.ConsoleRenderer(colors=True)(
        None, "info", {**fields, "level": "info", "timestamp": "2026-12-28T05:02:01Z"})


def _json(line: dict[str, Any]) -> str:
    fields = {k: v for k, v in line.items() if k != "log_level"}
    return json.dumps({**fields, "level": "info", "timestamp": "2026-12-28T05:02:01Z"})


def _fields(out: str | None) -> dict[str, str]:
    assert out is not None and out.split()[:2] == ["2026-12-28T05:02:01Z", "mcp.call"], out
    return dict(p.split("=", 1) for p in out.split()[2:])


@pytest.mark.parametrize("render", [_console, _json])
async def test_the_line_of_a_cut_answer_prints(render: Any) -> None:
    got = _fields(ops_logs.parse(render(await _line(_text(CUT)))))
    ms = got.pop("ms")
    assert ms.isdigit()
    assert got == {"tool": "bc_sales_documents", "outcome": "ok", "rows": "92", "more": "yes",
                   "kind": "mcp", "source": "chat"}


@pytest.mark.parametrize("render", [_console, _json])
async def test_the_line_of_a_whole_answer_prints_no(render: Any) -> None:
    got = _fields(ops_logs.parse(render(await _line(_text({**CUT, "more": False})))))
    assert (got["rows"], got["more"]) == ("92", "no")


@pytest.mark.parametrize("render", [_console, _json])
async def test_the_line_of_a_refusal_prints_its_code(render: Any) -> None:
    from agent_framework.exceptions import ToolExecutionException

    said = _said(lambda: base.day_range("2026-01-01", "2026-12-28", 92))
    got = _fields(ops_logs.parse(render(await _line(ToolExecutionException(said)))))
    assert (got["outcome"], got["code"]) == ("error", "range_too_long")


@pytest.mark.parametrize("render", [_console, _json])
def test_no_customer_text_leaves(render: Any) -> None:
    """Each field with a hostile value: only the fixed words leave."""
    line = {"event": "mcp.call", "server": "kays-books", "tool": "kays_secret_tool", "outcome": PARTY,
            "ms": "12x", "rows": DOCUMENT, "more": PARTY, "code": "kays_stores", "kind": "kays",
            "source": "kays", "status": 9876543210, "org": "11111111-1111-1111-1111-111111111111",
            "run_id": "r-9", "user": "jo@x.example", "failure": "kays", "read_only": True,
            "arguments": DOCUMENT, "agent": "kays", "model": "kays"}
    assert _fields(ops_logs.parse(render(line))) == {"tool": "other", "code": "other"}


def test_the_lists_of_the_box_match() -> None:
    """``ops_logs.py`` runs with no import, so it holds copies. Each tool of the
    program is on the list, so a new tool with no entry fails here."""
    assert ops_logs.MCP_CODES == facts.REFUSAL_CODES
    named = set()
    for path in (PROGRAM / "tally_bridge").rglob("tools/*.py"):
        text = path.read_text(encoding="utf-8")
        named |= set(re.findall(r"@mcp\.tool\(\s*name=\"([a-z_]+)\"", text))
    assert len(named) >= 19
    assert named <= ops_logs.MCP_TOOLS, named - ops_logs.MCP_TOOLS
    assert set(_maf_mcp.MCP_CALL_OUTCOMES) == set(ops_logs.MCP_CALL_FIELDS["outcome"].pattern.split("|"))
    assert set(_maf_mcp.MCP_CALL_KINDS) == set(ops_logs.MCP_CALL_FIELDS["kind"].pattern.split("|"))


def test_a_code_outside_the_list_logs_other() -> None:
    with structlog.testing.capture_logs() as logs:
        _maf_mcp.log_mcp_call(server="s", tool="t", outcome="error", read_only=True, ms=1, code=PARTY)
    assert [x["code"] for x in logs if x["event"] == "mcp.call"] == ["other"]
