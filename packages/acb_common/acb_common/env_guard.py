"""The one rule for a write to the deployment environment.

Four surfaces write ``os.environ`` and the env file of the box: the
Integrations routes (``gateway/routes/integrations.py``), the OAuth token
writer (``gateway/routes/oauth.py``), the Models routes
(``gateway/routes/settings.py::_write_env_key``), and the startup load of the
credential store (``acb_llm/key_store.py``). On the box the env file is
``/opt/acb/app/.env``. It is the ``EnvironmentFile`` of ``acb-gateway.service``.
Since WS-49 BH-6 no root unit loads it:
``scripts/root_env.sh`` copies the names of
``deploy/hostinger/root_env_names.txt`` from it into ``/etc/acb/root.env``,
which ``acb-backup.service`` and compose read. One process env and one file
serve every organization, so a write here changes the deployment.

This module holds the rule, and it holds no I/O. A caller asks it, and then
the caller refuses. Do not copy a rule into a route. A second copy of a
security rule misses the next fix.

⚠️ **The deny list is NOT the gate** (security fix round 1, 2026-10-05). It
can never be complete. The gate is an allowlist in the gateway:
``integrations.BUILTIN_ENV_KEYS``, the keys that a built-in setup guide
declares. This list is defence in depth behind it.

Three parts:

* ``control_problem`` (layer A). A key or a value that holds a control
  character, a format character or a line separator is refused. A newline in
  a value adds a line to the file, and systemd reads the last line of a key.
  ``str.splitlines`` also breaks on U+2028, U+0085, ``\\x0b``, ``\\x0c`` and
  ``\\x1c`` to ``\\x1e``, so a value that holds one of them is a line break
  that waits for the next rewrite.
* ``value_problem`` (layer A, the length cap and the file form). A value is
  ``MAX_VALUE_BYTES`` (4096) bytes at most. A value over 128 KiB in
  ``os.environ`` makes every subprocess start fail with E2BIG. The writer puts
  ``KEY=value`` into the file with no quotes, and it must stay so, because
  other readers parse the file line by line. So a value may hold only the
  characters that systemd, ``bash`` (``source``), python-dotenv and Docker
  Compose all read as themselves in an unquoted value. A space ends the
  assignment in ``bash`` and runs the next word as a command. ``$``, a
  backtick, a quote, a backslash, ``;``, ``&``, ``|``, ``<``, ``>``, ``(`` and
  ``)`` are code to the shell. A first ``~``, a ``~`` after ``:`` and a first
  ``#`` change the value in one reader or another. Decision recorded
  2026-10-05: refuse, and do not quote. Quotes would add a second form to a
  file that readers parse by hand, and this change only removes ability.
* ``is_platform_env`` (layer B). The names that no tenant route may write.
  The list comes from ``acb_common/settings.py``, ``.env.example``,
  ``deploy/``, the key names that the specs record for the box, the process
  environment that Python, Go, Node, git, the dynamic linker, the shell,
  uvicorn and the HTTP clients read, and every literal env name that the code
  reads. Two tests hold it: one sorts every ``Settings`` field, and one scans
  every literal env read in the code (``test_integrations_env_hardening.py``).
  A name that is neither on this list nor in the built-in allowlist fails
  them.

The wider fix is per-request provider credentials, owner gate §6 (f) of
``project-docs/work_plan.md``. Until then, these rules narrow the write.
"""
from __future__ import annotations

import re
import unicodedata

__all__ = [
    "KEY_SHAPE",
    "MAX_VALUE_BYTES",
    "PLATFORM_ENV_NAMES",
    "PLATFORM_ENV_PREFIXES",
    "PLATFORM_ENV_SUFFIXES",
    "EnvWriteRefused",
    "check_env_write",
    "control_problem",
    "is_platform_env",
    "value_problem",
]

#: The shape of a key that a writer may put into the env file.
#: ``fullmatch`` only: ``re.match`` with ``$`` accepts a trailing newline.
KEY_SHAPE = re.compile(r"[A-Z][A-Z0-9_]{1,100}")

#: The largest value, in UTF-8 bytes, that any writer puts into the env file
#: or into ``os.environ``. No credential comes near it. A value over 128 KiB
#: in the environment makes every ``execve`` fail with E2BIG.
MAX_VALUE_BYTES = 4096

#: Unicode categories that are never part of a credential. ``Cc`` holds NUL,
#: TAB, LF, CR, VT, FF, the C1 set and U+0085. ``Zl`` and ``Zp`` are U+2028 and
#: U+2029. ``Cf`` holds U+FEFF, which systemd refuses, and the bidi controls.
#: ``Cs`` is a lone surrogate, which UTF-8 cannot encode. ``Cn`` holds the
#: noncharacters, which systemd refuses. ``Co`` is private use.
_CONTROL_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})

#: Characters that the shell reads as code or as a word break in
#: ``KEY=value``. Each one either runs a command under ``source`` or makes
#: two readers disagree about the value.
_SHELL_SPECIAL = frozenset(" $`\\'\";&|<>()")

# ── Layer B: the platform names ─────────────────────────────────────────────
#
# Matched case-insensitively after strip, because Settings reads the
# environment with ``case_sensitive=False``. Err on the side of refusing. A
# refused integration key is a bug report. A written platform key is an
# outage or a breach.
#
# ⚠️ No entry here may match a key of ``integrations.BUILTIN_ENV_KEYS``, or a
# tenant can no longer save that integration. A test checks it.

