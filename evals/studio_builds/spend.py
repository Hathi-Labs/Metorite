"""The real model spend of a Studio build round, from the spend log of the local model router.

``dev_up.sh --model`` starts the router (``scripts/dev_up/run_model_router.py``). The router
writes one JSON line for each model call to ``<stack>/.dev_up/model-spend.jsonl``: the time,
the model, the tokens and the price that LiteLLM gave, if any. Every call of the stack goes
through the router: Mira, its helpers and the screen check. So this count is the bill, not a
count that the harness keeps (the 2026-11-15 pilot counted 1.5 times too little that way).

    uv run python evals/studio_builds/spend.py <log> [--since ISO] [--until ISO] [--budget-usd N]
    uv run python evals/studio_builds/spend.py <log> --since ISO --budget-usd N --watch <stop file>

The price of a call is the LiteLLM price when it is above 0. Else it is the rate of
``orchestrator.answer_limits._FALLBACK_RATES``, the one rate table of the repo. A model with
neither is priced at the highest input, output and cache-read rate of that table, the same
ceiling that the router's budget cap uses, and the line counts as unpriced. A run never reads
an unknown price as 0.

Exit 0: under the budget. Exit 3: at or over the budget. ``--watch`` checks every 20 s and
writes the stop file when the total reaches the budget (``build.cjs`` then presses Stop).
``--end-file`` ends the watcher when run.sh makes that file at its exit, because a kill of the
shell around ``uv run`` can leave the Python process alive on Windows.
Fence: tests/unit/test_studio_builds_eval.py.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


def ceiling_of(rates: dict[str, tuple[float, float, float]]) -> tuple[float, float, float]:
    """The highest input, output and cache-read rate of the table: the price of a call that
    no table prices. scripts/dev_up/run_model_router.py counts its cap the same way."""
    return (max(r[0] for r in rates.values()), max(r[1] for r in rates.values()),
            max(r[2] for r in rates.values()))


#: The file of the one rate table. It is READ, never imported: the import of the orchestrator
#: takes about 50 s on the Windows PC and opens a database connection.
RATES_FILE = Path(__file__).resolve().parents[2] / "apps/services/orchestrator/orchestrator/answer_limits.py"


def _rates() -> dict[str, tuple[float, float, float]]:
    """``_FALLBACK_RATES`` of answer_limits.py, read from its source with ``ast``."""
    import ast

    tree = ast.parse(RATES_FILE.read_text(encoding="utf-8"))
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else (
            node.targets[0] if isinstance(node, ast.Assign) and len(node.targets) == 1 else None)
        if isinstance(target, ast.Name) and target.id == "_FALLBACK_RATES" and node.value is not None:
            return {str(k): tuple(v) for k, v in ast.literal_eval(node.value).items()}
    raise RuntimeError(f"no _FALLBACK_RATES in {RATES_FILE}: the spend count cannot price a call")


@dataclass
class Spend:
    calls: int = 0
    failed: int = 0
    prompt: int = 0
    cached: int = 0
    completion: int = 0
    usd: float = 0.0
    unpriced: int = 0
    by_model: dict[str, float] = field(default_factory=dict)

    def line(self) -> str:
        models = ", ".join(f"{m} {v:.4f}" for m, v in sorted(self.by_model.items()))
        return (f"USD {self.usd:.4f} over {self.calls} calls ({self.failed} failed): "
                f"{self.prompt} input ({self.cached} cached), {self.completion} output. "
                f"Unpriced calls: {self.unpriced}. By model: {models or 'none'}")


def _when(text: str) -> datetime:
    t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def price(row: dict, rates: dict[str, tuple[float, float, float]]) -> tuple[float, bool]:
    """The USD of one log line, and whether a rate was known for it."""
    prompt = int(row.get("prompt_tokens") or 0)
    completion = int(row.get("completion_tokens") or 0)
    cached = max(0, min(int(row.get("cached_tokens") or 0), prompt))
    given = row.get("cost_usd")
    if isinstance(given, (int, float)) and given > 0:
        return float(given), True
    name = str(row.get("model") or "").rsplit("/", 1)[-1].strip().lower()
    known = name in rates
    rate_in, rate_out, rate_cached = rates[name] if known else ceiling_of(rates)
    return (prompt - cached) * rate_in + cached * rate_cached + completion * rate_out, known


def total(log: Path, since: datetime | None = None, until: datetime | None = None,
          rates: dict[str, tuple[float, float, float]] | None = None) -> Spend:
    """The spend of the log lines from *since* (inclusive) to *until* (exclusive)."""
    rates = rates if rates is not None else _rates()
    out = Spend()
    if not log.is_file():
        return out
    for raw in log.read_text(encoding="utf-8", errors="replace").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
            at = _when(str(row["at"]))
        except (ValueError, KeyError, TypeError):
            continue
        if (since and at < since) or (until and at >= until):
            continue
        usd, known = price(row, rates)
        out.calls += 1
        out.failed += 0 if row.get("ok", True) else 1
        out.prompt += int(row.get("prompt_tokens") or 0)
        out.cached += int(row.get("cached_tokens") or 0)
        out.completion += int(row.get("completion_tokens") or 0)
        out.usd += usd
        out.unpriced += 0 if known else 1
        model = str(row.get("model") or "?")
        out.by_model[model] = out.by_model.get(model, 0.0) + usd
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("log", type=Path)
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--budget-usd", type=float)
    ap.add_argument("--watch", type=Path, help="write this stop file when the total reaches the budget")
    ap.add_argument("--end-file", type=Path, help="with --watch: end with exit 0 when this file exists")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    since = _when(a.since) if a.since else None
    until = _when(a.until) if a.until else None
    rates = _rates()
    if a.watch:
        if a.budget_usd is None:
            ap.error("--watch needs --budget-usd")
        while True:
            if a.end_file and a.end_file.exists():
                return 0
            s = total(a.log, since, until, rates)
            if s.usd >= a.budget_usd:
                a.watch.write_text(s.line() + "\n", encoding="utf-8")
                print(f"over the budget of USD {a.budget_usd:.2f}: {s.line()}", flush=True)
                return 3
            time.sleep(20)
    s = total(a.log, since, until, rates)
    if a.json:
        print(json.dumps({"usd": round(s.usd, 6), "calls": s.calls, "failed": s.failed, "prompt": s.prompt,
                          "cached": s.cached, "completion": s.completion, "unpriced": s.unpriced,
                          "by_model": s.by_model}))
    else:
        print(s.line())
    if a.budget_usd is not None and s.usd >= a.budget_usd:
        print(f"at or over the budget of USD {a.budget_usd:.2f}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
