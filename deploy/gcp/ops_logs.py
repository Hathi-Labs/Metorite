"""The log filter of the Aroh ops agent, command `logs` (AROH-OPS, task 6365).

aroh-ops-agent.sh pipes ``journalctl -u UNIT --since @T -o cat`` into
``python3 -I ops_logs.py MAX_LINES`` and sends the output, through redact(),
to serial port 2. Project VIEWERS read that port, so this filter keeps only:

- a line whose event is on EVENTS (the events that the Metorite eval parsed,
  so the two products compare line for line), and of that line
- each field with a number as its value,
- the fields of TEXT_FIELDS, when the value is a short plain word, and
- the short reference of a refused chat (`ref`, see REF_EVENTS), and
- the fixed words of one tool call of a connected system (`mcp.call`, see
  MCP_CALL_FIELDS).

Every other line and field goes: no message text, no prompt, no address, no
id of a person or an organization. A line is printed as
``<time> <event> k=v k=v``. The last line is ``AROH-LOGS-SUMMARY read=N kept=N``.

The gateway logs through structlog, as console text with colour codes
(``2026-12-17T01:00:00Z [info     ] agent.run_timing  ms=812 tools=3``) or as
JSON (``LOG_FORMAT=json``). The filter reads both. The run line of a My Day
feed provider comes through stdlib logging as the message alone, with no time
and no level (``shell.feed provider answered provider=email_followups
outcome=ok elapsed_ms=812``). FEED_RUN reads that form (task 6420).
Fence: tests/unit/test_aroh_release_agent.py.
"""

from __future__ import annotations

import ast
import json
import re
import sys

