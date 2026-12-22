#!/usr/bin/env python3
"""Make the Aroh parity overlays from a snapshot of Metorite production.

Task 6346 (AROH-PARITY-2). Ishaan, 2026-12-15: "let's give Aroh the same
setup as Metorite. let's bring everything on one parity."

**The input** is one line for each per-org flag of
``acb_common.flag_registry.FlagRegistry``, in the form ``NAME|<first line of
flag_flip.sh NAME --off --dry-run>``. README.md §5c gives the command. It
runs on the Metorite production box, and it writes nothing there.

**The output** is three overlay files in ``deploy/gcp/parity/``. ``render_env.sh``
merges each one into its env file, only when its metadata key is ``on``:

* ``metorite_flags.env`` (key ``aroh-metorite-parity``): each flag that
  Metorite turns on for every org (``*``), and the AI box switches of
  :data:`BOX_SWITCHES`.
* ``workbench.env`` (key ``aroh-metorite-parity``): the switches of the
  workbench env, merged into that file.
* ``decide.env`` (key ``aroh-decide``): ``DECIDE_ENABLED`` and the decide
  flags. It has its own key, because a decide feature in ``on`` leaves an
  email undecided while ``tier-decide`` has no binding (D-EM-8).

**What does not cross**, each with its reason in :func:`classify`:

* A flag that Metorite opens for HathiLabs only: an internal feature.
* A flag that names Metorite's own customer orgs: those ids mean nothing on
  Aroh. The output lists them, so a person chooses the Aroh orgs.
* :data:`EXCLUDED`: a flag that needs a separate decision on Aroh.
* A ``*`` that the reader drops, or reads as off under sign-up
  (``NO_WILDCARD_FLAGS``, ``WILDCARD_OFF_UNDER_SIGNUP``).

Usage::

    python3 scripts/aroh_parity_snapshot.py <dump file> <snapshot date>

Fence: ``tests/unit/test_aroh_metorite_parity.py``.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deploy" / "gcp" / "parity"

#: The HathiLabs org on Metorite production. A list that names it alone is
#: an internal feature there.
HATHILABS_ORG = "02cf1f16-10fe-4b99-8a22-7dfa7c2e5978"

#: The decide flags. They go to decide.env, never to metorite_flags.env.
DECIDE_RE = re.compile(r"^(DECIDE_FEATURE_MODES|DECIDE_FEATURE_ORGS|[A-Z_]+_DECIDE_ORGS)$")

#: Flags that need their own decision on Aroh, with the reason.
EXCLUDED: dict[str, str] = {
    "AGENT_ACCESS_ORGS": (
        "agent access on Aroh is a separate owner act: agent_edge.env.template "
        "holds no signing key and no provider key"
    ),
    "ASSISTANT_CHAT_SUMMARY_ORGS": (
        "owner money: it spends model credits, and only the demo AI switch of "
        "task 6305 fills it (test_gcp_demo_playground.py)"
    ),
    "EMAIL_INSIGHTS_ORGS": (
        "owner money: the email insights spend model credits, and a change from "
        "off needs a named approver (task 6305)"
    ),
}

#: The TOOL_PACKS of Metorite production (evals/one_assistant_measure/prod_flags.json).
PROD_TOOL_PACKS: tuple[str, ...] = (
    "email", "email-setup", "crm-records", "projects", "projects-plan", "projects-structure",
    "projects-bulk", "projects-reminders", "studio",
)

#: The packs that Aroh adds to the TOOL_PACKS of Metorite production (task 6440,
#: Ishaan, D270). MAPS_ORGS still gates the maps pack for each org. Metorite
#: production does not change. Fence: tests/unit/test_aroh_chat_switches.py.
AROH_EXTRA_PACKS: tuple[str, ...] = ("maps",)

#: The box switches that Metorite production turns on and the AI paths read.
#: Each one has evidence: scripts/dev_up/prod_flags.env, or the gateway log of
#: Metorite production (JOB_QUEUE: `gateway.job_worker started=True`, task 6346).
BOX_SWITCHES: dict[str, str] = {
    "ASSISTANT_PROFILE_ENABLED": "true",
    "COMPANY_SEARCH_ENABLED": "true",
    "CRM_ENABLED": "true",
    # The kill switch of the Zoho connection routes (GET /crm/connection and
    # its siblings answer 404 without it). CRM_MIRROR_ORGS=* below opens the
    # orgs, and this opens the box. Without it /crm shows only "Use Aroh as
    # your CRM" (crm/lib/connect.ts firstOpen). Ishaan, 2026-12-16, task 6361.
    # It is read-only toward Zoho. CRM_ZOHO_SYNC and CRM_AUTO_LEAD, which
    # write to a live Zoho, stay off (test_aroh_metorite_parity.py).
    "CRM_MIRROR": "true",
    # The held card of the email chat (email_app_master_plan.md §21). A chat
    # that read outside mail then saves a draft and sends through one card,
    # where the member ticks each person. Without it, a held chat refuses a
    # new draft with "Nothing changed" and shows no card (task 6389, Aroh,
    # 2026-12-17). Metorite production turned it on by H-388 (2026-10-23).
    # #1263 deleted H-388 when its check passed. prod_flags.env does not hold
    # it, because the staging export refuses every EMAIL and SEND key.
    "EMAIL_HELD_CARD_SEND": "true",
    "JOB_QUEUE": "true",
    "KNOWLEDGE_ENABLED": "true",
    "MY_DAY_LOOP_ENABLED": "true",
    # The chat switches of Metorite production (task 6410). The values are
    # those of evals/one_assistant_measure/prod_flags.json, which the nightly
    # eval mirrors. Without TOOL_PACKS, the orchestrator gives each mail and
    # Projects job to a slow sub-agent. TOOL_PACKS_ORGS=* and STUDIO_ORGS=*
    # come from the snapshot of the org lists.
    # Fence: tests/unit/test_aroh_chat_switches.py.
    # Aroh adds one pack to the list of Metorite production: ``maps``
    # (AROH_EXTRA_PACKS). Without it, show_map never loads on Aroh, and the
    # chat drew a map of India by hand in a file (task 6440, Ishaan, D270).
    "TOOL_PACKS": ",".join((*PROD_TOOL_PACKS, *AROH_EXTRA_PACKS)),
    "CHAT_TOOL_AUTOLOAD": "true",
    "ORCHESTRATOR_FLOOR_TRIM": "true",
    "MAF_NATIVE_SESSIONS": "true",
    "CHAT_FIRST_TOOLS": "true",
    "TOOL_ARG_SHAPES": "true",
    "NARROWING_AGENTS": "email-assistant",
    "CONTEXT_RECENCY": "true",
    "CHAT_DURABLE_ASKS": "true",
    # The routing switches of Metorite production (task 6410, change 3). The
    # values are those of prod_flags.json. Ishaan decided it (D270). The eval
    # A/B of 2026-12-20 gave a median of 12.3 s against 13.4 s, and a p90 of
    # 31.1 s against 45.2 s, with the same accuracy. SYSTEM_ONE_ON_DECIDE
    # needs DECIDE_ENABLED of decide.env. Without it, each item falls back
    # to tier-fast. Fence: tests/unit/test_aroh_chat_switches.py.
    "AI_TIER_ROUTING": "*",
    "AI_REASONING_OFF_AGENTS": "orchestrator",
    "AI_TURN_KIND_PARALLEL": "orchestrator",
    "SYSTEM_ONE_ON_DECIDE": "true",
}

#: The one box switch of decide.env.
DECIDE_SWITCHES: dict[str, str] = {"DECIDE_ENABLED": "true"}

#: The switches of the workbench env that Metorite production turns on
#: (scripts/dev_up/prod_flags.env, `workbench:` lines). They go to
#: workbench.env, under the key aroh-metorite-parity.
WORKBENCH_SWITCHES: dict[str, str] = {"ACCOUNT_SWITCHER_ENABLED": "true"}

_ORG_ID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
#: Any org id, in any case, anywhere in a value.
_ANY_ORG_ID = re.compile(_ORG_ID, re.I)
_VALUE = re.compile(r"^[A-Za-z0-9_.,=*:-]*$")


def _registry_set(name: str) -> frozenset[str]:
    text = (ROOT / "packages" / "acb_common" / "acb_common" / "flag_registry.py").read_text(
        encoding="utf-8"
    )
    m = re.search(rf"^{name}: frozenset\[str\] = frozenset\(\"\"\"(.*?)\"\"\"", text, re.S | re.M)
    if not m:
        raise SystemExit(f"snapshot: {name} not found in flag_registry.py")
    return frozenset(x.upper() for x in m.group(1).split())


def parse(dump: str) -> dict[str, str | None]:
    """NAME -> the current value that the dry run printed.

    A flag whose dry run printed no value (the tool refused it) maps to None.
    :func:`write` then skips it and names it, so one refusal does not stop
    the whole refresh.
    """
    out: dict[str, str | None] = {}
    for line in dump.splitlines():
        if not line.strip():
            continue
        name, _, rest = line.partition("|")
        m = re.search(r": '(.*?)' -> ", rest)
        if not m:
            out[name] = None
            continue
        if not _VALUE.match(m.group(1)):
            raise SystemExit(f"snapshot: {name} has a value that the overlay cannot hold")
        out[name] = m.group(1)
    return out


def classify(name: str, value: str) -> tuple[str, str]:
    """Return (where, reason). where is parity, decide or skip."""
    if name in EXCLUDED:
        return "skip", EXCLUDED[name]
    # An org id of Metorite never crosses, in any case and in any mix with
    # `*` (verifier finding, task 6346).
    if _ANY_ORG_ID.search(value):
        if value.lower() == HATHILABS_ORG:
            return "skip", "HathiLabs only on Metorite (internal)"
        return "skip", "names Metorite orgs: choose the Aroh orgs by hand"
    if value == "":
        return "skip", "off on Metorite"
    if DECIDE_RE.match(name):
        return "decide", ""
    if value == "*":
        if name in _registry_set("NO_WILDCARD_FLAGS"):
            return "skip", "its reader drops '*'"
        if name in _registry_set("WILDCARD_OFF_UNDER_SIGNUP"):
            return "skip", "'*' reads as off under sign-up, as on Metorite"
        return "parity", ""
    return "parity", ""


HEADER = """\
# GENERATED by scripts/aroh_parity_snapshot.py (task 6346). Do not edit by hand.
# {what}
# render_env.sh merges this file into {target} only when the metadata key
# {key} is `on` (README.md §5c). A line here replaces the line of the
# same key in the template. Snapshot of Metorite production: {when}.
"""


def write(values: dict[str, str | None], when: str) -> list[str]:
    parity: dict[str, str] = dict(BOX_SWITCHES)
    decide: dict[str, str] = dict(DECIDE_SWITCHES)
    skipped: list[str] = []
    for name in sorted(values):
        value = values[name]
        if value is None:
            skipped.append(f"{name}: the dry run printed no value, so it was not read")
            continue
        where, reason = classify(name, value)
        if where == "parity":
            parity[name] = value
        elif where == "decide":
            decide[name] = value
        elif reason != "off on Metorite":
            skipped.append(f"{name}: {reason}")
    for fname, body, what, key, target in (
        ("metorite_flags.env", parity,
         "The per-org flags that Metorite production opens for every org, and its AI box switches.",
         "aroh-metorite-parity", "the gateway env"),
        ("decide.env", decide,
         "Jev decide: DECIDE_ENABLED and the decide flags of Metorite production.",
         "aroh-decide", "the gateway env"),
        ("workbench.env", dict(WORKBENCH_SWITCHES),
         "The workbench switches that Metorite production turns on.",
         "aroh-metorite-parity", "the workbench env"),
    ):
        lines = [HEADER.format(what=what, key=key, when=when, target=target)]
        lines += [f"{k}={body[k]}\n" for k in sorted(body)]
        (OUT / fname).write_text("".join(lines), encoding="utf-8")
    return skipped


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: snapshot.py <dump file> <snapshot date, such as 2026-12-15>", file=sys.stderr)
        return 2
    values = parse(Path(argv[1]).read_text(encoding="utf-8"))
    for name in write(values, argv[2]):
        print(f"not copied: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