#: Exact names.
PLATFORM_ENV_NAMES: frozenset[str] = frozenset({
    # Database, cache and graph.
    "DATABASE_URL", "REDIS_URL", "CC_DSN", "APP_DB", "DBS",
    # What `tenant_session` does with an aborted transaction (H-249).
    "TENANT_SESSION_ABORT_MODE",
    # What a service does at start with an empty or public secret (task 574).
    "SECRET_STARTUP_CHECK",
    # The sign-up rules of a deployment (task 6341): the seats of a signup with
    # no team size, the max team size, and whether the state is optional.
    "SIGNUP_DEFAULT_CORE_SEATS",
    "SIGNUP_MAX_TEAM_SIZE",
    "SIGNUP_STATE_OPTIONAL",
    # What the agent import gate does with a spawn off the env allowlist (task 691).
    "AGENT_ENV_GATE",
    # Sign-in and access. EXECUTIVE_EMAILS grants the EXECUTIVE role, and
    # ALLOWED_EMAIL_DOMAIN says which addresses are the company's. It labels
    # an address and never refuses a sign-in (acb_auth deps.py, task 6315).
    "ALLOWED_EMAIL_DOMAIN", "EXECUTIVE_EMAILS", "ACCESS_LEGACY_FALLBACK",
    "IDENTITY_CUTOVER", "SELF_MUTATION_DISABLED", "WORKSPACE_BASE_DOMAIN",
    "SHARED_TOKEN",
    # LD-8b: the member a local dev_up.sh --data prod stack signs in as. It is read
    # only when auth is off (gateway.ts), and no chat setup may write it.
    "DEV_SIGNED_IN_EMAIL",
    # The mail apps are the deployment's (D-EM-1). MICROSOFT_TENANT_ID pins
    # the directory of the Microsoft app, a per-deployment decision
    # (deploy.sh, H-13(a)). GOOGLE_CLIENT_* was the app of the retired
    # `google` entry of oauth.py (removed by WS-17 EM-G11b). The names stay
    # refused, so that no tenant can set a Google client on the box.
    "MICROSOFT_TENANT_ID", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
    "GOOGLE_APPLICATION_CREDENTIALS",
    # Operator-only keys of the built-in guides. ZOHO_REGION picks the Zoho
    # data-centre domain. SMTP_USE_TLS sets the transport of the SMTP host.
    # GMAIL_DEFAULT_USER picked the mailbox that the Gmail service account
    # impersonated (round 2). WS-17 EM-G11b removed that path, and the name
    # stays refused, so that a tenant cannot bring it back by a write.
    # GMAIL_SA_JSON_PATH is refused by the `_PATH` suffix.
    "ZOHO_REGION", "SMTP_USE_TLS", "GMAIL_DEFAULT_USER",
    # LLM and speech provider keys. Only the operator sets them, in the env
    # file of the box. No route writes them to the env file or ``os.environ``.
    # A BYOK save writes the key store of its own organization only, and it
    # passes them as ``owned`` to the value check alone (D58.2, task 625).
    "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY",
    "GROQ_API_KEY", "MISTRAL_API_KEY", "TOGETHER_API_KEY", "OPENROUTER_API_KEY",
    "GITHUB_COPILOT_TOKEN",
    # Runtime settings of the deployment.
    "LOG_LEVEL", "LOG", "LLM_USAGE_AUDIT", "PROJECTS_IMPORT",
    # AROH-3 (task 4240): the brand of the whole deployment. Only the
    # operator sets it, at build time for the Next apps.
    "BRAND",
    "AGENTS_CLONE_DIR", "GITHUB_INSTALLATION_ID", "GITHUB_ORG",
    "GITHUB_BOT_NAME", "GITHUB_BOT_EMAIL", "GITHUB_PAT",
    # H-363: the read credential of the agent clones. Only the operator sets it.
    "GITHUB_READ_TOKEN",
    "ENABLE_INSTRUMENTATION", "CI",
    # GitHub Actions sets it on a runner. The Windows installer test of the daily sweep reads it.
    "GITHUB_ACTIONS",
    # WS-45 (D90): the agents that the tier policy covers. It moves what an
    # organization pays, so only the operator writes it (ai_tier_routing.md).
    "AI_TIER_ROUTING",
    # Chat speed (2026-10-25): the covered agents whose auto chat turns run
    # with thinking off. It changes how a model answers, so only the
    # operator writes it.
    "AI_REASONING_OFF_AGENTS",
    # Chat speed (2026-10-30): the covered agents whose first chat request
    # starts before the turn-kind answer. A restart can bill a prompt twice,
    # so only the operator writes it (ai_tier_routing.md §13.1).
    "AI_TURN_KIND_PARALLEL",
    # Chat speed (task 3592): the orgs whose delegated runs ask no turn-kind
    # question. It moves the tier that such a run pays for, so only the
    # operator writes it (ai_tier_routing.md §4.3).
    "AI_TURN_KIND_NOWAIT_ORGS",
    # Task 7226: the orgs whose question about the books of an accounting connector
    # takes `tier-powerful`. It moves what an organization pays, so only the
    # operator writes it (ai_tier_routing.md §4.3b).
    "AI_ACCOUNTING_TIER_ORGS",
    # WS-48 N1 (D93): the agents that hold `narrow_and_read`. It moves what
    # an organization pays, so only the operator writes it
    # (data_narrowing_pipeline.md §11).
    "NARROWING_AGENTS",
    # WS-67 OA-7a: the tool packs of the one assistant, and the orgs that may
    # use them. A pack moves the egress guards and spends model tokens, so
    # only the owner writes them (work_plan.md §6 D4). The `TOOL_` prefix
    # covers both too.
    "TOOL_PACKS", "TOOL_PACKS_ORGS",
    # WS-67 TS-2a (D222): the orgs whose chat holds `find_tools`. A found tool
    # moves what the chat can do and spends model tokens, so only the owner
    # writes it (work_plan.md §6 D4). The `TOOL_` prefix covers it too.
    "TOOL_SEARCH_ORGS",
    # Task 6959: TRIAL_NOTICE_HIDDEN hides the free-trial notice of the
    # workbench for every company of the box, so only the deploy sets it.
    "TRIAL_NOTICE_HIDDEN",
    # STL-1 (D244): the orgs whose chat loads packs with no count of packs and
    # a guard of 128 tools. It moves what the chat can do and spends model
    # tokens, so only the owner writes it (work_plan.md §6 D4).
    "SEAMLESS_TOOLS_ORGS",
    # WS-DATA DATA-2a (task 5408): the orgs whose chat may fetch rows to a
    # dataset, and the life of a dataset. Both move what the platform stores
    # for a tenant, so only the owner writes them.
    "DATASETS_ORGS", "DATASET_TTL_HOURS",
    # Task 3559: the folder where the touch-target e2e spec writes its report
    # (workbench/control_plane/e2e/touch-targets.spec.ts). A test-only read of
    # the test runner. No integration may write it.
    "TOUCH_OUT",
    # STU-MAPS 11c (task 6242): the street map file that the map e2e harness
    # serves in place of the fixture (workbench/control_plane/e2e/maps/
    # mapHarness.ts). A test-only read of the test runner. No integration may
    # write it.
    "MAPS_TILES",
    # STU-MAPS MAPS-1a D1 and D6 (task 6249): the orgs whose Studio screens and
    # chat draw a map, and the path of the street map file on the box. The
    # path names a file of the deployment, so only the operator writes them.
    # The `CRM_` prefix covers CRM_MAP_ORGS.
    "MAPS_ORGS", "MAPS_PMTILES_PATH",
    # STU-MAPS MAPS-3a D1 (task 6251): the orgs whose chat takes a place name on
    # a map, from the table of the gateway. Only the operator writes it.
    "MAPS_PLACE_ORGS",
    # STU-MAPS MAPS-2 D1 and D2 (task 6250): the orgs whose Studio screens may
    # ask for a road route, and the key of hosted openrouteservice. A route
    # sends coordinates to a third party, so only the owner writes them.
    "MAPS_ROUTE_ORGS", "MAPS_ORS_API_KEY",
    # WS-FIND FIND-2 (find_engine.md section 8): the orgs whose search hits say
    # how they matched. It changes the order and the text of each answer, so
    # only the owner writes it (work_plan.md section 6 D4).
    "FIND_ORGS",
    # WS-FIND HRD-21 (find_engine.md section 8): the orgs whose search reads
    # the member's own past chats. It puts the text of old chats into a run,
    # so only the owner writes it. The `CHAT_` prefix covers it too, and the
    # exact name keeps the fence if that prefix ever narrows.
    "CHAT_SEARCH_ORGS",
    # WS-FIND FIND-7 (find_engine.md section 5.5): the "not found" check of a
    # chat answer. `on` gives the chat one more pass and spends model tokens,
    # so only the owner writes it (D-FIND-8).
    "FIND_CLAIM_CHECK",
    # chat_failure_modes.md section 6 HRD-17e-1: the orgs whose chat save
    # keeps the longer stored reply, and the orgs that only log it. It changes
    # what a save writes, so only the operator writes it. The `CHAT_` prefix
    # covers both too.
    "CHAT_NO_SHRINK_ORGS", "CHAT_NO_SHRINK_SHADOW_ORGS",
    # WS-67 OA-8f: the floor trim of the orchestrator. It changes the tool list
    # of each turn, so only the owner writes it.
    "ORCHESTRATOR_FLOOR_TRIM",
    # WS-67 OA-9b: the orgs whose main assistant may spawn sub-agents. Each
    # child spends model tokens at the org's cost, so only the owner writes it
    # (work_plan.md §6 D4).
    "SPAWN_SUBAGENTS_ORGS",
    # WS-DATA DATA-3b-1 (task 5416): the orgs whose spawn job may name
    # `data_query`. It moves which tools a sub-agent holds, so only the owner
    # writes it (work_plan.md §6 D4).
    "SUBAGENT_DATA_TOOLS_ORGS",
    # RSA-2 (one_assistant_context.md §10.8): the orgs whose chat runs with no
    # Email or Projects specialist. It moves what the chat can do, so only the
    # owner writes it (work_plan.md §6 D4). The name has no `TOOL_` prefix, so
    # no prefix covers it.
    "SPECIALISTS_RETIRED_ORGS",
    # Task 6390 (AROH-GEMINI 3): the orgs whose spreadsheet export lifts a
    # nested "filters" object of a query source. It changes what a tool
    # sends, so only the operator writes it.
    "SPREADSHEET_NESTED_FILTERS_ORGS",
    # PAR-8b (chat_parity.md section 6.4): the orgs whose main assistant holds the
    # five Home tools. They join each request, so only the owner writes it.
    "HOME_TOOLS_ORGS",
    # OB-15a (onboarding.md): the orgs whose Get started card has "Connect your
    # work". The owner approves the flip, so only the operator writes it.
    "CONNECT_SURFACES_ORGS",
    # OB-5 (onboarding.md): the orgs whose chat reads the setup steps. The owner
    # approves the flip, so only the operator writes it.
    "SETUP_CHAT_ORGS",
    # SH-12 (personalization.md §18.15): the orgs whose admins read the setup list
    # of the company. The owner approves the flip, so only the operator writes it.
    "SETUP_HEALTH_ORGS",
    # AP-10b (waiting_on_me.md §8): the orgs whose chat reads what waits on the
    # member. The owner approves the flip, so only the operator writes it.
    "WAITING_CHAT_ORGS",
    # SGN-7 (signin_and_joining.md §7): the orgs whose person with no free seat
    # reads the waiting card. It changes a sign-in, so only the operator writes it.
    "SEAT_WAITING_ORGS",
    # USG-2 (operator_usage_analytics.md §8): the orgs whose use of the modules is
    # recorded by person. The privacy notice comes first, so only the operator writes it.
    "USAGE_PRESENCE_ORGS",
    # WS-67 RX-1: the orgs where a chat that read outside mail keeps the writes
    # that a card shows. It moves a guard, so only the operator writes it.
    "HELD_CARD_WRITES_ORGS",
    # one_assistant_context.md §9.4 WT-6a: the orgs where a held chat keeps
    # the two archive tools of class C. It moves a guard, so only the owner
    # writes it (work_plan.md §6 D4).
    "HELD_CLASS_C_ORGS",
    # one_assistant_context.md §9 WT-1: the orgs where a member may continue
    # a held chat in a fresh chat. It opens a way around a hold, so only the
    # owner writes it (work_plan.md §6 D4).
    "CHAT_CONTINUE_ORGS",
    # chat_organization.md §7.4 CO-19a: the orgs where a member may move a
    # typed message to a new chat. It changes the chat of each member, so
    # only the operator writes it. The `CHAT_` prefix covers it too.
    "CHAT_MOVE_ORGS",
    # chat_organization.md §7.4 CO-19b: the orgs where the chat offers the
    # move for a message that looks like a new request. Only the operator
    # writes it.
    "CHAT_MOVE_OFFER_ORGS",
    # proactive_reach.md §19.2 NDG-1: the orgs whose new chat lists the open
    # items of My Day. Only the operator writes it.
    "NEW_CHAT_ITEMS_ORGS",
    # chat_run_continuity.md §8 WAIT-1a: the orgs whose My Day shows a chat
    # question that waits. Only the operator writes it.
    "MY_DAY_CHAT_ORGS",
    # projects_ai_chat.md §31 VOX-1: the orgs whose chat shows the mic. Each
    # clip draws AI credits, so only the operator writes it.
    "CHAT_VOICE_ORGS",
    # signin_and_joining.md §7 SGN-3: the orgs that a person can join by the
    # mail domain. It decides who becomes a member, so only the operator
    # writes it.
    "DOMAIN_JOIN_ORGS",
    # projects_ai_chat.md §24.13 (task 5843): the orgs whose chat run reads
    # the rule of the step lines. It changes the prompt of each turn, so only
    # the operator writes it. The `CHAT_` prefix covers it too, and the exact
    # name keeps the fence if that prefix ever narrows.
    "CHAT_STEP_NARRATION_ORGS",
    # my_day_command_centre.md §9.2 (WS-MDC CC-2): the orgs where the Today
    # chip reads the one Today predicate. It changes what each member sees, so
    # only the owner writes it (gate enforcement-flip).
    "TODAY_RULE_ORGS",
    # §18.10: the orgs whose chat shows a new mail on the card that the member
    # edits. It changes the card of a send, so only the operator writes it.
    "EMAIL_EDIT_CARD_ORGS",
    # Task 5648: the orgs whose IMAP mail takes the thread of its
    # conversation. It changes the thread of stored mail, so only the
    # operator writes it.
    "EMAIL_IMAP_THREADING_ORGS",
    # §18.9.2 (task 6226): the orgs where a late Approve of the plain send
    # card sends its recorded mail. It sends mail, so only the operator writes
    # it. The `CHAT_` prefix covers it too.
    "CHAT_LATE_PLAIN_SEND_ORGS",
    # §18.9.2 (task 5668): the orgs where a late Approve of a forward card or
    # of a draft card sends its recorded mail. The same reason holds.
    "CHAT_LATE_FORWARD_DRAFT_SEND_ORGS",
    # crm_platform.md CRM-Q30c (task 3868): the orgs whose CRM read tools say
    # how old the Zoho mirror of a module is. It changes what the chat reads
    # for the org, so only the operator writes it. The `CRM_` prefix covers it
    # too, and the exact name keeps the fence if that prefix ever narrows.
    "CRM_MIRROR_AGE_ORGS",
    # semantic_model.md SEM-7: the orgs where the CRM plan checks the kinds
    # measure, join and query, and org_facts serves them. It changes what the
    # chat reads for the org, so only the operator writes it.
    "SEMANTIC_MODEL_ORGS",
    # semantic_model.md SEM-12: the orgs that may write and read the semantic
    # model of a connection. It changes what the chat may read for the org,
    # so only the operator writes it.
    "CONNECTION_MODEL_ORGS",
    # crm_platform.md §18.7, task 3869: the orgs whose Zoho mirror reads each
    # generic module in full once in 7 days. It spends the org's Zoho API
    # credits, so only the operator writes it. The `CRM_` prefix covers it
    # too, and the exact name keeps the fence if that prefix ever narrows.
    "CRM_MODULE_REREAD_ORGS",
    # crm_platform.md CRM-Q34-8 (task 3702): the orgs whose business rules may
    # name a field. It changes what the chat reads for the org, so only the
    # operator writes it. The `CRM_` prefix covers it too, and the exact name
    # keeps the fence if that prefix ever narrows.
    "CRM_RULE_FIELDS_ORGS",
    # proactive_agent.md §13.10, MAP-2 and MAP-3 (tasks 5811 and 5812): the orgs
    # that get the sales stretch of the Company map. It changes what members of
    # the org read, so only the operator writes it (gate enforcement-flip).
    "COMPANY_MAP_ORGS",
    # api_connections.md API-1 (D-API-8): the orgs whose chat may call an
    # outside API through a connection. It opens an egress path for the org,
    # so only the operator writes it.
    "API_CONNECTIONS_ORGS",
    # api_connections.md API-4: the orgs whose chat holds the API tools. It
    # opens an egress path for the chat of the org, so only the operator
    # writes it.
    "API_CHAT_ORGS",
    # api_connections.md API-8a S3b: the orgs whose admins may connect an API
    # template of their own. It opens an egress path to a host that an admin
    # gives, so only the operator writes it.
    "API_DISCOVERY_ORGS",
    # api_connections.md §2.11, FLOW-4: the orgs whose reconnect of Zoho Books
    # takes the organization of the row with no pick. The owner approves the
    # flip, so only the operator writes it.
    "API_RECONNECT_ORGS",
    # crm_connectors.md MIR-1b: the orgs whose admins may run the Salesforce
    # mirror. It reads a third party's records into Metorite and spends the
    # org's Salesforce API calls, so only the operator writes it.
    "SALESFORCE_MIRROR_ORGS",
    # integrations_console.md §3.9 ACC-1: the orgs whose admins may set who
    # can use each integration. It opens an access-control route for the org,
    # so only the operator writes it.
    "INTEGRATION_ACCESS_ORGS",
    # integrations_console.md §3.8.4 LNK-2: the orgs whose admins may approve
    # the pairing of a program on a customer's machine. It opens a credential
    # path for the org, so only the owner writes it.
    "LINK_CONNECTOR_ORGS",
    # integrations_console.md §3.8.15.7 BC-OP-4a: the orgs whose admins may
    # approve and use the Business Central kind of a local connector. It
    # opens a path to a customer's ERP data, so only the owner writes it.
    "BC_CONNECTOR_ORGS",
    # WS-LNK LNK-5: LINK_DOWNLOAD_ON opens the public download of the program
    # on the agent edge, and CONNECTOR_DIST_DIR names the folder that holds the
    # files. A wrong folder serves files to the public, so only the owner
    # writes them.
    "LINK_DOWNLOAD_ON", "CONNECTOR_DIST_DIR",
    # APP-4b: FOREMAN_UPDATE_ON opens the public update files of the Foreman on
    # the agent edge, and FOREMAN_DIST_DIR names their folder. A wrong folder
    # serves files to the public, so only the owner writes them.
    "FOREMAN_UPDATE_ON", "FOREMAN_DIST_DIR",
    # CONN-11f: LINK_DOWNLOAD_MACOS_ON adds the macOS package to that public
    # download. The owner writes it, as for LINK_DOWNLOAD_ON.
    "LINK_DOWNLOAD_MACOS_ON",
    # WS-LNK LCJ-1: CONNECT_GUIDE_ORGS shows the guided connect dialogs of a
    # local connector in the Add menu of an org. The owner previews them
    # first, so only the owner writes it.
    "CONNECT_GUIDE_ORGS",
    # crm_conversational.md CRM-M10, STU-O1 (task 1506): the orgs whose public
    # doors answer with no sign-in. It opens a surface to the internet for the
    # org, so only the owner writes it.
    "PUBLIC_DOOR_ORGS",
    # STU-O1 (task 1506): the proxies whose X-Real-IP the public door trusts.
    # A wrong entry lets a caller pick the address that the limiter counts,
    # so only the operator writes it.
    "PUBLIC_DOOR_TRUSTED_PROXIES",
    # Task 4701: the orgs whose console draws the new integrations catalog.
    # It changes what each member of the org sees, so only the operator writes
    # it.
    "INTEGRATIONS_CATALOG_ORGS",
    # navigation_shell.md §4.6 (AH-1, task 5128): the orgs whose sidebar opens
    # an app on its Home. It changes what each member of the org sees, so only
    # the operator writes it.
    "APP_HOME_ORGS",
    # projects_ai_chat.md §32 EAC-1: the orgs whose chat shows the card of a
    # new task as a form that the member edits. It changes what a card writes,
    # so only the operator writes it.
    "PROJECT_EDIT_CARD_ORGS",
    # email_app_master_plan.md §6.6: the orgs whose Email app shows Mark done.
    # It changes which threads the automation may move, so only the operator
    # writes it. The `EMAIL_` prefix covers it too, and the exact name keeps
    # the fence if that prefix ever narrows.
    "EMAIL_MARK_DONE_ORGS",
    # email_app_master_plan.md §6.6, task 6501: the orgs whose label learner
    # ignores an old label that a late sync read. It changes which status a
    # label of the mail client sets, so only the operator writes it.
    "EMAIL_STALE_LABEL_ORGS",
    # email_app_master_plan.md §6.6.1, task 6680: the orgs whose label learner
    # ignores a label change of Metorite. It changes which rules the learner
    # teaches, so only the operator writes it.
    "EMAIL_OWN_LABEL_ORGS",
    # Task 5636: the orgs whose mailboxes get the preset rules and Auto-run
    # ON by default. It starts automatic writes in members' mailboxes, so
    # only the operator writes it.
    "EMAIL_DEFAULT_RULES_ORGS",
    # WS-17 task 1966: the orgs whose Outlook push watches all mail. It changes
    # what Microsoft sends to the box, so only the operator writes it.
    "OUTLOOK_ALL_MAIL_WEBHOOK_ORGS",
    # OB-16a (onboarding.md): the orgs whose members get the Reconnect rows on
    # My Day. The owner approves the flip, so only the operator writes it.
    "OWN_RECONNECT_ORGS",
    # WS-17 SG-2: the orgs whose mailboxes may use a layout signature. It
    # changes the signature of each send, so only the operator writes it. The
    # `EMAIL_` prefix covers it too, and the exact name keeps the fence if that
    # prefix ever narrows.
    "EMAIL_SIGNATURE_TEMPLATES_ORGS",
    # WS-17 SG-3e: the orgs whose mailboxes keep the last pasted signatures. It
    # changes the signature of a send, so only the operator writes it.
    "EMAIL_SIGNATURE_EARLIER_CUSTOM_ORGS",
    # WS-63 PZ-33: the orgs that get a summary of each private chat. The job
    # spends the org's AI credits with no request of the member, so only the
    # owner writes it (D-PZ-35). The `ASSISTANT_PROFILE_` prefix below does
    # not cover it.
    "ASSISTANT_CHAT_SUMMARY_ORGS",
    # CSY-1: the orgs whose chat gets the "Connected systems" block. It adds
    # the admin's text about each server to the context, so only the operator
    # writes it.
    "CONNECTED_SYSTEMS_ORGS",
    # Task 7193: the orgs whose chat limits its calls to an MCP server, and
    # sends a read again after a 429. It changes what each turn sends to the
    # server, so only the operator writes it.
    "MCP_CALL_PACE_ORGS",
    # Task 7226: the orgs whose block also says how to use an answer. It adds text
    # to the context of each turn, so only the operator writes it.
    "CONNECTOR_ANSWER_RULES_ORGS",
    # Task 7239: the orgs whose local connector answers the box counts. It adds a
    # Redis write to each call, so only the operator writes it.
    "CONNECTOR_HEALTH_ORGS",
    # CSY-11: the orgs whose chat connects its MCP servers at the same time,
    # with one retry. It changes the time and the reach of each turn, so only
    # the operator writes it.
    "MCP_CONNECT_RETRY_ORGS",
    # Task 6410: the orgs whose chat reuses the tools/list answer of an MCP
    # server for 300 s. It changes what each turn sends to the server, so only
    # the operator writes it.
    "MCP_LIST_CACHE_ORGS",
    # Task 7228: the orgs whose chat defers the connect of a program on a
    # customer's machine, and the orgs whose stored chat keeps a large tool
    # answer as a handle. Each changes what a turn sends, so only the operator
    # writes it.
    "MCP_LINK_LAZY_ORGS",
    "CHAT_RESULT_SHRINK_ORGS",
    # Task 6214: the orgs whose vector read of a large mailbox reads the bits
    # table and not the HNSW index. It moves a tenant read, so only the
    # operator writes it.
    "MAIL_SEARCH_BITS_ORGS",
    # FS-5b (task 5873, D264): the orgs whose keyword mail read takes its
    # candidates from the GIN index, through the one SECURITY DEFINER
    # function of migration 670. It moves a tenant read, so only the
    # operator writes it.
    "MAIL_SEARCH_INDEX_ORGS",
    # Task 6027: the orgs whose vector read of company search takes the
    # exact read or the quantized index of migration 733. It moves a tenant
    # read, so only the operator writes it.
    "MAIL_SEARCH_VECTOR_ORGS",
    # FS-2 (task 5829): the orgs whose chat full-text mail read goes in
    # windows, with a time budget. It changes what the read returns, so only
    # the operator writes it.
    "MAIL_SEARCH_WINDOWS_ORGS",
    # Task 6178: the orgs whose drafts find their Sent examples with the
    # vector read of company search. It moves a tenant read, so only the operator writes it.
    "MAIL_SENT_VECTOR_ORGS",
    # CSY-4: the orgs where a turn that names a connected server evicts a
    # sticky mail pack. It moves the precedence of a mail rule, so only the
    # owner writes it.
    "MCP_MAIL_PRECEDENCE_ORGS",
    # PERM-1 (task 5527): the orgs where a read of a granted MCP server or
    # API connection runs with no card after the chat read mail. It moves a
    # security rule, so only the operator writes it.
    "PERM_READ_GRANT_ORGS",
    # IN-8e (integrations_console.md §3.6.12): the orgs whose admin may give
    # the org's own OAuth client for an MCP server. It opens a path for a
    # client secret, so only the owner writes it.
    "MCP_OAUTH_OWN_CLIENT_ORGS",
    # CSY-12: the orgs whose chat keeps the health of each MCP server, skips
    # a server that stopped answering, and rings the bell of its admin. It
    # changes the reach of each turn, so only the operator writes it.
    "MCP_SERVER_HEALTH_ORGS",
    # INT-WALK-2 (integrations_console.md §3.5): the orgs whose console shows
    # the last Test of an MCP row. It changes what an admin reads about each
    # server, so only the operator writes it.
    "MCP_TEST_STATE_ORGS",
    # INT-SEC-1 release 1 (integrations_console.md §3.4): the orgs whose MCP
    # writers seal the full server URL in the credential blob. It changes where
    # a secret is stored, so only the operator writes it.
    "MCP_URL_SEALED_ORGS",
    # INT-SEC-1 release 2 (integrations_console.md §3.4): the orgs whose MCP
    # writers keep only the mask of the server URL in the plain meta. It
    # changes where a secret is stored, so only the operator writes it.
    "MCP_URL_MASK_ONLY_ORGS",
    # WS-63 PZ-34: the orgs whose chat opens with the briefing block. It puts
    # the member's other chats into a run, so only the operator writes it. The
    # `ASSISTANT_PROFILE_` prefix below does not cover it.
    "ASSISTANT_BRIEFING_ORGS",
    # WS-63 PZ-43: the orgs where a member sets a birthday and festivals and
    # the chat greets on the day. It adds a line to each turn, so only the
    # operator writes it.
    "CELEBRATIONS_ORGS",
    # WS-63 PZ-40: the orgs where the name question offers forms of address
    # and the block keeps the chosen form as written. It adds a line to each
    # turn, so only the operator writes it.
    "ADDRESS_FORMS_ORGS",
    # H-328 part (b): the orgs whose unattended workflow runs may start. A run
    # can send mail or WhatsApp and spend credits with no person present, so
    # only the operator writes it. The `WORKFLOW_` prefix covers it too, and
    # the exact name keeps the fence if that prefix ever narrows.
    "WORKFLOW_UNATTENDED_ORGS",
    # WS-ALN ALN-2a: DECISIONS_ORGS opens "one person decides" for an org. A
    # tenant that set it could open the bell row for every org on the box.
    "DECISIONS_ORGS",
    # WS-AUTO AUTO-7b: AUTO_PARK_ORGS parks the gate of an unattended run on a
    # decision of the workflow's owner. It moves who settles a run, so only
    # the operator writes it.
    "AUTO_PARK_ORGS",
    # WS-AUTO AUTO-8a: HEADLESS_TURN_ORGS opens the capped headless turn for an
    # org. A turn spends the member's AI credits with no person present, so
    # only the owner writes it.
    "HEADLESS_TURN_ORGS",
    # WS-MCP SW-31a: AGENT_GUIDANCE_ORGS opens the org's written rules for
    # agents. The text reaches every agent session of the org, so a tenant
    # must not open it for another org.
    "AGENT_GUIDANCE_ORGS",
    # WS-MCP SW-94: AGENT_POLICY_ORGS opens the policy store of agent work. A
    # policy can pause the agents of an org and set how strict a refusal is,
    # so a tenant must not open it for another org.
    "AGENT_POLICY_ORGS",
    # WS-MCP PB-2: PLAYBOOK_ORGS opens the orchestration playbook prompts,
    # resources and the default guidance block. It is Metorite's own text and
    # it reaches every agent session of the org, so only the operator writes it.
    "PLAYBOOK_ORGS",
    # FLEET-10a: FLEET_PLAYBOOK_ORGS is the second flag of the fleet page and
    # of run_my_fleet. The text tells an agent how to switch accounts on a
    # machine, so only the operator writes it.
    "FLEET_PLAYBOOK_ORGS",
    # FORGE-2: FORGE_PLAYBOOK_ORGS is the second flag of the topic `foreman`.
    # The text tells an agent to start other agents on the machine, so only the
    # operator writes it.
    "FORGE_PLAYBOOK_ORGS",
    # SW-68a: MY_WORK_PLAN_ORDER_ORGS turns on the plan order of `my_work`. It
    # changes which task an agent takes first, so only the operator writes it.
    "MY_WORK_PLAN_ORDER_ORGS",
    # WS-OPS OPM-1: OPS_APPS_ORGS opens the Operations listings for an org. A
    # tenant that set it could open them for every org on the box.
    "OPS_APPS_ORGS",
    # FORGE-W4: AGENT_CHAT_START_ORGS lets the chat of an org start a coding
    # agent on a machine of the member. A tenant that set it could open it for
    # every org on the box, so only the operator writes it.
    "AGENT_CHAT_START_ORGS",
    # SW-45: AGENT_CLAIM_SCOPE_MODES warns on or refuses an agent claim outside
    # the member's own apps. A tenant that set it would change the claims of
    # every org, so only the operator writes it.
    "AGENT_CLAIM_SCOPE_MODES",
    # LBB-2: CLAIM_GATE_ORGS refuses an agent's claim of new work while its
    # old pull requests wait, and CLAIM_GATE_SHADOW_ORGS only logs it. A tenant
    # that set either would change the claims of every org, so only the
    # operator writes them.
    "CLAIM_GATE_ORGS", "CLAIM_GATE_SHADOW_ORGS",
    # WS-ALN ALN-1: the orgs whose task writes enqueue an `align.check` job.
    # A queued row waits for the worker, so only the operator writes it
    # (project_alignment.md §5 item 8).
    "ALIGN_JOBS_ORGS",
    # WS-ALN ALN-4: AUTHORITY_PINS_ORGS opens the pin of a Knowledge page to a
    # project for an org. A pin changes what a finding quotes, so only the
    # owner writes it.
    "AUTHORITY_PINS_ORGS",
    # WS-39 LP-1a: PROJECTS_UPDATES_ORGS opens the project updates for an org.
    # An update reaches each member who sees the project, so a tenant must not
    # open it for another org.
    "PROJECTS_UPDATES_ORGS",
    # WS-39 LOG-1: PROJECTS_HISTORY_ORGS opens the history of a project for an
    # org. A tenant must not open it for another org, so only the operator
    # writes it.
    "PROJECTS_HISTORY_ORGS",
    # WS-39 LOG-6: PROJECTS_DELETED_LOOKUP_ORGS opens the lookup of deleted work
    # for the admins of an org. Only the operator writes it.
    "PROJECTS_DELETED_LOOKUP_ORGS",
    # SP-8a: EPIC_CONTRACT_ORGS opens the contract of an epic for an org. A
    # tenant must not open it for another org, so only the owner writes it.
    "EPIC_CONTRACT_ORGS",
    # WS-KG KG-20: GRAPH_CONNECTION_ORGS opens the nightly read of the Zoho
    # Books customers of an org into graph edges. A tenant must not open it
    # for another org, so only the operator writes it.
    "GRAPH_CONNECTION_ORGS",
    # WS-KG KG-21: GRAPH_KEYS_ORGS turns on the E.164 phone key of the graph
    # sweep for an org. A tenant must not open it for another org, so only the
    # operator writes it.
    "GRAPH_KEYS_ORGS",
    # WS-STU BRAIN-7: GRAPH_STUDIO_ORGS writes the links of the Studio records
    # of an org into the graph, and shows them in company search. A tenant must
    # not open it for another org, so only the operator writes it.
    "GRAPH_STUDIO_ORGS",
    # WS-KG KG-22a: GRAPH_NAME_MATCH_ORGS turns on the name scorer of the
    # graph sweep for an org. A tenant must not open it for another org, so
    # only the operator writes it.
    "GRAPH_NAME_MATCH_ORGS",
    # WS-KG KG-23a: GRAPH_REVIEW_ORGS opens the graph review routes, which
    # confirm and remove the links of an org. A tenant must not open it for
    # another org, so only the operator writes it.
    "GRAPH_REVIEW_ORGS",
    # STU BRAIN-8a: STUDIO_CORE_READS_ORGS opens the CRM records and the project
    # tasks of an org to its Studio apps. Only the operator writes it.
    "STUDIO_CORE_READS_ORGS",
    # STU BRAIN-8c: STUDIO_CORE_WRITES_ORGS lets the Studio apps of an org ask for
    # a change of a CRM deal and for a new project task. Only the operator writes it.
    "STUDIO_CORE_WRITES_ORGS",
    # WS-KG KG-4: GRAPH_SWEEP_ORGS opens the nightly sweep that writes graph
    # edges into kb_links for an org. A tenant must not open it for another
    # org, so only the operator writes it.
    "GRAPH_SWEEP_ORGS",
    # WS-KG CI-R1b: GRAPH_SEARCH_ORGS opens the stored edges in company search
    # for an org. A tenant must not open it for another org, so only the
    # operator writes it.
    "GRAPH_SEARCH_ORGS",
    # WS-ALN ALN-5a: PROJECT_RULES_ORGS opens the rules of a project for an
    # org. A rule reaches each agent and each check of the project, so a
    # tenant must not open it for another org.
    "PROJECT_RULES_ORGS",
    # WS-39 SP-1: PROJECTS_SPRINTS_ORGS opens the cycle store of Projects for
    # an org. A tenant must not open it for another org, so only the owner
    # writes it.
    "PROJECTS_SPRINTS_ORGS",
    # WS-39 TPL-1a: PROJECTS_TEMPLATES_ORGS opens the templates of Projects
    # for an org. A tenant must not open it for another org, so only the
    # owner writes it.
    "PROJECTS_TEMPLATES_ORGS",
    # WS-39 WM-5: PROJECTS_GOALS_ORGS opens the Goals of Projects for an org.
    # A tenant must not open it for another org, so only the owner writes it.
    "PROJECTS_GOALS_ORGS",
    # WS-39 EM-2: PROJECTS_PLAN_VIEW_ORGS opens the plan door of Projects for an
    # org. A tenant must not open it for another org, so only the owner writes it.
    "PROJECTS_PLAN_VIEW_ORGS",
    # WS-64 PF-2: PLAIN_FLOW_ORGS opens the guess of a capture for an org. A
    # tenant must not open it for another org, so only the owner writes it.
    "PLAIN_FLOW_ORGS",
    # WS-64 PJM-1: PROJECT_MEMBERS_ORGS changes who may delete and administer
    # a project in an org. A tenant must not set it, so only the owner writes it.
    "PROJECT_MEMBERS_ORGS",
    # WS-39 T-1: TEAMS_ORGS opens the team scope of Projects for an org. A
    # tenant must not open it for another org, so only the owner writes it.
    "TEAMS_ORGS",
    # WS-47 FO-43b (task 5512): TEAM_CHANNELS_ORGS opens the policy API of a
    # team channel for an org. A policy decides what the bot posts in a group,
    # so only the owner writes it (D-CHT-6).
    "TEAM_CHANNELS_ORGS",
    # D271 TC-2a (task 6036): TEAM_CHATS_ORGS opens the history of a work
    # group for an org. A tenant must not open it, so only the owner writes it.
    "TEAM_CHATS_ORGS",
    # TC-9d (task 6328): TEAM_CHATS_DAY_PUSH_ORGS sends a push to the phone of a
    # member each morning. A tenant must not open it, so only the owner writes it.
    "TEAM_CHATS_DAY_PUSH_ORGS",
    # TC-L8 (task 6174): TEAM_CHATS_OFF_ORGS closes Team chats for one company. A
    # tenant must not take itself off it, so only the owner writes it.
    "TEAM_CHATS_OFF_ORGS",
    # D272 TC-WA-1 (task 4485): TEAM_CHATS_CONNECT_ORGS opens Connect WhatsApp
    # and the door of the link service for an org. WA_GROUP_TRIAL_SECRET is
    # the key of the wire, and WA_GROUP_TRIAL_CONTROL is the address of the
    # service. A tenant must not set one, so only the owner writes them.
    "TEAM_CHATS_CONNECT_ORGS",
    # TC-8b (task 6464): TEAM_CHATS_VOICE_ORGS sends the voice notes of a group
    # to a speech service, and the org pays. Only the owner writes it.
    "TEAM_CHATS_VOICE_ORGS",
    # FILES-1a (task 6748): TEAM_CHATS_FILES_ORGS keeps the photos and the files
    # of a group. A tenant must not open it, so only the owner writes it.
    "TEAM_CHATS_FILES_ORGS",
    # FO-71b (task 6168): TEAM_CHATS_REPLY_ORGS lets Mira answer in a WhatsApp
    # group of real people. Only the owner writes it.
    "TEAM_CHATS_REPLY_ORGS",
    # WN-10 (task 7171): WHATSAPP_TEAM_NUMBER_ORGS lets the number of a company
    # write to its team, and WhatsApp can block it. Only the owner writes it.
    "WHATSAPP_TEAM_NUMBER_ORGS",
    # FILES-5a (task 6803): WHATSAPP_BOT_FILES_ORGS keeps the files that a member
    # sends to the bot number, and a model reads them. A speech service gets the
    # voice notes (FILES-5b). Only the owner writes it.
    "WHATSAPP_BOT_FILES_ORGS",
    "WA_GROUP_TRIAL_SECRET",
    "WA_GROUP_TRIAL_CONTROL",
    # FO-70d: the other three names of the link service. The env fence reads
    # its Go code now.
    "WA_GROUP_TRIAL_GATEWAY", "WA_GROUP_TRIAL_KEY_FILE", "WA_GROUP_TRIAL_MAX_DEVICES",
    # AROH-WA (task 6398): WA_BUILD, WA_APP_ENV and WA_UNIT_DROPINS steer the
    # root install of the link service. Only the Aroh deploy sets them, so
    # only the operator writes them.
    "WA_BUILD", "WA_APP_ENV", "WA_UNIT_DROPINS",
    # WS-STU BRAIN-9a: STUDIO_APP_EXPORTS_ORGS lets a Studio app read the records
    # that another Studio app of the org exports. A tenant must not open it for
    # another org, so only the operator writes it.
    "STUDIO_APP_EXPORTS_ORGS",
    # WS-STU SHARE-1c-5 (task 7316): STUDIO_SHARED_TEXT_ASK_ORGS adds a card
    # before a Studio write of the chat. It changes when a member is asked, so
    # only the operator writes it.
    "STUDIO_SHARED_TEXT_ASK_ORGS",
    # WS-MCP MCP-P1b-1: APP_REQUESTS_ORGS opens the approval store of the app
    # door for an org. A request waits for a member and can then run, so only
    # the owner writes it.
    "APP_REQUESTS_ORGS",
    # WS-STU STU-Q15a: MODULE_RUN_ORGS lets the code modules of an org run as
    # a child process on the box. A tenant that set it could run member code
    # for every org, so only the owner writes it.
    "MODULE_RUN_ORGS",
    # WS-55 EA-18a: AGENT_QUESTIONS_ORGS narrows who may answer an agent's
    # question and opens the list of the questions, so only the owner writes
    # it.
    "AGENT_QUESTIONS_ORGS",
    # WS-MCP SW-121: AGENT_ANSWER_ADDRESSEE_ORGS lets only the addressee answer
    # an addressed agent question, so only the owner writes it.
    "AGENT_ANSWER_ADDRESSEE_ORGS",
    # WS-MCP SW-121a: AGENT_ANSWER_STAND_INS_ORGS lets an admin answer an
    # addressed agent question for the addressee, so only the owner writes it.
    "AGENT_ANSWER_STAND_INS_ORGS",
    # WS-MCP SW-48: APP_LEAD_RUNS_ORGS lets the app lead Release and Resume a
    # teammate's agent run. It widens who may write to a run, so only the
    # owner writes it.
    "APP_LEAD_RUNS_ORGS",
    # WS-MCP FORGE-W6: MCP_FILE_UPLOAD_ORGS lets an outside agent attach a
    # file to a task. A tenant must not open it for another org, so only the
    # owner writes it.
    "MCP_FILE_UPLOAD_ORGS",
    # WS-55 CIV-14b: MCP_IMAGE_UPLOAD_ORGS lets an outside agent upload an
    # image to a task and show it on a question. A tenant must not open it
    # for another org, so only the owner writes it.
    "MCP_IMAGE_UPLOAD_ORGS",
    # WS-MCP SW-27c1: SEQUENCE_MARKS_ORGS lets an outside agent mark the
    # numbers of its own run (`mark_number`). Only the owner opens it.
    "SEQUENCE_MARKS_ORGS",
    # WS-55 MCP-G20: the write cap of each agent connection on the box. A
    # tenant that raised it would lift the cap of every org, so only the
    # owner writes it. The AGENT_ prefix covers both too, and the exact
    # names keep the fence if that prefix ever narrows. MCP-G28a adds the
    # row counter of the same cap.
    "AGENT_WRITE_CAP", "AGENT_WRITE_ROW_CAP", "AGENT_WRITE_WINDOW_S",
    # WS-MCP SW-53: GITHUB_APP_ORGS turns the GitHub App on for an org. On,
    # deliveries write the org's pull requests and a merge can move its tasks,
    # so only the owner writes it. The GITHUB_APP_ prefix covers it too.
    "GITHUB_APP_ORGS",
    # WS-SF SF-8a: GITHUB_WRITEBACK_ORGS lets Metorite post comments on the
    # GitHub issues of an org and close them. A tenant must not open it for
    # another org, so only the owner writes it.
    "GITHUB_WRITEBACK_ORGS",
    # WS-59 NDG-3: ITEM_CHAT_ORGS makes a chat for an item of a member of an
    # org, so only the owner writes it.
    "ITEM_CHAT_ORGS",
    # WS-AP AP-1a: WAITING_ORGS opens the list of what waits on a member for
    # an org. The list reads held writes, chat questions, app requests and
    # decisions, so only the owner writes it.
    "WAITING_ORGS",
    # WS-MCP SW-44: APP_OWNER_ROOT_ORGS names the app root of each org. A
    # tenant must not point the list of another org at a project, so only the
    # owner writes it.
    "APP_OWNER_ROOT_ORGS",
    # WS-AGA AGA-6: AGENTS_VIEW_ORGS opens the member view of agents for an
    # org. The view reads the agent runs of the org, so only the owner writes it.
    "AGENTS_VIEW_ORGS",
    # ORG-USAGE-1 (D273): MEMBER_USAGE_ORGS opens the usage report of an org.
    # The report shows the counts of each member to the admins, so only the
    # owner writes it.
    "MEMBER_USAGE_ORGS",
    # OI-6a: ORG_DOCUMENT_DETAILS_ORGS opens the company details form of an org.
    # The form holds the bank account of the company, so a tenant must not open
    # it for another org.
    "ORG_DOCUMENT_DETAILS_ORGS",
    # WS-MCP SW-102: AGENT_MAP_ORGS opens the map read of the agent runs for
    # an org. The map reads the runs of the org, so only the owner writes it.
    "AGENT_MAP_ORGS",
    # WS-MCP SW-64: AGENT_NOTICES_ORGS lets a person write to a running agent
    # of the org. It widens who may write to a run, so only the owner writes it.
    "AGENT_NOTICES_ORGS",
    # WS-MCP SW-77a: AGENT_BOX_HEALTH_ORGS opens the box heartbeat for an org.
    # On, a box token with box:runner writes the health of its box, so only
    # the owner writes it.
    "AGENT_BOX_HEALTH_ORGS",
    # FORGE-3: FORGE_ORGS lets a member of an org order a start of a coding
    # agent on a machine. A tenant must not open it for another org, so only
    # the owner writes it.
    "FORGE_ORGS",
    # CLI-3a: FORGE_CLI_ORGS shows the CLI versions of each machine of an org.
    # A tenant must not open it for another org, so only the owner writes it.
    "FORGE_CLI_ORGS",
    # CLI-3b: FORGE_CLI_UPDATE_ORGS lets an org admin start the update of a
    # coding CLI on a machine. A tenant must not open it, so only the owner
    # writes it.
    "FORGE_CLI_UPDATE_ORGS",
    # FORGE-12: FORGE_FIX_ORGS opens the fix of a bug for an org, and binds
    # the claim of a fix to a pinned box connection. A tenant must not change
    # it for another org, so only the owner writes it.
    "FORGE_FIX_ORGS",
    # SRV-2a: FORGE_ENROLL_ORGS lets a member of an org make a code that gives
    # the two live tokens of a machine. A tenant must not open it for another
    # org, so only the owner writes it.
    "FORGE_ENROLL_ORGS",
    # FORGE-STEER: FORGE_STEER_ORGS shows how to reach a live session on the
    # card of an org, and lets a program report it. A tenant must not open it
    # for another org, so only the owner writes it.
    "FORGE_STEER_ORGS",
    # FORGE-W8: AGENT_READY_ORGS shows Ready on the board cards of an org and
    # opens the write of a seen mark. A tenant must not open it for another
    # org, so only the owner writes it.
    "AGENT_READY_ORGS",
    # CLD-1 and CLD-3a: FORGE_PLACES_ORGS changes the place picker of an org,
    # and lets a member store a cloud place. A tenant must not open it for
    # another org, so only the owner writes it.
    "FORGE_PLACES_ORGS",
    # FORGE-READY: FORGE_READY_ORGS refuses a start on a machine that is not
    # ready, for each member of an org. A tenant must not change it for another
    # org, so only the owner writes it.
    "FORGE_READY_ORGS",
    # SRV-5a: FORGE_LOG_ORGS lets the text of an agent session leave its
    # machine, for each org whose admin agrees. A tenant must not open it for
    # another org, so only the owner writes it.
    "FORGE_LOG_ORGS",
    # FORGE-W12a: FOREMAN_MAP_ORGS lets the token of a machine read the Agents
    # map of its member. A tenant must not open it for another org, so only
    # the owner writes it.
    "FOREMAN_MAP_ORGS",
    # EOS-5: AGENT_BLOCKER_NUDGE_ORGS sends an early bell to the members of an
    # org and changes its Needs attention list, so only the owner writes it.
    "AGENT_BLOCKER_NUDGE_ORGS",
    # WS-MCP LIMIT-1b: AGENT_LIMIT_ALERTS_ORGS keeps the Claude limit of a
    # machine and sends a bell to the members and the admins of an org, so
    # only the owner writes it.
    "AGENT_LIMIT_ALERTS_ORGS",
    # WS-MCP MCAP-6a: AGENT_MACHINE_STATE_ORGS tells an org which of its
    # machines is down, so only the owner writes it.
    "AGENT_MACHINE_STATE_ORGS",
    # FORGE-W10b: AGENT_ACCOUNT_PRIVACY_ORGS hides the accounts of a machine
    # from each caller who is not the person of that machine. It changes what
    # an admin of an org sees, so only the owner writes it.
    "AGENT_ACCOUNT_PRIVACY_ORGS",
    # WS-MCP SW-108b-1: AGENT_DISPATCH_RECORD_ORGS lets an orchestrator write a
    # dispatch record for an org. A tenant must not open it for another org,
    # so only the owner writes it.
    "AGENT_DISPATCH_RECORD_ORGS",
    # WS-SF SF-10c: AGENT_PERSON_REVIEW_ORGS lets a member write a review
    # record for an org. A tenant must not open it for another org, so only
    # the owner writes it.
    "AGENT_PERSON_REVIEW_ORGS",
    # WS-MCP AMR-1: AGENT_LENSES_ORGS shows the new Agents view to the members
    # of an org. The owner previews it first, so only the owner writes it.
    "AGENT_LENSES_ORGS",
    # WS-MCP SW-16b: AGENT_WRITE_FENCE_ORGS refuses the task writes of an
    # agent session outside the tasks that it holds. It changes what an agent
    # may write, so only the owner writes it.
    "AGENT_WRITE_FENCE_ORGS",
    # WS-MCP AMR-16: WAIT_SHARE_ORGS shows the share of run time that waits on
    # people in the Agents view of an org. The owner previews it first, so
    # only the owner writes it.
    "WAIT_SHARE_ORGS",
    # WS-42 PST-4: STATUS_SET_GUARD_ORGS turns on the shared-set refusal of the
    # chat status tools. It changes what a chat write may do, so only the owner
    # writes it.
    "STATUS_SET_GUARD_ORGS",
    # Task 6836: STT_LIFECYCLE_ORGS makes the meetings of an org ask the Console
    # before they spend on speech-to-text. A tenant must not switch the check
    # off, so only the owner writes it.
    "STT_LIFECYCLE_ORGS",
    # WS-48 N3 (D93): System 1 on the decision model. It sends chat content
    # to another sub-processor and moves spend, so only the operator writes it.
    "SYSTEM_ONE_ON_DECIDE",
    # Owner, 2026-10-09: a `no_egress` run may send a typed question to the
    # decision model. It moves what a sub-processor receives, so only the
    # operator writes it (data_narrowing_pipeline.md Q4).
    "DECIDE_IN_NO_EGRESS",
    # WS-44 NS-4b: the command bar's coordinator. It sends the member's words
    # to the decision model and spends credits, so only the operator writes it
    # (navigation_shell.md NS-4b).
    "COMMAND_BAR_AI",
    # WS-61 CX-1: recency in company retrieval. It changes the order and the
    # text that every member's assistant reads, so only the operator writes
    # it (company_context.md §11).
    "CONTEXT_RECENCY",
    # WS-67 OA-3: OCR of a scanned file. It starts a child process for each
    # scan that any member reads, so only the operator writes it
    # (one_assistant_context.md §4).
    "ATTACHMENT_CHECK", "ATTACHMENT_OCR",
    # WS-58 MD-5a: My Day's read cache. It changes what every member's feed
    # serves, so only the operator writes it (my_day_feed.md §8.4 item 7).
    "MY_DAY_CACHE",
    # WS-58 MD-3b: the gated sources of My Day. It changes what every
    # member's feed serves, so only the operator writes it (my_day_feed.md
    # §5.8 item 1).
    "MY_DAY_PROVIDERS",
    # WS-58 MD-6a-1: the orgs that may ask `decide` for My Day, and their
    # daily ceiling. Each moves what an org pays, so only the operator writes
    # them (my_day_feed.md §10.9 items 5 and 6).
    "MY_DAY_DECIDE_ORGS", "MY_DAY_DECIDE_ORG_DAILY_CALLS",
    # WS-58 LOOP-4a: the orgs whose feed learns from the member's acts. It
    # changes what each member of the org sees, so only the operator writes
    # it (proactive_loop.md §7.2).
    "MY_DAY_LEARN_ORGS",
    # LOOP-9: the shadow gate of a new nudge kind. It decides which kinds reach
    # a member, so only the operator writes it (proactive_loop.md).
    "PROACTIVE_KIND_MODES", "PROACTIVE_KIND_ORGS",
    # DEC-1: the orgs that may ask `decide` for a `projects.*` feature. It
    # moves what an org pays, so only the operator writes it.
    "PROJECTS_DECIDE_ORGS",
    # WS-43y1a: the fault hook of the data engine (exit, kill, sleep, grow).
    # Only its tests set it. A tenant that set it would break each verb.
    "DATA_ENGINE_FAULT",
    # WS-BUD BUD-1: the capture rig of e2e/buddy-hello.spec.ts. Only a local
    # capture run sets them. They choose the look and the size of a capture.
    "HELLO_ACCENT", "HELLO_DENSITY", "HELLO_HEIGHT", "HELLO_NAME",
    "HELLO_SHOTS", "HELLO_THEME", "HELLO_WIDTH",
    # WF-6b (task 5906): the capture rig of e2e/crm-form-chat.spec.ts. Only a local
    # capture run sets them. They choose the page, the look and the size of a capture.
    "FORMCHAT_ACCENT", "FORMCHAT_DENSITY", "FORMCHAT_DOCK", "FORMCHAT_HEIGHT",
    "FORMCHAT_NAME", "FORMCHAT_PAGE", "FORMCHAT_SHOTS", "FORMCHAT_THEME",
    "FORMCHAT_WIDTH",
    # STU-L1a (task 4785): the capture rig of e2e/studio-custom-screen.spec.ts.
    # Only a local capture run sets it. It names the folder for the captures.
    "CUSTOM_SCREEN_SHOTS",
    # WS-MDC CC-11: the visual capture of e2e/visual/cc11.visual.ts. Only a
    # local capture run sets it. It adds the long card lots to the feed.
    "CC11_LOTS",
    # STU-L4a (task 4784): the capture rig of e2e/studio-kit-frame.spec.ts.
    # Only a local capture run sets it. It names the folder for the captures.
    "KIT_FRAME_SHOTS",
    # NDG-4 (task 7006): the capture rig of e2e/item-chat.spec.ts. Only a local
    # capture run sets it. It names the folder for the captures.
    "ITEM_CHAT_SHOTS",
    # G16 (the publish card): the capture rig of e2e/studio-publish-card.spec.ts.
    # Only a local capture run sets it. It names the folder for the captures.
    "PUBLISH_CARD_SHOTS",
    # The captures of the zip replace (STU-MCP S2b): e2e/studio-zip-replace.spec.ts.
    "ZIP_REPLACE_SHOTS",
    # STU-CF-R1 (task 5554): the rig of e2e/studio-kit-mount.visual.ts. Only a local capture run
    # sets them. They name the screen, the rows, the width, the name and the folder of a capture.
    "KIT_NAME", "KIT_ROWS", "KIT_SCREEN", "KIT_SHOTS", "KIT_WIDTH",
    # Server: uvicorn reads these from the env of acb-gateway.service.
    "FORWARDED_ALLOW_IPS", "WEB_CONCURRENCY",
    # CIV-14f: the answer watcher of the home box (scripts/home_server). The
    # token is a read-only box token. A tenant must never save these.
    "METORITE_WATCHER_TOKEN", "METORITE_WATCHER_STATE", "METORITE_REPO",
    "METORITE_MCP_URL", "WATCHER_CLAUDE_CMD", "METORITE_WATCHER_HELPER", "METORITE_WATCHER_BOX_ENV",
    # IDLE-1 (task 4216): the idle-work finder of a dev machine
    # (scripts/idle_work.py) and its test seams. A tenant must never save these.
    "IDLE_WORK_CLAUDE", "IDLE_WORK_GH", "IDLE_WORK_JOBS", "IDLE_WORK_KEEP", "IDLE_WORK_MACHINE", "IDLE_WORK_MAX_DRAFTS",
    "IDLE_WORK_MODE", "IDLE_WORK_NOW", "IDLE_WORK_PERSON", "IDLE_WORK_PERSON_AUTHORS", "IDLE_WORK_PROJECTS",
    "IDLE_WORK_REPO", "IDLE_WORK_REPORT", "IDLE_WORK_STATUS_TIMEOUT_S",
    # Task 4062: the host name of the box lanes, for the answered route.
    "METORITE_BOX_HOST",
    # Task 4086: the guarded flag flip (scripts/flag_flip.py) on the box, and
    # its test seams. A tenant must never save these.
    "FLAG_FLIP_APP_DIR", "FLAG_FLIP_AUDIT_LOG", "FLAG_FLIP_DEPLOY_LOCK", "FLAG_FLIP_LOCK_WAIT_S",
    "FLAG_FLIP_PYTHON", "FLAG_FLIP_RELOAD_WAIT_S", "FLAG_FLIP_VERSION_URL",
    # MCP-G17g: the sign-in alarm of a dev machine (scripts/home_server). It
    # reads its channel, its files and the login to mention. A tenant must
    # never save these.
    "METORITE_ALARM_CHANNEL", "METORITE_ALARM_CREDS", "METORITE_ALARM_GH_REPO",
    "METORITE_ALARM_GH_USER", "METORITE_ALARM_HOST", "METORITE_ALARM_LOG",
    "METORITE_ALARM_STATE",
    # BOX-RES (task 4235): the slice that the lane keeper starts lanes in.
    "KEEPER_LANE_SLICE",
    # LBB-3 (tasks 4043, 4410): the landing sweeper of the home box
    # (scripts/home_server/landing_sweeper.py) and its test seams. `on` writes
    # to GitHub and to the merge queue. A tenant must never save these.
    "LANDING_SWEEPER_MODE", "LANDING_SWEEPER_GH", "LANDING_SWEEPER_FREEZE_CMD",
    "LANDING_SWEEPER_LANES", "LANDING_SWEEPER_SRC", "LANDING_SWEEPER_REPO_URL",
    "LANDING_SWEEPER_MCP_DISABLE", "LANDING_SWEEPER_QUESTIONS",
    "LANDING_SWEEPER_UNKNOWN_WAIT_S", "LANDING_SWEEPER_HANDOVER_CMD",
    # IDLE-6b (task 4496): the record sender of box_health.sh and its test
    # seams (the idle report, the header helper, the curl). A tenant must never save these.
    "BOX_HEALTH_IDLE_REPORT", "BOX_HEALTH_HELPER", "BOX_HEALTH_CURL",
    # task 4578: the name prefixes that make a session a lane. A tenant must
    # never save it.
    "KEEPER_LANE_PREFIXES",
    # CIV-ORCH (task 4058): the lane keeper's cursor of orch-events.log, for
    # tests. A tenant must never save it.
    "KEEPER_ORCH_CURSOR",
    # LANE-LIFE-1 (task 4629): the lane keeper's life mode (off, dry or on).
    # It moves only by an enforcement-flip. A tenant must never save it.
    "KEEPER_LIFE_MODE",
    # LANE-LIFE-3 (task 4631): the most live lanes on one machine for the take
    # of a queue row (decision 5). A tenant must never save it.
    "KEEPER_LANE_CAP",
    # LANE-LIFE-2 (task 4630): the worktree root of scripts/worktree.sh, which
    # lane_release.py reads to find the slug of a worktree. A tenant must
    # never save it.
    "METORITE_WT_ROOT",
    # MAINT (task 7194): the end time that scripts/home_server/maint.py gives to
    # its jobs, the task that gets the comment of stalled.py, the switch of leftovers.py
    # for a machine where one person uses Docker, and the folder of Foreman that it reads.
    # A tenant must never save these.
    "METORITE_DEADLINE", "MAINT_TASK_ID", "MAINT_DOCKER_ALONE", "FOREMAN_HOME",
    # LANE-LIFE-2: the session id of the caller, which exempts only that one
    # session in a self-release of its lane. A tenant must never save it.
    "CLAUDE_CODE_SESSION_ID",
    # LANE-LIFE-2: the folder of the slot leases of dev_db.sh.
    "METORITE_SCRATCH_LEASE_DIR",
    # CIV-LIVE (task 4060): the stop log that the weekly review reads, and a
    # fixed time for its test (delivery_review.sh). A tenant must never save these.
    "LANE_STOPS", "LANE_STOPS_NOW",
    # SBX-13: the sandbox door client reads the run capability from this name
    # (sandbox/metorite_door.py). The broker sets it in the tool container. A
    # tenant must never save it.
    "METORITE_API_TOKEN",
    # CIV-31: the auto-revert pass of the home box (scripts/home_server). It
    # reads its mode, its files and the merge bot log. A tenant must never save these.
    "AUTO_REVERT_LOG", "AUTO_REVERT_MODE", "AUTO_REVERT_REPORTS",
    "AUTO_REVERT_STATE", "MERGE_LOG",
    # CIV-31b: the pass reads the merge bot queue for a hand-over that waits.
    "MERGE_QUEUE",
    # CIV-31c: the pass reads the lock of the merge bot, and it starts one
    # headless session that opens the culprit's task again.
    "MERGE_BOT_STATE", "AUTO_REVERT_CLAUDE_CMD", "AUTO_REVERT_REOPEN_TIMEOUT_S",
    # CIV-34a: the conflict rules of the merge bot. It names the ruff command.
    "CONFLICT_RULES_RUFF",
    # Deploy, backup and watchdog scripts (variables they read).
    "APP_DIR", "ENV_FILE", "ACTIONS", "CURRENT", "DEST", "DRY_RUN", "EUID",
    "FAILED", "FORENSICS", "OURS_FAILED", "ROUTES", "SCRATCH", "STAMP",
    "SVC_USER", "UNITS", "UNITS_CHANGED", "VENV_OWNER", "VERIFY_RESTORE",
    "UX_OUT",
    # Task 5675: the memory block of health-watchdog.sh. It reads each one
    # from a WATCHDOG_* name (that prefix is on the list too). They set when
    # the root watchdog restarts a unit, so no tenant may write them.
    "MEMINFO", "MEM_ALERT_PCT", "MEM_ALERT_TAG", "MEM_LIMIT_ALERT_PCT",
    "MEM_OOM_WINDOW", "MEM_PRESSURE_PCT", "MEM_RESTART_MIN_PCT",
    # Task 5593: the UX lint of the visual rig (warn, fail or off).
    "UX_LINT",
    # STU-B2c-1: vps_apply.sh holds the key of the Studio direct proof here.
    # Do not name that key in this file: only the proof module and the
    # settings may name it (test_studio_direct_proof.py).
    "DIRECT_KEY",
    # STU-D2b-1: scripts/dev_seed_studio.py reads the gateway token of a local
    # dev_up.sh stack. It never runs on a box.
    "DEV_UP_GATEWAY_TOKEN",
    # Task 5638: scripts/demo_seed/seed_demo.py lets host.docker.internal pass its local-only
    # guard only inside the dev container, which sets this to 1. It holds no secret.
    "DEV_UP_IN_CONTAINER",
    # WS-49 BH-6: the scripts of the root copy (root_lib_files.txt) are in
    # the scan now. These are their own variables and the BH-6 deploy steps.
    "ACK", "DROPIN", "EXPIRES", "EXPIRY_WHY", "HEALTH_TRIES", "NAME",
    "SRC_CONF", "STATE", "UNIT", "_ACB_CLEAN_ENV",
    "BH6_ACB_RESTART", "BH6_CORE_CHANGED", "BH6_LIST",
    # gpg reads its keyring from here. The backup encrypts to a key in it.
    # tar reads TAR_OPTIONS as extra flags, so it could add or drop files in
    # the off-box copy (H-123).
    "GNUPGHOME", "TAR_OPTIONS",
    # MCAP-1 (task 4489): the machine health reporter finds its env file, its
    # state file and its log folder on Windows from these. It runs on a
    # member's machine, never on a box. The match upper-cases a name, so the
    # reporter's SystemDrive is listed as SYSTEMDRIVE.
    "APPDATA", "LOCALAPPDATA", "SYSTEMDRIVE",
    # LIMIT-1b (task 4703): the same reporter finds machine.env on Windows
    # from the profile folder.
    "USERPROFILE",
    # HARNESS-SWEEP (task 6299): scripts/sweep.py finds Git Bash on Windows
    # under the Program Files folder. It runs on a developer's machine.
    "PROGRAMFILES",
    # STU-C10c (task 3094): the settings of scripts/measure_studio_hot.py, a
    # measure for a scratch database. No tenant or tool may write them.
    "MEASURE_HOTS", "MEASURE_MODE", "MEASURE_ORGS", "MEASURE_OUT", "MEASURE_SAMPLES",
    # DEVX-LOCAL (task 5594): the local model router of dev_up.sh --model
    # (scripts/dev_up/run_model_router.py). It runs on a developer's machine,
    # never on a box. DEV_MODEL_KEY_FILE names the key file, and no tenant or
    # tool may point it elsewhere. Task 6522: DEV_MODEL_SPEND_LOG names the spend
    # log of the router, and DEV_MODEL_MAX_BUDGET_USD caps its spend.
    "DEV_MODEL_CONFIG", "DEV_MODEL_KEY_FILE", "DEV_MODEL_PORT", "DEV_MODEL_REPO",
    "DEV_MODEL_SPEND_LOG", "DEV_MODEL_MAX_BUDGET_USD",
    # Task 6404: the Go image that builds the WhatsApp link service. Root runs
    # it in deploy/hostinger/wa_group_trial.sh, so no tenant or tool may name it.
    "WA_GO_IMAGE",
    # The process environment: shell, Python, Go, linker, TLS, resolver.
    "PATH", "HOME", "USER", "LOGNAME", "SUDO_USER", "SHELL", "PWD", "TMPDIR", "TEMP",
    "TMP", "LANG", "LANGUAGE", "TZ", "IFS", "ENV", "PS1", "PS2", "PS3",
    "PS4", "SHELLOPTS", "CDPATH", "GLOBIGNORE", "POSIXLY_CORRECT",
    "EPOCHREALTIME",
    "VIRTUAL_ENV", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
    "HOSTALIASES", "RES_OPTIONS", "LOCALDOMAIN",
    "NOTIFY_SOCKET", "INVOCATION_ID", "JOURNAL_STREAM", "DEBIAN_FRONTEND",
    "GO", "GOFLAGS", "GODEBUG", "GOMAXPROCS", "GOGC", "GOMEMLIMIT",
    "GOTRACEBACK", "GOROOT", "GOCACHE", "GOTOOLCHAIN", "GOPROXY",
    "CC", "CXX", "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "MAKEFLAGS",
    "AR", "LD", "RUBYOPT", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS",
})