EVENTS = frozenset({
    "agent.stream_run_start", "executor.setup_steps_ms", "mcp.schema_budget", "mcp.attached",
    "ai_route.chosen", "ai_route.turn_kind", "tool_result.size", "agent.run_timing",
    "native_session.saved", "decide.decided", "decide.unavailable", "db.background_slot_timeout",
    # Task 6395: why a chat run failed. `run_error` names the code that the
    # member saw (`permission` is "Not allowed") and the class that failed.
    # `acb_llm.router_refused` names the status of a Router refusal, and its
    # free text becomes one fixed slug, `refusal` (see REFUSALS).
    "run_error", "acb_llm.router_refused",
    # The gateway's /v1 relay to the Router: the status of each call, timed.
    "v1.router_stream_refused", "v1.router_stream_served", "v1.router_served",
    "v1.router_unavailable",
    # Task 6367: the limits of one chat answer. Only the counts, the depth,
    # the USD and the agent word leave. The chain and the target go.
    "chat.handoff_refused", "chat.step_limit_reached", "chat.spend_limit_reached",
    "chat.spend_unpriced",
    # Task 6395: the gateway's best-effort member mirror onto the Console. A
    # refusal there leaves the person with no Console membership, and then
    # every Router call for them answers 403. Only the status number stays.
    "member_invite_console_refused", "member_invite_console_status_mismatch",
    "member_invite_console_unavailable", "member_invite_console_failed",
    "member_remove_console_refused", "member_remove_console_unavailable",
    "member_remove_console_failed", "member_remove_console_owner_transferred",
    # Task 6441: the street map file line of the gateway start (MAPS-1a D6). The
    # state, the size and the sha256 leave. The path is not one plain word, so it
    # goes; the AROH-STREET-MAP line of the release names it.
    "maps.street_map.file", "maps.street_map.missing",
    # Task 7226: one line for each tool call of a connected system. Only the
    # fields of MCP_CALL_FIELDS leave. The server name, the org and the run go.
    "mcp.call",
    # Task 6733: where a completed sign-in landed. Only the three fixed words of
    # SIGNIN_FIELDS leave. The line also binds the address (`user`), and it goes.
    "signin.landed",
})
# Text fields that the order names (task 6362 comment f8414acd), plus the
# route words. The value must be a short plain word, or the field goes.
TEXT_FIELDS = frozenset({
    "agent", "tier", "request", "model", "turn_kind", "route", "kind",
    # Task 6395: the run error code, the class name, the step, the Router tier,
    # and the slug that REFUSALS makes. Each must still be one plain word.
    "code", "error_type", "where", "router_tier", "refusal",
    # Task 6441: the state word and the sha256 of the street map file line.
    "state", "sha256",
})
# Task 6395: the free text of a Router refusal (`router_detail`) never leaves
# the VM. Only the slug of the first prefix that matches leaves, else `other`.
# The prefixes are the fixed refusals of customer_console/auth.py and main.py.
REFUSALS = (
    ("this member holds no ", "app_unseated"),
    ("a deployment key must send a PROVEN member", "member_unproven"),
    ("a deployment key must send X-CC-Member", "member_missing"),
    ("no organization for this member", "no_org"),
    ("deployment key lacks", "key_capability"),
    ("Forbidden", "forbidden"),
    # Task 6395: the Console's member and seat admin doors, as the gateway's
    # member_*_console_refused warning carries them in `body`.
    ("the acting member is not an admin on this deployment", "actor_not_on_deployment"),
    ("the acting member is not an active admin", "actor_not_active"),
    ("the acting member belongs to more than one organization", "actor_many_orgs"),
)
# Task 6408: why the gateway's /v1 door could not reach the Router. The
# `error` text of ANY kept event (v1.router_unavailable and the
# member_*_console_unavailable/_failed warnings) leaves only as one of these
# fixed slugs (error_kind=...). Any other text leaves nothing.
ROUTER_ERRORS = (
    ("unwired", "unwired"),
    ("this box presents a deployment key, which needs the acting member", "member_missing"),
    ("this box presents a deployment key, and the acting member is not proven", "member_unproven"),
    ("stream_empty", "stream_empty"),
    ("stream_never_opened", "stream_never_opened"),
)
# Task 6818: the short reference that a refused chat card shows. The gateway
# writes it on these events (acb_llm.run_errors.run_ref). It leaves only when the
# whole value is 8 lowercase hex characters, so no address, no org id and no
# other number can leave as a ref. On each other event it goes.
REF_EVENTS = frozenset({"run_error", "acb_llm.router_refused", "v1.router_stream_refused"})
REF = re.compile(r"[0-9a-f]{8}")
# Task 6733: the words of a `signin.landed` line (gateway/routes/signin.py `_land`).
# Each is a constant of acb_auth (landing.py, console_resolve.py): lower-case
# words with a hyphen, or the code of an error page. `source` leaves on no
# other event.
SIGNIN_FIELDS = {
    "case": re.compile(r"[a-z]{1,16}(-[a-z]{1,16}){0,2}"),
    "source": re.compile(r"[a-z]{1,16}(-[a-z]{1,16}){0,3}"),
    "code": re.compile(r"[A-Z][A-Za-z]{1,39}"),
}
# Task 7226: the tools of the local connector program (TallyPrime, Business
# Central). Metorite wrote each name, so it leaves. The tool of any other
# server has a name that its owner chose, so it leaves as `other`. Fence:
# tests/unit/test_connector_call_facts.py reads the names from the program.
MCP_TOOLS = frozenset({
    "bc_balance_at_date", "bc_companies", "bc_customer_ledger", "bc_customers", "bc_gl_entries",
    "bc_items", "bc_sales_documents", "bc_vendor_documents", "bc_vendor_ledger", "bc_vendors",
    "bc_document_lines", "bc_totals",
    "find_ledgers", "get_voucher", "ledger_statement", "list_vouchers", "outstanding",
    "profit_and_loss", "status", "stock_summary", "trial_balance",
})
# Task 7226: why a tool of that program refused. The same codes as
# orchestrator/_connector_facts.py REFUSAL_CODES (same fence).
MCP_CODES = frozenset({
    "bad_date", "bad_input", "bad_limit", "bc_auth", "bc_busy", "bc_down", "bc_forbidden",
    "bc_not_found", "bc_page_missing", "bc_service_off", "bc_timeout", "bc_tls", "bc_unreadable",
    "before_books", "bridge_failed", "company_missing", "company_not_allowed", "company_not_named",
    "copy_too_old", "many_match", "needs_bc_17", "no_company_allowed", "not_found", "other", "range_reversed",
    "range_too_long", "rate_limited", "tally_closed", "tally_down", "tally_refused",
    "text_too_long", "timeout", "too_large", "unreadable",
})
# Task 7226: the fields of an `mcp.call` line (_maf_mcp.py log_mcp_call), each
# with the only form its value may have. A field that is not here goes, and so
# does a value of another form.
MCP_CALL_FIELDS = {
    "outcome": re.compile(r"ok|error|timeout|refused|card_approved|card_denied|card_refused|stopped"),
    "kind": re.compile(r"mcp|api"),
    "source": re.compile(r"chat|job"),
    "ms": re.compile(r"[0-9]{1,9}"),
    "rows": re.compile(r"[0-9]{1,9}"),
    "status": re.compile(r"[1-5][0-9]{2}"),
}
HTTP_ERROR = re.compile(r"HTTP ([1-5][0-9]{2})$")
# Task 6420: the run line of a My Day feed provider (needs.py `_log_run`).
# The gateway writes it through stdlib logging, so the journal holds the
# message alone. The line must be the fixed words, then only plain k=v pairs.
# Any other text stops the match, and the line goes. It leaves as
# `- shell.feed run=<slug> provider=<source id> ... elapsed_ms=N`.
FEED_RUN = re.compile(
    r"^(shell\.feed) provider (answered|timed out|failed|passed the ceiling)"
    r"((?: [a-z_]{1,40}=[A-Za-z0-9_.]{1,80})*)$"
)
FEED_RUN_SLUGS = {
    "answered": "answered", "timed out": "timed_out", "failed": "failed",
    "passed the ceiling": "passed_ceiling",
}
# The gated sources of MY_DAY_PROVIDERS (needs.py, `gated=True`). Only a run
# line of one of these leaves, so the ungated calendar line, which runs on
# each poll, does not fill the line cap. A line whose provider is not here
# goes whole. Fence: tests/unit/test_aroh_my_day_followups.py keeps this set
# equal to the gated sources of needs.REGISTRY.
FEED_SOURCES = frozenset({
    "agent_questions", "chat", "crm", "decisions", "email_followups",
    "email_notify", "idle_work", "knowledge", "org_usage", "people", "studio_late", "tasks_followups",
})
# The other fields of a feed run line that leave, each with the only form its
# value may have. A field that is not here, or a value of another form, goes.
# No form can hold an address or an org id.
FEED_RUN_FIELDS = {
    "outcome": re.compile(r"ok|absent"),
    "started": re.compile(r"yes|no"),
    "elapsed_ms": re.compile(r"[0-9]{1,9}"),
}
# The `error` of a failed run is the class name of the error (needs.py
# `_attempt`). It leaves as `error_type`, as in `run_error`, only in the form
# of a class name. Any other text goes.
FEED_RUN_ERROR = re.compile(r"[A-Z][A-Za-z0-9]{0,63}")


