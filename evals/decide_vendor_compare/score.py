"""Score two decide vendors on the cases of cases.json.

Input:  results_jev.jsonl and results_gemini.jsonl. Each line is
        {"case_id", "status", "latency_ms", "response": <try door JSON>}.
Output: a report on the screen. Standard library only. No network.

The "would act" rules mirror the product. The source of each rule:
  email.rule_match     gateway/routes/email/automation/engine.py
                       _read_rule_match: a rule matches at p >= 0.5, and a rule
                       that moves mail (ARCHIVE, MOVE_FOLDER, TRASH, MARK_SPAM)
                       needs p >= 0.7. The product then acts on the matched rules.
  email.thread_status  gateway/routes/email/automation/replyzero.py
                       _read_status: the status is always written, but a status
                       whose rule moves mail needs p >= 0.7 to act.
  the approval mark    replyzero._read_approval (APR-2, email_app_master_plan.md
                       §26.2): marked at p >= 0.7, not marked under it. When
                       the request asked the mark, a missing answer or a boolean
                       with no probability makes the WHOLE answer unreadable,
                       as the parse of acb_llm.decide does (§26.2 item 7).
                       Only a probability out of 0 to 1 gives no mark (None).

    python3 score.py [--jev PATH] [--gemini PATH] [--cases PATH]
                     [--approval-off PATH] [--approval-on PATH]

The approval report (§26.7 items 6 to 9) reads one model's answers to
bodies.jsonl (--approval-off) and to bodies_approval.jsonl (--approval-on).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent

MATCH_THRESHOLD = 0.5
MOVE_THRESHOLD = 0.7
APPROVAL_THRESHOLD = 0.7
#: The kinds of the 12 cases of §26.7 items 6 to 8. The mail of a colleague
#: (APR-6, task 6430) stays outside that count and has two lines of its own:
#: ``internal_ask`` and ``internal_no_ask``. A case with ``apr_twin``
#: is the ``email.rule_match`` twin of an APR case. It is outside the count and
#: outside the vendor scores, and its own report says whether the rule match
#: picks a conversation rule.
COUNTED_KINDS = {"direct", "cc_ask", "cc_no_ask", "past_approval"}
COLLEAGUE_KINDS = {"internal_ask": "colleague asks",
                   "internal_no_ask": "colleague mail with no ask"}
MOVE_ACTIONS = {"ARCHIVE", "MOVE_FOLDER", "TRASH", "MARK_SPAM"}
CONVERSATION_KEYS = {"REPLY", "AWAITING_REPLY", "FYI", "DONE", "TO_REPLY", "ACTIONED", "NEEDS_REPLY"}
CHOICE_OPTION_LIMIT = 255
BINS = [(0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.0001)]


# ── The product's reading of an answer (mirrored, pure) ─────────────────────

def _moves(rule: dict) -> bool:
    return any(str(a).upper() in MOVE_ACTIONS for a in rule.get("actions", []))


def _threshold(rule: dict) -> float:
    return MOVE_THRESHOLD if _moves(rule) else MATCH_THRESHOLD


def _is_conv(rule: dict) -> bool:
    key = (rule.get("system_type") or "").upper().strip()
    if not key:
        key = (rule.get("name") or "").upper().strip().replace(" ", "_")
    return key in CONVERSATION_KEYS


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


class Unreadable(Exception):
    pass


def read_rule_match(case: dict, answers: dict) -> dict:  # noqa: C901 - an eval script, one linear read
    """Returns matched set (rule ids), main (rule id or None), and per-rule items."""
    rules = case["rules"]
    conv = [i for i, r in enumerate(rules) if _is_conv(r)]
    if len(conv) + 1 > CHOICE_OPTION_LIMIT:
        conv = []
    booleans = [i for i in range(len(rules)) if i not in conv]
    has_best = 2 <= len(rules) <= CHOICE_OPTION_LIMIT - 1
    probs: dict[int, float] = {}
    matched: set[int] = set()

    def need(key):
        a = answers.get(key)
        if not isinstance(a, dict):
            raise Unreadable(f"no answer for {key}")
        return a

    for i in booleans:
        p = _num(need(f"r{i}").get("probability"))
        if p is None:
            raise Unreadable(f"r{i} has no probability")
        probs[i] = p
        if p >= _threshold(rules[i]):
            matched.add(i)
    if conv:
        a = need("conv")
        choice = a.get("choice")
        pm = a.get("probabilities") or {}
        for i in conv:
            probs[i] = _num(pm.get(f"r{i}")) or 0.0
        if isinstance(choice, str) and choice.startswith("r") and choice[1:].isdigit() and int(choice[1:]) in conv:
            k = int(choice[1:])
            if choice not in pm:
                probs[k] = _num(a.get("confidence")) or 0.0
            if not _moves(rules[k]) or probs[k] >= _threshold(rules[k]):
                matched.add(k)
        elif choice != "none":
            raise Unreadable("conv choice outside the options")
    moving = [i for i in matched if _moves(rules[i])]
    if len(moving) > 1:
        keep = min(moving, key=lambda i: (-probs.get(i, 0.0), i))
        matched.difference_update(i for i in moving if i != keep)
    main = None
    if has_best:
        a = need("best")
        choice = a.get("choice")
        if isinstance(choice, str) and choice.startswith("r") and choice[1:].isdigit():
            if int(choice[1:]) in matched:
                main = int(choice[1:])
        elif choice != "none":
            raise Unreadable("best choice outside the options")
    if main is None and matched:
        main = min(matched, key=lambda i: (-probs.get(i, 0.0), i))
    ids = [r["id"] for r in rules]
    return {
        "matched": sorted(ids[i] for i in matched),
        "main": ids[main] if main is not None else None,
        "probs": {ids[i]: p for i, p in probs.items()},
        "best": answers.get("best", {}).get("choice") if has_best else None,
    }


def read_thread_status(case: dict, answers: dict, asked: bool = False) -> dict:
    a = answers.get("status")
    if not isinstance(a, dict):
        raise Unreadable("no answer for status")
    last_owner = case["thread"][-1]["side"] in ("owner", "owner_organisation")
    keys = ["REPLY", "AWAITING_REPLY", "DONE"] + ([] if last_owner else ["FYI"])
    choice = a.get("choice")
    if choice not in keys:
        raise Unreadable("status outside the options")
    pm = {k: v for k, v in (a.get("probabilities") or {}).items() if _num(v) is not None}
    p = _num(pm.get(choice))
    if p is None:
        p = _num(a.get("confidence")) or 0.0
    moves = choice in case.get("move_statuses", [])
    return {"status": choice, "p": p, "probs": pm, "keys": keys,
            "acts": (not moves) or p >= MOVE_THRESHOLD,
            "mark": read_approval(answers, asked), "asked_mark": asked or "approval" in answers}


def read_approval(answers: dict, asked: bool = False):
    """The approval mark: True, False, or None for a probability out of 0
    to 1. When the request ``asked`` the mark, a missing answer or one with
    no probability raises Unreadable, as the product voids the decision."""
    a = answers.get("approval")
    p = _num(a.get("probability")) if isinstance(a, dict) else None
    if p is None:
        if asked:
            raise Unreadable("no readable answer for approval")
        return None
    if not 0.0 <= p <= 1.0:
        return None
    return p >= APPROVAL_THRESHOLD


# ── Loading ─────────────────────────────────────────────────────────────────

def load_results(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not path.exists():
        return out
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                print(f"warning: {path.name} line {n} is not JSON", file=sys.stderr)
                continue
            out[row["case_id"]] = row
    return out


def judge(case: dict, row: dict | None, asked: bool = False) -> dict:
    """One case, one vendor: its reading, or the error. ``asked`` is True
    for an answer to bodies_approval.jsonl, which asked the mark."""
    if row is None:
        return {"error": "missing"}
    ok_status = str(row.get("status")).lower() in ("200", "ok")
    resp = row.get("response")
    if not ok_status or not isinstance(resp, dict) or not isinstance(resp.get("answers"), dict):
        detail = ""
        if isinstance(resp, dict):
            detail = str(resp.get("detail", ""))[:80]
        return {"error": f"status {row.get('status')} {detail}".strip()}
    res = {"model": resp.get("model") or "unknown", "latency_ms": row.get("latency_ms", resp.get("latency_ms"))}
    try:
        if case["feature"] == "email.rule_match":
            res["rm"] = read_rule_match(case, resp["answers"])
        else:
            res["ts"] = read_thread_status(case, resp["answers"], asked)
    except Unreadable as e:
        res["error"] = f"unreadable: {e}"
    return res


# ── Metrics ─────────────────────────────────────────────────────────────────

def pred_of(case, j):
    if "rm" in j:
        return "+".join(j["rm"]["matched"]) or "none"
    if "ts" in j:
        return j["ts"]["status"]
    return None


def label_of(case):
    if case["feature"] == "email.rule_match":
        return "+".join(sorted(k for k, v in case["labels"]["rules"].items() if v)) or "none"
    return case["labels"]["status"]


def pct(n, d):
    return f"{100 * n / d:5.1f}% ({n}/{d})" if d else "   n/a"


def calib(pairs):
    lines = []
    for lo, hi in BINS:
        sel = [(p, y) for p, y in pairs if lo <= p < hi]
        if sel:
            lines.append(f"    [{lo:.1f},{min(hi, 1.0):.1f}]  n={len(sel):3d}  mean p={statistics.mean(p for p, _ in sel):.2f}  observed={statistics.mean(y for _, y in sel):.2f}")
        else:
            lines.append(f"    [{lo:.1f},{min(hi, 1.0):.1f}]  n=  0")
    return lines


def score_vendor(name, cases, judged):  # noqa: C901 - an eval report, one linear list
    L = [f"=== {name} ==="]
    ans = [(c, judged[c["id"]]) for c in cases if "error" not in judged[c["id"]]]
    errs = [(c["id"], judged[c["id"]]["error"]) for c in cases if "error" in judged[c["id"]]]
    L.append(f"answered {len(ans)}/{len(cases)}   errors {len(errs)}")
    for cid, e in errs:
        L.append(f"    error {cid}: {e}")

    def correct(c, j):
        return pred_of(c, j) == label_of(c)

    def acc(sel):
        return pct(sum(correct(c, j) for c, j in sel), len(sel))

    rm = [(c, j) for c, j in ans if c["feature"] == "email.rule_match"]
    ts = [(c, j) for c, j in ans if c["feature"] == "email.thread_status"]
    L.append("accuracy (case level: the matched rule set, or the thread status, equals the label)")
    L.append(f"    overall            {acc(ans)}")
    L.append(f"    rule_match         {acc(rm)}")
    L.append(f"    thread_status      {acc(ts)}")
    L.append(f"    overall, no ambiguous  {acc([(c, j) for c, j in ans if not c['ambiguous']])}")
    items = [(c, r, j["rm"]["probs"][r]) for c, j in rm for r in j["rm"]["probs"]]
    rule_ok = sum((p >= _threshold(next(x for x in c["rules"] if x["id"] == r))) == c["labels"]["rules"][r] for c, r, p in items)
    main_ok = sum(j["rm"]["main"] == (c["labels"]["best"] if c["labels"]["best"] != "none" else None) for c, j in rm)
    L.append(f"    rule_match, one rule at a time  {pct(rule_ok, len(items))}")
    L.append(f"    rule_match, main rule right     {pct(main_ok, len(rm))}")

    # Would the product act, and act wrongly?
    L.append("would the product ACT, and act WRONGLY")
    acted = wrong = missed = 0
    for c, j in rm:
        truth = {k for k, v in c["labels"]["rules"].items() if v}
        got = set(j["rm"]["matched"])
        if got:
            acted += 1
        if got - truth:
            wrong += 1
        if truth - got:
            missed += 1
    L.append(f"    rule_match   acts {pct(acted, len(rm))}   acts wrongly (a rule that should not match) {pct(wrong, len(rm))}   misses a true rule {pct(missed, len(rm))}")
    acted = wrong = 0
    for c, j in ts:
        if j["ts"]["acts"]:
            acted += 1
            if j["ts"]["status"] != c["labels"]["status"]:
                wrong += 1
    L.append(f"    thread_status acts {pct(acted, len(ts))}   acts wrongly {pct(wrong, len(ts))}   (a status that moves mail needs p >= {MOVE_THRESHOLD})")

    # Brier and calibration
    b_rule = [(p, 1.0 if c["labels"]["rules"][r] else 0.0) for c, r, p in items]
    if b_rule:
        L.append(f"Brier, rule_match, per rule (lower is better): {statistics.mean((p - y) ** 2 for p, y in b_rule):.4f}   n={len(b_rule)}")
        L.append("  calibration, rule_match (bin of p(yes), observed share that is true):")
        L += calib(b_rule)
    b_ts, c_ts = [], []
    for c, j in ts:
        t = j["ts"]
        probs = {k: _num(t["probs"].get(k)) or 0.0 for k in t["keys"]}
        if not t["probs"]:
            probs[t["status"]] = t["p"]
        label = c["labels"]["status"]
        b_ts.append(sum((probs[k] - (1.0 if k == label else 0.0)) ** 2 for k in t["keys"]))
        c_ts.append((t["p"], 1.0 if t["status"] == label else 0.0))
    if b_ts:
        L.append(f"Brier, thread_status, all options (lower is better): {statistics.mean(b_ts):.4f}   n={len(b_ts)}")
        L.append("  calibration, thread_status (bin of p(chosen status), observed share that is right):")
        L += calib(c_ts)

    L += mark_lines(ts)

    lat = sorted(float(j["latency_ms"]) for c, j in ans if _num(j.get("latency_ms")) is not None)
    if lat:
        p90 = lat[min(len(lat) - 1, round(0.9 * (len(lat) - 1) + 0.4999))]
        L.append(f"latency ms: median {statistics.median(lat):.0f}   p90 {p90:.0f}   n={len(lat)}")
    models = Counter(j["model"] for c, j in ans)
    L.append("model that answered: " + (", ".join(f"{m} x{n}" for m, n in models.most_common()) or "none"))
    return "\n".join(L)


def mark_lines(ts):
    """The approval mark on the cases that have an approval label and an
    answer that holds the mark."""
    asked = [(c, j) for c, j in ts if "approval" in c["labels"] and j["ts"]["asked_mark"]]
    sel = [(c, j) for c, j in asked if c.get("apr_kind") in COUNTED_KINDS]
    if not asked:
        return []
    right = sum(j["ts"]["mark"] is c["labels"]["approval"] for c, j in sel)
    false_marks = [c["id"] for c, j in sel if j["ts"]["mark"] is True and not c["labels"]["approval"]]
    unread = [c["id"] for c, j in sel if j["ts"]["mark"] is None]
    return [
        f"approval mark right   {pct(right, len(sel))}   (marked at p >= {APPROVAL_THRESHOLD})",
        f"    a mark on a case with no ask: {', '.join(false_marks) or 'none'}",
        f"    no readable mark: {', '.join(unread) or 'none'}",
        *colleague_lines(asked),
    ]


def owner_last(case: dict) -> bool:
    """The OWNER sent last, so production asks no mark (CLEAR). When a
    colleague sent last, production asks the mark (APR-6, §26.2 item 8)."""
    return case["thread"][-1]["side"] == "owner"


def colleague_lines(judged) -> list[str]:
    """The mail of a colleague (APR-6), outside the 12: one line for the
    asks, one for the mail with no ask, then each case. *judged* holds
    ``(case, reading)`` pairs with no error."""
    L = []
    for kind, title in COLLEAGUE_KINDS.items():
        sel = [(c, j) for c, j in judged if c.get("apr_kind") == kind]
        right = sum(j["ts"]["mark"] is c["labels"]["approval"] for c, j in sel)
        wrong = [c["id"] for c, j in sel if j["ts"]["mark"] is not c["labels"]["approval"]]
        name = "a missed mark" if kind == "internal_ask" else "a false mark"
        status = sum(j["ts"]["status"] == c["labels"]["status"] for c, j in sel)
        L.append(f"{title}: mark right   {right}/{len(sel)}   {name}: {', '.join(wrong) or 'none'}"
                 f"   status right {status}/{len(sel)}   (task 6430)")
        L += [f"    {c['id']}  {kind:15s} label={c['labels']['status']}/{c['labels']['approval']}"
              f"  got={j['ts']['status']}/{j['ts']['mark']}" for c, j in sel]
    return L


def colleague_bar(ts, j_off, j_on, old_ok: bool) -> list[str]:
    """The pass bar of §26.7 APR-6 item 11, over EACH thread that a colleague
    sent last. With the flag on, each such thread gets a changed status
    request, not only an approval ask. So this compares its status with the
    flag off and on. A case with no approval label, such as th09, counts as a
    case with no ask. *old_ok* is the comparison of the old status cases.

    Two parts read EVERY thread status case, not only the colleague ones. A
    case with no readable answer, in either run, fails the bar: a count over
    fewer rows proves nothing. A mark on any case with no ask fails it too."""
    sel = [c for c in ts if c["thread"][-1]["side"] == "owner_organisation"]

    def right(c, judged):
        j = judged[c["id"]]
        return "error" not in j and j["ts"]["status"] == c["labels"]["status"]

    def read(c, judged):
        return "error" if "error" in judged[c["id"]] else judged[c["id"]]["ts"]["status"]

    def ids(found):
        return ", ".join(found) or "none"

    unread = [c["id"] for c in ts if "error" in j_off[c["id"]] or "error" in j_on[c["id"]]]
    asks = [c for c in sel if c["labels"].get("approval") is True]
    bad_ask = [c["id"] for c in asks if "error" in j_on[c["id"]] or j_on[c["id"]]["ts"]["mark"] is not True
               or j_on[c["id"]]["ts"]["status"] != "REPLY"]
    marked = [c["id"] for c in ts if c["labels"].get("approval") is not True and "error" not in j_on[c["id"]]
              and j_on[c["id"]]["ts"]["mark"] is True]
    lower = [c["id"] for c in sel if right(c, j_off) and not right(c, j_on)]
    changed = [f"{c['id']} {read(c, j_off)}->{read(c, j_on)}" for c in sel if read(c, j_off) != read(c, j_on)]
    met = bool(sel) and old_ok and not (unread or bad_ask or marked or lower)
    return [
        f"each thread that a colleague sent last ({len(sel)}): status right with the flag off"
        f" {sum(right(c, j_off) for c in sel)}/{len(sel)}, on {sum(right(c, j_on) for c in sel)}/{len(sel)}",
        f"    an ask with no REPLY or no mark: {ids(bad_ask)}",
        f"    a mark on a case with no ask: {ids(marked)}",
        f"    right with the flag off, wrong with it on: {ids(lower)}",
        f"    another status with the flag on: {ids(changed)}",
        f"    no readable answer: {ids(unread)}",
        f"APR-6 pass bar (§26.7 APR-6 item 11): {'MET' if met else 'NOT MET'}",
    ]


def twin_lines(cases, off) -> list[str]:
    """§26.7: the rule-match twins of ap01 to ap08, and of the colleague asks
    ap13 and ap14 (APR-6), which have a count of their own. A new single mail is not
    a conversation yet, so production asks its status only when the rule
    match picks a conversation rule (Needs Reply, Awaiting Reply, FYI, Done)."""
    twins = [c for c in cases if c.get("apr_twin")]
    if not twins:
        return []
    L = ["rule-match twins: does the rule match pick a conversation rule?"]
    picks = {True: 0, False: 0}  # keyed by "is it a colleague ask?"
    for c in twins:
        j = judge(c, off.get(c["id"]))
        if "error" in j:
            L.append(f"    {c['id']}  {c['apr_kind']:12s} error: {j['error']}")
            continue
        conv = [r for r in j["rm"]["matched"] if _is_conv(next(x for x in c["rules"] if x["id"] == r))]
        picks[c["apr_kind"] in COLLEAGUE_KINDS] += bool(conv)
        L.append(f"    {c['id']}  {c['apr_kind']:12s} conversation rule: {', '.join(conv) or 'NONE'}"
                 f"   matched: {', '.join(j['rm']['matched']) or 'none'}")
    n = sum(c["apr_kind"] in COLLEAGUE_KINDS for c in twins)
    L[1:1] = [f"    picks one on {picks[False]}/{len(twins) - n}   (record the result on task 6425 before APR-5)",
              f"    for a colleague, picks one on {picks[True]}/{n}   (record the result on task 6430)"]
    return L


def approval_report(cases, off, on):
    """§26.7 items 6 to 9, for ONE model: its answers with the flag off
    (bodies.jsonl) and with the flag on (bodies_approval.jsonl)."""
    ts = [c for c in cases if c["feature"] == "email.thread_status"]
    j_on = {c["id"]: judge(c, on.get(c["id"]), asked=not owner_last(c)) for c in ts}
    j_off = {c["id"]: judge(c, off.get(c["id"])) for c in ts}
    L = ["=== approval mark (flag on) ==="]
    errs = [(cid, j["error"]) for cid, j in j_on.items() if "error" in j]
    for cid, e in errs:
        L.append(f"    error {cid}: {e}")
    new = [c for c in ts if c.get("apr_kind") in COUNTED_KINDS]
    ok = [(c, j_on[c["id"]]) for c in new if "error" not in j_on[c["id"]]]
    right = sum(j["ts"]["mark"] is c["labels"]["approval"] for c, j in ok)
    L.append(f"mark right on the new cases   {right}/{len(new)}   (item 8 needs 10 or more of 12)")
    no_ask = [c["id"] for c, j in ok if not c["labels"]["approval"] and j["ts"]["mark"] is True]
    L.append(f"a mark on a case with no ask   {', '.join(no_ask) or 'none'}   (item 8 needs none)")
    cc_ask = [(c, j) for c, j in ok if c.get("apr_kind") == "cc_ask"]
    cc_no = [(c, j) for c, j in ok if c.get("apr_kind") == "cc_no_ask"]
    L.append(f"Cc ask by name gets REPLY      {sum(j['ts']['status'] == 'REPLY' for c, j in cc_ask)}/{len(cc_ask)}   (item 7)")
    L.append(f"Cc mail with no ask gets FYI   {sum(j['ts']['status'] == 'FYI' for c, j in cc_no)}/{len(cc_no)}   (item 7)")
    for c, j in ok:
        L.append(f"    {c['id']}  {c.get('apr_kind', ''):13s} label={c['labels']['status']}/{c['labels']['approval']}"
                 f"  got={j['ts']['status']}/{j['ts']['mark']}")
    L += colleague_lines([(c, j_on[c["id"]]) for c in ts if "error" not in j_on[c["id"]]])
    L.extend(twin_lines(cases, off))
    old = [c for c in ts if "approval" not in c["labels"]]

    def acc(judged):
        good = [(c, judged[c["id"]]) for c in old if "error" not in judged[c["id"]]]
        return sum(j["ts"]["status"] == c["labels"]["status"] for c, j in good), len(good)

    r_off, n_off = acc(j_off)
    r_on, n_on = acc(j_on)
    old_ok = bool(n_off and n_on and r_on >= r_off)
    L.append(f"old status cases right: flag off {r_off}/{n_off}, flag on {r_on}/{n_on}"
             f"   (item 9 needs on >= off: {'yes' if old_ok else 'NO'})")
    old_marks = [c["id"] for c in old if "error" not in j_on[c["id"]] and j_on[c["id"]]["ts"]["mark"] is True]
    L.append(f"a mark on an old status case (no approval label): {', '.join(old_marks) or 'none'}")
    L += colleague_bar(ts, j_off, j_on, old_ok)
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    ap.add_argument("--jev", default=str(HERE / "results_jev.jsonl"))
    ap.add_argument("--gemini", default=str(HERE / "results_gemini.jsonl"))
    ap.add_argument("--approval-off", default=str(HERE / "results_approval_off.jsonl"))
    ap.add_argument("--approval-on", default=str(HERE / "results_approval_on.jsonl"))
    a = ap.parse_args()
    all_cases = json.loads(Path(a.cases).read_text(encoding="utf-8"))["cases"]
    # The rule-match twins have their own report in the approval section.
    cases = [c for c in all_cases if not c.get("apr_twin")]
    res = {"jev": load_results(Path(a.jev)), "gemini": load_results(Path(a.gemini))}
    judged = {v: {c["id"]: judge(c, res[v].get(c["id"])) for c in cases} for v in res}
    nf = Counter(c["feature"] for c in cases)
    print(f"cases: {len(cases)}  ({dict(nf)}), ambiguous {sum(c['ambiguous'] for c in cases)}\n")
    for v in ("jev", "gemini"):
        print(score_vendor(v, cases, judged[v]), "\n")

    both = [c for c in cases if "error" not in judged["jev"][c["id"]] and "error" not in judged["gemini"][c["id"]]]
    same = [c for c in both if pred_of(c, judged["jev"][c["id"]]) == pred_of(c, judged["gemini"][c["id"]])]
    print("=== agreement ===")
    print(f"the two vendors give the same decision on {pct(len(same), len(both))} of the cases both answered")
    diff = [c for c in both if c not in same]
    if diff:
        print("cases where they disagree (case, ambiguous, label | jev | gemini | who is right):")
        for c in diff:
            pj, pg, lab = pred_of(c, judged["jev"][c["id"]]), pred_of(c, judged["gemini"][c["id"]]), label_of(c)
            right = "jev" if pj == lab else "gemini" if pg == lab else "neither"
            print(f"    {c['id']:5s} amb={'Y' if c['ambiguous'] else 'n'}  label={lab} | jev={pj} | gemini={pg} | right: {right}")
    print()
    on = load_results(Path(a.approval_on))
    if on:
        print(approval_report(all_cases, load_results(Path(a.approval_off)), on), "\n")


if __name__ == "__main__":
    main()