#: Prefixes. ``AUTH_`` covers AUTH_SECRET, AUTH_URL and every
#: AUTH_MICROSOFT_ENTRA_ID_* and AUTH_GOOGLE_* sign-in key.
PLATFORM_ENV_PREFIXES: tuple[str, ...] = (
    # Database, cache and graph.
    "DATABASE_", "DB_", "PG", "POSTGRES_", "REDIS_", "NEO4J_", "GRAPHITI_",
    "MEM0_",
    # The deployment's own secrets and identity. ACB_MASTER_KEY encrypts
    # every stored credential.
    "ACB_", "FERNET", "GATEWAY_", "LITELLM_", "AUTH_", "NEXTAUTH_",
    "SUPABASE_", "OPERATOR_", "CUSTOMER_CONSOLE_", "CONSOLE_", "ROUTER_",
    "RESEND_", "LANGFUSE_", "OTEL_", "GOOGLE_SSO_", "CC_",
    # The mail apps (D-EM-1, WS-17 EM-G7, O-GM-5). This is the one list of
    # them. `test_email_gmail_connect.py` fails when `oauth_app` reads a
    # name that these prefixes do not cover.
    "GMAIL_OAUTH_", "MSFT_OAUTH_", "AUTH_MICROSOFT_ENTRA_ID_", "GMAIL_PUSH_",
    # Backup. acb-backup.service runs scripts/backup_db.sh as root with the
    # env file, so BACKUP_REMOTE sends every dump to the host it names, and
    # KEEP_DAILY deletes the backup history. BACKUP_S3_* holds the key of the
    # off-box bucket (H-123). The same unit runs rclone and gpg, so RCLONE_*
    # could point the copy at another bucket. backup_offbox.sh unsets RCLONE_*
    # and passes --homedir to gpg as well, and this is the second layer. zstd
    # reads ZSTD_CLEVEL and ZSTD_NBTHREADS.
    "BACKUP_", "KEEP_", "RCLONE_", "ZSTD_",
    # MT-1g-1 (D108): the one object store. OBJECT_STORE_* holds the bucket's
    # key, the Supabase sign-in and the bucket name, so a tenant that set it
    # could read or write every org's objects.
    "OBJECT_STORE_",
    # AROH-6: the mail transport of the platform (MAIL_TRANSPORT,
    # MAIL_SMTP_*). A tenant that set it could send every sign-in code of every
    # org through a host that it names. The `SMTP_*` names stay the tenant's
    # own integration and are not the platform's transport.
    "MAIL_",
    # WS-38 T-9: STAGING_EXPORT_SLUGS names the organizations whose data the
    # nightly backup copies to the staging box. A tenant that set it could
    # send its neighbours' data there.
    "STAGING_",
    # Server and agent runtime switches.
    "UVICORN_", "V1_", "SKILLS_", "SUB_AGENT_", "TOOL_", "RUNTIME_",
    "SESSION_", "STREAM_", "HISTORY_", "PROMPT_", "RUN_", "WATCHDOG_",
    "WAIT_", "LOG_",
    # Flags and switches.
    "EMAIL_", "DECIDE_", "BYOK_", "CRM_", "INGESTION_", "ACTION_BROKER_",
    "WORKFLOW_", "WHATSAPP_", "MEETING_BOT_", "MIGRATION_", "SKIP_",
    # The chat run switches (WS-51 S2: CHAT_DURABLE_ASKS and its knobs, and
    # the D-3 run cap CHAT_MAX_RUNS_PER_MEMBER). A tenant that set the cap
    # could lift it for every member of every org on the box.
    "CHAT_",
    # WS-59 RE-1a: Reach. It sends WhatsApp messages to real members, so only
    # the operator writes its switch, its allowlists and its cap.
    "REACH_",
    # WS-61 KB-1: the Knowledge app. KNOWLEDGE_ORGS opens it for an org, so
    # a tenant that set it could open it for every org on the box.
    "KNOWLEDGE_",
    # WS-63 PZ-25: the assistant profile. ASSISTANT_PROFILE_ORGS opens it for
    # an org, so a tenant that set it could open it for every org on the box.
    # The prefix covers ASSISTANT_PROFILE_CARD_WRITES_ORGS (PZ-32) and
    # ASSISTANT_PROFILE_CONCERNS_ORGS (PZ-54) too. It
    # does not cover ASSISTANT_CHAT_SUMMARY_ORGS (PZ-33), which is an exact
    # name above.
    "ASSISTANT_PROFILE_",
    # WS-66 PN-1: web push. VAPID_PRIVATE_KEY signs every push of the box, so
    # a tenant that set it would hold the key of every org's devices.
    # WEB_PUSH_ENABLED is the switch, and the `_ENABLED` suffix covers it too.
    "VAPID_", "WEB_PUSH_",
    # WS-WEB WEB-2: web research. WEB_RESEARCH_ORGS gives an org the local
    # page reader, and WEB_READER_REMOTE=jina sends each URL of those orgs to
    # a third party. A tenant that set either would change it for every org
    # on the box, so only the owner writes them.
    # WEB-4: SEARXNG_URL names the search host of every org on the box.
    # WEB-6: WEB_WORKER_TOKEN is the bearer of the web worker. A tenant that
    # set it could send a render job for any org.
    "WEB_RESEARCH_", "WEB_READER_", "SEARXNG_", "WEB_WORKER_",
    # WS-66 RM-1: reminders. CALENDAR_REMINDERS is the switch of the reminder
    # routes, so a tenant that set it could turn them on for every org.
    "CALENDAR_REMINDERS",
    # WS-CAL CE-4: events. CALENDAR_EVENTS is the switch of the event store,
    # so a tenant that set it could turn it on for every org.
    "CALENDAR_EVENTS",
    # WS-CAL CE-10, CE-11: the calendar sync. CALENDAR_SYNC_READ and
    # CALENDAR_SYNC_WRITE are the switches, and CALENDAR_SYNC_MEMBERS narrows
    # them. A tenant that set one could start the sync for every org.
    "CALENDAR_SYNC_",
    # WS-CAL CE-16, CE-17: invites from a connected inbox. A tenant that set
    # it could start the invite read for every org.
    "CALENDAR_INVITES_ORGS",
    # DIG-6b: the hourly health check of the Calendar store. A tenant that set
    # it could start the read for every org.
    "CALENDAR_HEALTH_ORGS",
    # DIG-6d: the hourly health check of the Salesforce store. A tenant that
    # set it could start the read for every org.
    "SALESFORCE_HEALTH_ORGS",
    # DIG-6c: the hourly health check of the Zoho Books dataset store. A
    # tenant that set it could start the read for every org.
    "ZOHO_BOOKS_HEALTH_ORGS",
    # WS-CAL CE-19: an answer from Metorite sends a reply to a real person. A
    # tenant that set it could send replies for every org.
    "CALENDAR_RSVP_ORGS",
    # MEET-1: a send makes Google or Microsoft mail each guest, a real
    # person. A tenant that set it could send invites for every org.
    "CALENDAR_SEND_INVITES_ORGS",
    # CE-10i-2 (D267): several calendar accounts for one member. A tenant that
    # set it could turn it on for every org.
    "CALENDAR_MULTI_ACCOUNT_ORGS",
    # WS-BRIEF BR-1a: the shared job queue. JOB_QUEUE is the switch of the job
    # worker, so a tenant that set it could start the worker for every org.
    "JOB_QUEUE",
    # WS-BRIEF AUTO-2: the ledger of unattended runs. UNATTENDED_LEDGER is its
    # switch, so a tenant that set it could turn the ledger on for every org.
    "UNATTENDED_LEDGER",
    # WS-BRIEF BR-2a-1: the core brief. BRIEF_ENABLED and BRIEF_ORGS open the
    # brief for an org, so a tenant that set them could open it for every org
    # on the box. The prefix covers the later BRIEF_* switches too.
    "BRIEF_",
    # WS-OB OB-8: the push prompt. PUSH_PROMPT_ORGS opens the chat sheet for an
    # org, so a tenant that set it could open the sheet for every org.
    "PUSH_PROMPT_",
    # PUSH-ASK (task 4960): PUSH_INTERRUPTS_ORGS sends a web push for each
    # interrupt bell row of an org, so a tenant that set it could send a push
    # to the members of every org.
    "PUSH_INTERRUPTS_",
    # WS-VOX VOX-3: IMAGE_ANALYSIS_ORGS lets the chat send an image to a model
    # for an org, and each call draws credits. A tenant that set it could
    # open it for every org on the box.
    "IMAGE_ANALYSIS_",
    # WS-PZ MM-1: the act record. MEMBER_ACTIONS_ORGS opens it for an org, so a
    # tenant that set it could record the acts of every org on the box.
    "MEMBER_ACTIONS_",
    # RX-5: the morning summary push. DUE_PUSH_ORGS opens it for an org, so a
    # tenant that set it could send a push to the members of every org.
    "DUE_PUSH_",
    # AO-2: PROVIDER_ALERT_ORGS names the org whose admins hear our AI vendor
    # alerts. A tenant that set it could send them to its own admins.
    "PROVIDER_ALERT_",
    # STU-B1: STUDIO_ORGS opens the AI Studio catalog for an org.
    "STUDIO_",
    # SBX-4b1: USER_TOOL_MAX_PER_ORG, USER_TOOL_MAX_TOTAL and
    # USER_TOOL_STEP_SECONDS_BUILD cap and time the sandbox builds of the box,
    # so a tenant that set them could raise the caps for every org.
    "USER_TOOL_",
    # STU-E12a: CORE_EVENTS_ORGS opens the core app events for an org, so a
    # tenant that set it could open them for every org on the box.
    "CORE_",
    # WS-MDC CC-5a: FOCUS_LOG_ORGS opens the focus-session log for an org,
    # so a tenant that set it could open the log for every org on the box.
    "FOCUS_LOG_",
    # SF-1 (task 4307): TASK_VECTORS_ORGS opens the task embeddings for an org,
    # so a tenant that set it could open them for every org on the box.
    "TASK_VECTORS_",
    # SF-2 (task 4308): SIMILAR_TASKS_ORGS opens the similar-tasks route for
    # an org, so a tenant that set it could open it for every org on the box.
    "SIMILAR_TASKS_",
    # SF-3b (task 4384): TRIAGE_VERDICT_ORGS opens the stored triage verdict
    # for an org, so a tenant that set it could spend credits for every org.
    "TRIAGE_VERDICT_",
    # WS-OB GD-5a: GUIDE_ORGS opens the tour's entries for an org, so a
    # tenant that set it could open them for every org on the box.
    "GUIDE_",
    # WS-PKG PKG-5b: PACKAGE_HOST_ORGS opens the resolved shell manifest for
    # an org, so a tenant that set it could open it for every org.
    "PACKAGE_HOST_",
    # Agent runtime, sandbox and models.
    "MUTATION_", "SANDBOX_", "COMPUTE_", "COPILOT_", "MAF_", "AGENT_", "CUSTOM_APPS_",
    "OPENHANDS_", "GITHUB_APP_", "NOTES_", "OAUTH_", "NEXT_",
    "AWS_", "AZURE_", "VERTEX_",
    # Speech, meetings and media providers of the deployment.
    "ASSEMBLYAI_", "DEEPGRAM_", "RECALL_", "PIXELLAB_", "LIVE_", "MEET_",
    "SHERPA_", "LOCAL_", "VIRTUAL_", "PULSE_", "CHROME_", "PLAYWRIGHT_",
    # Deploy, release and test harness. BH2_ is the gateway sandbox check of
    # vps_apply.sh and the watchdog (WS-49 BH-2). A tenant that set
    # BH2_ROLLBACK_SCRIPT would choose the script that the deploy runs.
    "DEPLOY_", "RELEASE_", "VPS_", "CADDY_", "SMOKE_", "GH_", "MB_", "OC_",
    "WB_", "E2E_", "CHECKOUT_", "VERSION_", "BH2_",
    # The local demo workspace for the marketing screenshots
    # (scripts/demo_seed, marketing_site.md §6.3). It never runs on the box.
    "DEMO_",
    # The process environment and the toolchain. ``BASH`` covers BASH_ENV,
    # BASHOPTS, BASH_XTRACEFD and every BASH_FUNC_ export.
    "LC_", "BASH", "PYTHON", "UV_", "PIP_", "LD_", "DYLD_", "NODE_",
    "NPM_", "GIT_", "SSH_", "DOCKER_", "COMPOSE_", "SSL_", "OPENSSL_",
    "SYSTEMD_", "XDG_", "PERL5",
)

