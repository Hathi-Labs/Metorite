#!/usr/bin/env python3
"""Make the Aroh parity overlays from a snapshot of Metorite production.

Task 6346 (AROH-PARITY-2). Ishaan, 2026-12-15: "let's give Aroh the same
setup as Metorite. let's bring everything on one parity."

**The input** is one line for each per-org flag of
``acb_common.flag_registry.FlagRegistry``, in the form ``NAME|<first line of
flag_flip.sh NAME --off --dry-run>``. README.md §5c gives the command. It
runs on the Metorite production box, and it writes nothing there.

**The output** is four overlay files in ``deploy/gcp/parity/``. ``render_env.sh``
merges each one into its env file, only when its metadata key is ``on``:

* ``metorite_flags.env`` (key ``aroh-metorite-parity``): each flag that
  Metorite turns on for every org (``*``), the AI box switches of
  :data:`BOX_SWITCHES`, and the flags that Aroh opens by its own decision
  (:data:`AROH_ORG_FLAGS`).
* ``agent_edge.env`` (key ``aroh-metorite-parity``): the lines of
  ``metorite_flags.env`` that the MCP edge reads too (``EDGE_FLAGS`` of
  ``scripts/flag_flip.py``), with the same values, merged into the env of the
  edge. The edge reads only its own env file, so without this file the two
  services would not agree (task 7195).
* ``workbench.env`` (key ``aroh-metorite-parity``): the switches of the
  workbench env, merged into that file, and the ``NEXT_PUBLIC_*`` build
  switches that Metorite production has on (:data:`METORITE_WEB`, task 6443).
  ``next build`` reads that file, so a web switch needs a release.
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
* :data:`WEB_EXCLUDED`: a web value or a switch that is Aroh's own (the
  brand, a URL, the Aroh look).
* :data:`WEB_WAITS`: a web switch that changes an Aroh screen and waits on
  Ishaan's decision (task 6443).

Usage::

    python3 scripts/aroh_parity_snapshot.py <dump file> <snapshot date>
    python3 scripts/aroh_parity_snapshot.py --web-only <snapshot date>
    python3 scripts/aroh_parity_snapshot.py --edge-only <snapshot date>

Fence: ``tests/unit/test_aroh_metorite_parity.py``.
"""
from __future__ import annotations

import ast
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
    "ASSISTANT_CHAT_SUMMARY_ORGS": (
        "owner money: it spends model credits, and only the demo AI switch of "
        "task 6305 fills it (test_gcp_demo_playground.py)"
    ),
    "TEAM_CHATS_OFF_ORGS": (
        "it closes: the metadata key aroh-team-chats-off-orgs holds the list of "
        "Aroh, and an overlay line would replace that list (task 6472)"
    ),
    "BC_CONNECTOR_ORGS": (
        "one yes for each org: the metadata key aroh-bc-connector-orgs holds the "
        "list of Aroh, and an overlay line would replace that list (task 6632)"
    ),
    "GITHUB_APP_ORGS": (
        "the metadata key aroh-github-app-orgs holds the list of Aroh, and an "
        "overlay line would replace that list (task 6868)"
    ),
    "EMAIL_INSIGHTS_ORGS": (
        "owner money: the email insights spend model credits, and a change from "
        "off needs a named approver (task 6305)"
    ),
    "MAPS_ROUTE_ORGS": (
        "app.env.template holds it, tied to the key: the render writes `*` only when "
        "the secret maps-ors-api-key is good, and an overlay line would turn it on "
        "with no key (task 7196)"
    ),
    "AGENT_REGISTRY_ORGS": (
        "each deployment names its own organizations here, so no value of "
        "Metorite crosses"
    ),
    # Three agent settings and one of Projects (task 7489). Each one needs its own yes of Ishaan,
    # whatever Metorite holds. Fence: tests/unit/test_aroh_agent_settings.py.
    "AGENT_WRITE_FENCE_ORGS": "it waits for its own decision on Aroh (task 7195)",
    "AGENT_CLAIM_SCOPE_MODES": (
        "it waits for its own decision on Aroh (task 7195). Its form is `*=warn`, "
        "and the reader drops a pair in another form"
    ),
    "AGENT_OAUTH_LIMIT_ENABLED": (
        "it waits for its own decision on Aroh (task 7461). It is a setting of the "
        "edge and no per-org flag, so its line goes into the edge template"
    ),
    "PROJECTS_DELETED_LOOKUP_ORGS": "the lookup of deleted work needs its own decision for Aroh",
}

