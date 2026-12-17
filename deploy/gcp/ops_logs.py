"""The log filter of the Aroh ops agent, command `logs` (AROH-OPS, task 6365).

aroh-ops-agent.sh pipes ``journalctl -u UNIT --since @T -o cat`` into
``python3 -I ops_logs.py MAX_LINES`` and sends the output, through redact(),
to serial port 2. Project VIEWERS read that port, so this filter keeps only:

- a line whose event is on EVENTS (the events that the Metorite eval parsed,
  so the two products compare line for line), and of that line
- each field with a number as its value, and
- the fields of TEXT_FIELDS, when the value is a short plain word.

Every other line and field goes: no message text, no prompt, no address, no
id of a person or an organization. A line is printed as
``<time> <event> k=v k=v``. The last line is ``AROH-LOGS-SUMMARY read=N kept=N``.

The gateway logs through structlog, as console text with colour codes
(``2026-12-17T01:00:00Z [info     ] agent.run_timing  ms=812 tools=3``) or as
JSON (``LOG_FORMAT=json``). The filter reads both.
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
})
# Text fields that the order names (task 6362 comment f8414acd), plus the
# route words. The value must be a short plain word, or the field goes.
TEXT_FIELDS = frozenset({"agent", "tier", "request", "model", "turn_kind", "route", "kind"})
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


def _pairs(key: str, value: object) -> list[str]:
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
        for k, v in BRACKET.findall(rest):
            try:
                fields.append((k, ast.literal_eval(v)))
            except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                pass
        rest = BRACKET.sub(" ", rest)
        fields += [(k, v) for k, v in PAIR.findall(rest)]
    if not isinstance(event, str) or event not in EVENTS:
        return None
    ts = ts.replace(" ", "T", 1) if isinstance(ts, str) else ts
    ts = ts if isinstance(ts, str) and re.fullmatch(r"[0-9T:.,+Z-]{8,40}", ts) else "-"
    kept = [p for k, v in fields for p in _pairs(k, v)]
    return " ".join([ts, event, *kept])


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