#: Suffixes.
PLATFORM_ENV_SUFFIXES: tuple[str, ...] = (
    "_DATABASE_URL", "_SESSION_SECRET", "_ENCRYPTION_KEY", "_FERNET_KEY",
    "_MASTER_KEY", "_INTERNAL_TOKEN", "_OPERATOR_TOKEN", "_DEPLOYMENT_KEY",
    "_WEBHOOK_SECRET", "_PUBSUB_TOKEN",
    # A value that names a host sends a request, and often a credential with
    # it, to that host. The operator-only family of the guides is here too.
    "_URL", "_HOST", "_PORT", "_DOMAIN", "_PATH", "_ENDPOINT", "_API_BASE",
    # Feature flags. A dark flag is the owner's to flip.
    "_ENABLED", "_DISABLED", "_ENFORCE",
    # Paths on the box.
    "_DIR", "_ROOT",
    # HTTP_PROXY and the like send every outbound call through the host.
    "_PROXY",
    # Runtime knobs: timeouts, models, commands, cache lifetimes.
    "_TIMEOUT", "_TIMEOUT_S", "_SECONDS", "_SECS", "_MODEL", "_CMD", "_TTL",
)


class EnvWriteRefused(ValueError):
    """A write that the rule refuses. The message names the key, never the value.

    ``platform`` is True when the key is a platform name (layer B), and False
    when the key or the value is malformed (layer A).
    """

    def __init__(self, key: str, reason: str, *, platform: bool = False) -> None:
        self.key = key
        self.reason = reason
        self.platform = platform
        super().__init__(f"env write refused for {key!r}: {reason}")