#: The per-org flags that Aroh opens for every org by its own decision,
#: whatever Metorite holds. A later snapshot can hold a list of Metorite orgs
#: for such a flag, or no value. Aroh keeps ``*``, and no org id crosses.
#: Fence: tests/unit/test_aroh_metorite_parity.py.
AROH_ORG_FLAGS: dict[str, str] = {
    # Ishaan, 2026-12-29: "yes, turn on agent access and map route access"
    # (D270, task 7195). It opens reads. Writes, agent runs and box tokens
    # each wait for their own decision, and no overlay holds them. The key
    # aroh-agent-access closes this one line (README.md §7a).
    "AGENT_ACCESS_ORGS": "*",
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
    # The box switch of the MCP OAuth routes (IN-8c, D98). Without it, each
    # route answers 404, and MCP_OAUTH_OWN_CLIENT_ORGS=* does nothing: an
    # admin cannot connect Salesforce hosted MCP (docs/salesforce_connect.md).
    # Metorite production has it on: its gateway log shows
    # `mcp.oauth_refreshed`. Ishaan, 2026-12-26, task 6873.
    "MCP_OAUTH_ENABLED": "true",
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

#: The day the web build switches of :data:`METORITE_WEB` were read.
WEB_SNAPSHOT = "2026-12-22"

#: Each ``NEXT_PUBLIC_*`` switch that the web app reads, with its state on
#: Metorite production (app.metorite.com) and the evidence. Task 6443 read
#: the public JS of the sign-in page on 2026-12-22. Next.js inlines an on
#: switch as a constant (``appStoreOn`` is ``function t(){return!0}``), and
#: it leaves ``process.env.NEXT_PUBLIC_X`` in place for an off switch. A
#: module that only a signed-in page loads cannot be read that way, so its
#: state comes from a dated record, or it is ``unknown``. No ``.env`` file
#: was read. ``scripts/dev_up/prod_flags.env`` (2026-10-30) is older: it
#: lacks STUDIO_STORE and INTEGRATIONS_RESULT_CARD.
#: Fence: test_aroh_metorite_parity.py §8.
METORITE_WEB: dict[str, tuple[str, str]] = {
    "NEXT_PUBLIC_AI_TIER_ROUTING": ("on", "JS: tierRoutingUiOn reads the inlined \"1\""),
    "NEXT_PUBLIC_BRIEF_CARD": ("unknown", "signed-in chunk; core_brief.md says built dark"),
    "NEXT_PUBLIC_CALENDAR_EVENTS": ("on", "task 6223: one of the 13 switches metorite.com has on"),
    "NEXT_PUBLIC_CHAT_FIRST": ("on", "JS: chatFirstOn is t()&&true"),
    "NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE": ("off", "JS: the name stays in process.env"),
    "NEXT_PUBLIC_CONSENT_PANEL": ("off", "task 1357: new and dark, no build sets it"),
    "NEXT_PUBLIC_DESIGN_REFRESH": ("off", "JS: the name stays in process.env"),
    "NEXT_PUBLIC_EMAIL_DEMO": ("unknown", "signed-in chunk; a demo switch"),
    "NEXT_PUBLIC_GET_STARTED_CARD": ("unknown", "signed-in chunk; onboarding.md says built dark"),
    "NEXT_PUBLIC_INSTALL_NUDGE": ("off", "JS: the name stays in process.env (unset, so the nudge shows)"),
    "NEXT_PUBLIC_INTEGRATIONS_RESULT_CARD": ("on", "JS: resultCardEnabled reads the inlined \"1\""),
    "NEXT_PUBLIC_MY_DAY": ("on", "JS: myDayOn returns !0"),
    "NEXT_PUBLIC_MY_DAY_FEED": ("on", "JS: myDayFeedOn returns !0"),
    "NEXT_PUBLIC_MY_DAY_PEEK": ("unknown", "signed-in chunk; work_plan.md says dark"),
    "NEXT_PUBLIC_MY_DAY_REFRESH": ("off", "task 7137: new and dark, no build sets it"),
    "NEXT_PUBLIC_PIN_SUGGEST": ("off", "JS: the name stays in process.env"),
    "NEXT_PUBLIC_PROJECTS_CHAT": ("on", "prod_flags.env 2026-10-30; signed-in chunk"),
    "NEXT_PUBLIC_PROJECTS_COMPACT_CHROME": ("on", "one_projects_app.md: production .env.local 2026-10-25"),
    "NEXT_PUBLIC_PROJECTS_IMPORT": ("on", "project_import.md: I-7 live 2026-09-28"),
    "NEXT_PUBLIC_PROJECTS_MY_WORK": ("on", "JS: myWorkEnabled reads the inlined \"1\""),
    "NEXT_PUBLIC_SHELL_BAR": ("on", "JS: shellBarOn returns !0"),
    "NEXT_PUBLIC_SHELL_CHAT": ("on", "JS: shellChatOn returns true"),
    "NEXT_PUBLIC_SHELL_DOCK": ("on", "JS: shellDockOn returns !0"),
    "NEXT_PUBLIC_SHELL_NAV": ("on", "JS: shellNavOn returns !0"),
    "NEXT_PUBLIC_SHELL_SHEET_BACK": ("off", "JS: the name stays in process.env"),
    "NEXT_PUBLIC_SHOW_PREVIEW_APPS": ("off", "JS: the name stays in process.env"),
    "NEXT_PUBLIC_SIGNUP_ONE_FIELD": ("off", "task 6341: Metorite's deploy never sets it"),
    "NEXT_PUBLIC_STUDIO_APP_FRAME": ("unknown", "signed-in chunk; no flip record"),
    "NEXT_PUBLIC_STUDIO_CODE_SCREENS": ("unknown", "signed-in chunk; ai_studio.md plans it for a 5 Dec release"),
    "NEXT_PUBLIC_STUDIO_FILES": ("unknown", "signed-in chunk; ai_studio.md plans it for a 5 Dec release"),
    "NEXT_PUBLIC_STUDIO_IDE_APP": ("unknown", "signed-in chunk; no flip record"),
    "NEXT_PUBLIC_STUDIO_INSTALL_WORDS": ("unknown", "signed-in chunk; no flip record"),
    "NEXT_PUBLIC_STUDIO_ONE_IDE": ("unknown", "signed-in chunk; ai_studio.md says dark"),
    "NEXT_PUBLIC_STUDIO_RUN_AS_CONSENT": ("unknown", "signed-in chunk; no flip record"),
    "NEXT_PUBLIC_STUDIO_SHARE": ("off", "SHARE-3a-2a, task 6861: a new switch, dark until the owner approves"),
    "NEXT_PUBLIC_STUDIO_STORE": ("on", "JS: appStoreOn returns !0"),
    "NEXT_PUBLIC_TEAM_CHATS_SHARE": ("off", "task 6170: new and dark, no build sets it"),
    "NEXT_PUBLIC_TODAY_BAND": ("unknown", "signed-in chunk; no flip record"),
    "NEXT_PUBLIC_UPDATE_NOTICE": ("off", "JS: the name stays in process.env (unset, so the notice shows)"),
}

#: The web names that never cross, with the reason: a value of Aroh's own,
#: or a switch that Aroh sets by its own decision.
WEB_EXCLUDED: dict[str, str] = {
    "NEXT_PUBLIC_BRAND": "the brand: next.config.ts sets it from BRAND",
    "NEXT_PUBLIC_WORKBENCH_URL": "a URL of the box, not a switch",
    "NEXT_PUBLIC_UI_LOOK": "the Aroh skin, not parity (D265, aroh_look.md)",
    "NEXT_PUBLIC_DESIGN_REFRESH": "Aroh only: the Aroh design (task 4947), off on Metorite",
    "NEXT_PUBLIC_SIGNUP_ONE_FIELD": "Aroh only: the one-field sign-up (task 6341)",
    "NEXT_PUBLIC_CHAT_TEXT_FENCE_PROSE": "Aroh only: Ishaan 2026-12-17 (task 6389)",
}

#: The web switches that Metorite production has on and Aroh does not: each
#: changes an Aroh screen, so it waits on Ishaan. It moves out of this list
#: only in a PR that he approves. Empty since task 6443: Ishaan turned the
#: result card of /integrations on for Aroh (answer 6769af8c, 2026-12-22).
WEB_WAITS: dict[str, str] = {}


def web_overlay() -> dict[str, str]:
    """The web switches that Metorite has on and that cross to Aroh."""
    return {
        name: "1"
        for name, (state, _) in METORITE_WEB.items()
        if state == "on" and name not in WEB_EXCLUDED and name not in WEB_WAITS
    }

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


def edge_flags() -> frozenset[str]:
    """``EDGE_FLAGS`` of ``scripts/flag_flip.py``: the per-org flags that the MCP
    edge reads. Read from the source, never copied, so one list serves both."""
    text = (ROOT / "scripts" / "flag_flip.py").read_text(encoding="utf-8")
    for node in ast.parse(text).body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                and [getattr(t, "id", "") for t in node.targets] == ["EDGE_FLAGS"]):
            return frozenset(ast.literal_eval(node.value.args[0]))
    raise SystemExit("snapshot: EDGE_FLAGS not found in flag_flip.py")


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
        if name in AROH_ORG_FLAGS:
            continue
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
    parity.update(AROH_ORG_FLAGS)
    for fname, body, what, key, target in (
        ("metorite_flags.env", parity,
         "The per-org flags that Metorite production opens for every org, and its AI box switches.",
         "aroh-metorite-parity", "the gateway env"),
        ("decide.env", decide,
         "Jev decide: DECIDE_ENABLED and the decide flags of Metorite production.",
         "aroh-decide", "the gateway env"),
    ):
        _write_overlay(fname, body, what, key, target, when)
    write_edge(when)
    write_workbench(when)
    return skipped


