"""Task 6364: the structure of each email turn, scripted (no model). Pack arm, production flags."""
import json, sys, logging
logging.disable(logging.CRITICAL)
from evals.one_assistant_measure import run
from evals.one_assistant_measure.scenarios import SCENARIOS
rows, problems = run.run_scripted(SCENARIOS, ("pack", "delegation"), None, mirror_prod=True)
out = []
for r in rows:
    calls = r["model_calls"]
    out.append({"arm": r["arm"], "scenario": r["scenario"], "turn": r["turn"],
                "calls": len(calls),
                "agents": [c["agent"] for c in calls],
                "tools": [c.get("tools") for c in calls],
                "request_chars": [c.get("request_chars") for c in calls],
                "messages": [c.get("messages") for c in calls],
                "email_tools": r.get("email_tools")})
json.dump({"rows": out, "problems": problems}, open(sys.argv[1], "w"), indent=1)
print(len(rows), "rows", len(problems), "problems")
