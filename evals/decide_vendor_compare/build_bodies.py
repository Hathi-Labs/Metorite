"""Turn cases.json into the request bodies of the Console "Try a decision" door.

It REUSES the real builders of the gateway, so the state and the questions are
the ones that production sends:
  email.rule_match    engine._rule_match_requests
  email.thread_status replyzero._status_question

It calls no model and no network. The gateway modules import with no database.
Run it from anywhere with a Python that has the gateway dependencies:

    python3 build_bodies.py

It writes two files. ``bodies.jsonl`` holds each case as production asks it
today, with ``EMAIL_APPROVAL_ASK_ORGS`` off. ``bodies_approval.jsonl`` holds
each ``email.thread_status`` case as production asks it with the flag on
(APR-2, ``email_app_master_plan.md`` §26.2): the same request also asks the
boolean ``approval``, and the state holds ``mailbox_owner.name``. Its value
comes from ``email.name`` of each case. As in ``approval_ask.read_ask``, a
thread whose last message is from the OWNER gets ``CLEAR``: its request asks no
mark and is the request of ``bodies.jsonl``. A thread whose last message is
from a colleague (``owner_organisation``) asks the mark (APR-6, §26.2 item 8).
Only that request holds the recipients of a colleague message, and only on the
newest message, as ``replyzero.build_thread_context`` builds it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

# The worktree code must win over any installed copy.
for p in [REPO / "apps" / "services" / "gateway", *sorted((REPO / "packages").iterdir())]:
    if p.is_dir():
        sys.path.insert(0, str(p))

from acb_llm.decide import _wire_questions  # noqa: E402
from gateway.decide_features import clip_fact  # noqa: E402
from gateway.routes.email.automation import approval_ask, engine, replyzero  # noqa: E402


def rule_match_body(case: dict) -> dict:
    rules = [
        {**r, "actions": [{"type": a} for a in r.get("actions", [])]}
        for r in case["rules"]
    ]
    requests = engine._rule_match_requests(case["email"], rules, {}, [])
    if len(requests) != 1:
        raise SystemExit(f"{case['id']}: expected one request, got {len(requests)}")
    state, questions = requests[0]
    return {"state": state, "questions": _wire_questions(questions)}


def thread_status_body(case: dict, *, approval: bool = False) -> dict:
    newest = case["thread"][-1]["side"]
    # `ThreadContext.colleague_last`, and the gate of its recipients.
    colleague_ask = approval and newest == "owner_organisation"

    def recipients(m: dict) -> bool:
        return m["side"] == "other_party" or (
            colleague_ask and m is case["thread"][-1])

    def names(m: dict, key: str) -> str:
        if not recipients(m):
            return ""
        clip = (1000 if m["side"] == "other_party"
                else replyzero._COLLEAGUE_RECIPIENTS_CLIP)
        return clip_fact(m.get(key, ""), clip)

    messages = [
        {
            "side": m["side"],
            "from": m["from"],
            "to": names(m, "to"),
            "cc": names(m, "cc"),
            "owner_cc_only": m.get("owner_cc_only", False) if recipients(m) else False,
            "date": m.get("date", ""),
            "subject": m["subject"],
            "attachments": m.get("attachments", ""),
            "body": m["body"],
        }
        for m in case["thread"]
    ]
    user_sent_last = newest in ("owner", "owner_organisation")
    extra = {}
    if approval:
        # The rule of `read_ask`: no mark when the owner sent last.
        extra["approval"] = (
            approval_ask.CLEAR
            if user_sent_last and not colleague_ask
            else approval_ask.ApprovalAsk(owner_name=case["email"].get("name", ""))
        )
    request = replyzero._status_question(
        messages, case["email"]["self"], case["email"].get("about", ""),
        user_sent_last=user_sent_last, corrections="", **extra,
    )
    if request is None:
        raise SystemExit(f"{case['id']}: no request")
    state, questions = request
    return {"state": state, "questions": _wire_questions(questions)}


def main() -> None:
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))["cases"]
    out = []
    for case in cases:
        if case["feature"] == "email.rule_match":
            body = rule_match_body(case)
        elif case["feature"] == "email.thread_status":
            body = thread_status_body(case)
        else:
            raise SystemExit(f"{case['id']}: unknown feature {case['feature']}")
        out.append({"case_id": case["id"], "body": body})
    with (HERE / "bodies.jsonl").open("w", encoding="utf-8") as fh:
        for row in out:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} bodies to {HERE / 'bodies.jsonl'}")
    marked = [
        {"case_id": case["id"], "body": thread_status_body(case, approval=True)}
        for case in cases
        if case["feature"] == "email.thread_status"
    ]
    with (HERE / "bodies_approval.jsonl").open("w", encoding="utf-8") as fh:
        for row in marked:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {len(marked)} bodies to {HERE / 'bodies_approval.jsonl'}")


if __name__ == "__main__":
    main()