def control_problem(text: str) -> str | None:
    """Say why ``text`` holds a control character, or return None.

    Layer A. It applies to every write of ``os.environ`` and of the env file.
    """
    for ch in str(text):
        if unicodedata.category(ch) in _CONTROL_CATEGORIES:
            return f"it holds the control character U+{ord(ch):04X}"
    return None


def value_problem(value: str) -> str | None:
    """Say why the env file cannot hold ``value`` unquoted, or return None.

    Layer A: the length cap, control characters and the file form. It applies
    to every value that goes into the env file or into ``os.environ``. The
    reason names a size or a character code and never the value, because the
    value is a credential.
    """
    value = str(value)
    size = len(value.encode("utf-8", "surrogatepass"))
    if size > MAX_VALUE_BYTES:
        return f"it is {size} bytes, and the limit is {MAX_VALUE_BYTES}"
    problem = control_problem(value)
    if problem:
        return problem
    for ch in value:
        if ch in _SHELL_SPECIAL:
            name = "a space" if ch == " " else repr(ch)
            return f"it holds {name}, which the shell reads as code"
        if not "\x21" <= ch <= "\x7e":
            return f"it holds U+{ord(ch):04X}, and the env file takes printable ASCII only"
    if value.startswith(("~", "#")) or ":~" in value:
        return "it starts with '~' or '#', or holds ':~', which a reader changes"
    return None