def _write_overlay(fname: str, body: dict[str, str], what: str, key: str, target: str, when: str) -> None:
    lines = [HEADER.format(what=what, key=key, when=when, target=target)]
    lines += [f"{k}={body[k]}\n" for k in sorted(body)]
    (OUT / fname).write_text("".join(lines), encoding="utf-8")


def write_edge(when: str) -> None:
    """agent_edge.env: the lines of metorite_flags.env that the edge reads too.

    ``--edge-only <date>`` runs this alone, from the metorite_flags.env that
    is there, with no gateway dump.
    """
    flags = dict(
        line.split("=", 1)
        for line in (OUT / "metorite_flags.env").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    _write_overlay(
        "agent_edge.env", {k: v for k, v in flags.items() if k in edge_flags()},
        "The lines of metorite_flags.env that the MCP edge reads too\n"
        "# (EDGE_FLAGS of scripts/flag_flip.py), so the two services agree (task 7195).",
        "aroh-metorite-parity", "the edge env", when,
    )


def write_workbench(when: str) -> None:
    """workbench.env: the workbench switches and the web build switches.

    ``--web-only <date>`` runs this alone, after a change to
    :data:`METORITE_WEB`, with no gateway dump.
    """
    _write_overlay(
        "workbench.env", {**WORKBENCH_SWITCHES, **web_overlay()},
        "The workbench switches that Metorite production turns on, and its web build\n"
        f"# switches (NEXT_PUBLIC_*, read from app.metorite.com on {WEB_SNAPSHOT}).",
        "aroh-metorite-parity", "the workbench env", when,
    )


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[1] == "--web-only":
        write_workbench(argv[2])
        return 0
    if len(argv) == 3 and argv[1] == "--edge-only":
        write_edge(argv[2])
        return 0
    if len(argv) != 3:
        print("usage: snapshot.py <dump file> <snapshot date, such as 2026-12-15>", file=sys.stderr)
        return 2
    values = parse(Path(argv[1]).read_text(encoding="utf-8"))
    for name in write(values, argv[2]):
        print(f"not copied: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