def error_kind(value: object) -> str | None:
    """The fixed slug of a gateway Router error text, or None. Never the text."""
    if not isinstance(value, str):
        return None
    text = value.replace("\\'", "'").replace('\\"', '"').strip().strip("'\"")
    for prefix, slug in ROUTER_ERRORS:
        if text.startswith(prefix):
            return slug
    m = HTTP_ERROR.match(text)
    if m:
        return "http_" + m.group(1)
    return None


# The body of a Console refusal is a dict text: {'detail': '<text>'}.
DETAIL = re.compile(r"""^\{\s*['"]detail['"]\s*:\s*['"]([^'"]{1,200})""")
ORG_STATE = re.compile(r"organization is ([a-z_]{1,20})(?:$|;)")
REASON = re.compile(r"""['"]reason['"]\s*:\s*['"]([a-z_]{1,40})['"]""")
# Task 6395: a uvicorn access line of the Console Router door, such as
# `INFO:     127.0.0.1:5012 - "POST /v1/chat/completions HTTP/1.1" 403 Forbidden`.
# It becomes `- http.status method=POST path=/v1/chat/completions status=403`.
# The address goes. Only the fixed Router doors of customer_console/main.py,
# and the fixed member and seat admin doors (task 6395), leave, so no name or
# id in a path can leave.
ACCESS = re.compile(
    r'"(POST) (/v1/(?:chat/completions|audio/transcriptions|images/generations|audio/speech|embeddings|decide)'
    r'|/registry/(?:members|members/remove|seats))'
    r' HTTP/[0-9.]+" ([1-5][0-9]{2})(?:\s|$)'
)
# Task 6395: the Console Router logs a refusal through stdlib logging with no
# handler, so journald holds only the bare name, with no time and no field.
# Only these fixed names leave, as `- console.warning name=<name>`.
CONSOLE_WARNINGS = frozenset({
    "deployment_key.app_unseated", "deployment_key.member_unproven",
    "deployment_key.capability_refused", "router.run_ceiling_tripped",
    # Task 6818: the Router found no organization for the member.
    "deployment_key.no_organization", "router.build_cap_tripped", "router.refusal_slug_unknown",
    "console.refusal_audit_failed",
})
# The console form quotes a value with a space: error='a b; model=x'. Each
# quoted value is cut out whole, escapes included, BEFORE PAIR runs, so no
# k=v inside free text becomes a field (task 6395 review). A quote that does
# not close ends the line: the rest goes.
QUOTED = re.compile(
    r"""([A-Za-z_][A-Za-z0-9_]{0,63})=('(?:[^'\\\n]|\\.){0,4000}'|"(?:[^"\\\n]|\\.){0,4000}")"""
)
OPEN_QUOTE = re.compile(r"""=['"]""")
# Fields that list names a tenant may choose (an MCP server, a tool). Only
# their count leaves the VM, plus the sum of a name -> number dict (task 6366).
COUNT_FIELDS = frozenset({"servers", "tools", "always_confirm", "read_only_key"})
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,79}")
NUMBER = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,6})?")
# A field that names a person, an organization or a session goes, even with a
# number as its value.
DROP = re.compile(r"(^|_)(id|ids|user|users|email|org|organization|tenant|member|session|thread|name)$")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
CONSOLE = re.compile(r"^(\S+(?: [0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.,][0-9]+)?)?)\s+\[\s*[a-z]+\s*\]\s+(\S+)\s*(.*)$")
PAIR = re.compile(r"([A-Za-z_][A-Za-z0-9_]{0,63})=(\S+)")
# A dict or a list value of the console form, such as servers={'gmail': 812}.
BRACKET = re.compile(r"([A-Za-z_][A-Za-z0-9_]{0,63})=(\{[^{}]{0,2000}\}|\[[^\[\]]{0,2000}\])")