def is_platform_env(name: str) -> bool:
    """True when ``name`` is a platform setting that no tenant route may write.

    Layer B. The match ignores case and surrounding space.
    """
    n = str(name).strip().upper()
    if not n:
        return False
    return (
        n in PLATFORM_ENV_NAMES
        or n.startswith(PLATFORM_ENV_PREFIXES)
        or n.endswith(PLATFORM_ENV_SUFFIXES)
    )


def check_env_write(key: str, value: str, *, owned: frozenset[str] = frozenset()) -> None:
    """Raise ``EnvWriteRefused`` unless ``KEY=value`` is safe to write.

    The whole rule, for a writer of the env file or of ``os.environ``: the key
    shape, layer A on the key and the value, and layer B on the key. A route
    calls the parts first, to answer with the right status. The writer calls
    this again, so a caller that forgets cannot write.

    ``owned`` names, by exact name, the platform keys that the CALLING surface
    is the one legitimate writer of. Layer B lets them through, and layer A
    still applies. ``routes/settings.py`` passes two sets, and a test pins
    each one. ``_MODELS_PAGE_ENV_KEYS`` is only ``COPILOT_CHAT_MODEL``, the
    one name that it writes to the env file. ``_KEY_SAVE_ENV_VARS`` holds the
    BYOK provider keys, which it checks and then writes to the key store
    only, never to a file (D58.2, task 625). Never put a URL in either.
    """
    problem = control_problem(key)
    if problem:
        raise EnvWriteRefused(key, f"the key: {problem}")
    if not KEY_SHAPE.fullmatch(key):
        raise EnvWriteRefused(key, "the key is not A-Z, 0-9 and underscore")
    problem = value_problem(value)
    if problem:
        raise EnvWriteRefused(key, f"the value: {problem}")
    if is_platform_env(key) and key not in owned:
        raise EnvWriteRefused(key, "it is a platform setting", platform=True)
