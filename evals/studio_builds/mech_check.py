"""Mechanical checks of the apps that Mira builds (task 5554, moved to the repo by task 6522).

    uv run python evals/studio_builds/mech_check.py evals/studio_builds/results/r5

It prints one line for each app folder that holds a files.json, then the hit count of each check.
Each check is a regex over the files that Mira wrote. A hit is a defect that the round 2 review found.

The regexes are FROZEN since round 3, so the rounds compare. Some of them match a correct line
(RUBRIC.md "Known false hits"). Do not repair a regex here. Add a new check under a new name.
Fence: tests/unit/test_studio_builds_eval.py.
"""
import json
import os
import re
import sys

CHECKS = {
    # A write must send {data} (create) or {id, data} (update). The door now fixes the shape, so this is P2.
    "bare_write": re.compile(r'door\.run\(\s*["\']object:[a-z0-9_]+\.(?:create|update)["\']\s*,\s*(?!\{\s*(?:id\s*[:,][^}]*,\s*)?data\b)'),
    # Reads and writes use object:<o>.<verb> only. An invented action name is refused by the live app (P0).
    "invented_action": re.compile(r'door\.(?:read\(\s*\{\s*action\s*:|run\()\s*["\'](?!object:)[A-Za-z0-9_.:-]+["\']'),
    # Money is {minor, currency}. Number() on a money value gives 0 (P1). Heuristic: Number(x.amount|cost|price|total|value...).
    "number_on_money": re.compile(r'Number\(\s*[\w.?]*\.(?:amount|cost|price|total|unit_cost|unitCost|value|budget|salary|fee)\b'),
    # Links are {id}. Comparing a link field to a row id with === is wrong (P1). Heuristic.
    "link_eq_text": re.compile(r'\.(?:\w+_id|\w+Id|opening|part|ticket|visit|survey|room|shipment|candidate|claim|request)\s*===\s*\w+\.id\b'),
    # Colour literals break the one look (P2).
    "colour_literal": re.compile(r'#[0-9a-fA-F]{3,8}\b(?![0-9a-zA-Z-])|\brgba?\(|\b(?:bg|text|border)-(?:red|blue|green|yellow|gray|slate|zinc|amber|emerald|indigo|violet|rose)-\d{2,3}\b'),
    # Placeholder sample text in the code (P2).
    "placeholder_text": re.compile(r'["\'](?:Customer|Title|Subject|Item|Name|Role title|Part number)\s+\d+["\']'),
    # A hard-coded member name used as "me" (P1). Heuristic.
    "hardcoded_me": re.compile(r'(?:currentUser|me|CURRENT_USER|currentMember)\s*=\s*["\'][A-Z][a-z]+ [A-Z][a-z]+["\']'),
}


def files_of(app_dir: str) -> dict:
    p = os.path.join(app_dir, "files.json")
    if not os.path.isfile(p):
        return {}
    with open(p, encoding="utf-8") as fh:
        d = json.load(fh)
    d = d.get("files", d)
    return {k: v for k, v in d.items() if isinstance(v, str)}


def main(root: str) -> None:
    rows = []
    for slug in sorted(os.listdir(root)):
        app = os.path.join(root, slug)
        files = files_of(app)
        if not files:
            continue
        hits = {name: 0 for name in CHECKS}
        for text in files.values():
            for name, rx in CHECKS.items():
                hits[name] += len(rx.findall(text))
        lines = sum(t.count("\n") + 1 for t in files.values())
        biggest = max(t.count("\n") + 1 for t in files.values())
        chk = {}
        cp = os.path.join(app, "check.json")
        if os.path.isfile(cp):
            with open(cp, encoding="utf-8") as fh:
                r = json.load(fh).get("results") or {}
            chk = {"rendered": all(v.get("rendered") for v in r.values()) if r else None}
        rows.append((slug, len(files), lines, biggest, chk.get("rendered"), hits))
    names = list(CHECKS)
    print("app | files | lines | biggest | rendered | " + " | ".join(names))
    for slug, nf, nl, big, rend, hits in rows:
        print(f"{slug} | {nf} | {nl} | {big} | {rend} | " + " | ".join(str(hits[n]) for n in names))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: mech_check.py <round folder, such as evals/studio_builds/results/r5>")
    main(sys.argv[1])