def refusal_slug(detail: object, *, reason: bool = True) -> str:
    """The fixed slug of a Router refusal text. Never the text itself.

    *reason* False skips the free `reason` key (task 6395): a Console body
    leaves only as a listed prefix, an org state or `other`.
    """
    if not isinstance(detail, str):
        return "other"
    # The console renderer escapes a quote inside a quoted value (\' or \").
    text = detail.replace("\\'", "'").replace('\\"', '"').strip().strip("'\"")
    if not text:
        return "none"
    m = DETAIL.match(text)
    if m:
        text = m.group(1).strip()
    for prefix, slug in REFUSALS:
        if text.startswith(prefix):
            return slug
    m = ORG_STATE.match(text)
    if m:
        return "org_" + m.group(1)
    m = REASON.search(text) if reason else None
    if m:
        return m.group(1)
    return "other"


def _num(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _count(key: str, value: object) -> list[str]:
    """A name list or a name -> number dict becomes KEY_n (and KEY_sum).
    A plain number stays: it is already a count."""
    if _num(value):
        return [f"{key}={value}"]
    if isinstance(value, str) and NUMBER.fullmatch(value.strip("'\"")):
        return [f"{key}={value.strip(chr(39) + chr(34))}"]
    if isinstance(value, dict):
        out = [f"{key}_n={len(value)}"]
        nums = [v for v in value.values() if _num(v)]
        if nums and len(nums) == len(value):
            out.append(f"{key}_sum={sum(nums):g}")
        return out
    if isinstance(value, list):
        return [f"{key}_n={len(value)}"]
    if isinstance(value, str):
        value = value.strip("'\"")
        return [f"{key}_n={len([p for p in value.split(',') if p])}"]
    return []


def _mcp_call(key: str, value: object) -> list[str]:
    """One field of an `mcp.call` line (task 7226), or nothing."""
    text = str(value).strip("'\"") if isinstance(value, (str, int, bool)) else ""
    if key == "tool":
        return [f"tool={text if text in MCP_TOOLS else 'other'}"]
    if key == "code":
        return [f"code={text if text in MCP_CODES else 'other'}"]
    if key == "more":
        word = {"true": "yes", "false": "no"}.get(text.lower())
        return [f"more={word}"] if word else []
    form = MCP_CALL_FIELDS.get(key)
    return [f"{key}={text}"] if form is not None and form.fullmatch(text) else []


def _pairs(key: str, value: object, event: str = "") -> list[str]:
    if event == "mcp.call":
        return _mcp_call(key, value)
    if key == "ref":
        ok = (event in REF_EVENTS and isinstance(value, (str, int))
              and REF.fullmatch(str(value)))
        return [f"ref={value}"] if ok else []
    if event == "signin.landed":
        form = SIGNIN_FIELDS.get(key)
        ok = form is not None and isinstance(value, str) and form.fullmatch(value) and value != "None"
        return [f"{key}={value}"] if ok else []
    if key == "refusal":
        return []  # only REFUSALS makes this field
    if key == "router_detail":
        return [f"refusal={refusal_slug(value)}"]
    if key == "error_kind":
        return []  # only ROUTER_ERRORS makes this field
    if key == "error":
        # Task 6408: a gateway Router error leaves as a fixed slug, or not at all.
        kind = error_kind(value)
        return [] if kind is None else [f"error_kind={kind}"]
    if key == "body":
        # Task 6395: `body` is the Console's answer in the gateway's member
        # mirror warnings. Only a listed slug leaves, never the text.
        return [f"refusal={refusal_slug(value, reason=False)}"]
    if DROP.search(key):
        return []
    if key in COUNT_FIELDS:
        return _count(key, value)
    kept = _keep(key, value)
    return [] if kept is None else [f"{key}={kept}"]


def _keep(key: str, value: object) -> str | None:
    if DROP.search(key):
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        value = str(value)
    if isinstance(value, dict):
        # A dict keeps no names: its count and, when all numbers, its sum.
        nums = [v for v in value.values() if _num(v)]
        if value and len(nums) == len(value):
            return f"n:{len(value)},sum:{sum(nums):g}"
        return None
    if isinstance(value, list):
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
            return ",".join(str(v) for v in value) if value else None
        if key in TEXT_FIELDS and all(isinstance(v, str) and WORD.fullmatch(v) for v in value):
            return ",".join(value) if value else None
        return None
    if not isinstance(value, str):
        return None
    value = value.strip("'\"")
    if NUMBER.fullmatch(value):
        return value
    if key in TEXT_FIELDS and WORD.fullmatch(value):
        return value
    return None


def parse(line: str) -> str | None:
    """One journal line in, one kept line out (or None)."""
    line = ANSI.sub("", line).strip()
    if not line:
        return None
    if line in CONSOLE_WARNINGS:
        return f"- console.warning name={line}"
    m = FEED_RUN.match(line)
    if m:
        return _feed_run(m)
    m = ACCESS.search(line)
    if m and not line.startswith("{") and not CONSOLE.match(line):
        return f"- http.status method={m.group(1)} path={m.group(2)} status={m.group(3)}"
    fields: list[tuple[str, object]]
    if line.startswith("{"):
        try:
            d = json.loads(line)
        except ValueError:
            return None
        if not isinstance(d, dict):
            return None
        event, ts = d.get("event"), d.get("timestamp", "-")
        fields = [(k, v) for k, v in d.items() if k not in ("event", "timestamp", "level")]
    else:
        m = CONSOLE.match(line)
        if not m:
            return None
        ts, event, rest = m.group(1), m.group(2), m.group(3)
        fields = []
        # Quoted free text goes first, so no list, dict or k=v inside it is
        # read as a field (task 6395 review).
        for k, v in QUOTED.findall(rest):
            fields.append((k, v[1:-1]))
        rest = QUOTED.sub(" ", rest)
        cut = OPEN_QUOTE.search(rest)
        if cut:
            rest = rest[:cut.start()]
        for bm in BRACKET.finditer(rest):
            try:
                fields.append((bm.group(1), ast.literal_eval(bm.group(2))))
            except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                # A value that does not parse may be split text: the rest goes.
                rest = rest[:bm.start()]
                break
        rest = BRACKET.sub(" ", rest)
        fields += [(k, v) for k, v in PAIR.findall(rest)]
    if not isinstance(event, str) or event not in EVENTS:
        return None
    ts = ts.replace(" ", "T", 1) if isinstance(ts, str) else ts
    ts = ts if isinstance(ts, str) and re.fullmatch(r"[0-9T:.,+Z-]{8,40}", ts) else "-"
    kept = [p for k, v in fields for p in _pairs(k, v, event)]
    return " ".join([ts, event, *kept])


def _feed_run(m: re.Match[str]) -> str | None:
    """The kept form of one feed provider run line (task 6420), or None. The
    line leaves only when its provider is one of FEED_SOURCES. Then only the
    fields of FEED_RUN_FIELDS leave, each in its own form, plus the class
    name of an error. Every other field goes."""
    pairs = PAIR.findall(m.group(3))
    providers = [v for k, v in pairs if k == "provider"]
    if len(providers) != 1 or providers[0] not in FEED_SOURCES:
        return None
    kept = [f"run={FEED_RUN_SLUGS[m.group(2)]}", f"provider={providers[0]}"]
    for k, v in pairs:
        if k == "provider":
            continue
        if k == "error":
            if FEED_RUN_ERROR.fullmatch(v):
                kept.append(f"error_type={v}")
            continue
        form = FEED_RUN_FIELDS.get(k)
        if form is not None and form.fullmatch(v):
            kept.append(f"{k}={v}")
    return " ".join(["-", m.group(1), *kept])


def main() -> int:
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    read = kept = 0
    for raw in sys.stdin:
        read += 1
        out = parse(raw)
        if out is None:
            continue
        kept += 1
        if kept <= limit:
            sys.stdout.write(out + "\n")
    print(f"AROH-LOGS-SUMMARY read={read} kept={kept} printed={min(kept, limit)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
